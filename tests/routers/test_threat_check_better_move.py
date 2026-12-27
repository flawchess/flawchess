"""Threat Check's better-move step (Phase 282 D-33, AC-19).

After the last question of a sequence, whatever the answer there, the trainer plays a move on the
board: as many points as the biggest threat for a good or decent one. Windows are seeded from the Blunder Check seed game with
the blunder at ply 22, so the game's own move there is the blunder and no engine runs.
"""

from __future__ import annotations

import asyncio
from typing import Any

import chess
import httpx
import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.threat_check import ThreatCheckSessionWindow, ThreatCheckWindow
from app.repositories import threat_check_repository as repo
from app.services import threat_check_prep as prep
from app.services import threat_check_service
from app.services.threat_check_rules import (
    ANSWER_GRACE_MS,
    BETTER_MOVE_POINTS,
    NO_THREAT_POINTS,
    QUESTION_SECONDS,
    SMALLER_THREAT_POINTS,
    THREAT_POINTS,
)
from app.services.threat_check_windows import SlotPlan
from tests.blunder_check_seed import delete_games
from tests.threat_check_api import (
    BASE,
    Q_NONE,
    Q_THREAT,
    Clock,
    Ctx,
    Scheduled,
    StubGrader,
    anim,
    answer,
    api_client,
    begin,
    better_move,
    count,
    keys,
    no_refill,
    open_session,
    set_train_settings,
    waste_better_move,
)
from tests.threat_check_seed import (
    SEED_UCIS,
    SeedQuestion,
    best_move_at,
    board_before,
    null_moves,
    set_refutation_pv,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("scheduled")]

_FIRST, _LAST = 20, 22
_BLUNDER = SEED_UCIS[_LAST]
_BEST = best_move_at(_LAST)
_ONE_DAY_S = 24 * 60 * 60
# A last question with two accepted threats and a smaller one.
_RICH = SeedQuestion("threat", key_count=2, smaller_count=1)
_TWO_QUESTIONS = [([_FIRST, _LAST], [Q_NONE, _RICH])]
_POSSIBLE = NO_THREAT_POINTS + THREAT_POINTS + BETTER_MOVE_POINTS


def _other_move() -> str:
    """A legal move at the last question that is neither the best move nor the blunder."""
    legal = sorted(move.uci() for move in board_before(_LAST).legal_moves)
    return next(uci for uci in legal if uci not in (_BEST, _BLUNDER))


async def _to_last_question(client: httpx.AsyncClient, session_id: int, clock: Clock) -> None:
    await begin(client, session_id)
    clock.advance(anim(1) + 1)
    first = await answer(client, session_id, 1, "no_threat")
    assert first.json()["better_move"] is None
    clock.advance(anim(2) + 1)


async def _to_step(client: httpx.AsyncClient, session_id: int, clock: Clock) -> dict[str, Any]:
    """Play to the better-move step with a missed last question; returns the task."""
    await _to_last_question(client, session_id, clock)
    task = (await answer(client, session_id, 2, "no_threat")).json()["better_move"]
    assert task is not None
    return task


async def _solution(client: httpx.AsyncClient, session_id: int) -> httpx.Response:
    return await client.get(f"{BASE}/{session_id}/windows/0/solution")


async def _served(ctx: Ctx, session_id: int, position: int = 0) -> ThreatCheckSessionWindow:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        return (await repo.session_windows(session, session_id=session_id))[position]


