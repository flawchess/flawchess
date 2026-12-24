"""Entry-ply eval drain coroutine (the import-time lane).

This module owns the in-process background coroutine that evaluates entry plies
for games whose `evals_completed_at IS NULL`. Stockfish work runs here instead of
in the hot import lane (which caused 20-40 s held transactions and OOM kills), in
a dedicated background loop with short, well-bounded transactions.

Key architectural invariant:
    asyncio.gather() over engine_service.evaluate() MUST run OUTSIDE any open
    AsyncSession scope. Per CLAUDE.md hard rule: AsyncSession is not safe for
    concurrent use from multiple coroutines, and holding a session open during
    multi-position fan-out is the structural OOM driver.

Session discipline per tick:
    1. _pick_pending_game_ids: short read tx, then CLOSE.
    2. _load_pgns_for_games: short read tx, then CLOSE.
    3. asyncio.gather (no session open).
    4. Write session: open LATE, UPDATEs + commit, CLOSE.

Drain policy:
    Engine (None, None) marks game complete — no permanent retry loop.
    LIFO id-DESC pick, batch size 10.
    No per-user fairness at current scale.
    Idle sleep 5s when queue empty.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import asyncpg
import chess
import sentry_sdk
import sqlalchemy as sa
from sqlalchemy import TextClause, select, text, update
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import async_session_maker
from app.models.eval_jobs import TIER_BESTMOVE_BACKFILL, TIER_BLOB_BACKFILL
from app.models.game import Game
from app.models.game_position import DEDUP_MAX_PLY, GamePosition
from app.models.import_job import ImportJob
from app.models.opening_position_eval import OpeningPositionEval
from app.repositories.game_repository import users_with_no_pending_evals_or_imports
from app.schemas.eval_remote import MAX_SUBMIT_EVALS, FlawBlobLeasePosition, FlawBlobSubmitEval
from app.services import engine as engine_service
from app.services import maia_engine
from app.services import percentile_compute_registry

# The shared write-path primitives live in eval_apply.py.
# Several are re-imported here purely for backward compatibility with existing
# `from app.services.eval_drain import <symbol>` references in tests/scripts (they
# are re-bound names, not re-definitions — the implementation lives in eval_apply.py
# only) — noqa: F401 marks the ones this module's own code does not call directly.
from app.services.eval_apply import (
    MAX_EVAL_ATTEMPTS,  # noqa: F401 — backward-compat re-export (tests)
    _FullPlyEvalTarget,
    _apply_full_eval_results,  # noqa: F401 — backward-compat re-export (tests/scripts)
    _assemble_flaw_blobs_from_submit,  # noqa: F401 — backward-compat re-export (tests)
    _assemble_one_line_blob,  # noqa: F401 — backward-compat re-export (tests)
    _build_best_move_candidates,
    _build_bestmove_lease_positions,
    _build_flaw_blob_lease_positions,
    flaw_blob_lease_part,
    _build_flaw_multipv2_blobs,
    _build_line_blobs,  # noqa: F401 — backward-compat re-export (tests)
    _classify_with_overlay,
    _collect_full_ply_targets,
    _eval_of_position_map,
    _fetch_dedup_evals,
    has_unanalyzable_root,
    _mark_best_moves_completed,
    _reconstruct_pos_eval,
    _signal_flaw_completion,
    _stamp_best_moves_completed_directly,
    _upsert_best_move_rows,
    _walk_pv_boards,  # noqa: F401 — backward-compat re-export (scripts)
    apply_flaw_blob_results,
    apply_full_eval,
    cached_pv_usable,
    commit_unless_game_deleted,
    pv_ply_count,
    stamp_flaw_blob_sentinels,
)

# The entry-ply (import-time) collection/write/classify primitives live in
# eval_entry.py (none of them open their own session -- see eval_entry.py's module
# docstring). run_eval_drain (below) calls them; the names carrying an F401 ignore
# directive are re-imported purely for backward compatibility with existing
# `from app.services.eval_drain import <symbol>` references in tests.
from app.services.eval_entry import (
    _EntryPlyEvalTarget,  # noqa: F401 — backward-compat re-export (tests)
    _apply_entry_eval_results,
    _claim_entry_eval_games,
    _classify_and_insert_flaws,
    _collect_endgame_span_eval_targets,  # noqa: F401 — backward-compat re-export (tests)
    _collect_eval_targets_from_db,
    _collect_midgame_eval_targets,  # noqa: F401 — backward-compat re-export (tests)
    _mark_evals_completed,
)
from app.services import blob_claim_lease
from app.services.eval_queue_service import WORKER_ID_SERVER_POOL, claim_eval_job
from app.services.eval_utils import (
    derive_is_lichess_eval_game,
    eval_cp_to_expected_score,
    eval_mate_to_expected_score,
)
from app.services.maia_flaw_scoring import score_game_flaws_after_apply
from app.services.user_benchmark_percentiles_service import compute_stage_b

logger = logging.getLogger(__name__)

# Same broad exception tuple as import_service.py to catch
# all connection-class errors raised by the asyncpg dialect during a
# Postgres restart. Copied verbatim (modulo module context).
_RETRIABLE_DB_OUTAGE_ERRORS: tuple[type[BaseException], ...] = (
    OperationalError,
    InterfaceError,
    DBAPIError,
    asyncpg.exceptions.CannotConnectNowError,
    asyncpg.exceptions.ConnectionDoesNotExistError,
    asyncpg.exceptions.InterfaceError,
    asyncpg.exceptions.PostgresConnectionError,
    ConnectionRefusedError,
    ConnectionResetError,
    OSError,
)

_DRAIN_BATCH_SIZE = 10  # LIFO id-DESC pick size
_DRAIN_IDLE_SLEEP_SECONDS = 5  # poll interval when queue empty

# Chunk the resweep_holed_games re-arm UPDATE so the documented
# unbounded "sweep all" prod path can't re-arm the entire holed backlog (~558k
# games) in one IN(...) statement/transaction — that would materialize the full
# id list as bind params (risking the parameter limit) and flip every game back
# into the tier-3 candidate pool simultaneously. Each chunk commits independently;
# the small-N path (count <= this size) is a single statement + single commit.
_RESWEEP_UPDATE_CHUNK_SIZE = 1000

# The app runs resweep_holed_games itself once a day (below), so no operator has to
# remember to run scripts/resweep_holed_games.py.
# 24 hours, expressed the same way as the guest-cleanup analog
# (_GUEST_CLEANUP_INTERVAL_SECONDS, app/services/guest_cleanup_service.py).
_RESWEEP_INTERVAL_SECONDS = 24 * 60 * 60

# Bug fix (2026-12-24): the loop slept the full interval before its first run, and every
# restart begins that wait again. With several releases a day prod is rarely up for 24 hours,
# so the daily sweep was skipped for days. One hour keeps it clear of app boot. A game that
# keeps failing in the engine can now be re-armed after each restart, not only once a day.
_RESWEEP_FIRST_DELAY_SECONDS = 60 * 60

# A burst guard on the drain and the volunteer fleet, NOT a correctness
# device — the daily cadence above picks up any remainder next tick. Chosen well
# above _RESWEEP_UPDATE_CHUNK_SIZE so a single day's sweep is rarely chunked.
_RESWEEP_TICK_LIMIT = 5000

# Dedup only in the opening region.
# Aliased from the model constant (single source of truth) so this
# boundary can never drift from the ply <= N predicate of the
# ix_gp_full_hash_opening partial index — drifting above it would silently
# stop dedup lookups from using the index.
_DEDUP_MAX_PLY: int = DEDUP_MAX_PLY

# FLAWCHESS-5Q: the all-fail circuit breaker (see
# _full_drain_tick) needs at least this many engine targets before "every call
# failed" is read as a pool outage. With ONE target (a 2-ply game whose plies
# both dedup-hit the opening cache leaves only the terminal donor for the
# engine) a single transient failure is indistinguishable from an outage; the
# per-position mark-and-continue path (hole, stamp withheld, attempts += 1,
# re-picked next tick) already handles that case without a Sentry event.
FULL_DRAIN_BREAKER_MIN_TARGETS: int = 2

# Under post-move storage, the game-ending move row (ply = max_ply - 1) stores
# the eval of the terminal game-over position, which is legitimately unevaluable. This
# offset defines "the game-ending move sits 1 ply before the maximum stored ply", used
# in the resweep predicate to exclude it from the hole definition (ply < ply_count - 1).
_GAME_ENDING_PLY_OFFSET: int = 1

# ─── Opening eval cache population gate (single source of truth) ───

# OPENING_CACHE_BACKFILL_SQL is the canonical INSERT…SELECT that populates
# opening_position_eval from our-engine game_positions evals.  It is the single
# source of the cache-population gate, shared by:
#   - scripts/archive/backfill_opening_eval_cache.py  (one-time idempotent backfill, archived), and
#   - tests/services/test_full_eval_drain.py  (gate-equivalence tests for
#     _fetch_dedup_evals — run this SQL before calling _fetch_dedup_evals so the
#     gate is exercised at its actual enforcement site).
#
# Gate predicates:
#   full_evals_completed_at IS NOT NULL — our-engine evals only
#   lichess_evals_at IS NULL            — exclude lichess %eval sources
#   eval_cp IS NOT NULL OR eval_mate IS NOT NULL — donor row must have an eval
#   nxt.ply <= :dedup_max_ply           — opening region only
# Idempotent: ON CONFLICT (full_hash) DO NOTHING.
#
# `SELECT DISTINCT ON` with no ORDER
# BY picks an ARBITRARY donor row per position — Postgres is free to return
# whichever candidate its scan happens to visit first. The 2026-06-17 backfill ran
# this SQL unordered and enshrined whatever donor the planner visited first per
# position, some of them stale/wrong-position legacy evals. `ORDER BY
# nxt.full_hash, g.full_evals_completed_at DESC, cur.pv IS NULL` makes the choice
# deterministic: newest-evaluated donor wins, and at equal timestamps a
# pv-bearing donor wins over a pv-less one (`false` sorts before `true`). Do not
# simplify this ordering away — it is the fix, not incidental tidiness.
#
# The INSERT gains an explicit `confirmed = false` — any
# backfilled row is a candidate (one source: this backfill's own donor row), never
# confirmed. Only the release-2 migration's status-derived marking or a genuine
# second independent game can confirm a row; the backfill itself is exactly the
# kind of single-source write that started the poisoning this phase fixes.
OPENING_CACHE_BACKFILL_SQL: TextClause = text(
    """
    INSERT INTO opening_position_eval (full_hash, eval_cp, eval_mate, best_move, confirmed)
    SELECT DISTINCT ON (nxt.full_hash)
           nxt.full_hash,
           cur.eval_cp,
           cur.eval_mate,
           nxt.best_move,
           false
    FROM   game_positions cur
    JOIN   game_positions nxt
           ON  nxt.game_id = cur.game_id
           AND nxt.ply     = cur.ply + 1
    JOIN   games g
           ON  g.id = cur.game_id
    WHERE  nxt.ply <= :dedup_max_ply
      AND  g.full_evals_completed_at IS NOT NULL
      AND  g.lichess_evals_at IS NULL
      AND  (cur.eval_cp IS NOT NULL OR cur.eval_mate IS NOT NULL)
    ORDER BY nxt.full_hash, g.full_evals_completed_at DESC, cur.pv IS NULL
    ON CONFLICT (full_hash) DO NOTHING
    """
)

# ─── Two-source confirmation constants ───

# Two-source agreement tolerance in EXPECTED-SCORE units, never a fixed
# centipawn cut — a fixed cp cut is wrong twice over (100cp at +600 changes
# nothing while 55cp at equality is an inaccuracy boundary). Comparisons always go
# through eval_cp_to_expected_score / eval_mate_to_expected_score
# (app/services/eval_utils.py), never centipawns directly.
#
# Value is the PROD-MEASURED confirm_floor from the opening-cache repair's
# calibrate stage (p99 of the 1M-node delta against a known-clean stored
# value), rounded UP to a readable precision:
#   confirm_floor = 0.029419322, calibration_n = 500,
#   calibrated 2026-09-10 11:47:37Z, Stockfish 18.
# Must be a module constant, never a runtime lookup into
# opening_cache_repair_progress — the app cannot depend on that row existing
# (the benchmark DB, dev, and the test DB all lack it).
OPENING_CACHE_AGREE_MAX_SCORE_DELTA: float = 0.03

# How many times a candidate must disagree with a second source before
# Sentry fires — 2, not 1. A p99 floor means roughly 1% of honest second
# sources look like disagreements; over 2.6M positions a per-event signal
# would be ~26k Sentry events for nothing. Two CONSECUTIVE misses on the same
# position is the misalignment signature.
_DISAGREEMENT_SENTRY_THRESHOLD: int = 2

# Process-local memo for the Stockfish version string.
# get_stockfish_version() (app/services/engine.py) opens and quits its own UCI
# connection — calling it on every opening-region cache write (every tick,
# every atomic submit) would open a fresh subprocess connection per write.
# Memoized once per worker process; a mid-process Stockfish upgrade is not
# picked up until restart, which is acceptable (the engine process already
# restarts on every deploy).
_cached_engine_version: str | None = None


async def _get_cached_engine_version() -> str | None:
    """Resolve and memoize the Stockfish version string for this process."""
    global _cached_engine_version
    if _cached_engine_version is None:
        _cached_engine_version = await engine_service.get_stockfish_version()
    return _cached_engine_version


# ─── Entry-ply remote-fan-out lease constants ───

# Short TTL — entry-ply batches are only seconds of work (50 games × 2-3 plies
# × ~90ms ÷ N cores). Must be well under the 120s full-ply LEASE_TTL_SECONDS.
# 15–30s is the sensible range; 20s is the midpoint with comfortable margin.
ENTRY_LEASE_TTL_SECONDS: int = 20

# Starting knob: how many games to hand to one remote worker per batch.
# Tune once the worker is live and throughput is measured.
ENTRY_LEASE_BATCH_SIZE: int = 50

# Starting knob: minimum backlog depth before /entry-lease invites remote workers.
# The existence probe uses OFFSET = THRESHOLD - 1 (OFFSET is 0-indexed).
# Below this depth the server pool handles the tail solo.
ENTRY_LEASE_BACKLOG_THRESHOLD: int = 300


async def _any_active_import_or_entry_ply_pending(session: AsyncSession) -> bool:
    """True if the full drain should yield to higher-priority work.

    Returns True when:
    (a) any import_job with status IN ('pending', 'in_progress') exists, OR
    (b) any game with evals_completed_at IS NULL exists (entry-ply drain backlog).
    Both checks use existing partial indexes and are sub-millisecond.
    """
    active_import = await session.scalar(
        select(sa.func.count())
        .select_from(ImportJob)
        .where(ImportJob.status.in_(["pending", "in_progress"]))
    )
    if active_import:
        return True
    entry_ply_pending = await session.scalar(
        select(sa.func.count()).select_from(Game).where(Game.evals_completed_at.is_(None)).limit(1)
    )
    return bool(entry_ply_pending)


# ---------------------------------------------------------------------------
# Entry-ply lease claim. These helpers stay here rather than in eval_entry.py:
# they open their own internal session via async_session_maker, and this is the
# ONLY caller of that binding in the entry-ply lane; keeping it local avoids a
# second module (eval_entry.py) whose own async_session_maker binding every
# existing test/script session-patch would need to learn about, for zero
# behavioral benefit (both _pick_pending_game_ids and _load_pgns_for_games are
# consumed exclusively by run_eval_drain, which also lives in this module).
# ---------------------------------------------------------------------------


async def _pick_pending_game_ids(limit: int) -> list[int]:
    """Open a short read-then-commit session, claim up to *limit* pending game IDs,
    stamp their entry-eval lease, and close.

    A lease claim via _claim_entry_eval_games so the
    server pool and remote workers strictly partition the same import (no double-eval).
    LIFO by id DESC (newest import first).

    The lease is committed before drain work begins so it is durable before the engine
    gather runs (mirror of claim_eval_job's commit-then-release discipline in
    eval_queue_service.py). The lease ends naturally when _mark_evals_completed stamps
    evals_completed_at; a crash is reclaimed by ENTRY_LEASE_TTL_SECONDS expiry.

    Note: UPDATE … RETURNING does not guarantee row order, so we sort DESC to preserve
    the LIFO contract for callers (the set of claimed games is correct by SKIP LOCKED;
    only the list ordering needs an explicit sort here).
    """
    async with async_session_maker() as session:
        game_ids = await _claim_entry_eval_games(
            session, WORKER_ID_SERVER_POOL, limit, ENTRY_LEASE_TTL_SECONDS
        )
        await session.commit()
    return sorted(game_ids, reverse=True)


async def _load_pgns_for_games(game_ids: Sequence[int]) -> list[tuple[int, str]]:
    """Open a short session, load (id, pgn) rows for the given game IDs, close."""
    async with async_session_maker() as session:
        result = await session.execute(select(Game.id, Game.pgn).where(Game.id.in_(game_ids)))
        return [(row[0], row[1]) for row in result.all()]


# ---------------------------------------------------------------------------
# Entry-ply drain coroutine + DB-backed target collection
# ---------------------------------------------------------------------------


async def _eval_drain_tick() -> None:
    """One tick of the entry-ply drain.

    Split out of run_eval_drain to mirror _full_drain_tick, so the
    loop stays thin enough to carry a per-tick Sentry isolation scope and so
    the body stops nesting past CLAUDE.md's hard limit of 4.
    """
    # Step 1: pick batch (short read tx, then close session).
    # LIFO id-DESC, batch size = _DRAIN_BATCH_SIZE.
    game_ids = await _pick_pending_game_ids(limit=_DRAIN_BATCH_SIZE)
    if not game_ids:
        await asyncio.sleep(_DRAIN_IDLE_SLEEP_SECONDS)
        return

    # Step 2: load PGNs (short read tx, then close session).
    game_pgn_rows = await _load_pgns_for_games(game_ids)
    pgn_map = {gid: pgn for gid, pgn in game_pgn_rows}

    # Step 3: load GamePosition metadata and derive eval targets
    # (separate short read session, then close).
    async with async_session_maker() as read_session:
        eval_targets = await _collect_eval_targets_from_db(read_session, game_ids, pgn_map)

    # Step 4: fan out engine evaluations.
    # CLAUDE.md hard rule: asyncio.gather must NEVER run inside an AsyncSession scope
    if eval_targets:
        eval_results: Sequence[tuple[int | None, int | None]] = await asyncio.gather(
            *(engine_service.evaluate(t.board) for t in eval_targets)
        )
    else:
        eval_results = []

    # All-fail circuit breaker (mirrors _full_drain_tick): when EVERY engine call in a
    # non-empty batch failed, the cause is overwhelmingly a dead
    # engine pool (all workers permanently failed after restart
    # attempts — see the corrected EnginePool docstring in engine.py),
    # not a position problem. Stamping evals_completed_at here would
    # silently convert a transient pool outage into permanent
    # complete-but-unevaluated games. Gate on `eval_targets` non-empty
    # (not `game_ids`) so the legitimate zero-eval-target case
    # (test_engine_none_marks_complete) still stamps complete. Leave the lease to expire via its
    # ENTRY_LEASE_TTL_SECONDS TTL (the same reclaim mechanism
    # test_idempotent_on_simulated_crash already relies on) rather
    # than an explicit UPDATE.
    if eval_targets and all(cp is None and mt is None for cp, mt in eval_results):
        sentry_sdk.set_context(
            "eval", {"game_id_count": len(game_ids), "failed_ply_count": len(eval_targets)}
        )
        sentry_sdk.set_tag("source", "eval_drain")
        sentry_sdk.capture_message(
            "entry-drain: all engine evals failed for batch — leaving pending",
            level="warning",
        )
        await asyncio.sleep(_DRAIN_IDLE_SLEEP_SECONDS)
        return

    # Step 5: open session LATE, write all UPDATEs in one short tx.
    # Session opens only AFTER gather completes — write window is <100 ms.
    async with async_session_maker() as session:
        if eval_targets:
            await _apply_entry_eval_results(session, eval_targets, list(eval_results))
        # Classify + bulk-insert game_flaws for all
        # just-evaluated games. Runs AFTER _apply_entry_eval_results so eval_cp
        # is available for classification, and BEFORE _mark_evals_completed
        # so flaw rows commit atomically with the eval results.
        # Sequential, no asyncio.gather (CLAUDE.md hard rule).
        await _classify_and_insert_flaws(session, game_ids)
        # Mark all picked games done regardless of eval success/failure.
        # engine.evaluate() returning (None, None) is treated as
        # "evaluated — engine failed for this position, leave row NULL"
        # — no permanent retry loop.
        await _mark_evals_completed(session, game_ids)
        await session.commit()

    # Stage B fires for users whose pending-eval
    # count just transitioned to zero. Group just-drained game_ids by user_id,
    # then in ONE aggregated query filter to users whose
    # pending-eval count is now zero AND no active import_job exists (the
    # Stage B gate). Without the active-import guard, Stage B fires multiple
    # times as eval batches drain mid-import, producing transient intermediate
    # values on the chip.
    # Fresh read session: never share the eval-write session across coroutines.
    async with async_session_maker() as read_session:
        user_id_rows = await read_session.execute(
            select(Game.user_id).distinct().where(Game.id.in_(game_ids))
        )
        affected_user_ids = [row[0] for row in user_id_rows.all()]
        if affected_user_ids:
            zero_pending = await users_with_no_pending_evals_or_imports(
                read_session, affected_user_ids
            )
            for uid in zero_pending:
                # Mark BEFORE scheduling so the 3s
                # readiness poll can't observe pending==0 and unlock Tier 2
                # in the window before compute_stage_b starts writing rows.
                percentile_compute_registry.mark(uid)
                asyncio.create_task(compute_stage_b(uid))


async def run_eval_drain() -> None:
    """Continuously evaluate entry plies for games with evals_completed_at IS NULL.

    Entry-ply drain coroutine.

    Picks _DRAIN_BATCH_SIZE game IDs (LIFO by id DESC), loads PGNs from DB,
    derives entry-ply targets via GamePosition metadata, fans out asyncio.gather
    OUTSIDE any session scope (CLAUDE.md: AsyncSession not safe for concurrent use),
    then opens a short write-window session for the combined UPDATEs.

    Crash-safe: if the process dies before commit, all picked games remain
    evals_completed_at IS NULL and are re-picked on the next tick. At most a
    few seconds of eval CPU is repeated (idempotent).

    Exception handling (three-tier):
    - asyncio.CancelledError: propagates (lifespan shutdown contract).
    - _RETRIABLE_DB_OUTAGE_ERRORS: sleep + continue (Postgres restart mid-tick).
    - Exception: log + capture + continue.

    Wired in app/main.py lifespan alongside run_periodic_reaper.
    """
    while True:
        # Per-tick isolation scope -- a background loop must never
        # write to the shared lifespan scope (AsyncioIntegration is not
        # enabled; see app/main.py's create_task comment for why). Encloses
        # the whole try/except: the except clauses below also call
        # set_tag/capture_exception and would otherwise keep leaking.
        with sentry_sdk.isolation_scope():
            try:
                await _eval_drain_tick()
            except asyncio.CancelledError:
                # Lifespan shutdown — propagate without retry (the same cancellation
                # contract as import_service.py: CancelledError is BaseException,
                # neither except clause below catches it).
                raise
            except _RETRIABLE_DB_OUTAGE_ERRORS as exc:
                # Postgres restart mid-tick: log + short sleep, then re-poll.
                # Games remain evals_completed_at IS NULL and will be re-picked.
                logger.warning("eval_drain: DB outage, retrying in %ds", _DRAIN_IDLE_SLEEP_SECONDS)
                sentry_sdk.set_tag("source", "eval_drain")
                sentry_sdk.capture_exception(exc)
                await asyncio.sleep(_DRAIN_IDLE_SLEEP_SECONDS)
            except Exception:
                logger.exception("eval_drain: unexpected error — continuing")
                sentry_sdk.set_tag("source", "eval_drain")
                sentry_sdk.capture_exception()
                await asyncio.sleep(_DRAIN_IDLE_SLEEP_SECONDS)


@dataclass(slots=True)
class _ExistingCacheRow:
    """One opening_position_eval row as read before this batch's writes — the
    snapshot both the partition decision and the optimistic-concurrency WHERE
    guard in the write helpers are built from."""

    eval_cp: int | None
    eval_mate: int | None
    pv: str | None
    confirmed: bool
    source_game_id: int | None


@dataclass(slots=True)
class _InsertWrite:
    full_hash: int
    eval_cp: int | None
    eval_mate: int | None
    best_move: str | None
    pv: str | None


@dataclass(slots=True)
class _PromoteWrite:
    full_hash: int
    pv: str | None
    expected_source: int | None


@dataclass(slots=True)
class _ReplaceWrite:
    full_hash: int
    eval_cp: int | None
    eval_mate: int | None
    best_move: str | None
    pv: str | None
    expected_source: int | None
    old_eval_cp: int | None
    old_eval_mate: int | None


@dataclass(slots=True)
class _HealWrite:
    """A pv-only heal of a confirmed (or same-source) row. expected_pv is the pv the
    partition decision was made against: the UPDATE only lands while the row still holds
    exactly that pv (optimistic guard, so two lanes racing on one hash cannot overwrite a
    pv another lane just healed)."""

    full_hash: int
    pv: str
    expected_pv: str | None


@dataclass(slots=True)
class _CacheWriteBuckets:
    """A batch of freshly-computed opening evals, partitioned by what write each one
    needs. See `_partition_cache_writes`'s docstring for the
    four buckets' meaning."""

    insert: list[_InsertWrite] = field(default_factory=list)
    heal: list[_HealWrite] = field(default_factory=list)
    promote: list[_PromoteWrite] = field(default_factory=list)
    replace: list[_ReplaceWrite] = field(default_factory=list)


