"""The live Sparring flow over HTTP (Phase 288): what is asked, what a request may tell, the points,
the slow server, banking, and what a reload does. The searches are stubs (`tests/sparring_api.py`)."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import chess
import pytest
import pytest_asyncio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.game import Game
from app.models.sparring import SparringGame, SparringTurn
from app.models.threat_check import AnswerResult
from app.services import engine, sparring_live, sparring_service
from app.services.sparring_grading import MoveGrade, PositionGrade, UnclearReason
from app.services.sparring_rules import MAX_TAKEN_BACK, ROUTINE_FROM_PLY
from app.services.threat_check_rules import THREAT_RULES_VERSION
from tests.blunder_check_seed import register_user
from tests.sparring_api import (
    BASE,
    ELSEWHERE,
    GAME,
    KEY,
    SMALLER,
    UNGRADED,
    Graders,
    Player,
    answer_body,
    grade,
)

pytestmark = pytest.mark.asyncio

# The first turn most tests play: `KEY` and the other arrows are legal there. The routine starts earlier.
_FIRST = 16


@pytest.fixture
def no_minimum(monkeypatch: pytest.MonkeyPatch) -> None:
    """Banks at the second decided turn, however few have scored: the test game is too short for D-99."""
    monkeypatch.setattr(sparring_live, "MIN_SCORED_TURNS_TO_BANK", 0)


async def _until(done: Callable[[], bool]) -> None:
    """Let the requests in the background run until `done`."""
    async with asyncio.timeout(5):
        while not done():
            await asyncio.sleep(0.01)


@pytest.fixture
def graders(monkeypatch: pytest.MonkeyPatch) -> Graders:
    stubs = Graders()
    for name in ("grade_turn", "grade_move", "grade_arrow"):
        monkeypatch.setattr(sparring_live, name, getattr(stubs, name))
    # Decoys are drawn at random: none unless a test asks for them.
    monkeypatch.setattr(sparring_live, "CRITICAL_DECOY_SHARE", 0.0)
    return stubs


@pytest_asyncio.fixture
async def player(test_engine, graders: Graders) -> AsyncIterator[Player]:
    user_id, token = await register_user("sparring", beta=False, test_engine=test_engine)
    yield Player(test_engine, user_id, token)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(delete(SparringGame).where(SparringGame.user_id == user_id))
        await session.execute(delete(Game).where(Game.user_id == user_id))


# ---------------------------------------------------------------------------
# Which turns have a routine
# ---------------------------------------------------------------------------


async def test_the_opening_has_no_routine(player: Player, graders: Graders) -> None:
    game = await player.new_game()
    state = await player.turn(game, ROUTINE_FROM_PLY - 2)
    assert (state["routine"], state["asks_threat"]) == (False, False)
    assert await player.turns(game) == []
    assert graders.asked == []


async def test_the_first_turn_after_the_opening_is_graded_and_asked(player: Player) -> None:
    game = await player.new_game()
    state = await player.turn(game, ROUTINE_FROM_PLY)
    assert (state["routine"], state["asks_threat"], state["graded"]) == (True, True, True)


async def test_a_repeated_position_has_no_routine(player: Player) -> None:
    game = await player.new_game()
    await player.play_turn(game, _FIRST)
    shuffle = [*GAME[:_FIRST], "f3h4", "c8b7", "h4f3", "b7c8"]
    response = await player.call("POST", f"{BASE}/games/{game}/turn", {"moves": shuffle})
    # The player's move was stored as h2h3, so this line differs; play it in a game of its own.
    assert response.status_code == 409
    player_game = await player.row(game)
    assert player_game.moves.split()[-1] == GAME[_FIRST]


async def test_a_shuffle_back_to_an_earlier_position_scores_nothing(
    player: Player, graders: Graders, test_engine
) -> None:
    await _allow_games(test_engine, player.user_id, 3)
    game = await player.new_game()
    start = GAME[:_FIRST]
    path = f"{BASE}/games/{game}"
    assert (await player.call("POST", f"{path}/turn", {"moves": start})).json()["routine"]
    await player.call("POST", f"{path}/move", {"moves": start, "move": "f3h4"})
    away = [*start, "f3h4", "c8b7"]
    assert (await player.call("POST", f"{path}/turn", {"moves": away})).json()["routine"]
    await player.call("POST", f"{path}/move", {"moves": away, "move": "h4f3"})
    back = [*away, "h4f3", "b7c8"]
    state = (await player.call("POST", f"{path}/turn", {"moves": back})).json()
    assert state["routine"] is False
    assert [turn.ply for turn in await player.turns(game)] == [16, 18]


async def test_in_check_only_the_threat_question_is_left_out(
    player: Player, graders: Graders
) -> None:
    line = [*GAME[:14], "f3e5", "d6e5", "b3f7", "e8f7", "d1h5", "g7g6"]
    game = await player.new_game(user_color="black")
    # Black is in check after Qh5+.
    state = (await player.call("POST", f"{BASE}/games/{game}/turn", {"moves": line[:19]})).json()
    assert (state["routine"], state["asks_threat"]) == (True, False)
    assert graders.asked == [(19, False)]


async def test_a_switched_off_check_is_neither_asked_nor_scored(
    player: Player, graders: Graders, test_engine
) -> None:
    """AC-12."""
    await _allow_games(test_engine, player.user_id, 3)
    graders.default = grade(critical=True)
    no_threat = await player.new_game(check_threat=False)
    state = await player.turn(no_threat, _FIRST)
    assert (state["asks_threat"], state["ask_critical"]) == (False, True)

    no_critical = await player.new_game(check_critical=False)
    assert (await player.turn(no_critical, _FIRST))["ask_critical"] is False
    state = await player.play_turn(no_critical, _FIRST)
    assert (state["critical"], state["points"]) == (None, {"scored": 3, "possible": 3})

    no_blunder = await player.new_game(check_blunder=False)
    graders.default = grade()
    graders.drops = {GAME[_FIRST]: 0.4}
    state = await player.play_turn(no_blunder, _FIRST)
    assert (state["move"], state["points"]) == (None, {"scored": 3, "possible": 3})


async def test_a_game_needs_a_check_and_a_slow_time_control(player: Player) -> None:
    # D-31: named bots only, their strength is measured.
    assert (await player.start(persona_id=None)).status_code == 422
    # A null byte is no text for the database: it was a 500.
    assert (await player.start(persona_id="wall\x00-600")).status_code == 422
    off = {"check_threat": False, "check_critical": False, "check_blunder": False}
    assert (await player.start(**off)).status_code == 422
    assert (await player.start(tc_preset="300+3")).status_code == 422
    assert (await player.start(tc_preset="900+10")).status_code == 200


# ---------------------------------------------------------------------------
# Points and feedback
# ---------------------------------------------------------------------------


async def test_a_right_answer_and_a_safe_move(player: Player) -> None:
    game = await player.new_game()
    answered = await player.answer(game, _FIRST, KEY)
    assert answered["threat"] == {
        "result": "caught",
        "correct": True,
        "points": {"scored": 3, "possible": 3},
        "hidden": None,
        "no_clear_threat": False,
    }
    assert answered["move"] is None
    moved = await player.move(game, _FIRST)
    assert moved["move"] == {
        "is_blunder": False,
        "tier": None,
        "points": {"scored": 0, "possible": 0},
    }
    assert moved["points"] == {"scored": 3, "possible": 3}


async def test_a_blunder_takes_back_the_points_of_its_turn_only(
    player: Player, graders: Graders
) -> None:
    """D-90."""
    graders.drops = {GAME[_FIRST + 2]: 0.3}
    game = await player.new_game()
    await player.play_turn(game, _FIRST)
    answered = await player.answer(game, _FIRST + 2, KEY)
    assert answered["points"] == {"scored": 6, "possible": 6}
    moved = await player.move(game, _FIRST + 2)
    assert moved["move"] == {
        "is_blunder": True,
        "tier": None,
        "points": {"scored": -3, "possible": 0},
    }
    assert moved["points"] == {"scored": 3, "possible": 6}


async def test_without_the_threat_check_a_safe_move_earns_a_point(player: Player) -> None:
    """D-90."""
    game = await player.new_game(check_threat=False, check_critical=False)
    assert (await player.move(game, _FIRST))["points"] == {"scored": 1, "possible": 1}


async def test_a_wrong_answer_never_names_the_threat_and_the_move_is_judged(
    player: Player,
) -> None:
    """AC-5, D-76."""
    game = await player.new_game()
    answered = await player.answer(game, _FIRST)
    assert (answered["threat"]["result"], answered["threat"]["correct"]) == ("missed", False)
    assert KEY not in json.dumps(answered)
    moved = await player.move(game, _FIRST)
    assert moved["move"] == {
        "is_blunder": False,
        "tier": None,
        "points": {"scored": 0, "possible": 0},
    }
    assert moved["points"] == {"scored": 0, "possible": 3}


async def test_the_critical_question_is_revealed_after_the_move(
    player: Player, graders: Graders
) -> None:
    graders.default = grade(critical=True)
    graders.drops = {GAME[_FIRST]: 0.07}
    game = await player.new_game()
    state = await player.turn(game, _FIRST)
    assert (state["ask_critical"], state["critical"]) == (True, None)
    state = await player.answer(game, _FIRST, KEY)
    assert state["critical"] is None
    state = await player.move(game, _FIRST, guessed_critical=False)
    assert state["critical"] == {
        "one_critical": True,
        "correct": False,
        "points": {"scored": 0, "possible": 1},
    }
    assert state["move"] == {
        "is_blunder": False,
        "tier": "inaccuracy",
        "points": {"scored": 1, "possible": 2},
    }


async def test_decoys_are_drawn_for_positions_that_are_not_critical(
    player: Player, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sparring_live, "CRITICAL_DECOY_SHARE", 1.0)
    game = await player.new_game()
    assert (await player.turn(game, _FIRST))["ask_critical"] is True
    await player.answer(game, _FIRST, KEY)
    state = await player.move(game, _FIRST, guessed_critical=False)
    assert state["critical"]["one_critical"] is False
    assert state["critical"]["correct"] is True
    # D-92: the move is judged as on any other turn, so it is safe or a blunder and earns nothing.
    assert state["move"] == {
        "is_blunder": False,
        "tier": None,
        "points": {"scored": 0, "possible": 0},
    }


async def test_a_move_at_a_decoy_is_not_judged_without_the_blunder_check(
    player: Player, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-92: nothing may call it a safe move when nobody asked for that."""
    monkeypatch.setattr(sparring_live, "CRITICAL_DECOY_SHARE", 1.0)
    game = await player.new_game(check_blunder=False)
    await player.answer(game, _FIRST, KEY)
    state = await player.move(game, _FIRST, guessed_critical=False)
    assert state["critical"]["correct"] is True
    assert state["move"] is None


