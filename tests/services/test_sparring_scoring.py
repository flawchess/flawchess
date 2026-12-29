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
        (0.0, Part(2, 2), Part(0, 0)),
        (0.049, Part(2, 2), Part(0, 0)),
        (0.05, Part(1, 2), Part(0, 0)),
        (0.099, Part(1, 2), Part(0, 0)),
        # A mistake: no points for the critical move, still no blunder.
        (0.10, Part(0, 2), Part(0, 0)),
        (0.149, Part(0, 2), Part(0, 0)),
        # D-90: a blunder takes back the point of the guess.
        (0.15, Part(0, 2), Part(-1, 0)),
    ],
)
def test_the_move_by_its_cost(drop: float, critical: Part, safe: Part) -> None:
    facts = TurnFacts(True, is_critical=True, guessed_critical=True, move_drop=drop)
    assert score_turn(facts) == TurnScore(
        guess=Part(1, 1), critical_move=critical, safe_move=safe, is_blunder=drop >= 0.15
    )


@pytest.mark.parametrize(
    ("verdict", "result", "taken", "turn"),
    [
        (_THREAT, AnswerResult.CAUGHT, Part(-3, 0), Part(0, 3)),
        (_THREAT, AnswerResult.SMALLER_THREAT, Part(-1, 0), Part(0, 3)),
        (_THREAT, AnswerResult.MISSED, Part(0, 0), Part(0, 3)),
        # A turn that offered less counts as much as a missed threat.
        (_NONE, AnswerResult.CORRECT_NONE, Part(-1, 2), Part(0, 3)),
        (_NONE, AnswerResult.FALSE_ALARM, Part(0, 2), Part(0, 3)),
        (None, None, Part(0, 3), Part(0, 3)),
    ],
)
def test_a_blunder_takes_back_what_the_turn_earned(
    verdict: QuestionVerdict | None, result: AnswerResult | None, taken: Part, turn: Part
) -> None:
    """D-90."""
    score = score_turn(TurnFacts(True, verdict=verdict, threat_result=result, move_drop=0.3))
    assert (score.safe_move, score.is_blunder) == (taken, True)
    assert Part(score.scored, score.possible) == turn


def test_a_safe_move_earns_a_point_only_without_the_threat_check() -> None:
    """D-90: a game with the blunder check alone could not score otherwise."""
    safe = TurnFacts(True, check_threat=False, move_drop=0.0)
    assert score_turn(safe) == TurnScore(safe_move=Part(1, 1))
    blunder = replace(safe, move_drop=0.3)
    assert score_turn(blunder) == TurnScore(safe_move=Part(0, 3), is_blunder=True)
    unchecked = replace(blunder, check_blunder=False)
    assert score_turn(unchecked) == TurnScore()


@pytest.mark.parametrize(("critical", "guess"), itertools.product((True, False), repeat=2))
def test_the_guess(critical: bool, guess: bool) -> None:
    facts = TurnFacts(False, is_critical=critical, guessed_critical=guess)
    assert score_turn(facts).guess == Part(int(critical == guess), 1)


@pytest.mark.parametrize("guess", [True, False])
@pytest.mark.parametrize("drop", [0.0, 0.07, 0.12])
def test_the_move_at_a_decoy_earns_nothing(guess: bool, drop: float) -> None:
    """D-92: where several moves are good, a good one is a safe move and no more."""
    facts = TurnFacts(True, is_critical=False, guessed_critical=guess, move_drop=drop)
    assert score_turn(facts) == TurnScore(guess=Part(int(not guess), 1), safe_move=Part(0, 0))


def test_a_blunder_at_a_decoy_takes_back_the_guess() -> None:
    """D-90 still holds: at least 3 possible points."""
    facts = TurnFacts(True, is_critical=False, guessed_critical=False, move_drop=0.3)
    assert score_turn(facts) == TurnScore(guess=Part(1, 1), safe_move=Part(-1, 2), is_blunder=True)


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
        safe_move=Part(0, 0),
    )


def test_a_smaller_threat_is_no_wrong_answer() -> None:
    facts = TurnFacts(
        True, verdict=_THREAT, threat_result=AnswerResult.SMALLER_THREAT, move_drop=0.0
    )
    assert score_turn(facts) == TurnScore(threat=Part(1, 3), safe_move=Part(0, 0))


def test_a_spotted_hidden_threat_earns_as_much_as_a_plain_one() -> None:
    """D-77: the verdict is unclear, since every answer was accepted."""
    accepted = TurnFacts(True, verdict=_UNCLEAR, threat_result=AnswerResult.ACCEPTED_UNCLEAR)
    assert score_turn(accepted) == TurnScore(threat=Part(1, 1))
    spotted = replace(accepted, spotted_hidden_threat=True)
    assert score_turn(spotted) == TurnScore(threat=Part(3, 3))
    assert score_turn(replace(spotted, answer_void=True)) == TurnScore()


def test_an_answer_that_was_graded_too_late_is_unscored() -> None:
    """D2: the player never saw the verdict."""
    facts = TurnFacts(
        True,
        verdict=_THREAT,
        threat_result=AnswerResult.MISSED,
        answer_void=True,
        move_drop=0.0,
    )
    assert score_turn(facts) == TurnScore(safe_move=Part(0, 0))
    blunder = score_turn(replace(facts, move_drop=0.3))
    assert blunder == TurnScore(safe_move=Part(0, 3), is_blunder=True)


def test_nothing_answered_or_graded_scores_nothing() -> None:
    assert score_turn(TurnFacts(True)) == TurnScore()
    # Answered, but the threat grading failed.
    ungraded = TurnFacts(True, threat_result=AnswerResult.CAUGHT)
    assert score_turn(ungraded) == TurnScore()
    # The critical question was asked and the player moved without answering it.
    unasked = TurnFacts(True, is_critical=True, move_drop=0.3)
    assert score_turn(unasked) == TurnScore(safe_move=Part(0, 3), is_blunder=True)


def test_no_combination_scores_more_than_possible() -> None:
    options = itertools.product(
        (True, False),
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
        verdict, result = values[2], values[3]
        if verdict is not None and not values[1]:
            continue  # Without the threat check no threat is graded.
        if verdict in (_NONE, _UNCLEAR) and result in (
            AnswerResult.CAUGHT,
            AnswerResult.SMALLER_THREAT,
        ):
            continue  # `grade_answer` never gives these without a threat.
        score = score_turn(TurnFacts(*values))
        assert 0 <= score.scored <= score.possible <= 6
