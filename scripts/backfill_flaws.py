"""Backfill game_flaws materialization for all users (or --user-id).

Recomputes game_flaws for games that have been Stockfish-analyzed. This is
the threshold-change recompute tool (D-09): run it after a severity threshold
change to rebuild all rows, or at rollout to populate game_flaws for existing
users whose games were imported before Phase 108.

The classifier (classify_game_flaws) is the single shared implementation
across every write path (the import hook in eval_drain.py and this script's
own default branch), so materialized flaw severities never drift. The WRITE
SHAPE is not shared, though: this script's own default branch below is a
full delete-then-insert recompute (correct for a threshold change, since it
starts every game from a clean slate), while the live drain and
`--from-repair-table` (Phase 220, CACHEFIX-06) both go through
`eval_apply._classify_and_fill_oracle`'s 4-way diff/upsert, which preserves
blob (`allowed_pv_lines`/`missed_pv_lines`) and tactic-tag columns by
omission. Running the delete-then-insert branch over a repaired game would
wipe months of tier-4 blob work for no reason -- `--from-repair-table` exists
specifically to avoid ever taking that branch for those games.

`--oracle-gap` (quick-task 260927-ajg) targets games whose full eval completed
but whose oracle columns stayed NULL because the coverage gate rejected them at
drain time (e.g. short checkmates before the fix). It reclassifies each one
through the same `_classify_and_fill_oracle` diff/upsert the drain uses, which
writes flaws, oracle counts and accuracy together.

`--stale-flaws` targets analysed games whose game_flaws rows do not follow from
their stored evals: a row the evals do not imply, a missing row, or another
severity (canary k of bin/health_canaries.sql). About 0.8% of the engine games
analysed in June 2026 are in that state: until 2026-07-04 a re-analysis inserted
flaws with ON CONFLICT DO NOTHING and never deleted or updated the rows of the
analysis before. The scan reads four columns of the position rows in batches and
runs the classifier's own per-move pass; a stale game is re-derived through the
same `_classify_and_fill_oracle` diff/upsert. `--completed-from` / `--completed-to`
narrow the scan to a window of full_evals_completed_at.

Batching is MANDATORY given the project's OOM history (CLAUDE.md). Commit
every BACKFILL_GAMES_PER_BATCH games; no asyncio.gather on the same session.

DB target host:port mapping (CLAUDE.md):
    dev:       localhost:5432  (Docker compose flawchess-dev)
    benchmark: localhost:5433  (Docker compose flawchess-benchmark)
    prod:      localhost:15432 (via bin/prod_db_tunnel.sh)

The URL for each target comes from the DATABASE_URL_{DEV,BENCHMARK,PROD} env
vars (.env), resolved via app.core.config.db_url_for_target.

Usage:
    uv run python scripts/backfill_flaws.py --db dev --user-id 28 --dry-run
    uv run python scripts/backfill_flaws.py --db dev --user-id 28
    uv run python scripts/backfill_flaws.py --db benchmark
    uv run python scripts/backfill_flaws.py --db prod
    uv run python scripts/backfill_flaws.py --db dev --from-repair-table
    uv run python scripts/backfill_flaws.py --db prod --oracle-gap --dry-run
    uv run python scripts/backfill_flaws.py --db prod --stale-flaws --dry-run \
        --completed-from 2026-06-01 --completed-to 2026-07-01
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from itertools import groupby
from pathlib import Path
import sentry_sdk
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import load_only

# Bootstrap project root so `app.*` imports resolve when running as a script.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import db_url_for_target, settings  # noqa: E402
from app.models.drill_item import DrillItem  # noqa: E402
from app.models.game import Game  # noqa: E402
from app.models.game_flaw import GameFlaw  # noqa: E402
from app.models.game_position import GamePosition  # noqa: E402

# Game.user_id has a FK to users.id; importing only Game leaves the users table
# unregistered and select(Game...) raises NoReferencedTableError at compile time.
# User in turn declares a relationship to OAuthAccount, so both must be imported.
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401
from app.repositories.flaws_repository import fetch_game_positions_ordered  # noqa: E402
from app.repositories.game_flaws_repository import (  # noqa: E402
    _SEVERITY_INT,
    bulk_insert_game_flaws,
    clear_maia_flaws_completed,
    delete_flaws_for_game,
    flaw_record_to_row,
)
from app.services.eval_apply import (  # noqa: E402
    _classify_and_fill_oracle,
    _game_write_lock_key,
    _load_game_and_positions,
)
from app.services.flaws_service import (  # noqa: E402
    EVAL_COVERAGE_MIN,
    _compute_eval_coverage,
    _run_all_moves_pass,
    classify_game_flaws,
)
from app.services.maia_flaw_scoring import format_maia_backfill_reminder  # noqa: E402
from scripts.opening_cache_repair import run_rederive  # noqa: E402

# No magic numbers (CLAUDE.md rule).
# Commit every N games to keep memory bounded (OOM history — see CLAUDE.md).
BACKFILL_GAMES_PER_BATCH = 100
# --stale-flaws: games per scan batch. A batch is two queries (the position rows, four
# columns each, and the flaw rows) and about 11,000 position rows in memory.
STALE_SCAN_GAMES_PER_BATCH = 200
# --stale-flaws: a progress line every this many batches (5,000 games).
STALE_SCAN_LOG_EVERY_BATCHES = 25
_SEVERITY_MISTAKE = _SEVERITY_INT["mistake"]
_SEVERITY_BLUNDER = _SEVERITY_INT["blunder"]


def _log(msg: str = "") -> None:
    """Print a message prefixed with a UTC timestamp (second precision)."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}")