def _cache_values_agree(
    existing_cp: int | None,
    existing_mate: int | None,
    new_cp: int | None,
    new_mate: int | None,
) -> bool:
    """Two sources agree iff mate/non-mate status matches AND the
    expected-score delta is at or below OPENING_CACHE_AGREE_MAX_SCORE_DELTA — the
    comparison is `<=`, so a delta exactly at the constant promotes (agree_boundary).

    Always measured in expected-score units via eval_cp_to_expected_score /
    eval_mate_to_expected_score with user_color="white" on both sides: the cache is
    keyed by position, not by any user, so "white" is a fixed, arbitrary-but-consistent
    perspective — the delta between two white-perspective scores is identical no
    matter which perspective both sides use, as long as both use the SAME one.
    """
    if (existing_mate is not None) != (new_mate is not None):
        return False
    if existing_mate is not None and new_mate is not None:
        existing_score = eval_mate_to_expected_score(existing_mate, "white")
        new_score = eval_mate_to_expected_score(new_mate, "white")
        return abs(new_score - existing_score) <= OPENING_CACHE_AGREE_MAX_SCORE_DELTA
    if existing_cp is None or new_cp is None:
        return False
    existing_score = eval_cp_to_expected_score(existing_cp, "white")
    new_score = eval_cp_to_expected_score(new_cp, "white")
    return abs(new_score - existing_score) <= OPENING_CACHE_AGREE_MAX_SCORE_DELTA