# ---------------------------------------------------------------------------
# When the step comes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "arrow", "result", "points"),
    [
        ("arrow", null_moves(_LAST)[0], "caught", THREAT_POINTS),
        ("arrow", null_moves(_LAST)[2], "smaller_threat", SMALLER_THREAT_POINTS),
        ("arrow", null_moves(_LAST)[-1], "wrong_arrow", 0),
        ("no_threat", None, "missed", 0),
        ("timeout", None, "timeout", 0),
    ],
)
async def test_the_step_follows_every_answer_to_the_last_question(
    ctx: Ctx,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    arrow: str | None,
    result: str,
    points: int,
) -> None:
    async def nothing_found(*_: object) -> None:
        return None

    monkeypatch.setattr(threat_check_service, "search_arrow_line", nothing_found)
    user_id, token = await ctx.user("tc-bm-due")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_last_question(client, session_id, clock)
        body = (await answer(client, session_id, 2, kind, arrow)).json()
    assert body["result"] == result and body["points_awarded"] == points
    assert body["window_ended"] is True and body["next_prompt"] is None
    task = body["better_move"]
    assert task["fen"] == board_before(_LAST).fen()
    assert task["key_uci"] == _BEST
    # Every threat of the position, the accepted ones and the smaller ones (review point 2).
    assert task["threat_ucis"] == null_moves(_LAST)[:2]
    assert task["smaller_ucis"] == null_moves(_LAST)[2:3]
    # The game's move is nowhere in the answer: not as a field, not as a graded move.
    assert "played_uci" not in keys(body)
    assert _BLUNDER not in str(body)


