"""Sparring as a Train mode (Phase 288): the daily goal, streak, Train page, boards and medals."""

from __future__ import annotations

import datetime
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.game import Game
from app.models.sparring import SparringBelt, SparringGame
from app.models.train_settings import TrainSettings
from app.models.train_weekly_standing import TrainWeeklyFinalization, TrainWeeklyStanding
from app.models.user import User
from app.models.user_rating_anchors import TimeControlBucket, UserRatingAnchor
from app.repositories.train_leaderboard_repository import fetch_week_sparring_aggregates
from app.repositories.user_rating_anchors_repository import RatingAnchorRow
from app.services import sparring_live, train_medals
from app.services.guest_cleanup_service import _purge_guest
from app.services.sparring_rating import PlayerRating, not_ranked_reason, rating_from_anchors
from app.services.sparring_service import resigned_too_early
from app.services.threat_check_rules import THREAT_MAIA_DEFAULT_ELO
from tests.blunder_check_seed import register_user
from tests.sparring_api import BASE, Graders, Player, utc
from tests.threat_check_api import Clock, read_train_settings, set_train_settings

pytestmark = pytest.mark.asyncio

NewPlayer = Callable[..., Awaitable[Player]]


@pytest.fixture
def graders(monkeypatch: pytest.MonkeyPatch) -> Graders:
    stubs = Graders()
    for name in ("grade_turn", "grade_move", "grade_arrow"):
        monkeypatch.setattr(sparring_live, name, getattr(stubs, name))
    monkeypatch.setattr(sparring_live, "CRITICAL_DECOY_SHARE", 0.0)
    return stubs


@pytest_asyncio.fixture
async def new_player(test_engine, graders: Graders) -> AsyncIterator[NewPlayer]:
    ids: list[int] = []
    maker = async_sessionmaker(test_engine, expire_on_commit=False)

    async def make(*, rating: int | None = None, guest: bool = False, goal: int = 1) -> Player:
        user_id, token = await register_user(
            "sparring-day", beta=False, guest=guest, test_engine=test_engine
        )
        ids.append(user_id)
        # Sparring alone, so that no other mode can complete a day.
        await set_train_settings(
            test_engine,
            user_id,
            puzzles_per_session=0,
            blunder_check_per_session=0,
            threat_check_per_session=0,
            sparring_games_per_day=goal,
        )
        if rating is not None:
            await _anchor(test_engine, user_id, "rapid", rating)
        return Player(test_engine, user_id, token)

    yield make
    async with maker() as session, session.begin():
        await session.execute(delete(SparringGame).where(SparringGame.user_id.in_(ids)))
        await session.execute(delete(Game).where(Game.user_id.in_(ids)))
        await session.execute(
            delete(TrainWeeklyStanding).where(TrainWeeklyStanding.user_id.in_(ids))
        )
        await session.execute(delete(TrainSettings).where(TrainSettings.user_id.in_(ids)))
        # Hidden, so that a leftover turn can never show on another test's board.
        await session.execute(update(User).where(User.id.in_(ids)).values(leaderboard_hidden=True))


async def _anchor(test_engine, user_id: int, bucket: str, rating: int, games: int = 50) -> None:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        session.add(
            UserRatingAnchor(
                user_id=user_id,
                time_control_bucket=bucket,
                anchor_rating=rating,
                n_chesscom_games=0,
                n_lichess_games=games,
                lichess_median_native=rating,
            )
        )


async def _progress(player: Player) -> dict[str, Any]:
    response = await player.call("GET", "/api/train/progress")
    assert response.status_code == 200, response.text
    return response.json()


async def _set_goal(player: Player, goal: int) -> None:
    current = (await player.call("GET", "/api/train/settings")).json()
    keep = ("timezone", "weekday_mask", "puzzles_per_session", "reminder_enabled", "reminder_hour")
    body = {key: current[key] for key in keep} | {
        "reminder_intent_at": None,
        "sparring_games_per_day": goal,
    }
    response = await player.call("PUT", "/api/train/settings", body)
    assert response.status_code == 200, response.text