async def test_a_smaller_threat_scores_one_and_the_move_still_counts(player: Player) -> None:
    game = await player.new_game()
    state = await player.answer(game, _FIRST, SMALLER)
    assert state["threat"]["points"] == {"scored": 1, "possible": 3}
    assert (await player.move(game, _FIRST))["points"] == {"scored": 1, "possible": 3}


async def test_an_unclear_key_accepts_both_answers(
    player: Player, graders: Graders, test_engine
) -> None:
    await _allow_games(test_engine, player.user_id, 2)
    graders.default = grade(verdict="unclear", unclear_reason="maia_cut")
    for arrow, hidden, points in ((None, "missed", 1), (KEY, "spotted", 3)):
        game = await player.new_game()
        state = await player.answer(game, _FIRST, arrow)
        assert state["threat"]["result"] == "accepted_unclear"
        assert state["threat"]["points"] == {"scored": points, "possible": points}
        assert state["threat"]["hidden"] == hidden
        assert state["threat"]["no_clear_threat"] is False


@pytest.mark.parametrize("reason", ["node_cap", "engine_only", None])
async def test_an_unclear_question_without_a_sure_threat_claims_none(
    player: Player, graders: Graders, reason: UnclearReason | None
) -> None:
    """D-63, D-66: only a threat the grader is sure of is called hidden. A capped search leaves it
    open, and behind an engine-only key no loss is forced. D-69: only without such a reason does the
    bot say that no single move is the threat."""
    graders.default = grade(verdict="unclear", unclear_reason=reason)
    state = await player.answer(await player.new_game(), _FIRST, None)
    assert state["threat"]["result"] == "accepted_unclear"
    assert state["threat"]["hidden"] is None
    assert state["threat"]["no_clear_threat"] is (reason is None)