async def test_the_step_comes_after_the_last_question_of_a_sequence_with_a_mistake(
    ctx: Ctx, clock: Clock
) -> None:
    """Phase 283 AC-4: an earlier wrong answer no longer ends the sequence, so the step is not due
    after it, and is due after the last question whatever the answers were."""
    user_id, token = await ctx.user("tc-bm-early")
    session_id = await open_session(ctx, user_id, [([_FIRST, _LAST], [Q_THREAT, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        body = (await answer(client, session_id, 1, "no_threat")).json()
        assert body["result"] == "missed" and body["better_move"] is None
        refused = await better_move(client, session_id, _BEST)
        assert refused.status_code == 409
        clock.advance(anim(2) + 1)
        last = (await answer(client, session_id, 2, "no_threat")).json()
        assert last["outcome"] == "missed" and last["better_move"] is not None
        played = await better_move(client, session_id, _BEST, tier="good")
        assert played.status_code == 200, played.text
        assert played.json()["points_awarded"] == BETTER_MOVE_POINTS
        solution = await _solution(client, session_id)
        assert solution.status_code == 200 and solution.json()["better_move"] is not None
        finished = (await client.post(f"{BASE}/{session_id}/finish")).json()
    assert finished["points_possible"] == 2 * THREAT_POINTS + BETTER_MOVE_POINTS
    assert finished["session_points"] == BETTER_MOVE_POINTS
    assert (await _served(ctx, session_id)).better_move_tier is not None


async def test_the_step_is_refused_while_a_question_is_open(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-bm-tooearly")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_last_question(client, session_id, clock)
        assert (await better_move(client, session_id, _BEST)).status_code == 409


async def test_a_window_without_a_best_move_has_no_step(ctx: Ctx, clock: Clock) -> None:
    """A window served before the column existed: its solution comes right after the questions."""
    user_id, token = await ctx.user("tc-bm-null")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(ThreatCheckWindow)
            .where(ThreatCheckWindow.prepared_for_user_id == user_id)
            .values(best_move_uci=None)
        )
    async with api_client(token) as client:
        await _to_last_question(client, session_id, clock)
        body = (await answer(client, session_id, 2, "no_threat")).json()
        assert body["window_ended"] is True and body["better_move"] is None
        assert (await _solution(client, session_id)).status_code == 200


# ---------------------------------------------------------------------------
# Grading and points
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("played", "client_tier", "tier", "points"),
    [
        # The server's own grades beat the browser's tier.
        (_BEST, "wrong", "good", 3),
        (_BLUNDER, "good", "wrong", 0),
        # A move the server cannot grade takes the browser engine's tier.
        (_other_move(), "good", "good", 3),
        (_other_move(), "inaccuracy", "inaccuracy", 3),
        (_other_move(), "wrong", "wrong", 0),
    ],
)
async def test_grades_and_points(
    ctx: Ctx, clock: Clock, played: str, client_tier: str, tier: str, points: int
) -> None:
    user_id, token = await ctx.user("tc-bm-grade")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_last_question(client, session_id, clock)
        await answer(client, session_id, 2, "arrow", null_moves(_LAST)[0])
        body = (await better_move(client, session_id, played, tier=client_tier)).json()
        earned = NO_THREAT_POINTS + THREAT_POINTS + points
        assert body == {
            "tier": tier,
            "points_awarded": points,
            "window_points": earned,
            "session_points": earned,
        }
        solution = (await _solution(client, session_id)).json()
        assert solution["better_move"] == {
            "best_uci": _BEST,
            "played_uci": played,
            "tier": tier,
            "points_awarded": points,
            "points_possible": BETTER_MOVE_POINTS,
        }
        assert (solution["window_points"], solution["points_possible"]) == (earned, _POSSIBLE)
        finished = (await client.post(f"{BASE}/{session_id}/finish")).json()
    assert (finished["session_points"], finished["points_possible"]) == (earned, _POSSIBLE)
    row = await _served(ctx, session_id)
    assert row.better_move_uci == played and row.better_move_at == clock.now


async def _set_possible(ctx: Ctx, session_id: int, points_possible: int) -> None:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(ThreatCheckSessionWindow)
            .where(ThreatCheckSessionWindow.session_id == session_id)
            .values(points_possible=points_possible)
        )


async def test_a_window_served_before_the_points_change_keeps_its_one_point(
    ctx: Ctx, clock: Clock
) -> None:
    """The better move was worth 1 until 2026-12-27. A session open across that change neither
    scores above 100% nor shows other points in its solution than it awarded."""
    user_id, token = await ctx.user("tc-bm-old-worth")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    old_possible = NO_THREAT_POINTS + THREAT_POINTS + 1
    await _set_possible(ctx, session_id, old_possible)
    async with api_client(token) as client:
        await _to_last_question(client, session_id, clock)
        await answer(client, session_id, 2, "arrow", null_moves(_LAST)[0])
        played = (await better_move(client, session_id, _BEST)).json()
        assert (played["points_awarded"], played["window_points"]) == (1, old_possible)
        solution = (await _solution(client, session_id)).json()
        step = solution["better_move"]
        assert (step["points_awarded"], step["points_possible"]) == (1, 1)
        finished = (await client.post(f"{BASE}/{session_id}/finish")).json()
    assert (finished["points_possible"], finished["score_pct"]) == (old_possible, 100)


async def test_a_stored_alternative_is_graded_by_the_server(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-bm-graded")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS, blunder_ply=_LAST)
    alternative = _other_move()
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(GameFlaw)
            .where(GameFlaw.game_id == ctx.game_ids[-1], GameFlaw.ply == _LAST)
            .values(missed_pv_lines=[{"b": 50, "bm": None, "s": 40, "sm": None, "su": alternative}])
        )
    async with api_client(token) as client:
        task = await _to_step(client, session_id, clock)
        assert {m["uci"]: m["tier"] for m in task["server_graded_moves"]} == {
            _BEST: "good",
            alternative: "good",
        }
        body = (await better_move(client, session_id, alternative, tier="wrong")).json()
    assert (body["tier"], body["points_awarded"]) == ("good", BETTER_MOVE_POINTS)


async def test_the_games_blunder_is_not_among_the_graded_moves(ctx: Ctx, clock: Clock) -> None:
    """Review fix (Phase 282): the engine's second line can be the game's own blunder; the task went
    out with it, before the solution may name it. The server still grades it itself."""
    user_id, token = await ctx.user("tc-bm-second-line")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS, blunder_ply=_LAST)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(GameFlaw)
            .where(GameFlaw.game_id == ctx.game_ids[-1], GameFlaw.ply == _LAST)
            .values(missed_pv_lines=[{"b": 50, "bm": None, "s": -400, "sm": None, "su": _BLUNDER}])
        )
    async with api_client(token) as client:
        task = await _to_step(client, session_id, clock)
        assert _BLUNDER not in {m["uci"] for m in task["server_graded_moves"]}
        body = (await better_move(client, session_id, _BLUNDER, tier="good")).json()
    assert (body["tier"], body["points_awarded"]) == ("wrong", 0)


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


