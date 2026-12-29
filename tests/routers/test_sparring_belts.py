"""Belts of Sparring over HTTP (Phase 291): when a win earns one, that it is judged once, late grades,
and what stays. Most games are written to the database as the live flow leaves them; two are played."""

from __future__ import annotations

import asyncio
import datetime
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.game import Game
from app.models.sparring import BELTS, SparringBelt, SparringGame, SparringTurn
from app.models.threat_check import AnswerKind, AnswerResult, QuestionVerdict
from app.services import sparring_live, sparring_service
from app.services.sparring_rules import BELT_GRADE_WAIT_S, SCORE_FULL_GAME_POINTS
from tests.blunder_check_seed import register_user
from tests.sparring_api import BASE, Graders, Player

pytestmark = pytest.mark.asyncio

_FULL_GAME = 20
# A game whose lost grade can start again.
_MOVES = "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7"
# Turns of the shared test game on which its threat arrow is legal.
_PLIES = range(16, 28, 2)


@pytest.fixture
def graders(monkeypatch: pytest.MonkeyPatch) -> Graders:
    stubs = Graders()
    for name in ("grade_turn", "grade_move", "grade_arrow"):
        monkeypatch.setattr(sparring_live, name, getattr(stubs, name))
    monkeypatch.setattr(sparring_live, "CRITICAL_DECOY_SHARE", 0.0)
    return stubs


async def _player(test_engine: Any) -> AsyncIterator[Player]:
    user_id, token = await register_user("belts", beta=False, test_engine=test_engine)
    yield Player(test_engine, user_id, token)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        for model in (SparringBelt, SparringGame, Game):
            await session.execute(delete(model).where(model.user_id == user_id))


@pytest_asyncio.fixture
async def player(test_engine, graders: Graders) -> AsyncIterator[Player]:
    async for one in _player(test_engine):
        yield one


@pytest_asyncio.fixture
async def other(test_engine, graders: Graders) -> AsyncIterator[Player]:
    async for one in _player(test_engine):
        yield one