async def test_a_smaller_threat_next_to_an_unclear_key_is_accepted(
    player: Player, graders: Graders
) -> None:
    """Review: the key was too hard to ask for, and the real capture next to it was called wrong."""
    graders.default = grade(verdict="unclear", unclear_reason="maia_cut", smaller=True)
    game = await player.new_game()
    state = await player.answer(game, _FIRST, SMALLER)
    assert state["threat"]["result"] == "accepted_unclear"
    assert state["threat"]["hidden"] is None
    assert (await player.move(game, _FIRST))["points"] == {"scored": 1, "possible": 1}


async def test_an_arrow_outside_the_graded_lines_gets_its_own_search(
    player: Player, graders: Graders, test_engine
) -> None:
    await _allow_games(test_engine, player.user_id, 2)
    game = await player.new_game()
    await player.answer(game, _FIRST, ELSEWHERE)
    assert graders.arrows == []
    game = await player.new_game()
    state = await player.answer(game, _FIRST, UNGRADED)
    assert graders.arrows == [UNGRADED]
    assert state["threat"]["result"] == "wrong_arrow"


async def test_the_first_answer_and_the_first_move_count(player: Player) -> None:
    game = await player.new_game()
    await player.answer(game, _FIRST)
    again = await player.answer(game, _FIRST, KEY)
    assert again["threat"]["result"] == "missed"
    await player.move(game, _FIRST)
    late = await player.call(
        "POST", f"{BASE}/games/{game}/move", {"moves": GAME[:_FIRST], "move": "a2a4"}
    )
    assert late.status_code == 200
    assert (await player.turns(game))[0].move_uci == GAME[_FIRST]


async def test_a_turn_keeps_what_was_tried_and_how_long_it_took(player: Player) -> None:
    """D-67: for the record, so it changes no points. The first request counts here too."""
    game = await player.new_game()
    record: dict[str, Any] = {
        "taken_back": ["b2b4", "a2a4"],
        "answer_ms": 4200,
        "guess_ms": None,
        "move_ms": 9100,
    }
    state = await player.play_turn(game, _FIRST, **record)
    await player.move(game, _FIRST, taken_back=[], answer_ms=1, move_ms=1)
    (turn,) = await player.turns(game)
    assert (turn.taken_back, turn.answer_ms, turn.guess_ms, turn.move_ms) == (
        "b2b4 a2a4",
        4200,
        None,
        9100,
    )
    assert turn.threat_rules_version == THREAT_RULES_VERSION
    assert state["points"] == {"scored": 3, "possible": 3}


async def test_a_client_that_keeps_no_record_can_play(player: Player) -> None:
    game = await player.new_game()
    await player.play_turn(game, _FIRST)
    (turn,) = await player.turns(game)
    assert (turn.taken_back, turn.move_ms, turn.move_uci) == ("", None, GAME[_FIRST])


@pytest.mark.parametrize(
    "record",
    [{"taken_back": ["h2h3"] * (MAX_TAKEN_BACK + 1)}, {"taken_back": ["Nf3"]}, {"move_ms": -1}],
)
async def test_a_record_out_of_bounds_is_refused(player: Player, record: dict[str, Any]) -> None:
    game = await player.new_game()
    body = {"moves": GAME[:_FIRST], "move": GAME[_FIRST], **record}
    response = await player.call("POST", f"{BASE}/games/{game}/move", body)
    assert response.status_code == 422


