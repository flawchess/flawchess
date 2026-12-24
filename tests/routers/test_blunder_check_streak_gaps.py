"""Streak days lost or doubled outside Threat Check (SEED-261216-s5b, Phase 282 D-42 to D-44).

- The last move of a Blunder Check session completes it and credits its day (D-42).
- A changed weekday schedule never judges the days lived under the old one (D-43).
- Size 0 and back on the same day goes on with the day's session (D-44).
"""

from __future__ import annotations

import asyncio
import datetime
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.dev_clock import dev_now_utc
from app.main import app
from app.models.blunder_check import BlunderCheckSession
from app.models.train_settings import TrainSettings
from app.repositories import blunder_check_repository, threat_check_repository
from app.services import blunder_check_service
from tests.blunder_check_seed import delete_blunder_check_sessions, register_user
from tests.routers.test_blunder_check_drill import (
    _ABANDON_S,
    _BASE,
    _BLUNDER_AT_ONE,
    _BLUNDER_AT_THREE,
    _HERRING_3,
    _SECONDS_PER_DAY,
    _T0,
    _answer,
    _call,
    _Clock,
    _finish,
    _new_window,
    _ok,
    _session_count,
    _Setup,
    _setup,
    _start,
    _started,
    _window_row,
)
from tests.routers.test_blunder_check_solution import _better_move

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("threat_check_off")]

_PROGRESS = "/api/train/progress"
_SETTINGS = "/api/train/settings"
_STREAK = 3
_SHIELD = 1
_TODAY = _T0.date()  # a Tuesday
_ALL_DAYS = 127
_WEEKDAYS = 0b0011111
_MON_WED_FRI = 0b0010101
_TUE_FRI = 0b0010010
_FRIDAY_BIT = 1 << 4
_SUNDAY_BIT = 1 << 6
_LOCK_WAIT_S = 10
#: Midday on the Sunday after `_T0`.
_SUNDAY_NOON = _T0 + datetime.timedelta(days=5)
_FRIDAY = _SUNDAY_NOON.date() - datetime.timedelta(days=2)
_SATURDAY = _SUNDAY_NOON.date() - datetime.timedelta(days=1)


@pytest.fixture
def clock() -> Iterator[_Clock]:
    c = _Clock()
    app.dependency_overrides[dev_now_utc] = lambda: c.now
    yield c
    app.dependency_overrides.pop(dev_now_utc, None)


def _day(offset: int) -> datetime.date:
    return _TODAY + datetime.timedelta(days=offset)


async def _hold_streak(test_engine, user_id: int, **overrides: object) -> None:
    """A streak of 3 with one freeze, settled through the day before `_T0`."""
    values: dict[str, object] = {
        "timezone": "UTC",
        "weekday_mask": _ALL_DAYS,
        "puzzles_per_session": 6,
        "blunder_check_per_session": 2,
        "threat_check_per_session": 0,
        "sparring_games_per_day": 0,
        "streak_count": _STREAK,
        "shield_level": _SHIELD,
        "streak_settled_through": _day(-1),
        "pool_eligible_since": _day(-30),
        **overrides,
    }
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        stmt = pg_insert(TrainSettings).values(user_id=user_id, **values)
        await session.execute(
            stmt.on_conflict_do_update(index_elements=["user_id"], set_=dict(values))
        )


async def _row(test_engine, user_id: int) -> TrainSettings:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        return (
            await session.execute(select(TrainSettings).where(TrainSettings.user_id == user_id))
        ).scalar_one()


async def _streak(test_engine, user_id: int) -> tuple[int, int]:
    row = await _row(test_engine, user_id)
    return row.streak_count, row.shield_level


async def _status(test_engine, session_id: int) -> str:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        return (
            await session.execute(
                select(BlunderCheckSession.status).where(BlunderCheckSession.id == session_id)
            )
        ).scalar_one()


async def _set_session(test_engine, session_id: int, **values: object) -> None:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(BlunderCheckSession).where(BlunderCheckSession.id == session_id).values(**values)
        )


