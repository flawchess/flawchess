"""Tests for Phase 284: easy puzzles while Hilda's tour runs, and the difficulty floor.

Coverage, by the acceptance criteria of `.planning/phases/284-puzzle-difficulty/CONTEXT.md`:
- 1  test_onboarding_session_draws_only_easy_foreign_blunders
- 2  test_onboarding_session_opens_on_the_material_winning_sharp_puzzle,
     test_first_session_order_takes_the_best_tier (the fallback tiers)
- 3  test_onboarding_session_has_no_red_herring
- 4  test_own_easy_blunders_come_before_foreign_ones
- 5  test_first_puzzle_comes_from_a_foreign_game_when_own_has_none,
     test_own_first_puzzle_leaves_no_slot_to_the_foreign_draw,
     test_held_slot_goes_back_to_an_own_easy_blunder (review fix),
     test_hard_sharp_pick_in_the_slack_never_replaces_an_easy_one (review fix)
- 6  test_short_easy_supply_fills_with_the_easiest_of_the_rest,
     test_short_supply_without_foreign_games_falls_back_to_own_blunders
- 7  test_finished_tour_composes_a_normal_session,
     test_fourth_session_composes_a_normal_session
- 8  test_due_repeat_is_served_in_an_onboarding_session
- 9  test_floor_keeps_hard_sharp_blunders_out_of_the_own_pool,
     test_floor_skips_a_due_item_and_leaves_it_active,
     test_floor_keeps_hard_sharp_blunders_out_of_the_foreign_draw

Every composition test here requests `onboarding_sessions`: without it the autouse conftest stub
composes a normal session. Data isolation as in test_train_foreign.py: the rolled-back
`db_session`, the solver pinned to level 2600 (raw 2700) and the band step alone for the tests
that assert which games were drawn.
"""

from __future__ import annotations

import datetime
import random
from collections.abc import Sequence

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.drill_item import DrillItem, DrillStatus
from app.models.drill_session import DrillSession
from app.models.drill_solve import DrillSolve, DrillSource
from app.models.train_settings import TrainSettings
from app.repositories import train_repository
from app.services.train_foreign import FOREIGN_FILLER_MAX_GAMES, ForeignDrawStep
from app.services.train_onboarding import (
    ONBOARDING_BEST_PROB_MIN,
    ONBOARDING_MAX_PRIOR_SESSIONS,
    FirstPuzzleTier,
)
from app.services.train_pool import HARD_SHARP_BEST_PROB_MIN, TrainPuzzleType
from app.services.train_scheduler import REVEAL_TOUR_STAGE_MAX
from tests.repositories.test_train_repository import _seed_herring_pool_row
from tests.train_foreign_seed import (
    FOREIGN_SEED_PLY,
    FOREIGN_SHARP_PV_LINES,
    FOREIGN_SOFT_PV_LINES,
    add_foreign_blunder_game,
    add_rated_games,
    add_stranger,
)

_NOW = datetime.datetime(2026, 1, 15, 12, 0, tzinfo=datetime.timezone.utc)
_TODAY = _NOW.date()
# The level pin of test_train_foreign.py: no other test seeds games at raw 2700.
_RATING = 2700
_LEVEL = 2600.0
_SOLVER_RATED_GAMES = 3
_SESSION_SIZE = 6
_SMALL_SESSION_SIZE = 3

# Best-move probabilities on either side of the two thresholds.
_EASY = ONBOARDING_BEST_PROB_MIN + 0.2
_NOT_EASY = ONBOARDING_BEST_PROB_MIN - 0.1
_BELOW_FLOOR = HARD_SHARP_BEST_PROB_MIN - 0.05
# Material values of a blunder whose best move wins material (a missed win) and of one that
# gave material away (an allowed loss).
_NO_MATERIAL = 0.0
_PIECE = 3.0

_PvLines = list[dict[str, object]]


async def _solver(db_session: AsyncSession, label: str) -> int:
    """A user at level 2600 with no blunders of their own."""
    solver_id = await add_stranger(db_session, label=label)
    await add_rated_games(db_session, user_id=solver_id, rating=_RATING, count=_SOLVER_RATED_GAMES)
    return solver_id