def _cached_pv_heals(existing_pv: str | None, incoming_pv: str | None) -> bool:
    """True when a stored pv is unusable (NULL or shorter than CACHED_PV_MIN_PLIES) and
    the incoming pv is strictly longer in plies. A usable stored pv is never replaced, an
    equal or shorter incoming pv never heals. The rule's thresholds live in eval_apply."""
    return not cached_pv_usable(existing_pv) and pv_ply_count(incoming_pv) > pv_ply_count(
        existing_pv
    )


def _partition_cache_writes(
    cache_rows: list[tuple[int, int | None, int | None, str | None, str | None]],
    existing_by_hash: dict[int, _ExistingCacheRow],
    source_game_id: int,
) -> _CacheWriteBuckets:
    """Partition a batch of freshly-computed opening evals into write buckets
    Pure — no I/O — split out of
    _upsert_opening_cache so both halves stay under CLAUDE.md's nesting-depth/LOC
    limits.

    insert: no existing row for this full_hash yet — a brand-new candidate.
    heal: existing row is confirmed, OR its source_game_id equals this
        batch's source_game_id (the self-promotion guard — a re-drained or
        resubmitted game is the same source, not a second one). The one permitted
        mutation in either case is replacing an unusable pv (NULL or shorter than
        CACHED_PV_MIN_PLIES) with a strictly longer one from this write; eval_cp,
        eval_mate, best_move and the confirmation columns never change.
    promote: unconfirmed, a genuinely different source, and the two values agree
        within OPENING_CACHE_AGREE_MAX_SCORE_DELTA — becomes confirmed.
    replace: unconfirmed, a genuinely different source, and the two values disagree
        — the candidate's value is replaced wholesale and disagreements increments.
    """
    buckets = _CacheWriteBuckets()
    for full_hash, cp, mate, bm, pv in cache_rows:
        existing = existing_by_hash.get(full_hash)
        if existing is None:
            buckets.insert.append(_InsertWrite(full_hash, cp, mate, bm, pv))
            continue
        same_source = existing.source_game_id == source_game_id
        if existing.confirmed or same_source:
            # Bug-fix: confirmed rows kept truncated 1-2 ply lines forever because only a
            # NULL pv could be filled. A strictly longer incoming pv now heals a short
            # one too (via _cached_pv_heals); a usable pv is never touched.
            if pv is not None and _cached_pv_heals(existing.pv, pv):
                buckets.heal.append(_HealWrite(full_hash, pv, existing.pv))
            continue
        if _cache_values_agree(existing.eval_cp, existing.eval_mate, cp, mate):
            kept_pv = (
                pv
                if existing.pv is None or (pv is not None and len(pv) > len(existing.pv))
                else existing.pv
            )
            buckets.promote.append(_PromoteWrite(full_hash, kept_pv, existing.source_game_id))
        else:
            buckets.replace.append(
                _ReplaceWrite(
                    full_hash,
                    cp,
                    mate,
                    bm,
                    pv,
                    existing.source_game_id,
                    existing.eval_cp,
                    existing.eval_mate,
                )
            )
    return buckets


def _capture_opening_cache_disagreement(
    *,
    full_hash: int,
    old_eval_cp: int | None,
    old_eval_mate: int | None,
    new_eval_cp: int | None,
    new_eval_mate: int | None,
    disagreements: int,
    new_game_id: int,
    previous_game_id: int | None,
) -> None:
    """Fires exactly once per position, on the write that takes
    `disagreements` from 1 to 2 — two CONSECUTIVE misses on the same position, the
    misalignment signature, not the expected ~1% p99-floor rate of a single honest
    disagreement. Fixed message string for Sentry grouping (CLAUDE.md: never embed
    variables in the message); all variable data goes in set_context.
    """
    sentry_sdk.set_context(
        "opening_cache",
        {
            "full_hash": full_hash,
            "old_eval_cp": old_eval_cp,
            "old_eval_mate": old_eval_mate,
            "new_eval_cp": new_eval_cp,
            "new_eval_mate": new_eval_mate,
            "disagreements": disagreements,
            "new_game_id": new_game_id,
            "previous_game_id": previous_game_id,
        },
    )
    sentry_sdk.set_tag("source", "opening-cache")
    sentry_sdk.capture_message(
        "opening-cache: two consecutive evaluations disagreed with the cached value",
        level="warning",
    )


async def _insert_cache_candidates(
    session: AsyncSession,
    rows: list[_InsertWrite],
    source_game_id: int,
) -> None:
    """Batched INSERT ... ON CONFLICT DO NOTHING for brand-new candidate rows.
    DO NOTHING, not a merge: a
    concurrent insert from another game simply wins the race, and this result
    becomes the second source next time this position is reached.

    Uses CAST() instead of :: cast syntax for asyncpg compatibility (same reason
    as _batch_update_eval_rows).
    """
    engine_version = await _get_cached_engine_version()
    params: dict[str, int | str | None] = {
        "engine_version": engine_version,
        "source_game_id": source_game_id,
    }
    values_parts: list[str] = []
    for i, row in enumerate(rows):
        params[f"fh_{i}"] = row.full_hash
        params[f"cp_{i}"] = row.eval_cp
        params[f"mt_{i}"] = row.eval_mate
        params[f"bm_{i}"] = row.best_move
        params[f"pv_{i}"] = row.pv
        values_parts.append(
            f"(CAST(:fh_{i} AS bigint),"
            f" CAST(:cp_{i} AS smallint),"
            f" CAST(:mt_{i} AS smallint),"
            f" CAST(:bm_{i} AS varchar),"
            f" CAST(:pv_{i} AS text),"
            " false, 1, 0,"
            " CAST(:engine_version AS text),"
            " now(),"
            " CAST(:source_game_id AS bigint))"
        )
    values_sql = ", ".join(values_parts)
    sql = sa.text(
        "INSERT INTO opening_position_eval"
        " (full_hash, eval_cp, eval_mate, best_move, pv, confirmed, n_sources,"  # noqa: S608
        "  disagreements, engine_version, written_at, source_game_id)"
        f" VALUES {values_sql}"
        " ON CONFLICT (full_hash) DO NOTHING"
    )
    await session.execute(sql, params)


async def _heal_cache_pv(session: AsyncSession, rows: list[_HealWrite]) -> None:
    """Batched pv self-heal: replace an unusable (NULL or short) pv with a strictly
    longer one from a later write. The one permitted mutation of a confirmed (or
    same-source) row; it sets pv only.

    The usability/length rule lives in Python (`_cached_pv_heals`); the SQL only
    guards that the row still holds the pv snapshot the partition decided against
    (`IS NOT DISTINCT FROM` handles the NULL snapshot), so a concurrent lane that already
    healed the row is not overwritten."""
    params: dict[str, int | str | None] = {}
    values_parts: list[str] = []
    for i, row in enumerate(rows):
        params[f"fh_{i}"] = row.full_hash
        params[f"pv_{i}"] = row.pv
        params[f"exp_{i}"] = row.expected_pv
        values_parts.append(
            f"(CAST(:fh_{i} AS bigint), CAST(:pv_{i} AS text), CAST(:exp_{i} AS text))"
        )
    values_sql = ", ".join(values_parts)
    await session.execute(
        sa.text(
            "UPDATE opening_position_eval AS o SET pv = v.pv"  # noqa: S608
            f" FROM (VALUES {values_sql}) AS v(full_hash, pv, expected_pv)"
            " WHERE o.full_hash = v.full_hash AND o.pv IS NOT DISTINCT FROM v.expected_pv"
        ),
        params,
    )


