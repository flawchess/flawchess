"""The Sparring queries of the activity dashboard (app/services/activity_sparring.py).

The rows sit on far-future days of their own, so no other test's rows land in the range; still, every
count is a difference to a reading before the rows were there.
"""

import datetime
import typing
import uuid
from collections import Counter
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.models.bot_game_settings import BotGameSettings
from app.models.game import Game
from app.models.sparring import SparringGame, SparringTurn
from app.models.threat_check import AnswerKind, AnswerResult, QuestionVerdict
from app.models.user import User
from app.services import activity_queries
from app.services import activity_sparring as queries
from app.services import sparring_live

_DAY = datetime.date(2031, 5, 10)
_NEXT_DAY = datetime.date(2031, 5, 11)
_TODAY = datetime.date(2031, 5, 12)
_END = datetime.date(2031, 5, 20)
_AFTER_END = datetime.date(2031, 5, 21)
_NOW = datetime.datetime(2031, 5, 10, 12, tzinfo=datetime.UTC)

THREAT, NONE, UNCLEAR = QuestionVerdict.THREAT, QuestionVerdict.NONE, QuestionVerdict.UNCLEAR


class Seeder:
    """Users and games of one test; the users' deletion takes the games along."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self.maker = async_sessionmaker(engine, expire_on_commit=False)
        self.users: list[int] = []

    async def user(self) -> int:
        async with self.maker() as session, session.begin():
            user = User(email=f"act-spar-{uuid.uuid4()}@example.com", hashed_password="x")
            session.add(user)
            await session.flush()
            self.users.append(user.id)
            return user.id

    async def game(
        self,
        user_id: int,
        day: datetime.date = _DAY,
        *,
        outcome: str | None = None,
        turns: typing.Sequence[SparringTurn] = (),
        **values: typing.Any,
    ) -> None:
        """An open game, or with an `outcome` a finished one that counts to the goal."""
        row = {
            "user_id": user_id,
            "game_uuid": str(uuid.uuid4()),
            "status": "open" if outcome is None else "finished",
            "outcome": outcome,
            "counts_to_goal": outcome is not None,
            "finished_at": None if outcome is None else _NOW,
            "session_date": day,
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
            "started_at": _NOW,
            **values,
        }
        async with self.maker() as session, session.begin():
            game = SparringGame(**row)
            session.add(game)
            await session.flush()
            for i, turn in enumerate(turns):
                turn.sparring_game_id = game.id
                turn.ply = 10 + 2 * i
                turn.asks_threat = turn.verdict is not None
                turn.graded_at = _NOW
                turn.answered_at = _NOW
                turn.answer_void = bool(turn.answer_void)
                sparring_live.settle(game, turn)
                session.add(turn)


@pytest_asyncio.fixture
async def seed(test_engine: AsyncEngine) -> AsyncIterator[Seeder]:
    seeder = Seeder(test_engine)
    yield seeder
    async with seeder.maker() as session, session.begin():
        await session.execute(delete(User).where(User.id.in_(seeder.users)))


def _turn(
    verdict: QuestionVerdict | None = None,
    result: AnswerResult | None = None,
    *,
    arrow: str | None = None,
    **values: typing.Any,
) -> SparringTurn:
    answer = AnswerKind.NO_THREAT if arrow is None else AnswerKind.ARROW
    return SparringTurn(
        verdict=None if verdict is None else int(verdict),
        threat_result=None if result is None else int(result),
        answer=None if result is None else int(answer),
        arrow_uci=arrow,
        key_ucis=values.pop("key_ucis", ""),
        **values,
    )


def _delta(after: list[typing.Any], before: list[typing.Any]) -> list[int]:
    return [a - b for a, b in zip(after, before, strict=True)]


@pytest.mark.asyncio
async def test_sessions_by_outcome(seed: Seeder) -> None:
    """An open game of an older day is abandoned, and so is a game resigned too early to count."""

    async def read() -> dict[str, list[int]]:
        async with seed.engine.connect() as conn:
            rows = await queries.fetch_sparring_sessions(conn, _DAY, _END, today=_TODAY)
        found = {row[0]: row[1:] for row in rows}
        return {d.isoformat(): found.get(d.isoformat(), [0] * 7) for d in (_DAY, _NEXT_DAY)}

    before = await read()
    one, two = await seed.user(), await seed.user()
    await seed.game(one, outcome="win")
    await seed.game(one, outcome="draw")
    await seed.game(one, outcome="loss")
    await seed.game(one, outcome="loss", counts_to_goal=False)
    await seed.game(one, status="abandoned")
    await seed.game(one)
    await seed.game(two, _NEXT_DAY)
    await seed.game(two, _AFTER_END, status="abandoned")
    after = await read()

    # [games, users, completed, abandoned, open, wins, draws]
    old, new = _DAY.isoformat(), _NEXT_DAY.isoformat()
    assert _delta(after[old], before[old]) == [6, 1, 3, 3, 0, 1, 1]
    assert _delta(after[new], before[new]) == [1, 1, 0, 0, 1, 0, 0]


@pytest.mark.asyncio
async def test_return_follows_the_players_who_started_in_the_window(seed: Seeder) -> None:
    async def read(start: datetime.date = _DAY) -> list[int]:
        async with seed.engine.connect() as conn:
            result = await queries.fetch_sparring_return(conn, start, _END, today=_TODAY)
        return [result[k] for k in ("players", "completed_first", "eligible", "returned")]

    before, before_later = await read(), await read(_NEXT_DAY)
    back, same_day, new_today = [await seed.user() for _ in range(3)]
    await seed.game(back, outcome="win")
    await seed.game(back, _AFTER_END)  # a return after the window still counts
    await seed.game(same_day, status="abandoned")
    await seed.game(same_day, outcome="win")  # the second game, on the same day
    await seed.game(new_today, _TODAY, outcome="loss")

    assert _delta(await read(), before) == [3, 2, 2, 1]
    # `back` and `same_day` started before this window, whatever they played in it.
    assert _delta(await read(_NEXT_DAY), before_later) == [1, 1, 0, 0]


def _every_kind_of_turn() -> list[SparringTurn]:
    result = AnswerResult
    return [
        _turn(THREAT, result.CAUGHT, arrow="e7e5", move_drop=0.0),
        _turn(THREAT, result.SMALLER_THREAT, arrow="e7e5", move_drop=0.01),
        _turn(THREAT, result.MISSED, move_drop=0.12),
        # A blunder takes the turn's points back.
        _turn(NONE, result.CORRECT_NONE, move_drop=0.4),
        _turn(NONE, result.FALSE_ALARM, arrow="e7e5"),
        _turn(UNCLEAR, result.ACCEPTED_UNCLEAR, unclear_reason="maia_cut"),
        # A hidden threat that was found pays 3 of 3 (D-77); a capped search does not.
        _turn(
            UNCLEAR,
            result.ACCEPTED_UNCLEAR,
            arrow="e7e8q",
            key_ucis="a1a2 e7e8n",
            unclear_reason="maia_cut",
        ),
        _turn(
            UNCLEAR,
            result.ACCEPTED_UNCLEAR,
            arrow="e7e5",
            key_ucis="e7e5",
            unclear_reason="node_cap",
        ),
        # The grade came too late: not scored.
        _turn(THREAT, result.MISSED, answer_void=True),
        _turn(is_critical=True, guessed_critical=True, move_drop=0.0),
        _turn(is_critical=True, guessed_critical=False, move_drop=0.07),
        _turn(is_critical=False, guessed_critical=True, move_drop=0.02),
        _turn(NONE, result.CORRECT_NONE, is_critical=False, guessed_critical=False, move_drop=0.0),
    ]


@pytest.mark.asyncio
async def test_checks_split_the_points_by_question_type(seed: Seeder) -> None:
    async def read() -> Counter[tuple[str, int]]:
        async with seed.engine.connect() as conn:
            rows = await queries.fetch_sparring_checks(conn, _DAY, _END)
        return Counter(
            {
                (row[1], i): v
                for row in rows
                if row[0] == _DAY.isoformat()
                for i, v in enumerate(row[2:])
            }
        )

    before = await read()
    user = await seed.user()
    await seed.game(user, outcome="win", turns=_every_kind_of_turn())
    # Banked from ply 12 on: only the first turn is left.
    banked = [_turn(THREAT, AnswerResult.CAUGHT, arrow="e7e5") for _ in range(3)]
    await seed.game(user, outcome="win", banked_at_ply=12, bank_reason="decided", turns=banked)
    # Without the threat check a safe move earns its own point.
    await seed.game(user, outcome="win", check_threat=False, turns=[_turn(move_drop=0.0)])
    after = await read()

    def of(kind: str) -> list[int]:
        return [after[(kind, i)] - before[(kind, i)] for i in range(5)]

    # [count, full, part, scored, possible]
    assert of("threat") == [4, 2, 1, 7, 12]
    assert of("no_threat") == [3, 2, 0, 2, 3]
    assert of("unclear") == [3, 3, 0, 5, 5]
    assert of("one_critical") == [2, 1, 0, 1, 2]
    assert of("several_good") == [2, 1, 0, 1, 2]
    assert of("critical_move") == [2, 1, 1, 3, 4]
    # Nine judged moves, one of them a blunder: it lost 1 point and made the turn count 3.
    assert of("move") == [9, 8, 0, 0, 3]

    # The parts add up to the points the mode stored on the turns.
    async with seed.maker() as session:
        stored = (
            await session.execute(
                select(SparringTurn.points_scored, SparringTurn.points_possible)
                .join(SparringGame, SparringGame.id == SparringTurn.sparring_game_id)
                .where(SparringGame.user_id == user)
            )
        ).all()
    kinds = (
        "threat",
        "no_threat",
        "unclear",
        "one_critical",
        "several_good",
        "critical_move",
        "move",
    )
    assert sum(of(k)[3] for k in kinds) == sum(row[0] for row in stored)
    assert sum(of(k)[4] for k in kinds) == sum(row[1] for row in stored)


def _score(right: int, possible: int) -> list[SparringTurn]:
    """Turns worth one point each."""
    return [
        _turn(NONE, AnswerResult.CORRECT_NONE)
        if i < right
        else _turn(NONE, AnswerResult.FALSE_ALARM, arrow="e7e5")
        for i in range(possible)
    ]


@pytest.mark.asyncio
async def test_game_scores_spread_over_the_belts(seed: Seeder) -> None:
    async def read() -> dict[str, list[int]]:
        async with seed.engine.connect() as conn:
            rows = await queries.fetch_sparring_game_scores(conn, _DAY, _END)
        return {row[0]: row[2:] for row in rows}

    before = await read()
    user = await seed.user()
    await seed.game(user, outcome="loss", turns=_score(11, 20))  # 55%
    await seed.game(user, outcome="win", turns=_score(12, 20))  # 60%, the threshold itself
    await seed.game(user, outcome="draw", turns=_score(12, 19))  # 63%
    await seed.game(user, outcome="win", turns=_score(20, 20))
    # Left out: too short, a check off, not finished.
    await seed.game(user, outcome="win", turns=_score(10, 10))
    await seed.game(user, outcome="win", check_critical=False, turns=_score(20, 20))
    await seed.game(user, turns=_score(20, 20))
    after = await read()

    # [games, wins, draws]
    assert list(after)[:2] == ["white", "yellow"]
    delta = {belt: _delta(after[belt], before[belt]) for belt in after}
    assert {belt: row for belt, row in delta.items() if any(row)} == {
        "white": [1, 0, 0],
        "yellow": [2, 1, 1],
        "black": [1, 1, 0],
    }


@pytest.mark.asyncio
async def test_switches_count_games_and_players(seed: Seeder) -> None:
    async def read() -> dict[str, list[int]]:
        async with seed.engine.connect() as conn:
            rows = await queries.fetch_sparring_switches(conn, _DAY, _END)
        return {row[0]: row[1:] for row in rows}

    before = await read()
    one, two = await seed.user(), await seed.user()
    await seed.game(one, outcome="win", check_critical=False)
    await seed.game(one, outcome="win", check_critical=False, live_feedback=False)
    await seed.game(two, outcome="win")
    after = await read()

    assert {key: _delta(after[key], before[key]) for key in after} == {
        "check_threat": [3, 0, 0],
        "check_critical": [3, 2, 1],
        "check_blunder": [3, 0, 0],
        "live_feedback": [3, 1, 1],
    }


async def _bot_game(seed: Seeder, user_id: int, result: str, elo: int) -> int:
    """A stored bot game of the user as White, as the end of a game writes it."""
    async with seed.maker() as session, session.begin():
        game = Game(
            user_id=user_id,
            platform="flawchess",
            platform_game_id=str(uuid.uuid4()),
            pgn=f"1. e4 e5 {result}",
            result=result,
            user_color="white",
            rated=False,
            is_computer_game=True,
            played_at=_NOW,
        )
        session.add(game)
        await session.flush()
        session.add(
            BotGameSettings(
                game_id=game.id, nominal_elo=elo, play_style_blend=0.5, tc_preset="600+0"
            )
        )
        return game.id


@pytest.mark.asyncio
async def test_bot_games_keep_sparring_apart(seed: Seeder) -> None:
    """Sparring games are counted on their own; results and ratings are the regular games'."""
    elo, sparring_elo = 1111, 2222

    async def read() -> tuple[list[list[typing.Any]], list[list[int]]]:
        async with seed.engine.connect() as conn:
            return (
                await activity_queries.fetch_bot_games(conn, _DAY, _DAY),
                await activity_queries.fetch_elo(conn, _DAY, _DAY),
            )

    assert await read() == ([], [])
    one, two = await seed.user(), await seed.user()
    enough = activity_queries.MIN_GAMES_PER_ELO
    for i in range(enough):
        await _bot_game(seed, one, "1-0" if i == 0 else "1/2-1/2" if i == 1 else "0-1", elo)
    for i in range(enough):
        game_id = await _bot_game(seed, two, "1-0", elo if i == 0 else sparring_elo)
        await seed.game(two, outcome="win", game_id=game_id)
    days, ladder = await read()

    # [day, games, users, avg_elo, human_wins, draws, sparring]
    assert days == [[_DAY.isoformat(), 2 * enough, 2, elo, 1, 1, enough]]
    # The rating only Sparring games were played at has no bar.
    assert ladder == [[elo, enough, 1, 1]]