async def test_without_live_feedback_nothing_shows_before_the_end(
    player: Player, graders: Graders
) -> None:
    """AC-5: no verdict, no points, no summary while the game runs; all of it after."""
    graders.default = grade(critical=True)
    game = await player.new_game(live_feedback=False)
    seen = [
        await player.turn(game, _FIRST),
        await player.answer(game, _FIRST),
        await player.move(game, _FIRST, guessed_critical=True),
        await player.turn(game, _FIRST + 2),
    ]
    for state in seen:
        assert [state[key] for key in ("threat", "critical", "move", "points")] == [None] * 4
    early = await player.call("GET", f"{BASE}/games/{game}/summary")
    assert (early.status_code, early.json()["detail"]) == (409, "not_finished")
    await player.finish(game)
    summary = await player.summary(game)
    # Missed (0 of 3), guess right (1) and best move (2).
    assert summary["points"] == {"scored": 3, "possible": 6}
    assert summary["threat"] == {"count": 1, "right": 0, "points": {"scored": 0, "possible": 3}}


# ---------------------------------------------------------------------------
# The slow and the lost server
# ---------------------------------------------------------------------------


async def test_a_grade_after_the_limit_leaves_the_question_unscored(
    player: Player, graders: Graders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-6, server side: the request comes back within the limit, late, and the game goes on."""
    monkeypatch.setattr(sparring_service, "ANSWER_WAIT_LIMIT_MS", 500)
    game = await player.new_game()
    graders.open.clear()
    started = asyncio.get_running_loop().time()
    state = await player.answer(game, _FIRST)
    assert asyncio.get_running_loop().time() - started < 1.5
    assert (state["late"], state["threat"]) == (True, None)
    graders.open.set()
    state = await player.move(game, _FIRST)
    assert (state["late"], state["threat"]) == (True, None)
    assert state["points"] == {"scored": 0, "possible": 0}


async def test_a_client_that_stopped_waiting_voids_the_answer(player: Player) -> None:
    """The verdict was there in time for the server and not for the player."""
    game = await player.new_game()
    assert (await player.answer(game, _FIRST))["threat"]["result"] == "missed"
    state = await player.move(game, _FIRST, gave_up=True)
    assert (state["late"], state["points"]) == (True, {"scored": 0, "possible": 0})


async def test_a_lost_answer_comes_with_the_move(player: Player, test_engine) -> None:
    """Without live feedback it still counts; with it the player saw no verdict, so it does not."""
    await _allow_games(test_engine, player.user_id, 2)
    body = {"answer": {"kind": "arrow", "arrow_uci": KEY}}
    quiet = await player.new_game(live_feedback=False)
    await player.move(quiet, _FIRST, **body)
    await player.finish(quiet)
    assert (await player.summary(quiet))["points"] == {"scored": 3, "possible": 3}
    live = await player.new_game()
    state = await player.move(live, _FIRST, gave_up=True, **body)
    assert state["points"] == {"scored": 0, "possible": 0}


async def test_a_failed_grade_scores_nothing_and_the_game_goes_on(
    player: Player, graders: Graders
) -> None:
    graders.by_ply = {_FIRST: None}
    game = await player.new_game()
    state = await player.answer(game, _FIRST, KEY)
    assert (state["graded"], state["threat"], state["late"]) == (True, None, False)
    assert (await player.move(game, _FIRST))["points"] == {"scored": 0, "possible": 0}
    assert (await player.play_turn(game, _FIRST + 2))["points"] == {"scored": 3, "possible": 3}


async def test_turns_the_server_never_heard_of_cost_nothing(player: Player) -> None:
    """AC-7: the client played on without the server; the next request carries all moves."""
    game = await player.new_game()
    await player.play_turn(game, _FIRST)
    state = await player.play_turn(game, _FIRST + 6)
    assert state["points"] == {"scored": 6, "possible": 6}


async def test_a_grading_that_was_lost_starts_again(player: Player, graders: Graders) -> None:
    """A server restart loses the task, not the turn."""
    graders.open.clear()
    game = await player.new_game()
    asking = asyncio.create_task(player.turn(game, _FIRST))
    while not graders.asked:
        await asyncio.sleep(0.01)
    await sparring_live.stop()
    await asking
    graders.open.set()
    state = await player.answer(game, _FIRST, KEY)
    assert state["threat"]["result"] == "caught"
    assert len(graders.asked) == 2


async def test_every_request_of_a_game_reserves_engine_workers(
    player: Player, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(
        engine, "reserve_interactive", lambda workers, seconds: calls.append(workers)
    )
    game = await player.new_game()
    await player.play_turn(game, _FIRST)
    assert calls == [2, 2, 2, 2]


# ---------------------------------------------------------------------------
# Banking (D10)
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("no_minimum")
async def test_two_decided_turns_in_a_row_bank_the_points(player: Player, graders: Graders) -> None:
    graders.by_ply = {18: grade(cp=-900), 20: grade(mate=4), 22: grade(cp=0)}
    game = await player.new_game()
    await player.play_turn(game, 16)
    # The first decided turn still scores.
    assert (await player.play_turn(game, 18))["points"] == {"scored": 6, "possible": 6}
    state = await player.turn(game, 20)
    assert (state["banked"], state["routine"]) == ("decided", False)
    assert state["ask_critical"] is False
    # An answer to the question that was on the screen already does not count.
    state = await player.answer(game, 20, KEY)
    assert (state["threat"], state["points"]) == (None, {"scored": 6, "possible": 6})
    await player.move(game, 20)
    # It does not reopen.
    state = await player.turn(game, 22)
    assert (state["banked"], state["routine"]) == ("decided", False)
    assert [turn.ply for turn in await player.turns(game)] == [16, 18, 20]
    await player.finish(game)
    summary = await player.summary(game)
    assert (summary["banked"], summary["points"]) == ("decided", {"scored": 6, "possible": 6})


@pytest.mark.usefixtures("no_minimum")
async def test_another_bot_move_after_a_reload_lifts_the_bank_of_the_first_one(
    player: Player, graders: Graders
) -> None:
    """D-29: the position that banked the points never came on the board."""
    graders.by_ply = {16: grade(cp=900), 18: grade(cp=900)}
    game = await player.new_game()
    await player.play_turn(game, 16)
    assert (await player.turn(game, 18))["banked"] == "decided"
    graders.by_ply[18] = grade(cp=30)
    replaced = {"moves": [*GAME[:17], "a6a5"]}
    state = (await player.call("POST", f"{BASE}/games/{game}/turn", replaced)).json()
    assert (state["banked"], state["routine"], state["asks_threat"]) == (None, True, True)
    row = await player.row(game)
    assert (row.banked_at_ply, row.bank_reason) == (None, None)


@pytest.mark.usefixtures("no_minimum")
async def test_another_bot_move_after_a_reload_keeps_the_bank_of_an_earlier_turn(
    player: Player, graders: Graders
) -> None:
    graders.by_ply = {14: grade(cp=900), 16: grade(cp=900), 18: grade(cp=30)}
    game = await player.new_game()
    await player.play_turn(game, 14)
    # Its grade comes when the next turn is open already.
    graders.hold.add(16)
    slow = asyncio.create_task(player.move(game, 16, gave_up=True))
    await _until(lambda: (16, True) in graders.asked)
    assert (await player.turn(game, 18))["banked"] is None
    graders.released.set()
    await slow
    assert (await player.row(game)).banked_at_ply == 16
    replaced = {"moves": [*GAME[:17], "a6a5"]}
    state = (await player.call("POST", f"{BASE}/games/{game}/turn", replaced)).json()
    assert (state["banked"], state["routine"]) == ("decided", False)
    assert (await player.row(game)).banked_at_ply == 16


@pytest.mark.usefixtures("no_minimum")
async def test_a_bank_that_comes_while_the_summary_waits_is_in_it(
    player: Player, graders: Graders
) -> None:
    graders.by_ply = {16: grade(cp=900), 18: grade(cp=900)}
    graders.hold = {18}
    game = await player.new_game(live_feedback=False)
    await player.play_turn(game, 16)
    await player.play_turn(game, 18)
    await player.finish(game, plies=20, result="0-1")
    waiting = asyncio.create_task(player.summary(game))
    await asyncio.sleep(0.2)
    assert not waiting.done()
    graders.released.set()
    first = await waiting
    assert (first["banked"], first["points"]) == ("decided", {"scored": 3, "possible": 3})
    again = await player.summary(game)
    assert (again["banked"], again["points"]) == (first["banked"], first["points"])


@pytest.mark.parametrize("move", ["a1a1", "h2h5"])
async def test_a_move_that_is_none_or_illegal_is_refused(player: Player, move: str) -> None:
    game = await player.new_game()
    await player.turn(game, _FIRST)
    body = {"moves": GAME[:_FIRST], "move": move}
    assert (await player.call("POST", f"{BASE}/games/{game}/move", body)).status_code == 422


@pytest.mark.usefixtures("no_minimum")
async def test_one_decided_turn_is_not_enough_and_a_missing_grade_does_not_break_the_row(
    player: Player, graders: Graders
) -> None:
    graders.by_ply = {16: grade(cp=501), 18: grade(cp=500), 20: grade(cp=950), 22: None}
    graders.default = grade(cp=950)
    game = await player.new_game()
    for ply in (16, 18, 20, 22):
        state = await player.play_turn(game, ply)
        assert state["banked"] is None, ply
    assert (await player.turn(game, 24))["banked"] == "decided"


@pytest.mark.usefixtures("no_minimum")
async def test_a_won_ending_is_decided_long_before_the_mate_is_in_sight(
    player: Player, graders: Graders
) -> None:
    """D-88: the grades of rook and bishop against a bare king in the owner's game 111 on dev. With the
    bar at 8 the questions went on for seven more turns, to the mate."""
    graders.by_ply = {16: grade(cp=275), 18: grade(cp=556), 20: grade(cp=543)}
    game = await player.new_game()
    for ply in (16, 18):
        assert (await player.play_turn(game, ply))["banked"] is None, ply
    assert (await player.turn(game, 20))["banked"] == "decided"


async def test_a_game_decided_early_scores_up_to_the_minimum(
    player: Player, graders: Graders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-99: a quick win offers as many points as the minimum allows, and no more."""
    monkeypatch.setattr(sparring_live, "MIN_SCORED_TURNS_TO_BANK", 4)
    graders.default = grade(cp=900)
    game = await player.new_game()
    for ply in (16, 18, 20, 22):
        state = await player.play_turn(game, ply)
        assert (state["banked"], state["routine"]) == (None, True), ply
    state = await player.turn(game, 24)
    assert (state["banked"], state["routine"]) == ("decided", False)
    assert state["points"] == {"scored": 12, "possible": 12}


async def test_a_game_that_swings_back_before_the_minimum_is_not_banked(
    player: Player, graders: Graders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-99: only the last two turns count, not that the game was decided once."""
    monkeypatch.setattr(sparring_live, "MIN_SCORED_TURNS_TO_BANK", 3)
    graders.by_ply = {16: grade(cp=900), 18: grade(cp=900), 20: grade(cp=100), 24: grade(cp=900)}
    game = await player.new_game()
    for ply in (16, 18, 20, 22, 24):
        assert (await player.play_turn(game, ply))["banked"] is None, ply


async def test_the_points_are_banked_after_the_most_scored_turns(
    player: Player, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sparring_live, "MAX_SCORED_TURNS", 2)
    game = await player.new_game()
    await player.play_turn(game, 16)
    await player.play_turn(game, 18)
    state = await player.turn(game, 20)
    assert (state["banked"], state["points"]) == ("limit", {"scored": 6, "possible": 6})


# ---------------------------------------------------------------------------
# Moves, reloads, other people
# ---------------------------------------------------------------------------


async def test_a_reload_before_the_bots_move_was_shown_may_bring_another_one(
    player: Player,
) -> None:
    game = await player.new_game()
    await player.play_turn(game, _FIRST)
    path = f"{BASE}/games/{game}/turn"
    line = GAME[: _FIRST + 1]
    assert (await player.turn(game, _FIRST + 2))["graded"]
    other = await player.call("POST", path, {"moves": [*line, "c8b7"]})
    assert other.status_code == 200
    assert (await player.row(game)).moves.split()[-1] == "c8b7"
    assert [turn.ply for turn in await player.turns(game)] == [16, 18]
    # Once the player has answered, the bot's move stands.
    answer = {"moves": [*line, "c8b7"], "answer": {"kind": "none"}}
    assert (await player.call("POST", f"{BASE}/games/{game}/answer", answer)).status_code == 200
    changed = await player.call("POST", path, {"moves": GAME[: _FIRST + 2]})
    assert (changed.status_code, changed.json()["detail"]) == (409, "moves_differ")


async def test_a_reload_gets_the_turn_back_as_it_was(player: Player) -> None:
    """AC-13, server side."""
    game = await player.new_game()
    await player.answer(game, _FIRST, KEY)
    state = await player.turn(game, _FIRST)
    assert (state["answered"], state["moved"]) == (True, False)
    assert state["threat"]["result"] == "caught"
    assert state["points"] == {"scored": 3, "possible": 3}


async def test_a_move_sent_again_does_not_shorten_the_game(
    player: Player, graders: Graders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review: after an outage an old move comes again while the current turn is graded. The stored
    game lost its last moves, and the current move was graded on the old board."""
    seen: list[tuple[int, bool]] = []

    async def grade_move(
        board: chess.Board, move: chess.Move, position: PositionGrade, search: Any
    ) -> MoveGrade:
        seen.append((board.ply(), move in board.legal_moves))
        return MoveGrade(es_after=0.5, drop=0.0)

    monkeypatch.setattr(sparring_live, "grade_move", grade_move)
    game = await player.new_game()
    await player.play_turn(game, _FIRST)
    seen.clear()
    graders.open.clear()
    current = asyncio.create_task(player.move(game, 20, answer=answer_body(KEY), gave_up=True))
    await _until(lambda: len(graders.asked) == 2)
    again = asyncio.create_task(player.move(game, 18, answer=answer_body(KEY), gave_up=True))
    await _until(lambda: len(graders.asked) == 3)
    assert (await player.row(game)).moves.split() == GAME[:21]
    graders.open.set()
    await asyncio.gather(current, again)
    assert sorted(seen) == [(18, True), (20, True)]


async def test_an_old_move_that_is_not_the_games_is_refused(player: Player) -> None:
    game = await player.new_game()
    await player.turn(game, _FIRST)
    # With this position the server knows the move played at the turn before.
    await player.turn(game, 18)
    path = f"{BASE}/games/{game}"
    body = {"moves": GAME[:_FIRST], "move": "a2a4", "answer": answer_body(None)}
    refused = await player.call("POST", f"{path}/move", body)
    assert (refused.status_code, refused.json()["detail"]) == (409, "moves_differ")
    assert (await player.turn(game, 20))["routine"] is True


@pytest.mark.usefixtures("no_minimum")
async def test_a_grade_that_banks_late_takes_the_later_points_back(
    player: Player, graders: Graders
) -> None:
    """Review: the boards add the stored points up, so they have to say what the summary says."""
    graders.by_ply = {16: grade(cp=900), 18: grade(cp=900), 20: grade(cp=400)}
    game = await player.new_game()
    await player.play_turn(game, _FIRST)
    graders.hold.add(18)
    slow = asyncio.create_task(player.move(game, 18, gave_up=True))
    await _until(lambda: (18, True) in graders.asked)
    state = await player.play_turn(game, 20)
    assert (state["banked"], state["points"]["scored"]) == (None, 6)
    graders.hold.clear()
    graders.released.set()
    await slow
    assert (await player.row(game)).banked_at_ply == 18
    assert [turn.points_scored for turn in await player.turns(game)] == [3, 0, 0]
    await player.finish(game)
    assert (await player.summary(game))["points"]["scored"] == 3


async def test_an_unknown_game_reserves_no_engine_workers(
    player: Player, monkeypatch: pytest.MonkeyPatch
) -> None:
    reserved: list[tuple[int, float]] = []
    monkeypatch.setattr(engine, "reserve_interactive", lambda *args: reserved.append(args))
    unknown = "00000000-0000-4000-8000-000000000000"
    response = await player.call("POST", f"{BASE}/games/{unknown}/turn", {"moves": []})
    assert (response.status_code, reserved) == (404, [])


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("turn", {"moves": ["e2e5"]}),
        # Black to move: not the player's turn.
        ("turn", {"moves": GAME[:17]}),
        ("answer", {"moves": GAME[:16], "answer": {"kind": "arrow", "arrow_uci": "h7h1"}}),
        ("answer", {"moves": GAME[:16], "answer": {"kind": "arrow"}}),
        ("move", {"moves": GAME[:16], "move": "h2h5"}),
    ],
)
async def test_illegal_requests_are_refused(
    player: Player, path: str, body: dict[str, Any]
) -> None:
    game = await player.new_game()
    response = await player.call("POST", f"{BASE}/games/{game}/{path}", body)
    assert response.status_code == 422, response.text