async def _promote_cache_rows(session: AsyncSession, rows: list[_PromoteWrite]) -> None:
    """Optimistic promote: a candidate
    becomes confirmed only if it is still exactly the row this batch read
    (confirmed = false AND source_game_id IS NOT DISTINCT FROM the snapshot). If
    another lane changed the row in between, the WHERE matches nothing and this
    result is simply not counted. The eval itself is NOT changed on promotion —
    the candidate's own value is the confirmed one."""
    for row in rows:
        await session.execute(
            sa.text(
                "UPDATE opening_position_eval SET confirmed = true, n_sources = 2,"
                " confirmed_at = now(), pv = CAST(:pv AS text)"
                " WHERE full_hash = CAST(:fh AS bigint) AND confirmed = false"
                " AND source_game_id IS NOT DISTINCT FROM CAST(:expected_source AS bigint)"
            ),
            {"pv": row.pv, "fh": row.full_hash, "expected_source": row.expected_source},
        )


async def _replace_cache_rows(
    session: AsyncSession,
    rows: list[_ReplaceWrite],
    source_game_id: int,
) -> None:
    """Optimistic replace: a disagreeing
    candidate's value is replaced wholesale and disagreements incremented, guarded
    the same way as promote. Sentry fires exactly once, on the write that
    takes disagreements from 1 to 2."""
    engine_version = await _get_cached_engine_version()
    for row in rows:
        result = await session.execute(
            sa.text(
                "UPDATE opening_position_eval SET eval_cp = CAST(:cp AS smallint),"
                " eval_mate = CAST(:mate AS smallint), best_move = CAST(:bm AS varchar),"
                " pv = CAST(:pv AS text), source_game_id = CAST(:gid AS bigint),"
                " written_at = now(), engine_version = CAST(:ver AS text),"
                " disagreements = disagreements + 1"
                " WHERE full_hash = CAST(:fh AS bigint) AND confirmed = false"
                " AND source_game_id IS NOT DISTINCT FROM CAST(:expected_source AS bigint)"
                " RETURNING full_hash, disagreements"
            ),
            {
                "cp": row.eval_cp,
                "mate": row.eval_mate,
                "bm": row.best_move,
                "pv": row.pv,
                "gid": source_game_id,
                "ver": engine_version,
                "fh": row.full_hash,
                "expected_source": row.expected_source,
            },
        )
        written = result.one_or_none()
        if written is not None and written[1] == _DISAGREEMENT_SENTRY_THRESHOLD:
            _capture_opening_cache_disagreement(
                full_hash=written[0],
                old_eval_cp=row.old_eval_cp,
                old_eval_mate=row.old_eval_mate,
                new_eval_cp=row.eval_cp,
                new_eval_mate=row.eval_mate,
                disagreements=written[1],
                new_game_id=source_game_id,
                previous_game_id=row.expected_source,
            )


async def _apply_cache_writes(
    session: AsyncSession,
    buckets: _CacheWriteBuckets,
    source_game_id: int,
) -> None:
    """Execute the partitioned batch's write-bucket statements. Split out of
    _upsert_opening_cache so the caller stays under
    CLAUDE.md's nesting-depth/LOC limits. All statements run inside the caller's
    write transaction."""
    if buckets.insert:
        await _insert_cache_candidates(session, buckets.insert, source_game_id)
    if buckets.heal:
        await _heal_cache_pv(session, buckets.heal)
    if buckets.promote:
        await _promote_cache_rows(session, buckets.promote)
    if buckets.replace:
        await _replace_cache_rows(session, buckets.replace, source_game_id)


async def _fetch_existing_cache_rows(
    session: AsyncSession, hashes: list[int]
) -> dict[int, _ExistingCacheRow]:
    """Read the current state of every cache row this batch's hashes touch, before
    any write — the snapshot _partition_cache_writes decides against and the write
    helpers' optimistic-concurrency guards are built from."""
    result = await session.execute(
        select(
            OpeningPositionEval.full_hash,
            OpeningPositionEval.eval_cp,
            OpeningPositionEval.eval_mate,
            OpeningPositionEval.pv,
            OpeningPositionEval.confirmed,
            OpeningPositionEval.source_game_id,
        ).where(OpeningPositionEval.full_hash.in_(hashes))
    )
    return {
        row[0]: _ExistingCacheRow(
            eval_cp=row[1],
            eval_mate=row[2],
            pv=row[3],
            confirmed=row[4],
            source_game_id=row[5],
        )
        for row in result.all()
    }


async def _upsert_opening_cache(
    session: AsyncSession,
    engine_targets: list[_FullPlyEvalTarget],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    source_game_id: int,
) -> None:
    """Write freshly-computed opening-region engine evals through the two-source
    confirmation write path (a candidate is only confirmed by a second, agreeing
    source; it is not first-write-wins).

    Restricted to the opening region (ply <= _DEDUP_MAX_PLY), non-terminal
    targets, and rows that have a real eval (at least one of eval_cp/eval_mate is
    non-NULL). Excludes dedup transplants (already in the cache; only
    engine_targets are passed in), terminal donors (is_terminal=True; no
    game_positions row, eval is post-move only), and null-eval holes (engine
    failure — nothing to cache).

    A first write for an unseen hash inserts a candidate (confirmed=false,
    n_sources=1). A second, agreeing result from a DIFFERENT game promotes it
    (confirmed=true, n_sources=2). A second, disagreeing result from a different
    game replaces its value and bumps disagreements. A result whose game_id
    equals the candidate's own source_game_id neither promotes nor counts
    as a disagreement — the caller passes `source_game_id` for exactly this
    guard. A confirmed row is never overwritten by this path; its only permitted
    mutation is the pv self-heal (an unusable NULL/short pv replaced by a strictly
    longer one).

    source_game_id: the game this batch's engine results came from — either
    _full_drain_tick's own game_id, or apply_full_eval's game_id parameter for
    the atomic-submit lane (one function, two call sites, threaded through
    apply_full_eval's upsert_opening_cache_fn call).

    Runs inside the caller's write transaction. If it fails the whole txn rolls
    back and the game is re-picked next tick — acceptable, as the eval writes
    have not committed either. No outer try/except is added (we do not swallow
    cache errors).

    Guard: an empty target list is a no-op — no SQL emitted, not even the
    existing-rows SELECT.
    """
    cache_rows = [
        (t.full_hash, cp, mate, bm, pv)
        for t in engine_targets
        if t.ply <= _DEDUP_MAX_PLY and not t.is_terminal
        for cp, mate, bm, pv in (engine_result_map.get(t.ply, (None, None, None, None)),)
        if cp is not None or mate is not None
    ]
    if not cache_rows:
        return
    # A single game can reach the same position at two different plies (a
    # transposition or repetition), so cache_rows may hold multiple entries with the
    # same full_hash. Collapse duplicates by full_hash before partitioning so each
    # position gets exactly one write decision. The eval is identical for a given
    # position; prefer the row with the longest pv so the pv heal still fires.
    deduped: dict[int, tuple[int, int | None, int | None, str | None, str | None]] = {}
    for row in cache_rows:
        existing = deduped.get(row[0])
        if existing is None or pv_ply_count(row[4]) > pv_ply_count(existing[4]):
            deduped[row[0]] = row
    cache_rows = list(deduped.values())

    existing_by_hash = await _fetch_existing_cache_rows(session, [row[0] for row in cache_rows])
    buckets = _partition_cache_writes(cache_rows, existing_by_hash, source_game_id)
    await _apply_cache_writes(session, buckets, source_game_id)


async def _missing_flaw_pv_targets(
    game_id: int,
    targets: Sequence[_FullPlyEvalTarget],
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
) -> list[_FullPlyEvalTarget]:
    """Find engine-game flaw plies that took a pv-less opening dedup transplant.

    Lichess-eval games never seed or draw from the opening dedup cache (dedup_map is
    always empty for them) and get every ply engine-evaluated directly, so this gap is
    engine-games-only. Fresh engine games can't pre-classify their flaws — they have no
    evals until AFTER the gather — so an opening-region flaw ply whose full_hash matched
    a dedup donor gets an eval-only transplant with NO pv. The flaw is registered but
    un-taggable (no refutation line for the motif classifier), and the
    better-alternative PV at flaw_ply is lost too.

    Fix: once the gather is done we DO know every ply's eval (engine_result_map for
    engine plies, dedup_map for transplanted ones). Reconstruct the post-move evals
    in-memory, classify, and return the dedup-transplanted {flaw_ply, flaw_ply + 1}
    targets that still lack a pv. The caller runs a tiny second engine gather on these
    boards and merges the results back into engine_result_map before the write session,
    so classify + the PV write pick the pv up exactly as for any engine-evaluated ply.

    Returns [] when the game has no flaws, no eval coverage, or no pv-less opening flaw
    plies — the common case (the prod gap is ~0.3% of opening-region engine-game flaws).
    """
    # R4: overlay=True — reconstructed post-move evals fill the NULL evals still in
    # the DB at this point (engine games have no eval written until the write
    # session runs).
    pos_eval = _reconstruct_pos_eval(targets, dedup_map, engine_result_map)
    async with async_session_maker() as session:
        flaw_result = await _classify_with_overlay(
            game_id, session, overlay=True, pos_eval=pos_eval
        )
    if flaw_result is None:
        return []

    targets_by_ply = {t.ply: t for t in targets}
    need: dict[int, _FullPlyEvalTarget] = {}
    for flaw in flaw_result:
        flaw_ply_val: int = flaw["ply"]
        for cand_ply in (flaw_ply_val, flaw_ply_val + 1):
            if cand_ply in need:
                continue
            engine_entry = engine_result_map.get(cand_ply)
            if engine_entry is not None and engine_entry[3] is not None:
                continue  # already engine-evaluated with a pv
            target = targets_by_ply.get(cand_ply)
            if target is None or target.is_terminal:
                continue
            # Only the opening dedup region is in scope: a transplanted ply has its eval
            # but no pv. Engine-region flaw plies always get a real pass already, and an
            # engine HOLE (eval failed) would just fail the re-pass too — out of scope.
            if cand_ply <= _DEDUP_MAX_PLY and target.full_hash in dedup_map:
                need[cand_ply] = target
    return list(need.values())


