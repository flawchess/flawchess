"""Read-only queries backing the activity dashboard.

Every function here takes an open ``AsyncConnection`` and returns plain JSON-able
data. No ORM models, no writes: the connection is opened with
``default_transaction_read_only`` so a stray statement fails loudly rather than
touching production. The only app imports are the ``WindowCase`` and ``WindowOutcome`` IntEnums, used
as constants, never to query through the ORM.
"""

import datetime
from decimal import Decimal
from typing import Any, Final, Literal, NamedTuple, TypedDict

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.models.blunder_check import FIRST_ATTEMPT, WindowCase, WindowOutcome
from app.models.drill_solve import DrillMoveQuality
from app.models.threat_check import AnswerResult
from app.models.threat_check import WindowOutcome as ThreatWindowOutcome
from app.services.activity_feedback import FeedbackRow
from app.services.activity_disagree_reports import DisagreeReportRow

# Bot ratings with fewer games than this are dropped from the score-by-rating
# chart -- below it a single session swings the number by tens of points.
MIN_GAMES_PER_ELO: Final[int] = 10

# "Imported a real library" threshold for the last funnel stage.
FUNNEL_GAMES_THRESHOLD: Final[int] = 100

# The four presets the global time-range filter offers. These are the only
# preset keys -- ?range= never accepts anything else. An explicit start/end
# pair is not a fifth preset key; it is reported back to the client as
# SelectedRange's extra "custom" value.
RangeKey = Literal["all", "d90", "d30", "d7"]

# What the payload's `range` field reports back: the four presets, plus
# "custom" when the caller supplied an explicit start/end pair instead of a
# preset key.
SelectedRange = Literal["all", "d90", "d30", "d7", "custom"]

# Window length in calendar days per range key, `None` for the all-time key
# (which has no fixed span -- its window always starts at the data's first
# tracked day). The only place 7/30/90 may appear in a window expression.
RANGE_WINDOW_DAYS: Final[dict[RangeKey, int | None]] = {
    "all": None,
    "d90": 90,
    "d30": 30,
    "d7": 7,
}

# The widest rolling window on the page is the 30-day MAU; 29 PRIOR days (its
# own day already counts toward the 30) are enough lookback for the window's
# first visible day to already be a correct 30-day MAU and a correct 7-day
# WAU, without shipping a whole extra window's worth
# of data the client would have to plot and then hide.
ROLLING_LEAD_IN_DAYS: Final[int] = 29

# Growth accounting and cohort retention both count in 7-day blocks.
DAYS_PER_WEEK: Final[int] = 7

# How many weeks after the first tracked day the cohort retention curve follows.
RETENTION_MAX_WEEKS: Final[int] = 12

# Tenure buckets (days since account creation) for the completed-Train-sessions
# split: below the first bound a user is "new", from the second on "established".
TENURE_NEW_DAYS: Final[int] = 7
TENURE_ESTABLISHED_DAYS: Final[int] = 30

# promoted_at is stamped by app/services/guest_service.py on both promotion
# paths (Google and email/password) in the same UPDATE that flips is_guest;
# NULL means never promoted. Rows created before the column shipped were
# backfilled from the old Google-only detection rule (empty password hash)
# with promoted_at set to the row's created_at (signup date, not the true
# historical promotion date — that is unrecoverable), so the early part of
# the series is a floor rather than the true rate, and a promotion-date time
# series is only meaningful from activity_stats.PROMOTED_AT_SINCE onward.
_PROMOTED_GUEST = "u.promoted_at IS NOT NULL"

# Cohort for the conversion queries below: rows that are still guest sessions,
# plus rows that were guest sessions and have since been promoted in place.
# Must use promoted_at (not the old password-hash test) or email/password
# converts fall out of the denominator and inflate the rate.
_GUEST_COHORT = "(u.is_guest OR u.promoted_at IS NOT NULL)"

# users.games_purged_at carries the real purge time only from this date on (the
# migration that added the retained import facts). An older stamp is the
# migration's estimate for an account whose import_jobs were already gone, so
# its first_import_started_at / lifetime_games_imported read as "never
# imported" although it had imported. Those accounts stay out of the import
# cohort cards; `fetch_purged_excluded` counts them.
RETAINED_FACTS_SINCE: Final[datetime.date] = datetime.date(2026, 9, 17)

# Bug fix: the import cohort cards dropped EVERY purged account
# (`games_purged_at IS NULL`). That was harmless while purges were rare, but
# the guest cleanup purges every guest after 30 idle days, most of whom never
# imported, so the guest funnel kept only the engaged guests (prod, 2026-12:
# 44% of guest sessions imported a game, the card showed 69%). A purge since
# RETAINED_FACTS_SINCE loses no import fact, so only the older, estimated
# stamps are excluded. Expects `users` aliased as `u` and a `:facts_since` bind.
_IMPORT_FACTS_KEPT = (
    "(u.games_purged_at IS NULL OR u.games_purged_at >= CAST(:facts_since AS date))"
)
_IMPORT_FACTS_LOST = (
    "(u.games_purged_at IS NOT NULL AND u.games_purged_at < CAST(:facts_since AS date))"
)

# fetch_train_funnel's all-time control line must keep meaning "all time" even
# when the windowed run is bounded to an explicit end date (see
# fetch_train_funnel's docstring).
_ALL_TIME_END: Final[datetime.date] = datetime.date(9999, 12, 31)


def _end_exclusive(window_end: datetime.date) -> datetime.date:
    """The day AFTER `window_end`, for use as an exclusive upper bound.

    The bounded columns across the fetch_* helpers below are a mix of `date`
    (`activity_date`, `session_date`) and timestamp (`created_at`, `played_at`,
    `solved_at`, `started_at`). `< CAST(:last AS date)` against the day after
    the selected end is the one predicate form that is correct for both --
    `<= :end` would drop every timestamped row after midnight on the end date.
    """
    return window_end + datetime.timedelta(days=1)


class WindowRequest(NamedTuple):
    """What a caller asked for: a preset key, or an explicit inclusive date
    range. `start` and `end` are set together or not at all -- the router
    enforces that before building this."""

    range_key: RangeKey = "all"
    start: datetime.date | None = None
    end: datetime.date | None = None


class Payload(TypedDict):
    """The complete dashboard dataset, as served to the page."""

    generated_at: str
    promoted_since: str
    facts_since: str
    range: SelectedRange
    data_start: str
    days: list[str]
    window_start_index: int
    last_complete_index: int
    activity: list[list[int]]
    growth: list[list[Any]]
    cohort_retention: list[list[Any]]
    guest_registration: list[list[Any]]
    returning_users: list[list[Any]]
    signups: list[list[Any]]
    bot: list[list[Any]]
    train: list[list[Any]]
    train_tenure: list[list[Any]]
    train_funnel: dict[str, Any]
    solves: list[list[Any]]
    puzzle_difficulty: list[list[Any]]
    blunder_check_sessions: list[list[Any]]
    blunder_check_windows: list[list[Any]]
    blunder_check_difficulty: list[list[Any]]
    threat_check_sessions: list[list[Any]]
    threat_check_windows: list[list[Any]]
    threat_check_difficulty: list[list[Any]]
    sparring_sessions: list[list[Any]]
    sparring_return: dict[str, int]
    sparring_checks: list[list[Any]]
    sparring_game_scores: list[list[Any]]
    sparring_switches: list[list[Any]]
    disagree_reports: list[DisagreeReportRow]
    feedback: list[FeedbackRow]
    imports: list[list[Any]]
    persona: list[list[Any]]
    bot_players: int
    elo: list[list[int]]
    funnel: list[list[Any]]
    stick: list[list[Any]]
    conversion: dict[str, Any]
    conversion_compare: list[list[Any]]
    purged_excluded: dict[str, int]


