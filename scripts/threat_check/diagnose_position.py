"""Show how the Threat Check grader reads one analysis-board position (Phase 273, D-68 overlay review).

Takes an analysis-board URL (``/analysis?game_id=N&ply=K``) or a FEN, rebuilds the position the board
shows, and runs the overlay's grading (`threat_overlay._grade`'s steps) on a fresh engine pool, printing
every graded line with the flags that decided it (forced, parry, delay, smaller, kind), what a capture
nets on its own square (`pays`, D-70) and the material search's wins. The engine half is noisy near the stand-out bar, so ``--runs`` repeats the searches to show
whether a verdict is stable.

The URL's ``ply`` is 0-based: the board shows the position after ply + 1 half-moves (``ply=20`` is
after White's 11th move). The game's PGN is read from the dev DB.

Usage:
    uv run python scripts/threat_check/diagnose_position.py 'https://.../analysis?game_id=3257948&ply=28'
    uv run python scripts/threat_check/diagnose_position.py --fen 'r4rk1/p2Q1ppp/...' --runs 3
"""

from __future__ import annotations

import argparse
import asyncio
import io
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

import chess  # noqa: E402
import chess.pgn  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import async_session_maker  # noqa: E402
from app.services.engine import EnginePool  # noqa: E402
from app.services.threat_grader import (  # noqa: E402
    capture_targets,
    is_engine_only,
    null_move_board,
)
from app.services.threat_material import forced_wins_or_shallower  # noqa: E402
from app.services.threat_search import (  # noqa: E402
    grade_with_veto,
    pool_search,
    prove_forced_losses,
    search_null_lines,
    search_player_es,
)

_DEFAULT_RUNS = 1
_ES_DIGITS = 3


async def board_from_url(url: str) -> chess.Board:
    """The position the analysis board shows for `url` (game from the dev DB)."""
    query = parse_qs(urlparse(url).query)
    game_id = int(query["game_id"][0])
    ply = int(query.get("ply", ["-1"])[0])
    async with async_session_maker() as session:
        pgn = (
            await session.execute(text("SELECT pgn FROM games WHERE id = :id"), {"id": game_id})
        ).scalar_one()
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise SystemExit("PGN did not parse")
    board = game.board()
    for move in list(game.mainline_moves())[: ply + 1]:
        board.push(move)
    return board


def _san(board: chess.Board, uci: str) -> str:
    try:
        return board.san(chess.Move.from_uci(uci))
    except ValueError, AssertionError:
        return uci


def _pv_san(board: chess.Board, pv: tuple[str, ...]) -> str:
    walk = board.copy(stack=False)
    out: list[str] = []
    for uci in pv:
        move = chess.Move.from_uci(uci)
        if move not in walk.legal_moves:
            break
        out.append(walk.san(move))
        walk.push(move)
    return " ".join(out)


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.{_ES_DIGITS}f}"


def print_context(board: chess.Board) -> None:
    null_board = null_move_board(board)
    side = "White" if board.turn == chess.WHITE else "Black"
    print(f"FEN: {board.fen()}")
    print(
        f"{side} to move; arrows show what {'Black' if board.turn else 'White'} threatens after a pass."
    )
    player_targets = {chess.square_name(s): g for s, g in capture_targets(board).items()}
    opponent_targets = {chess.square_name(s): g for s, g in capture_targets(null_board).items()}
    print(f"Player's profitable captures now (parry targets): {player_targets or 'none'}")
    print(f"Opponent's profitable captures after the pass: {opponent_targets or 'none'}")


async def grade_once(board: chess.Board, pool: EnginePool, run: int) -> None:
    search = pool_search(pool)
    null_board = null_move_board(board)
    es_before = await search_player_es(board, search)
    lines = await search_null_lines(board, search)
    if es_before is None or lines is None:
        print(f"run {run}: engine failed")
        return
    material = forced_wins_or_shallower(null_board)
    verdict = await grade_with_veto(board, es_before, lines, material, search)
    # Rule round 9: the drill also asks for a threat only the engine sees, when the loss is forced.
    verdict = None if verdict is None else await prove_forced_losses(board, verdict, search)
    if verdict is None:
        print(f"run {run}: engine failed")
        return
    shown = [_san(null_board, m) for m in verdict.moves] if verdict.verdict == "threat" else []
    smaller = [_san(null_board, m) for m in verdict.smaller]
    print(
        f"\nrun {run}: es_before={_fmt(es_before)} verdict={verdict.verdict} "
        f"key={[_san(null_board, m) for m in verdict.moves]} drawn={shown or 'nothing'} "
        f"translucent={smaller or 'nothing'}"
        + (
            ""
            if material.complete
            else " (material search hit its node cap: graded on a shallower one, as the board does)"
        )
    )
    if verdict.verdict == "threat" and is_engine_only(verdict):
        print("  engine-only key without a forced loss: the drill does not ask for it")
    for line in verdict.lines:
        flags = [
            name
            for name, on in (
                ("forced", line.forced),
                ("parry", line.parry),
                ("delay", line.delay),
                ("smaller", line.smaller),
                ("refuted", line.refuted),
            )
            if on
        ]
        print(
            f"  {_san(null_board, line.move):7} {line.kind:6} gain={_fmt(line.gain):6} "
            f"es_after={_fmt(line.es_after):6} material={line.material} pays={line.pays} "
            f"{','.join(flags) or '':14} {_pv_san(null_board, line.pv)}"
        )


async def run(board: chess.Board, runs: int) -> None:
    print_context(board)
    if board.is_check() or board.is_game_over():
        print("In check or game over: the overlay draws nothing.")
        return
    pool = EnginePool(size=1)
    await pool.start()
    try:
        for index in range(1, runs + 1):
            await grade_once(board, pool, index)
    finally:
        await pool.stop()


async def main_async(args: argparse.Namespace) -> None:
    board = chess.Board(args.fen) if args.fen else await board_from_url(args.url)
    await run(board, args.runs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url", nargs="?", help="analysis-board URL with game_id and ply")
    parser.add_argument("--fen", help="a FEN instead of a URL")
    parser.add_argument(
        "--runs", type=int, default=_DEFAULT_RUNS, help="repeat the engine searches"
    )
    args = parser.parse_args()
    if not args.url and not args.fen:
        parser.error("give a URL or --fen")
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
