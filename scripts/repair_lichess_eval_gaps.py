"""Re-analyse finished lichess-eval games that have rows without an eval (DATA-GAPS #31).

A lichess analysis can stop before the game does (after 200 plies, or a few moves before
the end of some short games). Until `eval_apply._lichess_gap_eval` the full pass left those
rows empty for good, and a game below the coverage gate got no flaw rows at all.

The fix covers games analysed from now on. This script runs the same analysis on finished
games: our Stockfish (local pool) searches every position, then the shared
`eval_apply.apply_full_eval` writes the empty rows, missing best moves, flaw rows, flaw
pvs, count columns and accuracy. The PV-line blobs of new flaws are left to the tier-4
lane. Maia flaw values are scored after each game when the Maia model is installed.

Nothing stored is replaced, and that is checked per game before the commit: evals, best
moves, pvs and the lines and tags of existing flaws stay. Existing flaw blobs, Train answer
keys and gem rows were built from the stored best moves, so where the new search prefers
another move, the stored one is kept and its line is searched with the root pinned to it.

One transaction per game, under the per-game write lock the live lanes take. The game's two
completion stamps are cleared and set again inside that transaction, so no worker ever sees
the game as pending. A game with a failed search is rolled back and reported.

Usage (prod needs bin/prod_db_tunnel.sh; run from a checkout with a DB config):
    STOCKFISH_POOL_SIZE=8 uv run python scripts/repair_lichess_eval_gaps.py --db prod --list
    ... --db prod --game-id 2701033 --game-id 2361825 --dry-run   # analyse, then roll back
    ... --db prod --game-id 2701033 --game-id 2361825

`--list` only prints the affected games. Without `--game-id` every listed game is repaired.
"""

import argparse
import asyncio
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chess
import sentry_sdk
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Bootstrap project root so `app.*` imports resolve when running as a script.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import db_url_for_target, settings  # noqa: E402
from app.models.game import Game  # noqa: E402
from app.models.game_flaw import GameFlaw  # noqa: E402
from app.models.game_position import GamePosition  # noqa: E402
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401  (mapper registry)
from app.models.user import User  # noqa: E402
from app.services import engine as engine_service  # noqa: E402
from app.services import maia_engine  # noqa: E402
from app.services.eval_apply import (  # noqa: E402
    _collect_full_ply_targets,
    _FullPlyEvalTarget,
    _game_write_lock_key,
    apply_full_eval,
)
from app.services.maia_flaw_scoring import (  # noqa: E402
    format_maia_backfill_reminder,
    score_game_flaws_after_apply,
)

EngineResult = tuple[int | None, int | None, str | None, str | None]
# One position row: (eval_cp, eval_mate, best_move, pv), the order of EngineResult.
StoredRow = tuple[int | None, int | None, str | None, str | None]
EMPTY_ROW: StoredRow = (None, None, None, None)

# One connection at a time, plus one for Maia's own read session.
DB_CONNECTIONS: int = 2
# Fail the game instead of waiting on a live writer that holds its lock.
LOCK_TIMEOUT_SQL = sa.text("SET LOCAL lock_timeout = '60s'")
# A tunnel drop inside a write transaction would leave it open on prod with the game's locks
# held (2026-12-04, see scripts/repair_lease_skips.py). Postgres ends it after this long.
IDLE_IN_TRANSACTION_TIMEOUT_MS: int = 120_000


@dataclass(frozen=True)
class GameReport:
    """What one game's repair did (or, in a dry run, would do)."""

    game_id: int
    written: bool
    reason: str
    filled: int = 0
    counts_before: tuple[int, int] = (0, 0)
    counts_after: tuple[int, int] = (0, 0)
    flaws_before: int = 0
    flaws_after: int = 0


async def find_gap_games(session: AsyncSession) -> list[int]:
    """Finished non-guest lichess-eval games with an empty row before the final one.

    The row of a mating last move is empty by design and not a gap. A last move that ends
    the game without mate (stalemate) can still be listed; `repair_game` skips it."""
    gp, g = GamePosition, Game
    rows = await session.scalars(
        sa.select(g.id)
        .join(User, User.id == g.user_id)
        .where(
            g.lichess_evals_at.isnot(None),
            g.full_evals_completed_at.isnot(None),
            g.full_pv_completed_at.isnot(None),
            User.is_guest.is_(False),
            sa.exists().where(
                gp.user_id == g.user_id,
                gp.game_id == g.id,
                gp.eval_cp.is_(None),
                gp.eval_mate.is_(None),
                gp.ply < g.ply_count,
                sa.or_(gp.move_san.is_(None), gp.move_san.notlike("%#")),
            ),
        )
        .order_by(g.id)
    )
    return list(rows.all())


