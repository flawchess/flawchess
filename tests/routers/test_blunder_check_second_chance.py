"""End to end through the API: a missed blunder comes back as a second, then a third chance.

Phase 280 (SEED-261208-q7m), AC-9 and AC-13. The dev clock moves the days; the session is started
through POST /sessions like the client does, and the repeat is played to its solution. During
play no payload names the repeat (the start and answer key sets are the plain ones); only the
solution of a caught or missed repeat carries `second_chance`.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.dev_clock import dev_now_utc
from app.main import app
from app.models.blunder_check import (
    BlunderCheckSession,
    BlunderCheckWindow,
    WindowArm,
    WindowOutcome,
)
from app.repositories import blunder_check_repository as repo
from app.services.blunder_check_rules import REPEAT_GAP_DAYS, WindowShape
from tests.blunder_check_seed import SEED_FACEPALM_SCORE, delete_blunder_check_sessions
from tests.routers.test_blunder_check_drill import (
    _ANSWER_KEYS,
    _BASE,
    _BLUNDER_AT_ONE,
    _BLUNDER_PLY,
    _SECONDS_PER_DAY,
    _START_KEYS,
    _answer,
    _call,
    _Clock,
    _force_own_shape,
    _ok,
    _setup,
    _Setup,
    _started,
    _window_row,
)

_DAY_AFTER_FIRST_GAP = (REPEAT_GAP_DAYS[1] + 1) * _SECONDS_PER_DAY
_DAY_AFTER_SECOND_GAP = (REPEAT_GAP_DAYS[2] + 1) * _SECONDS_PER_DAY
_MAIN_ARM_PROBABILITY = 0.8


@pytest.fixture
def clock() -> Iterator[_Clock]:
    c = _Clock()
    app.dependency_overrides[dev_now_utc] = lambda: c.now
    yield c
    app.dependency_overrides.pop(dev_now_utc, None)


async def _give_snapshot(test_engine, session_id: int) -> None:
    """The serve-time record the composer writes; the drill fixture inserts windows without one."""
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        async with session.begin():
            await session.execute(
                update(BlunderCheckWindow)
                .where(BlunderCheckWindow.session_id == session_id)
                .values(
                    selection_arm=int(WindowArm.MAIN),
                    arm_probability=_MAIN_ARM_PROBABILITY,
                    facepalm_score=SEED_FACEPALM_SCORE,
                    facepalm_played_prob=0.1,
                    facepalm_loss=3.0,
                    facepalm_missed=0.0,
                    type_mate=False,
                )
            )


async def _solution(s: _Setup, position: int = 0) -> dict[str, Any]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            f"{_BASE}/{s.session_id}/windows/{position}/solution",
            headers={"Authorization": f"Bearer {s.token}"},
        )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _session_windows(test_engine, session_id: int) -> list[BlunderCheckWindow]:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        rows = await session.execute(
            select(BlunderCheckWindow)
            .where(BlunderCheckWindow.session_id == session_id)
            .order_by(BlunderCheckWindow.position)
        )
        return list(rows.scalars())


async def _user_session_ids(test_engine, user_id: int) -> list[int]:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        rows = await session.execute(
            select(BlunderCheckSession.id).where(BlunderCheckSession.user_id == user_id)
        )
        return list(rows.scalars())


async def _next_session(test_engine, first: _Setup) -> tuple[_Setup, BlunderCheckWindow]:
    """Start a session through the API; return it with its single window (the repeat)."""
    resp = await _call(first.token, _BASE)
    assert resp.status_code == 200, resp.text
    session_id = resp.json()["session_id"]
    windows = await _session_windows(test_engine, session_id)
    assert len(windows) == 1
    return _Setup(first.user_id, first.token, session_id, first.game_ids), windows[0]


async def _play_repeat(s: _Setup, window: BlunderCheckWindow, *, catch: bool) -> dict[str, Any]:
    """Call every move before the blunder Good, then catch the blunder or let it through."""
    assert window.blunder_position is not None
    start = await _started(s)
    assert set(start) == _START_KEYS
    for move_index in range(1, window.blunder_position):
        assert set(await _ok(s, move_index, "safe")) == _ANSWER_KEYS
    last = await _ok(s, window.blunder_position, "blunder" if catch else "safe")
    assert set(last) == _ANSWER_KEYS
    assert last["outcome"] == ("caught" if catch else "missed")
    return await _solution(s)


def _parsed(value: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


@pytest.mark.asyncio
async def test_missed_blunder_returns_as_a_second_chance_and_a_catch_ends_it(
    test_engine, clock, monkeypatch
) -> None:
    async with _setup(test_engine, [_BLUNDER_AT_ONE]) as s:
        try:
            await _give_snapshot(test_engine, s.session_id)
            await _started(s)
            missed = await _ok(s, 1, "safe")
            missed_at = clock.now
            first_solution = await _solution(s)

            _force_own_shape(monkeypatch, WindowShape(3, 1))
            clock.advance(_DAY_AFTER_FIRST_GAP)
            second, window = await _next_session(test_engine, s)
            solution = await _play_repeat(second, window, catch=True)

            clock.advance(_DAY_AFTER_SECOND_GAP)
            maker = async_sessionmaker(test_engine, expire_on_commit=False)
            async with maker() as session:
                due_after_catch = await repo.due_repeats(
                    session, user_id=s.user_id, now_utc=clock.now, limit=10
                )
        finally:
            await delete_blunder_check_sessions(
                test_engine, await _user_session_ids(test_engine, s.user_id)
            )
    assert missed["outcome"] == "missed"
    # The first serve says nothing about a repeat.
    assert first_solution["second_chance"] is None
    # The same blunder of the same game, re-drawn to start at another move.
    assert (window.game_id, window.blunder_ply) == (s.game_ids[0], _BLUNDER_PLY)
    assert window.attempt == 2 and window.selection_arm == int(WindowArm.REPEAT)
    assert window.blunder_position != _BLUNDER_AT_ONE.blunder_position
    assert solution["outcome"] == "caught"
    assert solution["second_chance"]["attempt"] == 2
    assert _parsed(solution["second_chance"]["first_missed_at"]) == missed_at
    assert due_after_catch == []


@pytest.mark.asyncio
async def test_two_misses_lead_to_a_third_chance_and_no_fourth(
    test_engine, clock, monkeypatch
) -> None:
    async with _setup(test_engine, [_BLUNDER_AT_ONE]) as s:
        try:
            await _give_snapshot(test_engine, s.session_id)
            await _started(s)
            await _ok(s, 1, "safe")
            missed_at = clock.now

            _force_own_shape(monkeypatch, WindowShape(3, 1))
            clock.advance(_DAY_AFTER_FIRST_GAP)
            second, second_window = await _next_session(test_engine, s)
            second_solution = await _play_repeat(second, second_window, catch=False)

            # One week is not enough after the second miss.
            clock.advance(_DAY_AFTER_FIRST_GAP)
            too_early = await _call(s.token, _BASE)

            clock.advance(_DAY_AFTER_SECOND_GAP - _DAY_AFTER_FIRST_GAP)
            third, third_window = await _next_session(test_engine, s)
            third_solution = await _play_repeat(third, third_window, catch=False)

            clock.advance(4 * _DAY_AFTER_SECOND_GAP)
            fourth = await _call(s.token, _BASE)
        finally:
            await delete_blunder_check_sessions(
                test_engine, await _user_session_ids(test_engine, s.user_id)
            )
    assert second_window.attempt == 2
    assert second_solution["outcome"] == "missed"
    assert second_solution["second_chance"]["attempt"] == 2
    # Nothing left to serve: the only game's blunder is not due yet.
    assert too_early.status_code == 409
    assert third_window.attempt == 3 and third_window.blunder_ply == _BLUNDER_PLY
    assert third_solution["second_chance"]["attempt"] == 3
    assert _parsed(third_solution["second_chance"]["first_missed_at"]) == missed_at
    # Three misses: the blunder is dropped for good.
    assert fourth.status_code == 409


@pytest.mark.asyncio
async def test_false_alarm_in_a_repeat_says_nothing_about_the_second_chance(
    test_engine, clock, monkeypatch
) -> None:
    """D-08: the blunder was not reached, so its solution must not name it (it comes back)."""
    async with _setup(test_engine, [_BLUNDER_AT_ONE]) as s:
        try:
            await _give_snapshot(test_engine, s.session_id)
            await _started(s)
            await _ok(s, 1, "safe")

            _force_own_shape(monkeypatch, WindowShape(3, 1))
            clock.advance(_DAY_AFTER_FIRST_GAP)
            second, window = await _next_session(test_engine, s)
            await _started(second)
            alarm = await _ok(second, 1, "blunder")
            solution = await _solution(second)

            clock.advance(_DAY_AFTER_SECOND_GAP)
            maker = async_sessionmaker(test_engine, expire_on_commit=False)
            async with maker() as session:
                due = await repo.due_repeats(
                    session, user_id=s.user_id, now_utc=clock.now, limit=10
                )
        finally:
            await delete_blunder_check_sessions(
                test_engine, await _user_session_ids(test_engine, s.user_id)
            )
    # The repeat was re-drawn past position 1, so the first move is a safe one.
    assert window.blunder_position is not None and window.blunder_position > 1
    assert alarm["outcome"] == "false_alarm"
    assert solution["kind"] == "false_alarm" and "second_chance" not in solution
    # The chance is used; the third one follows.
    assert [item.attempt for item in due] == [3]


@pytest.mark.asyncio
async def test_stale_tab_ending_an_expired_repeat_does_not_reopen_a_caught_chain(
    test_engine, clock, monkeypatch
) -> None:
    """Review finding: two ended second attempts in one chain, one missed and one caught.

    The second chance is started in one session, which expires. The blunder is composed again
    as attempt 2 in a new session. The stale tab then plays the first copy to a miss (answers on
    an expired session are accepted, Phase 249), and the user catches the live copy. The catch
    ends the chain: nothing is due two weeks later.
    """
    async with _setup(test_engine, [_BLUNDER_AT_ONE]) as s:
        try:
            await _give_snapshot(test_engine, s.session_id)
            await _started(s)
            await _ok(s, 1, "safe")

            _force_own_shape(monkeypatch, WindowShape(3, 1))
            clock.advance((REPEAT_GAP_DAYS[1] + 1) * _SECONDS_PER_DAY)
            stale, stale_copy = await _next_session(test_engine, s)
            assert stale_copy.attempt == 2
            await _started(stale)

            clock.advance(_SECONDS_PER_DAY)
            live, live_copy = await _next_session(test_engine, s)
            assert live.session_id != stale.session_id
            assert (live_copy.attempt, live_copy.blunder_ply) == (2, stale_copy.blunder_ply)

            assert stale_copy.blunder_position is not None
            for move_index in range(1, stale_copy.blunder_position + 1):
                resp = await _answer(stale.token, stale.session_id, 0, move_index, "safe")
                assert resp.status_code == 200, resp.text
            stale_after = await _window_row(test_engine, stale.session_id, 0)
            solution = await _play_repeat(live, live_copy, catch=True)

            clock.advance((REPEAT_GAP_DAYS[2] + 1) * _SECONDS_PER_DAY)
            maker = async_sessionmaker(test_engine, expire_on_commit=False)
            async with maker() as session:
                due = await repo.due_repeats(
                    session, user_id=s.user_id, now_utc=clock.now, limit=10
                )
        finally:
            await delete_blunder_check_sessions(
                test_engine, await _user_session_ids(test_engine, s.user_id)
            )
    assert stale_after.outcome == int(WindowOutcome.MISSED)
    assert solution["outcome"] == "caught"
    assert due == []
