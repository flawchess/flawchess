"""Orchestration of PUT /train/settings (Phase 251 D-04..D-06, Phase 282 D-16).

Every session size is editable at any time and the change acts on today's open session and
today's streak within the same request. The sequence is fixed:

1. read the stored row and resolve the optional fields against it (absent keeps the stored value);
2. refuse resolved sizes that would switch every mode off (D-05, 282 D-02, mapped to 422 by the
   router);
3. `upsert_settings` (settle-before-mutate against the OLD schedule, unchanged);
4. resize today's open blunder-check session when its size changed (D-06), and today's open
   Threat Check session when its size changed (282 D-16);
5. close today's open puzzle session when puzzles were switched off;
6. `apply_day_completion` for today, last, only when a resize in step 4 completed a session: under
   the any-mode rule (282 D-30) that is the only way a PUT can newly complete a day. Calling it on
   every PUT let a PUT re-credit a day after `streak_credited_on` had moved to another day.

All steps are sequential awaits on the one `AsyncSession` (CLAUDE.md: never `asyncio.gather`)
inside the caller's single transaction.
"""

from __future__ import annotations

import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import train_repository
from app.repositories.train_repository import TrainSettingsRow
from app.services import blunder_check_service, threat_check_service
from app.services.train_scheduler import ALL_MODES_OFF_MESSAGE, BlunderCheckLevel, local_today


class TrainSettingsInvalidError(Exception):
    """The resolved settings would switch every mode off (D-05, 282 D-02, mapped to 422).

    Expected user input, not a bug, so it is never sent to Sentry. The message is a constant;
    the sizes are not embedded (CLAUDE.md: variable data fragments Sentry grouping).
    """

    def __init__(self) -> None:
        super().__init__(ALL_MODES_OFF_MESSAGE)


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
) -> TrainSettingsRow:
    """Persist a settings PUT and act on today's sessions and streak (D-04, D-06).

    `blunder_check_per_session` / `blunder_check_level` / `threat_check_per_session` of None keep
    the stored value (the PUT contract: installed pre-release PWAs omit them). Raises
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
    """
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
    if puzzles_per_session == 0 and resolved_bc_size == 0 and resolved_tc_size == 0:
        raise TrainSettingsInvalidError

    new_row = await train_repository.upsert_settings(
        session,
        user_id=user_id,
        timezone=timezone,
        weekday_mask=weekday_mask,
        puzzles_per_session=puzzles_per_session,
        blunder_check_per_session=resolved_bc_size,
        blunder_check_level=blunder_check_level,
        threat_check_per_session=resolved_tc_size,
        reminder_enabled=reminder_enabled,
        reminder_hour=reminder_hour,
        reminder_intent_at=reminder_intent_at,
        now_utc=now_utc,
    )
    resize_completed = False
    if resolved_tc_size != old_row.threat_check_per_session:
        # Phase 282 D-16: the open Threat Check session follows the new size now, by the same
        # rules. A resize that completes the session is credited by the call below.
        resize_completed |= await threat_check_service.resize_for_settings(
            session, user_id=user_id, new_size=resolved_tc_size, now_utc=now_utc
        )
    if resolved_bc_size != old_row.blunder_check_per_session:
        # D-06: the open blunder-check session follows the new size now, not from the next
        # scheduled day. A resize that completes the session is credited by the call below.
        resize_completed |= await blunder_check_service.resize_for_settings(
            session, user_id=user_id, new_size=resolved_bc_size, now_utc=now_utc
        )
    if puzzles_per_session == 0 and old_row.puzzles_per_session != 0:
        # Puzzles switched off: the open puzzle session no longer counts (D-04, D-06 twin).
        await train_repository.expire_open_session(session, user_id=user_id)
    if resize_completed:
        # Bug fix (Phase 282 D-30 review): this ran on every PUT. Once a late session of an
        # earlier day had moved `streak_credited_on` off today, any PUT re-credited today (+1
        # freeze each time). Under the any-mode rule only a resize that completes a session can
        # newly complete the day. "Today" is resolved with the NEW timezone: the user is acting
        # on the day they now live in.
        today = local_today(new_row.timezone, now_utc)
        await train_repository.apply_day_completion(
            session, user_id=user_id, day=today, now_utc=now_utc
        )
    # The day credit moves streak and shield columns, so return the row as persisted.
    refreshed = await train_repository.get_settings(session, user_id=user_id)
    assert refreshed is not None  # upsert_settings above guarantees the row exists.
    return refreshed