def _parse_args() -> argparse.Namespace:
    """Parse and validate CLI arguments."""
    parser = argparse.ArgumentParser(description="Backfill game_flaws materialization table")
    parser.add_argument(
        "--db",
        choices=["dev", "benchmark", "prod"],
        required=True,
        help="DB target: dev (localhost:5432), benchmark (localhost:5433), prod (via SSH tunnel).",
    )
    parser.add_argument(
        "--user-id",
        type=int,
        default=None,
        dest="user_id",
        help="Backfill only this user's games (omit to backfill all users).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="Classify and count rows without writing to the database.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process at most this many games (useful for smoke tests).",
    )
    parser.add_argument(
        "--full-evald-only",
        action="store_true",
        dest="full_evald_only",
        help=(
            "Only scan games with full_evals_completed_at set. Targets the flaw-eligible "
            "set directly instead of loading every game's positions (the coverage gate "
            "skips the rest). Use for prod backfills to avoid reading all positions."
        ),
    )
    parser.add_argument(
        "--from-repair-table",
        action="store_true",
        dest="from_repair_table",
        help=(
            "Phase 220 CACHEFIX-06: reclassify exactly the 'pending' games in "
            "opening_cache_repair_games, through scripts/opening_cache_repair.py's "
            "run_rederive (the single rederive implementation, blob-preserving "
            "4-way diff/upsert). Never enters this script's own delete-then-insert "
            "branch. --user-id is not compatible with this flag (the repair table "
            "already scopes the game set)."
        ),
    )
    parser.add_argument(
        "--oracle-gap",
        action="store_true",
        dest="oracle_gap",
        help=(
            "Quick 260927-ajg: reclassify games with full_evals_completed_at set but "
            "NULL oracle columns, through the drain's blob-preserving "
            "_classify_and_fill_oracle (writes flaws + oracle counts + accuracy). "
            "Games still below the coverage gate are skipped. Combines with --user-id, "
            "--limit and --dry-run."
        ),
    )
    parser.add_argument(
        "--stale-flaws",
        action="store_true",
        dest="stale_flaws",
        help=(
            "Re-derive analysed games whose game_flaws rows do not follow from their "
            "stored evals (a row the evals do not imply, a missing row, another "
            "severity), through the drain's blob-preserving _classify_and_fill_oracle. "
            "Combines with --user-id, --limit, --dry-run, --completed-from and "
            "--completed-to."
        ),
    )
    parser.add_argument(
        "--completed-from",
        type=date.fromisoformat,
        default=None,
        dest="completed_from",
        help="--stale-flaws only: scan games with full_evals_completed_at on or after this UTC date.",
    )
    parser.add_argument(
        "--completed-to",
        type=date.fromisoformat,
        default=None,
        dest="completed_to",
        help="--stale-flaws only: scan games with full_evals_completed_at before this UTC date.",
    )
    args = parser.parse_args()
    if sum([args.from_repair_table, args.oracle_gap, args.stale_flaws]) > 1:
        parser.error("--from-repair-table, --oracle-gap and --stale-flaws exclude each other")
    if (args.completed_from or args.completed_to) and not args.stale_flaws:
        parser.error("--completed-from and --completed-to need --stale-flaws")
    return args