async def _play(player: Player, *, turns: int = 1, **finish: Any) -> str:
    """A finished game with `turns` scored turns, 3 of 3 points each."""
    game = await player.new_game()
    for ply in range(16, 16 + 2 * turns, 2):
        await player.play_turn(game, ply)
    await player.finish(game, **finish)
    return game


# ---------------------------------------------------------------------------
# The goal, the slots and the streak (D7)
# ---------------------------------------------------------------------------


async def test_one_finished_game_completes_the_day(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player()
    before = await _progress(player)
    row = before["modes"]["sparring"]
    assert (row["state"], row["remaining"], row["pending"]) == ("pending", 1, 1)
    assert (before["day_complete"], before["pending_count"]) == (False, 1)
    game = await player.new_game()
    assert (await _progress(player))["modes"]["sparring"]["state"] == "in_progress"
    await player.play_turn(game, 16)
    await player.finish(game)
    after = await _progress(player)
    assert (after["day_complete"], after["pending_count"]) == (True, 0)
    assert after["session_streak_count"] == before["session_streak_count"] + 1
    row = after["modes"]["sparring"]
    assert (row["state"], row["points_today"], row["games_counted"]) == ("done", 3, 1)
    summary = await player.summary(game)
    assert summary["day"] == {"goal": 1, "counted": 1, "slots_used": 1, "completed": True}


async def test_the_goal_is_also_the_most_games_a_day(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player()
    await _play(player)
    refused = await player.start()
    assert (refused.status_code, refused.json()["detail"]) == (409, "daily_limit")
    clock.advance(24 * 3600)
    assert (await player.start()).status_code == 200


async def test_the_goal_can_be_raised_and_the_complete_day_stays_complete(
    new_player: NewPlayer, clock: Clock
) -> None:
    player = await new_player()
    await _play(player)
    streak = (await _progress(player))["session_streak_count"]
    await _set_goal(player, 3)
    progress = await _progress(player)
    assert progress["day_complete"] is True
    assert (progress["modes"]["sparring"]["state"], progress["pending_count"]) == ("done", 0)
    await _play(player)
    await _play(player)
    assert (await player.start()).status_code == 409
    # Two more games of the same day credit nothing.
    assert (await _progress(player))["session_streak_count"] == streak


async def test_a_goal_of_two_needs_two_games(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player(goal=2)
    await _play(player)
    progress = await _progress(player)
    assert (progress["day_complete"], progress["modes"]["sparring"]["remaining"]) == (False, 1)
    await _play(player)
    assert (await _progress(player))["day_complete"] is True


async def test_a_goal_lowered_to_the_games_played_completes_the_day(
    new_player: NewPlayer, clock: Clock
) -> None:
    player = await new_player(goal=2)
    await _play(player)
    streak = (await _progress(player))["session_streak_count"]
    await _set_goal(player, 1)
    progress = await _progress(player)
    assert progress["day_complete"] is True
    assert progress["session_streak_count"] == streak + 1


async def test_a_game_resigned_before_move_ten_uses_a_slot_only(
    new_player: NewPlayer, clock: Clock
) -> None:
    player = await new_player()
    game = await player.new_game()
    await player.play_turn(game, 16)
    # White resigns at move 9.
    await player.finish(game, plies=16, result="0-1")
    assert (await player.row(game)).counts_to_goal is False
    progress = await _progress(player)
    assert progress["day_complete"] is False
    # Nothing left to do today: the badge must not ask for a game that cannot be started.
    assert (progress["modes"]["sparring"]["remaining"], progress["pending_count"]) == (0, 0)
    assert (await player.start()).status_code == 409


async def _resign_early(player: Player) -> None:
    game = await player.new_game()
    await player.play_turn(game, 16)
    await player.finish(game, plies=16, result="0-1")


async def test_a_raised_goal_gives_the_slot_of_an_early_resignation_back(
    new_player: NewPlayer, clock: Clock
) -> None:
    """D-51 (owner): the raised goal could not be reached, one of its slots was gone."""
    player = await new_player()
    await _resign_early(player)
    await _set_goal(player, 2)
    progress = await _progress(player)
    assert (progress["modes"]["sparring"]["remaining"], progress["pending_count"]) == (2, 2)
    await _play(player)
    await _play(player)
    assert (await _progress(player))["day_complete"] is True
    assert (await player.start()).status_code == 409


async def test_lowering_and_raising_the_goal_again_gives_no_slot_back(
    new_player: NewPlayer, clock: Clock
) -> None:
    """D-51: the goal has to be higher than the one the game was started under, otherwise the slider
    would hand out games without end."""
    player = await new_player(goal=2)
    await _resign_early(player)
    await _set_goal(player, 1)
    await _set_goal(player, 2)
    assert (await _progress(player))["modes"]["sparring"]["remaining"] == 1
    await _play(player)
    assert (await player.start()).status_code == 409


async def test_a_raised_goal_gives_no_slot_back_for_a_game_that_was_left(
    new_player: NewPlayer, clock: Clock
) -> None:
    """D-38 stays: leaving a game for a new one is no resignation."""
    player = await new_player(goal=2)
    await player.new_game()
    await player.new_game()
    await _set_goal(player, 3)
    assert (await _progress(player))["modes"]["sparring"]["remaining"] == 1


@pytest.mark.parametrize(
    ("outcome", "how", "plies", "early"),
    [
        ("loss", "resignation", 17, True),
        ("loss", "resignation", 18, False),
        # The bot resigned, or the game was simply short.
        ("win", "resignation", 10, False),
        ("loss", "checkmate", 7, False),
        ("draw", "draw", 12, False),
    ],
)
async def test_what_counts_as_resigned_too_early(
    outcome: Any, how: Any, plies: int, early: bool
) -> None:
    assert resigned_too_early(outcome, how, plies) is early


async def test_starting_a_new_game_ends_the_unfinished_one(
    new_player: NewPlayer, clock: Clock
) -> None:
    player = await new_player(goal=2)
    left = await player.new_game()
    await player.play_turn(left, 16)
    await _play(player)
    row = await player.row(left)
    assert (row.status, row.counts_to_goal) == ("abandoned", False)
    assert (await _progress(player))["day_complete"] is False
    # It ended offline after all: its store request arrives late and counts.
    await player.finish(left)
    assert (await player.row(left)).status == "finished"
    assert (await _progress(player))["day_complete"] is True


async def test_a_game_belongs_to_the_day_it_started(new_player: NewPlayer, clock: Clock) -> None:
    """Played over midnight: the day before is credited, the new day is still open."""
    player = await new_player()
    clock.now = utc(4, 23)
    game = await player.new_game()
    await player.play_turn(game, 16)
    clock.now = utc(5, 1)
    await player.finish(game)
    progress = await _progress(player)
    assert (progress["session_streak_count"], progress["day_complete"]) == (1, False)
    assert (await player.start()).status_code == 200


async def test_the_same_start_twice_uses_one_slot(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player()
    first = await player.start()
    again = await player.start(game_uuid=first.json()["game_uuid"])
    assert again.status_code == 200
    assert again.json()["day"]["slots_used"] == 1


async def test_storing_twice_credits_once(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player()
    game = await _play(player)
    streak = (await _progress(player))["session_streak_count"]
    await player.finish(game)
    assert (await _progress(player))["session_streak_count"] == streak


async def test_a_mode_switched_off_starts_no_game(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player()
    await set_train_settings(
        player.test_engine, player.user_id, puzzles_per_session=6, sparring_games_per_day=0
    )
    refused = await player.start()
    assert (refused.status_code, refused.json()["detail"]) == (409, "mode_off")
    assert (await _progress(player))["modes"]["sparring"]["state"] == "off"


async def test_a_regular_bot_game_touches_nothing_of_sparring(
    new_player: NewPlayer, clock: Clock
) -> None:
    """AC-19."""
    player = await new_player()
    game_id = await player.finish("0b0ddc5e-0000-4000-8000-000000000001")
    assert game_id > 0
    assert (await _progress(player))["modes"]["sparring"]["slots_used"] == 0


# ---------------------------------------------------------------------------
# The launch notice
# ---------------------------------------------------------------------------


async def test_the_launch_notice_ends_with_a_game_a_dismissal_or_a_new_goal(
    new_player: NewPlayer, clock: Clock
) -> None:
    async def stamped() -> Player:
        player = await new_player()
        assert (await _progress(player))["sparring_notice"] is False
        await set_train_settings(player.test_engine, player.user_id, sparring_notice_from=clock.now)
        assert (await _progress(player))["sparring_notice"] is True
        return player

    dismisses = await stamped()
    response = await dismisses.call("POST", "/api/train/sparring-notice/dismiss")
    assert response.status_code == 204
    assert (await _progress(dismisses))["sparring_notice"] is False

    raises = await stamped()
    await _set_goal(raises, 2)
    row = await read_train_settings(raises.test_engine, raises.user_id)
    assert row.sparring_notice_from is None

    plays = await stamped()
    await _play(plays)
    assert (await _progress(plays))["sparring_notice"] is False

    waits = await stamped()
    clock.advance(14 * 24 * 3600)
    assert (await _progress(waits))["sparring_notice"] is False


# ---------------------------------------------------------------------------
# Boards and medals (D8, D-15, D-23)
# ---------------------------------------------------------------------------


def _imported(value: int) -> PlayerRating:
    return PlayerRating(value, "imported_games")


async def test_the_rating_rule() -> None:
    assert not_ranked_reason(None, 2400) == "no_rating"
    assert not_ranked_reason(_imported(1650), 1400) is None
    assert not_ranked_reason(_imported(1651), 1400) == "bot_too_weak"
    assert not_ranked_reason(_imported(1200), 1400) is None


def _rated(bucket: TimeControlBucket, rating: int) -> dict[TimeControlBucket, RatingAnchorRow]:
    return {bucket: RatingAnchorRow(rating, 0, 50, None, rating)}


async def test_a_rating_outside_the_conversion_table_is_used_as_it_is() -> None:
    assert rating_from_anchors(_rated("bullet", 1770)) == 1930
    assert rating_from_anchors(_rated("blitz", 1016)) == 1016
    assert rating_from_anchors({}) is None


@pytest.mark.parametrize(("rating", "elo"), [(1930, 1780.0), (None, THREAT_MAIA_DEFAULT_ELO)])
async def test_maia_reads_the_question_on_the_blitz_scale(
    new_player: NewPlayer, clock: Clock, graders: Graders, rating: int | None, elo: float
) -> None:
    """Failed before the fix: Maia got the rapid rating, 150 to 200 points above the drill's."""
    player = await new_player(rating=rating)
    await player.play_turn(await player.new_game(), 16)
    assert set(graders.elos) == {elo}


async def test_the_top_row_counts_for_every_rated_player() -> None:
    """D-54: above 2600 no bot at all counted before, because "2400+" was compared as 2400."""
    assert not_ranked_reason(_imported(2850), 2400) is None
    assert not_ranked_reason(_imported(2850), 2350) == "bot_too_weak"
    assert not_ranked_reason(None, 2400) == "no_rating"


async def test_the_players_rating_is_the_rapid_one_else_a_rapid_equivalent(
    new_player: NewPlayer, clock: Clock
) -> None:
    """D-53: one rating whatever the time control, and the profile shows the one that counts."""

    async def shown() -> int | None:
        profile = await player.call("GET", "/api/users/me/profile")
        assert profile.status_code == 200, profile.text
        return profile.json()["sparring_rating"]

    player = await new_player(goal=3)
    assert await shown() is None
    unrated = (await player.start()).json()
    assert (unrated["counts_points"], unrated["not_ranked"]) == (False, "no_rating")
    await _anchor(player.test_engine, player.user_id, "bullet", 1500, games=10)
    await _anchor(player.test_engine, player.user_id, "blitz", 2100, games=90)
    other = (await player.start()).json()
    # The one with the most games, by the table: 2100 blitz and 2185 rapid are the same player.
    assert (await player.row(other["game_uuid"])).player_rating == 2185 == await shown()
    assert other["not_ranked"] == "bot_too_weak"
    await _anchor(player.test_engine, player.user_id, "rapid", 1600, games=5)
    await _anchor(player.test_engine, player.user_id, "classical", 2200, games=200)
    # 30+20 is a classical game.
    own = (await player.start(tc_preset="1800+20")).json()
    assert (await player.row(own["game_uuid"])).player_rating == 1600 == await shown()
    assert (own["counts_points"], own["counts_score"]) == (True, True)


async def _bot_games(player: Player, wins: int, losses: int, **values: Any) -> None:
    """Stored games of the player, who is Black, against a named bot."""
    maker = async_sessionmaker(player.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        for index in range(wins + losses):
            fields: dict[str, Any] = {
                "platform": "flawchess",
                "platform_game_id": str(uuid.uuid4()),
                "pgn": "1. e4 e5 *",
                "result": "0-1" if index < wins else "1-0",
                "user_color": "black",
                "time_control_bucket": "rapid",
                "rated": False,
                "is_computer_game": True,
                "persona_id": "wall-1200",
                "ply_count": 40,
                "played_at": utc(20) + datetime.timedelta(minutes=index),
                # Nothing left for the eval queue to pick up.
                "evals_completed_at": utc(20),
                "full_evals_completed_at": utc(20),
            }
            session.add(Game(user_id=player.user_id, **(fields | values)))


async def _shown_rating(player: Player) -> tuple[int | None, str | None]:
    profile = await player.call("GET", "/api/users/me/profile")
    assert profile.status_code == 200, profile.text
    body = profile.json()
    return body["sparring_rating"], body["sparring_rating_source"]


async def test_without_imported_games_the_rating_comes_from_bot_games(
    new_player: NewPlayer, clock: Clock
) -> None:
    """The bot has to be as strong as the player then, and a rating from imported games always wins."""
    player = await new_player(goal=3)
    await _bot_games(player, 14, 15)
    assert await _shown_rating(player) == (None, None)
    before = (await player.start()).json()
    assert (before["counts_points"], before["not_ranked"]) == (False, "no_rating")

    # Half of 30 games against a bot of 1400.
    await _bot_games(player, 1, 0)
    rating, source = await _shown_rating(player)
    assert (rating, source) == (1403, "bot_games")
    strong = (await player.start(bot_rating=1450)).json()
    assert (strong["counts_points"], strong["counts_score"], strong["not_ranked"]) == (
        True,
        True,
        None,
    )
    assert (await player.row(strong["game_uuid"])).player_rating == rating
    weak = (await player.start(bot_rating=1400)).json()
    assert (weak["counts_points"], weak["not_ranked"]) == (False, "bot_too_weak")
    # A game that has started keeps what was decided then.
    assert (await player.row(before["game_uuid"])).counts_points is False

    await _anchor(player.test_engine, player.user_id, "rapid", 1700)
    assert await _shown_rating(player) == (1700, "imported_games")


@pytest.mark.parametrize(
    "values",
    [
        {"persona_id": None},
        {"persona_id": "wall-9999"},
        {"ply_count": 19},
        {"initial_fen": "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"},
        {"platform": "lichess"},
    ],
    ids=["custom bot", "unknown bot", "too short", "chosen position", "another site"],
)
async def test_games_that_say_nothing_about_the_rating(
    new_player: NewPlayer, clock: Clock, values: dict[str, Any]
) -> None:
    player = await new_player()
    await _bot_games(player, 15, 15, **values)
    assert await _shown_rating(player) == (None, None)


async def test_sparring_games_do_not_make_a_rating(new_player: NewPlayer, clock: Clock) -> None:
    """The questions help the player. Also without the link to the Library game."""
    player = await new_player()
    await _bot_games(player, 15, 14)
    game = (await player.start()).json()["game_uuid"]
    await _bot_games(player, 1, 0, platform_game_id=game)
    assert await _shown_rating(player) == (None, None)
    await _bot_games(player, 0, 1)
    assert (await _shown_rating(player))[1] == "bot_games"


async def test_only_the_latest_bot_games_count(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player()
    await _bot_games(player, 0, 100, played_at=utc(1))
    await _bot_games(player, 50, 50)
    assert (await _shown_rating(player))[0] == 1401


async def _boards(player: Player) -> tuple[dict[str, Any], dict[str, Any]]:
    response = await player.call("GET", "/api/train/leaderboard")
    assert response.status_code == 200, response.text
    body = response.json()
    return body["sparring_points"], body["sparring_score"]


def _own(board: dict[str, Any]) -> tuple[int, int, bool] | None:
    row = next((r for r in board["rows"] if r["is_viewer"]), None)
    return None if row is None else (row["value"], row["puzzles"], row["tentative"])


async def test_points_and_score_boards(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player(rating=1500, goal=3)
    assert [_own(board) for board in await _boards(player)] == [None, None]
    game = await player.new_game()
    await player.play_turn(game, 16)
    # Points count at once, before the game is over (D-15).
    assert [_own(board) for board in await _boards(player)] == [(3, 1, False), (100, 1, True)]
    await player.play_turn(game, 18, None)
    await player.finish(game)
    # A game with a check switched off counts for the points only.
    partial = await player.new_game(check_critical=False)
    await player.play_turn(partial, 16)
    await player.finish(partial)
    assert [_own(board) for board in await _boards(player)] == [(6, 2, False), (50, 1, True)]


async def test_a_running_game_without_live_feedback_is_not_on_the_boards(
    new_player: NewPlayer, clock: Clock, test_engine
) -> None:
    """D-94, AC-5: the board told the player whether the last answer was right."""
    player = await new_player(rating=1500, goal=3)
    game = await player.new_game(live_feedback=False)
    await player.play_turn(game, 16)
    await sparring_live.wait_for_turns([turn.id for turn in await player.turns(game)], 5)
    assert [_own(board) for board in await _boards(player)] == [None, None]
    # A closed week counts it all the same: a game that is left keeps its points (D-15).
    day = datetime.timedelta(days=1)
    async with async_sessionmaker(test_engine)() as session:
        rows = await fetch_week_sparring_aggregates(
            session, week_start=clock.now - day, week_end=clock.now + day
        )
    assert [row.totals.points for row in rows if row.user_id == player.user_id] == [3]
    # Over, or left for another game.
    await player.new_game(live_feedback=False)
    assert [_own(board) for board in await _boards(player)] == [(3, 1, False), (100, 1, True)]


async def test_games_that_do_not_count_stay_off_both_boards(
    new_player: NewPlayer, clock: Clock
) -> None:
    for rating in (None, 2000):
        player = await new_player(rating=rating)
        await _play(player)
        assert [_own(board) for board in await _boards(player)] == [None, None]


async def test_three_games_rank_the_score(new_player: NewPlayer, clock: Clock) -> None:
    player = await new_player(rating=1500, goal=3)
    for _ in range(3):
        await _play(player, turns=5)
    points, score = await _boards(player)
    assert (_own(points), _own(score)) == ((45, 3, False), (100, 3, False))
    assert score["viewer"]["puzzles_to_qualify"] == 0


async def test_games_left_after_one_answer_do_not_rank_the_score(
    new_player: NewPlayer, clock: Clock
) -> None:
    """Review: three games with one right answer each were rank 1 with 100%. Short games add up to
    full ones (D-47)."""
    player = await new_player(rating=1500, goal=3)
    for _ in range(3):
        await _play(player, turns=2)
    points, score = await _boards(player)
    assert (_own(points), _own(score)) == ((18, 3, False), (100, 1, True))
    assert score["viewer"]["puzzles_to_qualify"] == 2


async def test_a_game_over_the_deadline_counts_in_both_weeks(
    new_player: NewPlayer, clock: Clock, graders: Graders
) -> None:
    player = await new_player(rating=1500)
    clock.now = utc(6, 23)  # a Sunday
    game = await player.new_game()
    await player.play_turn(game, 16)
    clock.now = utc(7, 1)
    await player.play_turn(game, 18)
    assert _own((await _boards(player))[0]) == (3, 1, False)
    clock.now = utc(6, 23)
    assert _own((await _boards(player))[0]) == (3, 1, False)


async def test_a_closed_week_gives_sparring_medals(
    new_player: NewPlayer, clock: Clock, monkeypatch: pytest.MonkeyPatch, test_engine
) -> None:
    week = datetime.date(2027, 3, 1)
    monkeypatch.setattr(train_medals, "MEDALS_START_WEEK", week)
    player = await new_player(rating=1500)
    clock.now = datetime.datetime(2027, 3, 3, 12, tzinfo=datetime.UTC)
    await _play(player)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        clock.now = datetime.datetime(2027, 3, 8, 1, tzinfo=datetime.UTC)
        points, _ = await _boards(player)
        assert points["last_week"]["podium"][0]["is_viewer"] is True
        async with maker() as session:
            stmt = select(TrainWeeklyStanding.board, TrainWeeklyStanding.value).where(
                TrainWeeklyStanding.user_id == player.user_id
            )
            # One game: ranked on points, still tentative on the score.
            assert [tuple(row) for row in (await session.execute(stmt)).all()] == [
                ("sparring_points", 3)
            ]
    finally:
        async with maker() as session, session.begin():
            await session.execute(
                delete(TrainWeeklyFinalization).where(TrainWeeklyFinalization.week_start >= week)
            )


# ---------------------------------------------------------------------------
# Guests (AC-20)
# ---------------------------------------------------------------------------


async def test_a_guest_plays_and_the_purge_takes_the_rows(
    new_player: NewPlayer, clock: Clock, test_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import guest_cleanup_service

    guest = await new_player(guest=True)
    game = await _play(guest)
    assert (await guest.summary(game))["points"] == {"scored": 3, "possible": 3}
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    monkeypatch.setattr(guest_cleanup_service, "async_session_maker", maker)
    async with maker() as session, session.begin():
        old = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=60)
        await session.execute(
            update(User).where(User.id == guest.user_id).values(last_activity=old)
        )
        # Phase 291: a belt outlives its game, but not the purge.
        session.add(
            SparringBelt(user_id=guest.user_id, rung=1400, belt="yellow", score=60, earned_at=old)
        )
    await _purge_guest(guest.user_id)
    async with maker() as session:
        for model in (SparringGame, SparringBelt):
            stmt = select(model.id).where(model.user_id == guest.user_id)
            assert (await session.execute(stmt)).all() == []


async def test_the_points_stay_when_the_library_game_is_deleted(
    new_player: NewPlayer, clock: Clock, test_engine
) -> None:
    player = await new_player(rating=1500)
    game = await _play(player)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(delete(Game).where(Game.user_id == player.user_id))
    assert (await player.row(game)).game_id is None
    assert _own((await _boards(player))[0]) == (3, 1, False)
    assert (await player.call("GET", f"{BASE}/games/{game}/summary")).status_code == 200
