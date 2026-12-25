"""Which graded threat questions are asked (Phase 285, SEED-261220-s7t): AC-1, AC-2, AC-3.

The two rules on stubbed verdicts and a stubbed Maia, and the real model against the analysis the
seed's numbers come from (`tests/fixtures/threat_check/maia_key_reference.json`).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from typing import Any

import chess
import pytest
import pytest_asyncio

from app.services import maia_engine
from app.services import threat_check_asking as asking
from app.services.threat_check_asking import (
    MaiaAsker,
    MaiaPolicy,
    key_probability,
    policy_from_json,
    policy_json,
)
from app.services.threat_check_rules import THREAT_KEY_MIN_MAIA_PROB, THREAT_MAIA_DEFAULT_ELO
from app.services.threat_grader import (
    GradedLine,
    LineKind,
    ThreatVerdict,
    Verdict,
    is_engine_only,
    null_move_board,
)
from app.services.threat_search import GradedQuestion
from tests.threat_check_stubs import FixedPolicy

_KEY = "e7e5"
_OTHER = "d7d5"
_ELO = 1480


def _line(
    move: str = _KEY,
    *,
    kind: LineKind = "threat",
    pays: int = 0,
    material: int | None = 0,
    mate_ply: int | None = None,
) -> GradedLine:
    return GradedLine(
        move=move,
        pv=(move,),
        es_after=0.2,
        gain=0.3,
        material=material,
        mate_ply=mate_ply,
        win_depth=None,
        kind=kind,
        pays=pays,
    )


def _graded(
    *lines: GradedLine, verdict: Verdict = "threat", moves: tuple[str, ...] | None = None
) -> GradedQuestion:
    key = tuple(line.move for line in lines if line.kind == "threat") if moves is None else moves
    return GradedQuestion(es_before=0.5, verdict=ThreatVerdict(verdict, key, tuple(lines)))


def _asker(probs: Mapping[str, float] | None) -> tuple[MaiaAsker, FixedPolicy]:
    policy = FixedPolicy(probs)
    return MaiaAsker(policy=policy, is_available=lambda: True), policy


# ---------------------------------------------------------------------------
# AC-1: engine-only keys
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "engine_only"),
    [
        (_line(pays=1), False),  # a capture that pays on its own square
        (_line(mate_ply=2), False),  # a mate
        (_line(material=1), False),  # a one-pawn win found by the material search stays asked
        (_line(material=3), False),
        (_line(material=0), True),  # the engine test alone
        (_line(material=None), True),
    ],
)
def test_a_key_is_engine_only_without_a_paying_capture_a_mate_or_a_forced_win(
    line: GradedLine, engine_only: bool
) -> None:
    assert is_engine_only(_graded(line).verdict) is engine_only


def test_one_concrete_key_line_is_enough() -> None:
    assert not is_engine_only(_graded(_line(), _line(_OTHER, material=2)).verdict)


def test_only_the_key_lines_count() -> None:
    # A near line or a smaller threat next to an engine-only key shows nothing for the key.
    near = _line(_OTHER, kind="near", material=3, pays=3)
    assert is_engine_only(_graded(_line(), near).verdict)


@pytest.mark.asyncio
async def test_an_engine_only_key_is_not_asked() -> None:
    asker, policy = _asker({_KEY: 0.9})
    decision = await asker.decide(chess.Board(), _graded(_line()), _ELO)
    assert (decision.asked, decision.not_asked) == (False, "engine_only")
    assert asker.excluded == 1
    # AC-3: the rule needs only the key, so Maia was not asked.
    assert policy.calls == []


@pytest.mark.asyncio
async def test_the_switch_asks_engine_only_keys_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asking, "ENGINE_ONLY_KEYS_ASKED", True)
    asker, _ = _asker({_KEY: 0.9})
    decision = await asker.decide(chess.Board(), _graded(_line()), _ELO)
    assert decision.asked


# ---------------------------------------------------------------------------
# AC-2: the Maia cut
# ---------------------------------------------------------------------------


def test_the_key_probability_is_the_sum_over_the_accepted_moves() -> None:
    probs = {_KEY: 0.1, _OTHER: 0.07, "a7a6": 0.5}
    assert key_probability(probs, (_KEY, _OTHER)) == pytest.approx(0.17)
    assert key_probability(probs, (_OTHER, _KEY)) == key_probability(probs, (_KEY, _OTHER))
    # A move Maia does not list (not legal there) adds nothing, and a repeated move counts once.
    assert key_probability(probs, (_KEY, "h7h5", _KEY)) == pytest.approx(0.1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prob", "asked"),
    [(0.1499, False), (THREAT_KEY_MIN_MAIA_PROB, True), (0.1501, True), (0.0, False)],
)
async def test_a_key_below_the_cut_is_not_asked(prob: float, asked: bool) -> None:
    asker, _ = _asker({_KEY: prob, _OTHER: 1 - prob})
    decision = await asker.decide(chess.Board(), _graded(_line(pays=1)), _ELO)
    assert decision.asked is asked
    assert decision.not_asked == (None if asked else "maia_cut")
    assert asker.excluded == (0 if asked else 1)
    # The policy that was read is kept either way.
    assert decision.policy is not None and decision.policy.probs[_KEY] == prob


@pytest.mark.asyncio
async def test_two_key_moves_pass_the_cut_together() -> None:
    asker, _ = _asker({_KEY: 0.08, _OTHER: 0.08})
    graded = _graded(_line(pays=1), _line(_OTHER, pays=1))
    assert (await asker.decide(chess.Board(), graded, _ELO)).asked


@pytest.mark.asyncio
async def test_maia_reads_the_null_move_board_at_the_pinned_elo() -> None:
    board = chess.Board()
    board.push_san("e4")
    asker, policy = _asker({_KEY: 0.9})
    await asker.decide(board, _graded(_line(pays=1)), _ELO)
    # Black is to move in the question; after the pass the opponent (White) moves again.
    assert policy.calls == [(null_move_board(board).fen(), float(_ELO))]
    assert null_move_board(board).turn == chess.WHITE


@pytest.mark.asyncio
async def test_a_game_without_a_rating_is_read_at_the_default_level() -> None:
    asker, policy = _asker({_KEY: 0.9})
    await asker.decide(chess.Board(), _graded(_line(pays=1)), None)
    assert [elo for _, elo in policy.calls] == [THREAT_MAIA_DEFAULT_ELO]


@pytest.mark.asyncio
async def test_the_decision_is_made_on_the_stored_rounding() -> None:
    # 0.14996 rounds to 0.15: what is stored says "asked", so the build says it too, and a
    # regrade that reads the stored policy back arrives at the same answer.
    asker, _ = _asker({_KEY: 0.14996})
    decision = await asker.decide(chess.Board(), _graded(_line(pays=1)), _ELO)
    assert decision.asked and decision.policy is not None
    stored = policy_from_json(policy_json(decision.policy))
    assert stored == MaiaPolicy(float(_ELO), {_KEY: 0.15})
    again, policy = _asker({_KEY: 0.0})
    assert (await again.decide(chess.Board(), _graded(_line(pays=1)), _ELO, stored)).asked
    assert policy.calls == []


# ---------------------------------------------------------------------------
# AC-3: no inference where none is needed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["none", "unclear"])
async def test_a_question_without_a_threat_is_asked_without_maia(verdict: Verdict) -> None:
    asker, policy = _asker({_KEY: 0.0})
    graded = _graded(
        _line(kind="near"), verdict=verdict, moves=(_KEY,) if verdict == "unclear" else ()
    )
    decision = await asker.decide(chess.Board(), graded, _ELO)
    assert decision.asked and decision.policy is None
    assert policy.calls == [] and asker.inferences == 0


@pytest.mark.asyncio
async def test_a_stored_policy_of_the_same_elo_saves_the_inference() -> None:
    asker, policy = _asker({_KEY: 0.0})
    stored = MaiaPolicy(float(_ELO), {_KEY: 0.4})
    decision = await asker.decide(chess.Board(), _graded(_line(pays=1)), _ELO, stored)
    assert decision.asked and decision.policy == stored
    assert (asker.stored_hits, asker.inferences, policy.calls) == (1, 0, [])
    # Read at another Elo it is no answer for this window: Maia is asked.
    other = MaiaPolicy(float(_ELO + 100), {_KEY: 0.4})
    decision = await asker.decide(chess.Board(), _graded(_line(pays=1)), _ELO, other)
    assert not decision.asked and asker.inferences == 1


@pytest.mark.asyncio
async def test_no_answer_from_maia_is_no_rule() -> None:
    asker, _ = _asker(None)
    decision = await asker.decide(chess.Board(), _graded(_line(pays=1)), _ELO)
    assert (decision.asked, decision.not_asked, decision.policy) == (False, "no_maia", None)
    # Not an exclusion: the caller treats it like a failed search.
    assert (asker.excluded, asker.unanswered) == (0, 1)


@pytest.mark.asyncio
async def test_an_inference_that_raises_is_one_without_an_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Review fix (Phase 285): the exception left the build and took every window of the run
    # with it. It is reported and read as "no answer".
    async def broken(fen: str, elo: float) -> Mapping[str, float] | None:
        raise RuntimeError("the ONNX run failed")

    captured: list[BaseException] = []
    monkeypatch.setattr(asking.sentry_sdk, "capture_exception", captured.append)
    asker = MaiaAsker(policy=broken, is_available=lambda: True)
    result = await asker.decide(chess.Board(), _graded(_line(pays=1)), _ELO)
    assert result.not_asked == "no_maia" and result.policy is None
    assert (asker.unanswered, asker.excluded, asker.inferences) == (1, 0, 1)
    assert len(captured) == 1 and isinstance(captured[0], RuntimeError)
    # Counted and kept as text: the operator scripts, which have no Sentry, end their run on it.
    assert (asker.failures, asker.last_failure) == (1, "RuntimeError: the ONNX run failed")


@pytest.mark.asyncio
async def test_a_cancelled_inference_is_not_swallowed() -> None:
    # Ctrl-C in the fill script and a shutdown cancel the builders: that must get through.
    async def cancelled(fen: str, elo: float) -> Mapping[str, float] | None:
        raise asyncio.CancelledError

    asker = MaiaAsker(policy=cancelled, is_available=lambda: True)
    with pytest.raises(asyncio.CancelledError):
        await asker.decide(chess.Board(), _graded(_line(pays=1)), _ELO)
    assert (asker.failures, asker.unanswered) == (0, 0)


def test_the_production_asker_follows_the_maia_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(maia_engine, "_session", None)
    assert MaiaAsker().available() is False
    monkeypatch.setattr(maia_engine, "_session", object())
    assert MaiaAsker().available() is True


def test_a_question_without_a_policy_reads_as_none() -> None:
    assert policy_json(None) is None
    assert policy_from_json(None) is None


# ---------------------------------------------------------------------------
# AC-2: the real model against the seed's analysis
# ---------------------------------------------------------------------------

_REFERENCE = Path(__file__).resolve().parents[1] / "fixtures/threat_check/maia_key_reference.json"
# The stored probabilities are rounded to four places per move; a key has up to three moves.
_ROUNDING = 2e-4


def _reference_questions() -> list[dict[str, Any]]:
    return json.loads(_REFERENCE.read_text())["questions"]


@pytest_asyncio.fixture
async def real_maia() -> AsyncIterator[None]:
    """The vendored model in this process, as the app loads it. Skipped without the
    `maia-inference` group; CI and the pre-merge gate install it."""
    pytest.importorskip("onnxruntime")
    await maia_engine.start_maia(intra_op_num_threads=1)
    if not maia_engine.is_maia_available():
        await maia_engine.stop_maia()
        pytest.skip("the vendored Maia model could not be loaded")
    yield
    await maia_engine.stop_maia()


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_maia")
async def test_the_key_probability_matches_the_seeds_analysis() -> None:
    # The reference is temp/threat-check/maia-threat/maia_threat.py: the board from the window's
    # start FEN and moves, the null-move board, the whole policy at the responder's pinned Elo,
    # summed over the key. Its numbers are the ones the 15% cut was chosen on.
    asker = MaiaAsker()
    decisions: list[bool] = []
    for question in _reference_questions():
        board = chess.Board(question["start_fen"])
        for uci in question["move_ucis"].split()[: question["ply"] - question["first_ply"]]:
            board.push_uci(uci)
        assert null_move_board(board).fen() == question["null_fen"]
        key = tuple(question["key_ucis"].split())
        graded = _graded(*(_line(move, pays=1) for move in key))
        decision = await asker.decide(board, graded, question["responder_elo"])
        assert decision.policy is not None
        assert key_probability(decision.policy.probs, key) == pytest.approx(
            question["p_key"], abs=_ROUNDING
        )
        assert decision.asked is (question["p_key"] >= THREAT_KEY_MIN_MAIA_PROB)
        assert sum(decision.policy.probs.values()) == pytest.approx(1.0, abs=5e-3)
        decisions.append(decision.asked)
    # The fixture holds four questions under the cut and six at or above it.
    assert decisions == [False] * 4 + [True] * 6
    assert asker.inferences == len(decisions)