async def _rederive_oracle_gap_game(
    session_maker: async_sessionmaker[AsyncSession], game_id: int, dry_run: bool
) -> tuple[bool, bool]:
    """Reclassify one oracle-gap game in its own transaction, under the same
    per-game advisory lock the drain takes. Returns (filled, maia_unstamped):
    filled is False when the game is still GameNotAnalyzed (expected: genuinely
    sparse evals), True when it was (or, in dry-run, would be) filled;
    maia_unstamped is True when the reclassify cleared the game's Maia stamp (D-09)."""
    async with session_maker() as session:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _game_write_lock_key(game_id)},
        )
        loaded = await _load_game_and_positions(session, game_id)
        if loaded is None:
            return False, False
        game, positions = loaded
        if game.white_blunders is not None:
            return False, False  # filled concurrently by the drain since selection
        if "reason" in classify_game_flaws(game, positions):
            return False, False
        if dry_run:
            return True, False
        maia_unstamped = await _classify_and_fill_oracle(
            session, game_id, {}, flaw_pv_blobs=None, blobs_pending=True
        )
        await session.commit()
        return True, maia_unstamped


async def run_oracle_gap(
    *,
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int | None,
    dry_run: bool,
    limit: int | None,
    db: str,
) -> tuple[int, int, int]:
    """Re-derive every oracle-gap game. Returns (filled, skipped, errors).

    Prints the D-11 Maia backfill reminder when the reclassify cleared any stamp."""
    async with session_maker() as session:
        stmt = select(Game.id).where(
            Game.full_evals_completed_at.isnot(None),
            Game.white_blunders.is_(None),
            Game.ply_count.isnot(None),
        )
        if user_id is not None:
            stmt = stmt.where(Game.user_id == user_id)
        stmt = stmt.order_by(Game.id)
        if limit is not None:
            stmt = stmt.limit(limit)
        game_ids = list((await session.execute(stmt)).scalars().all())

    _log(f"Oracle-gap candidates: {len(game_ids)}")
    filled = skipped = errors = maia_unstamped_total = 0
    for i, game_id in enumerate(game_ids, start=1):
        try:
            ok, maia_unstamped = await _rederive_oracle_gap_game(session_maker, game_id, dry_run)
        except Exception as exc:
            # Per-game errors must not abort the run. No variables in the message.
            sentry_sdk.set_context("oracle_gap_rederive", {"game_id": game_id})
            sentry_sdk.capture_exception(exc)
            _log(f"  ERROR: rederive failed for game_id={game_id}: {exc}")
            errors += 1
            continue
        if ok:
            filled += 1
        else:
            skipped += 1
        maia_unstamped_total += int(maia_unstamped)
        if i % BACKFILL_GAMES_PER_BATCH == 0:
            _log(f"  {i}/{len(game_ids)} games: {filled} filled, {skipped} skipped")

    verb = "would fill" if dry_run else "filled"
    _log(
        f"Oracle gap done: {verb} {filled}, skipped (still not analyzed) {skipped}, errors {errors}"
    )
    reminder = format_maia_backfill_reminder(maia_unstamped_total, db)
    if reminder is not None:
        _log(reminder)
    return filled, skipped, errors


