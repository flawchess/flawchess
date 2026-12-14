"""Chain and round-trip test of Phase 282's migration B: Threat Check as a Train mode (settings
columns, session day, board keys; D-15, D-19, D-20).

The schema under test is the migrated head. The migration's own statement tuples run inside the
rolled-back `db_session` transaction (Postgres DDL is transactional), so nothing outside the test
changes. Rows are written the way the code before the migration wrote them (no new column in the
insert), then the upgrade runs over them.
"""

from __future__ import annotations

import datetime
import importlib.util
import uuid
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "20261212_120000_e4a6c8d0f2b3_phase_282_threat_check_train_mode.py"
)
_REVISION = "e4a6c8d0f2b3"
_PREVIOUS_HEAD = "c2e4a6b8d0f1"
_NEW_SETTINGS_COLUMNS = (
    "threat_check_per_session",
    "threat_check_notice_from",
    "threat_check_streak_from",
)
# 23:30 UTC on the 10th is already the 11th in Auckland (UTC+13 in December).
_STARTED_AT = datetime.datetime(2026, 12, 10, 23, 30, tzinfo=datetime.timezone.utc)
_UTC_DAY = datetime.date(2026, 12, 10)
_AUCKLAND_DAY = datetime.date(2026, 12, 11)
# A Monday no other test finalizes (the leaderboard tests commit rows for weeks around today).
_WEEK = datetime.date(2001, 1, 1)
_INSERT_WEEK = sa.text(
    "INSERT INTO train_weekly_finalizations (week_start) VALUES (:week) ON CONFLICT DO NOTHING"
)


