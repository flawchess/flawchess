"""The streak with Threat Check as the third mode (Phase 282 D-19, AC-6), at the repository.

The day rule is tested as a pure function in `tests/services/test_train_scheduler.py` and through
the API in `tests/routers/test_train_threat_check_mode.py`. Here: both paths that judge a day
(the eager `apply_day_completion` and the lazy walk in `get_progress`), the one-day read the
reminder uses (`day_complete_on`), and the launch day (`threat_check_streak_from`): days before
it are judged without Threat Check.

Session headers only, no windows: the day rule reads the completed session's date.
"""

from __future__ import annotations

import datetime

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.blunder_check import BlunderCheckSession
from app.models.drill_session import DrillSession
from app.models.threat_check import ThreatCheckSession
from app.models.train_settings import TrainSettings
from app.repositories import train_repository
from app.services.train_scheduler import ALL_WEEKDAYS_MASK
from tests.blunder_check_seed import register_user

pytestmark = pytest.mark.asyncio

_NOW = datetime.datetime(2026, 12, 15, 12, 0, tzinfo=datetime.timezone.utc)
_DAY = datetime.date(2026, 12, 15)  # a Tuesday
_YESTERDAY = datetime.date(2026, 12, 14)
_STREAK = 3
_SHIELD = 2
_TC_SIZE = 3

type Mode = type[DrillSession] | type[BlunderCheckSession] | type[ThreatCheckSession]
_ALL: tuple[Mode, ...] = (DrillSession, BlunderCheckSession, ThreatCheckSession)
_WITHOUT_THREAT_CHECK: tuple[Mode, ...] = (DrillSession, BlunderCheckSession)


def _maker(test_engine) -> async_sessionmaker:
    return async_sessionmaker(test_engine, expire_on_commit=False)


async def _holder(
    test_engine,
    prefix: str,
    *,
    streak_from: datetime.date | None = None,
    settled_through: datetime.date = _YESTERDAY,
    tc_size: int = _TC_SIZE,
) -> int:
    """A streak holder in UTC with all three modes on, every day scheduled."""
    user_id, _ = await register_user(prefix, beta=True, test_engine=test_engine)
    async with _maker(test_engine)() as session, session.begin():
        await train_repository.get_or_create_settings(session, user_id=user_id)
        await session.execute(
            update(TrainSettings)
            .where(TrainSettings.user_id == user_id)
            .values(
                weekday_mask=ALL_WEEKDAYS_MASK,
                streak_count=_STREAK,
                shield_level=_SHIELD,
                streak_settled_through=settled_through,
                pool_eligible_since=settled_through,
                threat_check_per_session=tc_size,
                threat_check_streak_from=streak_from,
            )
        )
    return user_id


async def _done(test_engine, user_id: int, day: datetime.date, modes: tuple[Mode, ...]) -> None:
    """A completed session dated `day` for each of these modes."""
    at = datetime.datetime.combine(day, datetime.time(12), datetime.timezone.utc)
    window = {"session_date": day, "expires_on": day + datetime.timedelta(days=1)}
    async with _maker(test_engine)() as session, session.begin():
        for mode in modes:
            count = {"puzzle_count": 1} if mode is DrillSession else {"window_count": 1}
            session.add(
                mode(user_id=user_id, status="completed", completed_at=at, **window, **count)
            )


async def _purge(test_engine, user_id: int) -> None:
    async with _maker(test_engine)() as session, session.begin():
        for mode in _ALL:
            await session.execute(delete(mode).where(mode.user_id == user_id))


async def _credit(
    test_engine, user_id: int, day: datetime.date, now_utc: datetime.datetime = _NOW
) -> bool:
    async with _maker(test_engine)() as session, session.begin():
        return await train_repository.apply_day_completion(
            session, user_id=user_id, day=day, now_utc=now_utc
        )


async def _progress_at(
    test_engine, user_id: int, now_utc: datetime.datetime
) -> train_repository.ProgressSnapshot:
    async with _maker(test_engine)() as session, session.begin():
        return await train_repository.get_progress(session, user_id=user_id, now_utc=now_utc)


async def _streak(test_engine, user_id: int) -> tuple[int, int]:
    async with _maker(test_engine)() as session:
        row = (
            await session.execute(select(TrainSettings).where(TrainSettings.user_id == user_id))
        ).scalar_one()
        return row.streak_count, row.shield_level


async def test_two_modes_done_do_not_credit_a_three_mode_day(test_engine) -> None:
    """Eager path: puzzles and blunder check finished, Threat Check owed. No credit, and once the
    day has passed the lazy walk judges it missed."""
    user_id = await _holder(test_engine, "three-mode-owed")
    try:
        await _done(test_engine, user_id, _DAY, _WITHOUT_THREAT_CHECK)
        assert await _credit(test_engine, user_id, _DAY) is False
        assert await _streak(test_engine, user_id) == (_STREAK, _SHIELD)
        today = await _progress_at(test_engine, user_id, _NOW)
        assert today.day_complete is False
        tomorrow = await _progress_at(test_engine, user_id, _NOW + datetime.timedelta(days=1))
        assert tomorrow.session_streak_count == _STREAK
        assert tomorrow.shield_level == _SHIELD - 1
    finally:
        await _purge(test_engine, user_id)


async def test_the_third_finish_credits_the_day_once(test_engine) -> None:
    user_id = await _holder(test_engine, "three-mode-done")
    try:
        await _done(test_engine, user_id, _DAY, _ALL)
        assert await _credit(test_engine, user_id, _DAY) is True
        assert (await _streak(test_engine, user_id))[0] == _STREAK + 1
        assert await _credit(test_engine, user_id, _DAY) is False
        assert (await _streak(test_engine, user_id))[0] == _STREAK + 1
        assert (await _progress_at(test_engine, user_id, _NOW)).day_complete is True
    finally:
        await _purge(test_engine, user_id)