@dataclass(frozen=True)
class _StaleGame:
    """One game whose game_flaws rows differ from what its stored evals imply."""

    game_id: int
    user_id: int
    missing: tuple[int, ...]  # plies the evals imply a flaw on, without a row
    extra: tuple[int, ...]  # plies with a row the evals do not imply
    other_severity: tuple[int, ...]  # plies with a row of another severity
    downgraded: tuple[int, ...]  # subset of other_severity: a stored blunder that is a mistake


@dataclass
class _StaleTotals:
    """Running totals of a --stale-flaws run."""

    scanned: int = 0
    not_analyzed: int = 0
    stale_games: int = 0
    missing: int = 0
    extra: int = 0
    other_severity: int = 0
    drill_items_on_extra: int = 0
    drill_items_on_downgraded: int = 0
    rederived: int = 0
    maia_unstamped: int = 0
    errors: int = 0


def _implied_flaw_severities(positions: list[GamePosition]) -> dict[int, int] | None:
    """{ply: stored severity int} of the flaws `classify_game_flaws` emits for these rows.

    None when the game is GameNotAnalyzed (the classifier's coverage gate). Runs the
    classifier's own gate and per-move pass, so the scan cannot hold another rule than
    the write; it skips what the scan does not need (the PGN replay, the tactic
    detector, the tags). Reads ply, eval_cp, eval_mate and move_san only.
    `test_implied_severities_match_the_classifier` holds the two together.
    """
    if _compute_eval_coverage(positions) < EVAL_COVERAGE_MIN:
        return None
    implied: dict[int, int] = {}
    for ply, (_mover, severity, _es_before, _es_after) in _run_all_moves_pass(positions).items():
        if severity in ("mistake", "blunder"):
            implied[ply] = _SEVERITY_INT[severity]
    return implied


def _diff_stale_game(
    game_id: int, user_id: int, implied: Mapping[int, int], stored: Mapping[int, int]
) -> _StaleGame | None:
    """Compare the implied flaws with the stored rows. None when they agree."""
    missing = tuple(sorted(implied.keys() - stored.keys()))
    extra = tuple(sorted(stored.keys() - implied.keys()))
    other = tuple(sorted(p for p in implied.keys() & stored.keys() if implied[p] != stored[p]))
    if not (missing or extra or other):
        return None
    downgraded = tuple(
        p for p in other if stored[p] == _SEVERITY_BLUNDER and implied[p] == _SEVERITY_MISTAKE
    )
    return _StaleGame(game_id, user_id, missing, extra, other, downgraded)


async def _scan_stale_batch(
    session: AsyncSession, batch: Sequence[tuple[int, int]]
) -> tuple[list[_StaleGame], int]:
    """Find the stale games among `batch` ((game_id, user_id) pairs).

    Returns (stale games, number of games that are GameNotAnalyzed). Read-only.
    """
    game_ids = [game_id for game_id, _ in batch]
    # Both primary keys lead with user_id. A game id belongs to one user, so the two IN
    # lists return exactly the batch's rows.
    user_ids = sorted({user_id for _, user_id in batch})
    position_rows = (
        await session.scalars(
            select(GamePosition)
            .options(load_only(GamePosition.eval_cp, GamePosition.eval_mate, GamePosition.move_san))
            .where(GamePosition.user_id.in_(user_ids), GamePosition.game_id.in_(game_ids))
            .order_by(GamePosition.game_id, GamePosition.ply)
        )
    ).all()
    positions_by_game = {
        game_id: list(rows) for game_id, rows in groupby(position_rows, key=lambda p: p.game_id)
    }
    stored_by_game: dict[int, dict[int, int]] = {}
    flaw_rows = await session.execute(
        select(GameFlaw.game_id, GameFlaw.ply, GameFlaw.severity).where(
            GameFlaw.user_id.in_(user_ids), GameFlaw.game_id.in_(game_ids)
        )
    )
    for game_id, ply, severity in flaw_rows.all():
        stored_by_game.setdefault(game_id, {})[ply] = severity

    stale: list[_StaleGame] = []
    not_analyzed = 0
    for game_id, user_id in batch:
        implied = _implied_flaw_severities(positions_by_game.get(game_id, []))
        if implied is None:
            not_analyzed += 1
            continue
        diff = _diff_stale_game(game_id, user_id, implied, stored_by_game.get(game_id, {}))
        if diff is not None:
            stale.append(diff)
    return stale, not_analyzed