async def _scalar_date(conn: AsyncConnection, sql: str) -> datetime.date:
    result = await conn.execute(text(sql))
    value = result.scalar_one()
    assert isinstance(value, datetime.date)
    return value


async def _rows(conn: AsyncConnection, sql: str, **params: Any) -> list[Any]:
    result = await conn.execute(text(sql), params)
    return list(result.all())


def _json_safe(value: Any) -> Any:
    """Coerce a DB value into something ``json`` can encode.

    Dates become YYYY-MM-DD. Postgres ``numeric`` (from round/avg) arrives as
    ``Decimal``, which the JSON encoder rejects, so it is narrowed to int when
    integral and float otherwise.
    """
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _table(rows: list[Any]) -> list[list[Any]]:
    return [[_json_safe(v) for v in row] for row in rows]


class ResolvedWindow(NamedTuple):
    """A range key (or an explicit date pair) turned into concrete dates
    against a real dataset."""

    range_key: SelectedRange
    data_start: datetime.date
    lead_in_start: datetime.date
    window_start: datetime.date
    window_end: datetime.date
    days: list[str]
    window_start_index: int
    last_complete_index: int


def resolve_window(
    range_key: RangeKey,
    now_utc: datetime.datetime,
    data_start: datetime.date,
    data_end: datetime.date,
    *,
    custom_start: datetime.date | None = None,
    custom_end: datetime.date | None = None,
) -> ResolvedWindow:
    """Turn a range key -- or an explicit `custom_start`/`custom_end` pair --
    into concrete window dates.

    Two clamps make the result provably safe regardless of the dataset shape:

    - `window_start` is clamped UP to `data_start` so a wide window (e.g. a
      90-day window over a 10-day-old dataset) never starts before any data
      exists -- the window degrades to "all the data there is" rather than
      producing a negative-width result (the short-dataset case).
    - `window_start` is also clamped DOWN to `window_end` so a dataset with no
      recent activity at all (e.g. a 7-day window requested weeks after the
      last tracked row) still yields a `window_start_index` inside
      `[0, len(days) - 1]` instead of pointing past the end of `days`
      (the stale-dataset case). For a preset, `window_end` is `data_end`; for
      a custom window it is the caller's `custom_end`.

    `lead_in_start` is ALSO clamped down to `window_start` -- a guard, not
    cosmetics: a custom window that ends before `data_start` would otherwise
    produce `lead_in_start > window_start`, an empty `days` list and an
    out-of-range `window_start_index` that crashes the page. For every preset
    this clamp is a no-op (`window_start` is already `>= lead_in_start`).

    `today` is taken from `now_utc`, never from an inline clock read, so the
    window is reproducible under the dev-clock override.
    """
    today = now_utc.date()
    if custom_start is not None and custom_end is not None:
        selected_key: SelectedRange = "custom"
        window_end = custom_end
        raw_cutoff = custom_start
    else:
        selected_key = range_key
        window_end = data_end
        span = RANGE_WINDOW_DAYS[range_key]
        raw_cutoff = data_start if span is None else today - datetime.timedelta(days=span - 1)
    window_start = min(max(raw_cutoff, data_start), window_end)
    lead_in_start = min(
        max(window_start - datetime.timedelta(days=ROLLING_LEAD_IN_DAYS), data_start),
        window_start,
    )
    days = [
        (lead_in_start + datetime.timedelta(days=offset)).isoformat()
        for offset in range((window_end - lead_in_start).days + 1)
    ]
    window_start_index = (window_start - lead_in_start).days
    # A today-only window still lands safely here: `days` carries the 30-day
    # lead-in in front of today, so this index points at yesterday, and
    # render.js's `Math.max(0, last_complete_index - window_start_index)`
    # resolves the single visible day to index 0.
    last_complete_index = len(days) - (2 if window_end >= today and len(days) > 1 else 1)
    return ResolvedWindow(
        range_key=selected_key,
        data_start=data_start,
        lead_in_start=lead_in_start,
        window_start=window_start,
        window_end=window_end,
        days=days,
        window_start_index=window_start_index,
        last_complete_index=last_complete_index,
    )


async def fetch_window(
    conn: AsyncConnection, request: WindowRequest, now_utc: datetime.datetime
) -> ResolvedWindow:
    """Read the dataset's real span and resolve `request` against it."""
    data_start = await _scalar_date(conn, "SELECT min(activity_date) FROM user_activity")
    data_end = await _scalar_date(conn, "SELECT max(activity_date) FROM user_activity")
    return resolve_window(
        request.range_key,
        now_utc,
        data_start,
        data_end,
        custom_start=request.start,
        custom_end=request.end,
    )


async def fetch_activity(
    conn: AsyncConnection,
    lead_in_start: datetime.date,
    window_start: datetime.date,
    window_end: datetime.date,
) -> list[list[int]]:
    """One row per (user, day): [dense_user_index, day_index, is_guest, active_hours, is_entrant, from_guest].

    ``is_entrant`` is 1 when the user's global first tracked day -- computed
    over the WHOLE `user_activity` table, not just the rows scanned here -- is
    on or after `window_start`. That is what lets render.js's `retention()`
    treat "first tracked day inside the selected window" as the cohort;
    it is 1 for every row when the range is all-time, since `window_start`
    then equals `data_start`.

    ``from_guest`` is 1 when the user STARTED as a guest, promoted since or
    not. `retention()` splits by it, never by ``is_guest``: see
    `fetch_cohort_retention`.

    The real user id is replaced by a per-request dense index (used only for
    distinct-user counting), so no account identifier leaves the database.
    """
    rows = await _rows(
        conn,
        f"""
        WITH first_seen AS (
            SELECT user_id, min(activity_date) AS first_day
            FROM user_activity
            GROUP BY 1
        )
        SELECT a.user_id, (a.activity_date - CAST(:lead_in AS date)) AS day_index,
               CASE WHEN u.is_guest THEN 1 ELSE 0 END AS is_guest,
               a.activity_count,
               CASE WHEN f.first_day >= CAST(:window_start AS date) THEN 1 ELSE 0 END AS is_entrant,
               CASE WHEN {_GUEST_COHORT} THEN 1 ELSE 0 END AS from_guest
        FROM user_activity a
        JOIN users u ON u.id = a.user_id
        JOIN first_seen f ON f.user_id = a.user_id
        WHERE a.activity_date >= CAST(:lead_in AS date)
          AND a.activity_date < CAST(:last AS date)
        ORDER BY a.activity_date, a.user_id
        """,
        lead_in=lead_in_start,
        window_start=window_start,
        last=_end_exclusive(window_end),
    )
    # user_id is kept only as a within-request identity for distinct counting;
    # it is renumbered densely so no real account id reaches the browser.
    dense: dict[int, int] = {}
    out: list[list[int]] = []
    for user_id, day_index, is_guest, hours, is_entrant, from_guest in rows:
        dense.setdefault(user_id, len(dense))
        out.append(
            [
                dense[user_id],
                int(day_index),
                int(is_guest),
                int(hours),
                int(is_entrant),
                int(from_guest),
            ]
        )
    return out


