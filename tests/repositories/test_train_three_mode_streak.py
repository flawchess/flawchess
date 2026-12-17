"""The streak with three Train modes under the any-mode rule (Phase 282 D-30, AC-6), at the
repository.

The day rule is tested as a pure function in `tests/services/test_train_scheduler.py` and through
the API in `tests/routers/test_train_threat_check_mode.py`. Here: both paths that judge a day
(the eager `apply_day_completion` and the lazy walk in `get_progress`), the one-day read the
reminder uses (`day_complete_on`), and that a mode's launch day (`threat_check_streak_from`) no
longer changes how a day is judged.

Session headers only, no windows: the day rule reads the completed session's date.
"""

from __future__ import annotations

import asyncio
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
_READ_WAIT_S = 1.0

type Mode = type[DrillSession] | type[BlunderCheckSession] | type[ThreatCheckSession]
_ALL: tuple[Mode, ...] = (DrillSession, BlunderCheckSession, ThreatCheckSession)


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


@pytest.mark.parametrize("mode", _ALL)
async def test_one_finished_mode_credits_a_three_mode_day(test_engine, mode: Mode) -> None:
    """Eager path: one mode finished, the other two not started. The day is credited at once
    (it was not under the every-mode rule) and the next day's walk keeps it."""
    user_id = await _holder(test_engine, "three-mode-one")
    try:
        await _done(test_engine, user_id, _DAY, (mode,))
        assert await _credit(test_engine, user_id, _DAY) is True
        assert await _streak(test_engine, user_id) == (_STREAK + 1, _SHIELD + 1)
        today = await _progress_at(test_engine, user_id, _NOW)
        assert today.day_complete is True
        tomorrow = await _progress_at(test_engine, user_id, _NOW + datetime.timedelta(days=1))
        assert tomorrow.session_streak_count == _STREAK + 1
        assert tomorrow.shield_level == _SHIELD + 1
    finally:
        await _purge(test_engine, user_id)


async def test_later_finishes_do_not_credit_the_day_again(test_engine) -> None:
    """The first finish credits; the second and third mode on the same day add nothing."""
    user_id = await _holder(test_engine, "three-mode-done")
    try:
        await _done(test_engine, user_id, _DAY, (DrillSession,))
        assert await _credit(test_engine, user_id, _DAY) is True
        for mode in (BlunderCheckSession, ThreatCheckSession):
            await _done(test_engine, user_id, _DAY, (mode,))
            assert await _credit(test_engine, user_id, _DAY) is False
        assert await _streak(test_engine, user_id) == (_STREAK + 1, _SHIELD + 1)
        assert (await _progress_at(test_engine, user_id, _NOW)).day_complete is True
    finally:
        await _purge(test_engine, user_id)