def _load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("phase_282_train_mode", _MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _run(db_session: AsyncSession, statements: tuple[str, ...]) -> None:
    for statement in statements:
        await db_session.execute(sa.text(statement))


async def _scalar(db_session: AsyncSession, sql: str, **params: Any) -> Any:
    return (await db_session.execute(sa.text(sql), params)).scalar_one()


async def _column_count(db_session: AsyncSession, table: str, columns: tuple[str, ...]) -> int:
    return await _scalar(
        db_session,
        "SELECT count(*) FROM information_schema.columns "
        "WHERE table_name = :table AND column_name = ANY(:columns)",
        table=table,
        columns=list(columns),
    )


async def _user(db_session: AsyncSession, *, guest: bool = False) -> int:
    user = User(email=f"mig-282b-{uuid.uuid4()}@example.com", hashed_password="x", is_guest=guest)
    db_session.add(user)
    await db_session.flush()
    return user.id


async def _old_settings(db_session: AsyncSession, user_id: int, timezone: str = "UTC") -> None:
    await db_session.execute(
        sa.text("INSERT INTO train_settings (user_id, timezone) VALUES (:uid, :tz)"),
        {"uid": user_id, "tz": timezone},
    )


async def _old_session(
    db_session: AsyncSession, user_id: int, status: str, started_at: datetime.datetime | None
) -> int:
    return await _scalar(
        db_session,
        "INSERT INTO threat_check_sessions (user_id, status, window_count, started_at) "
        "VALUES (:uid, :status, 6, :started) RETURNING id",
        uid=user_id,
        status=status,
        started=started_at,
    )


async def _settings_row(db_session: AsyncSession, user_id: int) -> sa.Row[Any]:
    result = await db_session.execute(
        sa.text(
            "SELECT threat_check_per_session, threat_check_notice_from, threat_check_streak_from "
            "FROM train_settings WHERE user_id = :uid"
        ),
        {"uid": user_id},
    )
    return result.one()


async def _session_day(db_session: AsyncSession, session_id: int) -> tuple[Any, Any]:
    result = await db_session.execute(
        sa.text("SELECT session_date, expires_on FROM threat_check_sessions WHERE id = :id"),
        {"id": session_id},
    )
    row = result.one()
    return row[0], row[1]


def test_migration_chain() -> None:
    migration = _load_migration()
    assert migration.revision == _REVISION
    assert migration.down_revision == _PREVIOUS_HEAD


@pytest.mark.asyncio
async def test_round_trip_over_existing_rows(db_session: AsyncSession) -> None:
    migration = _load_migration()
    assert await _column_count(db_session, "train_settings", _NEW_SETTINGS_COLUMNS) == 3
    assert (
        await _column_count(db_session, "threat_check_sessions", ("session_date", "expires_on"))
        == 2
    )

    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    assert await _column_count(db_session, "train_settings", _NEW_SETTINGS_COLUMNS) == 0
    assert (
        await _column_count(db_session, "threat_check_sessions", ("session_date", "expires_on"))
        == 0
    )

    # Rows as they exist before the upgrade.
    auckland = await _user(db_session)
    unknown_zone = await _user(db_session)
    guest = await _user(db_session, guest=True)
    no_settings = await _user(db_session)
    await _old_settings(db_session, auckland, "Pacific/Auckland")
    await _old_settings(db_session, unknown_zone, "Mars/Phobos")
    await _old_settings(db_session, guest)
    prepared = await _old_session(db_session, auckland, "prepared", None)
    open_one = await _old_session(db_session, auckland, "open", _STARTED_AT)
    completed = await _old_session(db_session, unknown_zone, "completed", _STARTED_AT)
    orphan = await _old_session(db_session, no_settings, "completed", _STARTED_AT)

    await _run(db_session, migration.UPGRADE_STATEMENTS)

    now = await _scalar(db_session, "SELECT now()")
    auckland_today = await _scalar(
        db_session, "SELECT (now() AT TIME ZONE 'Pacific/Auckland')::date"
    )
    utc_today = await _scalar(db_session, "SELECT (now() AT TIME ZONE 'UTC')::date")

    # Everyone reads 6 sequences; the notice is for real users only; the launch day is local.
    assert tuple(await _settings_row(db_session, auckland)) == (6, now, auckland_today)
    # A zone Postgres does not know falls back to UTC instead of aborting the migration.
    assert tuple(await _settings_row(db_session, unknown_zone)) == (6, now, utc_today)
    assert tuple(await _settings_row(db_session, guest)) == (6, None, utc_today)

    # A prepared session has no day; the others get the trainer's local day and the next one.
    assert await _session_day(db_session, prepared) == (None, None)
    assert await _session_day(db_session, open_one) == (
        _AUCKLAND_DAY,
        _AUCKLAND_DAY + datetime.timedelta(days=1),
    )
    for session_id in (completed, orphan):
        assert await _session_day(db_session, session_id) == (
            _UTC_DAY,
            _UTC_DAY + datetime.timedelta(days=1),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statement",
    [
        # All three modes off.
        "UPDATE train_settings SET puzzles_per_session = 0, blunder_check_per_session = 0, "
        "threat_check_per_session = 0 WHERE user_id = :uid",
        "UPDATE train_settings SET threat_check_per_session = 19 WHERE user_id = :uid",
        "UPDATE train_settings SET threat_check_per_session = -1 WHERE user_id = :uid",
        # A prepared session with a day, an open one without, half a window, an unknown status.
        "INSERT INTO threat_check_sessions (user_id, status, window_count, session_date, "
        "expires_on) VALUES (:uid, 'prepared', 3, '2026-12-11', '2026-12-12')",
        "INSERT INTO threat_check_sessions (user_id, status, window_count) "
        "VALUES (:uid, 'open', 3)",
        "INSERT INTO threat_check_sessions (user_id, status, window_count, session_date) "
        "VALUES (:uid, 'completed', 3, '2026-12-11')",
        "INSERT INTO threat_check_sessions (user_id, status, window_count, session_date, "
        "expires_on) VALUES (:uid, 'abandoned', 3, '2026-12-11', '2026-12-12')",
        "INSERT INTO train_weekly_standings (week_start, board, user_id, display_name, "
        "final_rank, value, puzzles) VALUES ('2001-01-01', 'threat_check_speed', :uid, 'x', 1, "
        "1, 1)",
    ],
    ids=[
        "all-modes-off",
        "size-19",
        "size-negative",
        "prepared-with-day",
        "open-without-day",
        "day-without-expiry",
        "unknown-status",
        "unknown-board",
    ],
)
async def test_checks_reject_bad_rows(db_session: AsyncSession, statement: str) -> None:
    user_id = await _user(db_session)
    await _old_settings(db_session, user_id)
    await db_session.execute(_INSERT_WEEK, {"week": _WEEK})
    with pytest.raises(IntegrityError):
        await db_session.execute(sa.text(statement), {"uid": user_id})


@pytest.mark.asyncio
async def test_new_values_are_accepted_and_the_downgrade_handles_them(
    db_session: AsyncSession,
) -> None:
    """Threat Check alone, an expired session and the two board keys are valid at head. The
    downgrade cannot keep them under the narrower CHECKs, so it rewrites them instead of
    aborting (see the migration's docstring)."""
    migration = _load_migration()
    user_id = await _user(db_session)
    await _old_settings(db_session, user_id)
    await db_session.execute(
        sa.text(
            "UPDATE train_settings SET puzzles_per_session = 0, blunder_check_per_session = 0, "
            "threat_check_per_session = 18 WHERE user_id = :uid"
        ),
        {"uid": user_id},
    )
    session_id = await _scalar(
        db_session,
        "INSERT INTO threat_check_sessions (user_id, status, window_count, session_date, "
        "expires_on) VALUES (:uid, 'expired', 3, '2026-12-11', '2026-12-12') RETURNING id",
        uid=user_id,
    )
    await db_session.execute(_INSERT_WEEK, {"week": _WEEK})
    for board in ("threat_check_points", "threat_check_score", "points"):
        await db_session.execute(
            sa.text(
                "INSERT INTO train_weekly_standings (week_start, board, user_id, display_name, "
                "final_rank, value, puzzles) VALUES (:week, :board, :uid, 'x', 1, 1, 1)"
            ),
            {"week": _WEEK, "board": board, "uid": user_id},
        )

    await _run(db_session, migration.DOWNGRADE_STATEMENTS)

    assert (
        await _scalar(
            db_session,
            "SELECT puzzles_per_session FROM train_settings WHERE user_id = :uid",
            uid=user_id,
        )
        == 6
    )
    assert (
        await _scalar(
            db_session, "SELECT status FROM threat_check_sessions WHERE id = :id", id=session_id
        )
        == "completed"
    )
    boards = await db_session.execute(
        sa.text("SELECT board FROM train_weekly_standings WHERE user_id = :uid"), {"uid": user_id}
    )
    assert [row[0] for row in boards.all()] == ["points"]
    # And the way back up still works over those rows.
    await _run(db_session, migration.UPGRADE_STATEMENTS)