async def test_another_users_game_is_not_found(player: Player, test_engine) -> None:
    game = await player.new_game()
    user_id, token = await register_user("sparring-other", beta=False, test_engine=test_engine)
    other = Player(test_engine, user_id, token)
    body = {"moves": GAME[:16]}
    assert (await other.call("POST", f"{BASE}/games/{game}/turn", body)).status_code == 404
    assert (await other.call("GET", f"{BASE}/games/{game}/summary")).status_code == 404


# ---------------------------------------------------------------------------
# After the game
# ---------------------------------------------------------------------------


async def test_the_summary_has_a_line_per_check(player: Player, graders: Graders) -> None:
    """AC-15, server side."""
    graders.by_ply = {18: grade(critical=True)}
    graders.drops = {GAME[20]: 0.3}
    game = await player.new_game()
    await player.play_turn(game, 16, SMALLER)
    await player.play_turn(game, 18)
    await player.play_turn(game, 20)
    game_id = await player.finish(game, result="0-1", how="checkmate")
    summary = await player.summary(game)
    assert (summary["status"], summary["outcome"], summary["pending"]) == ("finished", "loss", 0)
    assert summary["threat"] == {"count": 3, "right": 3, "points": {"scored": 7, "possible": 9}}
    assert summary["critical_guess"]["points"] == {"scored": 1, "possible": 1}
    assert summary["critical_move"]["points"] == {"scored": 2, "possible": 2}
    assert summary["safe_move"] == {"count": 3, "right": 2, "points": {"scored": -3, "possible": 0}}
    assert summary["points"] == {"scored": 7, "possible": 12}
    assert (await player.row(game)).game_id == game_id
    over = await player.call("POST", f"{BASE}/games/{game}/turn", {"moves": GAME[:22]})
    assert (over.status_code, over.json()["detail"]) == (409, "game_over")