async def _blunder(
    db_session: AsyncSession,
    owner_id: int,
    *,
    prob: float | None,
    sharp: bool = False,
    wins_material: bool = False,
    days_ago: int = 0,
) -> int:
    """One blunder game of `owner_id` with that best-move probability; returns the game id."""
    pv_lines: _PvLines = FOREIGN_SHARP_PV_LINES if sharp else FOREIGN_SOFT_PV_LINES
    return await add_foreign_blunder_game(
        db_session,
        owner_id=owner_id,
        owner_rating=_RATING,
        missed_pv_lines=pv_lines,
        maia_best_prob=prob,
        material_loss=_NO_MATERIAL if wins_material else _PIECE,
        material_missed=_PIECE if wins_material else _NO_MATERIAL,
        played_at=_NOW - datetime.timedelta(days=30 + days_ago),
    )


async def _set_settings(
    db_session: AsyncSession, user_id: int, *, size: int = _SESSION_SIZE, tour_stage: int = 0
) -> None:
    await train_repository.upsert_settings(
        db_session,
        user_id=user_id,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=size,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    await db_session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == user_id)
        .values(reveal_tour_stage=tour_stage)
    )
    await db_session.flush()


async def _add_earlier_sessions(db_session: AsyncSession, user_id: int, count: int) -> None:
    for days in range(1, count + 1):
        day = _TODAY - datetime.timedelta(days=days + 2)
        db_session.add(
            DrillSession(
                user_id=user_id,
                session_date=day,
                status="completed",
                puzzle_count=1,
                expires_on=day + datetime.timedelta(days=1),
                completed_at=datetime.datetime.combine(
                    day, datetime.time(12, 0), tzinfo=datetime.timezone.utc
                ),
            )
        )
    await db_session.flush()


async def _compose(db_session: AsyncSession, user_id: int) -> list[tuple[int | None, DrillSource]]:
    """Compose today's session; returns `(game_id, source)` per puzzle in served order."""
    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=user_id, now_utc=_NOW
    )
    if composed.session_id is None:
        return []
    rows = await db_session.execute(
        select(DrillSolve.game_id, DrillSolve.source)
        .where(DrillSolve.session_id == composed.session_id)
        .order_by(DrillSolve.position)
    )
    return [(game_id, DrillSource(source)) for game_id, source in rows.all()]


def _games(puzzles: list[tuple[int | None, DrillSource]]) -> list[int | None]:
    return [game_id for game_id, _source in puzzles]


# --- Criterion 1 ---------------------------------------------------------------------------


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_onboarding_session_draws_only_easy_foreign_blunders(
    db_session: AsyncSession,
) -> None:
    solver_id = await _solver(db_session, "ob-easy-solver")
    stranger_id = await add_stranger(db_session, label="ob-easy-stranger")
    easy = {
        await _blunder(db_session, stranger_id, prob=_EASY, sharp=index % 2 == 0)
        for index in range(_SESSION_SIZE + 2)
    }
    for index in range(20):
        await _blunder(db_session, stranger_id, prob=_NOT_EASY, sharp=index % 2 == 0)

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SESSION_SIZE
    assert all(source == DrillSource.FOREIGN_BLUNDER for _game_id, source in puzzles)
    assert set(_games(puzzles)) <= easy