async def _request(
    token: str, method: str, path: str, body: dict[str, object] | None = None
) -> Any:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.request(
            method, path, headers={"Authorization": f"Bearer {token}"}, json=body
        )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _put_settings(token: str, **overrides: object) -> dict[str, Any]:
    body: dict[str, object] = {
        "timezone": "UTC",
        "weekday_mask": _ALL_DAYS,
        "puzzles_per_session": 6,
        "reminder_enabled": False,
        "reminder_hour": 18,
        "reminder_intent_at": None,
        **overrides,
    }
    return await _request(token, "PUT", _SETTINGS, body)


async def _bc_mode(token: str) -> dict[str, Any]:
    return (await _request(token, "GET", _PROGRESS))["modes"]["blunder_check"]


async def _clear_herring(s: _Setup, position: int = 0) -> None:
    await _started(s, position)
    for move_index in (1, 2, 3):
        await _ok(s, move_index, "safe", position=position)


def _no_supply(monkeypatch: pytest.MonkeyPatch) -> None:
    async def nothing(*_args: object, **_kwargs: object) -> list[object]:
        return []

    monkeypatch.setattr(blunder_check_service, "_compose_for_user", nothing)


# ---------------------------------------------------------------------------
# D-42: the last move of a session completes it
# ---------------------------------------------------------------------------


