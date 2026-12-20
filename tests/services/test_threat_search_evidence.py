"""The engine answers behind a key are kept and answer a second grading (SEED-261220-e4v).

`grade_question` returns the searches it consumed. Stored with the question, they let a rule round
grade the position again without the engine. No database and no engine here: a stub search.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor

import chess
import pytest

from app.services.engine import PvLine
from app.services.threat_check_rules import THREAT_SEARCH_NODES, THREAT_VETO_NODES
from app.services.threat_check_windows import EngineGrader
from app.services.threat_search import (
    EvidenceSearch,
    SearchRecord,
    evidence_from_json,
    evidence_json,
    grade_question,
)

# A knight fork is on the board once the player passes (the fixture of the rule round 5 tests).
_FORK_FEN = "r2qk2r/1p1b1pp1/2n1pn1p/pNbp4/5B2/P2BPN2/1PP2PPP/R2Q1RK1 b kq - 3 10"


class _CountingSearch:
    """One flat line per legal move, the last ones first, and a count of the calls. The fork is
    the first legal move, so it is not among the null-move lines and the veto searches it."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(
        self, board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        self.calls += 1
        return [PvLine(cp=0, mate=None, pv=(m.uci(),)) for m in list(board.legal_moves)[-multipv:]]


async def _no_engine(
    board: chess.Board, multipv: int, *, deep: bool = False
) -> Sequence[PvLine] | None:
    raise AssertionError(f"the engine was asked: {board.fen()} multipv {multipv} deep {deep}")


def _stored(records: Sequence[SearchRecord]) -> tuple[SearchRecord, ...]:
    """Through the stored shape and JSON, as the column holds it."""
    return evidence_from_json(json.loads(json.dumps(evidence_json(records))))


@pytest.mark.asyncio
async def test_a_question_is_graded_again_from_its_evidence_without_the_engine() -> None:
    board = chess.Board(_FORK_FEN)
    engine = _CountingSearch()
    first = await grade_question(board, 0.5, engine)
    assert first is not None and first.verdict.verdict == "threat"
    # The null-move lines, and the veto's searches behind the material side's key (D-45).
    assert engine.calls == len(first.evidence) > 1
    assert _stored(first.evidence) == first.evidence

    replay = EvidenceSearch(_stored(first.evidence), fallback=_no_engine)
    again = await grade_question(board, 0.5, replay)
    assert again is not None
    assert again.verdict == first.verdict
    assert (replay.hits, replay.misses, replay.failed) == (len(first.evidence), 0, 0)
    # What the second grading consumed is what is stored after it.
    assert set(again.evidence) == set(first.evidence)


@pytest.mark.asyncio
async def test_the_cpu_bound_work_gives_the_same_key_on_a_process_pool() -> None:
    # The regrade script grades on processes: the positions, the lines and the verdict cross a
    # process boundary and must arrive whole.
    board = chess.Board(_FORK_FEN)
    in_threads = await grade_question(board, 0.5, _CountingSearch())
    with ProcessPoolExecutor(max_workers=1) as pool:
        in_processes = await grade_question(board, 0.5, _CountingSearch(), executor=pool)
    assert in_threads is not None and in_processes is not None
    assert in_processes.verdict == in_threads.verdict
    assert set(in_processes.evidence) == set(in_threads.evidence)


@pytest.mark.asyncio
async def test_the_production_grader_hands_the_evidence_on() -> None:
    graded = await EngineGrader(search=_CountingSearch()).grade(chess.Board(_FORK_FEN), 0.5)
    assert graded is not None and graded.evidence
    null_lines = [r for r in graded.evidence if r.multipv > 1]
    assert len(null_lines) == 1 and null_lines[0].nodes == THREAT_SEARCH_NODES
    assert {r.nodes for r in graded.evidence if r.multipv == 1} == {THREAT_VETO_NODES}


@pytest.mark.asyncio
async def test_a_missing_answer_goes_to_the_engine_or_fails_without_one() -> None:
    board = chess.Board(_FORK_FEN)
    line = (PvLine(cp=10, mate=None, pv=("e1e2",)),)
    record = SearchRecord(board.fen(), 4, THREAT_SEARCH_NODES, line)

    dry = EvidenceSearch([record])
    assert await dry(board, 4) == line
    # Another MultiPV count, another budget and another position are other searches.
    assert await dry(board, 1) is None
    assert await dry(board, 4, deep=True) is None
    other = board.copy()
    other.push_uci("a5a4")
    assert await dry(other, 4) is None
    assert (dry.hits, dry.misses, dry.failed) == (1, 3, 3)

    engine = _CountingSearch()
    live = EvidenceSearch([record], fallback=engine)
    assert await live(board, 4) == line
    assert await live(other, 4)
    assert (engine.calls, live.hits, live.misses, live.failed) == (1, 1, 1, 0)


@pytest.mark.asyncio
async def test_an_empty_answer_is_a_failed_search_and_is_not_kept() -> None:
    async def dead(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        return []

    board = chess.Board(_FORK_FEN)
    replay = EvidenceSearch((), fallback=dead)
    assert await grade_question(board, None, replay) is None
    assert replay.failed == 1
    # With a stored ES the null-move search is the first one, and it must not be kept either.
    graded = await grade_question(board, 0.5, EvidenceSearch((), fallback=dead))
    assert graded is None or all(record.lines for record in graded.evidence)
