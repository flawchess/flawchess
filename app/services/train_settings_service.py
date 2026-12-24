"""Orchestration of PUT /train/settings (Phase 251 D-04..D-06, Phase 282 D-16).

Every session size is editable at any time and the change acts on today's open session and
today's streak within the same request. The sequence is fixed:

1. lock the sessions of the three modes, before the settings row is locked (a finish's order);
2. read the stored row and resolve the optional fields against it (absent keeps the stored value);
3. refuse resolved sizes that would switch every mode off (D-05, 282 D-02, mapped to 422 by the
   router);
4. `upsert_settings` (settle-before-mutate against the OLD schedule, unchanged);
5. resize today's open blunder-check session when its size changed (D-06), and today's open
   Threat Check session when its size changed (282 D-16); a Sparring goal lowered to the games
   already played completes today (288 D7);
6. close today's open puzzle session when puzzles were switched off;
7. when the weekday mask changed, settle the days before today under the OLD mask, days off
   included, so the new one never judges them (SEED-261216-s5b). After step 5, whose sessions
   can belong to one of these days;
8. credit the days of the sessions that step 5 completed, earliest first, as a finish would: under
   the any-mode rule (282 D-30) that is the only way a PUT can newly complete a day. Crediting on
   every PUT let a PUT re-credit a day after `streak_credited_on` had moved to another day.

All steps are sequential awaits on the one `AsyncSession` (CLAUDE.md: never `asyncio.gather`)
inside the caller's single transaction.
"""

from __future__ import annotations

import datetime
from collections import Counter
from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import (
    blunder_check_repository,
    threat_check_repository,
    train_repository,
)
from app.repositories.train_repository import TrainSettingsRow
from app.services import blunder_check_service, sparring_service, threat_check_service
from app.services.train_scheduler import (
    ALL_MODES_OFF_MESSAGE,
    BlunderCheckLevel,
    local_today,
)


class TrainSettingsInvalidError(Exception):
    """The resolved settings would switch every mode off (D-05, 282 D-02, mapped to 422).

    Expected user input, not a bug, so it is never sent to Sentry. The message is a constant;
    the sizes are not embedded (CLAUDE.md: variable data fragments Sentry grouping).
    """

    def __init__(self) -> None:
        super().__init__(ALL_MODES_OFF_MESSAGE)


async def _lock_sessions(session: AsyncSession, *, user_id: int) -> None:
    """Take every lock on the user's sessions before the save locks the settings row.

    Bug fix (282 D-35 review): the save locked the settings row first and the sessions as it
    resized or closed them. A finish of any mode takes them the other way round (its session, or
    the trainer lock for Threat Check, then the settings row for the day credit), so a save and a
    finish at the same moment ended in a deadlock and one of the two requests failed.
    """
    await threat_check_repository.lock_trainer(session, user_id=user_id)
    await train_repository.lock_open_session(session, user_id=user_id)
    await blunder_check_repository.lock_open_session(session, user_id=user_id)


async def _credit_completed(
    session: AsyncSession,
    *,
    user_id: int,
    completed_days: list[datetime.date],
    walked_from: TrainSettingsRow,
    now_utc: datetime.datetime,
) -> None:
    """Credit the days of the sessions that this save's resizes completed (one entry each).

    Bug fix (282 D-35 review): the credit ran once, for today. A session of an earlier day left its
    own day without the credit, and two sessions of one day credited nothing, because
    `apply_day_completion` took the day for one that was finished before.

    Runs after every resize and in date order: the credit first judges the days that are over, under
    the new schedule, so a day this save completes must be completed by then and come first.
    That walk, or the settlement of a changed schedule before it, can cover several of the days,
    so each credit is told where they started (`walked_from`, with the schedule of those days).
    """
    for day, count in sorted(Counter(completed_days).items()):
        await train_repository.apply_day_completion(
            session,
            user_id=user_id,
            day=day,
            now_utc=now_utc,
            just_completed=count,
            walked_from=walked_from,
        )


