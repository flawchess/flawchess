"""Onboarding rules of Personalized Puzzles: easy puzzles while Hilda's tour runs (Phase 284).

A session started while the reveal tour is unfinished is an onboarding session (D-02, D-09). Its
newly drawn puzzles have a Maia best-move probability of at least `ONBOARDING_BEST_PROB_MIN`
(D-01), and puzzle 1 is an only-one-move puzzle that wins material (D-03). The measure is
`game_flaws.maia_best_prob`, Maia's probability of the best move at the blunderer's rating: on
prod first attempts it predicts solving at every rating alike, and the facepalm score does not
for blunders that gave material away (SEED-261221-h3p).

This module holds what needs no I/O: the constants, what counts as easy, what counts as a first
puzzle and the fallback order. The SQL of the 15% floor that applies to every session (D-07) is
`train_pool.difficulty_floor_admissible`; the composition is in
`app.repositories.train_repository`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import TypeVar

from app.services.facepalm_score import facepalm_type_of
from app.services.train_pool import TrainPuzzleType
from app.services.train_scheduler import REVEAL_TOUR_STAGE_MAX

# D-01 (owner, 2026-12-21): the lowest Maia best-move probability of a newly drawn onboarding
# puzzle. Prod first attempts: puzzles at or above it are solved 75% of the time (55% overall)
# and about 20% of servable blunders pass.
ONBOARDING_BEST_PROB_MIN: float = 0.5
# D-09: sessions started before this one that still leave it an onboarding session, so the rule
# covers the first three sessions at most. Without the cap a user could stay on easy own puzzles,
# which count on the Accuracy board, by never finishing the tour (225 prod users had sessions and
# an unfinished tour on 2026-12-21).
ONBOARDING_MAX_PRIOR_SESSIONS: int = 2
# D-16: sampled games the onboarding foreign draw keeps per statement (40 at most elsewhere, see
# `train_foreign.foreign_game_limit`). About 0.2 servable in-band blunders come per sampled game
# and 9 to 11% of them qualify as a first puzzle, so 300 games leave a first-ever session without
# one in well under 1% of draws. Prod 2026-12-21: 590 to 690 ms for the band step.
ONBOARDING_FOREIGN_GAME_LIMIT: int = 300
# Sort value of a blunder without a stored probability: below every scored one (D-12).
_UNSCORED_BEST_PROB: float = -1.0

_T = TypeVar("_T")


class FirstPuzzleTier(IntEnum):
    """How well a puzzle fits slot 1 of a session, best first (D-03, D-11)."""

    EASY_SHARP_WINS_MATERIAL = 0
    EASY_SHARP = 1
    SHARP = 2
    NONE = 3


@dataclass(frozen=True)
class PuzzleFacts:
    """What the onboarding rules read of one puzzle.

    `best_prob` is None for a red herring and for a blunder Maia has not scored.
    """

    puzzle_type: TrainPuzzleType
    best_prob: float | None
    wins_material: bool


def is_onboarding_session(*, reveal_tour_stage: int, prior_sessions: int) -> bool:
    """Whether a session composed now is an onboarding session (D-02, D-09).

    Args:
        reveal_tour_stage: `train_settings.reveal_tour_stage`, the finished parts of the tour.
        prior_sessions: `drill_sessions` rows of the user before this composition, any status.
    """
    return (
        reveal_tour_stage < REVEAL_TOUR_STAGE_MAX
        and prior_sessions <= ONBOARDING_MAX_PRIOR_SESSIONS
    )


def is_easy(best_prob: float | None) -> bool:
    """Whether a blunder passes the onboarding cut. An unscored blunder does not."""
    return best_prob is not None and best_prob >= ONBOARDING_BEST_PROB_MIN


def wins_material(material_loss: float | None, material_missed: float | None) -> bool:
    """Whether the best move wins material (D-10): a missed win with material in the best line.

    The type rule is the facepalm score's own (`facepalm_type_of`), so "missed win" means here
    what it means everywhere else. An unknown loss has no type and never qualifies.
    """
    missed = material_missed or 0.0
    return missed > 0 and facepalm_type_of(material_loss, missed) == "missed_win"


def first_puzzle_tier(facts: PuzzleFacts) -> FirstPuzzleTier:
    """The tier of one puzzle for slot 1 (D-11)."""
    if facts.puzzle_type != "sharp":
        return FirstPuzzleTier.NONE
    if not is_easy(facts.best_prob):
        return FirstPuzzleTier.SHARP
    if facts.wins_material:
        return FirstPuzzleTier.EASY_SHARP_WINS_MATERIAL
    return FirstPuzzleTier.EASY_SHARP


def by_best_prob_desc(items: Sequence[_T], probs: Sequence[float | None]) -> list[_T]:
    """`items` ordered by descending best-move probability, unscored ones last (D-12).

    Stable, so items of equal probability keep the caller's order.
    """
    order = sorted(range(len(items)), key=lambda pos: -_sort_prob(probs[pos]))
    return [items[pos] for pos in order]


def _sort_prob(best_prob: float | None) -> float:
    return _UNSCORED_BEST_PROB if best_prob is None else best_prob