async def _review(player: Player, game_id: int) -> list[dict[str, Any]]:
    response = await player.call("GET", f"{BASE}/review/{game_id}")
    assert response.status_code == 200, response.text
    return response.json()["turns"]


async def test_the_review_has_the_stored_threats(player: Player, graders: Graders) -> None:
    """AC-16, server side: also a threat that was too hard to ask for; none without a key."""
    graders.by_ply = {
        18: grade(verdict="none"),
        20: grade(verdict="unclear", unclear_reason="maia_cut"),
        22: grade(verdict="unclear"),
    }
    game = await player.new_game()
    for ply in (16, 18, 20, 22):
        await player.play_turn(game, ply)
    turns = await _review(player, await player.finish(game))
    assert [(t["ply"], t["threats"], t["smaller"]) for t in turns] == [
        (16, [KEY], [SMALLER]),
        (18, [], []),
        (20, [KEY], []),
        (22, [], []),
    ]


async def test_the_review_shows_the_answers_and_where_points_were_lost(
    player: Player, graders: Graders
) -> None:
    """D-70 to D-75, AC-24, AC-26, server side."""
    graders.by_ply = {18: grade(critical=True), 20: grade(verdict="none")}
    # 0.07: an inaccuracy. 0.3: a blunder.
    graders.drops = {GAME[18]: 0.07, GAME[22]: 0.3}
    game = await player.new_game(live_feedback=False)
    await player.play_turn(game, 14)
    await player.play_turn(game, 16, SMALLER)
    await player.play_turn(game, 18, ELSEWHERE, guessed_critical=False)
    await player.play_turn(game, 20, ELSEWHERE)
    await player.play_turn(game, 22)
    # Nothing is told before the game is over (AC-5).
    assert (await player.row(game)).game_id is None
    game_id = await player.finish(game)
    turns = await _review(player, game_id)

    points = [(t["points"]["scored"], t["points"]["possible"]) for t in turns]
    assert points == [(3, 3), (1, 3), (1, 6), (0, 1), (0, 3)]
    assert [t["threat"]["result"] for t in turns] == [
        "caught",
        "smaller_threat",
        "wrong_arrow",
        "false_alarm",
        "caught",
    ]
    # An arrow on a threat, also on a smaller one, is drawn as that threat.
    assert [t["wrong_arrow"] for t in turns] == [None, None, ELSEWHERE, ELSEWHERE, None]
    assert turns[2]["critical"] == {
        "one_critical": True,
        "correct": False,
        "points": {"scored": 0, "possible": 1},
    }
    assert turns[2]["move"] == {
        "is_blunder": False,
        "tier": "inaccuracy",
        "points": {"scored": 1, "possible": 2},
    }
    # D-90: the blunder took back the 3 points of the caught threat.
    assert turns[4]["threat"]["points"] == {"scored": 3, "possible": 3}
    assert (turns[4]["move"]["is_blunder"], turns[4]["move"]["points"]["scored"]) == (True, -3)
    for turn in turns:
        parts = [turn[part] for part in ("threat", "critical", "move") if turn[part] is not None]
        for value in ("scored", "possible"):
            assert sum(part["points"][value] for part in parts) == turn["points"][value]

    summary = await player.summary(game)
    assert summary["first_lost_ply"] == 16
    assert summary["points"]["scored"] == sum(scored for scored, _ in points)


