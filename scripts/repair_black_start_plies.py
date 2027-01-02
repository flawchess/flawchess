"""Renumber the games that start with Black to move and queue them for a new analysis.

DATA-GAPS #35, Phase 293 (D-18). Until the fix, such a game had its plies stored from 0, so
every reader took Black's moves for White's: both players' mistakes were not found and
accuracy went to the wrong player. Shifting the plies is not enough, because flaws, tags,
accuracy and lines were all computed from the swapped colors.

So each game goes back to what a fresh import leaves: the position rows are built again from
the stored PGN by the import's own code (first ply 1), and everything the analysis derived is
removed (flaws, best-move rows, counts, accuracy, stamps). The normal lanes then analyse it as
they would a new game. Games that had a full analysis get a queue job at TIER_REPAIR, after the
users' own requests, so they do not wait for the idle lottery. Until the workers have done
them, those games show as not analysed.

Left alone and reported: a game whose stored rows do not match its PGN, one with lichess evals,
one with a Train puzzle (its ply is referenced), and one that a worker may be analysing right now
(run the script again later). The workers' idle picks leave no mark in the database, and results
are matched by ply, so a submit that lands after the renumbering would be stored one ply off. A
game that an idle lane can pick (analysis or best moves not done yet, or done within the last
hour: picks are not exclusive) therefore counts as being analysed. None of these exist on prod (2027-01-02).

One transaction per game, under the per-game write lock of the live lanes. A repaired game has
no row 0, which is how it is recognised: the script can be stopped and run again at any time.

Needs the Phase 293 backend on the target: an older one would number the games from 0 again.

Usage (prod needs bin/prod_db_tunnel.sh; run from a checkout with a DB config):
    uv run python scripts/repair_black_start_plies.py --db prod             # dry run
    uv run python scripts/repair_black_start_plies.py --db prod --limit 5 --write
    uv run python scripts/repair_black_start_plies.py --db prod --write

Without --write the same checks run in READ ONLY transactions and nothing is locked.
"""

import argparse
import asyncio
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Final, Literal

import sentry_sdk
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Bootstrap project root so `app.*` imports resolve when running as a script.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import db_url_for_target, settings  # noqa: E402
from app.models.drill_item import DrillItem  # noqa: E402
from app.models.eval_jobs import TIER_REPAIR, EvalJob  # noqa: E402
from app.models.game import Game  # noqa: E402
from app.models.game_best_move import GameBestMove  # noqa: E402
from app.models.game_flaw import GameFlaw  # noqa: E402
from app.models.game_position import GamePosition  # noqa: E402
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401  (mapper registry)
from app.models.user import User  # noqa: E402
from app.repositories import game_repository  # noqa: E402
from app.services.eval_apply import _game_write_lock_key  # noqa: E402
from app.services.import_service import _collect_covered_game_ids  # noqa: E402
from app.services.ply_numbering import (  # noqa: E402
    BLACK_START_PLY,
    WHITE_START_PLY,
    first_ply_from_fen,
)
from app.services.zobrist import GameProcessingResult, process_game_pgn  # noqa: E402

DB_CONNECTIONS: Final[int] = 1
# Fail the game instead of waiting on a live writer that holds its lock.
LOCK_TIMEOUT_SQL = sa.text("SET LOCAL lock_timeout = '30s'")
READ_ONLY_SQL = sa.text("SET TRANSACTION READ ONLY")
# A tunnel drop inside a write transaction would leave it open on prod with the game's locks
# held (2026-12-04, see scripts/repair_lease_skips.py). Postgres ends it after this long.
IDLE_IN_TRANSACTION_TIMEOUT_MS: Final[int] = 60_000
ACTIVE_JOB_STATUSES: Final[tuple[str, ...]] = ("pending", "leased")
EXAMPLES_SHOWN: Final[int] = 5

# What an analysis adds to a games row, and what a fresh import has there instead.
# tests/scripts/test_repair_black_start_plies.py compares every column with a fresh import.
RESET_COLUMNS: Final[dict[str, int | None]] = {
    **{
        f"{color}_{name}": None
        for color in ("white", "black")
        for name in ("accuracy", "acpl", "inaccuracies", "mistakes", "blunders")
    },
    "full_evals_completed_at": None,
    "full_pv_completed_at": None,
    "best_moves_completed_at": None,
    "maia_flaws_completed_at": None,
    "facepalm_spread_completed_at": None,
    "facepalm_line_completed_at": None,
    "facepalm_pre_completed_at": None,
    "facepalm_reply_completed_at": None,
    "blobs_completed_at": None,
    "full_eval_attempts": 0,
    "entry_eval_lease_expiry": None,
    "entry_eval_leased_by": None,
}

# Longer than any worker takes for one game.
IDLE_LEASE_MAX_AGE: Final = timedelta(hours=1)

Outcome = Literal[
    "repaired",
    "already numbered from 1",
    "game not found",
    "SKIPPED: has lichess evals",
    "SKIPPED: a Train puzzle points at it",
    "SKIPPED: analysis running, run again later",
    "SKIPPED: stored rows differ from the PGN",
    "ERROR",
]


