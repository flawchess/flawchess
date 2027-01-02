"""Chain and round-trip test of Phase 282's migration A: `threat_check_windows.rules_version` and
the `threat_check_reports` table (D-11, D-13).

The schema under test is the migrated head. The migration's own statement tuples run inside the
rolled-back `db_session` transaction (Postgres DDL is transactional), so nothing outside the test
changes.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "20261211_180000_c2e4a6b8d0f1_phase_282_threat_check_rules_version_reports.py"
)
_REVISION = "c2e4a6b8d0f1"
_PREVIOUS_HEAD = "b7d3f1a9c5e2"

_HAS_COLUMN = sa.text(
    "SELECT count(*) FROM information_schema.columns "
    "WHERE table_name = 'threat_check_windows' AND column_name = 'rules_version'"
)
_HAS_TABLE = sa.text("SELECT to_regclass('threat_check_reports') IS NOT NULL")
# A window written the way the pre-282 code wrote it: no rules_version in the column list.
_INSERT_OLD_WINDOW = sa.text(
    "INSERT INTO threat_check_windows "
    "(kind, responder_is_white, start_fen, move_ucis, first_ply, anchor_ply, question_count) "
    "VALUES ('anchored', true, 'fen', 'e2e4', 19, 20, 1) RETURNING id"
)


def _load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("phase_282_rules_version", _MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_later_migration() -> ModuleType:
    path = _MIGRATION_PATH.with_name("20270102_120000_a4c8e1d5b7f3_phase_292_disagree_reports.py")
    spec = importlib.util.spec_from_file_location("phase_292_disagree_reports", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_chain() -> None:
    migration = _load_migration()
    assert migration.revision == _REVISION
    assert migration.down_revision == _PREVIOUS_HEAD


@pytest.mark.asyncio
async def test_round_trip_and_existing_rows_read_version_one(db_session: AsyncSession) -> None:
    migration = _load_migration()
    # Phase 292 renamed the table: back to the name this migration gave it.
    for statement in _load_later_migration().DOWNGRADE_STATEMENTS:
        await db_session.execute(sa.text(statement))
    assert (await db_session.execute(_HAS_COLUMN)).scalar_one() == 1
    assert (await db_session.execute(_HAS_TABLE)).scalar_one() is True

    for statement in migration.DOWNGRADE_STATEMENTS:
        await db_session.execute(sa.text(statement))
    assert (await db_session.execute(_HAS_COLUMN)).scalar_one() == 0
    assert (await db_session.execute(_HAS_TABLE)).scalar_one() is False
    # A window as it exists before the upgrade.
    window_id = (await db_session.execute(_INSERT_OLD_WINDOW)).scalar_one()

    for statement in migration.UPGRADE_STATEMENTS:
        await db_session.execute(sa.text(statement))
    version = (
        await db_session.execute(
            sa.text("SELECT rules_version FROM threat_check_windows WHERE id = :id"),
            {"id": window_id},
        )
    ).scalar_one()
    assert version == 1
    assert (await db_session.execute(_HAS_TABLE)).scalar_one() is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reason", "comment"),
    [("too_hard", None), ("not_a_threat", "x" * 501)],
    ids=["unknown-reason", "comment-over-500"],
)
async def test_report_checks_reject_bad_rows(
    db_session: AsyncSession, fresh_test_user, reason: str, comment: str | None
) -> None:
    session_id = (
        await db_session.execute(
            sa.text(
                "INSERT INTO threat_check_sessions "
                "(user_id, status, window_count, session_date, expires_on) "
                "VALUES (:uid, 'completed', 1, '2026-12-11', '2026-12-12') RETURNING id"
            ),
            {"uid": fresh_test_user.id},
        )
    ).scalar_one()
    window_id = (await db_session.execute(_INSERT_OLD_WINDOW)).scalar_one()
    served_id = (
        await db_session.execute(
            sa.text(
                "INSERT INTO threat_check_session_windows "
                "(session_id, position, user_id, window_id, is_own, points_possible) "
                "VALUES (:sid, 0, :uid, :wid, false, 3) RETURNING id"
            ),
            {"sid": session_id, "uid": fresh_test_user.id, "wid": window_id},
        )
    ).scalar_one()
    with pytest.raises(IntegrityError):
        await db_session.execute(
            sa.text(
                "INSERT INTO disagree_reports "
                "(user_id, session_window_id, question_idx, reason, comment, rules_version) "
                "VALUES (:uid, :swid, 1, :reason, :comment, 1)"
            ),
            {
                "uid": fresh_test_user.id,
                "swid": served_id,
                "reason": reason,
                "comment": comment,
            },
        )