async def test_the_review_has_the_score_of_the_result_dialog(
    player: Player, graders: Graders
) -> None:
    """D-78, AC-30: the same numbers in both places, and none for a check that was off."""
    graders.by_ply = {18: grade(critical=True)}
    game = await player.new_game(check_blunder=False)
    await player.play_turn(game, 16, SMALLER)
    await player.play_turn(game, 18)
    game_id = await player.finish(game, result="0-1", how="checkmate")
    response = await player.call("GET", f"{BASE}/review/{game_id}")
    score = response.json()["score"]
    summary = await player.summary(game)
    assert score == {key: summary[key] for key in score}
    assert score["threat"] == {"count": 2, "right": 2, "points": {"scored": 4, "possible": 6}}
    assert score["critical_guess"]["count"] == 1
    assert score["safe_move"] is None


@pytest.mark.parametrize("live_feedback", [True, False])
@pytest.mark.parametrize("check_threat", [True, False])
@pytest.mark.parametrize("check_blunder", [True, False])
@pytest.mark.parametrize("guessed", [None, True, False])
@pytest.mark.parametrize("result", [None, *(r for r in AnswerResult if r != AnswerResult.TIMEOUT)])
async def test_the_parts_of_a_review_add_up_to_its_points(
    result: AnswerResult | None,
    guessed: bool | None,
    check_blunder: bool,
    check_threat: bool,
    live_feedback: bool,
) -> None:
    """AC-26, for every combination of parts, also with a late grade and without a played move."""
    unclear = result == AnswerResult.ACCEPTED_UNCLEAR
    game = SparringGame(
        live_feedback=live_feedback, check_blunder=check_blunder, check_threat=check_threat
    )
    for drop in (None, 0.0, 0.07, 0.12, 0.3):
        for void in (False, True):
            turn = SparringTurn(
                ply=16,
                verdict=None if result is None else 1 if unclear else 2,
                threat_result=result,
                arrow_uci=None,
                key_ucis="",
                smaller_ucis="",
                answer_void=void,
                is_critical=True,
                guessed_critical=guessed,
                move_uci=None if drop is None else "a2a3",
                move_drop=drop,
            )
            if drop is None:
                # The guess is sent with the move.
                turn.guessed_critical = None
            review = sparring_service._review_of_turn(game, turn)
            parts = [part for part in (review.threat, review.critical, review.move) if part]
            points = [part.points for part in parts if part.points is not None]
            assert sum(p.scored for p in points) == review.points.scored
            assert sum(p.possible for p in points) == review.points.possible


