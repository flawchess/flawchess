"""Chain and round-trip test of the Phase 280 migration (blunder_check_windows.attempt, repeat arm).

The schema under test is the migrated head. The migration's own statement tuples run inside the
rolled-back `db_session` transaction (Postgres DDL is transactional), so nothing outside the test
changes: the downgrade must keep repeat windows (moved to the main arm) and drop the column, and
the upgrade must bring the column back with every row reading as a first serve.
"""

from __future__ import annotations

import datetime
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.blunder_check import BlunderCheckSession, BlunderCheckWindow, WindowArm, WindowCase
from tests.conftest import ensure_test_user

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "20261208_120000_f1a3c5e7b280_phase_280_blunder_check_attempt.py"
)
_REVISION = "f1a3c5e7b280"
_PREVIOUS_HEAD = "e8b2c6f4a913"
_USER = 9328001
_NOW = datetime.datetime(2026, 12, 1, 12, 0, tzinfo=datetime.timezone.utc)
_START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

_COLUMN_EXISTS_SQL = sa.text(
    "SELECT count(*) FROM information_schema.columns "
    "WHERE table_name = 'blunder_check_windows' AND column_name = 'attempt'"
)
_ARMS_SQL = sa.text(
    "SELECT position, selection_arm FROM blunder_check_windows "
    "WHERE session_id = :session_id ORDER BY position"
)
_ATTEMPTS_SQL = sa.text(
    "SELECT position, attempt FROM blunder_check_windows "
    "WHERE session_id = :session_id ORDER BY position"
)


def _load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("phase_280_attempt", _MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _run(db_session: AsyncSession, statements: tuple[str, ...]) -> None:
    for statement in statements:
        await db_session.execute(sa.text(statement))


def _window(session_id: int, position: int, *, attempt: int, arm: WindowArm) -> BlunderCheckWindow:
    return BlunderCheckWindow(
        session_id=session_id,
        position=position,
        user_id=_USER,
        game_id=None,
        is_own=True,
        window_length=3,
        blunder_position=1,
        first_ply=20,
        blunder_ply=20,
        window_case=int(WindowCase.ALLOWED),
        start_fen=_START_FEN,
        move_ucis="e2e4",
        lead_in_plies=0,
        points_possible=3,
        attempt=attempt,
        selection_arm=int(arm),
        arm_probability=1.0 if arm == WindowArm.REPEAT else 0.8,
        facepalm_score=0.9,
        facepalm_played_prob=0.1,
        facepalm_loss=3.0,
        facepalm_missed=0.0,
        type_mate=False,
    )


async def _seed_session(db_session: AsyncSession) -> int:
    """A session with a first serve (main arm) and a repeat (repeat arm)."""
    await ensure_test_user(db_session, _USER)
    header = BlunderCheckSession(
        user_id=_USER,
        status="completed",
        window_count=2,
        started_at=_NOW,
        completed_at=_NOW,
        session_date=_NOW.date(),
        expires_on=_NOW.date() + datetime.timedelta(days=1),
    )
    db_session.add(header)
    await db_session.flush()
    db_session.add(_window(header.id, 0, attempt=1, arm=WindowArm.MAIN))
    db_session.add(_window(header.id, 1, attempt=2, arm=WindowArm.REPEAT))
    await db_session.flush()
    return header.id


def test_migration_chain() -> None:
    migration = _load_migration()
    assert migration.revision == _REVISION
    assert migration.down_revision == _PREVIOUS_HEAD


@pytest.mark.asyncio
async def test_attempt_column_round_trip(db_session: AsyncSession) -> None:
    migration = _load_migration()
    session_id = await _seed_session(db_session)
    assert (await db_session.execute(_COLUMN_EXISTS_SQL)).scalar_one() == 1

    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    assert (await db_session.execute(_COLUMN_EXISTS_SQL)).scalar_one() == 0
    # The repeat window is kept and reads as a main-arm window in the old schema.
    arms = (await db_session.execute(_ARMS_SQL, {"session_id": session_id})).all()
    assert [tuple(row) for row in arms] == [(0, int(WindowArm.MAIN)), (1, int(WindowArm.MAIN))]

    await _run(db_session, migration.UPGRADE_STATEMENTS)
    assert (await db_session.execute(_COLUMN_EXISTS_SQL)).scalar_one() == 1
    # Every existing row is a first serve after the upgrade (280 D-09).
    attempts = (await db_session.execute(_ATTEMPTS_SQL, {"session_id": session_id})).all()
    assert [tuple(row) for row in attempts] == [(0, 1), (1, 1)]