async def _count_drill_items(session: AsyncSession, keys: Sequence[tuple[int, int, int]]) -> int:
    """Number of drill_items rows on these (user_id, game_id, ply) flaw keys.

    drill_items has no foreign key to game_flaws (app/models/drill_item.py): an item
    whose flaw row is deleted stays and drops out at serve time. The dry run counts
    them so the operator knows how many puzzles a write run takes away.
    """
    if not keys:
        return 0
    result = await session.execute(
        select(func.count())
        .select_from(DrillItem)
        .where(tuple_(DrillItem.user_id, DrillItem.game_id, DrillItem.ply).in_(keys))
    )
    return result.scalar_one()


async def _rederive_stale_game(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> bool:
    """Re-derive one stale game in its own transaction, under the per-game advisory
    lock the drain takes. Returns True when the reclassify cleared the Maia stamp."""
    async with session_maker() as session:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _game_write_lock_key(game_id)},
        )
        maia_unstamped = await _classify_and_fill_oracle(
            session, game_id, {}, flaw_pv_blobs=None, blobs_pending=True
        )
        await session.commit()
        return maia_unstamped


async def _rederive_stale_games(
    session_maker: async_sessionmaker[AsyncSession],
    stale: Sequence[_StaleGame],
    totals: _StaleTotals,
) -> None:
    """Write step of a batch: one transaction per stale game, errors counted per game."""
    for game in stale:
        try:
            maia_unstamped = await _rederive_stale_game(session_maker, game.game_id)
        except Exception as exc:
            # Per-game errors must not abort the run. No variables in the message.
            sentry_sdk.set_context("stale_flaws_rederive", {"game_id": game.game_id})
            sentry_sdk.capture_exception(exc)
            _log(f"  ERROR: rederive failed for game_id={game.game_id}: {exc}")
            totals.errors += 1
            continue
        totals.rederived += 1
        totals.maia_unstamped += int(maia_unstamped)


async def _stale_candidates(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int | None,
    limit: int | None,
    completed_from: date | None,
    completed_to: date | None,
) -> list[tuple[int, int]]:
    """(game_id, user_id) of every analysed game in scope, by game id."""
    stmt = select(Game.id, Game.user_id).where(Game.full_evals_completed_at.isnot(None))
    if user_id is not None:
        stmt = stmt.where(Game.user_id == user_id)
    if completed_from is not None:
        start = datetime.combine(completed_from, time.min, tzinfo=timezone.utc)
        stmt = stmt.where(Game.full_evals_completed_at >= start)
    if completed_to is not None:
        end = datetime.combine(completed_to, time.min, tzinfo=timezone.utc)
        stmt = stmt.where(Game.full_evals_completed_at < end)
    stmt = stmt.order_by(Game.id)
    if limit is not None:
        stmt = stmt.limit(limit)
    async with session_maker() as session:
        return [(game_id, owner_id) for game_id, owner_id in (await session.execute(stmt)).all()]


def _log_stale_summary(totals: _StaleTotals, dry_run: bool, db: str) -> None:
    _log("")
    _log("Stale-flaws scan done:")
    _log(f"  Games scanned: {totals.scanned}")
    _log(f"  Games skipped (not analyzed): {totals.not_analyzed}")
    _log(f"  Stale games: {totals.stale_games}")
    _log(f"  Flaws the stored evals imply and no row: {totals.missing}")
    _log(f"  Flaw rows the stored evals do not imply: {totals.extra}")
    _log(f"  Flaw rows with another severity: {totals.other_severity}")
    _log(f"  Drill items on rows the evals do not imply: {totals.drill_items_on_extra}")
    _log(f"  Drill items on blunders that are mistakes: {totals.drill_items_on_downgraded}")
    if dry_run:
        _log(f"  Would re-derive: {totals.stale_games} games (dry run, nothing written)")
    else:
        _log(f"  Re-derived: {totals.rederived} games, errors: {totals.errors}")
    reminder = format_maia_backfill_reminder(totals.maia_unstamped, db)
    if reminder is not None:
        _log(reminder)


