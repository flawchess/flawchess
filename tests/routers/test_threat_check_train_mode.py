"""Threat Check as a Train mode: stored size, session day and expiry, resize (Phase 282).

D-15: one session per session day; an unfinished session of a day that has passed is closed, its
never-started windows are served again later and its started ones are not (AC-7).
D-16: the session takes the trainer's stored size (0 to 18 in steps of 3) and follows a size
change by the resize rules of 251 D-06 (AC-5).

No engine runs: windows come from the seed game, and the slot plan is pinned to own windows so
that no pool row of another test can join a session.
"""

from __future__ import annotations

import datetime
from typing import Any

import chess
import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.threat_check import (
    ThreatCheckSession,
    ThreatCheckSessionWindow,
    WindowOutcome,
)
from app.repositories import threat_check_repository as repo
from app.services import threat_check_prep as prep
from app.services import threat_check_service
from app.services.train_scheduler import DEFAULT_THREAT_CHECK_PER_SESSION
from app.services.threat_check_rules import FEEDBACK_HOLD_MS, QUESTION_SECONDS
from app.services.threat_grader import GradedLine
from app.services.threat_check_windows import SlotPlan
from tests.threat_check_api import (
    BASE,
    Q_NONE,
    Q_THREAT,
    T0,
    Clock,
    Ctx,
    Scheduled,
    StubGrader,
    anim,
    answer,
    api_client,
    begin,
    count,
    no_refill,
    open_session,
    play_window,
    session_header,
    session_slots,
    set_train_settings,
    stock_windows,
    waste_better_move,
)
from tests.threat_check_seed import SEED_UCIS, SeedQuestion, null_moves, set_refutation_pv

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


def _near_line(move: str, es_before: float) -> GradedLine:
    """A drawn move's own line that costs enough to be accepted where no threat is stored."""
    return GradedLine(
        move=move,
        pv=(move,),
        es_after=es_before - 0.3,
        gain=0.3,
        material=0,
        mate_ply=None,
        win_depth=None,
        kind="near",
    )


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


async def _slot_rows(ctx: Ctx, session_id: int) -> list[ThreatCheckSessionWindow]:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        return list(await repo.session_windows(session, session_id=session_id))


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


