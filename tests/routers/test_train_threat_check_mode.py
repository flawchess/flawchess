"""Threat Check in the Train settings, progress read model and streak (Phase 282).

D-16 (AC-5): the size is 0 to 18 in steps of 3, default 3; the API and the table refuse all
three modes at 0. D-19 (AC-6): the day is complete when every mode with a size above 0 is done,
on the eager path (a finish) and on the lazy one (the progress read), and the mode's row and the
badge count come from the same read model. The launch notice is stamped by the migration,
dismissed by the user, by a size change, by a first session, and gone after 14 days.
"""

from __future__ import annotations

import datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.train_settings import TrainSettings
from app.services.train_scheduler import (
    ALL_MODES_OFF_MESSAGE,
    DEFAULT_THREAT_CHECK_PER_SESSION,
    THREAT_CHECK_NOTICE_DAYS,
    THREAT_CHECK_PER_SESSION_MAX,
    THREAT_CHECK_PER_SESSION_STEP,
)
from tests.threat_check_api import (
    BASE,
    Q_NONE,
    T0,
    Clock,
    Ctx,
    Scheduled,
    api_client,
    begin,
    open_session,
    play_window,
    read_train_settings,
    set_train_settings,
)
from tests.threat_check_seed import SeedQuestion

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("scheduled")]

_SETTINGS = "/api/train/settings"
_PROGRESS = "/api/train/progress"
_DISMISS = "/api/train/threat-check-notice/dismiss"
_ONE_DAY_S = 24 * 60 * 60
_TODAY = T0.date()
_YESTERDAY = _TODAY - datetime.timedelta(days=1)
_STREAK = 3
_SHIELD = 2
_PUZZLES = 6
_BLUNDER_CHECK = 6


def _body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "timezone": "UTC",
        "weekday_mask": 127,
        "puzzles_per_session": _PUZZLES,
        "reminder_enabled": False,
        "reminder_hour": 18,
        "reminder_intent_at": None,
    }
    body.update(overrides)
    return body


def _specs(windows: int) -> list[tuple[list[int], list[SeedQuestion]]]:
    return [([20 + 2 * i], [Q_NONE]) for i in range(windows)]


async def _holder(ctx: Ctx, user_id: int, **values: Any) -> None:
    """A streak holder in UTC, every day scheduled, settled and eligible through yesterday, on a
    Threat Check size of 3 (pinned, not the default, so the 3-window sessions below fill it)."""
    base: dict[str, Any] = {
        "timezone": "UTC",
        "threat_check_per_session": 3,
        "weekday_mask": 127,
        "streak_count": _STREAK,
        "shield_level": _SHIELD,
        "streak_settled_through": _YESTERDAY,
        "pool_eligible_since": _YESTERDAY,
    }
    base.update(values)
    await set_train_settings(ctx.test_engine, user_id, **base)


async def _progress(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get(_PROGRESS)
    assert response.status_code == 200, response.text
    return response.json()


async def _play_and_finish(client: httpx.AsyncClient, session_id: int, windows: int) -> None:
    for position in range(windows):
        await play_window(client, session_id, position)
    assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200


# ---------------------------------------------------------------------------
# D-16: the size setting (AC-5)
# ---------------------------------------------------------------------------


async def test_the_default_size_is_six(ctx: Ctx, clock: Clock) -> None:
    _, token = await ctx.user("tc-set-default")
    async with api_client(token) as client:
        settings = (await client.get(_SETTINGS)).json()
    assert settings["threat_check_per_session"] == DEFAULT_THREAT_CHECK_PER_SESSION == 6


@pytest.mark.parametrize(
    ("size", "status"),
    [
        (0, 200),
        (3, 200),
        (9, 200),
        (THREAT_CHECK_PER_SESSION_MAX, 200),
        # Off the step, above the cap, below zero.
        (1, 422),
        (4, 422),
        (THREAT_CHECK_PER_SESSION_MAX + THREAT_CHECK_PER_SESSION_STEP, 422),
        (-3, 422),
    ],
)
async def test_the_size_is_zero_to_eighteen_in_steps_of_three(
    ctx: Ctx, clock: Clock, size: int, status: int
) -> None:
    user_id, token = await ctx.user("tc-set-range")
    await set_train_settings(ctx.test_engine, user_id)
    async with api_client(token) as client:
        response = await client.put(_SETTINGS, json=_body(threat_check_per_session=size))
    assert response.status_code == status, response.text
    stored = (await read_train_settings(ctx.test_engine, user_id)).threat_check_per_session
    if status == 200:
        assert response.json()["threat_check_per_session"] == size == stored
    else:
        assert stored == DEFAULT_THREAT_CHECK_PER_SESSION


async def test_an_omitted_size_keeps_the_stored_one(ctx: Ctx, clock: Clock) -> None:
    """An installed PWA from before the release sends no Threat Check size."""
    user_id, token = await ctx.user("tc-set-omitted")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=9)
    async with api_client(token) as client:
        response = await client.put(_SETTINGS, json=_body(puzzles_per_session=8))
    assert response.status_code == 200, response.text
    assert response.json()["threat_check_per_session"] == 9
    assert (await read_train_settings(ctx.test_engine, user_id)).threat_check_per_session == 9