async def _stored_rows(session: AsyncSession, game_id: int, user_id: int) -> dict[int, StoredRow]:
    rows = await session.execute(
        sa.select(
            GamePosition.ply,
            GamePosition.eval_cp,
            GamePosition.eval_mate,
            GamePosition.best_move,
            GamePosition.pv,
        ).where(GamePosition.game_id == game_id, GamePosition.user_id == user_id)
    )
    return {ply: (cp, mate, best_move, pv) for ply, cp, mate, best_move, pv in rows.all()}


async def _stored_flaws(session: AsyncSession, game_id: int) -> dict[int, tuple[Any, ...]]:
    """Severity, lines and tags of every flaw row, by ply."""
    rows = await session.execute(
        sa.select(
            GameFlaw.ply,
            GameFlaw.severity,
            GameFlaw.allowed_pv_lines,
            GameFlaw.missed_pv_lines,
            GameFlaw.allowed_tactic_motif,
            GameFlaw.missed_tactic_motif,
        ).where(GameFlaw.game_id == game_id)
    )
    return {r[0]: tuple(r[1:]) for r in rows.all()}


def _only_gaps_filled(
    before: Mapping[int, StoredRow], after: Mapping[int, StoredRow], gaps: set[int]
) -> bool:
    """True when exactly the gap rows gained an eval and no stored value changed (pure)."""
    if before.keys() != after.keys():
        return False
    filled = {ply for ply in before if before[ply][:2] != after[ply][:2]}
    kept = all(
        old is None or old == new
        for ply in before
        for old, new in zip(before[ply][2:], after[ply][2:], strict=True)
    )
    return filled == gaps and kept


async def _counts(session: AsyncSession, game_id: int) -> tuple[int, int]:
    """(mistakes, blunders) from the count columns, both colors."""
    row = (
        await session.execute(
            sa.select(
                sa.func.coalesce(Game.white_mistakes, 0) + sa.func.coalesce(Game.black_mistakes, 0),
                sa.func.coalesce(Game.white_blunders, 0) + sa.func.coalesce(Game.black_blunders, 0),
            ).where(Game.id == game_id)
        )
    ).one()
    return row[0], row[1]


async def _search_one(target: _FullPlyEvalTarget, stored: StoredRow) -> EngineResult:
    """Search one position; keep its stored best move and pv. All None on a failed search."""
    result = await engine_service.evaluate_nodes_multipv2(target.board)
    cp, mate, best_move, pv = result[0], result[1], result[2], result[3]
    stored_best, stored_pv = stored[2], stored[3]
    if cp is None and mate is None:
        return EMPTY_ROW
    if stored_best is not None and stored_best != best_move:
        best_move, pv = stored_best, None
        move = chess.Move.from_uci(stored_best)
        if stored_pv is None and target.board.is_legal(move):
            pinned = await engine_service.evaluate_nodes_with_pv(target.board, root_moves=[move])
            pv = pinned[3] if pinned[2] == stored_best else None
        if stored_pv is None and pv is None:
            return EMPTY_ROW
    return cp, mate, best_move, stored_pv if stored_pv is not None else pv


async def _search(
    targets: Sequence[_FullPlyEvalTarget], stored: dict[int, StoredRow]
) -> dict[int, EngineResult]:
    """Search every target on the local pool. No session may be open (CLAUDE.md)."""
    results = await asyncio.gather(*(_search_one(t, stored.get(t.ply, EMPTY_ROW)) for t in targets))
    return {t.ply: r for t, r in zip(targets, results, strict=True)}


def _ignore_attempt_cap(game_id: int, holes: int, attempts: int, source: str) -> None:
    """Never reached: a game with a hole is rolled back before the cap matters."""
    _ = (game_id, holes, attempts, source)


