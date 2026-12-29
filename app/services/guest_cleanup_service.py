"""Guest cleanup service: purge game data for guests inactive >= 30 days.

Implements the advertised 30-day-inactivity guest cleanup. Eligible guests
(``is_guest=true``, ``last_activity`` older than
``_GUEST_INACTIVITY_THRESHOLD``) have their games and all cascading children
purged and their import cursor mechanisms reset, but their ``User`` row +
auth + bookmarks + import-settings preferences survive so a returning guest
can log back in and simply re-import.

A guest's Train rows do NOT survive the purge. Train is open to guests, so a
guest can accumulate real ``drill_sessions``/``drill_solves``/
``train_settings`` rows, and ``/welcome`` advertises "Nothing is deleted
after 30 days of inactivity" as a sign-up delta -- honest only if a purged
guest's Train state goes with their games. See ``_purge_guest`` for the two
deletes and ``tests/test_guest_cleanup_service.py::
test_purge_guest_cascades_drill_rows`` for the proof.

``run_periodic_guest_cleanup`` wraps the per-tick orchestration
(``cleanup_inactive_guests``) in a periodic ``asyncio`` task started from the
FastAPI lifespan, mirroring ``run_periodic_reaper``
(``app/services/import_service.py``).
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import sentry_sdk
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models.blunder_check import BlunderCheckSession
from app.models.sparring import SparringBelt, SparringGame
from app.models.threat_check import ThreatCheckSession, ThreatCheckWindow
from app.models.drill_session import DrillSession
from app.models.import_job import ImportJob
from app.models.train_settings import TrainSettings
from app.models.user import User
from app.models.user_benchmark_percentile import UserBenchmarkPercentile
from app.models.user_rating_anchors import UserRatingAnchor
from app.repositories import game_repository, user_import_settings_repository, user_repository

logger = logging.getLogger(__name__)

# Daily tick interval, kept next to the eligibility threshold so they are
# this module's named constants (no magic numbers, CLAUDE.md).
_GUEST_CLEANUP_INTERVAL_SECONDS = 24 * 60 * 60  # 24 hours

# Bug fix (2026-12-24): the loop slept the full interval before its first run, and every
# restart begins that wait again. With several releases a day prod is rarely up for 24 hours,
# so the daily cleanup was skipped for days. One hour keeps it clear of app boot.
_GUEST_CLEANUP_FIRST_DELAY_SECONDS = 60 * 60

# The advertised 30-day threshold (welcome/import copy), not a tunable.
_GUEST_INACTIVITY_THRESHOLD = timedelta(days=30)


async def get_eligible_guest_ids(session: AsyncSession) -> list[int]:
    """Return ``user.id`` for every guest inactive >= 30 days.

    NULL ``last_activity`` (a guest with no authenticated request since
    creation) is naturally excluded: PostgreSQL's
    ``<`` comparison against NULL evaluates to NULL, which ``WHERE`` treats as
    false. The explicit ``isnot(None)`` below documents that behavior; it is
    not a functional guard.
    """
    cutoff = datetime.now(timezone.utc) - _GUEST_INACTIVITY_THRESHOLD
    result = await session.execute(
        select(User.id).where(
            User.is_guest.is_(True),
            User.last_activity.isnot(None),
            User.last_activity < cutoff,
        )
    )
    return list(result.scalars().all())


async def _purge_guest(guest_id: int) -> int:
    """Delete one guest's games + reset import cursors. One transaction.

    Mirrors ``app/routers/imports.py``'s ``DELETE /games`` handler body — the
    same delete-all-games-and-reset-cursors flow a registered user already
    triggers in production via ``DELETE /api/games`` — applied here to a
    guest selected by the 30-day inactivity eligibility query instead of the
    authenticated user. Reuses the existing, production-tested repository
    functions rather than reimplementing the cascade/cursor-reset logic.

    Returns the count of deleted games.
    """
    async with async_session_maker() as session:
        # Defense-in-depth: re-verify eligibility inside the purge
        # transaction. cleanup_inactive_guests snapshots the eligible-id list
        # in one SELECT, then purges each guest in its own later transaction;
        # during a large first-tick backlog a guest can log back in (bumping
        # last_activity) or promote to a registered account between the
        # snapshot and their turn. Re-checking the full eligibility predicate
        # here against a fresh cutoff means such a guest is skipped, never
        # purged on stale eligibility (the top threat: wrong-target deletion).
        cutoff = datetime.now(timezone.utc) - _GUEST_INACTIVITY_THRESHOLD
        still_eligible = await session.scalar(
            select(User.id).where(
                User.id == guest_id,
                User.is_guest.is_(True),
                User.last_activity.isnot(None),
                User.last_activity < cutoff,
            )
        )
        if still_eligible is None:
            return 0
        deleted_count = await game_repository.delete_all_games_for_user(session, guest_id)
        await session.execute(delete(ImportJob).where(ImportJob.user_id == guest_id))
        # Mirror the DELETE /api/games precedent
        # and also drop derived-stats rows tied to the now-deleted games, so a
        # returning guest never sees stale benchmark percentiles / rating
        # anchors computed from history that no longer exists. Both deletes
        # are idempotent no-ops when the guest never had rows here.
        await session.execute(
            delete(UserBenchmarkPercentile).where(UserBenchmarkPercentile.user_id == guest_id)
        )
        await session.execute(delete(UserRatingAnchor).where(UserRatingAnchor.user_id == guest_id))
        # Guests can accumulate real drill_sessions/drill_solves/train_settings
        # rows, and /welcome advertises "Nothing is deleted after 30 days of
        # inactivity" as a sign-up delta -- only honest if a purged guest's Train
        # state goes with their games. Deleting drill_sessions is sufficient:
        # drill_solves.session_id is ON DELETE CASCADE to drill_sessions, so
        # this reaches every solve, including red-herring and foreign-blunder
        # rows whose game_id is NULL or points at a stranger's game -- rows
        # the games cascade above cannot see. Do NOT add a separate
        # DrillSolve-targeting delete statement. The streak has drained to 0
        # by 30 idle days anyway (shield cap 7). Registered users' Train rows are
        # preserved: the eligibility re-check above already
        # verified `User.is_guest.is_(True)` in this same transaction, so
        # this code can never reach a registered user. See
        # tests/test_guest_cleanup_service.py::
        # test_purge_guest_cascades_drill_rows.
        await session.execute(delete(DrillSession).where(DrillSession.user_id == guest_id))
        # WR-02: guests reach blunder check since the beta gate was removed (D-18), so their
        # blunder_check_sessions accumulate too. The purge keeps the users row, so the users
        # CASCADE never fires; delete the sessions explicitly. blunder_check_windows (and the
        # window child rows) go through the ON DELETE CASCADE chain from the session.
        await session.execute(
            delete(BlunderCheckSession).where(BlunderCheckSession.user_id == guest_id)
        )
        # Phase 282 D-21: guests reach Threat Check too. Its sessions go the same way (the
        # session windows, answers and reports follow by ON DELETE CASCADE). Guests get pool
        # windows only, so the second statement normally deletes nothing; it is there so a
        # window prepared for a guest can never outlive the purge.
        await session.execute(
            delete(ThreatCheckSession).where(ThreatCheckSession.user_id == guest_id)
        )
        await session.execute(
            delete(ThreatCheckWindow).where(ThreatCheckWindow.prepared_for_user_id == guest_id)
        )
        # Phase 288: guests can play Sparring; the turns follow by ON DELETE CASCADE.
        await session.execute(delete(SparringGame).where(SparringGame.user_id == guest_id))
        # Phase 291: a belt outlives its game (ON DELETE SET NULL), but not the purge.
        await session.execute(delete(SparringBelt).where(SparringBelt.user_id == guest_id))
        await session.execute(delete(TrainSettings).where(TrainSettings.user_id == guest_id))
        # Deleting import_jobs alone does NOT
        # reset the backward-walk backlog cursor (chesscom_backfill_oldest_year
        # /_month, lichess_backfill_oldest_ms) — those live on
        # user_import_settings, a separate table that survives game deletion.
        # Without this call, a returning guest's re-import would
        # silently resume the backward walk from wherever the original import
        # had already reached, skipping backlog games that were just purged,
        # instead of re-backfilling the fresh (empty) account's full budget.
        # This only NULLs the 3 progress-cursor columns — the row
        # itself (and its tc_*/game_cap preferences) survives.
        await user_import_settings_repository.reset_backfill_cursors(session, user_id=guest_id)
        # Stamp the retained fact that lets the Activity dashboard tell
        # a purged guest apart from one who never imported. Must stay inside
        # this same transaction as the deletes above -- a guest purged without
        # this stamp would otherwise read as "never imported" forever.
        await user_repository.stamp_games_purged_at(session, guest_id, datetime.now(timezone.utc))
        await session.commit()
    return deleted_count


async def cleanup_inactive_guests() -> None:
    """One cleanup tick: purge every currently-eligible guest.

    Opens one session to snapshot the eligible-guest id list, then purges each
    guest in its own transaction. A failure purging one guest is
    logged (with a traceback, via ``logger.exception``) and does NOT prevent
    the rest of the tick's backlog from being processed — a naive single outer
    try/except around the whole loop (mirroring ``run_periodic_reaper``'s
    single-bulk-operation shape) would let guest N's failure starve guests N+1..the end of the backlog every
    tick. Failures are accumulated and reported as a single Sentry event at
    the end of the tick (CLAUDE.md: per-tick loops capture once, not once per
    guest), while every failure still gets a full local traceback.
    """
    async with async_session_maker() as session:
        eligible_guest_ids = await get_eligible_guest_ids(session)

    scanned = len(eligible_guest_ids)
    purged = 0
    games_deleted = 0
    failure_count = 0
    last_failure: Exception | None = None

    for guest_id in eligible_guest_ids:
        try:
            games_deleted += await _purge_guest(guest_id)
            purged += 1
        except Exception as exc:
            # guest_id is safe in a LOG message (CLAUDE.md's "never embed
            # variables" rule targets Sentry MESSAGE strings, not log
            # messages) -- Sentry itself gets aggregate counts via
            # set_context below, never a per-guest message.
            logger.exception("Guest cleanup failed to purge guest %s", guest_id)
            failure_count += 1
            last_failure = exc

    # One per-run summary log line (scanned/purged/games_deleted).
    logger.info(
        "Guest cleanup tick: scanned=%d purged=%d games_deleted=%d failed=%d",
        scanned,
        purged,
        games_deleted,
        failure_count,
    )

    if last_failure is not None:
        sentry_sdk.set_tag("source", "guest_cleanup")
        sentry_sdk.set_context(
            "guest_cleanup",
            {"scanned": scanned, "purged": purged, "failed": failure_count},
        )
        sentry_sdk.capture_exception(last_failure)


# Daily in-process asyncio task, following the exact
# run_periodic_reaper pattern (app/services/import_service.py), with no
# external cron/systemd infra.
async def run_periodic_guest_cleanup() -> None:
    """Periodically purge game data for guests inactive >= 30 days.

    Sleeps `_GUEST_CLEANUP_FIRST_DELAY_SECONDS` before the first tick (so a
    cold-start cleanup does not race app boot), then
    `_GUEST_CLEANUP_INTERVAL_SECONDS` between ticks.

    A cleanup_inactive_guests exception is caught here (per-tick, not
    per-guest — per-guest isolation already happens inside
    cleanup_inactive_guests itself), logged, and reported to
    Sentry; the loop always continues to the next tick.

    Wired in app/main.py lifespan — started on startup, cancelled and awaited on
    shutdown alongside the other background loops.
    """
    delay_seconds = _GUEST_CLEANUP_FIRST_DELAY_SECONDS
    while True:
        await asyncio.sleep(delay_seconds)
        delay_seconds = _GUEST_CLEANUP_INTERVAL_SECONDS
        # Per-tick isolation scope -- a background loop must never
        # write to the shared lifespan scope (AsyncioIntegration is not
        # enabled; see app/main.py's create_task comment for why).
        with sentry_sdk.isolation_scope():
            try:
                await cleanup_inactive_guests()
            except Exception:
                logger.exception("Periodic guest cleanup failed")
                sentry_sdk.set_tag("source", "guest_cleanup")
                sentry_sdk.capture_exception()