async def apply_settings_update(
    session: AsyncSession,
    *,
    user_id: int,
    timezone: str,
    weekday_mask: int,
    puzzles_per_session: int,
    blunder_check_per_session: int | None,
    blunder_check_level: BlunderCheckLevel | None,
    reminder_enabled: bool,
    reminder_hour: int,
    reminder_intent_at: datetime.datetime | None,
    now_utc: datetime.datetime,
    threat_check_per_session: int | None = None,
    sparring_games_per_day: int | None = None,
) -> TrainSettingsRow:
    """Persist a settings PUT and act on today's sessions and streak (D-04, D-06).

    `blunder_check_per_session` / `blunder_check_level` / `threat_check_per_session` /
    `sparring_games_per_day` of None keep the stored value (the PUT contract: installed pre-release PWAs omit them). Raises
    `TrainSettingsInvalidError` when the resolved sizes are all 0, before anything is written.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        timezone: A validated IANA timezone string.
        weekday_mask: 7-bit scheduled-day mask, 0-127.
        puzzles_per_session: Puzzle session size, 0-50 (0 = off).
        blunder_check_per_session: Blunder-check session size, 0-30 (0 = off), or None to keep.
        blunder_check_level: Stored blunder-check level, or None to keep.
        reminder_enabled: Whether Train reminders are on.
        reminder_hour: The local hour reminders fire at.
        reminder_intent_at: The install-intent instant, or None to clear it.
        now_utc: The current UTC instant (from the `dev_now_utc` dependency).
        threat_check_per_session: Threat Check session size, 0-18 in steps of 3 (0 = off), or
            None to keep.
        sparring_games_per_day: Sparring games a day, 0-3 (0 = off), or None to keep.
    """
    await _lock_sessions(session, user_id=user_id)
    old_row = await train_repository.get_or_create_settings(session, user_id=user_id)
    resolved_bc_size = (
        old_row.blunder_check_per_session
        if blunder_check_per_session is None
        else blunder_check_per_session
    )
    resolved_tc_size = (
        old_row.threat_check_per_session
        if threat_check_per_session is None
        else threat_check_per_session
    )
    resolved_sparring = (
        old_row.sparring_games_per_day if sparring_games_per_day is None else sparring_games_per_day
    )
    sizes = (puzzles_per_session, resolved_bc_size, resolved_tc_size, resolved_sparring)
    if not any(sizes):
        raise TrainSettingsInvalidError
    # Before the resizes: a day that this save completes gets its credit in the last step.
    today_counted = await train_repository.day_complete_on(
        session, user_id=user_id, day=local_today(old_row.timezone, now_utc)
    )

    stored_row = await train_repository.upsert_settings(
        session,
        user_id=user_id,
        timezone=timezone,
        weekday_mask=weekday_mask,
        puzzles_per_session=puzzles_per_session,
        blunder_check_per_session=resolved_bc_size,
        blunder_check_level=blunder_check_level,
        threat_check_per_session=resolved_tc_size,
        sparring_games_per_day=resolved_sparring,
        reminder_enabled=reminder_enabled,
        reminder_hour=reminder_hour,
        reminder_intent_at=reminder_intent_at,
        now_utc=now_utc,
    )
    completed_days: list[datetime.date] = []
    if resolved_tc_size != old_row.threat_check_per_session:
        # Phase 282 D-16: the open Threat Check session follows the new size now, by the same
        # rules.
        completed_day = await threat_check_service.resize_for_settings(
            session, user_id=user_id, new_size=resolved_tc_size, now_utc=now_utc
        )
        if completed_day is not None:
            completed_days.append(completed_day)
    if resolved_bc_size != old_row.blunder_check_per_session:
        # D-06: the open blunder-check session follows the new size now, not from the next
        # scheduled day.
        completed_day = await blunder_check_service.resize_for_settings(
            session, user_id=user_id, new_size=resolved_bc_size, now_utc=now_utc
        )
        if completed_day is not None:
            completed_days.append(completed_day)
    if resolved_sparring != old_row.sparring_games_per_day:
        # Phase 288 D7: a goal lowered to what is played already completes today.
        completed_day = await sparring_service.resize_for_settings(
            session,
            user_id=user_id,
            new_size=resolved_sparring,
            today=local_today(stored_row.timezone, now_utc),
        )
        if completed_day is not None:
            completed_days.append(completed_day)
    if puzzles_per_session == 0 and old_row.puzzles_per_session != 0:
        # Puzzles switched off: the open puzzle session no longer counts (D-04, D-06 twin).
        await train_repository.expire_open_session(session, user_id=user_id)
    if weekday_mask != old_row.weekday_mask:
        await train_repository.settle_for_new_schedule(
            session,
            user_id=user_id,
            old_row=old_row,
            settings_row=stored_row,
            today_counted=today_counted,
            now_utc=now_utc,
        )
    await _credit_completed(
        session,
        user_id=user_id,
        completed_days=completed_days,
        walked_from=replace(stored_row, weekday_mask=old_row.weekday_mask),
        now_utc=now_utc,
    )
    # The day credit moves streak and shield columns, so return the row as persisted.
    refreshed = await train_repository.get_settings(session, user_id=user_id)
    assert refreshed is not None  # upsert_settings above guarantees the row exists.
    return refreshed
