"""Engine, payload builder and cache for the Activity Pulse dashboard.

Consumed by `app/routers/admin_activity.py`, which serves the payload to the
superuser-only `/activity` page. Importing this module has NO side effects: no
engine is opened at import time, so the router can build its cache lazily on
first request rather than opening a connection during every pytest session.
"""

import asyncio
import datetime

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from typing import Final

from app.services import activity_queries as queries
from app.services.activity_feedback import fetch_feedback
from app.services.activity_sparring import (
    fetch_sparring_checks,
    fetch_sparring_game_scores,
    fetch_sparring_return,
    fetch_sparring_sessions,
    fetch_sparring_switches,
)
from app.services.activity_threat_reports import fetch_threat_check_reports
from app.services.activity_trends import fetch_guest_registration, fetch_returning_users

# The date users.promoted_at started recording (see the migration in
# alembic/versions/). Production only begins stamping rows at the first deploy
# on or after this date, so guest-conversion history before it is a floor
# (Google-only, recovered by the migration backfill with the row's signup date
# standing in for the unrecoverable true promotion date), not the true rate.
PROMOTED_AT_SINCE: Final[str] = "2026-08-23"

# First day of the guest registration trend: the first full day of recording.
_GUEST_TREND_START: Final[datetime.date] = datetime.date.fromisoformat(
    PROMOTED_AT_SINCE
) + datetime.timedelta(days=1)

# The /activity page is manual-refresh only, but build_payload runs about 30
# SQL statements sequentially against production. This
# TTL bounds that load no matter how many superuser tabs are open, while still
# refreshing within a normal monitoring session.
CACHE_TTL_SECONDS: Final[int] = 300

# One connection is plenty: the payload is built by a single sequential pass and
# results are cached, so concurrency here would only add load on the database.
_POOL_SIZE = 1

# The key space is every (range_key, start, end) a caller can name, so
# StatsCache evicts the oldest entry once a fresh build would exceed this.
_MAX_ENTRIES: Final[int] = 16


def build_readonly_engine(url: str, application_name: str) -> AsyncEngine:
    """Open a read-only engine against `url`.

    ``default_transaction_read_only`` is a server setting applied per connection:
    every transaction on this engine starts read-only, so an accidental write
    fails with a Postgres error rather than mutating data.
    """
    return create_async_engine(
        url,
        pool_size=_POOL_SIZE,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={
            "server_settings": {
                "default_transaction_read_only": "on",
                "application_name": application_name,
            }
        },
    )