async def _fill_engine_game_flaw_pvs(
    game_id: int,
    targets: Sequence[_FullPlyEvalTarget],
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    second_best_map: dict[int, tuple[int | None, int | None, str | None]],
    is_lichess_eval_game: bool,
) -> list[_FullPlyEvalTarget]:
    """Targeted second engine pass for pv-less opening flaw plies (engine games).

    Engine games can't pre-know their flaws (no evals until after the gather), so an
    opening-region flaw ply that matched a dedup donor took an eval-only transplant with
    NO pv — registered but un-taggable. This classifies from the in-memory gather results,
    finds those pv-less flaw plies, runs ONE more gather over just their boards, and merges
    the pv back into engine_result_map (mutated in place) so the write-session classify
    (tactic tagging) and the pv write pick it up like any engine-evaluated ply. The same
    MultiPV-2 search also yields each ply's second-best move, which is recorded in
    second_best_map (mutated in place) for the node-0 entry of the flaw's line blob.

    Returns the targets whose recovered pv was merged into engine_result_map (empty on
    every early return), so the caller can feed those freshly-searched plies to the
    opening-cache write: a confirmed cache row with a NULL or short pv is then healed by
    the recovered pv (`_partition_cache_writes`; eval/best_move stay immutable).
    The recovery predicate does NOT key on the cached pv being unusable: it already
    re-searches EVERY dedup-transplanted flaw ply, because the local drain never merges
    a cached pv into engine_result_map, so no predicate change was needed for the heal.

    No-op for lichess games (they get every ply engine-evaluated directly —
    dedup_map is always empty for them, so there is never a dedup transplant to recover a
    pv from) and when there were no opening dedup hits (no possible gap). MUST be called
    with NO session open — it runs asyncio.gather (CLAUDE.md hard rule).
    """
    if is_lichess_eval_game:
        return []
    has_opening_dedup = any(
        not t.is_terminal and t.ply <= _DEDUP_MAX_PLY and t.full_hash in dedup_map for t in targets
    )
    if not has_opening_dedup:
        return []
    pv_gap_targets = await _missing_flaw_pv_targets(game_id, targets, dedup_map, engine_result_map)
    if not pv_gap_targets:
        return []
    # Use evaluate_nodes_multipv2 so the PV-recovery pass also returns
    # multipv=2 data. Slice to 4-tuple before writing to engine_result_map (which is keyed
    # as dict[int, tuple[...*4]] to avoid blast radius on _apply_full_eval_results).
    pv_gap_results: Sequence[
        tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None]
    ] = await asyncio.gather(
        *(engine_service.evaluate_nodes_multipv2(t.board) for t in pv_gap_targets)
    )
    recovered: list[_FullPlyEvalTarget] = []
    for t, res in zip(pv_gap_targets, pv_gap_results, strict=True):
        # Bug fix: the second-best move of this search used to be dropped here. A
        # separate recovery step was meant to fetch it afterwards, but it selected its
        # plies with _missing_flaw_pv_targets, which skips every ply that has a pv, i.e.
        # exactly the plies recovered just below. It never ran, so node 0 of an opening
        # flaw's line blob had a best eval and no second move, and the forcing-line gate
        # read that as "only legal move" (5-11% of opening flaw lines on prod). Keep the
        # second-best from the search already paid for. Same validity rule as
        # _full_drain_tick: second_uci is "" for a single legal move, None on failure.
        second_cp, second_mate, second_uci = res[4], res[5], res[6]
        if second_cp is not None or second_uci is not None:
            second_best_map[t.ply] = (second_cp, second_mate, second_uci)
        # Only merge a real pv — a failed re-pass (pv None) leaves the status quo (eval
        # still served from the dedup transplant; pv stays NULL).
        if res[3] is not None:
            engine_result_map[t.ply] = (res[0], res[1], res[2], res[3])
            recovered.append(t)
    return recovered


def _log_path_c_attempt_cap_reached(
    game_id: int, failed_ply_count: int, new_attempts: int, source: str
) -> None:
    """Attempt-cap (Path C) reporting for the in-process drain tick.

    Deliberately logger.warning, not a Sentry event: an earlier per-tick Sentry
    capture on this expected cap-path outcome burned the error quota for no
    signal (FLAWCHESS-5V). `source` is accepted for signature parity with the
    router's callback but not embedded in the log message here.
    """
    _ = source
    logger.warning(
        "full_eval_drain: stamping complete after MAX_EVAL_ATTEMPTS with residual "
        "holes (game_id=%s hole_count=%s attempts=%s)",
        game_id,
        failed_ply_count,
        new_attempts,
    )


async def _write_tier4b_best_moves(
    write_session: AsyncSession,
    game_id: int,
    best_move_rows: Sequence[dict[str, Any]],
    maia_available: bool,
) -> int:
    """Write-session body for `_tier4b_minimal_drain_tick`'s write phase (FLAWCHESS-A0).

    UPSERTs `best_move_rows` and, iff `maia_available`, stamps
    `best_moves_completed_at` (Maia guardrail — never inferred from
    row count, see the caller's docstring). Extracted to a module-level
    function so it can run through `commit_unless_game_deleted`, which needs
    a zero-argument callable; the return value is never `None` by
    construction (that value is reserved as the helper's "game deleted"
    signal).
    """
    await _upsert_best_move_rows(write_session, best_move_rows)
    if maia_available:
        await _mark_best_moves_completed(write_session, game_id)
    return len(best_move_rows)


async def _tier4b_minimal_drain_tick(game_id: int, user_id: int) -> bool:
    """Minimal candidate-only drain path for a TIER_BESTMOVE_BACKFILL
    claim.

    `claim_eval_job` has already selected `game_id` via `_claim_tier4_bestmove`
    (`_full_drain_tick`'s Step 1); this function does the rest of the tier-4b work
    in-process, reusing the SAME reconstruction + candidate/writer primitives the
    dedicated `POST /bestmove-lease` + `POST /bestmove-submit` endpoint pair uses
    — never the full every-ply MultiPV-2 gather + `apply_full_eval`
    reclassify below (that would re-evaluate and re-classify an already-analyzed
    game from scratch for zero benefit).

    Flow (mirrors bestmove_lease + bestmove_submit, minus the HTTP round-trip):
    1. `_build_bestmove_lease_positions` — server-recomputed candidate-ply FENs
       (out-of-book, played == stored `game_positions.best_move`), no engine
       calls (mirrors `/bestmove-lease` Step 3).
    2. Zero candidates OR over `MAX_SUBMIT_EVALS`: stamp `best_moves_completed_at`
       directly (forward progress) and return True — the game IS
       processed (claimed + terminated), never re-drawn by the ES lottery
       (mirrors `/bestmove-lease` Step 4).
    3. Otherwise rebuild `targets` + the inverse-shift `engine_result_map`
       via the SAME primitives `_apply_bestmove_submit` uses (lease and
       submit — and this local variant — reconstruct from the
       identical stored source of truth, so candidate sets structurally agree),
       then run the targeted MultiPV-2 runner-up search for EXACTLY the leased
       candidate plies — ONE `asyncio.gather`, NO session open (CLAUDE.md hard
       rule). This is the N-search work a worker would do between
       `/bestmove-lease` and `/bestmove-submit`, executed here in-process on
       the server pool instead.
    4. Delegate to `_build_best_move_candidates` (reused verbatim — the margin
       gate + pinned-ELO Maia scoring are NOT re-derived here) with
       `source='drain-local'` so a residual second-best fallback here is
       Sentry-distinguishable from the worker-submit-path regression signal.
    5. Write session (opened LATE): UPSERT `game_best_moves` rows + stamp
       `best_moves_completed_at` IFF `maia_engine.is_maia_available()`
       (Maia guardrail — a Maia-absent backend must never stamp,
       since `_build_best_move_candidates` returns `[]` for BOTH "Maia ran,
       zero candidates" and "Maia absent"; row count alone cannot
       distinguish them) + commit. Nothing else — no `apply_full_eval`, no
       reclassify; `game_flaws` is never read or written (this lane is
       isolated from the flaw pipeline).

    `user_id` is accepted for signature parity with the caller's already-claimed
    `(game_id, user_id)` pair; `game_best_moves` rows are keyed on
    `(game_id, ply)` only, so it is otherwise unused here.
    """
    _ = user_id

    positions = await _build_bestmove_lease_positions(game_id)
    if not positions or len(positions) > MAX_SUBMIT_EVALS:
        await _stamp_best_moves_completed_directly(game_id)
        return True

    # Rebuild the SAME targets + inverse-shift engine_result_map
    # _apply_bestmove_submit builds — short read session, CLOSED
    # before any engine work.
    async with async_session_maker() as read_session:
        game = await read_session.scalar(select(Game).where(Game.id == game_id))
        if game is None:
            # Game deleted between claim and this read — nothing to do.
            return False
        pgn_text: str = game.pgn
        # Needed for the divergence-guard-parity override below. Routed
        # through the single derivation point so
        # BENCHMARK_HOMOGENIZE_EVAL_SOURCE can force this False everywhere.
        is_lichess_eval_game = derive_is_lichess_eval_game(game.lichess_evals_at)
        gp_result = await read_session.execute(
            select(
                GamePosition.ply,
                GamePosition.best_move,
                GamePosition.eval_cp,
                GamePosition.eval_mate,
            ).where(
                GamePosition.game_id == game_id,
                GamePosition.user_id == game.user_id,
            )
        )
        gp_rows = gp_result.all()
    # read_session closed.

    stored_best_move_by_ply: dict[int, str | None] = {r.ply: r.best_move for r in gp_rows}
    eval_of_position = _eval_of_position_map([(r.ply, r.eval_cp, r.eval_mate) for r in gp_rows])
    gp_full_rows: list[tuple[int, int, int | None, int | None]] = [
        (r.ply, 0, r.eval_cp, r.eval_mate) for r in gp_rows
    ]
    targets = _collect_full_ply_targets(
        game_id=game_id,
        pgn_text=pgn_text,
        game_positions_rows=gp_full_rows,
        include_terminal=False,
        stored_best_move_by_ply=stored_best_move_by_ply,
    )
    if not targets:
        return False

    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]] = {
        t.ply: (
            *eval_of_position.get(t.ply, (None, None)),
            stored_best_move_by_ply.get(t.ply),
            None,
        )
        for t in targets
    }

    # Targeted MultiPV-2 runner-up search for EXACTLY the leased candidate
    # plies — ONE asyncio.gather, NO session open (CLAUDE.md hard rule).
    targets_by_ply = {t.ply: t for t in targets}
    search_targets = [targets_by_ply[p.ply] for p in positions if p.ply in targets_by_ply]
    if not search_targets:
        await _stamp_best_moves_completed_directly(game_id)
        return True

    search_results: Sequence[
        tuple[
            int | None,
            int | None,
            str | None,
            str | None,
            int | None,
            int | None,
            str | None,
        ]
    ] = await asyncio.gather(
        *(engine_service.evaluate_nodes_multipv2(t.board) for t in search_targets)
    )
    # Mirrors _full_drain_tick's second_best_map loop: only a
    # real runner-up result is recorded, so a fully-failed search leaves the ply
    # absent and lets _build_best_move_candidates's own second-best fallback recover
    # it (tagged source='drain-local' below).
    second_best_map: dict[int, tuple[int | None, int | None, str | None]] = {}
    for t, res in zip(search_targets, search_results, strict=True):
        second_cp, second_mate, second_uci = res[4], res[5], res[6]
        if second_cp is not None or second_uci is not None:
            second_best_map[t.ply] = (second_cp, second_mate, second_uci)

    # Divergence-guard parity. For a lichess-eval game the
    # engine_result_map best_cp/best_mate came from game_positions.eval_cp, which
    # holds LICHESS %eval (_apply_full_eval_results preserves it), NOT our
    # Stockfish. The query-time gem/great divergence guard in
    # library_service compares that stored best_cp against
    # post_move_cp = game_positions.eval_cp — both lichess → the guard would never
    # fire (over-badging) and would mix units in the C2 margin. Override best_cp/
    # best_mate from the fresh white-perspective MultiPV-2 search (res[0]/res[1],
    # same convention as second_cp = res[4]/res[5] above), matching the
    # best_cp override in eval_apply._apply_bestmove_submit. Keep the stored best_move (index 2)
    # as the identity key so _build_best_move_candidates's played==best test is
    # unchanged. Engine games are left untouched (their stored eval IS our
    # Stockfish). Residual edge: a candidate ply absent from search_targets keeps
    # its lichess best_cp via the builder's own second-best fallback
    # (source='drain-local'); lease candidates ⊇ builder candidates by
    # construction, so this is not expected to fire.
    if is_lichess_eval_game:
        for t, res in zip(search_targets, search_results, strict=True):
            engine_result_map[t.ply] = (
                res[0],
                res[1],
                stored_best_move_by_ply.get(t.ply),
                None,
            )

    # Candidate/writer path — reused verbatim; source='drain-local' tags
    # a residual second-best fallback so it is queryable apart from the
    # worker-submit-fallback regression signal.
    best_move_rows = await _build_best_move_candidates(
        game_id, targets, engine_result_map, second_best_map, source="drain-local"
    )

    # Maia guardrail (apply_completion_decision's maia_available param):
    # best_moves_completed_at is stamped ONLY when a Maia session was actually
    # loaded — never inferred from best_move_rows being empty/non-empty, since
    # _build_best_move_candidates returns [] for BOTH "Maia ran, zero
    # candidates" and "Maia absent" (row count alone cannot distinguish them).
    # A Maia-absent backend must never stamp, or the game would be permanently
    # excluded from the tier-4b lottery with zero best-move rows.
    maia_available = maia_engine.is_maia_available()

    # Write session — open LATE, UPSERT rows + stamp (iff Maia was available) +
    # commit. Nothing else.
    #
    # FLAWCHESS-A0: routed through commit_unless_game_deleted (eval_apply.py) —
    # this lane writes game_best_moves directly (no apply_full_eval reclassify),
    # so it hits the exact same deleted-game FK race on
    # game_best_moves_game_id_fkey. A None outcome means the game was deleted
    # mid-write; discard the tick instead of raising into run_full_eval_drain's
    # Sentry catch-all.
    async with async_session_maker() as write_session:
        outcome = await commit_unless_game_deleted(
            write_session,
            game_id,
            lambda: _write_tier4b_best_moves(
                write_session, game_id, best_move_rows, maia_available
            ),
        )

    if outcome is None:
        logger.info(
            "full_eval_drain (tier4b): game %s deleted before write, discarding tick",
            game_id,
        )
        return False

    return True


