"""Pure tests of the Phase 284 onboarding rules: no database.

Coverage:
- test_is_onboarding_session            : the tour stage and the prior-session cap (D-02, D-09).
- test_is_easy                          : the onboarding cut and an unscored blunder (D-01).
- test_wins_material                    : a missed win with material in the best line (D-10).
- test_first_puzzle_tier                : the four tiers (D-11).
- test_by_best_prob_desc_*              : the fill order (D-12).
- test_foreign_game_limit_for_onboarding: the wider draw (D-16).
- test_onboarding_pick_*                : the foreign pick keeps easy candidates only and puts
                                          the best first puzzle in front.
- test_best_available_*                 : the fill of a draw with too few easy candidates (D-06).
"""

from __future__ import annotations

import random

import pytest

from app.services.train_foreign import (
    FOREIGN_FILLER_MIN_GAMES,
    ForeignCandidate,
    best_available_foreign_candidates,
    foreign_game_limit,
    pick_foreign_candidates,
)
from app.services.train_onboarding import (
    ONBOARDING_BEST_PROB_MIN,
    ONBOARDING_FOREIGN_GAME_LIMIT,
    ONBOARDING_MAX_PRIOR_SESSIONS,
    FirstPuzzleTier,
    PuzzleFacts,
    by_best_prob_desc,
    first_puzzle_tier,
    is_easy,
    is_onboarding_session,
    wins_material,
)
from app.services.train_pool import TrainPuzzleType
from app.services.train_scheduler import REVEAL_TOUR_STAGE_MAX
from tests.train_foreign_seed import FOREIGN_SHARP_PV_LINES, FOREIGN_SOFT_PV_LINES

_LEVEL = 1500.0
_EASY = ONBOARDING_BEST_PROB_MIN + 0.2
_NOT_EASY = ONBOARDING_BEST_PROB_MIN - 0.1
_PIECE = 3.0


@pytest.mark.parametrize(
    ("stage", "prior", "expected"),
    [
        pytest.param(0, 0, True, id="first-session"),
        pytest.param(REVEAL_TOUR_STAGE_MAX - 1, ONBOARDING_MAX_PRIOR_SESSIONS, True, id="last"),
        pytest.param(REVEAL_TOUR_STAGE_MAX, 0, False, id="tour-finished"),
        pytest.param(0, ONBOARDING_MAX_PRIOR_SESSIONS + 1, False, id="cap-reached"),
    ],
)
def test_is_onboarding_session(stage: int, prior: int, expected: bool) -> None:
    assert is_onboarding_session(reveal_tour_stage=stage, prior_sessions=prior) is expected


@pytest.mark.parametrize(
    ("best_prob", "expected"),
    [
        pytest.param(None, False, id="unscored"),
        pytest.param(ONBOARDING_BEST_PROB_MIN - 0.01, False, id="below"),
        pytest.param(ONBOARDING_BEST_PROB_MIN, True, id="at-the-cut"),
        pytest.param(0.9, True, id="above"),
    ],
)
def test_is_easy(best_prob: float | None, expected: bool) -> None:
    assert is_easy(best_prob) is expected


@pytest.mark.parametrize(
    ("loss", "missed", "expected"),
    [
        pytest.param(None, None, False, id="unscored"),
        pytest.param(0.0, _PIECE, True, id="missed-win"),
        pytest.param(1.0, _PIECE, True, id="missed-more-than-lost"),
        pytest.param(_PIECE, _PIECE, False, id="tie-is-an-allowed-loss"),
        pytest.param(_PIECE, 0.0, False, id="gave-material-away"),
        pytest.param(0.0, 0.0, False, id="no-material-in-either-line"),
    ],
)
def test_wins_material(loss: float | None, missed: float | None, expected: bool) -> None:
    assert wins_material(loss, missed) is expected


@pytest.mark.parametrize(
    ("puzzle_type", "best_prob", "material", "expected"),
    [
        pytest.param("sharp", _EASY, True, FirstPuzzleTier.EASY_SHARP_WINS_MATERIAL, id="tier-0"),
        pytest.param("sharp", _EASY, False, FirstPuzzleTier.EASY_SHARP, id="tier-1"),
        pytest.param("sharp", _NOT_EASY, True, FirstPuzzleTier.SHARP, id="tier-2"),
        pytest.param("sharp", None, True, FirstPuzzleTier.SHARP, id="unscored-sharp"),
        pytest.param("soft", _EASY, True, FirstPuzzleTier.NONE, id="several-moves"),
        pytest.param("herring", None, False, FirstPuzzleTier.NONE, id="herring"),
    ],
)
def test_first_puzzle_tier(
    puzzle_type: TrainPuzzleType,
    best_prob: float | None,
    material: bool,
    expected: FirstPuzzleTier,
) -> None:
    facts = PuzzleFacts(puzzle_type=puzzle_type, best_prob=best_prob, wins_material=material)
    assert first_puzzle_tier(facts) == expected