@dataclass(frozen=True)
class GameReport:
    game_id: int
    outcome: Outcome
    positions: int = 0
    flaws_removed: int = 0
    best_moves_removed: int = 0
    queued: bool = False


async def find_games(session: AsyncSession) -> list[int]:
    """Games from a Black-to-move start whose rows still begin at ply 0."""
    rows = await session.scalars(
        sa.select(Game.id)
        .where(
            Game.initial_fen.like("% b %"),
            sa.exists().where(
                GamePosition.user_id == Game.user_id,
                GamePosition.game_id == Game.id,
                GamePosition.ply == WHITE_START_PLY,
            ),
        )
        .order_by(Game.id)
    )
    return list(rows.all())


async def _stored_moves(session: AsyncSession, game: Game) -> list[tuple[int, int, str | None]]:
    rows = await session.execute(
        sa.select(GamePosition.ply, GamePosition.full_hash, GamePosition.move_san)
        .where(GamePosition.game_id == game.id, GamePosition.user_id == game.user_id)
        .order_by(GamePosition.ply)
    )
    return [(ply, full_hash, san) for ply, full_hash, san in rows.all()]


def _is_same_game_one_ply_later(
    stored: Sequence[tuple[int, int, str | None]], rebuilt: GameProcessingResult
) -> bool:
    """True when the new rows are the stored ones, each one ply later (pure)."""
    return [(ply + BLACK_START_PLY, full_hash, san) for ply, full_hash, san in stored] == [
        (p["ply"], p["full_hash"], p["move_san"]) for p in rebuilt["plies"]
    ]


async def _may_be_leased(session: AsyncSession, game: Game) -> bool:
    """Whether a worker can hold this game without a queue job that says so."""
    now = datetime.now(timezone.utc)
    if game.entry_eval_lease_expiry is not None and game.entry_eval_lease_expiry > now:
        return True
    if game.full_evals_completed_at is not None:
        # The idle best-move lane (tier 4b) picks analysed games, guests' too, until the second
        # stamp is set. Its late rows would survive the new analysis: nothing deletes them.
        stamps = (game.full_evals_completed_at, game.best_moves_completed_at)
        return any(stamp is None or stamp > now - IDLE_LEASE_MAX_AGE for stamp in stamps)
    # The idle lane never picks a guest's game.
    return not await session.scalar(sa.select(User.is_guest).where(User.id == game.user_id))


async def _blocker(session: AsyncSession, game: Game) -> Outcome | None:
    if game.lichess_evals_at is not None:
        return "SKIPPED: has lichess evals"
    if await session.scalar(sa.select(sa.exists().where(DrillItem.game_id == game.id))):
        return "SKIPPED: a Train puzzle points at it"
    if await _may_be_leased(session, game):
        return "SKIPPED: analysis running, run again later"
    active = sa.exists().where(EvalJob.game_id == game.id, EvalJob.status.in_(ACTIVE_JOB_STATUSES))
    if await session.scalar(sa.select(active)):
        return "SKIPPED: analysis running, run again later"
    return None


async def _count(
    session: AsyncSession, model: type[GameFlaw] | type[GameBestMove], game_id: int
) -> int:
    statement = sa.select(sa.func.count()).select_from(model).where(model.game_id == game_id)
    return await session.scalar(statement) or 0


async def _write_fresh_import(
    session: AsyncSession, game: Game, rebuilt: GameProcessingResult
) -> None:
    """Rows and columns as `import_service._flush_batch` leaves them for a new game."""
    await session.execute(sa.delete(GameFlaw).where(GameFlaw.game_id == game.id))
    await session.execute(sa.delete(GameBestMove).where(GameBestMove.game_id == game.id))
    await session.execute(
        sa.delete(GamePosition).where(
            GamePosition.game_id == game.id, GamePosition.user_id == game.user_id
        )
    )
    await game_repository.bulk_insert_positions(
        session, [{**ply, "game_id": game.id, "user_id": game.user_id} for ply in rebuilt["plies"]]
    )
    covered = _collect_covered_game_ids([(game.id, game.pgn, list(rebuilt["plies"]))])
    values: dict[str, Any] = {
        **RESET_COLUMNS,
        "ply_count": rebuilt["ply_count"],
        "evals_completed_at": datetime.now(timezone.utc) if covered else None,
    }
    if rebuilt["result_fen"] is not None:
        values["result_fen"] = rebuilt["result_fen"]
    await session.execute(sa.update(Game).where(Game.id == game.id).values(**values))


async def _wants_queue_job(session: AsyncSession, game: Game) -> bool:
    """Only a game that had a full analysis. Guests are left to the entry lane, as before."""
    is_guest = await session.scalar(sa.select(User.is_guest).where(User.id == game.user_id))
    return game.full_evals_completed_at is not None and is_guest is False


