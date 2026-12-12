"""Threat Check as a Train mode: stored size, session day and expiry, resize (Phase 282).

D-15: one session per session day; an unfinished session of a day that has passed is closed, its
never-started windows are served again later and its started ones are not (AC-7).
D-16: the session takes the trainer's stored size (0 to 18 in steps of 3) and follows a size
change by the resize rules of 251 D-06 (AC-5).

No engine runs: windows come from the seed game, and the slot plan is pinned to own windows so
that no pool row of another test can join a session.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.threat_check import ThreatCheckSession, ThreatCheckSessionWindow
from app.repositories import threat_check_repository as repo
from app.services import threat_check_prep as prep
from app.services import threat_check_service
from app.services.threat_check_windows import SlotPlan
from tests.threat_check_api import (
    BASE,
    Q_NONE,
    T0,
    Clock,
    Ctx,
    Scheduled,
    api_client,
    begin,
    count,
    open_session,
    play_window,
    session_header,
    session_slots,
    set_train_settings,
    stock_windows,
)
from tests.threat_check_seed import SeedQuestion

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("own_plan")]

_SETTINGS = "/api/train/settings"
_ONE_DAY_S = 24 * 60 * 60
_MODE_OFF = "Threat Check is switched off"
_SESSION_CLOSED = "Session is not open"


@pytest.fixture
def own_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every slot asks for an own anchored window, at open, at a top-up and in the preparation."""

    def plan(rng: object, size: int) -> list[SlotPlan]:
        return [SlotPlan("own", "anchored")] * size

    monkeypatch.setattr(threat_check_service, "draw_slot_plan", plan)
    monkeypatch.setattr(prep, "draw_slot_plan", plan)


def _specs(windows: int) -> list[tuple[list[int], list[SeedQuestion]]]:
    return [([20 + 2 * i], [Q_NONE]) for i in range(windows)]


async def _put_size(client: httpx.AsyncClient, size: int, **more: Any) -> httpx.Response:
    body: dict[str, Any] = {
        "timezone": "UTC",
        "weekday_mask": 127,
        "puzzles_per_session": 6,
        "reminder_enabled": False,
        "reminder_hour": 18,
        "reminder_intent_at": None,
        "threat_check_per_session": size,
    }
    body.update(more)
    return await client.put(_SETTINGS, json=body)


async def _served_window_ids(ctx: Ctx, user_id: int) -> set[int]:
    return {
        window_id
        for session_id in await _session_ids(ctx, user_id)
        for _, window_id in await session_slots(ctx, session_id)
    }


async def _session_ids(ctx: Ctx, user_id: int) -> list[int]:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        stmt = select(ThreatCheckSession.id).where(ThreatCheckSession.user_id == user_id)
        return list((await session.execute(stmt)).scalars().all())


# ---------------------------------------------------------------------------
# D-16: the stored size
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("size", [3, 6, 18])
async def test_a_session_opens_with_the_stored_size(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, size: int
) -> None:
    user_id, token = await ctx.user("tc-size")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=size)
    await stock_windows(ctx, user_id, size + 2)
    async with api_client(token) as client:
        started = await client.post(BASE)
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["window_count"] == size and len(body["windows"]) == size
    assert body["completed"] is False


