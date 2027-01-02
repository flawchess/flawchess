"""AC-1, AC-2: chain and round trip of Phase 292's migration (`disagree_reports`), over a report from before it."""

from __future__ import annotations

import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.test_phase_288_migration import _load_migration, _run, _scalar, _user

_REPORTS = "20270102_120000_a4c8e1d5b7f3_phase_292_disagree_reports.py"
_INSERT = (
    "INSERT INTO disagree_reports (user_id, session_window_id, question_idx, sparring_turn_id, reason, "
    "comment, rules_version) VALUES (:uid, :window, :idx, :turn, :reason, :comment, :rules)"
)
# Postgres 18 names NOT NULL constraints too. They keep the name of their table at the time, and nothing
# refers to them.
_NAMES = (
    "SELECT count(*) FROM (SELECT conname AS name FROM pg_constraint UNION ALL "
    "SELECT relname FROM pg_class) AS names WHERE name LIKE :pattern "
    "AND name NOT LIKE '%not\\_null'"
)


def test_migration_chain() -> None:
    migration = _load_migration(_REPORTS)
    assert (migration.revision, migration.down_revision) == ("a4c8e1d5b7f3", "f2d8b6c4a1e9")


async def _served_window(session: AsyncSession, user_id: int) -> int:
    header = await _scalar(
        session,
        "INSERT INTO threat_check_sessions (user_id, status, window_count, session_date, expires_on) "
        "VALUES (:uid, 'completed', 1, '2001-01-08', '2001-01-09') RETURNING id",
        uid=user_id,
    )
    window = await _scalar(
        session,
        "INSERT INTO threat_check_windows (kind, responder_is_white, start_fen, move_ucis, first_ply, "
        "anchor_ply, question_count) VALUES ('anchored', true, 'fen', 'e2e4', 19, 20, 1) RETURNING id",
    )
    return await _scalar(
        session,
        "INSERT INTO threat_check_session_windows (session_id, position, user_id, window_id, is_own, "
        "points_possible) VALUES (:sid, 0, :uid, :wid, false, 3) RETURNING id",
        sid=header,
        uid=user_id,
        wid=window,
    )


async def _turn(session: AsyncSession, user_id: int) -> int:
    game = await _scalar(
        session,
        "INSERT INTO sparring_games (user_id, game_uuid, status, session_date, goal_at_start, "
        "user_is_white, bot_rating, tc_preset, check_threat, check_critical, check_blunder, "
        "live_feedback, counts_points, counts_score, started_at) VALUES (:uid, :uuid, 'abandoned', "
        "'2001-01-08', 1, true, 800, '600+0', true, true, true, true, false, false, now()) RETURNING id",
        uid=user_id,
        uuid=str(uuid.uuid4()),
    )
    return await _scalar(
        session,
        "INSERT INTO sparring_turns (sparring_game_id, ply, asks_threat) VALUES (:game, 10, true) "
        "RETURNING id",
        game=game,
    )


@pytest.mark.asyncio
async def test_round_trip_with_an_old_report(db_session: AsyncSession) -> None:
    migration = _load_migration(_REPORTS)
    user_id = await _user(db_session)
    window, turn = await _served_window(db_session, user_id), await _turn(db_session, user_id)
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    assert await _scalar(db_session, _NAMES, pattern="%disagree\\_reports%") == 0
    report = await _scalar(
        db_session,
        "INSERT INTO threat_check_reports (user_id, session_window_id, question_idx, reason, comment, "
        "rules_version, created_at) VALUES (:uid, :window, 2, 'not_a_threat', 'why', 7, '2026-12-17') "
        "RETURNING id",
        uid=user_id,
        window=window,
    )
    row = "SELECT row_to_json(r)::text FROM {} r WHERE id = :id"
    before = await _scalar(db_session, row.format("threat_check_reports"), id=report)

    await _run(db_session, migration.UPGRADE_STATEMENTS)

    after = await _scalar(db_session, row.format("disagree_reports"), id=report)
    assert after == before.replace("}", ',"sparring_turn_id":null}')
    assert await _scalar(db_session, _NAMES, pattern="%threat\\_check\\_reports%") == 0

    # The old table has no place for a Sparring report or for "other".
    base = {"uid": user_id, "comment": "x", "rules": 7}
    sparring = {**base, "window": None, "idx": None, "turn": turn, "reason": "not_a_threat"}
    other = {**base, "window": window, "idx": 1, "turn": None, "reason": "other"}
    for values in (sparring, other):
        await db_session.execute(sa.text(_INSERT), values)
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    kept = "SELECT array_agg(id) FROM threat_check_reports WHERE user_id = :uid"
    assert await _scalar(db_session, kept, uid=user_id) == [report]


@pytest.mark.asyncio
async def test_the_checks(db_session: AsyncSession) -> None:
    user_id = await _user(db_session)
    window, turn = await _served_window(db_session, user_id), await _turn(db_session, user_id)
    question = {
        "uid": user_id,
        "window": window,
        "idx": 1,
        "turn": None,
        "reason": "threat_missed",
        "comment": None,
        "rules": 7,
    }
    of_turn = {**question, "window": None, "idx": None, "turn": turn, "rules": None}
    bad = (
        {**question, "turn": turn},  # two sources
        {**of_turn, "turn": None},  # no source
        {**question, "idx": None},  # a window without its question
        {**of_turn, "idx": 1},  # a question without its window
        {**question, "idx": 7},
        {**question, "rules": None},
        {**question, "reason": "too_hard"},
        {**question, "reason": "other"},  # no comment
        {**question, "comment": "x" * 501},
    )
    for values in bad:
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                await db_session.execute(sa.text(_INSERT), values)
    for values in (question, of_turn):
        await db_session.execute(sa.text(_INSERT), values)
        # One report per question and per turn.
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                await db_session.execute(sa.text(_INSERT), values)