async def repair_game(
    session_maker: async_sessionmaker[AsyncSession], game_id: int, *, dry_run: bool
) -> GameReport:
    """Analyse one game and write it in one transaction. Rolls back on a dry run, a failed
    search, a game that changed meanwhile, or a changed lichess eval."""
    async with session_maker() as session:
        game = await session.scalar(sa.select(Game).where(Game.id == game_id))
        if game is None:
            return GameReport(game_id, False, "game not found")
        if game.lichess_evals_at is None or game.full_evals_completed_at is None:
            return GameReport(game_id, False, "not a finished lichess-eval game")
        user_id, stamp, pgn = game.user_id, game.full_evals_completed_at, game.pgn
        stored = await _stored_rows(session, game_id, user_id)
        # The hash is only used for the opening cache, which lichess-eval games skip.
        gp_rows = [(ply, 0, row[0], row[1]) for ply, row in stored.items()]
    targets = _collect_full_ply_targets(game_id, pgn, gp_rows, include_terminal=True)
    gaps = {
        t.ply
        for t in targets
        if not t.is_terminal and not t.ends_game and t.eval_cp is None and t.eval_mate is None
    }
    if not gaps:
        return GameReport(game_id, False, "no row without an eval")

    results = await _search(targets, stored)
    if EMPTY_ROW in results.values():
        return GameReport(game_id, False, "a search failed, nothing written")

    async with session_maker() as session:
        await session.execute(LOCK_TIMEOUT_SQL)
        await session.execute(
            sa.text("SELECT pg_advisory_xact_lock(:k)"), {"k": _game_write_lock_key(game_id)}
        )
        if await _stored_rows(session, game_id, user_id) != stored:
            await session.rollback()
            return GameReport(game_id, False, "game changed during the search")
        counts_before = await _counts(session, game_id)
        flaws_before = await _stored_flaws(session, game_id)
        # apply_full_eval drops a result for a finished game (DUPLICATE_SUBMIT), so the
        # stamps are cleared here. It sets them again in this same transaction.
        cleared = await session.execute(
            sa.update(Game)
            .where(Game.id == game_id, Game.full_evals_completed_at == stamp)
            .values(full_evals_completed_at=None, full_pv_completed_at=None)
            .returning(Game.id)
        )
        if cleared.scalar_one_or_none() is None:
            await session.rollback()
            return GameReport(game_id, False, "game changed during the search")
        outcome = await apply_full_eval(
            session,
            game_id=game_id,
            job_id=None,
            targets=targets,
            dedup_map={},
            engine_result_map=results,
            is_lichess_eval_game=True,
            flaw_pv_blobs=None,
            current_attempts=0,
            source="full_eval_drain",
            on_attempt_cap_reached=_ignore_attempt_cap,
            blobs_pending=True,
        )
        if isinstance(outcome, str) or not outcome[1]:
            await session.rollback()
            return GameReport(game_id, False, "a search failed, nothing written")
        session.expire_all()
        flaws_after = await _stored_flaws(session, game_id)
        after = await _stored_rows(session, game_id, user_id)
        if not _only_gaps_filled(stored, after, gaps) or any(
            flaws_after.get(ply) != flaw for ply, flaw in flaws_before.items()
        ):
            await session.rollback()
            return GameReport(game_id, False, "a stored value would change, nothing written")
        counts_after = await _counts(session, game_id)
        if dry_run:
            await session.rollback()
        else:
            await session.commit()
    return GameReport(
        game_id,
        not dry_run,
        "dry run, rolled back" if dry_run else "written",
        filled=len(gaps),
        counts_before=counts_before,
        counts_after=counts_after,
        flaws_before=len(flaws_before),
        flaws_after=len(flaws_after),
    )


async def _score_with_maia(session_maker: async_sessionmaker[AsyncSession], game_id: int) -> bool:
    """Score one written game. Maia is loaded only for this call: with a loaded session
    apply_full_eval would stamp the best-move pass of a game whose candidates this script
    does not compute. Per game, so an interrupted run leaves at most one game unscored."""
    await maia_engine.start_maia()
    try:
        return await score_game_flaws_after_apply(
            session_maker, game_id, targets=None, source="full_eval_drain"
        )
    finally:
        await maia_engine.stop_maia()


async def run(
    session_maker: async_sessionmaker[AsyncSession],
    game_ids: Sequence[int],
    *,
    dry_run: bool,
    db: str,
) -> list[GameReport]:
    """Repair the games one after the other and print one line per game."""
    assert not maia_engine.is_maia_available(), "see _score_with_maia"
    unscored = 0
    reports: list[GameReport] = []
    for game_id in game_ids:
        try:
            report = await repair_game(session_maker, game_id, dry_run=dry_run)
        except Exception as exc:
            # One bad game must not stop the run. No variables in the Sentry message.
            sentry_sdk.set_context("lichess_eval_gaps", {"game_id": game_id})
            sentry_sdk.capture_exception(exc)
            report = GameReport(game_id, False, f"ERROR {type(exc).__name__}: {exc}")
        reports.append(report)
        print(
            f"game {report.game_id}: {report.reason}; rows filled {report.filled}, "
            f"mistakes+blunders {report.counts_before} -> {report.counts_after}, "
            f"flaw rows {report.flaws_before} -> {report.flaws_after}",
            flush=True,
        )
        if report.written and not await _score_with_maia(session_maker, game_id):
            unscored += 1
    reminder = format_maia_backfill_reminder(unscored, db)
    if reminder is not None:
        print(reminder)
    return reports


async def _main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--db", choices=["dev", "benchmark", "prod"], required=True)
    parser.add_argument("--game-id", type=int, action="append", dest="game_ids")
    parser.add_argument("--list", action="store_true", dest="list_only")
    parser.add_argument("--dry-run", action="store_true", help="Analyse, then roll back.")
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
                game_ids = await find_gap_games(session)
        if args.list_only:
            print(f"{len(game_ids)} games: {game_ids}")
            return 0
        await engine_service.start_engine()
        try:
            reports = await run(session_maker, game_ids, dry_run=args.dry_run, db=args.db)
        finally:
            await engine_service.stop_engine()
    finally:
        await db_engine.dispose()
    done = sum(r.filled > 0 for r in reports)
    print(f"{done} of {len(reports)} games {'analysed (dry run)' if args.dry_run else 'repaired'}")
    return 0 if done == len(reports) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
