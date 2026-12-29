"""AC-6: chain and round trip of Phase 291's migration (Sparring belts), over a game from before it."""

from __future__ import annotations

import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.test_phase_288_migration import _load_migration, _run, _scalar, _user

_BELTS = "20261228_180000_e7c1a5d9b3f6_phase_291_sparring_belts.py"
_WHITE = "20261228_210000_f2d8b6c4a1e9_phase_291_white_belt_for_everyone.py"
_BELT = (
    "INSERT INTO sparring_belts (user_id, rung, belt, score, sparring_game_id, earned_at) "
    "VALUES (:uid, :rung, :belt, 80, :game, now())"
)


def test_migration_chain() -> None:
    migration = _load_migration(_BELTS)
    assert (migration.revision, migration.down_revision) == ("e7c1a5d9b3f6", "d5b9f3a7c2e4")
    white = _load_migration(_WHITE)
    assert (white.revision, white.down_revision) == ("f2d8b6c4a1e9", migration.revision)


@pytest.mark.asyncio
async def test_round_trip_with_an_old_win(db_session: AsyncSession) -> None:
    migration = _load_migration(_BELTS)
    user_id = await _user(db_session)
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    exists = "SELECT to_regclass('sparring_belts') IS NOT NULL"
    assert await _scalar(db_session, exists) is False
    game_id = await _scalar(
        db_session,
        "INSERT INTO sparring_games (user_id, game_uuid, status, outcome, finished_at, session_date, "
        "goal_at_start, user_is_white, persona_id, bot_rating, tc_preset, check_threat, "
        "check_critical, check_blunder, live_feedback, counts_points, counts_score, started_at) "
        "VALUES (:uid, :uuid, 'finished', 'win', now(), '2001-01-08', 1, true, 'wall-1400', 1500, "
        "'600+0', true, true, true, true, false, false, now()) RETURNING id",
        uid=user_id,
        uuid=str(uuid.uuid4()),
    )

    await _run(db_session, migration.UPGRADE_STATEMENTS)

    # Still to be judged: the player gets the belt at the next visit.
    checked = "SELECT belt_checked_at IS NULL FROM sparring_games WHERE id = :id"
    assert await _scalar(db_session, checked, id=game_id) is True
    belt = {"uid": user_id, "rung": 1400, "belt": "white", "game": game_id}
    await db_session.execute(sa.text(_BELT), belt)
    # The same colour twice, a second belt of one game, a row and a colour that do not exist.
    for bad in (
        {"game": None},
        {"belt": "yellow"},
        {"rung": 1450, "game": None},
        {"rung": 600, "belt": "pink", "game": None},
    ):
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                await db_session.execute(sa.text(_BELT), {**belt, **bad})

    # The white belt is for everyone: its win is judged again, against yellow.
    white = _load_migration(_WHITE)
    judged = "UPDATE sparring_games SET belt_checked_at = now() WHERE id = :id"
    await db_session.execute(sa.text(judged), {"id": game_id})
    await db_session.execute(sa.text(_BELT), {**belt, "belt": "orange", "game": None})
    await _run(db_session, white.UPGRADE_STATEMENTS)
    left = "SELECT string_agg(belt, ',') FROM sparring_belts WHERE user_id = :uid"
    assert await _scalar(db_session, left, uid=user_id) == "orange"
    assert await _scalar(db_session, checked, id=game_id) is True
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(sa.text(_BELT), belt)
    await _run(db_session, white.DOWNGRADE_STATEMENTS)
    await db_session.execute(sa.text(_BELT), belt)
