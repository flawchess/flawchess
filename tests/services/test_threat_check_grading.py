"""Grading of one Threat Check answer on a threat question (Phase 273 D-70): the biggest threat,
a smaller one, anything else. Pure, no database."""

from __future__ import annotations

from app.models.threat_check import CORRECT_RESULTS, AnswerKind, AnswerResult, QuestionVerdict
from app.services.threat_check_grading import OUTCOME_FOR_RESULT, Grade, grade_answer
from app.services.threat_check_rules import SMALLER_THREAT_POINTS, THREAT_POINTS

_KEY = ["e5f4"]
_SMALLER = ["e5d4", "d8d4"]


def _arrow(uci: str, *, verdict: QuestionVerdict = QuestionVerdict.THREAT) -> Grade:
    return grade_answer(
        verdict=verdict,
        key_ucis=_KEY if verdict == QuestionVerdict.THREAT else [],
        kind=AnswerKind.ARROW,
        arrow_uci=uci,
        late=False,
        smaller_ucis=_SMALLER if verdict == QuestionVerdict.THREAT else [],
    )


def test_the_biggest_threat_scores_in_full() -> None:
    assert _arrow("e5f4") == Grade(AnswerResult.CAUGHT, THREAT_POINTS)


def test_a_smaller_threat_scores_one_point_and_keeps_the_window_going() -> None:
    grade = _arrow("d8d4")
    assert grade == Grade(AnswerResult.SMALLER_THREAT, SMALLER_THREAT_POINTS)
    assert SMALLER_THREAT_POINTS < THREAT_POINTS
    # Owner, D-70: the sequence goes on, so the result ends no window.
    assert grade.result in CORRECT_RESULTS
    assert grade.result not in OUTCOME_FOR_RESULT


def test_an_arrow_on_neither_is_a_wrong_arrow() -> None:
    assert _arrow("g8f6") == Grade(AnswerResult.WRONG_ARROW, 0)


def test_no_threat_next_to_a_smaller_threat_is_still_a_miss() -> None:
    grade = grade_answer(
        verdict=QuestionVerdict.THREAT,
        key_ucis=_KEY,
        kind=AnswerKind.NO_THREAT,
        arrow_uci=None,
        late=False,
        smaller_ucis=_SMALLER,
    )
    assert grade == Grade(AnswerResult.MISSED, 0)


def test_a_late_arrow_on_a_smaller_threat_is_a_timeout() -> None:
    grade = grade_answer(
        verdict=QuestionVerdict.THREAT,
        key_ucis=_KEY,
        kind=AnswerKind.ARROW,
        arrow_uci="d8d4",
        late=True,
        smaller_ucis=_SMALLER,
    )
    assert grade == Grade(AnswerResult.TIMEOUT, 0)
