"""How long does a live Sparring game wait for its grades (Phase 288 AC-1)?

Plays the player's turns of stored games through the live grader (`sparring_grading.py`) on an engine
pool of its own, one game or several at once, with the eval drain's kind of load beside it (searches of
1M nodes, always queued). Read-only: it loads PGNs from the dev database and writes nothing.

    uv run python -m scripts.sparring.measure_latency --games 1
    uv run python -m scripts.sparring.measure_latency --games 8 --no-reserve

What counts for the player is the time that is left once they have answered: a grade starts when the bot
has chosen its move, so an answer given 2 s after the move appears waits for the grade's time minus 2 s
(and minus the bot's reveal delay, which is left out here).
"""

from __future__ import annotations

import argparse
import asyncio
import io
import random
import statistics
import time
from concurrent.futures import Executor
from dataclasses import dataclass, field

import chess
import chess.pgn
from sqlalchemy import func, select

from app.core.database import async_session_maker
from app.models.game import Game
from app.models.oauth_account import OAuthAccount  # noqa: F401 - the User mapper needs it
from app.services import maia_engine
from app.services.engine import EnginePool, PvLine
from app.services.sparring_grading import grade_move, grade_turn
from app.services.sparring_rules import (
    LIVE_SEARCH_TIMEOUT_S,
    LIVE_VETO_NODES,
    POSITION_SEARCH_NODES,
    RESERVED_WORKERS,
    ROUTINE_FROM_PLY,
)
from app.services.sparring_workers import ready_executor, stop_live_executor
from app.services.threat_check_rules import THREAT_MAIA_DEFAULT_ELO

# The player's answer after the bot's move appeared, and how long the game waits after that (D2).
ANSWER_AFTER_S = 2.0
WAIT_LIMIT_S = 3.0
BACKGROUND_QUEUE = 24
MIN_PLIES = 50


@dataclass
class Timings:
    turns: list[float] = field(default_factory=list)
    moves: list[float] = field(default_factory=list)
    slow: list[tuple[float, str]] = field(default_factory=list)
    failed: int = 0