def test_by_best_prob_desc_puts_unscored_last_and_keeps_ties_in_order() -> None:
    items = ["a", "b", "c", "d", "e"]
    probs = [0.2, None, 0.4, 0.2, 0.0]

    assert by_best_prob_desc(items, probs) == ["c", "a", "d", "e", "b"]


def test_foreign_game_limit_for_onboarding() -> None:
    assert foreign_game_limit(3) == FOREIGN_FILLER_MIN_GAMES
    assert foreign_game_limit(3, onboarding=True) == ONBOARDING_FOREIGN_GAME_LIMIT


def _candidate(
    game_id: int,
    *,
    prob: float | None,
    sharp: bool = False,
    material: bool = False,
    rating: int = 1500,
) -> ForeignCandidate:
    return ForeignCandidate(
        game_id=game_id,
        ply=2,
        missed_pv_lines=list(FOREIGN_SHARP_PV_LINES if sharp else FOREIGN_SOFT_PV_LINES),
        platform="lichess",
        time_control_bucket="blitz",
        time_control_str="300+0",
        owner_rating=rating,
        best_prob=prob,
        material_loss=0.0 if material else _PIECE,
        material_missed=_PIECE if material else 0.0,
    )


def _pick(
    candidates: list[ForeignCandidate], *, limit: int, want_sharp: bool
) -> list[ForeignCandidate]:
    return pick_foreign_candidates(
        candidates,
        level=_LEVEL,
        served=set(),
        exclude_game_ids=set(),
        limit=limit,
        want_sharp=want_sharp,
        rng=random.Random(0),
        onboarding=True,
    )


def test_onboarding_pick_keeps_only_easy_candidates() -> None:
    candidates = [
        _candidate(1, prob=_EASY),
        _candidate(2, prob=_NOT_EASY),
        _candidate(3, prob=None),
        _candidate(4, prob=ONBOARDING_BEST_PROB_MIN),
    ]

    picked = _pick(candidates, limit=10, want_sharp=False)

    assert {candidate.game_id for candidate in picked} == {1, 4}


@pytest.mark.parametrize(
    ("first_candidates", "expected_first"),
    [
        pytest.param(
            [
                _candidate(10, prob=_EASY, sharp=True),
                _candidate(11, prob=_EASY, sharp=True, material=True),
            ],
            11,
            id="wins-material-beats-easy-sharp",
        ),
        pytest.param([_candidate(10, prob=_EASY, sharp=True)], 10, id="easy-sharp-fallback"),
        # Not easy: filtered out before the preference, so it can never open the session here.
        pytest.param(
            [_candidate(10, prob=_NOT_EASY, sharp=True, material=True)], None, id="hard-sharp"
        ),
    ],
)
def test_onboarding_pick_puts_the_best_first_puzzle_in_front(
    first_candidates: list[ForeignCandidate], expected_first: int | None
) -> None:
    soft = [_candidate(game_id, prob=_EASY, material=True) for game_id in range(1, 9)]

    picked = _pick([*soft, *first_candidates], limit=3, want_sharp=True)

    assert len(picked) == 3
    if expected_first is None:
        assert all(candidate.game_id < 10 for candidate in picked)
    else:
        assert picked[0].game_id == expected_first


def test_onboarding_pick_without_want_sharp_keeps_the_ranked_order() -> None:
    soft = [_candidate(game_id, prob=_EASY) for game_id in range(1, 9)]
    first = _candidate(11, prob=_EASY, sharp=True, material=True)

    with_preference = _pick([*soft, first], limit=3, want_sharp=True)
    without = _pick([*soft, first], limit=9, want_sharp=False)

    assert with_preference[0].game_id == 11
    # Same seed, same ranked order: only the preference moves the candidate.
    assert [c.game_id for c in without if c.game_id != 11][:2] == [
        c.game_id for c in with_preference[1:]
    ]


def test_best_available_orders_by_probability_and_caps_per_game() -> None:
    candidates = [
        _candidate(1, prob=0.30),
        _candidate(2, prob=0.45),
        _candidate(2, prob=0.40),  # a second blunder of game 2: the per-game cap drops it
        _candidate(3, prob=None),
        _candidate(4, prob=0.10),
        _candidate(5, prob=0.48, rating=2400),  # out of the rating band, still the easiest
    ]

    picked = best_available_foreign_candidates(
        candidates,
        level=_LEVEL,
        served=set(),
        exclude_game_ids={4},
        limit=4,
        rng=random.Random(0),
    )

    assert [(c.game_id, c.best_prob) for c in picked] == [
        (5, 0.48),
        (2, 0.45),
        (1, 0.30),
        (3, None),
    ]
