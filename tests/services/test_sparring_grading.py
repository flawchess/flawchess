"""Sparring's threat key where the live material search does not see the threat (Phase 288).

It runs out of nodes (D-24, D-62): the real grader and material search on positions of the owner's
game (UAT, 2026-12-24), with recorded engine lines and a node cap that small that the search is
capped at once. Or the loss lies past its horizon (D-66).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import chess
import pytest

from app.services import sparring_grading
from app.services.engine import PvLine
from app.services.sparring_grading import ThreatGrade, grade_turn
from app.services.threat_grader import GradedLine, LineKind, ThreatVerdict, null_move_board
from app.services.threat_material import forced_wins_or_shallower
from app.services.threat_search import EvidenceSearch, evidence_from_json

_ELO = 1500.0
# Enough for the search of depth 0 on these positions, not for any deeper one.
_TINY_CAP = 1_000

# 18...Rxd2: the rook is on the queen, and the queen can take it.
_ROOK_ON_QUEEN = "5r1k/ppp1q1pp/2n5/7b/4n3/1BR1PNPP/PP1rQ1P1/5RK1 w - - 0 19"
# A move earlier: ...Nxc3 wins the most, three other captures win nearly as much.
_FOUR_CAPTURES = "3r1r1k/ppp1q1pp/2n5/7b/4n3/1BR1PNPP/PP1N2P1/3Q1RK1 w - - 7 18"
_QUIET = "r1bq1rk1/2p1bppp/p1np1n2/1p2p3/4P3/1BP2N2/PP1P1PPP/RNBQR1K1 w - - 1 9"


def _lines(*lines: tuple[int, str]) -> tuple[PvLine, ...]:
    return tuple(PvLine(cp=cp, mate=None, pv=tuple(pv.split())) for cp, pv in lines)


# The engine's lines by position: the player's two best moves, and the bot's four after a pass.
_RECORDED: Mapping[str, tuple[tuple[PvLine, ...], tuple[PvLine, ...]]] = {
    _ROOK_ON_QUEEN: (
        _lines((-389, "f3d2 h5e2 f1f8 e7f8"), (-422, "e2e1 d2d8 c3c4 h5f3")),
        _lines(
            (-755, "d2e2 g3g4 e4c3 g4h5"),
            (-662, "h5f3 e2d2 e4d2 f1f2"),
            (-507, "f8f3 g2f3 d2e2 f3e4"),
            (-488, "d2d8 b3c2 e4c3 b2c3"),
        ),
    ),
    _FOUR_CAPTURES: (
        _lines((-181, "d1c2 h5f3 d2f3 e4c3"), (-202, "d1c1 e4c3 c1c3 h5f3")),
        _lines(
            (-478, "e4c3 d1e1 h5f3 d2f3"),
            (-469, "h5f3 f1f3 f8f3 d1f3"),
            (-438, "e4d2 d1d2 d8d2 f3d2"),
            (-418, "d8d2 d1d2 e4d2 f3d2"),
        ),
    ),
    _QUIET: (
        _lines((54, "h2h3 c6a5 b3c2 c7c5"), (30, "a2a4 c8d7 d2d4 h7h6")),
        _lines(
            (9, "c6a5 b3c2 c7c5 d2d4"),
            (19, "f8e8 h2h3 c6a5 b3c2"),
            (29, "c8e6 d2d4 e6g4 d4d5"),
            (30, "h7h6 h2h3 f8e8 d2d4"),
        ),
    ),
}


async def _sees_every_threat(fen: str, elo: float) -> Mapping[str, float]:
    return {move.uci(): 1.0 for move in chess.Board(fen).legal_moves}


async def _sees_no_threat(fen: str, elo: float) -> Mapping[str, float]:
    return {}


async def _capped_threat(fen: str, monkeypatch: pytest.MonkeyPatch) -> ThreatGrade:
    """The live threat grade of the position, from a material search that hit its cap."""
    question = chess.Board(fen)
    top, null_lines = _RECORDED[fen]

    async def search(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        if board.fen() == question.fen():
            return top[:multipv]
        if board.fen() == null_move_board(question).fen():
            return null_lines
        # The veto's search of one smaller threat: it costs the player nothing, so it stays.
        return top[:1]

    capped = forced_wins_or_shallower(null_move_board(question), node_cap=_TINY_CAP)
    assert not capped.complete
    monkeypatch.setattr(sparring_grading, "LIVE_MATERIAL_NODE_CAP", _TINY_CAP)
    grade = await grade_turn(
        question, search, with_threat=True, elo=_ELO, policy=_sees_every_threat
    )
    assert grade is not None and grade.threat is not None
    return grade.threat


async def test_a_threat_that_a_capped_search_found_is_a_threat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The owner's UAT: "Unclear" with a rook on the queen, so "No threat" was accepted too."""
    threat = await _capped_threat(_ROOK_ON_QUEEN, monkeypatch)
    assert (threat.verdict, threat.unclear_reason) == ("threat", None)
    assert threat.moves == ("d2e2",)


async def test_a_capped_search_leaves_other_material_wins_as_smaller_threats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """...Bxf3 is in the key of the finished search, and ...Rxd2 (the owner's arrow, and the bot's
    next move) was a false alarm."""
    threat = await _capped_threat(_FOUR_CAPTURES, monkeypatch)
    assert threat.verdict == "threat"
    assert threat.moves == ("e4c3",)
    assert {"h5f3", "e4d2", "d8d2"} <= set(threat.smaller)