@pytest.mark.parametrize(
    "body",
    [
        # All three sent as 0.
        {"puzzles_per_session": 0, "blunder_check_per_session": 0, "threat_check_per_session": 0},
        # Two sent as 0, the third omitted and stored as 0.
        {"puzzles_per_session": 0, "blunder_check_per_session": 0},
        {"puzzles_per_session": 0, "threat_check_per_session": 0},
    ],
)
async def test_all_three_modes_off_is_refused(ctx: Ctx, clock: Clock, body: dict[str, int]) -> None:
    user_id, token = await ctx.user("tc-set-all-off")
    # Stored: puzzles on, the mode the body omits off.
    stored = {
        "blunder_check_per_session": 0 if "blunder_check_per_session" not in body else 6,
        "threat_check_per_session": 0 if "threat_check_per_session" not in body else 3,
    }
    await set_train_settings(ctx.test_engine, user_id, **stored)
    async with api_client(token) as client:
        response = await client.put(_SETTINGS, json=_body(**body))
    assert response.status_code == 422, response.text
    assert ALL_MODES_OFF_MESSAGE in response.text
    row = await read_train_settings(ctx.test_engine, user_id)
    assert row.puzzles_per_session == _PUZZLES
    assert row.blunder_check_per_session == stored["blunder_check_per_session"]
    assert row.threat_check_per_session == stored["threat_check_per_session"]