async def test_a_finish_after_midnight_credits_its_day_once(test_engine) -> None:
    """Review finding (Phase 282): the day's last session is finished ten minutes after its day
    ended. The walk inside the credit call judges the day (streak +1, one freeze); the credit
    itself must not add a second freeze on top."""
    user_id = await _holder(test_engine, "three-mode-midnight")
    after_midnight = datetime.datetime(2026, 12, 16, 0, 10, tzinfo=datetime.timezone.utc)
    try:
        await _done(test_engine, user_id, _DAY, _ALL)
        assert await _credit(test_engine, user_id, _DAY, after_midnight) is True
        assert await _streak(test_engine, user_id) == (_STREAK + 1, _SHIELD + 1)
        assert await _credit(test_engine, user_id, _DAY, after_midnight) is False
        assert await _streak(test_engine, user_id) == (_STREAK + 1, _SHIELD + 1)
    finally:
        await _purge(test_engine, user_id)


async def test_a_day_judged_missed_earlier_still_earns_its_freeze_when_completed_late(
    test_engine,
) -> None:
    """The other late completion stays as it was: the day was settled as missed by an earlier
    read (one freeze used), and finishing it afterwards gives a freeze back, no streak."""
    user_id = await _holder(test_engine, "three-mode-late")
    next_day = _NOW + datetime.timedelta(days=1)
    try:
        await _done(test_engine, user_id, _DAY, _WITHOUT_THREAT_CHECK)
        missed = await _progress_at(test_engine, user_id, next_day)
        assert (missed.session_streak_count, missed.shield_level) == (_STREAK, _SHIELD - 1)
        await _done(test_engine, user_id, _DAY, (ThreatCheckSession,))
        assert await _credit(test_engine, user_id, _DAY, next_day) is True
        assert await _streak(test_engine, user_id) == (_STREAK, _SHIELD)
    finally:
        await _purge(test_engine, user_id)


async def test_the_lazy_walk_counts_a_three_mode_day(test_engine) -> None:
    """No eager credit ran (as after a crash between the finish and the credit): the next day's
    progress read settles the day from the three completed sessions."""
    user_id = await _holder(test_engine, "three-mode-lazy")
    try:
        await _done(test_engine, user_id, _DAY, _ALL)
        tomorrow = await _progress_at(test_engine, user_id, _NOW + datetime.timedelta(days=1))
        assert tomorrow.session_streak_count == _STREAK + 1
        assert tomorrow.shield_level >= _SHIELD
    finally:
        await _purge(test_engine, user_id)


@pytest.mark.parametrize(
    ("modes", "tc_size", "expected"),
    [
        (_ALL, _TC_SIZE, True),
        (_WITHOUT_THREAT_CHECK, _TC_SIZE, False),
        # Threat Check off: it is not part of the day.
        (_WITHOUT_THREAT_CHECK, 0, True),
        ((ThreatCheckSession,), _TC_SIZE, False),
    ],
)
async def test_the_one_day_read_follows_the_same_rule(
    test_engine, modes: tuple[Mode, ...], tc_size: int, expected: bool
) -> None:
    """`day_complete_on` is what the reminder asks before it nudges."""
    user_id = await _holder(test_engine, "three-mode-read", tc_size=tc_size)
    try:
        await _done(test_engine, user_id, _DAY, modes)
        async with _maker(test_engine)() as session:
            settings_row = await train_repository.get_settings(session, user_id=user_id)
            assert settings_row is not None
            complete = await train_repository.day_complete_on(
                session, user_id=user_id, day=_DAY, settings_row=settings_row
            )
            days = await train_repository.complete_days_for(
                session, user_id=user_id, settings_row=settings_row
            )
        assert complete is expected
        assert (_DAY in days) is expected
    finally:
        await _purge(test_engine, user_id)


async def test_days_before_the_launch_day_are_judged_without_threat_check(test_engine) -> None:
    """A streak holder at launch: yesterday (puzzles and blunder check only) stays a complete day
    and counts in the week; the same two sessions on the launch day do not complete it."""
    user_id = await _holder(
        test_engine,
        "three-mode-launch",
        streak_from=_DAY,
        settled_through=_YESTERDAY - datetime.timedelta(days=1),
    )
    try:
        await _done(test_engine, user_id, _YESTERDAY, _WITHOUT_THREAT_CHECK)
        await _done(test_engine, user_id, _DAY, _WITHOUT_THREAT_CHECK)
        today = await _progress_at(test_engine, user_id, _NOW)
        # Monday counted under the old rule: the streak ticks and the week shows one day.
        assert today.session_streak_count == _STREAK + 1
        assert today.current_week_completed == 1
        assert today.day_complete is False
        tomorrow = await _progress_at(test_engine, user_id, _NOW + datetime.timedelta(days=1))
        # The launch day itself needed Threat Check and is judged missed.
        assert tomorrow.session_streak_count == _STREAK + 1
        assert tomorrow.shield_level < today.shield_level
    finally:
        await _purge(test_engine, user_id)


async def test_without_a_launch_day_every_day_needs_threat_check(test_engine) -> None:
    """A row created after the launch has no launch day: the three-mode rule holds throughout."""
    user_id = await _holder(
        test_engine,
        "three-mode-no-launch",
        settled_through=_YESTERDAY - datetime.timedelta(days=1),
    )
    try:
        await _done(test_engine, user_id, _YESTERDAY, _WITHOUT_THREAT_CHECK)
        today = await _progress_at(test_engine, user_id, _NOW)
        assert today.session_streak_count == _STREAK
        assert today.current_week_completed == 0
    finally:
        await _purge(test_engine, user_id)