async def test_no_threat_from_a_capped_search_stays_unclear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    threat = await _capped_threat(_QUIET, monkeypatch)
    assert (threat.verdict, threat.unclear_reason) == ("unclear", "node_cap")
    assert threat.moves == ()


def _line(move: str, kind: LineKind) -> GradedLine:
    return GradedLine(
        move=move,
        pv=(move,),
        es_after=0.2,
        gain=0.2,
        material=1,
        mate_ply=None,
        win_depth=None,
        kind=kind,
        pays=1,
    )


def _verdict(*, complete: bool = True, unconfirmed: tuple[str, ...] = ()) -> ThreatVerdict:
    lines = (_line("d2e2", "threat"), _line("h5f3", "near"), _line("a7a6", "quiet"))
    return ThreatVerdict("threat", ("d2e2",), lines, complete, unconfirmed=unconfirmed)


async def test_a_key_whose_own_confirmation_was_capped_stays_unclear() -> None:
    verdict = _verdict(complete=False, unconfirmed=("d2e2",))
    threat = await sparring_grading._threat_key(
        verdict, chess.Board(_ROOK_ON_QUEEN), _ELO, _sees_every_threat
    )
    assert (threat.verdict, threat.unclear_reason) == ("unclear", "node_cap")


async def test_a_win_as_strong_as_the_key_counts_as_a_smaller_threat() -> None:
    """Rule round 10 of the grader, as in the drill. Another near-threat stays a wrong arrow."""
    verdict = _verdict()
    board = chess.Board(_ROOK_ON_QUEEN)
    assert (
        await sparring_grading._threat_key(verdict, board, _ELO, _sees_every_threat)
    ).smaller == ()
    lines = tuple(replace(line, close=line.move == "h5f3") for line in verdict.lines)
    close = await sparring_grading._threat_key(
        replace(verdict, lines=lines), board, _ELO, _sees_every_threat
    )
    assert close.smaller == ("h5f3",)


async def test_a_pawn_win_one_defence_holds_counts_next_to_an_unclear_key() -> None:
    """Review of rule round 10: such a win costs little, so the arrow's own search called it a false
    alarm, while the same arrow counts where no other threat stands next to it."""
    verdict = _verdict()
    lines = tuple(replace(line, held=line.move == "h5f3") for line in verdict.lines)
    held, board = replace(verdict, lines=lines), chess.Board(_ROOK_ON_QUEEN)
    asked = await sparring_grading._threat_key(held, board, _ELO, _sees_every_threat)
    assert (asked.verdict, asked.smaller) == ("threat", ())
    hidden = await sparring_grading._threat_key(held, board, _ELO, _sees_no_threat)
    assert (hidden.verdict, hidden.smaller) == ("unclear", ("h5f3",))


async def test_another_costly_line_next_to_an_unclear_key_gets_its_own_search() -> None:
    """It was a false alarm for being among the graded lines; outside them it was accepted."""
    board = chess.Board(_ROOK_ON_QUEEN)
    asked = await sparring_grading._threat_key(_verdict(), board, _ELO, _sees_every_threat)
    assert (asked.verdict, asked.graded) == ("threat", ("d2e2", "h5f3", "a7a6"))
    hidden = await sparring_grading._threat_key(_verdict(), board, _ELO, _sees_no_threat)
    assert (hidden.verdict, hidden.unclear_reason) == ("unclear", "maia_cut")
    assert hidden.graded == ("d2e2", "a7a6")


# ---------------------------------------------------------------------------
# D-66: threats past the material search's horizon
# ---------------------------------------------------------------------------

_FORCED_LOSS_FIXTURE = (
    Path(__file__).parents[1] / "fixtures" / "threat_check" / "forced_loss_fixture.json"
)
# After 11...Nb4 of the owner's game (UAT, 2026-12-25): ...Rb8 traps the queen.
_TRAPPED_QUEEN = json.loads(_FORCED_LOSS_FIXTURE.read_text())["entries"][0]


async def _trapped_queen(*, extra_search_works: bool) -> ThreatGrade:
    question = chess.Board(_TRAPPED_QUEEN["fen"])
    recorded = EvidenceSearch(evidence_from_json(_TRAPPED_QUEEN["evidence"]))

    async def search(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        if board.fen() == question.fen():
            return await recorded(board, 1)
        return (
            None if deep and not extra_search_works else await recorded(board, multipv, deep=deep)
        )

    grade = await grade_turn(
        question, search, with_threat=True, elo=_ELO, policy=_sees_every_threat
    )
    assert grade is not None and grade.threat is not None
    return grade.threat


async def test_a_trapped_queen_is_a_threat_although_it_falls_later() -> None:
    """It was "unclear": the queen falls after the material search's four plies."""
    threat = await _trapped_queen(extra_search_works=True)
    assert (threat.verdict, threat.unclear_reason) == ("threat", None)
    assert threat.moves == ("a8b8",)


async def test_without_the_extra_search_the_key_stays_unclear() -> None:
    threat = await _trapped_queen(extra_search_works=False)
    assert (threat.verdict, threat.unclear_reason) == ("unclear", "engine_only")