async def test_a_second_submit_is_refused_and_adds_nothing(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-bm-twice")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
        assert (await better_move(client, session_id, _BLUNDER)).status_code == 200
        again = await better_move(client, session_id, _BEST)
    assert again.status_code == 409
    row = await _served(ctx, session_id)
    assert row.better_move_uci == _BLUNDER and row.points_scored == NO_THREAT_POINTS


async def test_two_submits_at_once_score_one_point(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-bm-race")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
        sent = await asyncio.gather(*(better_move(client, session_id, _BEST) for _ in range(4)))
    assert sorted(r.status_code for r in sent) == [200, 409, 409, 409]
    assert (await _served(ctx, session_id)).points_scored == NO_THREAT_POINTS + BETTER_MOVE_POINTS


async def test_the_claim_guards_itself_without_the_trainer_lock(ctx: Ctx, clock: Clock) -> None:
    """The second line of defence: the UPDATE awards nothing on a window that has its move."""
    user_id, token = await ctx.user("tc-bm-claim")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    claimed = []
    for _ in range(2):
        async with maker() as session, session.begin():
            [served] = await repo.session_windows(session, session_id=session_id)
            claimed.append(
                await repo.claim_better_move(
                    session,
                    served=served,
                    played_uci=_BEST,
                    tier=threat_check_service.MOVE_QUALITY_BY_TIER["good"],
                    points=BETTER_MOVE_POINTS,
                    now_utc=clock.now,
                )
            )
    assert claimed == [True, False]
    assert (await _served(ctx, session_id)).points_scored == NO_THREAT_POINTS + BETTER_MOVE_POINTS


async def test_illegal_moves_and_other_trainers_are_refused(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-bm-owner")
    _, intruder = await ctx.user("tc-bm-intruder")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
        assert (await better_move(client, session_id, "a1a8")).status_code == 422
        assert (await better_move(client, session_id, "castle")).status_code == 422
        # The threat is the opponent's move: not a move of the side to play.
        assert (await better_move(client, session_id, null_moves(_LAST)[0])).status_code == 422
        assert (await better_move(client, session_id, _BEST, tier="great")).status_code == 422
    async with api_client(intruder) as client:
        assert (await better_move(client, session_id, _BEST)).status_code == 404
    row = await _served(ctx, session_id)
    assert row.better_move_tier is None and row.points_scored == NO_THREAT_POINTS


# ---------------------------------------------------------------------------
# The window stays open until the move is played
# ---------------------------------------------------------------------------


async def test_a_reload_offers_the_step_again_and_keeps_the_solution_back(
    ctx: Ctx, clock: Clock
) -> None:
    """Two sequences; the first waits for its better move. The session's current window is that one,
    without its result, the second is not served, and nothing shows the solution."""
    user_id, token = await ctx.user("tc-bm-reload")
    session_id = await open_session(ctx, user_id, [*_TWO_QUESTIONS, ([30, 32], [Q_NONE, Q_THREAT])])
    async with api_client(token) as client:
        task = await _to_step(client, session_id, clock)
        progress = (await client.get(f"{BASE}/open")).json()
        assert progress["current_position"] == 0
        assert progress["windows"][0] == {
            "position": 0,
            "state": "active",
            "outcome": None,
            "points_scored": NO_THREAT_POINTS,
            "points_possible": None,
        }
        reload = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        assert reload["better_move"] == task
        assert reload["prompt"] is None and reload["awaiting_ready"] is False
        assert reload["outcome"] == "missed" and len(reload["answered"]) == 2
        assert reload["shown_ucis"] == SEED_UCIS[_FIRST - 1 : _LAST]
        assert _BLUNDER not in str(reload)
        assert (await _solution(client, session_id)).status_code == 409
        for path in ("start", "begin"):
            later = await client.post(f"{BASE}/{session_id}/windows/1/{path}")
            assert later.status_code == 409
        assert (await better_move(client, session_id, _BEST)).status_code == 200
        after = (await client.get(f"{BASE}/open")).json()
        assert after["current_position"] == 1
        assert after["windows"][0]["outcome"] == "missed"
        done = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        assert done["better_move"] is None
        assert (await _solution(client, session_id)).json()["played_uci"] == _BLUNDER


async def test_the_last_sequence_waits_for_its_better_move_too(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-bm-lastwindow")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 409
        resumed = (await client.post(BASE)).json()
        assert resumed["session_id"] == session_id and resumed["current_position"] == 0
        await waste_better_move(client, session_id)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200


async def test_a_question_that_ran_out_during_a_reload_leads_to_the_step(
    ctx: Ctx, clock: Clock
) -> None:
    user_id, token = await ctx.user("tc-bm-expired")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_last_question(client, session_id, clock)
        clock.advance(QUESTION_SECONDS + ANSWER_GRACE_MS / 1000 + 5)
        reload = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
    assert reload["outcome"] == "timeout"
    assert reload["better_move"]["key_uci"] == _BEST


async def test_a_session_whose_day_passed_drops_the_step(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-bm-nextday")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
        clock.advance(_ONE_DAY_S)
        await client.post(BASE)  # closes yesterday's session
        late = await better_move(client, session_id, _BEST)
        reload = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        solution = (await _solution(client, session_id)).json()
    assert late.status_code == 409 and late.json()["detail"] == "Session is not open"
    assert reload["better_move"] is None
    # The solution opens and says that no move was played.
    assert solution["better_move"]["best_uci"] == _BEST
    assert solution["better_move"]["tier"] is None and solution["better_move"]["played_uci"] is None
    assert solution["points_possible"] == _POSSIBLE


async def test_switching_the_mode_off_and_on_does_not_show_the_solution_first(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Bug fix (Phase 282 review): size 0 closes the session and showed the solution; back at its
    size the same day, the session opened again and the step still gave its point."""
    user_id, token = await ctx.user("tc-bm-off-on")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    report = {"question_idx": 1, "reason": "not_a_threat", "comment": None}
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
        settings = (await client.get("/api/train/settings")).json()

        async def resize(size: int) -> None:
            body = {**settings, "threat_check_per_session": size}
            assert (await client.put("/api/train/settings", json=body)).status_code == 200

        await resize(0)
        hidden = await _solution(client, session_id)
        refused = await client.post(f"{BASE}/{session_id}/windows/0/reports", json=report)
        assert hidden.status_code == refused.status_code == 409
        await resize(3)
        assert (await client.post(BASE)).json()["session_id"] == session_id
        played = await better_move(client, session_id, _BEST)
        assert played.json()["points_awarded"] == BETTER_MOVE_POINTS
        assert (await _solution(client, session_id)).status_code == 200


async def test_a_switched_off_session_shows_the_solution_once_its_day_is_over(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-bm-off-nextday")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
        settings = (await client.get("/api/train/settings")).json()
        await client.put("/api/train/settings", json={**settings, "threat_check_per_session": 0})
        clock.advance(_ONE_DAY_S)
        solution = await _solution(client, session_id)
    assert solution.status_code == 200
    assert solution.json()["better_move"]["played_uci"] is None


async def test_a_resize_does_not_count_a_sequence_that_waits_for_its_move(
    ctx: Ctx, clock: Clock, scheduled: Scheduled
) -> None:
    """Size 3 with two sequences done and the third at its step: it is still being played, so the
    session is shortened to it and not completed over it."""
    user_id, token = await ctx.user("tc-bm-resize")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=6)
    specs = [([20 + 2 * i], [Q_NONE]) for i in range(6)]
    session_id = await open_session(ctx, user_id, specs)
    async with api_client(token) as client:
        for position in range(3):
            await begin(client, session_id, position)
            await answer(client, session_id, 1, "no_threat", position=position)
            if position < 2:
                await waste_better_move(client, session_id, position)
        settings = (await client.get("/api/train/settings")).json()
        resized = await client.put(
            "/api/train/settings", json={**settings, "threat_check_per_session": 3}
        )
        assert resized.status_code == 200, resized.text
        progress = (await client.get(f"{BASE}/open")).json()
        assert progress["window_count"] == 3 and progress["current_position"] == 2
        await waste_better_move(client, session_id, 2)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200


async def test_the_step_survives_a_deleted_game(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-bm-gone")
    session_id = await open_session(ctx, user_id, _TWO_QUESTIONS)
    async with api_client(token) as client:
        await _to_step(client, session_id, clock)
        await delete_games(ctx.test_engine, ctx.game_ids)
        reload = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        assert reload["better_move"]["key_uci"] == _BEST
        assert reload["better_move"]["server_graded_moves"] == []
        # The blunder comes from the window's own snapshot, so it is still wrong.
        played = (await better_move(client, session_id, _BLUNDER, tier="good")).json()
    assert (played["tier"], played["points_awarded"]) == ("wrong", 0)


# ---------------------------------------------------------------------------
# Preparation and supply
# ---------------------------------------------------------------------------


async def _served_window(ctx: Ctx, session_id: int, position: int = 0) -> ThreatCheckWindow:
    served = await _served(ctx, session_id, position)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        window = await session.get(ThreatCheckWindow, served.window_id)
    assert window is not None
    return window


async def _set_best_move(ctx: Ctx, game_id: int, ply: int, best_move: str | None) -> None:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(GamePosition)
            .where(GamePosition.game_id == game_id, GamePosition.ply == ply)
            .values(best_move=best_move)
        )


@pytest.mark.parametrize(
    ("stored", "built"),
    [
        (best_move_at(30), 1),
        # The blunder itself (dev window 258), not stored, not legal.
        (SEED_UCIS[30], 0),
        (None, 0),
        ("a1a8", 0),
    ],
)
async def test_the_preparation_needs_a_best_move_other_than_the_blunder(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch, stored: str | None, built: int
) -> None:
    user_id, _ = await ctx.user("tc-bm-prep")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    game_id = await ctx.game(user_id, blunder_ply=anchor)
    await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    await _set_best_move(ctx, game_id, anchor, stored)
    grader = StubGrader({anchor: refutation})
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    await prep.prepare_next_session(user_id)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        windows = (
            await session.execute(
                select(ThreatCheckWindow.best_move_uci).where(
                    ThreatCheckWindow.prepared_for_user_id == user_id
                )
            )
        ).scalars()
        assert list(windows) == [stored] * built
    # An unusable anchor costs no search and is not rejected for good.
    assert (grader.searches > 0) is bool(built)


async def test_a_window_without_a_best_move_is_never_served(ctx: Ctx) -> None:
    user_id, _ = await ctx.user("tc-bm-servable")
    await open_session(ctx, user_id, _TWO_QUESTIONS)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    mine = ThreatCheckWindow.prepared_for_user_id == user_id
    assert await count(ctx.test_engine, ThreatCheckWindow, mine) == 1
    async with maker() as session, session.begin():
        await session.execute(
            delete(ThreatCheckSessionWindow).where(ThreatCheckSessionWindow.user_id == user_id)
        )
        [available] = await repo.own_prepared_windows(session, user_id=user_id)
        assert available.points_possible == _POSSIBLE
        await session.execute(update(ThreatCheckWindow).where(mine).values(best_move_uci=None))
        assert await repo.own_prepared_windows(session, user_id=user_id) == []


def test_the_seeded_moves_are_what_the_tests_assume() -> None:
    board = board_before(_LAST)
    for uci in (_BEST, _BLUNDER, _other_move()):
        assert chess.Move.from_uci(uci) in board.legal_moves
    assert len({_BEST, _BLUNDER, _other_move()}) == 3


# ---------------------------------------------------------------------------
# The best move of the earlier questions on the solution (D-34, AC-20)
# ---------------------------------------------------------------------------

_PLIES = [16, 18, 20, 22]
_UNCLEAR = SeedQuestion("unclear")


async def _play(client: httpx.AsyncClient, session_id: int, clock: Clock, kinds: list[Any]) -> None:
    """Answer the questions in order, each a kind or a (kind, arrow) pair."""
    await begin(client, session_id)
    for idx, entry in enumerate(kinds, start=1):
        kind, arrow = entry if isinstance(entry, tuple) else (entry, None)
        clock.advance(anim(1) + 1)
        response = await answer(client, session_id, idx, kind, arrow)
        assert response.status_code == 200, response.text


async def _best_moves(client: httpx.AsyncClient, session_id: int) -> dict[int, str | None]:
    response = await _solution(client, session_id)
    assert response.status_code == 200, response.text
    return {q["question_idx"]: q["best_uci"] for q in response.json()["questions"]}


async def test_only_earlier_threat_questions_carry_their_best_move(ctx: Ctx, clock: Clock) -> None:
    """A question without a threat and a borderline one have none, and neither has the last one:
    its best move is the better-move result's."""
    user_id, token = await ctx.user("tc-bm-best")
    windows = [(_PLIES, [Q_THREAT, Q_NONE, _UNCLEAR, Q_THREAT])]
    session_id = await open_session(ctx, user_id, windows)
    game_id = (await _served_window(ctx, session_id)).game_id
    assert game_id is not None
    for ply in _PLIES:
        await _set_best_move(ctx, game_id, ply, best_move_at(ply))
    async with api_client(token) as client:
        caught = ("arrow", null_moves(16)[0])
        await _play(client, session_id, clock, [caught, "no_threat", "no_threat", "no_threat"])
        await waste_better_move(client, session_id)
        assert await _best_moves(client, session_id) == {
            1: best_move_at(16),
            2: None,
            3: None,
            4: None,
        }


async def test_an_earlier_threat_question_shows_its_best_move_also_after_a_wrong_answer(
    ctx: Ctx, clock: Clock
) -> None:
    """Every earlier threat question says what to play, answered right or wrong (Phase 283: the
    sequence is played through). Without the game's row, or without a stored move, there is none;
    the last question's best move is the better-move result's."""
    user_id, token = await ctx.user("tc-bm-best-early")
    session_id = await open_session(ctx, user_id, [(_PLIES, [Q_THREAT] * 4)])
    game_id = (await _served_window(ctx, session_id)).game_id
    assert game_id is not None
    await _set_best_move(ctx, game_id, 16, best_move_at(16))
    await _set_best_move(ctx, game_id, 18, None)
    await _set_best_move(ctx, game_id, 20, best_move_at(20))
    async with api_client(token) as client:
        answers = [("arrow", null_moves(16)[0]), "no_threat", "no_threat", "no_threat"]
        await _play(client, session_id, clock, answers)
        await waste_better_move(client, session_id)
        solution = (await _solution(client, session_id)).json()
        assert solution["better_move"] is not None
        best = {1: best_move_at(16), 2: None, 3: best_move_at(20), 4: None}
        assert await _best_moves(client, session_id) == best
        await _set_best_move(ctx, game_id, 18, best_move_at(18))
        assert await _best_moves(client, session_id) == {**best, 2: best_move_at(18)}
        await delete_games(ctx.test_engine, [game_id])
        assert await _best_moves(client, session_id) == {1: None, 2: None, 3: None, 4: None}