async def run_stale_flaws(
    *,
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int | None,
    dry_run: bool,
    limit: int | None,
    db: str,
    completed_from: date | None = None,
    completed_to: date | None = None,
) -> _StaleTotals:
    """Find the games whose flaw rows do not follow from their evals and re-derive them.

    The scan and the write of a batch run back to back, so a game the drain re-analyses
    in between is at most re-derived once more (the diff/upsert is idempotent; its Maia
    stamp is cleared for nothing). A dry run only scans. Prints one line per stale game.
    """
    candidates = await _stale_candidates(
        session_maker, user_id, limit, completed_from, completed_to
    )
    _log(f"Stale-flaws candidates (analysed games in scope): {len(candidates)}")
    totals = _StaleTotals()
    for batch_no, start in enumerate(range(0, len(candidates), STALE_SCAN_GAMES_PER_BATCH), 1):
        batch = candidates[start : start + STALE_SCAN_GAMES_PER_BATCH]
        async with session_maker() as session:
            stale, not_analyzed = await _scan_stale_batch(session, batch)
            totals.drill_items_on_extra += await _count_drill_items(
                session, [(g.user_id, g.game_id, ply) for g in stale for ply in g.extra]
            )
            totals.drill_items_on_downgraded += await _count_drill_items(
                session, [(g.user_id, g.game_id, ply) for g in stale for ply in g.downgraded]
            )
        totals.scanned += len(batch)
        totals.not_analyzed += not_analyzed
        totals.stale_games += len(stale)
        for game in stale:
            totals.missing += len(game.missing)
            totals.extra += len(game.extra)
            totals.other_severity += len(game.other_severity)
            _log(
                f"  stale game_id={game.game_id} user_id={game.user_id} "
                f"missing={list(game.missing)} extra={list(game.extra)} "
                f"severity={list(game.other_severity)}"
            )
        if not dry_run:
            await _rederive_stale_games(session_maker, stale, totals)
        if batch_no % STALE_SCAN_LOG_EVERY_BATCHES == 0:
            _log(f"  {totals.scanned}/{len(candidates)} games scanned, {totals.stale_games} stale")
    _log_stale_summary(totals, dry_run, db)
    return totals