async def fetch_growth_accounting(
    conn: AsyncConnection, window_start: datetime.date, anchor: datetime.date
) -> list[list[Any]]:
    """Weekly user flow: [week_end, is_guest, new, retained, resurrected, churned].

    Weeks are 7-day blocks counted BACK from `anchor` (the last complete day),
    so every bar is a full week and the current partial day never deflates the
    newest one. Only blocks that start on or after `window_start` are returned,
    oldest first, with one row per audience (0 registered, 1 guest) per block,
    zero-filled.

    For a block: `new` users have their first tracked day in it, `retained`
    were also active in the block before, `resurrected` were not but have an
    earlier first tracked day, and `churned` were active in the block before
    and are absent from this one. So active(block) = new + retained +
    resurrected, and active(block) - active(previous) = new + resurrected -
    churned. "First tracked day" is the first `user_activity` row, so accounts
    older than the table count as new in the week tracking began.
    """
    blocks = ((anchor - window_start).days + 1) // DAYS_PER_WEEK
    if blocks <= 0:
        return []
    rows = await _rows(
        conn,
        f"""
        WITH blk AS (
            -- One extra block in front of the oldest shown one: it is the
            -- "previous week" that block's retained/churned counts need.
            SELECT DISTINCT a.user_id, (CAST(:anchor AS date) - a.activity_date) / {DAYS_PER_WEEK} AS k
            FROM user_activity a
            WHERE a.activity_date <= CAST(:anchor AS date)
              AND a.activity_date > CAST(:anchor AS date) - (:blocks + 1) * {DAYS_PER_WEEK}
        ),
        first_seen AS (
            SELECT user_id, min(activity_date) AS first_day FROM user_activity GROUP BY 1
        ),
        flow AS (
            SELECT b.k, b.user_id,
                   CASE WHEN (CAST(:anchor AS date) - f.first_day) / {DAYS_PER_WEEK} = b.k
                        THEN 1 ELSE 0 END AS is_new,
                   CASE WHEN p.user_id IS NOT NULL THEN 1 ELSE 0 END AS is_retained,
                   0 AS is_churned
            FROM blk b
            JOIN first_seen f ON f.user_id = b.user_id
            LEFT JOIN blk p ON p.user_id = b.user_id AND p.k = b.k + 1
            WHERE b.k < :blocks
            UNION ALL
            SELECT p.k - 1, p.user_id, 0, 0, 1
            FROM blk p
            WHERE p.k >= 1
              AND NOT EXISTS (SELECT 1 FROM blk c WHERE c.user_id = p.user_id AND c.k = p.k - 1)
        )
        SELECT fl.k, CASE WHEN u.is_guest THEN 1 ELSE 0 END AS is_guest,
               sum(fl.is_new) AS new,
               sum(fl.is_retained) AS retained,
               sum(1 - fl.is_new - fl.is_retained - fl.is_churned) AS resurrected,
               sum(fl.is_churned) AS churned
        FROM flow fl JOIN users u ON u.id = fl.user_id
        GROUP BY 1, 2
        """,
        anchor=anchor,
        blocks=blocks,
    )
    by_key = {(int(r[0]), int(r[1])): [int(v) for v in r[2:]] for r in rows}
    out: list[list[Any]] = []
    for k in range(blocks - 1, -1, -1):
        week_end = (anchor - datetime.timedelta(days=k * DAYS_PER_WEEK)).isoformat()
        for is_guest in (0, 1):
            out.append([week_end, is_guest, *by_key.get((k, is_guest), [0, 0, 0, 0])])
    return out


async def fetch_cohort_retention(
    conn: AsyncConnection,
    window_start: datetime.date,
    window_end: datetime.date,
    *,
    today: datetime.date,
) -> list[list[Any]]:
    """Week-N retention by entry month: [cohort 'YYYY-MM', from_guest, week_n, eligible, active].

    A user is in the cohort of the month of their first tracked day, and is
    `active` in week N when seen on any of days 7(N-1)+1 .. 7N after it. Unlike
    the cumulative "Do they come back?" curve, each week is its own bucket, so
    the line shows whether retention flattens or keeps falling. A user is
    `eligible` for week N only once that whole week lies before `today`, so a
    young cohort is never deflated by recency; (cohort, week) pairs nobody is
    eligible for are absent.

    Bug fix: the split used the CURRENT ``is_guest`` flag, which moved every
    promoted guest to the registered side. Those are the guests most likely to
    return, so guest retention read too low (prod, 2026-12: 17% back within 14
    days instead of 23%) and would have dropped further with every rise in the
    registration rate. ``_GUEST_COHORT`` splits by how the user started.

    Cohort card: windowed on the first tracked day (entry) only, bounded on
    both sides; entrants are followed forward to `today`, not to `window_end`.
    """
    return _table(
        await _rows(
            conn,
            f"""
            WITH first_seen AS (
                SELECT user_id, min(activity_date) AS first_day FROM user_activity GROUP BY 1
            ),
            cohort AS (
                SELECT f.user_id, f.first_day,
                       CASE WHEN {_GUEST_COHORT} THEN 1 ELSE 0 END AS from_guest
                FROM first_seen f JOIN users u ON u.id = f.user_id
                WHERE f.first_day >= CAST(:first AS date) AND f.first_day < CAST(:last AS date)
            )
            SELECT to_char(c.first_day, 'YYYY-MM') AS cohort, c.from_guest, w.n AS week_n,
                   count(*) AS eligible,
                   count(*) FILTER (WHERE EXISTS (
                       SELECT 1 FROM user_activity a
                       WHERE a.user_id = c.user_id
                         AND a.activity_date > c.first_day + (w.n - 1) * {DAYS_PER_WEEK}
                         AND a.activity_date <= c.first_day + w.n * {DAYS_PER_WEEK}
                   )) AS active
            FROM cohort c CROSS JOIN generate_series(1, {RETENTION_MAX_WEEKS}) AS w(n)
            WHERE c.first_day + w.n * {DAYS_PER_WEEK} < CAST(:today AS date)
            GROUP BY 1, 2, 3
            ORDER BY 1, 3, 2
            """,
            first=window_start,
            last=_end_exclusive(window_end),
            today=today,
        )
    )