async def build_payload(
    engine: AsyncEngine, request: queries.WindowRequest, now_utc: datetime.datetime
) -> queries.Payload:
    """Run every dashboard query, for `request` alone, in one read-only connection.

    `now_utc` comes from the caller (ultimately `Depends(dev_now_utc)`), never
    an inline clock read, so the resolved window is reproducible under the
    dev-clock override.
    """
    async with engine.connect() as conn:
        window = await queries.fetch_window(conn, request, now_utc)
        end = window.window_end
        # The two lists of user texts have no end date in a preset range. Reports made under the
        # dev clock are stored with its shifted date, so an end at the last tracked day hid them.
        # In production no row is dated past today, so nothing changes there.
        list_end = request.end
        # Reference date for the Open vs Abandoned session derivation. The same
        # `now_utc.date()` the router's `_build_window_request` and
        # `resolve_window` use, so the dev-clock override carries through.
        today = now_utc.date()
        # The last complete day: growth-accounting weeks are counted back from
        # it so the current partial day never shortens the newest week.
        last_complete = datetime.date.fromisoformat(window.days[window.last_complete_index])
        return queries.Payload(
            generated_at=now_utc.isoformat(),
            promoted_since=PROMOTED_AT_SINCE,
            facts_since=queries.RETAINED_FACTS_SINCE.isoformat(),
            range=window.range_key,
            data_start=window.data_start.isoformat(),
            days=window.days,
            window_start_index=window.window_start_index,
            last_complete_index=window.last_complete_index,
            activity=await queries.fetch_activity(
                conn, window.lead_in_start, window.window_start, end
            ),
            growth=await queries.fetch_growth_accounting(conn, window.window_start, last_complete),
            cohort_retention=await queries.fetch_cohort_retention(
                conn, window.window_start, end, today=today
            ),
            guest_registration=await fetch_guest_registration(
                conn, _GUEST_TREND_START, today=today
            ),
            returning_users=await fetch_returning_users(
                conn, window.data_start, today - datetime.timedelta(days=1)
            ),
            signups=await queries.fetch_signups(conn, window.window_start, end),
            bot=await queries.fetch_bot_games(conn, window.window_start, end),
            train=await queries.fetch_train(conn, window.window_start, end, today=today),
            train_tenure=await queries.fetch_train_tenure(conn, window.window_start, end),
            train_funnel=await queries.fetch_train_funnel(
                conn, window.window_start, window.data_start, end
            ),
            solves=await queries.fetch_solves(conn, window.window_start, end),
            puzzle_difficulty=await queries.fetch_puzzle_difficulty(conn, window.window_start, end),
            blunder_check_sessions=await queries.fetch_blunder_check_sessions(
                conn, window.window_start, end, today=today
            ),
            blunder_check_windows=await queries.fetch_blunder_check_windows(
                conn, window.window_start, end
            ),
            blunder_check_difficulty=await queries.fetch_blunder_check_difficulty(
                conn, window.window_start, end
            ),
            threat_check_sessions=await queries.fetch_threat_check_sessions(
                conn, window.window_start, end, today=today
            ),
            threat_check_windows=await queries.fetch_threat_check_windows(
                conn, window.window_start, end
            ),
            threat_check_difficulty=await queries.fetch_threat_check_difficulty(
                conn, window.window_start, end
            ),
            threat_check_reports=await fetch_threat_check_reports(
                conn, window.window_start, list_end
            ),
            sparring_sessions=await fetch_sparring_sessions(
                conn, window.window_start, end, today=today
            ),
            sparring_return=await fetch_sparring_return(
                conn, window.window_start, end, today=today
            ),
            sparring_checks=await fetch_sparring_checks(conn, window.window_start, end),
            sparring_game_scores=await fetch_sparring_game_scores(conn, window.window_start, end),
            sparring_switches=await fetch_sparring_switches(conn, window.window_start, end),
            feedback=await fetch_feedback(conn, window.window_start, list_end),
            imports=await queries.fetch_imports(conn, window.window_start, end),
            persona=await queries.fetch_persona(conn, window.window_start, end),
            bot_players=await queries.fetch_bot_players(conn, window.window_start, end),
            elo=await queries.fetch_elo(conn, window.window_start, end),
            funnel=await queries.fetch_funnel(conn, window.window_start, end),
            stick=await queries.fetch_stickiness(conn, window.window_start, end),
            conversion=await queries.fetch_conversion(conn, window.window_start, end),
            conversion_compare=await queries.fetch_conversion_compare(
                conn, window.window_start, end
            ),
            purged_excluded=await queries.fetch_purged_excluded(conn, window.window_start, end),
        )


class StatsCache:
    """Serves one payload PER REQUESTED WINDOW, refreshing each window at most
    once per TTL.

    A SINGLE `asyncio.Lock` guards every window, not one lock per window. The
    read-only engine (`build_readonly_engine`) is opened with `pool_size=1` and
    `max_overflow=0`, so if two windows were allowed to build concurrently
    under separate locks, two cold misses on different windows could each try
    to check out the one available connection at once. Serialising every
    build — including builds for DIFFERENT windows — behind one lock is what
    prevents that contention; it costs throughput only when two different
    windows are both requested cold at the same instant, which this
    manual-refresh, superuser-only page essentially never does.

    `start`/`end` make the key space every distinct date pair a caller can
    name, so `_MAX_ENTRIES` bounds how many payloads stay resident.
    """

    def __init__(self, engine: AsyncEngine, ttl_seconds: int) -> None:
        self._engine = engine
        self._ttl = ttl_seconds
        self._lock = asyncio.Lock()
        # One (payload, fetched_at) entry per requested window, so each
        # window ages on its own TTL independently of the others.
        self._entries: dict[queries.WindowRequest, tuple[queries.Payload, float]] = {}

    async def get(
        self,
        request: queries.WindowRequest,
        *,
        now_utc: datetime.datetime,
        force: bool = False,
    ) -> queries.Payload:
        loop = asyncio.get_running_loop()
        async with self._lock:
            entry = self._entries.get(request)
            fresh = entry is not None and loop.time() - entry[1] < self._ttl
            if fresh and not force:
                assert entry is not None
                return entry[0]
            # `force` (from `?refresh=1`) rebuilds ONLY `request`'s entry.
            # Dropping every entry would force future cold rebuilds for a
            # refresh the operator only asked for on the one window in front
            # of them.
            payload = await build_payload(self._engine, request, now_utc)
            self._entries[request] = (payload, loop.time())
            self._evict_oldest()
            return payload

    def _evict_oldest(self) -> None:
        """Drop the oldest entries (by fetched_at) until the cache is within
        `_MAX_ENTRIES`. Bounds resident payloads, since the key space is
        every date pair a caller can name."""
        while len(self._entries) > _MAX_ENTRIES:
            oldest_key = min(self._entries, key=lambda key: self._entries[key][1])
            del self._entries[oldest_key]

    async def dispose(self) -> None:
        """Dispose the underlying engine's connection pool."""
        await self._engine.dispose()
