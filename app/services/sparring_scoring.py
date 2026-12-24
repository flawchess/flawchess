"""The points of one Sparring turn (Phase 288, SEED-261204-eji D3 to D5, D-13).

Pure: what was asked, answered and graded in, the points out. A part that was not asked, not answered
or not graded in time is None: it counts neither as points nor as possible points, so a slow server
never costs anybody Score %.

- **Threat** (3 / 1): as in the Threat Check drill.
- **Guess** (1): one critical move or several. It scores after a wrong threat answer too (D-13).
- **Critical move** (2 / 1 / 0): the move after the critical question, as in Personalized Puzzles.
- **Safe move** (1 / 0): the move is no blunder.

D5: with live feedback on, the move after a wrong threat answer scores nothing, because "wrong" was a
hint. A smaller threat is not wrong (D-13).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from app.models.threat_check import CORRECT_RESULTS, AnswerResult, QuestionVerdict
from app.services.sparring_rules import (
    CRITICAL_GUESS_POINTS,
    CRITICAL_MOVE_MAX_POINTS,
    MOVE_BLUNDER_DROP,
    MOVE_GOOD_MAX_DROP,
    MOVE_INACCURACY_MAX_DROP,
    SAFE_MOVE_POINTS,
    SPARRING_NO_THREAT_POINTS,
    SPARRING_SMALLER_THREAT_POINTS,
    SPARRING_THREAT_POINTS,
    SPARRING_UNCLEAR_POINTS,
)
from app.services.train_score import MOVE_TIER_POINTS, MoveTier

_THREAT_POINTS: Final = {
    AnswerResult.CAUGHT: SPARRING_THREAT_POINTS,
    AnswerResult.SMALLER_THREAT: SPARRING_SMALLER_THREAT_POINTS,
    AnswerResult.CORRECT_NONE: SPARRING_NO_THREAT_POINTS,
    AnswerResult.ACCEPTED_UNCLEAR: SPARRING_UNCLEAR_POINTS,
}
_THREAT_POSSIBLE: Final = {
    QuestionVerdict.THREAT: SPARRING_THREAT_POINTS,
    QuestionVerdict.UNCLEAR: SPARRING_UNCLEAR_POINTS,
    QuestionVerdict.NONE: SPARRING_NO_THREAT_POINTS,
}


@dataclass(frozen=True, slots=True)
class Part:
    scored: int
    possible: int


@dataclass(frozen=True, slots=True)
class TurnFacts:
    """What scoring needs to know of a turn. None: not asked, not answered, or not graded."""

    live_feedback: bool
    check_blunder: bool
    verdict: QuestionVerdict | None = None
    threat_result: AnswerResult | None = None
    # D2: the grade came after the wait limit.
    answer_void: bool = False
    is_critical: bool | None = None
    # The player's guess; None when the question was not asked.
    guessed_critical: bool | None = None
    # Expected score the move cost.
    move_drop: float | None = None


@dataclass(frozen=True, slots=True)
class TurnScore:
    threat: Part | None = None
    guess: Part | None = None
    critical_move: Part | None = None
    safe_move: Part | None = None

    @property
    def parts(self) -> tuple[Part, ...]:
        every = (self.threat, self.guess, self.critical_move, self.safe_move)
        return tuple(part for part in every if part is not None)

    @property
    def scored(self) -> int:
        return total(self.parts).scored

    @property
    def possible(self) -> int:
        return total(self.parts).possible


def total(parts: Iterable[Part | None]) -> Part:
    present = [part for part in parts if part is not None]
    return Part(sum(p.scored for p in present), sum(p.possible for p in present))


def move_tier(drop: float) -> MoveTier:
    """The tier of the move after the critical question (D4)."""
    if drop < MOVE_GOOD_MAX_DROP:
        return "good"
    return "inaccuracy" if drop < MOVE_INACCURACY_MAX_DROP else "wrong"


def is_blunder(drop: float) -> bool:
    return drop >= MOVE_BLUNDER_DROP


def move_was_hinted(facts: TurnFacts) -> bool:
    """D5: the player was told that the threat answer was wrong before the move."""
    return (
        facts.live_feedback
        and not facts.answer_void
        and facts.threat_result is not None
        and facts.threat_result not in CORRECT_RESULTS
    )


def _threat(facts: TurnFacts) -> Part | None:
    if facts.verdict is None or facts.threat_result is None or facts.answer_void:
        return None
    return Part(_THREAT_POINTS.get(facts.threat_result, 0), _THREAT_POSSIBLE[facts.verdict])


def _guess(facts: TurnFacts) -> Part | None:
    if facts.guessed_critical is None or facts.is_critical is None:
        return None
    right = facts.guessed_critical == facts.is_critical
    return Part(CRITICAL_GUESS_POINTS if right else 0, CRITICAL_GUESS_POINTS)


def score_turn(facts: TurnFacts) -> TurnScore:
    threat, guess = _threat(facts), _guess(facts)
    if facts.move_drop is None or move_was_hinted(facts):
        return TurnScore(threat=threat, guess=guess)
    return TurnScore(
        threat=threat,
        guess=guess,
        critical_move=None
        if facts.guessed_critical is None
        else Part(MOVE_TIER_POINTS[move_tier(facts.move_drop)], CRITICAL_MOVE_MAX_POINTS),
        safe_move=Part(0 if is_blunder(facts.move_drop) else SAFE_MOVE_POINTS, SAFE_MOVE_POINTS)
        if facts.check_blunder
        else None,
    )
