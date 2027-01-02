"""AC-3: chain and round trip of Phase 288's migration (Sparring tables, daily goal, boards).

As the tests of the migrations before it: the migration's own statement tuples run inside the rolled-back
`db_session` transaction, over rows written the way the code before it wrote them.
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

_VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
_SPARRING = "20261224_120000_b7d9f1a3c5e8_phase_288_sparring.py"
_GOAL_AT_START = "20261224_134500_c4a8e2f6b1d3_phase_288_sparring_goal_at_start.py"
_TURN_RECORD = "20261225_150000_d5b9f3a7c2e4_phase_288_sparring_turn_record.py"
# Its table refers to `sparring_games`, so it goes before that one does.
_PHASE_291 = "20261228_180000_e7c1a5d9b3f6_phase_291_sparring_belts.py"
# Its table refers to `sparring_turns`.
_PHASE_292 = "20270102_120000_a4c8e1d5b7f3_phase_292_disagree_reports.py"
# A Monday no other test finalizes.
_WEEK = datetime.date(2001, 1, 8)


def _load_migration(name: str = _SPARRING) -> ModuleType:
    spec = importlib.util.spec_from_file_location("phase_288_migration", _VERSIONS / name)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _run(session: AsyncSession, statements: tuple[str, ...]) -> None:
    for statement in statements:
        await session.execute(sa.text(statement))


async def _scalar(session: AsyncSession, sql: str, **params: Any) -> Any:
    return (await session.execute(sa.text(sql), params)).scalar_one()


async def _user(session: AsyncSession, *, guest: bool = False) -> int:
    user = User(email=f"mig-288-{uuid.uuid4()}@example.com", hashed_password="x", is_guest=guest)
    session.add(user)
    await session.flush()
    return user.id


async def _old_settings(session: AsyncSession, user_id: int, **values: int) -> None:
    columns = {"user_id": user_id, **values}
    names = ", ".join(columns)
    await session.execute(
        sa.text(
            f"INSERT INTO train_settings ({names}) VALUES ({', '.join(f':{c}' for c in columns)})"
        ),
        columns,
    )


async def _tables(session: AsyncSession) -> int:
    return await _scalar(
        session,
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_name IN ('sparring_games', 'sparring_turns')",
    )


def test_migration_chain() -> None:
    migration = _load_migration()
    assert (migration.revision, migration.down_revision) == ("b7d9f1a3c5e8", "d3a7c5e9f1b2")
    migration = _load_migration(_GOAL_AT_START)
    assert (migration.revision, migration.down_revision) == ("c4a8e2f6b1d3", "b7d9f1a3c5e8")
    migration = _load_migration(_TURN_RECORD)
    assert (migration.revision, migration.down_revision) == ("d5b9f3a7c2e4", "c4a8e2f6b1d3")


@pytest.mark.asyncio
async def test_round_trip_with_old_rows(db_session: AsyncSession) -> None:
    migration = _load_migration()
    await _run(db_session, _load_migration(_PHASE_292).DOWNGRADE_STATEMENTS)
    await _run(db_session, _load_migration(_PHASE_291).DOWNGRADE_STATEMENTS)
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    assert await _tables(db_session) == 0
    member, guest = await _user(db_session), await _user(db_session, guest=True)
    await _old_settings(db_session, member, puzzles_per_session=9)
    await _old_settings(db_session, guest)

    await _run(db_session, migration.UPGRADE_STATEMENTS)

    assert await _tables(db_session) == 2
    row = "SELECT {} FROM train_settings WHERE user_id = :uid"
    for user_id in (member, guest):
        assert await _scalar(db_session, row.format("sparring_games_per_day"), uid=user_id) == 1
    # The launch notice is for existing members, not for guests.
    notice = row.format("sparring_notice_from IS NOT NULL")
    assert await _scalar(db_session, notice, uid=member) is True
    assert await _scalar(db_session, notice, uid=guest) is False
    assert await _scalar(db_session, row.format("puzzles_per_session"), uid=member) == 9


@pytest.mark.asyncio
async def test_games_from_before_the_goal_was_kept(db_session: AsyncSession) -> None:
    """D-51: they get the highest goal, so no slot of theirs comes back. The app has to name the goal of
    every new game."""
    migration = _load_migration(_GOAL_AT_START)
    user_id = await _user(db_session)
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    insert = (
        "INSERT INTO sparring_games (user_id, game_uuid, status, session_date, user_is_white, "
        "bot_rating, tc_preset, check_threat, check_critical, check_blunder, live_feedback, "
        "counts_points, counts_score, started_at) VALUES (:uid, :uuid, 'abandoned', '2001-01-08', "
        "true, 800, '10+0', true, true, true, true, false, false, now())"
    )
    await db_session.execute(sa.text(insert), {"uid": user_id, "uuid": str(uuid.uuid4())})

    await _run(db_session, migration.UPGRADE_STATEMENTS)

    goal = "SELECT goal_at_start FROM sparring_games WHERE user_id = :uid"
    assert await _scalar(db_session, goal, uid=user_id) == 3
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(sa.text(insert), {"uid": user_id, "uuid": str(uuid.uuid4())})


@pytest.mark.asyncio
async def test_turns_from_before_the_record_was_kept(db_session: AsyncSession) -> None:
    """D-67: they say that nothing is known, not that the player took no time."""
    migration = _load_migration(_TURN_RECORD)
    user_id = await _user(db_session)
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    game_id = await _scalar(
        db_session,
        "INSERT INTO sparring_games (user_id, game_uuid, status, session_date, goal_at_start, "
        "user_is_white, bot_rating, tc_preset, check_threat, check_critical, check_blunder, "
        "live_feedback, counts_points, counts_score, started_at) VALUES (:uid, :uuid, 'abandoned', "
        "'2001-01-08', 1, true, 800, '10+0', true, true, true, true, false, false, now()) RETURNING id",
        uid=user_id,
        uuid=str(uuid.uuid4()),
    )
    turn = (
        "INSERT INTO sparring_turns (sparring_game_id, ply, asks_threat) VALUES (:game, 10, true)"
    )
    await db_session.execute(sa.text(turn), {"game": game_id})

    await _run(db_session, migration.UPGRADE_STATEMENTS)

    row = await db_session.execute(
        sa.text(
            "SELECT taken_back, answer_ms, guess_ms, move_ms, threat_rules_version "
            "FROM sparring_turns WHERE sparring_game_id = :game"
        ),
        {"game": game_id},
    )
    assert tuple(row.one()) == ("", None, None, None, None)


@pytest.mark.asyncio
async def test_downgrade_with_rows_the_old_schema_cannot_hold(db_session: AsyncSession) -> None:
    """Sparring medals go, and a Sparring-only user gets the default puzzles back."""
    migration = _load_migration()
    user_id = await _user(db_session)
    await _old_settings(
        db_session,
        user_id,
        puzzles_per_session=0,
        blunder_check_per_session=0,
        threat_check_per_session=0,
        sparring_games_per_day=2,
    )
    await db_session.execute(
        sa.text(
            "INSERT INTO train_weekly_finalizations (week_start) VALUES (:week) "
            "ON CONFLICT DO NOTHING"
        ),
        {"week": _WEEK},
    )
    for board in ("sparring_points", "threat_check_points"):
        await db_session.execute(
            sa.text(
                "INSERT INTO train_weekly_standings (week_start, board, user_id, display_name, "
                "final_rank, value, puzzles, medal) VALUES (:week, :board, :uid, 'x', 1, 5, 1, 1)"
            ),
            {"week": _WEEK, "board": board, "uid": user_id},
        )

    await _run(db_session, _load_migration(_PHASE_292).DOWNGRADE_STATEMENTS)
    await _run(db_session, _load_migration(_PHASE_291).DOWNGRADE_STATEMENTS)
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)

    size = "SELECT puzzles_per_session FROM train_settings WHERE user_id = :uid"
    assert await _scalar(db_session, size, uid=user_id) == 6
    boards = await db_session.execute(
        sa.text("SELECT board FROM train_weekly_standings WHERE week_start = :week"),
        {"week": _WEEK},
    )
    assert boards.scalars().all() == ["threat_check_points"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "values",
    [
        {"sparring_games_per_day": 4},
        {"sparring_games_per_day": -1},
        {
            "puzzles_per_session": 0,
            "blunder_check_per_session": 0,
            "threat_check_per_session": 0,
            "sparring_games_per_day": 0,
        },
    ],
)
async def test_the_table_refuses_bad_goals(
    db_session: AsyncSession, values: dict[str, int]
) -> None:
    user_id = await _user(db_session)
    with pytest.raises(IntegrityError):
        await _old_settings(db_session, user_id, **values)
