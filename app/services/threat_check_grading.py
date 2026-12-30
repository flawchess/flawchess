"""Server grading of one Threat Check answer (Phase 273 D-03, D-09, D-12, D-16, D-29).

Pure: the stored key in, the result and points out. An arrow matches the key by its from and to
squares (a promotion arrow carries no piece; D-29: only first moves are in the key).

D-48, narrowed by D-55: the key holds every forced material win (the material test covers all legal
moves) and the engine's top MultiPV lines. An arrow outside those lines gets a restricted search of
its own, and the caller passes the kind of that line: it can make the arrow an accepted answer on an
unclear or threat-free question (the move costs the threat bar by its own search), never a catch on
a threat question.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from app.models.threat_check import AnswerKind, AnswerResult, QuestionVerdict, WindowOutcome
from app.services.threat_check_rules import (
    NO_THREAT_POINTS,
    SMALLER_THREAT_POINTS,
    THREAT_POINTS,
    UNCLEAR_POINTS,
)
from app.services.threat_grader import LineKind

_SQUARES_LEN: Final = 4
# D-48: own-line kinds that make an arrow outside the key an accepted answer where the stored
# verdict is not a threat.
_ACCEPTED_OWN_LINE_KINDS: Final[frozenset[LineKind]] = frozenset({"threat", "near"})

# The wrong answer that ended a window, as the window's outcome.
OUTCOME_FOR_RESULT: Final[Mapping[AnswerResult, WindowOutcome]] = MappingProxyType(
    {
        AnswerResult.MISSED: WindowOutcome.MISSED,
        AnswerResult.WRONG_ARROW: WindowOutcome.WRONG_ARROW,
        AnswerResult.FALSE_ALARM: WindowOutcome.FALSE_ALARM,
        AnswerResult.TIMEOUT: WindowOutcome.TIMEOUT,
    }
)


@dataclass(frozen=True, slots=True)
class Grade:
    result: AnswerResult
    points: int


def question_points(verdict: QuestionVerdict) -> int:
    """D-12, D-16: what a correct answer to the question earns."""
    if verdict == QuestionVerdict.THREAT:
        return THREAT_POINTS
    if verdict == QuestionVerdict.UNCLEAR:
        return UNCLEAR_POINTS
    return NO_THREAT_POINTS


def arrow_matches(arrow_uci: str, key_ucis: Sequence[str]) -> bool:
    return arrow_uci[:_SQUARES_LEN] in {uci[:_SQUARES_LEN] for uci in key_ucis}


def grade_answer(
    *,
    verdict: QuestionVerdict,
    key_ucis: Sequence[str],
    kind: AnswerKind,
    arrow_uci: str | None,
    late: bool,
    arrow_line_kind: LineKind | None = None,
    smaller_ucis: Sequence[str] = (),
) -> Grade:
    """Grade one answer. `late` (past the deadline and its grace) counts as a timeout (D-11).

    Threat: an accepted arrow is caught, "No threat" is missed, any other arrow is a wrong arrow.
    D-70: the drill asks for the biggest threat, so an arrow on one of `smaller_ucis` (a capture
    that pays on its own square, below the key's material tier, or a win about as strong as the key,
    rule round 10) is a smaller threat: one point, and the window goes on.
    Unclear: "No threat" or a near-threat arrow is accepted (D-03), any other arrow a false alarm.
    None: "No threat" is correct, any arrow a false alarm.

    `arrow_line_kind` (D-48) is the grader's reading of the drawn move's own line when the move is
    outside the graded lines: a "near" line (it costs the threat bar) is accepted on an unclear or
    threat-free question, for the question's own points. Since D-55 such a line is never "threat",
    so on a threat question an arrow outside the key is a wrong arrow. The stored verdict does not
    change.
    """
    if late or kind == AnswerKind.TIMEOUT:
        return Grade(AnswerResult.TIMEOUT, 0)
    points = question_points(verdict)
    if kind == AnswerKind.NO_THREAT:
        if verdict == QuestionVerdict.THREAT:
            return Grade(AnswerResult.MISSED, 0)
        if verdict == QuestionVerdict.UNCLEAR:
            return Grade(AnswerResult.ACCEPTED_UNCLEAR, points)
        return Grade(AnswerResult.CORRECT_NONE, points)
    matched = arrow_uci is not None and arrow_matches(arrow_uci, key_ucis)
    if verdict == QuestionVerdict.THREAT:
        if matched or arrow_line_kind == "threat":
            return Grade(AnswerResult.CAUGHT, points)
        if arrow_uci is not None and arrow_matches(arrow_uci, smaller_ucis):
            return Grade(AnswerResult.SMALLER_THREAT, SMALLER_THREAT_POINTS)
        return Grade(AnswerResult.WRONG_ARROW, 0)
    if matched or arrow_line_kind in _ACCEPTED_OWN_LINE_KINDS:
        return Grade(AnswerResult.ACCEPTED_UNCLEAR, points)
    return Grade(AnswerResult.FALSE_ALARM, 0)