async def test_a_finish_after_midnight_credits_its_day_once(test_engine) -> None:
    """Review finding (Phase 282): the day's session is finished ten minutes after its day
    ended. The walk inside the credit call judges the day (streak +1, one freeze); the credit
    itself must not add a second freeze on top."""
    user_id = await _holder(test_engine, "three-mode-midnight")
    after_midnight = datetime.datetime(2026, 12, 16, 0, 10, tzinfo=datetime.timezone.utc)
    try:
        await _done(test_engine, user_id, _DAY, (ThreatCheckSession,))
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
    read (nothing finished, one freeze used), and finishing a session for it afterwards gives a
    freeze back, no streak."""
    user_id = await _holder(test_engine, "three-mode-late")
    next_day = _NOW + datetime.timedelta(days=1)
    try:
        missed = await _progress_at(test_engine, user_id, next_day)
        assert (missed.session_streak_count, missed.shield_level) == (_STREAK, _SHIELD - 1)
        await _done(test_engine, user_id, _DAY, (ThreatCheckSession,))
        assert await _credit(test_engine, user_id, _DAY, next_day) is True
        assert await _streak(test_engine, user_id) == (_STREAK, _SHIELD)
    finally:
        await _purge(test_engine, user_id)


async def test_the_lazy_walk_counts_a_one_mode_day(test_engine) -> None:
    """No eager credit ran (as after a crash between the finish and the credit): the next day's
    progress read settles the day from the one completed session."""
    user_id = await _holder(test_engine, "three-mode-lazy")
    try:
        await _done(test_engine, user_id, _DAY, (BlunderCheckSession,))
        tomorrow = await _progress_at(test_engine, user_id, _NOW + datetime.timedelta(days=1))
        assert tomorrow.session_streak_count == _STREAK + 1
        assert tomorrow.shield_level >= _SHIELD
    finally:
        await _purge(test_engine, user_id)


@pytest.mark.parametrize(
    ("modes", "tc_size", "expected"),
    [
        (_ALL, _TC_SIZE, True),
        ((DrillSession,), _TC_SIZE, True),
        ((BlunderCheckSession,), _TC_SIZE, True),
        ((ThreatCheckSession,), _TC_SIZE, True),
        # A leftover Threat Check session finished after the mode was switched off still counts.
        ((ThreatCheckSession,), 0, True),
        ((), _TC_SIZE, False),
    ],
)
async def test_the_one_day_read_follows_the_same_rule(
    test_engine, modes: tuple[Mode, ...], tc_size: int, expected: bool
) -> None:
    """`day_complete_on` is what the reminder and the eager credit ask; the lazy walk's
    `complete_days_for` must agree with it."""
    user_id = await _holder(test_engine, "three-mode-read", tc_size=tc_size)
    try:
        await _done(test_engine, user_id, _DAY, modes)
        async with _maker(test_engine)() as session:
            complete = await train_repository.day_complete_on(session, user_id=user_id, day=_DAY)
            days = await train_repository.complete_days_for(session, user_id=user_id)
        assert complete is expected
        assert (_DAY in days) is expected
    finally:
        await _purge(test_engine, user_id)


async def test_the_launch_day_no_longer_changes_the_rule(test_engine) -> None:
    """A streak holder stamped with Threat Check's launch day: the day before it and the launch
    day itself both count with puzzles alone (under the every-mode rule the launch day needed
    all three modes)."""
    user_id = await _holder(
        test_engine,
        "three-mode-launch",
        streak_from=_DAY,
        settled_through=_YESTERDAY - datetime.timedelta(days=1),
    )
    try:
        await _done(test_engine, user_id, _YESTERDAY, (DrillSession,))
        await _done(test_engine, user_id, _DAY, (DrillSession,))
        today = await _progress_at(test_engine, user_id, _NOW)
        # Yesterday is settled (fulfilled); today counts in the week and settles tomorrow.
        assert today.session_streak_count == _STREAK + 1
        assert today.current_week_completed == 2
        assert today.day_complete is True
        tomorrow = await _progress_at(test_engine, user_id, _NOW + datetime.timedelta(days=1))
        assert tomorrow.session_streak_count == _STREAK + 2
    finally:
        await _purge(test_engine, user_id)


async def test_a_second_session_of_a_credited_day_finished_late_mints_nothing(test_engine) -> None:
    """Review finding (D-30): Monday's puzzles credit Monday; Tuesday's puzzles credit Tuesday and
    move the one-date key to Tuesday; a Blunder Check session of Monday finished on Tuesday must
    not earn Monday a second credit (a "late completion" freeze). Only a day's first finished
    session credits it."""
    user_id = await _holder(test_engine, "three-mode-late-second")
    tuesday = _DAY + datetime.timedelta(days=1)
    tuesday_morning = datetime.datetime(2026, 12, 16, 8, 0, tzinfo=datetime.timezone.utc)
    try:
        await _done(test_engine, user_id, _DAY, (DrillSession,))
        assert await _credit(test_engine, user_id, _DAY) is True
        await _done(test_engine, user_id, tuesday, (DrillSession,))
        assert await _credit(test_engine, user_id, tuesday, tuesday_morning) is True
        after_tuesday = await _streak(test_engine, user_id)
        assert after_tuesday == (_STREAK + 2, _SHIELD + 2)

        await _done(test_engine, user_id, _DAY, (BlunderCheckSession,))
        late = tuesday_morning + datetime.timedelta(minutes=10)
        assert await _credit(test_engine, user_id, _DAY, late) is False
        assert await _streak(test_engine, user_id) == after_tuesday
        # The key stays on Tuesday, so a later credit call for Tuesday is still a no-op.
        assert await _credit(test_engine, user_id, tuesday, late) is False
        assert await _streak(test_engine, user_id) == after_tuesday
    finally:
        await _purge(test_engine, user_id)


async def test_a_progress_read_during_a_late_credit_does_not_lose_the_day(
    test_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug fix (Phase 282 review): yesterday's session is finished after midnight. A progress read
    between the finish's read of the settings row and its write judged the day missed; the write
    then matched no row, and the day and its make-up freeze were both gone."""
    user_id = await _holder(
        test_engine, "late-credit-race", settled_through=_YESTERDAY - datetime.timedelta(days=1)
    )
    settle = train_repository.settle_streak_snapshot
    reads: list[asyncio.Task[train_repository.ProgressSnapshot]] = []

    async def settle_after_a_read(session, **kwargs):
        if not reads:
            reads.append(asyncio.create_task(_progress_at(test_engine, user_id, _NOW)))
            # Without the lock the read ends here; with it, it waits for this transaction.
            await asyncio.wait(reads, timeout=_READ_WAIT_S)
        return await settle(session, **kwargs)

    monkeypatch.setattr(train_repository, "settle_streak_snapshot", settle_after_a_read)
    at = datetime.datetime.combine(_YESTERDAY, datetime.time(12), datetime.timezone.utc)
    try:
        async with _maker(test_engine)() as session, session.begin():
            session.add(
                ThreatCheckSession(
                    user_id=user_id,
                    status="completed",
                    completed_at=at,
                    session_date=_YESTERDAY,
                    expires_on=_DAY,
                    window_count=1,
                )
            )
            await session.flush()
            assert await train_repository.apply_day_completion(
                session, user_id=user_id, day=_YESTERDAY, now_utc=_NOW
            )
        await reads[0]
        assert (await _streak(test_engine, user_id))[0] == _STREAK + 1
    finally:
        await asyncio.gather(*reads, return_exceptions=True)
        await _purge(test_engine, user_id)