def _search_on(pool: EnginePool):  # noqa: ANN202 - a SearchFn
    async def search(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> list[PvLine] | None:
        return await pool.analyse_multipv_lines(
            board,
            nodes=LIVE_VETO_NODES if deep else POSITION_SEARCH_NODES,
            multipv=multipv,
            timeout_s=LIVE_SEARCH_TIMEOUT_S,
            fresh_hash=deep,
            interactive=True,
        )

    return search


async def _load_games(count: int, seed: int) -> list[chess.pgn.Game]:
    async with async_session_maker() as session:
        rows = await session.execute(
            select(Game.pgn)
            .where(Game.ply_count >= MIN_PLIES)
            .order_by(func.md5(func.concat(Game.id, "-", seed)))
            .limit(count)
        )
        pgns = [row[0] for row in rows.all()]
    games = [chess.pgn.read_game(io.StringIO(pgn)) for pgn in pgns]
    return [game for game in games if game is not None]


async def _play(
    game: chess.pgn.Game,
    pool: EnginePool,
    timings: Timings,
    *,
    until: float,
    turn_seconds: float,
    offset: float,
    reserve: bool,
    executor: Executor | None,
) -> None:
    await asyncio.sleep(offset)
    search = _search_on(pool)
    board = game.board()
    player = random.choice([chess.WHITE, chess.BLACK])
    for ply, move in enumerate(game.mainline_moves()):
        if ply >= ROUTINE_FROM_PLY and board.turn == player and time.monotonic() < until:
            started = time.monotonic()
            if reserve:
                pool.reserve_interactive(RESERVED_WORKERS, 60)
            grade = await grade_turn(
                board, search, with_threat=True, elo=THREAT_MAIA_DEFAULT_ELO, executor=executor
            )
            took = time.monotonic() - started
            timings.turns.append(took)
            timings.slow.append((took, board.fen()))
            if grade is None or (grade.threat is None and not board.is_check()):
                timings.failed += 1
            else:
                move_started = time.monotonic()
                await grade_move(board, move, grade.position, search)
                timings.moves.append(time.monotonic() - move_started)
            await asyncio.sleep(max(0.0, turn_seconds - (time.monotonic() - started)))
        board.push(move)


async def _background(pool: EnginePool, boards: list[chess.Board], done: list[int]) -> None:
    while True:
        await pool.evaluate_nodes_multipv2(random.choice(boards))
        done[0] += 1


async def _loop_lag(lags: list[float]) -> None:
    """How long the event loop is held up: every other request of the server feels it."""
    while True:
        started = time.monotonic()
        await asyncio.sleep(0.01)
        lags.append(time.monotonic() - started - 0.01)


def _pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=1, help="games at once")
    parser.add_argument("--seconds", type=float, default=50.0)
    parser.add_argument("--turn-seconds", type=float, default=6.0)
    parser.add_argument("--pool", type=int, default=6)
    parser.add_argument("--no-reserve", action="store_true")
    parser.add_argument("--no-background", action="store_true")
    parser.add_argument("--threads", action="store_true", help="no helper processes")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    random.seed(args.seed)
    games = await _load_games(args.games * 6, args.seed)
    await maia_engine.start_maia(intra_op_num_threads=1)
    pool = EnginePool(size=args.pool)
    await pool.start()
    timings, done, lags = Timings(), [0], []
    helpers = [asyncio.create_task(_loop_lag(lags))]
    executor = None if args.threads else await ready_executor()
    if not args.no_background:
        positions = [
            node.board() for game in games for node in game.mainline() if node.ply() % 5 == 0
        ]
        helpers += [
            asyncio.create_task(_background(pool, positions, done)) for _ in range(BACKGROUND_QUEUE)
        ]
        await asyncio.sleep(2)
    until = time.monotonic() + args.seconds
    started = time.monotonic()

    async def lane(index: int) -> None:
        # Games one after the other until the time is up; the lanes start staggered.
        for number, game in enumerate(games[index :: args.games]):
            await _play(
                game,
                pool,
                timings,
                until=until,
                turn_seconds=args.turn_seconds,
                offset=0 if number else index * args.turn_seconds / args.games,
                reserve=not args.no_reserve,
                executor=executor,
            )

    await asyncio.gather(*(lane(i) for i in range(args.games)))
    wall = time.monotonic() - started
    for helper in helpers:
        helper.cancel()
    await pool.stop()
    stop_live_executor()

    turns = timings.turns
    in_time = sum(t <= ANSWER_AFTER_S + WAIT_LIMIT_S for t in turns) / len(turns)
    print(
        f"games {args.games}, pool {args.pool}, reserve {not args.no_reserve}, "
        f"background {not args.no_background}, helper processes {not args.threads}, maia "
        f"{maia_engine.is_maia_available()}"
    )
    print(
        f"  turn grade: n {len(turns)}, median {statistics.median(turns):.2f} s, p90 "
        f"{_pct(turns, 0.9):.2f}, p95 {_pct(turns, 0.95):.2f}, max {max(turns):.2f}; "
        f"over 2 s {sum(t > ANSWER_AFTER_S for t in turns)}, failed {timings.failed}"
    )
    print(f"  answered 2 s after the move: {in_time:.1%} graded within 3 s")
    print(
        f"  move grade: median {statistics.median(timings.moves):.2f} s, p95 "
        f"{_pct(timings.moves, 0.95):.2f}"
    )
    print(
        f"  event loop lag: p95 {_pct(lags, 0.95) * 1000:.0f} ms, max {max(lags) * 1000:.0f} ms; "
        f"background searches {done[0] / wall:.1f}/s"
    )
    for took, fen in sorted(timings.slow, reverse=True)[:3]:
        print(f"  slow {took:.2f} s  {fen}")


if __name__ == "__main__":
    asyncio.run(main())
