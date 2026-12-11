"""Chain and round-trip test of the Phase 273 D-70 migration (threat_check_answers.result learns
the smaller-threat result, 7).

The schema under test is the migrated head. The migration's own statement tuples run inside the
rolled-back `db_session` transaction (Postgres DDL is transactional), so nothing outside the test
changes. An answer row with the new result is written by the API test
(`test_an_arrow_on_a_smaller_threat_scores_one_point_and_the_window_goes_on`).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.threat_check import AnswerResult

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "20261211_120000_a4c6e8f0b392_phase_273_threat_check_smaller_threat.py"
)
_REVISION = "a4c6e8f0b392"
_PREVIOUS_HEAD = "1d97bdf0d10d"

_CONSTRAINT_SQL = sa.text(
    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
    "WHERE conname = 'ck_threat_check_answers_result'"
)


def _load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("phase_273_smaller_threat", _MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _allowed(db_session: AsyncSession) -> set[int]:
    """The result values the CHECK allows, read off its definition."""
    definition = (await db_session.execute(_CONSTRAINT_SQL)).scalar_one()
    listed = definition[definition.index("ARRAY[") + len("ARRAY[") : definition.index("]")]
    return {int(part.split("::")[0].strip(" ()")) for part in listed.split(",")}


def test_migration_chain() -> None:
    migration = _load_migration()
    assert migration.revision == _REVISION
    assert migration.down_revision == _PREVIOUS_HEAD


@pytest.mark.asyncio
async def test_result_check_round_trip(db_session: AsyncSession) -> None:
    migration = _load_migration()
    every_result = {int(result) for result in AnswerResult}
    # The head allows exactly the enum, the new result included.
    assert await _allowed(db_session) == every_result

    for statement in migration.DOWNGRADE_STATEMENTS:
        await db_session.execute(sa.text(statement))
    assert await _allowed(db_session) == every_result - {int(AnswerResult.SMALLER_THREAT)}

    for statement in migration.UPGRADE_STATEMENTS:
        await db_session.execute(sa.text(statement))
    assert await _allowed(db_session) == every_result
