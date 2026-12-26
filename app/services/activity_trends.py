"""The "Are we getting better?" trends of the Activity Pulse dashboard.

Two rates over the whole tracked history, each point with the same meaning as the
one before it, so the line answers "is this improving?":

- `fetch_guest_registration`: what share of new guests registers right away.
- `fetch_returning_users`: what share of last week's established users came back.

Unlike every other query of the page these ignore the selected time range: a trend
over the last 30 days would be two points.
"""

import datetime
from typing import Any, Final, Literal, get_args

from sqlalchemy.ext.asyncio import AsyncConnection

from app.services.activity_queries import (
    _GUEST_COHORT,
    DAYS_PER_WEEK,
    TENURE_ESTABLISHED_DAYS,
    _rows,
)
from app.services.score_confidence import wilson_bounds

# Width of one entry group. Two weeks hold 60 to 180 guests (prod, 2026-12).
GUEST_GROUP_DAYS: Final[int] = 14

# A guest counts as registered when promoted within this many days. Registering is a
# decision of the first minutes (prod, 2026-12: 91% of those who do need under an
# hour, 94% under a day), so a longer wait would only delay the newest group.
GUEST_REGISTRATION_DAYS: Final[int] = 1

# Where a guest came from, from users.first_touch. "all" also holds the guests from
# before attribution was recorded (2026-09-27), who are in no other group.
GuestSource = Literal["all", "search", "direct", "other"]
GUEST_SOURCES: Final[tuple[GuestSource, ...]] = get_args(GuestSource)

# Matched against first_touch.referrer_host. Anchored at the start so that other
# Google hosts (gemini.google.com, mail apps) stay out.
_SEARCH_HOST_PATTERN: Final[str] = (
    r"^(www\.)?(google|bing|duckduckgo|ecosia|qwant|startpage|yandex)\.[a-z.]+$"
    r"|^search\.brave\.com$"
    r"|(^|\.)search\.yahoo\."
    r"|\.googlequicksearchbox$"
)


def _rate_row(total: int, hits: int) -> list[int | float | None]:
    """[total, hits, ci_low, ci_high], the 95% Wilson interval as fractions."""
    if not total:
        return [0, 0, None, None]
    low, high = wilson_bounds(hits / total, total)
    return [total, hits, round(low, 4), round(high, 4)]


async def fetch_guest_registration(
    conn: AsyncConnection, first: datetime.date, *, today: datetime.date
) -> list[list[Any]]:
    """Guests who register, by entry group: [group_start, source, guests, registered, lo, hi].

    Groups are fixed blocks of GUEST_GROUP_DAYS counted forward from `first`, so a
    guest never moves between groups from one day to the next. Guests are everybody
    who STARTED as a guest (`_GUEST_COHORT`), registered since or not. A guest is
    counted once GUEST_REGISTRATION_DAYS have fully passed before `today`; the newest
    group is therefore usually still filling. One row per source per group, zero-filled.
    """
    rows = await _rows(
        conn,
        f"""
        WITH g AS (
            SELECT (CAST(u.created_at AS date) - CAST(:first AS date)) / {GUEST_GROUP_DAYS} AS k,
                   u.first_touch AS ft,
                   coalesce(u.promoted_at < u.created_at
                            + make_interval(days => {GUEST_REGISTRATION_DAYS}), false) AS registered
            FROM users u
            WHERE {_GUEST_COHORT}
              AND u.created_at >= CAST(:first AS date)
              AND u.created_at < CAST(:today AS date) - {GUEST_REGISTRATION_DAYS}
        )
        SELECT k,
               CASE WHEN ft IS NULL THEN 'unknown'
                    WHEN ft->>'referrer_host' ~ :search_hosts THEN 'search'
                    WHEN coalesce(ft->>'referrer_host', ft->>'utm_source', ft->>'utm_medium',
                                  ft->>'utm_campaign') IS NULL THEN 'direct'
                    ELSE 'other' END AS source,
               count(*) AS guests,
               count(*) FILTER (WHERE registered) AS registered
        FROM g GROUP BY 1, 2
        """,
        first=first,
        today=today,
        search_hosts=_SEARCH_HOST_PATTERN,
    )
    if not rows:
        return []
    by_key: dict[tuple[int, str], tuple[int, int]] = {}
    for k, source, guests, registered in rows:
        by_key[(int(k), source)] = (int(guests), int(registered))
        guests_all, registered_all = by_key.get((int(k), "all"), (0, 0))
        by_key[(int(k), "all")] = (guests_all + int(guests), registered_all + int(registered))
    out: list[list[Any]] = []
    for k in range(max(key[0] for key in by_key) + 1):
        start = (first + datetime.timedelta(days=k * GUEST_GROUP_DAYS)).isoformat()
        for source in GUEST_SOURCES:
            out.append([start, source, *_rate_row(*by_key.get((k, source), (0, 0)))])
    return out


async def fetch_returning_users(
    conn: AsyncConnection, data_start: datetime.date, anchor: datetime.date
) -> list[list[Any]]:
    """Established users who come back week after week: [week_end, base, returned, lo, hi].

    Weeks are 7-day blocks counted back from `anchor` (the last complete day), as in
    `fetch_growth_accounting`. The base of a week are the registered accounts active
    in the week BEFORE it that were at least TENURE_ESTABLISHED_DAYS old when that
    earlier week began; `returned` are those also active in the week itself. The age
    limit keeps a wave of signups, most of whom never return, from moving the line. A
    promoted guest counts from the promotion on.
    """
    weeks = ((anchor - data_start).days + 1) // DAYS_PER_WEEK - 1
    if weeks <= 0:
        return []
    rows = await _rows(
        conn,
        f"""
        WITH blk AS (
            SELECT DISTINCT a.user_id, (CAST(:anchor AS date) - a.activity_date) / {DAYS_PER_WEEK} AS k
            FROM user_activity a
            WHERE a.activity_date <= CAST(:anchor AS date)
        ),
        base AS (
            SELECT b.user_id, b.k,
                   CAST(:anchor AS date) - (b.k + 1) * {DAYS_PER_WEEK} + 1 AS week_start
            FROM blk b WHERE b.k BETWEEN 1 AND :weeks
        )
        SELECT b.k - 1 AS k, count(*) AS base, count(n.user_id) AS returned
        FROM base b
        JOIN users u ON u.id = b.user_id
        LEFT JOIN blk n ON n.user_id = b.user_id AND n.k = b.k - 1
        WHERE NOT u.is_guest
          AND CAST(u.created_at AS date) <= b.week_start - {TENURE_ESTABLISHED_DAYS}
          AND (u.promoted_at IS NULL OR CAST(u.promoted_at AS date) <= b.week_start)
        GROUP BY 1
        """,
        anchor=anchor,
        weeks=weeks,
    )
    by_week = {int(k): (int(base), int(returned)) for k, base, returned in rows}
    return [
        [
            (anchor - datetime.timedelta(days=k * DAYS_PER_WEEK)).isoformat(),
            *_rate_row(*by_week.get(k, (0, 0))),
        ]
        for k in range(weeks - 1, -1, -1)
    ]