# --- Criterion 2 ---------------------------------------------------------------------------


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_onboarding_session_opens_on_the_material_winning_sharp_puzzle(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """More easy blunders than the draw keeps: the first puzzle gets in by the preference.

    Slot 0 could be right by the luck of the shuffle (the first only-one-move puzzle of any
    kind lands there without the ranking), so the recorded tiers prove the order ranked by them.
    """
    seen_tiers: list[dict[int | None, FirstPuzzleTier]] = []
    real_order = train_repository._first_session_order

    def recording_order(
        puzzles: Sequence[train_repository._ReconstructedPuzzle],
        types: Sequence[TrainPuzzleType],
        rng: random.Random,
        tiers: Sequence[FirstPuzzleTier] | None = None,
    ) -> list[train_repository._ReconstructedPuzzle]:
        assert tiers is not None
        seen_tiers.append({puzzle.game_id: tier for puzzle, tier in zip(puzzles, tiers)})
        return real_order(puzzles, types, rng, tiers)

    monkeypatch.setattr(train_repository, "_first_session_order", recording_order)
    solver_id = await _solver(db_session, "ob-first-solver")
    stranger_id = await add_stranger(db_session, label="ob-first-stranger")
    for index in range(20):
        # Easy only-one-move blunders that gave material away, and easy several-moves ones
        # that win material: neither is a first puzzle.
        await _blunder(db_session, stranger_id, prob=_EASY, sharp=index % 2 == 0)
        await _blunder(db_session, stranger_id, prob=_EASY, wins_material=True)
    # Harder than the first puzzle but still only-one-move and winning material.
    await _blunder(db_session, stranger_id, prob=_NOT_EASY, sharp=True, wins_material=True)
    first = await _blunder(db_session, stranger_id, prob=_EASY, sharp=True, wins_material=True)

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SESSION_SIZE
    assert puzzles[0][0] == first
    assert len(seen_tiers) == 1
    assert seen_tiers[0][first] == FirstPuzzleTier.EASY_SHARP_WINS_MATERIAL
    # The only puzzle of that tier: every other one ranks below it.
    assert list(seen_tiers[0].values()).count(FirstPuzzleTier.EASY_SHARP_WINS_MATERIAL) == 1


_Tier = FirstPuzzleTier


@pytest.mark.parametrize(
    ("tiers", "expected_first"),
    [
        pytest.param(
            [_Tier.NONE, _Tier.SHARP, _Tier.EASY_SHARP, _Tier.EASY_SHARP_WINS_MATERIAL],
            3,
            id="wins-material-first",
        ),
        pytest.param([_Tier.NONE, _Tier.SHARP, _Tier.EASY_SHARP, _Tier.SHARP], 2, id="easy-sharp"),
        pytest.param([_Tier.NONE, _Tier.SHARP, _Tier.NONE, _Tier.SHARP], 1, id="any-sharp"),
        pytest.param([_Tier.NONE, _Tier.NONE, _Tier.NONE, _Tier.NONE], 0, id="shuffled-order"),
    ],
)
def test_first_session_order_takes_the_best_tier(
    tiers: list[FirstPuzzleTier], expected_first: int
) -> None:
    """D-11: slot 0 takes the first puzzle of the best tier, and keeps its place without one."""
    puzzles = [
        train_repository._ReconstructedPuzzle(
            game_id=index,
            ply=FOREIGN_SEED_PLY,
            fen="8/8/8/8/8/8/8/8 w - - 0 1",
            last_move_uci=None,
            side_to_move="white",
            source=DrillSource.FOREIGN_BLUNDER,
            herring_pool_id=None,
        )
        for index in range(len(tiers))
    ]
    types: list[TrainPuzzleType] = ["soft" if tier == _Tier.NONE else "sharp" for tier in tiers]

    ordered = train_repository._first_session_order(
        puzzles, types, random.Random("fixed"), tiers=tiers
    )

    assert ordered[0].game_id == expected_first
    assert sorted(p.game_id or 0 for p in ordered) == list(range(len(tiers)))


# --- Criteria 3 and 7 ----------------------------------------------------------------------


async def _seed_herrings_and_easy_foreign(db_session: AsyncSession, label: str) -> int:
    solver_id = await _solver(db_session, f"{label}-solver")
    stranger_id = await add_stranger(db_session, label=f"{label}-stranger")
    for index in range(3):
        await _seed_herring_pool_row(db_session, stranger_id, f"{label}-herring-{index}")
    for _ in range(_SESSION_SIZE + 2):
        await _blunder(db_session, stranger_id, prob=_EASY, sharp=True, wins_material=True)
    return solver_id


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_onboarding_session_has_no_red_herring(db_session: AsyncSession) -> None:
    solver_id = await _seed_herrings_and_easy_foreign(db_session, "ob-noherring")

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SESSION_SIZE
    assert DrillSource.RED_HERRING not in {source for _game_id, source in puzzles}


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_finished_tour_composes_a_normal_session(db_session: AsyncSession) -> None:
    """The same material with the tour done: the herring slot is back (HERRING_SHARE of 6)."""
    solver_id = await _seed_herrings_and_easy_foreign(db_session, "ob-done")
    await _set_settings(db_session, solver_id, tour_stage=REVEAL_TOUR_STAGE_MAX)

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SESSION_SIZE
    assert [source for _game_id, source in puzzles].count(DrillSource.RED_HERRING) == 1


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
@pytest.mark.parametrize(
    ("earlier_sessions", "herrings"),
    [
        pytest.param(ONBOARDING_MAX_PRIOR_SESSIONS, 0, id="third-session-is-onboarding"),
        pytest.param(ONBOARDING_MAX_PRIOR_SESSIONS + 1, 1, id="fourth-session-is-normal"),
    ],
)
async def test_fourth_session_composes_a_normal_session(
    db_session: AsyncSession, earlier_sessions: int, herrings: int
) -> None:
    """D-09: an unfinished tour keeps the rule for three sessions and no longer."""
    solver_id = await _seed_herrings_and_easy_foreign(db_session, "ob-cap")
    await _add_earlier_sessions(db_session, solver_id, earlier_sessions)

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SESSION_SIZE
    assert [source for _game_id, source in puzzles].count(DrillSource.RED_HERRING) == herrings


# --- Criterion 4 ---------------------------------------------------------------------------


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_own_easy_blunders_come_before_foreign_ones(db_session: AsyncSession) -> None:
    solver_id = await _solver(db_session, "ob-own-solver")
    stranger_id = await add_stranger(db_session, label="ob-own-stranger")
    own_easy = {await _blunder(db_session, solver_id, prob=_EASY) for _ in range(2)}
    own_hard = {await _blunder(db_session, solver_id, prob=_NOT_EASY) for _ in range(4)}
    for _ in range(_SESSION_SIZE + 2):
        await _blunder(db_session, stranger_id, prob=_EASY, sharp=True, wins_material=True)

    puzzles = await _compose(db_session, solver_id)

    own = {game_id for game_id, source in puzzles if source == DrillSource.SR_ITEM}
    assert len(puzzles) == _SESSION_SIZE
    assert own == own_easy
    assert not own & own_hard
    foreign = [source for _game_id, source in puzzles].count(DrillSource.FOREIGN_BLUNDER)
    assert foreign == _SESSION_SIZE - len(own_easy)


# --- Criterion 5 ---------------------------------------------------------------------------


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_first_puzzle_comes_from_a_foreign_game_when_own_has_none(
    db_session: AsyncSession,
) -> None:
    """D-11: the own easy blunders could fill the session, none is a first puzzle."""
    solver_id = await _solver(db_session, "ob-slot-solver")
    stranger_id = await add_stranger(db_session, label="ob-slot-stranger")
    for _ in range(_SESSION_SIZE + 2):
        await _blunder(db_session, solver_id, prob=_EASY)
    first = await _blunder(db_session, stranger_id, prob=_EASY, sharp=True, wins_material=True)

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SESSION_SIZE
    assert puzzles[0] == (first, DrillSource.FOREIGN_BLUNDER)
    assert [source for _game_id, source in puzzles[1:]] == [DrillSource.SR_ITEM] * (
        _SESSION_SIZE - 1
    )


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_own_first_puzzle_leaves_no_slot_to_the_foreign_draw(
    db_session: AsyncSession,
) -> None:
    """The other side of D-11: with an own first puzzle the session is all own blunders."""
    solver_id = await _solver(db_session, "ob-ownfirst-solver")
    stranger_id = await add_stranger(db_session, label="ob-ownfirst-stranger")
    for index in range(_SESSION_SIZE + 2):
        await _blunder(db_session, solver_id, prob=_EASY, days_ago=index)
    # The oldest game: recency alone would leave it out of a 6-puzzle session.
    first = await _blunder(
        db_session, solver_id, prob=_EASY, sharp=True, wins_material=True, days_ago=50
    )
    await _blunder(db_session, stranger_id, prob=_EASY, sharp=True, wins_material=True)

    puzzles = await _compose(db_session, solver_id)

    assert puzzles[0] == (first, DrillSource.SR_ITEM)
    assert [source for _game_id, source in puzzles] == [DrillSource.SR_ITEM] * _SESSION_SIZE


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
@pytest.mark.parametrize(
    ("foreign_prob", "foreign_sharp"),
    [
        pytest.param(_EASY, False, id="foreign-easy-but-no-first-puzzle"),
        pytest.param(_EASY, True, id="foreign-easy-sharp-without-material"),
        pytest.param(_NOT_EASY, True, id="foreign-below-the-cut"),
    ],
)
async def test_held_slot_goes_back_to_an_own_easy_blunder(
    db_session: AsyncSession, foreign_prob: float, foreign_sharp: bool
) -> None:
    """Review finding: the slot held for a foreign first puzzle is not for any foreign puzzle.

    The own easy blunders could fill the session and none is a first puzzle, so one slot is
    held back (D-11). The draw has no first puzzle either. Before the fix it filled the slot
    anyway, with an easy puzzle of no better tier or one below the cut, and an own easy blunder
    stayed unused (D-04, D-12).
    """
    solver_id = await _solver(db_session, "ob-held-solver")
    stranger_id = await add_stranger(db_session, label="ob-held-stranger")
    for _ in range(_SESSION_SIZE + 2):
        await _blunder(db_session, solver_id, prob=_EASY)
    for _ in range(4):
        await _blunder(db_session, stranger_id, prob=foreign_prob, sharp=foreign_sharp)

    puzzles = await _compose(db_session, solver_id)

    assert [source for _game_id, source in puzzles] == [DrillSource.SR_ITEM] * _SESSION_SIZE


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_hard_sharp_pick_in_the_slack_never_replaces_an_easy_one(
    db_session: AsyncSession,
) -> None:
    """Review finding: the trim rescued a below-the-cut sharp pick from the reconstruct slack.

    Exactly as many easy several-moves blunders as slots, so the picks beyond them are the
    D-06 fill. Its only-one-move blunders ranked as a first puzzle (tier SHARP) and one was
    moved to the front, trimming an easy pick although the easy ones covered the session.
    """
    solver_id = await _solver(db_session, "ob-slack-solver")
    await _set_settings(db_session, solver_id, size=_SMALL_SESSION_SIZE)
    stranger_id = await add_stranger(db_session, label="ob-slack-stranger")
    easy = {await _blunder(db_session, stranger_id, prob=_EASY) for _ in range(_SMALL_SESSION_SIZE)}
    for _ in range(3):
        await _blunder(db_session, stranger_id, prob=_NOT_EASY, sharp=True, wins_material=True)

    puzzles = await _compose(db_session, solver_id)

    assert set(_games(puzzles)) == easy


# --- Criterion 6 ---------------------------------------------------------------------------


@pytest.mark.usefixtures("real_foreign_band_draw", "onboarding_sessions")
async def test_short_easy_supply_fills_with_the_easiest_of_the_rest(
    db_session: AsyncSession,
) -> None:
    solver_id = await _solver(db_session, "ob-short-solver")
    stranger_id = await add_stranger(db_session, label="ob-short-stranger")
    easy = {await _blunder(db_session, stranger_id, prob=_EASY) for _ in range(2)}
    # Ten blunders below the cut, 0.45 down to 0.18, and one Maia has not scored.
    ranked = [
        await _blunder(db_session, stranger_id, prob=0.45 - 0.03 * index) for index in range(10)
    ]
    unscored = await _blunder(db_session, stranger_id, prob=None)

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SESSION_SIZE
    assert set(_games(puzzles)) == easy | set(ranked[: _SESSION_SIZE - len(easy)])
    assert unscored not in _games(puzzles)


@pytest.mark.usefixtures("onboarding_sessions")
async def test_short_supply_without_foreign_games_falls_back_to_own_blunders(
    db_session: AsyncSession,
) -> None:
    """D-12, last tier: the foreign draw is the conftest stub (empty), so own blunders fill."""
    solver_id = await _solver(db_session, "ob-ownfill-solver")
    await _set_settings(db_session, solver_id, size=_SMALL_SESSION_SIZE)
    easy = await _blunder(db_session, solver_id, prob=_EASY)
    ranked = [await _blunder(db_session, solver_id, prob=prob) for prob in (0.2, 0.4, 0.3)]
    await _blunder(db_session, solver_id, prob=None)

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SMALL_SESSION_SIZE
    assert set(_games(puzzles)) == {easy, ranked[1], ranked[2]}
    # Every own puzzle served is tracked as a drill item, the ones from the fallback included.
    tracked = await db_session.execute(
        select(DrillItem.game_id).where(DrillItem.user_id == solver_id)
    )
    assert set(tracked.scalars()) == {easy, ranked[1], ranked[2]}


# --- Criterion 8 ---------------------------------------------------------------------------


async def _add_due_item(db_session: AsyncSession, user_id: int, game_id: int) -> None:
    db_session.add(
        DrillItem(
            user_id=user_id,
            game_id=game_id,
            ply=FOREIGN_SEED_PLY,
            status=DrillStatus.ACTIVE,
            streak=0,
            due_date=_TODAY,
            fail_count=0,
            ever_correct=False,
        )
    )
    await db_session.flush()


@pytest.mark.usefixtures("onboarding_sessions")
async def test_due_repeat_is_served_in_an_onboarding_session(db_session: AsyncSession) -> None:
    """D-13: a repeat is due on its day whatever its difficulty; only new puzzles are cut."""
    solver_id = await _solver(db_session, "ob-due-solver")
    await _set_settings(db_session, solver_id, size=_SMALL_SESSION_SIZE)
    await _add_earlier_sessions(db_session, solver_id, 1)
    repeat = await _blunder(db_session, solver_id, prob=_NOT_EASY)
    await _add_due_item(db_session, solver_id, repeat)
    easy = {await _blunder(db_session, solver_id, prob=_EASY, days_ago=5) for _ in range(4)}
    # More recent than the easy ones: a normal session would pad with these.
    for _ in range(2):
        await _blunder(db_session, solver_id, prob=_NOT_EASY)

    puzzles = await _compose(db_session, solver_id)

    assert len(puzzles) == _SMALL_SESSION_SIZE
    assert repeat in _games(puzzles)
    assert set(_games(puzzles)) - {repeat} <= easy


# --- Criterion 9 ---------------------------------------------------------------------------


async def _floor_cases(db_session: AsyncSession, owner_id: int) -> tuple[set[int], set[int]]:
    """Blunders around the floor; returns `(served, dropped)` game ids."""
    dropped = {await _blunder(db_session, owner_id, prob=_BELOW_FLOOR, sharp=True)}
    served = {
        # Several good moves: the best move's probability understates how easy it is.
        await _blunder(db_session, owner_id, prob=_BELOW_FLOOR, sharp=False),
        # Not scored by Maia: a floor cannot prove "hard" from a NULL.
        await _blunder(db_session, owner_id, prob=None, sharp=True),
        # The floor itself is kept (closed at the lower edge).
        await _blunder(db_session, owner_id, prob=HARD_SHARP_BEST_PROB_MIN, sharp=True),
        await _blunder(db_session, owner_id, prob=_NOT_EASY, sharp=True),
    }
    return served, dropped


async def test_floor_keeps_hard_sharp_blunders_out_of_the_own_pool(
    db_session: AsyncSession,
) -> None:
    solver_id = await add_stranger(db_session, label="floor-own")
    served, dropped = await _floor_cases(db_session, solver_id)

    rows = await train_repository._fresh_pool_candidates(db_session, user_id=solver_id, cooled=[])

    games = {game_id for game_id, _ply, _game in rows}
    assert games == served
    assert not games & dropped


async def test_floor_skips_a_due_item_and_leaves_it_active(db_session: AsyncSession) -> None:
    """D-14: a tracked item below the floor is skipped, not deleted, parked or rescheduled."""
    solver_id = await add_stranger(db_session, label="floor-due")
    await _set_settings(db_session, solver_id, tour_stage=REVEAL_TOUR_STAGE_MAX)
    served, dropped = await _floor_cases(db_session, solver_id)
    for game_id in served | dropped:
        await _add_due_item(db_session, solver_id, game_id)

    puzzles = await _compose(db_session, solver_id)

    assert set(_games(puzzles)) == served
    items = await db_session.execute(
        select(DrillItem.status, DrillItem.due_date).where(
            DrillItem.user_id == solver_id, DrillItem.game_id.in_(dropped)
        )
    )
    assert [(status, due) for status, due in items.all()] == [(DrillStatus.ACTIVE, _TODAY)]


@pytest.mark.usefixtures("real_foreign_draw")
async def test_floor_keeps_hard_sharp_blunders_out_of_the_foreign_draw(
    db_session: AsyncSession,
) -> None:
    solver_id = await add_stranger(db_session, label="floor-foreign-solver")
    stranger_id = await add_stranger(db_session, label="floor-foreign-stranger")
    served, dropped = await _floor_cases(db_session, stranger_id)

    drawn = await train_repository._draw_foreign_candidates(
        db_session,
        solver_id=solver_id,
        step=ForeignDrawStep(sample_percent=100.0, nearest=False),
        level=_LEVEL,
        game_limit=FOREIGN_FILLER_MAX_GAMES,
    )

    games = {candidate.game_id for candidate in drawn}
    assert served <= games
    assert not games & dropped
    # The draw carries the difficulty facts the onboarding pick reads.
    probs = sorted(
        (candidate.best_prob for candidate in drawn if candidate.game_id in served),
        key=lambda prob: -1.0 if prob is None else prob,
    )
    assert probs[0] is None
    assert probs[1:] == pytest.approx([_BELOW_FLOOR, HARD_SHARP_BEST_PROB_MIN, _NOT_EASY])
