"""AC-4: the points of a Sparring turn, for every combination of answers (`sparring_scoring`)."""

from __future__ import annotations

import itertools
from dataclasses import replace

import pytest

from app.models.threat_check import AnswerResult, QuestionVerdict
from app.services.sparring_scoring import Part, TurnFacts, TurnScore, score_turn

_THREAT, _NONE, _UNCLEAR = QuestionVerdict.THREAT, QuestionVerdict.NONE, QuestionVerdict.UNCLEAR
_WRONG = (AnswerResult.MISSED, AnswerResult.WRONG_ARROW, AnswerResult.FALSE_ALARM)


@pytest.mark.parametrize(
    ("verdict", "result", "part"),
    [
        (_THREAT, AnswerResult.CAUGHT, Part(3, 3)),
        (_THREAT, AnswerResult.SMALLER_THREAT, Part(1, 3)),
        (_THREAT, AnswerResult.MISSED, Part(0, 3)),
        (_THREAT, AnswerResult.WRONG_ARROW, Part(0, 3)),
        (_NONE, AnswerResult.CORRECT_NONE, Part(1, 1)),
        (_NONE, AnswerResult.FALSE_ALARM, Part(0, 1)),
        (_UNCLEAR, AnswerResult.ACCEPTED_UNCLEAR, Part(1, 1)),
        (_UNCLEAR, AnswerResult.FALSE_ALARM, Part(0, 1)),
    ],
)
def test_threat_answers(verdict: QuestionVerdict, result: AnswerResult, part: Part) -> None:
    facts = TurnFacts(True, verdict=verdict, threat_result=result)
    assert score_turn(facts) == TurnScore(threat=part)


@pytest.mark.parametrize(
    ("drop", "critical", "safe"),
    [
        (0.0, Part(2, 2), Part(1, 1)),
        (0.049, Part(2, 2), Part(1, 1)),
        (0.05, Part(1, 2), Part(1, 1)),
        (0.099, Part(1, 2), Part(1, 1)),
        # A mistake: no points for the critical move, still no blunder.
        (0.10, Part(0, 2), Part(1, 1)),
        (0.149, Part(0, 2), Part(1, 1)),
        (0.15, Part(0, 2), Part(0, 1)),
    ],
)
def test_the_move_by_its_cost(drop: float, critical: Part, safe: Part) -> None:
    facts = TurnFacts(True, is_critical=True, guessed_critical=True, move_drop=drop)
    assert score_turn(facts) == TurnScore(guess=Part(1, 1), critical_move=critical, safe_move=safe)


@pytest.mark.parametrize(("critical", "guess"), itertools.product((True, False), repeat=2))
def test_the_guess(critical: bool, guess: bool) -> None:
    facts = TurnFacts(False, is_critical=critical, guessed_critical=guess)
    assert score_turn(facts).guess == Part(int(critical == guess), 1)


@pytest.mark.parametrize("result", _WRONG)
def test_the_guess_and_the_move_score_after_a_wrong_answer(result: AnswerResult) -> None:
    """D-13, D-76: a wrong threat answer costs its own points and nothing else."""
    verdict = _NONE if result == AnswerResult.FALSE_ALARM else _THREAT
    facts = TurnFacts(
        check_blunder=True,
        verdict=verdict,
        threat_result=result,
        is_critical=True,
        guessed_critical=True,
        move_drop=0.0,
    )
    assert score_turn(facts) == TurnScore(
        threat=Part(0, 1 if verdict == _NONE else 3),
        guess=Part(1, 1),
        critical_move=Part(2, 2),
        safe_move=Part(1, 1),
    )


def test_a_smaller_threat_is_no_wrong_answer() -> None:
    facts = TurnFacts(
        True, verdict=_THREAT, threat_result=AnswerResult.SMALLER_THREAT, move_drop=0.0
    )
    assert score_turn(facts) == TurnScore(threat=Part(1, 3), safe_move=Part(1, 1))


def test_a_spotted_hidden_threat_earns_as_much_as_a_plain_one() -> None:
    """D-77: the verdict is unclear, since every answer was accepted."""
    accepted = TurnFacts(True, verdict=_UNCLEAR, threat_result=AnswerResult.ACCEPTED_UNCLEAR)
    assert score_turn(accepted) == TurnScore(threat=Part(1, 1))
    spotted = replace(accepted, spotted_hidden_threat=True)
    assert score_turn(spotted) == TurnScore(threat=Part(3, 3))
    assert score_turn(replace(spotted, answer_void=True)) == TurnScore()


def test_an_answer_that_was_graded_too_late_is_unscored_and_the_move_scores() -> None:
    """D2: the player never saw the verdict."""
    facts = TurnFacts(
        True,
        verdict=_THREAT,
        threat_result=AnswerResult.MISSED,
        answer_void=True,
        move_drop=0.0,
    )
    assert score_turn(facts) == TurnScore(safe_move=Part(1, 1))


def test_nothing_answered_or_graded_scores_nothing() -> None:
    assert score_turn(TurnFacts(True)) == TurnScore()
    # Answered, but the threat grading failed.
    ungraded = TurnFacts(True, threat_result=AnswerResult.CAUGHT)
    assert score_turn(ungraded) == TurnScore()
    # The critical question was asked and the player moved without answering it.
    unasked = TurnFacts(True, is_critical=True, move_drop=0.3)
    assert score_turn(unasked) == TurnScore(safe_move=Part(0, 1))


def test_no_combination_scores_more_than_possible() -> None:
    options = itertools.product(
        (True, False),
        (None, *QuestionVerdict),
        (None, *(r for r in AnswerResult if r != AnswerResult.TIMEOUT)),
        (True, False),
        (True, False),
        (None, True, False),
        (None, True, False),
        (None, 0.0, 0.07, 0.12, 0.5),
    )
    for values in options:
        verdict, result = values[1], values[2]
        if verdict in (_NONE, _UNCLEAR) and result in (
            AnswerResult.CAUGHT,
            AnswerResult.SMALLER_THREAT,
        ):
            continue  # `grade_answer` never gives these without a threat.
        score = score_turn(TurnFacts(*values))
        assert 0 <= score.scored <= score.possible <= 7