async def test_one_mode_on_is_enough(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-set-only")
    async with api_client(token) as client:
        response = await client.put(
            _SETTINGS,
            json=_body(
                puzzles_per_session=0, blunder_check_per_session=0, threat_check_per_session=3
            ),
        )
    assert response.status_code == 200, response.text
    row = await read_train_settings(ctx.test_engine, user_id)
    assert (row.puzzles_per_session, row.blunder_check_per_session) == (0, 0)
    assert row.threat_check_per_session == 3


@pytest.mark.parametrize(
    "values",
    [
        {"puzzles_per_session": 0, "blunder_check_per_session": 0, "threat_check_per_session": 0},
        {"threat_check_per_session": THREAT_CHECK_PER_SESSION_MAX + 1},
        {"threat_check_per_session": -1},
    ],
)
async def test_the_table_refuses_bad_sizes(ctx: Ctx, values: dict[str, int]) -> None:
    user_id, _ = await ctx.user("tc-set-table")
    await set_train_settings(ctx.test_engine, user_id)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    with pytest.raises(IntegrityError):
        async with maker() as session, session.begin():
            await session.execute(
                update(TrainSettings).where(TrainSettings.user_id == user_id).values(**values)
            )


# ---------------------------------------------------------------------------
# D-19: the mode's row and the badge count
# ---------------------------------------------------------------------------


async def test_the_mode_row_walks_from_pending_to_done(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-row")
    await _holder(ctx, user_id, blunder_check_per_session=0)
    async with api_client(token) as client:
        fresh = await _progress(client)
        session_id = await open_session(ctx, user_id, _specs(3))
        untouched = await _progress(client)
        await begin(client, session_id, 0)
        shown = await _progress(client)
        await _play_first(client, session_id)
        one_done = await _progress(client)
        for position in (1, 2):
            await play_window(client, session_id, position)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200
        done = await _progress(client)
    row = fresh["modes"]["threat_check"]
    assert row == {
        "size": 3,
        "state": "pending",
        "remaining": 3,
        "pending": 3,
        "first_session_done": False,
        "points_today": 0,
    }
    assert untouched["modes"]["threat_check"]["state"] == "pending"
    assert shown["modes"]["threat_check"]["state"] == "in_progress"
    assert shown["modes"]["threat_check"]["remaining"] == 3
    assert one_done["modes"]["threat_check"]["remaining"] == 2
    assert one_done["modes"]["threat_check"]["pending"] == 2
    assert done["modes"]["threat_check"] == {
        "size": 3,
        "state": "done",
        "remaining": 0,
        "pending": 0,
        "first_session_done": True,
        "points_today": 3,
    }


async def _play_first(client: httpx.AsyncClient, session_id: int) -> None:
    """Answer the question that `begin` already put on the clock in window 0."""
    played = await client.post(
        f"{BASE}/{session_id}/windows/0/answers",
        json={"question_idx": 1, "kind": "no_threat", "arrow_uci": None, "client_elapsed_ms": 900},
    )
    assert played.status_code == 200, played.text


async def test_the_badge_count_sums_the_three_modes(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-badge")
    await _holder(ctx, user_id, threat_check_per_session=9)
    async with api_client(token) as client:
        progress = await _progress(client)
        modes = progress["modes"]
        assert modes["threat_check"]["pending"] == 9
        assert progress["pending_count"] == (
            modes["puzzles"]["pending"] + modes["blunder_check"]["pending"] + 9
        )
        with_tc = progress["pending_count"]
        await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=0)
        off = await _progress(client)
    assert off["modes"]["threat_check"] == {
        "size": 0,
        "state": "off",
        "remaining": 0,
        "pending": 0,
        "first_session_done": False,
        "points_today": 0,
    }
    assert off["pending_count"] == with_tc - 9


async def test_an_unscheduled_day_adds_nothing_to_the_badge(ctx: Ctx, clock: Clock) -> None:
    """T0 is a Friday; with Fridays off the pending mode counts nothing until a session opens."""
    no_friday = 127 & ~(1 << _TODAY.weekday())
    user_id, token = await ctx.user("tc-badge-offday")
    await _holder(ctx, user_id, weekday_mask=no_friday)
    async with api_client(token) as client:
        idle = await _progress(client)
        session_id = await open_session(ctx, user_id, _specs(3))
        await begin(client, session_id, 0)
        playing = await _progress(client)
    assert idle["modes"]["threat_check"]["pending"] == 0
    assert idle["modes"]["threat_check"]["remaining"] == 3
    assert playing["modes"]["threat_check"]["pending"] == 3


async def test_yesterdays_open_session_reads_as_absent(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-row-stale")
    await _holder(ctx, user_id)
    session_id = await open_session(ctx, user_id, _specs(3))
    async with api_client(token) as client:
        await begin(client, session_id, 0)
        clock.advance(_ONE_DAY_S)
        row = (await _progress(client))["modes"]["threat_check"]
    assert (row["state"], row["remaining"], row["pending"]) == ("pending", 3, 3)


# ---------------------------------------------------------------------------
# D-19: the streak (AC-6), eager path
# ---------------------------------------------------------------------------


async def test_finishing_the_only_required_mode_credits_the_day_once(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-streak-only")
    await _holder(ctx, user_id, puzzles_per_session=0, blunder_check_per_session=0)
    session_id = await open_session(ctx, user_id, _specs(3))
    async with api_client(token) as client:
        before = await _progress(client)
        await _play_and_finish(client, session_id, 3)
        after = await _progress(client)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200
        again = await _progress(client)
    assert (before["session_streak_count"], before["day_complete"]) == (_STREAK, False)
    assert (after["session_streak_count"], after["day_complete"]) == (_STREAK + 1, True)
    assert again["session_streak_count"] == _STREAK + 1
    assert again["shield_level"] == after["shield_level"]


async def test_finishing_threat_check_alone_credits_a_three_mode_day(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """282 D-30: Threat Check finished, puzzles and blunder check not started. One finished mode
    completes the day, so the streak ticks at once (under the every-mode rule it did not)."""
    user_id, token = await ctx.user("tc-streak-owed")
    await _holder(ctx, user_id)
    session_id = await open_session(ctx, user_id, _specs(3))
    async with api_client(token) as client:
        await _play_and_finish(client, session_id, 3)
        after = await _progress(client)
    assert (after["session_streak_count"], after["day_complete"]) == (_STREAK + 1, True)
    assert after["modes"]["threat_check"]["state"] == "done"
    # The other two modes still count toward the (now grey) nav badge.
    assert after["modes"]["puzzles"]["state"] != "done"
    assert after["pending_count"] > 0
    row = await read_train_settings(ctx.test_engine, user_id)
    assert row.streak_count == _STREAK + 1 and row.shield_level == _SHIELD + 1


async def test_switching_the_other_modes_off_does_not_credit_again(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Threat Check done (credited at the finish, 282 D-30), then the other two go to 0: the
    settings PUT's eager credit is idempotent and the streak ticks once."""
    user_id, token = await ctx.user("tc-streak-settings")
    await _holder(ctx, user_id)
    session_id = await open_session(ctx, user_id, _specs(3))
    async with api_client(token) as client:
        await _play_and_finish(client, session_id, 3)
        response = await client.put(
            _SETTINGS, json=_body(puzzles_per_session=0, blunder_check_per_session=0)
        )
        assert response.status_code == 200, response.text
        after = await _progress(client)
    assert (after["session_streak_count"], after["day_complete"]) == (_STREAK + 1, True)


async def test_a_resize_that_completes_the_session_credits_the_day(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-streak-resize")
    await _holder(
        ctx,
        user_id,
        puzzles_per_session=0,
        blunder_check_per_session=0,
        threat_check_per_session=6,
    )
    session_id = await open_session(ctx, user_id, _specs(6))
    async with api_client(token) as client:
        for position in range(3):
            await play_window(client, session_id, position)
        response = await client.put(
            _SETTINGS,
            json=_body(
                puzzles_per_session=0, blunder_check_per_session=0, threat_check_per_session=3
            ),
        )
        assert response.status_code == 200, response.text
        after = await _progress(client)
    assert (after["session_streak_count"], after["day_complete"]) == (_STREAK + 1, True)
    assert after["modes"]["threat_check"]["state"] == "done"


# ---------------------------------------------------------------------------
# D-19: the launch notice
# ---------------------------------------------------------------------------


async def test_the_notice_shows_for_a_stamped_row_until_it_is_dismissed(
    ctx: Ctx, clock: Clock
) -> None:
    user_id, token = await ctx.user("tc-notice")
    await _holder(ctx, user_id, threat_check_notice_from=T0)
    async with api_client(token) as client:
        assert (await _progress(client))["threat_check_notice"] is True
        assert (await client.post(_DISMISS)).status_code == 204
        assert (await _progress(client))["threat_check_notice"] is False
        # Dismissing twice is harmless.
        assert (await client.post(_DISMISS)).status_code == 204
    assert (await read_train_settings(ctx.test_engine, user_id)).threat_check_notice_from is None


async def test_a_new_account_never_sees_the_notice(ctx: Ctx, clock: Clock) -> None:
    _, token = await ctx.user("tc-notice-new")
    async with api_client(token) as client:
        assert (await _progress(client))["threat_check_notice"] is False


async def test_the_notice_ends_after_fourteen_days(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-notice-days")
    await _holder(ctx, user_id, threat_check_notice_from=T0)
    async with api_client(token) as client:
        clock.advance(THREAT_CHECK_NOTICE_DAYS * _ONE_DAY_S - 60)
        assert (await _progress(client))["threat_check_notice"] is True
        clock.advance(60)
        assert (await _progress(client))["threat_check_notice"] is False


async def test_a_size_change_clears_the_notice(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-notice-size")
    await _holder(ctx, user_id, threat_check_notice_from=T0)
    async with api_client(token) as client:
        # The same size (or none) keeps it: only a change is the user's own decision.
        assert (await client.put(_SETTINGS, json=_body())).status_code == 200
        assert (
            await client.put(_SETTINGS, json=_body(threat_check_per_session=3))
        ).status_code == 200
        assert (await _progress(client))["threat_check_notice"] is True
        assert (
            await client.put(_SETTINGS, json=_body(threat_check_per_session=6))
        ).status_code == 200
        assert (await _progress(client))["threat_check_notice"] is False
    assert (await read_train_settings(ctx.test_engine, user_id)).threat_check_notice_from is None


async def test_a_first_session_ends_the_notice(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-notice-played")
    await _holder(ctx, user_id, threat_check_notice_from=T0)
    session_id = await open_session(ctx, user_id, _specs(3))
    async with api_client(token) as client:
        clock.advance(60)
        await _play_and_finish(client, session_id, 3)
        assert (await _progress(client))["threat_check_notice"] is False
