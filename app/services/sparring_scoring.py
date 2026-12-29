"""The points of one Sparring turn (Phase 288, SEED-261204-eji D3 to D5, D-13).

Pure: what was asked, answered and graded in, the points out. A part that was not asked, not answered
or not graded in time is None: it counts neither as points nor as possible points, so a slow server
never costs anybody Score %.

- **Threat** (3 / 1): as in the Threat Check drill. A hidden threat that was spotted earns the 3 too (D-77).
- **Guess** (1): one critical move or several. It scores after a wrong threat answer too (D-13).
- **Critical move** (2 / 1 / 0): the move after the critical question, as in Personalized Puzzles, but
  only where one move was critical (D-92). Where several were good, a good one is a safe move.
- **Blunder check** (D-90): a safe move earns nothing, a blunder takes back what the turn earned, and the
  turn counts at least 3 possible points. That part is negative, so that the parts still add up to the
  turn, which never goes below 0. Without the threat check a safe move earns 1 of 1: a game with the
  blunder check alone could not score otherwise.

D-76: the move scores after a wrong threat answer too, although "look again" was a hint. The wrong
answer has already cost its points.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from app.models.threat_check import AnswerResult, QuestionVerdict
from app.services.sparring_rules import (
    BLUNDER_LOST_POINTS,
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

    check_blunder: bool
    # Whether the threat check is on in this game, not whether this turn asked for the threat.
    check_threat: bool = True
    verdict: QuestionVerdict | None = None
    threat_result: AnswerResult | None = None
    # D-77: the arrow is a real threat that was too hard to ask for. The verdict is then "unclear".
    spotted_hidden_threat: bool = False
    # D2: the grade came after the wait limit.
    answer_void: bool = False
    is_critical: bool | None = None
    # The player's guess; None when the question was not asked.
    guessed_critical: bool | None = None
    # Expected score the move cost.
    move_drop: float | None = None

    @property
    def scores_critical_move(self) -> bool:
        """D-92: the question was answered, and the position was no decoy."""
        return self.guessed_critical is not None and self.is_critical is True


@dataclass(frozen=True, slots=True)
class TurnScore:
    threat: Part | None = None
    guess: Part | None = None
    critical_move: Part | None = None
    # A judged move: 0 of 0 when it was safe, the points taken back when it was a blunder (D-90).
    safe_move: Part | None = None
    is_blunder: bool = False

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


def _threat(facts: TurnFacts) -> Part | None:
    if facts.verdict is None or facts.threat_result is None or facts.answer_void:
        return None
    if facts.spotted_hidden_threat:
        # The hardest find must not pay less than a plain one. Everybody else keeps 1 of 1.
        return Part(SPARRING_THREAT_POINTS, SPARRING_THREAT_POINTS)
    return Part(_THREAT_POINTS.get(facts.threat_result, 0), _THREAT_POSSIBLE[facts.verdict])


def _guess(facts: TurnFacts) -> Part | None:
    if facts.guessed_critical is None or facts.is_critical is None:
        return None
    right = facts.guessed_critical == facts.is_critical
    return Part(CRITICAL_GUESS_POINTS if right else 0, CRITICAL_GUESS_POINTS)


def _safe_move(facts: TurnFacts, drop: float, earned: Part) -> Part | None:
    if not facts.check_blunder:
        return None
    if is_blunder(drop):
        return Part(-earned.scored, max(0, BLUNDER_LOST_POINTS - earned.possible))
    points = 0 if facts.check_threat else SAFE_MOVE_POINTS
    return Part(points, points)


def score_turn(facts: TurnFacts) -> TurnScore:
    threat, guess, drop = _threat(facts), _guess(facts), facts.move_drop
    if drop is None:
        return TurnScore(threat=threat, guess=guess)
    critical_move = (
        Part(MOVE_TIER_POINTS[move_tier(drop)], CRITICAL_MOVE_MAX_POINTS)
        if facts.scores_critical_move
        else None
    )
    return TurnScore(
        threat=threat,
        guess=guess,
        critical_move=critical_move,
        safe_move=_safe_move(facts, drop, total((threat, guess, critical_move))),
        is_blunder=facts.check_blunder and is_blunder(drop),
    )