async def _won(
    player: Player,
    right: int,
    possible: int = _FULL_GAME,
    *,
    ungraded: bool = False,
    minutes_ago: float = 0,
    **values: Any,
) -> str:
    """A finished game with one point for each turn; by default a win with all checks on."""
    now = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=minutes_ago)
    row = {
        "user_id": player.user_id,
        "game_uuid": str(uuid.uuid4()),
        "status": "finished",
        "outcome": "win",
        "session_date": now.date(),
        "goal_at_start": 3,
        "user_is_white": True,
        "persona_id": "wall-1400",
        "bot_rating": 1500,
        "tc_preset": "600+0",
        "check_threat": True,
        "check_critical": True,
        "check_blunder": True,
        "live_feedback": True,
        "counts_points": False,
        "counts_score": False,
        "started_at": now,
        "finished_at": now,
        **values,
    }
    maker = async_sessionmaker(player.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        game = SparringGame(**row)
        session.add(game)
        await session.flush()
        for i in range(possible):
            is_graded = not (ungraded and i == 0)
            is_right = i >= possible - right
            session.add(
                SparringTurn(
                    sparring_game_id=game.id,
                    ply=10 + 2 * i,
                    asks_threat=True,
                    graded_at=now if is_graded else None,
                    es=0.5 if is_graded else None,
                    verdict=int(QuestionVerdict.NONE) if is_graded else None,
                    answer=int(AnswerKind.NO_THREAT),
                    answered_at=now,
                    threat_result=int(
                        AnswerResult.CORRECT_NONE if is_right else AnswerResult.FALSE_ALARM
                    )
                    if is_graded
                    else None,
                )
            )
    return row["game_uuid"]


async def _belts(player: Player) -> list[dict[str, Any]]:
    response = await player.call("GET", f"{BASE}/belts")
    assert response.status_code == 200, response.text
    return response.json()["belts"]


async def _colours(player: Player) -> list[tuple[int, str]]:
    return [(belt["rung"], belt["belt"]) for belt in await _belts(player)]


async def test_one_win_earns_one_colour_even_with_a_perfect_score(player: Player) -> None:
    await _won(player, _FULL_GAME)
    assert await _belts(player) == [
        {"rung": 1400, "belt": "yellow", "score": 100, "celebrated": False}
    ]
    # Judged once: reading again gives nothing more.
    assert await _colours(player) == [(1400, "yellow")]
    await _won(player, _FULL_GAME)
    assert await _colours(player) == [(1400, "yellow"), (1400, "orange")]


async def test_every_colour_and_then_nothing_more(player: Player) -> None:
    for _ in BELTS:
        await _won(player, _FULL_GAME)
        await _belts(player)
    assert [belt for _, belt in await _colours(player)] == list(BELTS)
    last = await _won(player, _FULL_GAME)
    assert (await player.summary(last))["belt"] is None
    assert len(await _belts(player)) == len(BELTS)


async def test_the_next_colour_needs_its_own_score(player: Player) -> None:
    await _won(player, 12)
    await _belts(player)
    game = await _won(player, 12)
    assert (await player.summary(game))["belt"] == {
        "outcome": "too_low",
        "rung": 1400,
        "belt": "orange",
    }
    await _won(player, 13)
    assert await _colours(player) == [(1400, "yellow"), (1400, "orange")]


async def test_the_score_of_a_new_win_judges_the_older_ones_first(player: Player) -> None:
    """Judged the other way round, the older win was measured against orange and lost its belt for good."""
    await _won(player, 12, minutes_ago=5)
    newer = await _won(player, 13)
    assert (await player.summary(newer))["belt"] == {
        "outcome": "earned",
        "rung": 1400,
        "belt": "orange",
    }
    assert await _colours(player) == [(1400, "yellow"), (1400, "orange")]


async def test_a_win_that_waits_for_a_grade_holds_back_its_row_only(
    player: Player, graders: Graders
) -> None:
    graders.open.clear()
    older = await _won(player, 12, ungraded=True, minutes_ago=1, moves=_MOVES)
    newer = await _won(player, 13)
    await _won(player, 12, persona_id="wall-600")
    assert (await player.summary(newer))["belt"] is None
    assert await _colours(player) == [(600, "yellow")]

    maker = async_sessionmaker(player.test_engine, expire_on_commit=False)
    late = datetime.datetime.now(datetime.UTC) - datetime.timedelta(seconds=BELT_GRADE_WAIT_S + 1)
    async with maker() as session, session.begin():
        await session.execute(
            update(SparringGame).where(SparringGame.game_uuid == older).values(finished_at=late)
        )
    assert sorted(await _colours(player)) == [(600, "yellow"), (1400, "orange"), (1400, "yellow")]
    graders.open.set()
    await sparring_live.stop()


async def test_each_row_has_its_own_ladder(player: Player) -> None:
    await _won(player, 12)
    await _won(player, 12, persona_id="trickster-600")
    await _won(player, 20, persona_id="attacker-1400")
    assert sorted(await _colours(player)) == [(600, "yellow"), (1400, "orange"), (1400, "yellow")]


@pytest.mark.parametrize(
    ("possible", "values", "outcome"),
    [
        (_FULL_GAME, {"outcome": "loss"}, None),
        (_FULL_GAME, {"outcome": "draw"}, None),
        (_FULL_GAME, {"persona_id": "nobody-1400"}, None),
        (SCORE_FULL_GAME_POINTS - 1, {}, "too_short"),
        (_FULL_GAME, {"check_critical": False}, "checks_off"),
    ],
)
async def test_games_that_earn_no_belt(
    player: Player, possible: int, values: dict[str, Any], outcome: str | None
) -> None:
    game = await _won(player, possible, possible, **values)
    belt = (await player.summary(game))["belt"]
    assert (belt and belt["outcome"]) == outcome
    assert await _belts(player) == []


async def test_a_weak_bot_and_no_rating_count(player: Player) -> None:
    """AC-5: the leaderboards' rating rule is not the belts'."""
    await _won(player, 20, bot_rating=750, persona_id="wall-600", player_rating=2200)
    await _won(player, 20, player_rating=None)
    assert sorted(await _colours(player)) == [(600, "yellow"), (1400, "yellow")]


async def test_a_played_win_has_its_belt_in_the_summary(player: Player) -> None:
    game = await player.new_game()
    for ply in _PLIES:
        await player.play_turn(game, ply)
    await player.finish(game, plies=28)
    summary = await player.summary(game)
    assert summary["points"] == {"scored": 18, "possible": 18}
    assert summary["belt"] == {"outcome": "earned", "rung": 1400, "belt": "yellow"}
    # The same answer when it is read again, and no second belt.
    assert (await player.summary(game))["belt"] == summary["belt"]
    assert len(await _belts(player)) == 1


async def test_reading_at_the_same_time_gives_one_belt(player: Player) -> None:
    game = await _won(player, _FULL_GAME)
    await asyncio.gather(*(_belts(player) for _ in range(3)), player.summary(game))
    assert await _colours(player) == [(1400, "yellow")]


async def test_a_late_grade_holds_the_belt_back_until_it_is_there(
    player: Player, graders: Graders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-3, and D-02: the score is not read again after the grade arrived."""
    monkeypatch.setattr(sparring_service, "SUMMARY_WAIT_SECONDS", 0.01)
    monkeypatch.setattr(sparring_service, "GRADE_WAIT_SECONDS", 0.01)
    monkeypatch.setattr(sparring_service, "ANSWER_WAIT_LIMIT_MS", 5_000)
    game = await player.new_game()
    *early, last = _PLIES
    for ply in early:
        await player.play_turn(game, ply)
    graders.hold = {last}
    await player.turn(game, last)
    await player.move(game, last)
    await player.finish(game, plies=28)
    summary = await player.summary(game)
    assert (summary["pending"], summary["belt"]) == (1, None)
    assert await _belts(player) == []

    graders.released.set()
    turn_id = (await player.turns(game))[-1].id
    await sparring_live.wait_for_turns([turn_id], 5)
    assert await _colours(player) == [(1400, "yellow")]


async def test_a_grade_that_was_lost_starts_again_and_never_blocks_for_good(
    player: Player, graders: Graders
) -> None:
    graders.open.clear()
    await _won(player, 19, ungraded=True, moves=_MOVES)
    assert await _belts(player) == []
    async with asyncio.timeout(5):
        while not graders.asked:
            await asyncio.sleep(0.01)
    old = BELT_GRADE_WAIT_S / 60 + 1
    await _won(player, 19, ungraded=True, minutes_ago=old, persona_id="wall-800")
    # Judged without the turn that has no grade: 19 of 19.
    assert [(b["rung"], b["score"]) for b in await _belts(player)] == [(800, 100)]
    graders.open.set()
    await sparring_live.stop()


async def test_a_belt_stays_when_its_game_goes(player: Player) -> None:
    game = await _won(player, _FULL_GAME)
    await _belts(player)
    maker = async_sessionmaker(player.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(delete(SparringGame).where(SparringGame.game_uuid == game))
    assert await _colours(player) == [(1400, "yellow")]


async def test_a_seen_belt_is_marked_once_and_only_the_players_own(
    player: Player, other: Player
) -> None:
    for one in (player, other):
        await _won(one, 20)
        await _won(one, 20, persona_id="wall-600")
        await _belts(one)
    body = {"belts": [{"rung": 600, "belt": "yellow"}, {"rung": 1800, "belt": "black"}]}
    response = await player.call("POST", f"{BASE}/belts/celebrate", body)
    assert response.status_code == 204
    seen = {belt["rung"]: belt["celebrated"] for belt in await _belts(player)}
    assert seen == {600: True, 1400: False}
    assert not any(belt["celebrated"] for belt in await _belts(other))

    maker = async_sessionmaker(player.test_engine, expire_on_commit=False)
    stmt = select(SparringBelt.celebrated_at).where(
        SparringBelt.user_id == player.user_id, SparringBelt.rung == 600
    )
    async with maker() as session:
        first = (await session.execute(stmt)).scalar_one()
    await player.call("POST", f"{BASE}/belts/celebrate", body)
    async with maker() as session:
        assert (await session.execute(stmt)).scalar_one() == first


async def test_the_belt_requests_need_an_account_and_known_belts(player: Player) -> None:
    for unknown in ({"rung": 600, "belt": "pink"}, {"rung": 70_000, "belt": "yellow"}):
        response = await player.call("POST", f"{BASE}/belts/celebrate", {"belts": [unknown]})
        assert response.status_code == 422
    nothing = await player.call("POST", f"{BASE}/belts/celebrate", {"belts": []})
    assert nothing.status_code == 204
    stranger = Player(player.test_engine, 0, "x")
    assert (await stranger.call("GET", f"{BASE}/belts")).status_code == 401


async def test_a_change_of_the_scoring_takes_no_belt_away(player: Player) -> None:
    """The result is worked out by the rules of the day; an earned belt is stored."""
    game = await _won(player, _FULL_GAME)
    await _belts(player)
    maker = async_sessionmaker(player.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(SparringTurn)
            .where(
                SparringTurn.sparring_game_id
                == select(SparringGame.id).where(SparringGame.game_uuid == game).scalar_subquery()
            )
            .values(threat_result=int(AnswerResult.FALSE_ALARM))
        )
    summary = await player.summary(game)
    assert summary["points"]["scored"] == 0
    assert summary["belt"]["outcome"] == "earned"
    assert await _colours(player) == [(1400, "yellow")]