async def fetch_signups(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    return _table(
        await _rows(
            conn,
            """
            SELECT CAST(created_at AS date) AS day,
                   count(*) FILTER (WHERE NOT is_guest) AS registered,
                   count(*) FILTER (WHERE is_guest) AS guests
            FROM users
            WHERE created_at >= CAST(:first AS date) AND created_at < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            first=window_start,
            last=_end_exclusive(window_end),
        )
    )


async def fetch_bot_games(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Daily bot games: [day, games, users, avg_elo, human_wins, draws, sparring].

    ``games`` and ``users`` cover all bot games, ``sparring`` of them are finished Sparring games
    (Phase 288), which are stored like any other bot game. The average rating and the results are
    those of the regular games only: Sparring prompts the player before each move, and its own card
    has its results. ``avg_elo`` is null on a day with Sparring games alone.

    Result is stored from White's side, so the human's score is recovered by comparing
    ``user_color`` against ``result``."""
    return _table(
        await _rows(
            conn,
            """
            SELECT CAST(g.played_at AS date) AS day, count(*) AS games,
                   count(DISTINCT g.user_id) AS users,
                   round(avg(b.nominal_elo) FILTER (WHERE s.id IS NULL)) AS avg_elo,
                   count(*) FILTER (WHERE s.id IS NULL
                       AND ((g.user_color::text = 'white' AND g.result::text = '1-0')
                            OR (g.user_color::text = 'black' AND g.result::text = '0-1'))) AS human_wins,
                   count(*) FILTER (WHERE s.id IS NULL AND g.result::text = '1/2-1/2') AS draws,
                   count(s.id) AS sparring
            FROM bot_game_settings b JOIN games g ON g.id = b.game_id
            LEFT JOIN sparring_games s ON s.game_id = g.id
            WHERE g.played_at >= CAST(:cutoff AS date) AND g.played_at < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            cutoff=window_start,
            last=_end_exclusive(window_end),
        )
    )


async def fetch_bot_players(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> int:
    """Distinct humans who have played at least one bot game in the window."""
    rows = await _rows(
        conn,
        """
        SELECT count(DISTINCT g.user_id) FROM bot_game_settings b
        JOIN games g ON g.id = b.game_id
        WHERE g.played_at >= CAST(:cutoff AS date) AND g.played_at < CAST(:last AS date)
        """,
        cutoff=window_start,
        last=_end_exclusive(window_end),
    )
    return int(rows[0][0])


# Session outcome derivation for all three Train modes (drill_sessions,
# blunder_check_sessions, threat_check_sessions), written once so the queries
# cannot drift.
#
# A session is Completed (status 'completed'), Open (still inside its window),
# or Abandoned (its window has passed without completion). The stored status
# alone is misleading: expiry is lazy. `expire_stale_sessions` in
# app/repositories/train_repository.py and app/repositories/blunder_check_repository.py
# flips open -> expired only when the SAME user next composes a session, so a
# user who never returns keeps a permanently 'open' row (prod at planning
# time: 331 puzzle rows stored 'open' with expires_on already past, against 5
# genuinely open). This engine is read-only, so the fix is at query time: an
# 'open' row whose expires_on is on or before the reference date is Abandoned.
# No row is written and there is no sweep job.
#
# expires_on is a user-local date while :today is the UTC date of
# build_payload's now_utc, so a row can be off by one day at the timezone edge.
# That is accepted.
_SESSION_OPEN_NOW = "(status = 'open' AND expires_on > CAST(:today AS date))"
_SESSION_ABANDONED = (
    "(status = 'expired' OR (status = 'open' AND expires_on <= CAST(:today AS date)))"
)

# A puzzle session counts only if somebody actually started it. Until Phase 269
# (2026-12) /train composed and persisted a drill_sessions row on page mount (a
# status read), so an untouched row was a page view, not a session (230 of the
# 331 stale-open prod rows). Since Phase 269 a row is composed on Start and
# stamped entered, so the predicate only matters for older rows. Started = completed, OR entered (Start/Resume pressed), OR has a
# solved puzzle. The completed and solve fallbacks are required because
# entered_at exists only since 2026-09-27 and 384 completed rows have it NULL.
# A pre-2026-09-27 expired row that was entered but has no solve cannot be told
# apart from a page view and is excluded; that is accepted. Expects the table
# aliased as `d`.
_PUZZLE_SESSION_STARTED = """(
    d.status = 'completed'
    OR d.entered_at IS NOT NULL
    OR EXISTS (
        SELECT 1 FROM drill_solves s WHERE s.session_id = d.id AND s.solved_at IS NOT NULL
    )
)"""


async def fetch_train(
    conn: AsyncConnection,
    window_start: datetime.date,
    window_end: datetime.date,
    *,
    today: datetime.date,
) -> list[list[Any]]:
    """Personalized Puzzles sessions per day by derived outcome.

    Rows: [day, sessions, users, completed, abandoned, open, puzzles]. Counts
    started sessions only; outcomes follow the derivation documented above
    `_SESSION_OPEN_NOW`. `today` is the reference date for Open vs Abandoned.
    """
    return _table(
        await _rows(
            conn,
            f"""
            SELECT session_date AS day, count(*) AS sessions,
                   count(DISTINCT user_id) AS users,
                   count(*) FILTER (WHERE status = 'completed') AS completed,
                   count(*) FILTER (WHERE {_SESSION_ABANDONED}) AS abandoned,
                   count(*) FILTER (WHERE {_SESSION_OPEN_NOW}) AS open,
                   sum(puzzle_count) AS puzzles
            FROM drill_sessions d
            WHERE session_date >= CAST(:cutoff AS date) AND session_date < CAST(:last AS date)
              AND {_PUZZLE_SESSION_STARTED}
            GROUP BY 1 ORDER BY 1
            """,
            cutoff=window_start,
            last=_end_exclusive(window_end),
            today=today,
        )
    )


async def fetch_blunder_check_sessions(
    conn: AsyncConnection,
    window_start: datetime.date,
    window_end: datetime.date,
    *,
    today: datetime.date,
) -> list[list[Any]]:
    """Blunder Check sessions per day by derived outcome.

    Rows: [day, sessions, users, completed, abandoned, open, windows_composed],
    windows_composed = sum(window_count). Every row counts as started: Blunder
    Check sessions are created only by an explicit POST /sessions, not on page
    mount. Outcomes follow the derivation documented above `_SESSION_OPEN_NOW`.
    """
    return await _fetch_check_sessions(
        conn, "blunder_check_sessions", window_start, window_end, today=today
    )


async def fetch_threat_check_sessions(
    conn: AsyncConnection,
    window_start: datetime.date,
    window_end: datetime.date,
    *,
    today: datetime.date,
) -> list[list[Any]]:
    """Threat Check sessions per day by derived outcome, rows as in
    `fetch_blunder_check_sessions`.

    A session prepared ahead of time ('prepared') is not a session yet: nobody
    pressed Start. It has no `session_date` (CHECK constraint), so the date
    bounds drop it. Every dated row was started.
    """
    return await _fetch_check_sessions(
        conn, "threat_check_sessions", window_start, window_end, today=today
    )


async def _fetch_check_sessions(
    conn: AsyncConnection,
    table: Literal["blunder_check_sessions", "threat_check_sessions"],
    window_start: datetime.date,
    window_end: datetime.date,
    *,
    today: datetime.date,
) -> list[list[Any]]:
    """The shared body of the two sequence modes' sessions-per-day queries."""
    return _table(
        await _rows(
            conn,
            f"""
            SELECT session_date AS day, count(*) AS sessions,
                   count(DISTINCT user_id) AS users,
                   count(*) FILTER (WHERE status = 'completed') AS completed,
                   count(*) FILTER (WHERE {_SESSION_ABANDONED}) AS abandoned,
                   count(*) FILTER (WHERE {_SESSION_OPEN_NOW}) AS open,
                   sum(window_count) AS windows_composed
            FROM {table}
            WHERE session_date >= CAST(:cutoff AS date) AND session_date < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            cutoff=window_start,
            last=_end_exclusive(window_end),
            today=today,
        )
    )


async def fetch_train_tenure(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Completed Train sessions per day by account age: [day, new, settling, established].

    All modes together (Personalized Puzzles, Blunder Check, Threat Check, and each finished
    Sparring game). Tenure is the
    session's day minus the account's creation day: `new` below
    TENURE_NEW_DAYS, `established` from TENURE_ESTABLISHED_DAYS on, `settling`
    in between. It separates a flat completions line carried by long-time users
    from one fed by newcomers. `session_date` is the user's local day and
    `created_at` is read in UTC, so a session can land one day off at a bucket
    edge; that is accepted.
    """
    return _table(
        await _rows(
            conn,
            """
            WITH done AS (
                SELECT user_id, session_date FROM drill_sessions
                WHERE status = 'completed'
                  AND session_date >= CAST(:cutoff AS date) AND session_date < CAST(:last AS date)
                UNION ALL
                SELECT user_id, session_date FROM blunder_check_sessions
                WHERE status = 'completed'
                  AND session_date >= CAST(:cutoff AS date) AND session_date < CAST(:last AS date)
                UNION ALL
                SELECT user_id, session_date FROM threat_check_sessions
                WHERE status = 'completed'
                  AND session_date >= CAST(:cutoff AS date) AND session_date < CAST(:last AS date)
                UNION ALL
                SELECT user_id, session_date FROM sparring_games
                WHERE counts_to_goal
                  AND session_date >= CAST(:cutoff AS date) AND session_date < CAST(:last AS date)
            ),
            aged AS (
                SELECT d.session_date,
                       d.session_date - CAST(u.created_at AT TIME ZONE 'UTC' AS date) AS tenure
                FROM done d JOIN users u ON u.id = d.user_id
            )
            SELECT session_date AS day,
                   count(*) FILTER (WHERE tenure < :new_days) AS new,
                   count(*) FILTER (WHERE tenure >= :new_days AND tenure < :est_days) AS settling,
                   count(*) FILTER (WHERE tenure >= :est_days) AS established
            FROM aged
            GROUP BY 1 ORDER BY 1
            """,
            cutoff=window_start,
            last=_end_exclusive(window_end),
            new_days=TENURE_NEW_DAYS,
            est_days=TENURE_ESTABLISHED_DAYS,
        )
    )


async def fetch_blunder_check_windows(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Blunder Check windows judged per day, with points and outcome mix.

    Rows: [day, windows, users, points_scored, points_possible, cleared,
    caught, missed, false_alarm]. A window is judged when `outcome IS NOT
    NULL`, bucketed by the day it ended: the same definition as
    `fetch_week_bc_aggregates` (app/repositories/train_leaderboard_repository.py),
    so the dashboard and the weekly boards agree. Bounded by the window start,
    not the lead-in: the client plots each day on its own, nothing is rolled.
    """
    return _table(
        await _rows(
            conn,
            """
            SELECT CAST(w.ended_at AS date) AS day, count(*) AS windows,
                   count(DISTINCT w.user_id) AS users,
                   sum(w.points_scored) AS points_scored,
                   sum(w.points_possible) AS points_possible,
                   count(*) FILTER (WHERE w.outcome = :cleared) AS cleared,
                   count(*) FILTER (WHERE w.outcome = :caught) AS caught,
                   count(*) FILTER (WHERE w.outcome = :missed) AS missed,
                   count(*) FILTER (WHERE w.outcome = :false_alarm) AS false_alarm
            FROM blunder_check_windows w
            WHERE w.outcome IS NOT NULL
              AND w.ended_at >= CAST(:start AS date) AND w.ended_at < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            start=window_start,
            last=_end_exclusive(window_end),
            cleared=int(WindowOutcome.CLEARED),
            caught=int(WindowOutcome.CAUGHT),
            missed=int(WindowOutcome.MISSED),
            false_alarm=int(WindowOutcome.FALSE_ALARM),
        )
    )


async def fetch_blunder_check_difficulty(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Blunder Check judged windows by window type and game ownership.

    Rows: [herring, own, windows, cleared, caught, missed, false_alarm], one per
    (herring, own) pair that has windows; herring and own are 0/1. A red herring
    is a window with no blunder (`window_case = HERRING`); the three blunder
    cases (allowed, pure miss, mixed) are pooled into one group on purpose, so
    the card stays at four rows with a usable sample each. `own` is
    `is_own`: the window comes from the solver's own game. Judged windows as
    in `fetch_blunder_check_windows`, minus repeats (below), and bounded by the
    window start, not the lead-in: this is a point-in-time split, nothing is
    rolled.

    First serves only (Phase 280): a repeat is a blunder the solver already
    missed once, mostly from their own games, so pooling repeats would move
    the own and foreign caught rates for a reason that is not difficulty.
    """
    return _table(
        await _rows(
            conn,
            """
            SELECT CAST(w.window_case = :herring AS int) AS herring,
                   CAST(w.is_own AS int) AS own,
                   count(*) AS windows,
                   count(*) FILTER (WHERE w.outcome = :cleared) AS cleared,
                   count(*) FILTER (WHERE w.outcome = :caught) AS caught,
                   count(*) FILTER (WHERE w.outcome = :missed) AS missed,
                   count(*) FILTER (WHERE w.outcome = :false_alarm) AS false_alarm
            FROM blunder_check_windows w
            WHERE w.outcome IS NOT NULL
              AND w.attempt = :first_attempt
              AND w.ended_at >= CAST(:cutoff AS date) AND w.ended_at < CAST(:last AS date)
            GROUP BY 1, 2 ORDER BY 1 DESC, 2 DESC
            """,
            first_attempt=FIRST_ATTEMPT,
            cutoff=window_start,
            last=_end_exclusive(window_end),
            herring=int(WindowCase.HERRING),
            cleared=int(WindowOutcome.CLEARED),
            caught=int(WindowOutcome.CAUGHT),
            missed=int(WindowOutcome.MISSED),
            false_alarm=int(WindowOutcome.FALSE_ALARM),
        )
    )


async def fetch_threat_check_windows(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Threat Check windows judged per day, with points and outcome mix.

    Rows: [day, windows, users, points_scored, points_possible, cleared,
    missed, wrong_arrow, false_alarm, timeout]. The twin of
    `fetch_blunder_check_windows`: judged means `outcome IS NOT NULL`, bucketed
    by the day it ended, the same definition as `fetch_week_tc_aggregates`
    (app/repositories/train_leaderboard_repository.py). The outcome is the
    first wrong answer of the window, or cleared (until Phase 283 that answer
    also ended the window).
    """
    return _table(
        await _rows(
            conn,
            """
            SELECT CAST(w.ended_at AS date) AS day, count(*) AS windows,
                   count(DISTINCT w.user_id) AS users,
                   sum(w.points_scored) AS points_scored,
                   sum(w.points_possible) AS points_possible,
                   count(*) FILTER (WHERE w.outcome = :cleared) AS cleared,
                   count(*) FILTER (WHERE w.outcome = :missed) AS missed,
                   count(*) FILTER (WHERE w.outcome = :wrong_arrow) AS wrong_arrow,
                   count(*) FILTER (WHERE w.outcome = :false_alarm) AS false_alarm,
                   count(*) FILTER (WHERE w.outcome = :timeout) AS timeout
            FROM threat_check_session_windows w
            WHERE w.outcome IS NOT NULL
              AND w.ended_at >= CAST(:start AS date) AND w.ended_at < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            start=window_start,
            last=_end_exclusive(window_end),
            cleared=int(ThreatWindowOutcome.CLEARED),
            missed=int(ThreatWindowOutcome.MISSED),
            wrong_arrow=int(ThreatWindowOutcome.WRONG_ARROW),
            false_alarm=int(ThreatWindowOutcome.FALSE_ALARM),
            timeout=int(ThreatWindowOutcome.TIMEOUT),
        )
    )


async def fetch_threat_check_difficulty(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Threat Check answered questions by verdict and game ownership.

    Rows: [verdict, own, questions, correct, smaller_threat, missed,
    wrong_arrow, false_alarm, timeout], one per (verdict, own) pair that has
    answers; verdict is a `QuestionVerdict` value, own is 0/1.

    Split by question, not by window as in `fetch_blunder_check_difficulty`:
    every window ends at a real blunder (Phase 273 D-58), so there is no window
    type to compare, while its three to five questions mix threats and quiet
    positions. `correct` pools the full-credit results: a caught threat, a
    right "No threat", an accepted answer to an unclear question. A question
    that was never reached, or shown and not answered, has no result and does
    not count.
    """
    return _table(
        await _rows(
            conn,
            """
            SELECT q.verdict, CAST(w.is_own AS int) AS own,
                   count(*) AS questions,
                   count(*) FILTER (
                       WHERE a.result IN (:caught, :correct_none, :accepted_unclear)
                   ) AS correct,
                   count(*) FILTER (WHERE a.result = :smaller_threat) AS smaller_threat,
                   count(*) FILTER (WHERE a.result = :missed) AS missed,
                   count(*) FILTER (WHERE a.result = :wrong_arrow) AS wrong_arrow,
                   count(*) FILTER (WHERE a.result = :false_alarm) AS false_alarm,
                   count(*) FILTER (WHERE a.result = :timeout) AS timeout
            FROM threat_check_answers a
            JOIN threat_check_session_windows w ON w.id = a.session_window_id
            JOIN threat_check_questions q
              ON q.window_id = w.window_id AND q.idx = a.question_idx
            WHERE a.result IS NOT NULL
              AND a.answered_at >= CAST(:start AS date) AND a.answered_at < CAST(:last AS date)
            GROUP BY 1, 2 ORDER BY 1 DESC, 2 DESC
            """,
            start=window_start,
            last=_end_exclusive(window_end),
            caught=int(AnswerResult.CAUGHT),
            correct_none=int(AnswerResult.CORRECT_NONE),
            accepted_unclear=int(AnswerResult.ACCEPTED_UNCLEAR),
            smaller_threat=int(AnswerResult.SMALLER_THREAT),
            missed=int(AnswerResult.MISSED),
            wrong_arrow=int(AnswerResult.WRONG_ARROW),
            false_alarm=int(AnswerResult.FALSE_ALARM),
            timeout=int(AnswerResult.TIMEOUT),
        )
    )


async def fetch_train_funnel(
    conn: AsyncConnection,
    window_start: datetime.date,
    data_start: datetime.date,
    window_end: datetime.date,
) -> dict[str, Any]:
    """First-session 0-solve share and second-session return share.

    Two cohorts, both keyed on a user's FIRST session (by `session_date`, then
    `id`) landing on or after the cutoff and on or before the selected end
    date. A user whose first session predates the cutoff is excluded
    entirely, even if a later session falls inside the window.

    Zero-solve cohort (`starters`): the first session the user actually
    ENTERED, i.e. has `entered_at` (Start/Resume pressed) or a solved puzzle.
    Bug fix: this used the first `drill_sessions` row, but until Phase 269 /train
    composed and persisted a session on page mount as a status read, so every
    landing-page visitor counted as a zero-solve first session (47% in prod,
    mostly bounces). Since Phase 269 sessions are composed on Start. `entered_at` was not backfilled, so only entered sessions
    composed on or after the earliest stamp (`entered_since`) count; before
    any stamp exists the cohort is empty. `no_solve` looks only at that
    session's own `drill_solves` rows (`solved_at IS NOT NULL`).

    Return cohort (`finishers`/`returners`): the first-ever session, unchanged.
    Completing a session implies entering it, so the page-mount rows cannot
    inflate it. `completed_count` looks at ALL of the user's sessions with
    `status = 'completed'` -- the same definition `fetch_train` uses.

    Runs the identical query twice: once with `window_start` (the windowed
    reading, bounded above by `window_end`) and once with `data_start` (the
    live all-time control line, bounded above by `_ALL_TIME_END` so it keeps
    meaning all time regardless of the selected window), so the two numbers
    can never drift apart from each other.

    Right-censoring caveat (surfaced on the card, not here): a user whose
    first session lands near the end of the window has had no opportunity to
    return, so the windowed return share is a floor for recent windows.
    """
    sql = """
        WITH since AS (SELECT min(entered_at) AS ts FROM drill_sessions),
        solved AS (
            SELECT DISTINCT session_id FROM drill_solves WHERE solved_at IS NOT NULL
        ),
        first_entered AS (
            SELECT DISTINCT ON (d.user_id) d.user_id, d.id AS session_id, d.session_date,
                   d.started_at
            FROM drill_sessions d
            WHERE d.entered_at IS NOT NULL OR d.id IN (SELECT session_id FROM solved)
            ORDER BY d.user_id, d.session_date, d.id
        ),
        starters AS (
            SELECT f.session_id FROM first_entered f, since
            WHERE since.ts IS NOT NULL AND f.started_at >= since.ts
              AND f.session_date >= CAST(:cutoff AS date) AND f.session_date < CAST(:last AS date)
        ),
        first_session AS (
            SELECT DISTINCT ON (user_id) user_id, session_date
            FROM drill_sessions
            ORDER BY user_id, session_date, id
        ),
        returners AS (
            SELECT (SELECT count(*) FROM drill_sessions d
                     WHERE d.user_id = f.user_id AND d.status = 'completed') AS completed_count
            FROM first_session f
            WHERE f.session_date >= CAST(:cutoff AS date) AND f.session_date < CAST(:last AS date)
        )
        SELECT (SELECT count(*) FROM starters)                                    AS starters,
               (SELECT count(*) FROM starters
                 WHERE session_id NOT IN (SELECT session_id FROM solved))         AS zero_solve,
               (SELECT count(*) FROM returners WHERE completed_count >= 1)        AS finishers,
               (SELECT count(*) FROM returners WHERE completed_count >= 2)        AS returners,
               (SELECT ts FROM since)                                             AS entered_since
        """
    windowed = (await _rows(conn, sql, cutoff=window_start, last=_end_exclusive(window_end)))[0]
    all_time = (await _rows(conn, sql, cutoff=data_start, last=_ALL_TIME_END))[0]
    entered_since = windowed[4]
    return {
        "starters": int(windowed[0]),
        "zero_solve_users": int(windowed[1]),
        "finishers": int(windowed[2]),
        "returners": int(windowed[3]),
        "all_time_starters": int(all_time[0]),
        "all_time_zero_solve_users": int(all_time[1]),
        "all_time_finishers": int(all_time[2]),
        "all_time_returners": int(all_time[3]),
        "entered_since": entered_since.date().isoformat() if entered_since else None,
    }


async def fetch_solves(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    return _table(
        await _rows(
            conn,
            """
            SELECT CAST(solved_at AS date) AS day, count(*) AS solves,
                   count(DISTINCT user_id) AS users,
                   count(*) FILTER (WHERE correct_move) AS correct_move,
                   count(*) FILTER (WHERE correct_guess) AS correct_guess
            FROM drill_solves
            WHERE solved_at IS NOT NULL AND solved_at >= CAST(:start AS date)
              AND solved_at < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            start=window_start,
            last=_end_exclusive(window_end),
        )
    )


async def fetch_puzzle_difficulty(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Personalized Puzzles solved puzzles by source, with the move-quality mix.

    Rows: [source, solves, good, inaccuracy, correct_guess], one per
    `DrillSource` value that has solves; wrong moves are
    `solves - good - inaccuracy`. Source is the only split because it already
    fixes game ownership: an SR item is always the solver's own game, a red
    herring comes from the cross-user pool (another player's game), a similar
    player's blunder (`FOREIGN_BLUNDER`) is another non-guest user's game near
    the solver's rating, and a retired lichess filler (`LEGACY_SHARP_FILLER`, history
    only) is a lichess puzzle with no game. Each source keeps its own row, the
    retired filler is never merged into the foreign blunder row. A row
    recorded before the tiered grade existed has `move_quality` NULL and falls back to
    `correct_move` (right = good, there was no inaccuracy tier). Same solved
    definition as `fetch_solves`, but bounded by the window start, not the
    lead-in: this is a point-in-time split, nothing is rolled.
    """
    return _table(
        await _rows(
            conn,
            """
            SELECT source, count(*) AS solves,
                   count(*) FILTER (
                       WHERE coalesce(move_quality = :good, correct_move)
                   ) AS good,
                   count(*) FILTER (WHERE move_quality = :inaccuracy) AS inaccuracy,
                   count(*) FILTER (WHERE correct_guess) AS correct_guess
            FROM drill_solves
            WHERE solved_at IS NOT NULL AND solved_at >= CAST(:cutoff AS date)
              AND solved_at < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            cutoff=window_start,
            last=_end_exclusive(window_end),
            good=int(DrillMoveQuality.GOOD),
            inaccuracy=int(DrillMoveQuality.INACCURACY),
        )
    )


async def fetch_imports(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    return _table(
        await _rows(
            conn,
            """
            SELECT CAST(started_at AS date) AS day, count(*) AS jobs,
                   count(DISTINCT user_id) AS users,
                   coalesce(sum(games_imported), 0) AS games,
                   count(*) FILTER (WHERE status = 'failed') AS failed
            FROM import_jobs
            WHERE started_at >= CAST(:first AS date) AND started_at < CAST(:last AS date)
            GROUP BY 1 ORDER BY 1
            """,
            first=window_start,
            last=_end_exclusive(window_end),
        )
    )


async def fetch_persona(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Bot games by persona style. ``persona_id`` is NULL for custom-mode games."""
    return _table(
        await _rows(
            conn,
            """
            SELECT initcap(split_part(coalesce(g.persona_id, 'custom'), '-', 1)) AS style,
                   count(*) AS games, count(DISTINCT g.user_id) AS users,
                   count(*) FILTER (WHERE (g.user_color::text = 'white' AND g.result::text = '1-0')
                                       OR (g.user_color::text = 'black' AND g.result::text = '0-1')) AS human_wins,
                   count(*) FILTER (WHERE g.result::text = '1/2-1/2') AS draws
            FROM bot_game_settings b JOIN games g ON g.id = b.game_id
            WHERE g.played_at >= CAST(:cutoff AS date) AND g.played_at < CAST(:last AS date)
            GROUP BY 1 ORDER BY games DESC
            """,
            cutoff=window_start,
            last=_end_exclusive(window_end),
        )
    )


async def fetch_elo(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[int]]:
    """Human results by bot rating: [elo, games, human_wins, draws]. Regular games only: in a Sparring
    game the player is asked for threats and blunders, so its results would move the ladder."""
    rows = await _rows(
        conn,
        """
        SELECT b.nominal_elo AS elo, count(*) AS games,
               count(*) FILTER (WHERE (g.user_color::text = 'white' AND g.result::text = '1-0')
                                   OR (g.user_color::text = 'black' AND g.result::text = '0-1')) AS human_wins,
               count(*) FILTER (WHERE g.result::text = '1/2-1/2') AS draws
        FROM bot_game_settings b JOIN games g ON g.id = b.game_id
        WHERE g.played_at >= CAST(:cutoff AS date) AND g.played_at < CAST(:last AS date)
          AND NOT EXISTS (SELECT 1 FROM sparring_games s WHERE s.game_id = g.id)
        GROUP BY 1 HAVING count(*) >= :floor ORDER BY 1
        """,
        cutoff=window_start,
        last=_end_exclusive(window_end),
        floor=MIN_GAMES_PER_ELO,
    )
    return [[int(v) for v in row] for row in rows]


async def fetch_funnel(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Signup -> import funnel stages, counted for registered and guest cohorts.

    Four stages. There is no separate "linked" stage: ``linked`` (a platform
    username is set) is written by the same ``start_import`` request that
    creates the ``import_jobs`` row (``app/routers/imports.py``), so it is
    not a distinct user action. ``started`` keeps ``OR u.linked`` as a
    fallback for rows predating ``first_import_started_at``.

    Every stage reads a fact that survives a purge of the user's games and
    import_jobs (guest 30-day cleanup or ``DELETE /api/games``), so a purged
    user stays in the funnel. Only accounts purged before
    ``RETAINED_FACTS_SINCE`` are excluded (``_IMPORT_FACTS_KEPT``) -- see
    ``fetch_purged_excluded`` for the footnoted per-cohort count.

    The last stage is ``lifetime_games_imported >= FUNNEL_GAMES_THRESHOLD``.
    It used to count the user's current ``games`` rows, which scanned the
    whole table on every uncached load (prod: 1.6 s mean, 2.7 GB of heap
    read) and could not see a purged user's library. For the accounts the
    card showed, both definitions gave the same answer for every user.

    Cohort split uses ``_GUEST_COHORT`` (``is_guest OR promoted_at IS NOT
    NULL``) rather than raw ``is_guest``, so a promoted guest stays in the
    GUEST columns instead of jumping to the REGISTERED columns mid-cohort.

    Cohort card: the ``users.created_at`` predicate below constrains the
    window on BOTH sides, by cohort ENTRY. The stage facts are lifetime facts,
    so a user who entered inside the window is followed forward to today.
    """
    row = (
        await _rows(
            conn,
            f"""
            WITH u AS (
              SELECT u.id, ({_GUEST_COHORT}) AS guest,
                     (u.chess_com_username IS NOT NULL OR u.lichess_username IS NOT NULL) AS linked,
                     u.first_import_started_at, u.lifetime_games_imported
              FROM users u
              WHERE u.created_at >= CAST(:first AS date) AND u.created_at < CAST(:last AS date)
                AND {_IMPORT_FACTS_KEPT})
            SELECT
              count(*) FILTER (WHERE NOT u.guest) AS r_created,
              count(*) FILTER (WHERE NOT u.guest
                               AND (u.first_import_started_at IS NOT NULL OR u.linked)) AS r_started,
              count(*) FILTER (WHERE NOT u.guest AND u.lifetime_games_imported > 0) AS r_imported,
              count(*) FILTER (WHERE NOT u.guest AND u.lifetime_games_imported >= :threshold) AS r_library,
              count(*) FILTER (WHERE u.guest) AS g_created,
              count(*) FILTER (WHERE u.guest
                               AND (u.first_import_started_at IS NOT NULL OR u.linked)) AS g_started,
              count(*) FILTER (WHERE u.guest AND u.lifetime_games_imported > 0) AS g_imported,
              count(*) FILTER (WHERE u.guest AND u.lifetime_games_imported >= :threshold) AS g_library
            FROM u
            """,
            first=window_start,
            last=_end_exclusive(window_end),
            threshold=FUNNEL_GAMES_THRESHOLD,
            facts_since=RETAINED_FACTS_SINCE,
        )
    )[0]
    labels = [
        "Account created",
        "Import started",
        "At least 1 game imported",
        f"{FUNNEL_GAMES_THRESHOLD}+ games imported",
    ]
    return [[label, int(row[i]), int(row[i + 4])] for i, label in enumerate(labels)]


async def fetch_purged_excluded(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> dict[str, int]:
    """Per-cohort count of users the three import cohort queries dropped.

    A user purged before ``RETAINED_FACTS_SINCE`` (``_IMPORT_FACTS_LOST``) has
    no retained import facts and is excluded from ``fetch_funnel``,
    ``fetch_stickiness`` and ``fetch_conversion_compare`` instead of reading as
    "never imported". This is the count each of them dropped, so the page can
    footnote it. One query covers all three because they share the same
    ``users.created_at`` cohort window. A user purged since then is not
    dropped and not counted here.
    """
    row = (
        await _rows(
            conn,
            f"""
            SELECT
              count(*) FILTER (WHERE NOT ({_GUEST_COHORT})) AS registered,
              count(*) FILTER (WHERE {_GUEST_COHORT}) AS guest
            FROM users u
            WHERE u.created_at >= CAST(:first AS date) AND u.created_at < CAST(:last AS date)
              AND {_IMPORT_FACTS_LOST}
            """,
            first=window_start,
            last=_end_exclusive(window_end),
            facts_since=RETAINED_FACTS_SINCE,
        )
    )[0]
    return {"registered": int(row[0]), "guest": int(row[1])}


async def fetch_stickiness(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """Return rate for importers vs non-importers, per cohort.

    "Returned" means seen on at least two distinct days. "Imported" is
    sourced from ``lifetime_games_imported`` (a retained fact) rather than
    summing `import_jobs`, and `user_activity` survives a purge, so a purged
    user stays in the cohort. Only accounts purged before
    ``RETAINED_FACTS_SINCE`` are excluded (see ``fetch_purged_excluded``).

    This card keeps RAW ``is_guest`` -- unlike ``fetch_funnel`` it is deliberately NOT part of the
    ``_GUEST_COHORT`` switch, so a promoted guest still lands in the
    "Registered" row here.

    Cohort card: windowed on ``users.created_at`` (entry) only, bounded
    on both sides; the joined `user_activity` CTE stays unfiltered so
    entrants are followed forward to today — do not add a date filter to
    that CTE.
    """
    rows = await _rows(
        conn,
        f"""
        WITH u AS (
          SELECT u.id, u.is_guest, (u.lifetime_games_imported > 0) AS imported
          FROM users u
          WHERE u.created_at >= CAST(:first AS date) AND u.created_at < CAST(:last AS date)
            AND {_IMPORT_FACTS_KEPT}),
        a AS (SELECT user_id, count(DISTINCT activity_date) AS days FROM user_activity GROUP BY 1)
        SELECT u.is_guest, u.imported, count(*) AS users,
               count(*) FILTER (WHERE coalesce(a.days, 0) >= 2) AS returned
        FROM u LEFT JOIN a ON a.user_id = u.id
        GROUP BY 1, 2
        """,
        first=window_start,
        last=_end_exclusive(window_end),
        facts_since=RETAINED_FACTS_SINCE,
    )
    by_key = {(bool(r[0]), bool(r[1])): (int(r[2]), int(r[3])) for r in rows}
    out: list[list[Any]] = []
    for label, is_guest in (("Registered", False), ("Guest", True)):
        imported = by_key.get((is_guest, True), (0, 0))
        never = by_key.get((is_guest, False), (0, 0))
        out.append([label, imported[0], imported[1], never[0], never[1]])
    return out


async def fetch_conversion(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> dict[str, Any]:
    """Guest -> registered conversion, from the stamped promoted_at column.

    Cohort card: windowed on ``users.created_at`` (entry) only, bounded
    on both sides; the joined `user_activity` CTE stays unfiltered so
    entrants are followed forward to today — do not add a date filter to
    that CTE.
    """
    row = (
        await _rows(
            conn,
            f"""
            WITH u AS (
              SELECT id, ({_PROMOTED_GUEST}) AS converted
              FROM users u
              WHERE created_at >= CAST(:first AS date) AND created_at < CAST(:last AS date)
                AND {_GUEST_COHORT}),
            a AS (SELECT user_id, count(DISTINCT activity_date) AS days FROM user_activity GROUP BY 1)
            SELECT count(*) AS sessions,
                   count(*) FILTER (WHERE u.converted) AS converted,
                   round(avg(coalesce(a.days, 0)) FILTER (WHERE u.converted), 2) AS days_converted,
                   round(avg(coalesce(a.days, 0)) FILTER (WHERE NOT u.converted), 2) AS days_guest
            FROM u LEFT JOIN a ON a.user_id = u.id
            """,
            first=window_start,
            last=_end_exclusive(window_end),
        )
    )[0]
    return {
        "sessions": int(row[0]),
        "converted": int(row[1]),
        "avg_days_converted": float(row[2] or 0),
        "avg_days_guest": float(row[3] or 0),
    }


async def fetch_conversion_compare(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date
) -> list[list[Any]]:
    """What converters did differently, as [metric, converted hits, converted
    total, guest hits, guest total] per metric.

    "Imported games" is sourced from ``lifetime_games_imported`` (a retained
    fact) rather than summing `import_jobs`, and `user_activity` survives a
    purge, so a purged user stays in the cohort for the first two metrics.
    Only accounts purged before ``RETAINED_FACTS_SINCE`` are excluded (see
    ``fetch_purged_excluded``), which is the one difference to the cohort of
    ``fetch_conversion``.

    "Played the bot" has its own totals: a purge deletes the user's bot games
    with the rest, so every purged user is left out of that row instead of
    reading as "never played".

    Cohort card: windowed on ``users.created_at`` (entry) only, bounded
    on both sides; the joined `bot_game_settings`/`user_activity` CTEs stay
    unfiltered so entrants are followed forward to today — do not add a date
    filter to those CTEs.
    """
    row = (
        await _rows(
            conn,
            f"""
            WITH u AS (
              SELECT id, ({_PROMOTED_GUEST}) AS converted, lifetime_games_imported,
                     (u.games_purged_at IS NULL) AS has_games
              FROM users u
              WHERE created_at >= CAST(:first AS date) AND created_at < CAST(:last AS date)
                AND {_GUEST_COHORT} AND {_IMPORT_FACTS_KEPT}),
            b AS (SELECT g.user_id, count(*) AS n FROM bot_game_settings s
                  JOIN games g ON g.id = s.game_id GROUP BY 1),
            a AS (SELECT user_id, count(DISTINCT activity_date) AS days FROM user_activity GROUP BY 1)
            SELECT count(*) FILTER (WHERE u.converted) AS c_total,
                   count(*) FILTER (WHERE NOT u.converted) AS g_total,
                   count(*) FILTER (WHERE u.converted AND u.lifetime_games_imported > 0) AS c_import,
                   count(*) FILTER (WHERE NOT u.converted AND u.lifetime_games_imported > 0) AS g_import,
                   count(*) FILTER (WHERE u.converted AND coalesce(a.days, 0) >= 2) AS c_return,
                   count(*) FILTER (WHERE NOT u.converted AND coalesce(a.days, 0) >= 2) AS g_return,
                   count(*) FILTER (WHERE u.converted AND coalesce(b.n, 0) > 0) AS c_bot,
                   count(*) FILTER (WHERE NOT u.converted AND coalesce(b.n, 0) > 0) AS g_bot,
                   count(*) FILTER (WHERE u.converted AND u.has_games) AS c_bot_total,
                   count(*) FILTER (WHERE NOT u.converted AND u.has_games) AS g_bot_total
            FROM u LEFT JOIN b ON b.user_id = u.id
                   LEFT JOIN a ON a.user_id = u.id
            """,
            first=window_start,
            last=_end_exclusive(window_end),
            facts_since=RETAINED_FACTS_SINCE,
        )
    )[0]
    converted_total, guest_total = int(row[0]), int(row[1])
    return [
        ["Imported games", int(row[2]), converted_total, int(row[3]), guest_total],
        ["Came back a 2nd day", int(row[4]), converted_total, int(row[5]), guest_total],
        ["Played the bot", int(row[6]), int(row[8]), int(row[7]), int(row[9])],
    ]