async def _queue_analysis(session: AsyncSession, game: Game) -> None:
    await session.execute(
        pg_insert(EvalJob)
        .values(tier=TIER_REPAIR, user_id=game.user_id, game_id=game.id, status="pending")
        .on_conflict_do_nothing(
            index_elements=["game_id"], index_where=sa.text("status IN ('pending', 'leased')")
        )
    )


async def repair_game(session: AsyncSession, game_id: int, *, write: bool) -> GameReport:
    """Renumber one game and clear its analysis, or only say what that would do.

    The caller ends the transaction."""
    find_game = sa.select(Game).where(Game.id == game_id)
    if write:
        await session.execute(LOCK_TIMEOUT_SQL)
        await session.execute(
            sa.text("SELECT pg_advisory_xact_lock(:k)"), {"k": _game_write_lock_key(game_id)}
        )
        find_game = find_game.with_for_update()
    else:
        await session.execute(READ_ONLY_SQL)
    game = await session.scalar(find_game)
    if game is None:
        return GameReport(game_id, "game not found")
    stored = await _stored_moves(session, game)
    is_black_start = first_ply_from_fen(game.initial_fen) == BLACK_START_PLY
    if not is_black_start or not stored or stored[0][0] != WHITE_START_PLY:
        return GameReport(game_id, "already numbered from 1")
    blocker = await _blocker(session, game)
    if blocker is not None:
        return GameReport(game_id, blocker)
    rebuilt = process_game_pgn(game.pgn)
    if rebuilt is None or not _is_same_game_one_ply_later(stored, rebuilt):
        return GameReport(game_id, "SKIPPED: stored rows differ from the PGN")

    report = GameReport(
        game_id,
        "repaired",
        positions=len(rebuilt["plies"]),
        flaws_removed=await _count(session, GameFlaw, game_id),
        best_moves_removed=await _count(session, GameBestMove, game_id),
        queued=await _wants_queue_job(session, game),
    )
    if write:
        await _write_fresh_import(session, game, rebuilt)
        if report.queued:
            await _queue_analysis(session, game)
    return report


async def run(
    session_maker: async_sessionmaker[AsyncSession], game_ids: Sequence[int], *, write: bool
) -> list[GameReport]:
    reports: list[GameReport] = []
    for game_id in game_ids:
        try:
            async with session_maker() as session:
                report = await repair_game(session, game_id, write=write)
                await session.commit()
        except Exception as exc:
            # One bad game must not stop the run. No variables in the Sentry message.
            sentry_sdk.set_context("black_start_repair", {"game_id": game_id})
            sentry_sdk.capture_exception(exc)
            print(f"game {game_id}: {type(exc).__name__}: {exc}", flush=True)
            report = GameReport(game_id, "ERROR")
        reports.append(report)
    return reports


def format_report(reports: Sequence[GameReport], *, write: bool) -> str:
    """One line per outcome with example ids, then the totals (pure)."""
    lines = []
    for outcome, count in Counter(r.outcome for r in reports).most_common():
        examples = [r.game_id for r in reports if r.outcome == outcome][:EXAMPLES_SHOWN]
        lines.append(f"{count:5}  {outcome}  (e.g. {', '.join(map(str, examples))})")
    lines.append(
        f"positions rebuilt {sum(r.positions for r in reports)}, "
        f"flaw rows removed {sum(r.flaws_removed for r in reports)}, "
        f"best-move rows removed {sum(r.best_moves_removed for r in reports)}, "
        f"queued for analysis {sum(r.queued for r in reports)}"
    )
    lines.append("WRITTEN" if write else "DRY RUN: read only, nothing was changed")
    return "\n".join(lines)


async def _main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--db", choices=["dev", "benchmark", "prod"], required=True)
    parser.add_argument("--game-id", type=int, action="append", dest="game_ids")
    parser.add_argument("--limit", type=int, help="Only the first N games.")
    parser.add_argument("--write", action="store_true", help="Commit. Without it: a dry run.")
    args = parser.parse_args()
    if settings.SENTRY_DSN:
        sentry_sdk.init(dsn=settings.SENTRY_DSN, environment=settings.ENVIRONMENT)
    db_engine = create_async_engine(
        db_url_for_target(args.db),
        pool_size=DB_CONNECTIONS,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={
            "server_settings": {
                "idle_in_transaction_session_timeout": str(IDLE_IN_TRANSACTION_TIMEOUT_MS)
            }
        },
    )
    session_maker = async_sessionmaker(db_engine, expire_on_commit=False)
    try:
        game_ids: list[int] = args.game_ids or []
        if not game_ids:
            async with session_maker() as session:
                game_ids = await find_games(session)
        game_ids = game_ids[: args.limit]
        print(f"{args.db}: {len(game_ids)} games", flush=True)
        reports = await run(session_maker, game_ids, write=args.write)
    finally:
        await db_engine.dispose()
    print(format_report(reports, write=args.write))
    done = {"repaired", "already numbered from 1"}
    return 0 if all(r.outcome in done for r in reports) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