async def run_backfill(
    *,
    db: str,
    user_id: int | None,
    dry_run: bool,
    limit: int | None,
    full_evald_only: bool = False,
    from_repair_table: bool = False,
    oracle_gap: bool = False,
    stale_flaws: bool = False,
    completed_from: date | None = None,
    completed_to: date | None = None,
    session_maker: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    """Run the game_flaws backfill.

    Args:
        db: DB target string ("dev", "benchmark", "prod").
        user_id: Scope backfill to this user's games (None = all users).
        dry_run: If True, classify and count but do NOT write or commit.
        limit: Maximum number of games to process (None = no limit).
        full_evald_only: If True, scan only games with full_evals_completed_at
            set — the flaw-eligible set. Avoids loading positions for the ~95%
            of games that lack full-game evals (prod-load-friendly).
        from_repair_table: Phase 220 CACHEFIX-06 — when True, delegates entirely
            to `scripts.opening_cache_repair.run_rederive` (the single rederive
            implementation) and returns WITHOUT ever reaching this function's
            own delete-then-insert branch below, which would destroy blob and
            tactic-tag columns for a repaired game.
        oracle_gap: Quick 260927-ajg -- when True, delegates to `run_oracle_gap`
            (drain-shaped diff/upsert of flaws + oracle + accuracy) and returns
            without reaching the delete-then-insert branch below.
        stale_flaws: when True, delegates to `run_stale_flaws` (scan for games whose
            flaw rows do not follow from their evals, then the same diff/upsert) and
            returns without reaching the delete-then-insert branch below.
        completed_from: `stale_flaws` only, lower bound (UTC date, inclusive) on
            full_evals_completed_at.
        completed_to: `stale_flaws` only, upper bound (UTC date, exclusive).
        session_maker: Injectable session factory for testing. When None,
            a real engine is created from db_url_for_target(db).
    """
    if from_repair_table:
        # Thin delegating wrapper (CACHEFIX-06's "no second classifier call
        # site"): scripts/opening_cache_repair.py owns the one rederive
        # implementation. --user-id has no meaning here (the repair table
        # already scopes the game set); --full-evald-only is a no-op for the
        # same reason.
        await run_rederive(db=db, dry_run=dry_run, limit=limit, session_maker=session_maker)
        return

    # Initialize Sentry for error tracking in scripts
    if settings.SENTRY_DSN:
        sentry_sdk.init(dsn=settings.SENTRY_DSN, environment=settings.ENVIRONMENT)

    if session_maker is None:
        url = db_url_for_target(db)
        engine = create_async_engine(url, pool_pre_ping=True)
        session_maker = async_sessionmaker(engine, expire_on_commit=False)

    if oracle_gap:
        await run_oracle_gap(
            session_maker=session_maker, user_id=user_id, dry_run=dry_run, limit=limit, db=db
        )
        return

    if stale_flaws:
        await run_stale_flaws(
            session_maker=session_maker,
            user_id=user_id,
            dry_run=dry_run,
            limit=limit,
            db=db,
            completed_from=completed_from,
            completed_to=completed_to,
        )
        return

    target_label = f"user {user_id}" if user_id is not None else "all users"
    _log(f"Backfill target: {target_label}")
    _log(f"Mode: {'--dry-run (no writes)' if dry_run else 'write'}")
    _log(f"Batch size: {BACKFILL_GAMES_PER_BATCH} games per commit")
    if full_evald_only:
        _log("Scope: full-eval'd games only (full_evals_completed_at IS NOT NULL)")
    if limit:
        _log(f"Limit: {limit} games")

    # ------------------------------------------------------------------
    # Phase 1: Load all candidate game IDs (analyzed games with eval_cp
    # coverage sufficient for classify_game_flaws to work).
    # We rely on classify_game_flaws's own EVAL_COVERAGE_MIN gate —
    # games with insufficient coverage return GameNotAnalyzed and are skipped.
    # ------------------------------------------------------------------
    async with session_maker() as session:
        stmt = select(Game.id, Game.user_id)
        if user_id is not None:
            stmt = stmt.where(Game.user_id == user_id)
        if full_evald_only:
            # Restrict to flaw-eligible games (full-game evals present). The
            # classify coverage gate still skips any below EVAL_COVERAGE_MIN.
            stmt = stmt.where(Game.full_evals_completed_at.isnot(None))
        # Order deterministically for resumability and progress logging
        stmt = stmt.order_by(Game.id)
        if limit is not None:
            stmt = stmt.limit(limit)
        result = await session.execute(stmt)
        game_rows = list(result.all())

    total_games = len(game_rows)
    _log(f"Games to process: {total_games}")

    if total_games == 0:
        _log("Nothing to do.")
        return

    # ------------------------------------------------------------------
    # Phase 2: Process in batches of BACKFILL_GAMES_PER_BATCH.
    # Each game: delete existing rows → classify → insert new rows.
    # Commit per chunk (OOM-safe, idempotent for threshold-change reruns).
    # ------------------------------------------------------------------
    total_flaws_written = 0
    total_skipped = 0
    total_errors = 0
    total_maia_unstamped = 0

    for batch_start in range(0, total_games, BACKFILL_GAMES_PER_BATCH):
        batch = game_rows[batch_start : batch_start + BACKFILL_GAMES_PER_BATCH]
        batch_num = batch_start // BACKFILL_GAMES_PER_BATCH + 1
        total_batches = (total_games + BACKFILL_GAMES_PER_BATCH - 1) // BACKFILL_GAMES_PER_BATCH

        async with session_maker() as session:
            batch_flaws = 0

            for game_id_val, game_user_id in batch:
                # Load game ORM object + ordered positions (sequential — no asyncio.gather)
                game_result = await session.execute(select(Game).where(Game.id == game_id_val))
                game_obj = game_result.scalar_one_or_none()
                if game_obj is None:
                    total_errors += 1
                    continue

                positions = await fetch_game_positions_ordered(
                    session, game_id=game_id_val, user_id=game_user_id
                )

                try:
                    result_val = classify_game_flaws(game_obj, positions)
                except Exception as exc:
                    # Per-game errors must not abort the run (T-108-15 mitigation).
                    # No variables in the message — Sentry context carries the IDs.
                    sentry_sdk.set_context(
                        "game_flaws_backfill",
                        {"game_id": game_id_val, "user_id": game_user_id},
                    )
                    sentry_sdk.capture_exception(exc)
                    _log(
                        f"  ERROR: classify failed for game_id={game_id_val} "
                        f"user_id={game_user_id}: {exc}"
                    )
                    total_errors += 1
                    continue

                # GameNotAnalyzed: skip silently (no eval coverage).
                # TypedDict is a plain dict at runtime; discriminate on "reason" key
                # (isinstance(result_val, GameNotAnalyzed) raises TypeError at runtime).
                if "reason" in result_val:
                    total_skipped += 1
                    continue

                # After the "reason" guard, result_val is narrowed to list[FlawRecord].
                flaw_list = result_val

                if dry_run:
                    batch_flaws += len(flaw_list)
                    total_flaws_written += len(flaw_list)
                    continue

                try:
                    # Delete-then-insert = idempotent recompute (threshold-change safe).
                    # T-108-13 mitigation: delete scoped to (game_id, user_id).
                    await delete_flaws_for_game(session, game_id=game_id_val, user_id=game_user_id)
                    rows = [
                        flaw_record_to_row(
                            user_id=game_user_id,
                            game_id=game_id_val,
                            flaw=flaw,
                        )
                        for flaw in flaw_list
                    ]
                    await bulk_insert_game_flaws(session, rows)
                    # Delete-then-insert wipes the Maia values together with the rows
                    # (RESEARCH Pitfall 4), so the stamp must go too or the Maia backfill
                    # would skip this game forever (D-09).
                    if await clear_maia_flaws_completed(session, game_id_val):
                        total_maia_unstamped += 1
                    batch_flaws += len(rows)
                    total_flaws_written += len(rows)
                except Exception as exc:
                    # Write errors: capture, skip this game, continue batch.
                    sentry_sdk.set_context(
                        "game_flaws_backfill_write",
                        {"game_id": game_id_val, "user_id": game_user_id},
                    )
                    sentry_sdk.capture_exception(exc)
                    _log(
                        f"  ERROR: write failed for game_id={game_id_val} "
                        f"user_id={game_user_id}: {exc}"
                    )
                    total_errors += 1
                    continue

            if not dry_run:
                await session.commit()

        _log(
            f"Batch {batch_num}/{total_batches}: "
            f"{len(batch)} games, {batch_flaws} flaw rows "
            f"({'dry-run' if dry_run else 'written'})"
        )

    _log("")
    _log("Backfill complete:")
    _log(f"  Games processed: {total_games - total_errors}")
    _log(f"  Games skipped (no analysis): {total_skipped}")
    _log(f"  Errors: {total_errors}")
    _log(f"  Flaw rows {'counted' if dry_run else 'written'}: {total_flaws_written}")
    reminder = format_maia_backfill_reminder(total_maia_unstamped, db)
    if reminder is not None:
        _log(reminder)


if __name__ == "__main__":
    asyncio.run(run_backfill(**vars(_parse_args())))