@pytest.mark.usefixtures("no_minimum")
async def test_the_review_leaves_out_what_did_not_score(player: Player, graders: Graders) -> None:
    """D-71: nothing after banking scores. After a wrong answer the move is still judged (D-76)."""
    graders.by_ply = {18: grade(cp=900), 20: grade(cp=900), 22: grade(verdict="none", cp=900)}
    game = await player.new_game()
    await player.play_turn(game, 16, None)
    for ply in (18, 20, 22):
        await player.play_turn(game, ply)
    turns = {t["ply"]: t for t in await _review(player, await player.finish(game))}
    assert turns[16]["points"] == {"scored": 0, "possible": 3}
    assert turns[16]["move"]["points"] == {"scored": 0, "possible": 0}
    assert turns[18]["points"] == {"scored": 3, "possible": 3}
    # Banked: the threat still shows, without points.
    assert turns[20]["points"] == {"scored": 0, "possible": 0}
    assert (turns[20]["threats"], turns[20]["threat"]) == ([KEY], None)
    assert 22 not in turns


async def test_the_review_is_for_the_player_of_a_finished_sparring_game(
    player: Player, test_engine
) -> None:
    """AC-24: no other viewer, no other game. A regular bot game has no `sparring_games` row."""
    game = await player.new_game()
    await player.play_turn(game, 16)
    game_id = await player.finish(game)
    regular_id = await player.finish(str(uuid.uuid4()))
    assert len(await _review(player, game_id)) == 1
    assert await _review(player, regular_id) == []
    regular = await player.call("GET", f"{BASE}/review/{regular_id}")
    assert regular.json()["score"] is None
    user_id, token = await register_user("sparring-peek", beta=False, test_engine=test_engine)
    assert await _review(Player(test_engine, user_id, token), game_id) == []


async def test_a_game_without_lost_points_has_no_first_lost_turn(player: Player) -> None:
    game = await player.new_game()
    await player.play_turn(game, 16)
    await player.finish(game)
    assert (await player.summary(game))["first_lost_ply"] is None


async def _allow_games(test_engine, user_id: int, games: int) -> None:
    from tests.threat_check_api import set_train_settings

    await set_train_settings(test_engine, user_id, sparring_games_per_day=games)