def _evals_from_multipv2_results(
    lease_positions: Sequence[FlawBlobLeasePosition],
    results: Sequence[tuple[Any, ...]],
) -> list[FlawBlobSubmitEval]:
    """Map MultiPV-2 7-tuples to FlawBlobSubmitEval, dropping failed searches.

    Same index mapping as scripts/remote_eval_worker.py `_eval_flaw_blob_positions`
    ((eval_cp, eval_mate, best_move, pv, second_cp, second_mate, second_uci); best_move and
    pv are PV-continuation data, not part of the blob contract). An engine-failure tuple has
    BOTH eval_cp and eval_mate None (a mate-only score is a real result); it is dropped so
    the shared apply core never sees a hole.
    """
    evals: list[FlawBlobSubmitEval] = []
    for pos, r in zip(lease_positions, results, strict=True):
        if r[0] is None and r[1] is None:
            continue
        evals.append(
            FlawBlobSubmitEval(
                token=pos.token,
                best_cp=r[0],
                best_mate=r[1],
                second_cp=r[4],
                second_mate=r[5],
                second_uci=r[6],
            )
        )
    return evals


async def _tier4_blob_drain_tick(game_id: int, user_id: int) -> bool:
    """Blob-only drain path for a TIER_BLOB_BACKFILL claim (SEED-261112-s4v, D-12).

    `claim_eval_job` has already picked `game_id` via `_claim_tier4_blob`; this function
    does what a remote worker does between `/flaw-blob-lease` and `/flaw-blob-submit`,
    in-process, and writes through the SAME core (`apply_flaw_blob_results`). It never runs
    the every-ply MultiPV-2 gather or `apply_full_eval`, so `eval_cp`, `eval_mate`, the flaw
    set and `game_best_moves` stay untouched (D-03, D-05, D-06).

    Flow:
    1. `_build_flaw_blob_lease_positions`: server-recomputed FENs for the NULL blob lines.
    2. Nothing leasable: stamp the un-fillable lines with `[]` sentinels (fill-NULL-only)
       and return True, so the game leaves the tier-4 backlog (forward progress). Over
       `MAX_SUBMIT_EVALS` only the first flaws are searched; the game stays pending.
    3. ONE `asyncio.gather` of MultiPV-2 searches, NO session open (CLAUDE.md hard rule).
    4. No search survived: write nothing, return False (game stays pending, the same
       contract as the full-drain all-fail circuit breaker).
    5. `apply_flaw_blob_results`; on a non-empty write run the Maia re-score so the stats
       follow the new missed line (it stays here because maia_flaw_scoring imports
       eval_apply).

    `user_id` is accepted for signature parity with the claimed `(game_id, user_id)` pair.
    """
    _ = user_id

    lease_positions, sentinel_lines = await _build_flaw_blob_lease_positions(game_id)
    if not lease_positions:
        await stamp_flaw_blob_sentinels(game_id, {ply for ply, _line in sentinel_lines})
        return True
    # A game over MAX_SUBMIT_EVALS positions is done in parts, one per claim.
    lease_positions = flaw_blob_lease_part(lease_positions)

    results = await asyncio.gather(
        *(engine_service.evaluate_nodes_multipv2(chess.Board(p.fen)) for p in lease_positions)
    )
    evals = _evals_from_multipv2_results(lease_positions, results)
    if not evals:
        return False

    outcome = await apply_flaw_blob_results(game_id, evals)
    if outcome.status == "nothing_pending":
        # SEED-261119-c7l: the pool's searches for this game are discarded. The caller
        # releases the server pool's lease only after this tick, so it is still checkable.
        blob_claim_lease.record_discarded_submit(
            game_id,
            source="full_eval_drain",
            owner=WORKER_ID_SERVER_POOL,
            lease_held=blob_claim_lease.holds_lease(game_id, WORKER_ID_SERVER_POOL),
        )
    if outcome.status == "game_missing":
        return False
    if outcome.status == "foreign_token":
        # The lease changed between build and apply (a concurrent rederive); retry later.
        logger.info("tier4_blob_drain: lease changed before apply, discarding tick")
        return False
    if outcome.blobs_written > 0:
        await score_game_flaws_after_apply(
            async_session_maker, game_id, targets=None, source="full_eval_drain"
        )
    return True


