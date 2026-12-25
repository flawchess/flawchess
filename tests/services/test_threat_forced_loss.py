"""A threat only the engine test finds is asked when its loss is forced (rule round 9).

The material search sees four plies, so a queen trapped now and taken three moves later was
"engine-only" and left out of Threat Check, like the keys nobody can explain. The owner's cases of
both kinds are recorded in `tests/fixtures/threat_check/forced_loss_fixture.json`; no engine here.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import chess
import pytest

from app.services.engine import PvLine
from app.services.threat_check_asking import MaiaAsker
from app.services.threat_check_rules import (
    FORCED_LOSS_DEFENCES,
    FORCED_LOSS_ES_MARGIN,
    FORCED_LOSS_MIN_MATERIAL,
    THREAT_VETO_NODES,
)
from app.services.threat_grader import (
    EngineLine,
    GradedLine,
    is_engine_only,
    null_move_board,
    player_es,
    with_forced_loss,
)
from app.services.threat_search import (
    EvidenceSearch,
    GradedQuestion,
    SearchRecord,
    evidence_from_json,
    grade_question,
)
from tests.threat_check_stubs import FixedPolicy

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "threat_check" / "forced_loss_fixture.json"
_ENTRIES: list[dict[str, Any]] = json.loads(_FIXTURE.read_text())["entries"]
_ELO = 1480

# White's queen went to b7 for a pawn. After the pass ...Rb8 traps it.
_TRAP_FEN = _ENTRIES[0]["fen"]
_THREAT = "a8b8"
# Qa7 Qc8, and Black takes the queen for a rook and more.
_QUEEN_LOST = tuple("b7a7 d8c8 f3e5 b8b7 a7b7 c8b7 c1d2 f8d6 f1c1".split())
# Bad moves, but legal ones, and nobody takes anything.
_NOTHING_LOST = tuple("b7a7 h6h5 h2h3 h5h4 a7e3 f8e7 e3d2 e8f8 d2d1".split())


def _is_forced_search(record: SearchRecord) -> bool:
    return (record.multipv, record.nodes) == (FORCED_LOSS_DEFENCES, THREAT_VETO_NODES)


async def _graded(entry: dict[str, Any]) -> tuple[GradedQuestion, EvidenceSearch]:
    search = EvidenceSearch(evidence_from_json(entry["evidence"]))
    graded = await grade_question(chess.Board(entry["fen"]), None, search)
    assert graded is not None and search.failed == 0
    return graded, search


@pytest.mark.asyncio
@pytest.mark.parametrize("entry", _ENTRIES, ids=lambda entry: entry["name"])
async def test_the_owners_cases(entry: dict[str, Any]) -> None:
    graded, _ = await _graded(entry)
    verdict = graded.verdict
    # The rule says which question is asked. Verdict and key are the grader's, as before.
    assert (verdict.verdict, list(verdict.moves)) == ("threat", entry["key"])
    assert is_engine_only(verdict) is not entry["forced"]
    asker = MaiaAsker(policy=FixedPolicy(dict.fromkeys(entry["key"], 1.0)))
    asking = await asker.decide(chess.Board(entry["fen"]), graded, _ELO)
    assert asking.not_asked == (None if entry["forced"] else "engine_only")


@pytest.mark.asyncio
async def test_the_solution_gets_the_material_and_the_best_defence() -> None:
    graded, _ = await _graded(_ENTRIES[0])
    line = next(line for line in graded.verdict.lines if line.move == _THREAT)
    assert line.forced and (line.material or 0) >= FORCED_LOSS_MIN_MATERIAL
    # What the threat costs is still the number the key was graded with.
    assert line.gain is not None and line.es_after is not None
    best_defence = next(r for r in graded.evidence if _is_forced_search(r)).lines[0]
    assert line.pv == (_THREAT, *best_defence.pv)


@pytest.mark.asyncio
async def test_a_regrade_reads_the_extra_search_from_the_evidence() -> None:
    graded, search = await _graded(_ENTRIES[0])
    assert sum(_is_forced_search(record) for record in graded.evidence) == 1
    assert (search.hits, search.misses) == (len(_ENTRIES[0]["evidence"]), 0)


@pytest.mark.asyncio
async def test_a_failed_extra_search_gives_no_question() -> None:
    # Stored as engine-only it would turn the anchor down although nothing was found out.
    records = [r for r in evidence_from_json(_ENTRIES[0]["evidence"]) if not _is_forced_search(r)]
    search = EvidenceSearch(records)
    assert await grade_question(chess.Board(_TRAP_FEN), None, search) is None
    assert search.failed == 1


@pytest.mark.asyncio
async def test_a_concrete_key_costs_no_extra_search() -> None:
    # A rook hangs after the pass: the material search finds the threat.
    asked: list[int] = []

    async def search(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        asked.append(multipv)
        return [PvLine(cp=0, mate=None, pv=(m.uci(),)) for m in list(board.legal_moves)[:multipv]]

    graded = await grade_question(chess.Board("4k3/8/8/3q4/8/8/8/3BK2R w - - 0 1"), 0.5, search)
    assert graded is not None and graded.verdict.verdict == "threat"
    assert not is_engine_only(graded.verdict)
    assert FORCED_LOSS_DEFENCES not in asked


# ---------------------------------------------------------------------------
# with_forced_loss: White to pass, Black's threat ...Rb8
# ---------------------------------------------------------------------------

_LINE = GradedLine(
    move=_THREAT,
    pv=(_THREAT,),
    es_after=0.2,
    gain=0.4,
    material=0,
    mate_ply=None,
    win_depth=None,
    kind="threat",
)
# White's score after the two kinds of defence: the first one is the best.
_BEST_CP = -300


def _reply(
    pv: Sequence[str] = _QUEEN_LOST, cp: int | None = _BEST_CP, mate: int | None = None
) -> EngineLine:
    return EngineLine(pv=tuple(pv), cp=cp, mate=mate)


def _proven(*replies: EngineLine) -> GradedLine | None:
    return with_forced_loss(null_move_board(chess.Board(_TRAP_FEN)), _LINE, replies)


def _es(cp: int) -> float:
    es = player_es(cp, None, chess.WHITE)
    assert es is not None
    return es


def test_every_good_defence_must_lose_the_material() -> None:
    proven = _proven(_reply(), _reply(cp=_BEST_CP - 10))
    assert proven is not None and proven.material == 4
    # Bug this rule must not bring back (Disagree report 13): in the main line the defender gives
    # material up, but another defence, as good, loses nothing.
    assert _proven(_reply(), _reply(_NOTHING_LOST, cp=_BEST_CP - 10)) is None


def test_a_much_worse_defence_does_not_count() -> None:
    worse = -600
    assert _es(_BEST_CP) - _es(worse) > FORCED_LOSS_ES_MARGIN
    assert _proven(_reply(), _reply(_NOTHING_LOST, cp=worse)) is not None


def test_a_line_too_short_to_tell_proves_nothing() -> None:
    assert _proven(_reply(("b7a7",))) is None
    assert _proven() is None


def test_mated_in_every_defence_is_a_mate_threat() -> None:
    # Black mates two moves after ...Rb8: the threat is ply 0, White's replies 1 and 3, mate 4.
    proven = _proven(_reply(_NOTHING_LOST, cp=None, mate=-2), _reply(cp=None, mate=-1))
    assert proven is not None
    assert (proven.mate_ply, proven.material) == (4, 0)


def test_a_defence_that_only_loses_material_beats_one_that_is_mated() -> None:
    proven = _proven(_reply(), _reply(_NOTHING_LOST, cp=None, mate=-1))
    assert proven is not None
    assert (proven.mate_ply, proven.material) == (None, 4)


def test_white_mating_is_no_forced_loss() -> None:
    assert _proven(_reply(_NOTHING_LOST, cp=None, mate=3)) is None