async def test_the_last_answer_completes_the_session_and_credits_the_day(
    test_engine, clock
) -> None:
    """The app is closed on the last solution: the day counts, and the next day reads no miss."""
    async with _setup(test_engine, [_HERRING_3, _HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _clear_herring(s, 0)
        assert await _status(test_engine, s.session_id) == "open"
        assert await _streak(test_engine, s.user_id) == (_STREAK, _SHIELD)
        await _clear_herring(s, 1)
        assert await _status(test_engine, s.session_id) == "completed"
        assert await _streak(test_engine, s.user_id) == (_STREAK + 1, _SHIELD + 1)
        # The last solution is still on screen: the reload finds the day's session.
        opened = await _request(s.token, "GET", f"{_BASE}/open")
        assert (opened["session_id"], opened["completed"], opened["current_position"]) == (
            s.session_id,
            True,
            None,
        )
        # Its Next reads the result and credits nothing more.
        finished = await _finish(s.token, s.session_id)
        assert finished.status_code == 200 and finished.json()["score_pct"] == 100
        assert await _streak(test_engine, s.user_id) == (_STREAK + 1, _SHIELD + 1)

        clock.advance(_SECONDS_PER_DAY)
        assert await _request(s.token, "GET", f"{_BASE}/open") is None
        progress = await _request(s.token, "GET", _PROGRESS)
        assert progress["session_streak_count"] == _STREAK + 1


async def test_the_last_better_move_completes_the_session(test_engine, clock) -> None:
    async with _setup(test_engine, [_BLUNDER_AT_ONE]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _started(s)
        await _ok(s, 1, "blunder")
        # The better move is part of the sequence: not over, one left on the card and the badge.
        assert await _status(test_engine, s.session_id) == "open"
        mode = await _bc_mode(s.token)
        assert (mode["state"], mode["remaining"], mode["pending"]) == ("in_progress", 1, 1)

        key = (await _window_row(test_engine, s.session_id, 0)).key_uci
        assert key is not None
        assert (await _better_move(s, 0, key)).status_code == 200
        assert await _status(test_engine, s.session_id) == "completed"
        assert await _streak(test_engine, s.user_id) == (_STREAK + 1, _SHIELD + 1)
        assert (await _bc_mode(s.token))["state"] == "done"

        again = await _better_move(s, 0, key)
        assert again.status_code == 409 and again.json()["detail"] == "better_move_done"
        assert await _streak(test_engine, s.user_id) == (_STREAK + 1, _SHIELD + 1)


async def test_a_timeout_settled_on_a_reload_completes_the_session(test_engine, clock) -> None:
    async with _setup(test_engine, [_HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _started(s)
        await _ok(s, 1, "safe")
        await _ok(s, 2, "safe")
        clock.advance(_ABANDON_S)
        reload = await _start(s.token, s.session_id, 0)
        assert reload.status_code == 200 and reload.json()["outcome"] == "cleared"
        assert await _status(test_engine, s.session_id) == "completed"
        assert await _streak(test_engine, s.user_id) == (_STREAK + 1, _SHIELD + 1)


@pytest.mark.parametrize("played_out", [True, False])
async def test_the_next_start_completes_a_played_out_session_of_a_past_day(
    test_engine, clock, played_out: bool
) -> None:
    """A session played to its end before this rule was deployed is still open the next day. One
    whose better move was never played is not over and expires."""
    async with _setup(test_engine, [_HERRING_3 if played_out else _BLUNDER_AT_ONE]) as s:
        if played_out:
            await _clear_herring(s)
        else:
            await _started(s)
            await _ok(s, 1, "safe")
        await _set_session(test_engine, s.session_id, status="open", completed_at=None)
        await _hold_streak(test_engine, s.user_id, shield_level=2)
        clock.advance(_SECONDS_PER_DAY)
        resp = await _call(s.token, _BASE)
        try:
            assert await _status(test_engine, s.session_id) == (
                "completed" if played_out else "expired"
            )
            if played_out:
                assert await _streak(test_engine, s.user_id) == (_STREAK + 1, 3)
        finally:
            fresh = [resp.json()["session_id"]] if resp.status_code == 200 else []
            await delete_blunder_check_sessions(test_engine, fresh)


async def test_the_next_start_settles_a_last_question_that_ran_out(test_engine, clock) -> None:
    """The app was closed on the last question: the session was played to its end."""
    async with _setup(test_engine, [_HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id, shield_level=2)
        await _started(s)
        await _ok(s, 1, "safe")
        await _ok(s, 2, "safe")
        clock.advance(_SECONDS_PER_DAY)
        resp = await _call(s.token, _BASE)
        try:
            assert await _status(test_engine, s.session_id) == "completed"
            assert await _streak(test_engine, s.user_id) == (_STREAK + 1, 3)
        finally:
            fresh = [resp.json()["session_id"]] if resp.status_code == 200 else []
            await delete_blunder_check_sessions(test_engine, fresh)


async def test_a_session_extended_during_its_last_answer_stays_open(test_engine, clock) -> None:
    """A settings save appends a window while the last answer is graded: the answer waits for the
    save and finds the session one window longer."""
    async with _setup(test_engine, [_HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _started(s)
        await _ok(s, 1, "safe")
        await _ok(s, 2, "safe")
        extra = await _new_window(test_engine, s.user_id, 1, _HERRING_3)
        s.game_ids.append(extra.game_id)
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with maker() as session, session.begin():
            await blunder_check_repository.lock_open_session(session, user_id=s.user_id)
            last = asyncio.create_task(_answer(s.token, s.session_id, 0, 3, "safe"))
            await _wait_for_a_blocked_query(test_engine)
            await blunder_check_repository.append_windows(
                session, user_id=s.user_id, session_id=s.session_id, windows=[extra]
            )
        assert (await last).status_code == 200
        assert await _status(test_engine, s.session_id) == "open"
        assert await _streak(test_engine, s.user_id) == (_STREAK, _SHIELD)


async def _wait_for_a_blocked_query(test_engine) -> None:
    """Until some request of this test database waits for a lock."""
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with asyncio.timeout(_LOCK_WAIT_S):
        while True:
            async with maker() as session:
                waiting = await session.execute(
                    text(
                        "SELECT count(*) FROM pg_stat_activity"
                        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
                    )
                )
                if waiting.scalar_one() > 0:
                    return
            await asyncio.sleep(0.02)


# ---------------------------------------------------------------------------
# D-44: size 0 and back on the same day
# ---------------------------------------------------------------------------


async def test_size_0_and_back_goes_on_with_the_days_session(
    test_engine, clock, monkeypatch
) -> None:
    """It composed a second session on the same day: the Points board had no daily limit."""
    async with _setup(test_engine, [_HERRING_3, _BLUNDER_AT_THREE]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _clear_herring(s, 0)
        await _put_settings(s.token, blunder_check_per_session=0)
        assert await _status(test_engine, s.session_id) == "expired"
        assert (await _bc_mode(s.token))["state"] == "off"

        extra = await _new_window(test_engine, s.user_id, 1, _BLUNDER_AT_THREE)
        s.game_ids.append(extra.game_id)

        async def one_window(*_args: object, **_kwargs: object) -> list[object]:
            return [extra]

        monkeypatch.setattr(blunder_check_service, "_compose_for_user", one_window)
        await _put_settings(s.token, blunder_check_per_session=2)
        mode = await _bc_mode(s.token)
        assert (mode["state"], mode["remaining"]) == ("in_progress", 1)
        started = await _request(s.token, "POST", _BASE)
        assert (started["session_id"], started["current_position"]) == (s.session_id, 1)
        assert [w["outcome"] for w in started["windows"]] == ["cleared", None]
        assert await _session_count(test_engine, s.user_id) == 1
        assert await _streak(test_engine, s.user_id) == (_STREAK, _SHIELD)


@pytest.mark.parametrize("new_size", [1, 2])
async def test_a_reopened_session_with_nothing_left_to_play_completes(
    test_engine, clock, monkeypatch, new_size: int
) -> None:
    """Size 1: the one played window is the whole session. Size 2 without supply: nothing can be
    appended, so the session is over as well. Both credit the day once."""
    async with _setup(test_engine, [_HERRING_3, _HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _clear_herring(s, 0)
        await _put_settings(s.token, blunder_check_per_session=0)
        _no_supply(monkeypatch)
        await _put_settings(s.token, blunder_check_per_session=new_size)
        assert await _status(test_engine, s.session_id) == "completed"
        assert await _streak(test_engine, s.user_id) == (_STREAK + 1, _SHIELD + 1)


async def test_a_switched_off_session_nobody_saw_is_dropped(test_engine, clock) -> None:
    async with _setup(test_engine, [_HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _put_settings(s.token, blunder_check_per_session=0)
        await _put_settings(s.token, blunder_check_per_session=2)
        assert await _session_count(test_engine, s.user_id) == 0
        assert (await _bc_mode(s.token))["state"] == "pending"


async def test_a_finished_day_is_not_reopened(test_engine, clock) -> None:
    async with _setup(test_engine, [_HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _clear_herring(s)
        await _put_settings(s.token, blunder_check_per_session=0)
        await _put_settings(s.token, blunder_check_per_session=2)
        assert (await _request(s.token, "POST", _BASE))["completed"] is True
        assert await _session_count(test_engine, s.user_id) == 1
        assert await _streak(test_engine, s.user_id) == (_STREAK + 1, _SHIELD + 1)


async def test_a_start_reopens_a_session_the_save_missed(test_engine, clock) -> None:
    """The save that switches the mode on can look at another day (it moves the timezone too)."""
    async with _setup(test_engine, [_HERRING_3, _HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _clear_herring(s, 0)
        await _set_session(test_engine, s.session_id, status="expired")
        started = await _request(s.token, "POST", _BASE)
        assert (started["session_id"], started["current_position"]) == (s.session_id, 1)
        assert await _session_count(test_engine, s.user_id) == 1


async def test_a_start_waits_for_a_settings_save(test_engine, clock) -> None:
    """A Start that ran beside a save deadlocked with it over the switched-off session, or
    reopened it under the old size. It waits for the save's trainer lock now."""
    async with _setup(test_engine, [_HERRING_3, _HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _clear_herring(s, 0)
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with maker() as session, session.begin():
            await threat_check_repository.lock_trainer(session, user_id=s.user_id)
            start = asyncio.create_task(_call(s.token, _BASE))
            await _wait_for_a_blocked_query(test_engine)
            await session.execute(
                update(TrainSettings)
                .where(TrainSettings.user_id == s.user_id)
                .values(blunder_check_per_session=0)
            )
            await session.execute(
                update(BlunderCheckSession)
                .where(BlunderCheckSession.id == s.session_id)
                .values(status="expired")
            )
        assert (await start).status_code == 409
        assert await _status(test_engine, s.session_id) == "expired"


async def test_a_session_completed_over_a_shown_window_answers_its_result(
    test_engine, clock
) -> None:
    """A resize to 1 completes the session while its second window is on screen. The Start used to
    point at that window, and its finish was refused for ever."""
    async with _setup(test_engine, [_HERRING_3, _HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id)
        await _clear_herring(s, 0)
        await _started(s, 1)
        await _put_settings(s.token, blunder_check_per_session=1)
        assert await _status(test_engine, s.session_id) == "completed"
        assert (await _request(s.token, "POST", _BASE))["current_position"] is None
        finished = await _finish(s.token, s.session_id)
        assert finished.status_code == 200, finished.text
        assert [w["position"] for w in finished.json()["windows"]] == [0]
        assert await _streak(test_engine, s.user_id) == (_STREAK + 1, _SHIELD + 1)


# ---------------------------------------------------------------------------
# D-43: a new schedule never judges a day of the old one
# ---------------------------------------------------------------------------


async def _sunday_user(test_engine, clock: _Clock, prefix: str, **row: object) -> tuple[int, str]:
    """Trains Monday to Friday, settled through Friday; now it is Sunday noon."""
    user_id, token = await register_user(prefix, beta=False, test_engine=test_engine)
    await _hold_streak(
        test_engine,
        user_id,
        **{"weekday_mask": _WEEKDAYS, "streak_settled_through": _FRIDAY, **row},
    )
    clock.now = _SUNDAY_NOON
    return user_id, token


async def _add_completed_day(test_engine, user_id: int, day: datetime.date) -> int:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        row = BlunderCheckSession(
            user_id=user_id,
            status="completed",
            window_count=1,
            session_date=day,
            expires_on=day + datetime.timedelta(days=1),
            completed_at=_T0,
        )
        session.add(row)
        await session.flush()
        return row.id


async def test_a_widened_schedule_does_not_read_a_day_off_as_missed(test_engine, clock) -> None:
    """Ticking the weekend on a Sunday read Saturday as missed: the last freeze and the streak
    were gone."""
    user_id, token = await _sunday_user(test_engine, clock, "widen-missed")
    saved = await _put_settings(token, weekday_mask=_ALL_DAYS)
    assert saved["weekday_mask"] == _ALL_DAYS
    await _request(token, "GET", _PROGRESS)
    assert await _streak(test_engine, user_id) == (_STREAK, _SHIELD)
    # The new schedule holds from the day of the save: an idle Sunday counts as missed.
    clock.advance(_SECONDS_PER_DAY)
    await _request(token, "GET", _PROGRESS)
    assert await _streak(test_engine, user_id) == (0, 0)


async def test_a_widened_schedule_does_not_credit_a_day_off_twice(test_engine, clock) -> None:
    """Saturday's training as a day off has earned its freeze. The wider schedule credited it
    again: one more freeze and a streak day."""
    user_id, token = await _sunday_user(
        test_engine, clock, "widen-twice", shield_level=2, streak_credited_on=_SATURDAY
    )
    session_id = await _add_completed_day(test_engine, user_id, _SATURDAY)
    try:
        await _put_settings(token, weekday_mask=_ALL_DAYS)
        await _request(token, "GET", _PROGRESS)
        assert await _streak(test_engine, user_id) == (_STREAK, 2)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])


async def test_training_credited_as_a_day_off_today_is_not_credited_again_tomorrow(
    test_engine, clock
) -> None:
    sunday = _SUNDAY_NOON.date()
    user_id, token = await _sunday_user(
        test_engine, clock, "widen-today", shield_level=2, streak_credited_on=sunday
    )
    session_id = await _add_completed_day(test_engine, user_id, sunday)
    try:
        await _put_settings(token, weekday_mask=_ALL_DAYS)
        clock.advance(_SECONDS_PER_DAY)
        await _request(token, "GET", _PROGRESS)
        assert await _streak(test_engine, user_id) == (_STREAK, 2)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])


async def test_an_earlier_day_finished_after_todays_training_changes_nothing(
    test_engine, clock
) -> None:
    """Today's training earned its freeze, then Friday's open session was finished: the credited
    day reads Friday, and the wider schedule still must not credit today again."""
    sunday = _SUNDAY_NOON.date()
    user_id, token = await _sunday_user(
        test_engine, clock, "widen-late", shield_level=2, streak_credited_on=_FRIDAY
    )
    sessions = [await _add_completed_day(test_engine, user_id, day) for day in (_FRIDAY, sunday)]
    try:
        await _put_settings(token, weekday_mask=_ALL_DAYS)
        clock.advance(_SECONDS_PER_DAY)
        await _request(token, "GET", _PROGRESS)
        assert await _streak(test_engine, user_id) == (_STREAK, 2)
    finally:
        await delete_blunder_check_sessions(test_engine, sessions)


@pytest.mark.parametrize(
    "masks",
    [(_MON_WED_FRI | _SUNDAY_BIT,), (_MON_WED_FRI & ~_FRIDAY_BIT, _MON_WED_FRI)],
    ids=["weekday-added", "unticked-and-ticked-again"],
)
async def test_a_changed_schedule_costs_nothing_for_a_day_that_can_still_be_made_up(
    test_engine, clock, masks: tuple[int, ...]
) -> None:
    """Friday was not trained and its window is open until Monday (Mon/Wed/Fri schedule). Judging
    it at the save took the last freeze and the streak (owner, 2026-12-17: be generous)."""
    user_id, token = await _sunday_user(
        test_engine,
        clock,
        "open-missed",
        weekday_mask=_MON_WED_FRI,
        streak_settled_through=_FRIDAY - datetime.timedelta(days=2),
    )
    for mask in masks:
        await _put_settings(token, weekday_mask=mask)
    await _request(token, "GET", _PROGRESS)
    assert await _streak(test_engine, user_id) == (_STREAK, _SHIELD)


async def test_a_changed_schedule_still_counts_a_missed_day_that_is_over(
    test_engine, clock
) -> None:
    """Wednesday's window closed on Friday: it costs its freeze. Friday's is open and costs none."""
    user_id, token = await _sunday_user(
        test_engine,
        clock,
        "closed-missed",
        weekday_mask=_MON_WED_FRI,
        streak_settled_through=_FRIDAY - datetime.timedelta(days=4),
        shield_level=3,
    )
    await _put_settings(token, weekday_mask=_ALL_DAYS)
    await _request(token, "GET", _PROGRESS)
    assert await _streak(test_engine, user_id) == (_STREAK, 2)


async def test_a_session_finished_after_a_changed_schedule_keeps_the_streak(
    test_engine, clock
) -> None:
    """Tuesday's session, left open over a save on Wednesday and finished after it: the streak holds
    and the late training earns a freeze."""
    async with _setup(test_engine, [_HERRING_3]) as s:
        await _hold_streak(test_engine, s.user_id, weekday_mask=_TUE_FRI)
        clock.advance(_SECONDS_PER_DAY)
        await _put_settings(s.token, weekday_mask=_ALL_DAYS)
        assert await _streak(test_engine, s.user_id) == (_STREAK, _SHIELD)
        await _clear_herring(s)
        assert await _status(test_engine, s.session_id) == "completed"
        assert await _streak(test_engine, s.user_id) == (_STREAK, _SHIELD + 1)


async def test_a_save_that_keeps_the_schedule_judges_no_open_day(test_engine, clock) -> None:
    """Friday's window is open until Monday, and a saved reminder hour does not close it."""
    wednesday = _FRIDAY - datetime.timedelta(days=2)
    user_id, token = await _sunday_user(
        test_engine,
        clock,
        "same-mask",
        weekday_mask=_MON_WED_FRI,
        streak_settled_through=wednesday,
    )
    await _put_settings(token, weekday_mask=_MON_WED_FRI, reminder_hour=20)
    assert (await _row(test_engine, user_id)).streak_settled_through == wednesday
    assert await _streak(test_engine, user_id) == (_STREAK, _SHIELD)


async def test_a_schedule_saved_with_a_timezone_ahead_settles_the_day_off(
    test_engine, clock
) -> None:
    """It is Sunday noon in UTC and already Monday in Auckland: Sunday was a day off and is over
    with the save, so the new schedule must not read it as missed."""
    user_id, token = await _sunday_user(test_engine, clock, "widen-ahead")
    await _put_settings(token, weekday_mask=_ALL_DAYS, timezone="Pacific/Auckland")
    await _request(token, "GET", _PROGRESS)
    assert await _streak(test_engine, user_id) == (_STREAK, _SHIELD)


async def test_a_schedule_saved_with_a_timezone_behind_leaves_today_open(
    test_engine, clock
) -> None:
    """It is Monday in Auckland and still Sunday in UTC: Sunday is today after the save."""
    user_id, token = await _sunday_user(
        test_engine, clock, "widen-timezone", timezone="Pacific/Auckland"
    )
    await _put_settings(token, weekday_mask=_ALL_DAYS, timezone="UTC")
    assert (await _row(test_engine, user_id)).streak_settled_through == _SATURDAY