async def _full_drain_tick() -> bool:
    """Run ONE full-drain tick: yield gate, queue claim, collect, dedup, gather, write.

    Returns True when a game was processed and marked complete; False when the
    tick did nothing (yield gate active, or no pending non-guest game) or the
    all-fail circuit breaker tripped (game stays pending for retry).

    Extracted from run_full_eval_drain so tests can drive exactly one
    tick deterministically — no wall-clock sleeps, no loop cancellation.

    Session discipline (CLAUDE.md hard rule: AsyncSession not safe for concurrent use):
      Step 0: yield gate — short read tx, close.
      Step 1: claim_eval_job — tier-1 > tier-3 derived (queue service owns sessions).
      Step 2: load PGN + game_positions rows — short read tx, close.
      Step 3: asyncio.gather(evaluate_nodes_multipv2) with NO session open.
      Step 4: write session (open LATE): UPDATEs + classify + oracle + markers + commit, close.
      Step 5: _signal_flaw_completion — lightweight hook (no session, currently a no-op stub).
    """
    # Step 0: yield gate.
    # Short read session to check active import or entry-ply backlog.
    async with async_session_maker() as gate_session:
        should_yield = await _any_active_import_or_entry_ply_pending(gate_session)
    if should_yield:
        return False

    # Step 1: claim ONE game via the tiered priority queue. claim_eval_job owns its
    # sessions internally and commits before returning — the SKIP LOCKED lease is
    # released on that commit.
    claimed = await claim_eval_job(worker_id=WORKER_ID_SERVER_POOL)
    if claimed is None:
        return False

    game_id: int = claimed.game_id
    user_id: int = claimed.user_id
    tier: int = claimed.tier
    is_lichess_eval_game: bool = claimed.is_lichess_eval_game
    job_id: int | None = claimed.job_id

    # A TIER_BESTMOVE_BACKFILL claim takes the minimal
    # candidate-only path — never the full every-ply gather + apply_full_eval
    # reclassify below.
    if tier == TIER_BESTMOVE_BACKFILL:
        return await _tier4b_minimal_drain_tick(game_id, user_id)

    # A TIER_BLOB_BACKFILL claim takes the blob-only path. Bug fix (SEED-261112-s4v, D-12):
    # before Phase 252 a tier-4 claim fell through to the every-ply MultiPV-2 gather plus
    # apply_full_eval below, which rewrote eval_cp, re-classified flaws (drill-item orphans
    # through eval non-determinism) and rebuilt both blobs. The server pool is now blob-only
    # like the remote lane, sharing its apply core.
    if tier == TIER_BLOB_BACKFILL:
        # claim_eval_job leased the game to the server pool (SEED-261119-c7l); release it
        # once the tick is done, whatever its outcome, so the game is not held until expiry.
        try:
            return await _tier4_blob_drain_tick(game_id, user_id)
        finally:
            blob_claim_lease.release_lease(game_id, WORKER_ID_SERVER_POOL)

    # Step 2: load PGN + game_positions rows for this game.
    # Build targets via _collect_full_ply_targets; partition dedup candidates.
    # Also load full_eval_attempts (threaded here to avoid an extra
    # round-trip inside the write session).
    # Short read session, then close.
    async with async_session_maker() as load_session:
        pgn_result = await load_session.execute(
            select(Game.pgn, Game.full_eval_attempts).where(Game.id == game_id)
        )
        pgn_row = pgn_result.one_or_none()
        if pgn_row is None:
            # Game deleted between claim and load — nothing to do.
            return False
        pgn_text: str = pgn_row[0]
        current_attempts: int = pgn_row[1]

        pos_result = await load_session.execute(
            select(
                GamePosition.ply,
                GamePosition.full_hash,
                GamePosition.eval_cp,
                GamePosition.eval_mate,
            ).where(GamePosition.game_id == game_id)
        )
        gp_rows = [(r[0], r[1], r[2], r[3]) for r in pos_result.all()]

        # Collect one target per ply plus the terminal. Engine games use it as the
        # eval donor: under post-move storage the last move's stored eval is the eval of
        # the post-game position. Every game uses its pv as the refutation line of a
        # last-move flaw. Bug fix (Phase 274, SEED-261205-t3l): lichess-eval games used to
        # skip the terminal (their %evals are never shifted), which left every last-move
        # flaw with a permanent `[]` line. Their terminal eval is written only when
        # lichess gave the last move none (eval_apply._lichess_gap_eval).
        targets = _collect_full_ply_targets(game_id, pgn_text, gp_rows, include_terminal=True)

        # Lichess-eval games get the SAME full-ply MultiPV-2 pass as any engine
        # game — every non-terminal ply is engine-evaluated, not just eval-holes +
        # flaw-adjacent plies. That is what lets _build_best_move_candidates nominate
        # every out-of-book played==best ply. The write path still preserves the
        # stored lichess %evals unchanged (is_lichess_eval_game=True stays the
        # apply_full_eval argument below) — best_move/PV are written for every ply the
        # engine covers, an eval only where lichess supplied none.
        #
        # Partition opening-region hashes for dedup. Lichess-eval games
        # NEVER seed or draw from the opening dedup cache (their %evals are the DB's
        # permanent, authoritative provenance — never an engine value, and never
        # donated to the cache either): dedup_hashes is empty for
        # them, so every ply below falls through to a real engine pass instead of a
        # pv-less dedup transplant.
        dedup_hashes = (
            []
            if is_lichess_eval_game
            else [t.full_hash for t in targets if t.ply <= _DEDUP_MAX_PLY and not t.is_terminal]
        )
        dedup_map = await _fetch_dedup_evals(load_session, dedup_hashes)
    # load_session is now closed.

    # Step 3: asyncio.gather — NO session open.
    # CLAUDE.md hard rule: gather must never run inside an AsyncSession scope.
    # Targets with a dedup hit skip the engine call.
    # Use evaluate_nodes_multipv2 so the
    # whole-game per-ply pass becomes multipv=2 (capturing second-best per ply).
    # Tier-1: fan ALL of one game's plies across the pool simultaneously.
    # Tiers 2/3: same gather — the distinction is how the game was claimed, not how it's analyzed.
    # The terminal eval-donor is always engine-evaluated: it has no
    # full_hash in the dedup map and supplies the last move's after-eval.
    # dedup_map is always empty for lichess-eval games (above), so
    # every one of their non-terminal plies falls through to a real engine call
    # here too — the full-ply MultiPV-2 pass.
    engine_targets = [
        t
        for t in targets
        if t.is_terminal or t.ply > _DEDUP_MAX_PLY or t.full_hash not in dedup_map
    ]
    if engine_targets:
        engine_results_raw: Sequence[
            tuple[
                int | None,
                int | None,
                str | None,
                str | None,
                int | None,
                int | None,
                str | None,
            ]
        ] = await asyncio.gather(
            *(engine_service.evaluate_nodes_multipv2(t.board) for t in engine_targets)
        )
    else:
        engine_results_raw = []

    # All-fail circuit breaker: when EVERY engine call for the game failed, the
    # cause is overwhelmingly an engine-pool problem (e.g. all workers
    # permanently dead after failed restarts), not a position problem. Marking
    # the game complete would convert a transient outage into permanent,
    # silent loss of full-eval coverage across the whole backlog at maximum
    # loop speed. Leave the game pending (re-picked next tick) and report ONE
    # Sentry event. Per-position holes remain mark-and-continue.
    # FLAWCHESS-5Q: a lone failed target is NOT an outage
    # signal — it falls through to mark-and-continue (FULL_DRAIN_BREAKER_MIN_TARGETS).
    if len(engine_targets) >= FULL_DRAIN_BREAKER_MIN_TARGETS and all(
        cp is None and mt is None for cp, mt, _bm, _pv, _scp, _smt, _suci in engine_results_raw
    ):
        sentry_sdk.set_context(
            "eval", {"game_id": game_id, "failed_ply_count": len(engine_targets)}
        )
        sentry_sdk.set_tag("source", "full_eval_drain")
        sentry_sdk.capture_message(
            "full-drain: all engine evals failed for game — leaving pending", level="warning"
        )
        return False

    # Build engine_result_map (4-tuple, unchanged downstream signature) and a parallel
    # second_best_map from the 7-tuple gather results. engine_result_map keeps its existing
    # 4-tuple shape so _apply_full_eval_results / _classify_and_fill_oracle are UNCHANGED
    # (minimal blast radius). second_best_map carries the
    # second-best data and is passed only to _build_flaw_multipv2_blobs.
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]] = {}
    second_best_map: dict[int, tuple[int | None, int | None, str | None]] = {}
    for t, res in zip(engine_targets, engine_results_raw, strict=True):
        engine_result_map[t.ply] = (res[0], res[1], res[2], res[3])
        second_cp, second_mate, second_uci = res[4], res[5], res[6]
        # Include valid second-best data only (not engine failure). second_uci is str
        # when the engine ran: "" = single-legal-move sentinel, non-empty = second move.
        if second_cp is not None or second_uci is not None:
            second_best_map[t.ply] = (second_cp, second_mate, second_uci)

    # Step 3b: recover pv for engine-game opening flaw plies that took a
    # pv-less dedup transplant, together with its node-0 second-best (those plies have
    # no entry in second_best_map: their evals came from the dedup transplant). Runs
    # another gather internally — still NO session open (CLAUDE.md hard rule). Mutates
    # engine_result_map and second_best_map in place; no-op for lichess games.
    recovered_pv_targets = await _fill_engine_game_flaw_pvs(
        game_id, targets, dedup_map, engine_result_map, second_best_map, is_lichess_eval_game
    )

    # Step 3c: build PvNode blobs for each flaw's allowed/missed lines.
    # Opens its own read session (closes before gather), then runs ONE asyncio.gather for
    # all continuation nodes — all before the write session opens (CLAUDE.md hard rule).
    flaw_pv_blobs = await _build_flaw_multipv2_blobs(
        game_id, targets, dedup_map, engine_result_map, second_best_map
    )

    # Step 3d: build best-move candidate rows. The local lane
    # already has per-ply second-best in second_best_map (whole-game MultiPV-2 pass),
    # so the builder's second-best fallback rarely fires here. Opens its own short read session
    # for rating metadata and closes it before Maia inference — still NO write
    # session open (CLAUDE.md hard rule). Rows are UPSERTed inside apply_full_eval's
    # write session so they commit atomically with the eval.
    best_move_rows = await _build_best_move_candidates(
        game_id, targets, engine_result_map, second_best_map
    )

    # Step 4: write session — open LATE, after gather completes.
    # All UPDATEs, classify hook, oracle counts, markers, and job report in one transaction.
    #
    # Hole-aware completion logic:
    #   failed_ply_count from _apply_full_eval_results = count of non-terminal engine-game
    #   plies where BOTH eval_cp IS NULL AND eval_mate IS NULL after the tick (holes).
    #   Mate-scored plies (eval_mate IS NOT NULL) and terminal donors are NOT counted.
    #
    # The write-session body (evals -> classify/oracle/diff-upsert ->
    # opening-cache fill -> Path A/B/C completion decision) is the single shared
    # eval_apply.apply_full_eval(...), also called by the router's atomic-submit
    # wrapper (eval_remote.py). This function owns session lifecycle (as
    # apply_completion_decision does) so async_session_maker
    # test monkeypatches on THIS module continue to route correctly.
    # FLAWCHESS-A0: routed through commit_unless_game_deleted (eval_apply.py) so a
    # game deleted between the claim/load step above and this write session's
    # commit maps to a no-op tick (return False) instead of an unhandled FK
    # IntegrityError on game_best_moves_game_id_fkey — see the helper's
    # docstring for the full race and why no row lock is taken.
    async with async_session_maker() as write_session:

        async def _write() -> tuple[int, bool, int] | Literal["duplicate"]:
            return await apply_full_eval(
                write_session,
                game_id=game_id,
                job_id=job_id,
                targets=targets,
                dedup_map=dedup_map,
                engine_result_map=engine_result_map,
                is_lichess_eval_game=is_lichess_eval_game,
                flaw_pv_blobs=flaw_pv_blobs,
                current_attempts=current_attempts,
                source="full_eval_drain",
                on_attempt_cap_reached=_log_path_c_attempt_cap_reached,
                # blobs_pending=True mirrors the atomic path
                # (eval_remote.py atomic-submit). Without it the local drain would mint
                # raw ungated cp-based tactic tags for any flaw whose
                # continuation blob was NOT assembled into flaw_pv_blobs this pass
                # (flaw_ply absent from the dict, pre_flaw_eval_cp present) — a
                # strict-zero violation. It has ZERO effect on flaws that DID
                # get a blob (the gate runs on pv_blob directly) and on the
                # []-sentinel / mate-adjacent FINAL cases.
                blobs_pending=True,
                # Fill the opening-eval cache with freshly-computed misses. The
                # atomic-submit lane (eval_remote.py) populates the cache too, through
                # this SAME _upsert_opening_cache (one function, two call sites).
                #
                # Guarded on `not is_lichess_eval_game`: dedup_hashes is always [] for
                # a lichess-eval game (see the partition comment above), so EVERY one
                # of its non-terminal opening plies lands in engine_targets, and
                # donating them would contradict the invariant that same partition
                # comment states (lichess games neither seed nor draw from the cache).
                update_opening_cache=not is_lichess_eval_game,
                upsert_opening_cache_fn=_upsert_opening_cache,
                # Bug-fix: the PV-recovery pass's fresh searches used to be discarded
                # after the game write (engine_targets is the pre-recovery list), so a
                # short or NULL confirmed cache pv was never repaired by the local
                # drain. The recovered flaw plies now go through the same cache write:
                # a confirmed row only takes the pv heal (strictly longer pv over an
                # unusable one, eval/best_move immutable), a usable pv is left alone.
                # The local drain heals only flaw-ply positions; it does not re-search
                # every short-pv dedup hit (engine time outside this scope), the remote
                # lane heals the rest through the lease.
                engine_targets_for_cache=(
                    [] if is_lichess_eval_game else [*engine_targets, *recovered_pv_targets]
                ),
                best_move_rows=best_move_rows,
            )

        outcome = await commit_unless_game_deleted(write_session, game_id, _write)

    if outcome is None:
        logger.info("full_eval_drain: game %s deleted before write, discarding tick", game_id)
        return False
    if isinstance(outcome, str):
        # Another analysis completed this game while the pool was searching it
        # (eval_apply.DUPLICATE_SUBMIT). No game data was written.
        logger.info("full_eval_drain: game %s already complete, discarding tick", game_id)
        return False

    _failed_ply_count, stamp_complete, _flaws_written = outcome

    # Phase 247 (D-08/D-13): score the game's flaws with Maia AFTER the apply commit, so
    # inference never runs inside the eval write transaction. Runs before the Path-B
    # early return so an incomplete apply is scored too (literal D-08). Never raises.
    await score_game_flaws_after_apply(
        async_session_maker, game_id, targets=targets, source="full_eval_drain"
    )

    if not stamp_complete:
        # Path B: game is left pending — not a processed game.
        return False

    # Step 5: per-user cache-completion signal (currently a no-op stub).
    # Runs AFTER commit so the signal never fires for a partially-committed game.
    _signal_flaw_completion(user_id)

    return True


async def run_full_eval_drain() -> None:
    """Continuously evaluate all non-terminal plies for games with full_evals_completed_at IS NULL.

    Thin loop over _full_drain_tick: sleeps _DRAIN_IDLE_SLEEP_SECONDS
    whenever the tick processed nothing (yield gate active or queue empty),
    loops immediately after a processed game.

    Guest filter — WHERE NOT users.is_guest.
    Yield gate — sleep if active import OR entry-ply drain has backlog.

    Exception handling (three-tier mirrors run_eval_drain):
    - asyncio.CancelledError: propagates (lifespan shutdown contract).
    - _RETRIABLE_DB_OUTAGE_ERRORS: sleep + continue (Postgres restart mid-tick).
    - Exception: log + capture + continue.

    Wired in app/main.py lifespan as full-eval-drain alongside the entry-ply drain.
    """
    while True:
        # Per-tick isolation scope -- a background loop must never
        # write to the shared lifespan scope (AsyncioIntegration is not
        # enabled; see app/main.py's create_task comment for why). Encloses
        # the whole try/except: the except clauses below also call
        # set_tag/capture_exception and would otherwise keep leaking.
        with sentry_sdk.isolation_scope():
            try:
                processed = await _full_drain_tick()
                if not processed:
                    await asyncio.sleep(_DRAIN_IDLE_SLEEP_SECONDS)

            except asyncio.CancelledError:
                raise
            except _RETRIABLE_DB_OUTAGE_ERRORS as exc:
                logger.warning(
                    "full_eval_drain: DB outage, retrying in %ds", _DRAIN_IDLE_SLEEP_SECONDS
                )
                sentry_sdk.set_tag("source", "full_eval_drain")
                sentry_sdk.capture_exception(exc)
                await asyncio.sleep(_DRAIN_IDLE_SLEEP_SECONDS)
            except Exception:
                logger.exception("full_eval_drain: unexpected error — continuing")
                sentry_sdk.set_tag("source", "full_eval_drain")
                sentry_sdk.capture_exception()
                await asyncio.sleep(_DRAIN_IDLE_SLEEP_SECONDS)