async def test_a_new_trainer_gets_the_default_size(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """The default size (no settings row before the first Start) is DEFAULT_THREAT_CHECK_PER_SESSION."""
    user_id, token = await ctx.user("tc-default-size")
    await stock_windows(ctx, user_id, DEFAULT_THREAT_CHECK_PER_SESSION + 2)
    async with api_client(token) as client:
        body = (await client.post(BASE)).json()
    assert body["window_count"] == DEFAULT_THREAT_CHECK_PER_SESSION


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


async def test_raising_the_size_schedules_a_top_up_of_the_prepared_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    # 2026-12-20: the added slots of a prepared session were filled when it opened, from own
    # leftovers and the pool. Now a run builds own windows for them as soon as the size is raised.
    user_id, token = await ctx.user("tc-raise")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    async with api_client(token) as client:
        # Nothing prepared: nothing to top up.
        assert (await _put_size(client, 6)).status_code == 200
        assert scheduled.top_ups == []
        await _prepared(ctx, user_id, await stock_windows(ctx, user_id, 6))
        # At or below the prepared length there is nothing to add.
        assert (await _put_size(client, 3)).status_code == 200
        assert (await _put_size(client, 6)).status_code == 200
        assert scheduled.top_ups == []
        assert (await _put_size(client, 9)).status_code == 200
    assert scheduled.top_ups == [user_id]


async def test_raising_the_size_during_a_preparation_schedules_a_top_up(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Review fix: no session is stored yet while the first preparation runs, and that run read
    # the old size, so the raise was lost and the start filled the added slots from the pool.
    user_id, token = await ctx.user("tc-raise-early")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    monkeypatch.setattr(prep, "_preparing", {user_id})
    async with api_client(token) as client:
        assert (await _put_size(client, 18)).status_code == 200
        assert scheduled.top_ups == [user_id]
        # Switching the mode off needs no session.
        assert (await _put_size(client, 0)).status_code == 200
    assert scheduled.top_ups == [user_id]


async def test_a_top_up_adds_own_windows_to_the_prepared_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, token = await ctx.user("tc-top-up")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=4)
    session_id = await _prepared(ctx, user_id, await stock_windows(ctx, user_id, 2))
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(3):
        game_id = await ctx.game(user_id, blunder_ply=anchor)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    stats = await prep.top_up_prepared_session(user_id)
    # The two missing windows are built from the trainer's games and appended to the same session.
    assert stats is not None and stats.windows == 2
    assert await _session_ids(ctx, user_id) == [session_id]
    header = await session_header(ctx, session_id)
    assert header.status == "prepared" and header.window_count == 4
    rows = await _slot_rows(ctx, session_id)
    assert [row.position for row in rows] == [0, 1, 2, 3]
    assert all(row.is_own for row in rows)
    # Full now: a second run has nothing to do, and the start opens it as it is.
    assert await prep.top_up_prepared_session(user_id) is None
    async with api_client(token) as client:
        body = (await client.post(BASE)).json()
    assert body["session_id"] == session_id and body["window_count"] == 4


async def test_a_top_up_stores_nothing_when_its_session_was_opened_meanwhile(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    # A start can open the prepared session while the top-up builds. The run must not leave a
    # short prepared session of its own behind: its windows stay in the stock.
    user_id, _ = await ctx.user("tc-top-up-late")
    window_ids = await stock_windows(ctx, user_id, 2)
    session_id = await open_session(ctx, user_id, _specs(1))
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await prep._store_prepared(
            session,
            user_id=user_id,
            plan=[SlotPlan("own", "anchored")] * 2,
            level=1500,
            top_up_id=session_id,
        )
    assert await _session_ids(ctx, user_id) == [session_id]
    async with maker() as session:
        stock = await repo.own_prepared_windows(session, user_id=user_id)
    assert {w.window_id for w in stock} == set(window_ids)


# ---------------------------------------------------------------------------
# D-15: one session per session day, expiry (AC-7)
# ---------------------------------------------------------------------------


async def test_a_second_start_on_the_day_shows_the_finished_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-one-a-day")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    session_id = await open_session(ctx, user_id, _specs(1))
    await stock_windows(ctx, user_id, 3)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200
        again = (await client.post(BASE)).json()
        assert again["session_id"] == session_id
        assert again["completed"] is True and again["current_position"] is None
        # A reload reads it as finished: its last solution may still be on screen (D-23).
        reload = (await client.get(f"{BASE}/open")).json()
        assert reload["session_id"] == session_id and reload["completed"] is True
        clock.advance(_ONE_DAY_S)
        assert (await client.get(f"{BASE}/open")).json() is None
        tomorrow = (await client.post(BASE)).json()
    assert tomorrow["session_id"] != session_id and tomorrow["completed"] is False
    assert tomorrow["window_count"] == 3
    header = await session_header(ctx, tomorrow["session_id"])
    assert header.session_date == clock.now.date()


async def test_an_unfinished_session_expires_and_only_unseen_windows_come_back(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """AC-7: window 0 played, window 1 opened at its Ready gate and left, window 2 never opened.
    The next day the session is closed; window 2 is served again, windows 0 and 1 never are."""
    user_id, token = await ctx.user("tc-expiry")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    session_id = await open_session(ctx, user_id, _specs(3))
    played, shown, unseen = (window_id for _, window_id in await session_slots(ctx, session_id))
    fresh = await stock_windows(ctx, user_id, 2)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        gate = await client.post(f"{BASE}/{session_id}/windows/1/start")
        assert gate.status_code == 200, gate.text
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
    # No question of the window at its gate was ever on the clock: it has no outcome.
    assert [row.outcome for row in await _slot_rows(ctx, session_id)] == [
        int(WindowOutcome.CLEARED),
        None,
    ]


async def test_a_question_left_on_the_clock_is_a_timeout_when_its_day_closes(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Review finding (Phase 282): the question of window 1 is on the clock and the trainer never
    comes back to it. The window used to stay without an outcome, so it reached no board: walking
    away from a doubtful question kept Score % clean. It ends as a timeout, dated at the moment
    its clock ran out, when the next Start closes the session."""
    user_id, token = await ctx.user("tc-expiry-clock")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    session_id = await open_session(ctx, user_id, _specs(3))
    await stock_windows(ctx, user_id, 2)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        prompted_at = clock.now
        await begin(client, session_id, 1)
        clock.advance(_ONE_DAY_S)
        started = (await client.post(BASE)).json()
        solution = await client.get(f"{BASE}/{session_id}/windows/1/solution")
    assert started["session_id"] != session_id
    assert (await session_header(ctx, session_id)).status == "expired"
    played, left = await _slot_rows(ctx, session_id)
    assert left.outcome == int(WindowOutcome.TIMEOUT) and left.points_scored == 0
    # The clock started after the opponent's move had animated and ran QUESTION_SECONDS.
    assert left.ended_at is not None
    ran_out = (left.ended_at - prompted_at).total_seconds()
    assert QUESTION_SECONDS <= ran_out < QUESTION_SECONDS + 5
    # The ended window shows its solution like any other.
    assert solution.status_code == 200, solution.text


async def test_a_closing_session_ends_a_sequence_at_the_question_on_its_clock(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Phase 283 AC-8 (D-08): a sequence is played through, so only a closing session can end it
    before its last question. The question on the clock is a timeout, the points before it stay,
    the questions after it are never asked, and the outcome is the first wrong answer's."""
    user_id, token = await ctx.user("tc-close-mid")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    specs = [([20, 22, 24, 26], [Q_NONE, Q_THREAT, Q_NONE, Q_NONE]), *_specs(2)]
    session_id = await open_session(ctx, user_id, specs)
    await stock_windows(ctx, user_id, 3, first_ply=40)
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        assert (await answer(client, session_id, 1, "no_threat")).json()["points_awarded"] == 1
        clock.advance(anim(2) + 1)
        missed = (await answer(client, session_id, 2, "no_threat")).json()
        assert missed["result"] == "missed" and missed["next_prompt"]["question_idx"] == 3
        asked_at = clock.now
        clock.advance(_ONE_DAY_S)
        started = (await client.post(BASE)).json()
        solution = await client.get(f"{BASE}/{session_id}/windows/0/solution")
    assert started["session_id"] != session_id
    (left, *_) = await _slot_rows(ctx, session_id)
    assert left.outcome == int(WindowOutcome.MISSED) and left.points_scored == 1
    # The question's clock started after the feedback hold and the two moves toward it.
    waited = datetime.timedelta(seconds=anim(2) + QUESTION_SECONDS, milliseconds=FEEDBACK_HOLD_MS)
    assert left.ended_at == asked_at + waited
    assert solution.status_code == 200, solution.text
    results = [q["result"] for q in solution.json()["questions"]]
    assert results == ["correct_none", "missed", "timeout"]
    # The step comes after the last question only, and that one was never asked.
    assert solution.json()["better_move"] is None


async def test_a_sequence_waiting_between_two_questions_ends_with_its_day_after_a_wrong_answer(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Phase 283: a question that ran out leaves the sequence at a Ready gate (D-07). Never
    pressing Ready again must not keep a sequence with a mistake off the boards: the closing
    session ends it at its last answer."""
    user_id, token = await ctx.user("tc-close-gate")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    specs = [([30, 32], [Q_NONE, Q_NONE]), *_specs(2)]
    session_id = await open_session(ctx, user_id, specs)
    await stock_windows(ctx, user_id, 3, first_ply=40)
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(60)
        reload = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        assert reload["outcome"] is None and reload["awaiting_ready"] is True
        clock.advance(_ONE_DAY_S)
        assert (await client.post(BASE)).status_code == 200
    (left, *_) = await _slot_rows(ctx, session_id)
    assert left.outcome == int(WindowOutcome.TIMEOUT) and left.points_scored == 0
    assert left.ended_at == T0 + datetime.timedelta(seconds=anim(1) + QUESTION_SECONDS)


async def test_a_sequence_waiting_at_its_first_gate_stays_open_when_its_day_closes(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Nothing of it was asked, so it has no outcome and counts nowhere (as before Phase 283)."""
    user_id, token = await ctx.user("tc-close-first-gate")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    session_id = await open_session(ctx, user_id, _specs(3))
    await stock_windows(ctx, user_id, 3, first_ply=40)
    async with api_client(token) as client:
        opened = await client.post(f"{BASE}/{session_id}/windows/0/start")
        assert opened.json()["awaiting_ready"] is True
        clock.advance(_ONE_DAY_S)
        assert (await client.post(BASE)).status_code == 200
    (left, *_) = await _slot_rows(ctx, session_id)
    assert left.outcome is None and left.ended_at is None


async def test_a_timeout_found_by_a_reload_is_dated_when_the_clock_ran_out(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Bug fix (Phase 282 review): it was dated at the reload, so a question left on Sunday and
    reloaded on Monday counted in the new week."""
    user_id, token = await ctx.user("tc-late-reload")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    session_id = await open_session(ctx, user_id, _specs(3))
    async with api_client(token) as client:
        await begin(client, session_id, 0)
        clock.advance(_ONE_DAY_S / 2)
        reload = await client.post(f"{BASE}/{session_id}/windows/0/start")
    assert reload.status_code == 200, reload.text
    assert reload.json()["outcome"] == "timeout"
    (row, *_) = await _slot_rows(ctx, session_id)
    ran_out = T0 + datetime.timedelta(seconds=anim(1) + QUESTION_SECONDS)
    assert row.ended_at == ran_out


async def test_a_session_closed_during_an_arrows_search_gets_no_next_question(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug fix (Phase 282 review): a smaller size saved during the search (D-22) closed the session,
    and the grade still issued a question nobody could answer. The Start then showed the points of
    that unfinished window, which the result and the boards leave out."""
    user_id, token = await ctx.user("tc-closed-search")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    specs = [*_specs(3), ([30, 32, 34], [Q_NONE, Q_NONE, Q_NONE])]
    session_id = await open_session(ctx, user_id, specs)
    async with api_client(token) as client:
        for position in range(3):
            await play_window(client, session_id, position)

        async def search(board: chess.Board, es_before: float, arrow_uci: str) -> GradedLine:
            assert (await _put_size(client, 3)).status_code == 200
            return _near_line(arrow_uci, es_before)

        monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
        await begin(client, session_id, 3)
        clock.advance(anim(1) + 1)
        assert (await answer(client, session_id, 1, "no_threat", position=3)).status_code == 200
        clock.advance(anim(2) + 1)
        arrow = await answer(client, session_id, 2, "arrow", null_moves(32)[-1], position=3)
        assert arrow.json()["result"] == "accepted_unclear"
        assert arrow.json()["next_prompt"] is None and arrow.json()["window_ended"] is False
        shown = (await client.post(BASE)).json()
        result = (await client.post(f"{BASE}/{session_id}/finish")).json()
        progress = (await client.get("/api/train/progress")).json()
    assert shown["completed"] is True
    assert shown["session_points"] == result["session_points"]
    assert progress["modes"]["threat_check"]["points_today"] == result["session_points"]


async def test_the_mode_off_during_an_arrows_search_and_on_again_goes_on_with_the_window(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The grade issues no question into the closed session. Opened again, the window had an answer
    and no question, and every request of it was refused for the rest of the day. It waits at a
    Ready gate for its next question (Phase 283 D-07: no clock starts on a reload)."""
    user_id, token = await ctx.user("tc-owed")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    specs = [([30, 32, 34], [Q_NONE, Q_NONE, Q_NONE]), *_specs(2)]
    session_id = await open_session(ctx, user_id, specs)
    async with api_client(token) as client:

        async def search(board: chess.Board, es_before: float, arrow_uci: str) -> GradedLine:
            assert (await _put_size(client, 0)).status_code == 200
            return _near_line(arrow_uci, es_before)

        monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        arrow = await answer(client, session_id, 1, "arrow", null_moves(30)[-1])
        assert arrow.json()["next_prompt"] is None
        assert (await _put_size(client, 3)).status_code == 200
        resumed = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        assert resumed["prompt"] is None and resumed["awaiting_ready"] is True
        ready = (await client.post(f"{BASE}/{session_id}/windows/0/begin")).json()
        assert ready["prompt"]["question_idx"] == 2
        clock.advance(anim(2) + 1)
        second = await answer(client, session_id, 2, "no_threat")
    assert second.status_code == 200, second.text
    assert second.json()["next_prompt"]["question_idx"] == 3


async def test_a_wrong_answer_graded_into_a_session_closed_during_its_search_ends_the_window(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug fix (Phase 283 review): the size was set to 0 while an arrow before the last question
    was searched. The resize skips the claimed question, and the grade then issued no next
    question and set no outcome, so a window with a wrong answer stayed unjudged for good: off
    the boards, and its solution refused. Until Phase 283 the wrong answer itself ended it."""
    user_id, token = await ctx.user("tc-closed-during-search")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    specs = [([30, 32, 34], [Q_THREAT, Q_NONE, Q_NONE]), *_specs(2)]
    session_id = await open_session(ctx, user_id, specs)
    async with api_client(token) as client:

        async def search(board: chess.Board, es_before: float, arrow_uci: str) -> GradedLine:
            assert (await _put_size(client, 0)).status_code == 200
            return _near_line(arrow_uci, es_before)

        monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        assert (await answer(client, session_id, 1, "no_threat")).json()["result"] == "missed"
        clock.advance(anim(2) + 1)
        # Accepted on its own line, so only the missed threat before it is wrong.
        arrow = (await answer(client, session_id, 2, "arrow", null_moves(32)[-1])).json()
        solution = await client.get(f"{BASE}/{session_id}/windows/0/solution")
    assert arrow["result"] == "accepted_unclear" and arrow["next_prompt"] is None
    assert arrow["window_ended"] is True and arrow["outcome"] == "missed"
    assert solution.status_code == 200, solution.text
    (left, *_) = await _slot_rows(ctx, session_id)
    assert left.outcome == int(WindowOutcome.MISSED) and left.ended_at == clock.now


async def test_a_session_whose_last_question_ran_out_overnight_is_completed(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Its last window timed out on an earlier question (no better move is due), and the trainer
    came back the day after: the session was played to its end, so its day counts."""
    user_id, token = await ctx.user("tc-overnight-end")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    specs = [*_specs(2), ([30, 32], [Q_NONE, Q_NONE])]
    session_id = await open_session(ctx, user_id, specs)
    async with api_client(token) as client:
        for position in range(2):
            await play_window(client, session_id, position)
        await begin(client, session_id, 2)
        clock.advance(_ONE_DAY_S)
        await client.post(BASE)
    header = await session_header(ctx, session_id)
    assert header.status == "completed"


async def test_a_timezone_there_and_back_opens_no_second_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """The save that switches the mode on reads the day in its own timezone, so it can miss the
    day's session. The Start then goes on with it."""
    user_id, token = await ctx.user("tc-there-and-back")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
    session_id = await open_session(ctx, user_id, _specs(3))
    await stock_windows(ctx, user_id, 6)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        for size, zone in ((0, "UTC"), (3, "Pacific/Kiritimati"), (3, "UTC")):
            assert (await _put_size(client, size, timezone=zone)).status_code == 200
        started = (await client.post(BASE)).json()
    assert started["session_id"] == session_id
    assert started["window_count"] == 3 and started["current_position"] == 1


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
    # Review fix (Phase 282): the question that was on the clock ends as a timeout, now.
    left = (await _slot_rows(ctx, session_id))[1]
    assert left.outcome == int(WindowOutcome.TIMEOUT) and left.ended_at == clock.now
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
    # Review fix (Phase 282): the question left on the clock ended as a timeout, so its window
    # counts in the result (it used to be left out: a hard question could be dropped by a resize).
    assert result.status_code == 200, result.text
    scored = result.json()
    assert (scored["session_points"], scored["points_possible"], scored["score_pct"]) == (3, 16, 18)
    assert [w["position"] for w in scored["windows"]] == [0, 1, 2, 3]
    assert scored["windows"][3]["outcome"] == "timeout"
    assert scheduled.preparations == [user_id]


async def test_the_result_counts_ended_windows_only_on_both_sides(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Review finding (Phase 282): a window that never ended (here at its Ready gate, with points
    from a question answered before the session was closed over it) was left out of the possible
    points and counted in the points: 5 of 3, "166%"."""
    user_id, token = await ctx.user("tc-result-ended")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    session_id = await open_session(ctx, user_id, _specs(6))
    async with api_client(token) as client:
        for position in range(3):
            await play_window(client, session_id, position)
        gate = await client.post(f"{BASE}/{session_id}/windows/3/start")
        assert gate.status_code == 200, gate.text
        maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
        async with maker() as session, session.begin():
            await session.execute(
                update(ThreatCheckSessionWindow)
                .where(
                    ThreatCheckSessionWindow.session_id == session_id,
                    ThreatCheckSessionWindow.position == 3,
                )
                .values(points_scored=2)
            )
        assert (await _put_size(client, 3)).status_code == 200
        result = await client.post(f"{BASE}/{session_id}/finish")
    assert result.status_code == 200, result.text
    scored = result.json()
    assert (scored["session_points"], scored["points_possible"], scored["score_pct"]) == (3, 12, 25)
    assert [w["position"] for w in scored["windows"]] == [0, 1, 2]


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
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=3)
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


# ---------------------------------------------------------------------------
# One session per day, also through size 0 (review findings, Phase 282)
# ---------------------------------------------------------------------------


async def test_switching_the_mode_off_and_on_continues_the_days_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Size 0 and back to 3 on the same day used to open a second session (and a third, ...):
    no daily limit on the Points board, and a hard window could be thrown away for a fresh
    session. The day's session is continued at the new size."""
    user_id, token = await ctx.user("tc-off-on")
    session_id = await open_session(ctx, user_id, _specs(3))
    await stock_windows(ctx, user_id, 3)
    before = await session_slots(ctx, session_id)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        await begin(client, session_id, 1)
        assert (await _put_size(client, 0)).status_code == 200
        assert (await session_header(ctx, session_id)).status == "expired"
        assert (await _put_size(client, 3)).status_code == 200
        started = (await client.post(BASE)).json()
        # The continued session is played to its end and finished like any other. Window 1 timed out
        # at its last question, so its better move (D-33) comes first.
        await waste_better_move(client, session_id, 1)
        await play_window(client, session_id, 2)
        result = await client.post(f"{BASE}/{session_id}/finish")
        again = (await client.post(BASE)).json()
    assert await _session_ids(ctx, user_id) == [session_id]
    assert started["session_id"] == session_id and started["window_count"] == 3
    assert [w["outcome"] for w in started["windows"]] == ["cleared", None, None]
    assert started["current_position"] == 1 and started["completed"] is False
    # The two windows that were shown keep their slots; the third is drawn anew.
    assert (await session_slots(ctx, session_id))[:2] == before[:2]
    assert result.status_code == 200, result.text
    scored = result.json()
    assert [w["outcome"] for w in scored["windows"]] == ["cleared", "timeout", "cleared"]
    # One point per no-threat question, three per better move: two right answers and the timeout.
    assert (scored["session_points"], scored["points_possible"]) == (2, 12)
    assert again["session_id"] == session_id and again["completed"] is True


async def test_a_switched_off_session_at_its_size_completes_when_the_mode_returns(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Three windows played of six, mode off, back on at three: the day's session already holds
    the three windows of the new size, so it is complete (251 D-06) and the day is credited."""
    user_id, token = await ctx.user("tc-off-on-done")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    session_id = await open_session(ctx, user_id, _specs(6))
    async with api_client(token) as client:
        for position in range(3):
            await play_window(client, session_id, position)
        assert (await _put_size(client, 0)).status_code == 200
        assert (await _put_size(client, 3)).status_code == 200
        # By the save itself, not by the next Start.
        assert (await session_header(ctx, session_id)).status == "completed"
        started = (await client.post(BASE)).json()
    header = await session_header(ctx, session_id)
    assert await _session_ids(ctx, user_id) == [session_id]
    assert header.status == "completed" and header.window_count == 3
    assert started["session_id"] == session_id and started["completed"] is True


async def test_a_switched_off_session_nobody_saw_gives_way_to_a_fresh_one(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-off-on-unseen")
    session_id = await open_session(ctx, user_id, _specs(3))
    async with api_client(token) as client:
        assert (await _put_size(client, 0)).status_code == 200
        assert (await _put_size(client, 3)).status_code == 200
        started = (await client.post(BASE)).json()
    # Nothing of it was shown: its windows were freed by size 0 and the header is gone.
    assert await _session_ids(ctx, user_id) == [started["session_id"]]
    assert started["session_id"] != session_id and started["window_count"] == 3


async def test_a_session_switched_off_yesterday_stays_closed(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-off-yesterday")
    session_id = await open_session(ctx, user_id, _specs(3))
    await stock_windows(ctx, user_id, 3)
    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        assert (await _put_size(client, 0)).status_code == 200
        clock.advance(_ONE_DAY_S)
        assert (await _put_size(client, 3)).status_code == 200
        started = (await client.post(BASE)).json()
    assert started["session_id"] != session_id
    assert (await session_header(ctx, session_id)).status == "expired"


# ---------------------------------------------------------------------------
# Finish against a settings change (review finding, Phase 282)
# ---------------------------------------------------------------------------


async def test_only_an_open_session_is_completed(ctx: Ctx, clock: Clock) -> None:
    """A finish that overtook "size 0" turned the session it had just closed to 'completed'."""
    user_id, _ = await ctx.user("tc-complete-guard")
    session_id = await open_session(ctx, user_id, _specs(3))
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        header = await repo.get_session_for_user(session, user_id=user_id, session_id=session_id)
        assert header is not None
        await repo.resize_open_session(session, header=header, new_size=0, now_utc=clock.now)
    async with maker() as session, session.begin():
        moved = await repo.complete_session(session, session_id=session_id, now_utc=clock.now)
    assert moved is False
    closed = await session_header(ctx, session_id)
    assert closed.status == "expired" and closed.completed_at is None


async def test_a_finish_waits_for_the_trainers_lock(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The finish reads the session under the trainer lock, so it cannot run between the steps
    of a size change (which holds the same lock)."""
    user_id, token = await ctx.user("tc-finish-lock")
    session_id = await open_session(ctx, user_id, _specs(1))
    locked: list[int] = []
    real_lock = repo.lock_trainer

    async def spy(session: Any, *, user_id: int) -> None:
        locked.append(user_id)
        await real_lock(session, user_id=user_id)

    async with api_client(token) as client:
        await play_window(client, session_id, 0)
        monkeypatch.setattr(repo, "lock_trainer", spy)
        result = await client.post(f"{BASE}/{session_id}/finish")
    assert result.status_code == 200, result.text
    assert locked == [user_id]