async def test_a_new_trainer_gets_three_windows(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """The default size (no settings row before the first Start) is 3."""
    user_id, token = await ctx.user("tc-default-size")
    await stock_windows(ctx, user_id, 5)
    async with api_client(token) as client:
        body = (await client.post(BASE)).json()
    assert body["window_count"] == 3


async def test_start_is_refused_while_the_mode_is_off(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-off")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=0)
    await stock_windows(ctx, user_id, 3)
    async with api_client(token) as client:
        started = await client.post(BASE)
    assert started.status_code == 409 and started.json()["detail"] == _MODE_OFF
    assert (
        await count(ctx.test_engine, ThreatCheckSession, ThreatCheckSession.user_id == user_id) == 0
    )
    # Nothing is prepared for a mode that is off.
    assert scheduled.preparations == []
    assert await prep.prepare_next_session(user_id) is None


async def _prepared(ctx: Ctx, user_id: int, window_ids: list[int]) -> int:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        by_id = {w.window_id: w for w in await repo.own_prepared_windows(session, user_id=user_id)}
        header = await repo.insert_session(
            session,
            user_id=user_id,
            status="prepared",
            windows=[(by_id[wid], True) for wid in window_ids],
            now_utc=None,
        )
        return header.id


async def test_a_longer_prepared_session_is_cut_to_the_size_as_it_opens(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Prepared at 6, the trainer since chose 3: the first three windows are served, the other
    three are back in the stock (served to nobody)."""
    user_id, token = await ctx.user("tc-fit-cut")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    window_ids = await stock_windows(ctx, user_id, 6)
    session_id = await _prepared(ctx, user_id, window_ids)
    async with api_client(token) as client:
        body = (await client.post(BASE)).json()
    assert body["session_id"] == session_id and body["window_count"] == 3
    assert await session_slots(ctx, session_id) == list(enumerate(window_ids[:3]))
    assert await _served_window_ids(ctx, user_id) == set(window_ids[:3])
    header = await session_header(ctx, session_id)
    assert header.status == "open" and header.session_date == T0.date()


async def test_a_shorter_prepared_session_is_topped_up_as_it_opens(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-fit-top")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    window_ids = await stock_windows(ctx, user_id, 5)
    session_id = await _prepared(ctx, user_id, window_ids[:3])
    async with api_client(token) as client:
        body = (await client.post(BASE)).json()
    # Two more windows in the stock, so the session reaches 5 of the 6 (as far as they reach).
    assert body["session_id"] == session_id and body["window_count"] == 5
    slots = await session_slots(ctx, session_id)
    assert [position for position, _ in slots] == [0, 1, 2, 3, 4]
    assert {window_id for _, window_id in slots} == set(window_ids)


# ---------------------------------------------------------------------------
# D-15: one session per session day, expiry (AC-7)
# ---------------------------------------------------------------------------


async def test_a_second_start_on_the_day_shows_the_finished_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-one-a-day")
    session_id = await open_session(ctx, user_id, _specs(1))
    await stock_windows(ctx, user_id, 3)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200
        again = (await client.post(BASE)).json()
        assert again["session_id"] == session_id
        assert again["completed"] is True and again["current_position"] is None
        # The finished session is not "open": a reload lands on the mode card, not in a window.
        assert (await client.get(f"{BASE}/open")).json() is None
        clock.advance(_ONE_DAY_S)
        tomorrow = (await client.post(BASE)).json()
    assert tomorrow["session_id"] != session_id and tomorrow["completed"] is False
    assert tomorrow["window_count"] == 3
    header = await session_header(ctx, tomorrow["session_id"])
    assert header.session_date == clock.now.date()


async def test_an_unfinished_session_expires_and_only_unseen_windows_come_back(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """AC-7: window 0 played, window 1 shown and left, window 2 never opened. The next day the
    session is closed; window 2 is served again, windows 0 and 1 never are."""
    user_id, token = await ctx.user("tc-expiry")
    session_id = await open_session(ctx, user_id, _specs(3))
    played, shown, unseen = (window_id for _, window_id in await session_slots(ctx, session_id))
    fresh = await stock_windows(ctx, user_id, 2)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        await begin(client, session_id, 1)
        clock.advance(_ONE_DAY_S)
        # A read never writes: the session of yesterday is simply not current any more.
        assert (await client.get(f"{BASE}/open")).json() is None
        assert (await session_header(ctx, session_id)).status == "open"
        started = (await client.post(BASE)).json()
        # The closed session takes no further play.
        late = await client.post(f"{BASE}/{session_id}/windows/2/start")
        late_begin = await client.post(f"{BASE}/{session_id}/windows/1/begin")
    assert (await session_header(ctx, session_id)).status == "expired"
    assert await session_slots(ctx, session_id) == [(0, played), (1, shown)]
    assert started["session_id"] != session_id and started["window_count"] == 3
    new_windows = {wid for _, wid in await session_slots(ctx, started["session_id"])}
    assert new_windows == {unseen, *fresh}
    assert late.status_code == 404
    assert late_begin.status_code == 409 and late_begin.json()["detail"] == _SESSION_CLOSED
    # An expired session credits no day and is never shown as today's result.
    assert started["completed"] is False


async def test_a_sparse_schedule_keeps_the_session_until_the_next_session_day(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """T0 is a Friday. With Fridays and Mondays scheduled the session lives through the weekend
    and closes on Monday."""
    friday_and_monday = (1 << 4) | (1 << 0)
    user_id, token = await ctx.user("tc-sparse")
    await set_train_settings(
        ctx.test_engine, user_id, threat_check_per_session=3, weekday_mask=friday_and_monday
    )
    await stock_windows(ctx, user_id, 6)
    async with api_client(token) as client:
        first = (await client.post(BASE)).json()
        clock.advance(2 * _ONE_DAY_S)
        sunday = (await client.post(BASE)).json()
        clock.advance(_ONE_DAY_S)
        monday = (await client.post(BASE)).json()
    assert sunday["session_id"] == first["session_id"]
    assert monday["session_id"] != first["session_id"]
    assert (await session_header(ctx, first["session_id"])).status == "expired"


# ---------------------------------------------------------------------------
# D-16: the open session follows a size change (the rules of 251 D-06)
# ---------------------------------------------------------------------------


async def test_size_zero_closes_the_open_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-resize-off")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    session_id = await open_session(ctx, user_id, _specs(6))
    before = await session_slots(ctx, session_id)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        await begin(client, session_id, 1)
        resized = await _put_size(client, 0)
        assert resized.status_code == 200, resized.text
        refused = await client.post(BASE)
    assert (await session_header(ctx, session_id)).status == "expired"
    # The played and the shown window stay stored; the four unseen ones are free again.
    assert await session_slots(ctx, session_id) == before[:2]
    assert refused.status_code == 409 and refused.json()["detail"] == _MODE_OFF
    points = ThreatCheckSessionWindow.points_scored > 0
    in_session = ThreatCheckSessionWindow.session_id == session_id
    assert await count(ctx.test_engine, ThreatCheckSessionWindow, in_session, points) == 1
    assert scheduled.preparations == [user_id]


async def test_a_size_at_or_below_the_ended_windows_completes_the_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-resize-done")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    session_id = await open_session(ctx, user_id, _specs(6))
    before = await session_slots(ctx, session_id)
    async with api_client(token) as client:
        for position in range(3):
            await play_window(client, session_id, position)
        await begin(client, session_id, 3)
        resized = await _put_size(client, 3)
        assert resized.status_code == 200, resized.text
        again = (await client.post(BASE)).json()
        # A session completed by a resize takes no further answer.
        late = await client.post(
            f"{BASE}/{session_id}/windows/3/answers",
            json={
                "question_idx": 1,
                "kind": "no_threat",
                "arrow_uci": None,
                "client_elapsed_ms": 9,
            },
        )
        result = await client.post(f"{BASE}/{session_id}/finish")
    header = await session_header(ctx, session_id)
    assert header.status == "completed" and header.completed_at == clock.now
    # The three ended windows and the one that was on screen stay; the unseen two are free.
    assert header.window_count == 4
    assert await session_slots(ctx, session_id) == before[:4]
    assert again["session_id"] == session_id and again["completed"] is True
    assert again["current_position"] is None
    assert late.status_code == 409 and late.json()["detail"] == _SESSION_CLOSED
    # The result counts the three windows played to an end, not the one left on screen.
    assert result.status_code == 200, result.text
    scored = result.json()
    assert (scored["session_points"], scored["points_possible"], scored["score_pct"]) == (3, 3, 100)
    assert [w["position"] for w in scored["windows"]] == [0, 1, 2]
    assert scheduled.preparations == [user_id]


async def test_a_smaller_size_above_the_ended_windows_shortens_the_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-resize-short")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    session_id = await open_session(ctx, user_id, _specs(6))
    before = await session_slots(ctx, session_id)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        assert (await _put_size(client, 3)).status_code == 200
        body = (await client.post(BASE)).json()
    header = await session_header(ctx, session_id)
    assert header.status == "open" and header.window_count == 3
    assert await session_slots(ctx, session_id) == before[:3]
    assert body["session_id"] == session_id and body["current_position"] == 1
    assert scheduled.preparations == []


async def test_a_larger_size_appends_windows(ctx: Ctx, clock: Clock, scheduled: Scheduled) -> None:
    user_id, token = await ctx.user("tc-resize-grow")
    session_id = await open_session(ctx, user_id, _specs(3))
    before = await session_slots(ctx, session_id)
    extra = await stock_windows(ctx, user_id, 3)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        assert (await _put_size(client, 6)).status_code == 200
        body = (await client.post(BASE)).json()
    slots = await session_slots(ctx, session_id)
    assert slots[:3] == before and [position for position, _ in slots] == list(range(6))
    assert {window_id for _, window_id in slots[3:]} == set(extra)
    assert body["window_count"] == 6 and body["current_position"] == 1
    # The first window keeps its result.
    assert body["windows"][0]["state"] == "ended" and body["windows"][0]["points_scored"] == 1


async def test_a_finished_session_never_reopens(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-resize-closed")
    session_id = await open_session(ctx, user_id, _specs(3))
    await stock_windows(ctx, user_id, 6)
    async with api_client(token) as client:
        for position in range(3):
            await play_window(client, session_id, position)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200
        assert (await _put_size(client, 6)).status_code == 200
        again = (await client.post(BASE)).json()
    header = await session_header(ctx, session_id)
    assert header.status == "completed" and header.window_count == 3
    assert again["session_id"] == session_id and again["completed"] is True
    assert len(await session_slots(ctx, session_id)) == 3