async def _drop_unanalyzable_games(session: AsyncSession, game_ids: Sequence[int]) -> list[int]:
    """Remove the games the drain can never fill from a resweep candidate list.

    Bug fix (2026-12-06): a chess.com custom-position game whose start position is
    impossible (16 white pawns, a board full of knights) gets no engine targets and is
    stamped complete with NULL evals on purpose (`_collect_full_ply_targets`,
    FLAWCHESS-BE). The resweep read those NULL evals as holes, re-armed the game on every
    run, the drain stamped it again at once, and the freshly stamped game tripped the
    daily canaries e, f and b (five prod games, restamped 2026-12-05). The hole predicate is
    SQL and cannot test a board, so the candidates' PGN headers are checked here.

    Loads the PGNs in _RESWEEP_UPDATE_CHUNK_SIZE batches; the input order is kept.
    """
    unanalyzable: set[int] = set()
    for chunk_start in range(0, len(game_ids), _RESWEEP_UPDATE_CHUNK_SIZE):
        chunk_ids = game_ids[chunk_start : chunk_start + _RESWEEP_UPDATE_CHUNK_SIZE]
        rows = await session.execute(select(Game.id, Game.pgn).where(Game.id.in_(chunk_ids)))
        unanalyzable.update(gid for gid, pgn in rows.all() if has_unanalyzable_root(pgn))
    return [gid for gid in game_ids if gid not in unanalyzable]


def _holed_game_ids_query(limit: int | None) -> sa.Select[tuple[int]]:
    """Ids of registered users' stamped engine games with at least one genuine eval hole.

    "Genuine" is defined in `resweep_holed_games`: no eval_cp and no eval_mate (a mate-scored ply
    is not a hole) on a ply below `last ply - _GAME_ENDING_PLY_OFFSET`, which leaves out the
    terminal row and the game-ending move row.

    Bug fix (2026-12-15): the last ply was `max(ply) GROUP BY game_id` over all of
    game_positions, joined back to the table. On prod (82M rows) that took 6 minutes and 52 GB of
    reads a day. `games.ply_count` is the same number (equal for every prod game with positions)
    and needs one pass, about 10 s. A game whose ply_count is NULL is never swept; the import
    sets it for every game that has moves.

    The CTE is MATERIALIZED on purpose: holes are rare, but the planner expects more than a
    million. With the LIMIT on the search itself it counts on stopping early and probes
    game_positions once per game instead of scanning it once.
    """
    from app.models.game_position import GamePosition
    from app.models.user import User

    games_table = Game.__table__
    gp_table = GamePosition.__table__
    users_table = User.__table__

    holed = (
        sa.select(gp_table.c.game_id)
        .distinct()
        .join(
            games_table,
            sa.and_(
                gp_table.c.game_id == games_table.c.id,
                games_table.c.full_evals_completed_at.isnot(None),
                games_table.c.lichess_evals_at.is_(None),  # engine games only
            ),
        )
        # Bug fix (2026-12-06): guests were re-armed too. Tier 3 never picks a guest's
        # needs-engine game and the resweep creates no tier-1 job, so the game stayed
        # without its stamp (shown as not analysed) until the guest asked for the
        # analysis again or registered.
        .join(
            users_table,
            sa.and_(
                users_table.c.id == games_table.c.user_id,
                users_table.c.is_guest.is_(False),
            ),
        )
        .where(
            gp_table.c.eval_cp.is_(None),
            gp_table.c.eval_mate.is_(None),
            gp_table.c.ply < games_table.c.ply_count - _GAME_ENDING_PLY_OFFSET,
        )
        .cte("holed")
        .prefix_with("MATERIALIZED", dialect="postgresql")
    )
    stmt = sa.select(holed.c.game_id)
    return stmt if limit is None else stmt.limit(limit)


async def resweep_holed_games(
    limit: int | None = None,
    dry_run: bool = False,
    session_maker: async_sessionmaker[AsyncSession] | None = None,
) -> int:
    """Re-arm already-stamped engine games that still carry non-terminal holes.

    Permanent re-arm tool for games stamped complete at the attempt cap with mid-game holes.
    `apply_completion_decision` (`eval_apply.py`, Path C) deliberately stamps a game's
    completion markers when `current_attempts + 1 >= MAX_EVAL_ATTEMPTS`, even though
    `failed_ply_count > 0` — this is the EXPECTED terminal state of the bounded-retry
    drain, not a bug (see that function's own docstring). A weak or slow remote worker
    that repeatedly fails the same plies recreates this holed-stamped population
    go-forward — there is no population-exhaustion date. This sweep clears the
    completion markers for such games so the drain re-picks them with a fresh
    MAX_EVAL_ATTEMPTS budget. It is the only way to re-arm attempt-cap-stamped holes.

    Not manual-only: `run_periodic_holed_game_resweep` (below)
    also calls this function once a day, in-process, so a game that still ends up
    holed is repaired without an operator remembering to run the script. The
    prod-tunnel entry point (`scripts/resweep_holed_games.py`) stays the ad-hoc,
    cross-database (dev/benchmark/prod) way to run it by hand.

    A "hole" is a non-terminal, non-game-ending-move, non-mate ply:
        eval_cp IS NULL AND eval_mate IS NULL AND ply < games.ply_count - 1.
    ply_count is the game's last ply (max_ply). Staying below it skips the terminal game-over
    ply (which has no DB row of its own in most games but may appear as the last row in some
    PGNs). The additional
    `- 1` further excludes the game-ending move ply (ply = max_ply - 1):
    under post-move storage, that row stores the eval of the game-over terminal
    position, which is legitimately unevaluable (no legal moves; the engine skips it in
    _collect_full_ply_targets). Resignation/timeout endings whose last move has a real
    eval are unaffected — their last move is not NULL. Only the genuinely unevaluable
    terminal-move NULLs (checkmate, stalemate, insufficient material) are excluded.

    Scope: engine games only (lichess_evals_at IS NULL). A lichess-eval game's evals come
    from import and its holes are NULL best_move, which this eval_cp/eval_mate predicate
    cannot see.

    Not re-armed: a guest's game. No lane picks a guest's needs-engine game on its own
    (tier 3 excludes guests, see eval_queue_service), so a re-armed one would lose its
    stamp for good. It keeps the stamp and the hole.

    Not re-armed: a game the drain can never fill (no game in the PGN, or an impossible
    custom start position). Its NULL evals are its final state, see
    `_drop_unanalyzable_games`.

    Args:
        limit: cap the candidate scan at this many games (None = all).
        dry_run: count candidates without performing the UPDATE. Useful for prod inspection
            before running for real.
        session_maker: optional sessionmaker override (e.g. a prod-tunnel-bound maker from
            scripts/resweep_holed_games.py --db prod). Defaults to the app's
            async_session_maker (bound to DATABASE_URL — the dev DB locally).

    Returns:
        Count of games swept (cleared) or that would be swept (dry_run=True).

    Prod usage (via the SSH tunnel from bin/prod_db_tunnel.sh):
        uv run python scripts/resweep_holed_games.py --db prod --dry-run   # count only
        uv run python scripts/resweep_holed_games.py --db prod             # sweep
    """
    maker = session_maker or async_session_maker
    games_table = Game.__table__
    holed_game_ids_q = _holed_game_ids_query(limit)

    async with maker() as session:
        # Initialize before the try so the except handler can report game_count
        # without a fragile `dir()` scope probe. If session.execute raises
        # before the assignment below, game_count is correctly 0.
        game_ids: list[int] = []
        try:
            result = await session.execute(holed_game_ids_q)
            # `limit` caps the SQL candidates before this filter. Unanalyzable games are a
            # handful, far below _RESWEEP_TICK_LIMIT, so they cannot crowd out real holes in
            # the daily tick. A small ad-hoc `limit` can be used up by them and under-count.
            game_ids = await _drop_unanalyzable_games(session, [row[0] for row in result.all()])
            count = len(game_ids)

            if dry_run or count == 0:
                logger.info(
                    "resweep_holed_games: %s=%d games%s",
                    "would sweep" if dry_run else "swept",
                    count,
                    " (dry run)" if dry_run else "",
                )
                return count

            # Clear the completion markers and reset the attempt counter.
            # Clearing full_evals_completed_at makes the game match the
            # "needs engine" predicate again (full_evals_completed_at IS NULL
            # AND lichess_evals_at IS NULL) → tier-3 re-picks it (guests, which
            # tier 3 excludes, are not among the candidates). The
            # ix_games_needs_engine_full_evals partial index (migration
            # 20260614150000) covers this predicate.
            #
            # Chunk the UPDATE in _RESWEEP_UPDATE_CHUNK_SIZE batches so the
            # unbounded prod path can't re-arm the whole holed backlog in one
            # statement/transaction (bind-param blowup + simultaneous re-queue).
            # For count <= chunk size this is one statement + one commit.
            for chunk_start in range(0, count, _RESWEEP_UPDATE_CHUNK_SIZE):
                chunk_ids = game_ids[chunk_start : chunk_start + _RESWEEP_UPDATE_CHUNK_SIZE]
                await session.execute(
                    update(games_table)  # ty: ignore[invalid-argument-type]
                    .where(games_table.c.id.in_(chunk_ids))
                    .values(
                        full_evals_completed_at=None,
                        full_pv_completed_at=None,
                        full_eval_attempts=0,
                    )
                )
                await session.commit()
            logger.info("resweep_holed_games: swept %d games", count)
            return count

        except Exception as exc:
            sentry_sdk.set_context("resweep", {"game_count": len(game_ids)})
            sentry_sdk.set_tag("source", "resweep_holed_games")
            sentry_sdk.capture_exception(exc)
            raise


# Daily in-process automation, following the exact
# run_periodic_guest_cleanup pattern (app/services/guest_cleanup_service.py) —
# sleep-first, per-tick sentry_sdk.isolation_scope(), Exception-only catch so
# CancelledError propagates on lifespan shutdown.
async def run_periodic_holed_game_resweep() -> None:
    """Automates resweep_holed_games: re-arm holed games once a day, in-process.

    The first run comes `_RESWEEP_FIRST_DELAY_SECONDS` after the start, then one every
    `_RESWEEP_INTERVAL_SECONDS`.

    This is the automation of the manual chore (`scripts/resweep_holed_
    games.py`, still available for an ad-hoc or cross-database run — see that
    module and resweep_holed_games' own docstring). Every tick calls
    `resweep_holed_games(limit=_RESWEEP_TICK_LIMIT, dry_run=False)` — NEVER a
    dry run; `_RESWEEP_TICK_LIMIT` is a burst guard on the drain and the
    volunteer fleet, not a correctness device, since the next day's tick
    picks up any remainder.

    Accepted trade-off: the sweep resets `full_eval_attempts` to 0, so a game
    whose positions keep failing in the engine is re-armed every cycle and burns
    its budget again. This is accepted for now on current prod evidence — every
    such game has gotten fixed. Games with an impossible start position were the
    one class that never cleared; they are filtered out since 2026-12-06
    (`_drop_unanalyzable_games`). If another class shows up, the fix is a bounded
    `resweep_count` column (so a game that has been swept N times without ever
    clearing stops being re-armed), NOT dropping this automation.

    Called as `resweep_holed_games` (module global, not imported into a local
    name) so a test can monkeypatch this module's attribute directly.

    Wired in app/main.py lifespan — started on startup, cancelled+awaited on
    shutdown, alongside the other five background tasks (reaper, eval-drain,
    full-eval-drain, guest-cleanup, train-reminders). No ordering dependency
    with stop_engine/stop_maia — this loop never touches the engine.
    """
    delay_seconds = _RESWEEP_FIRST_DELAY_SECONDS
    while True:
        await asyncio.sleep(delay_seconds)
        delay_seconds = _RESWEEP_INTERVAL_SECONDS
        # Per-tick isolation scope -- a background loop must never
        # write to the shared lifespan scope (AsyncioIntegration is not
        # enabled; see app/main.py's create_task comment for why).
        with sentry_sdk.isolation_scope():
            try:
                swept = await resweep_holed_games(limit=_RESWEEP_TICK_LIMIT, dry_run=False)
                logger.info("holed_game_resweep: re-armed %d games", swept)
            except Exception:
                logger.exception("Periodic holed-game resweep failed")
                sentry_sdk.set_tag("source", "holed_game_resweep")
                sentry_sdk.capture_exception()
