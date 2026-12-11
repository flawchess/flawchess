"""threat_search.py - the engine half of the Threat Check grader (Phase 273 D-14, D-22).

Runs the searches the pure core (`app/services/threat_grader.py`) needs: one MultiPV search of the
null-move position at the grader's own node budget, and, only when no stored eval exists, one search
of the position itself for the player's ES. It also runs the material search
(`app/services/threat_material.py`, D-55) in a thread, since that one is CPU-bound Python. The search function is injected so tests count searches
with a stub (AC-4) and operator scripts pass their own `EnginePool`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Final

import chess

from app.services import engine
from app.services.engine import PvLine
from app.services.threat_check_rules import THREAT_SEARCH_MULTIPV, THREAT_SEARCH_NODES
from app.services.threat_grader import (
    EngineLine,
    GradedLine,
    ThreatVerdict,
    classify_threat,
    grade_line,
    null_move_board,
    player_es,
    question_eligible,
)
from app.services.threat_material import forced_wins

# Wall-clock allowance per search. 400k nodes take about 0.8 s on the dev box at one thread; this is a
# guard against a hung or starved worker (SCHED_IDLE on prod), not a budget.
THREAT_SEARCH_TIMEOUT_S: Final[float] = 10.0

# (board, multipv) -> lines in MultiPV order, or None on engine failure.
SearchFn = Callable[[chess.Board, int], Awaitable[Sequence[PvLine] | None]]


async def shared_pool_search(board: chess.Board, multipv: int) -> Sequence[PvLine] | None:
    """The default search: the app's shared engine pool at the grader's budget."""
    return await engine.analyse_multipv_lines(
        board, nodes=THREAT_SEARCH_NODES, multipv=multipv, timeout_s=THREAT_SEARCH_TIMEOUT_S
    )


def pool_search(pool: engine.EnginePool) -> SearchFn:
    """A search on a caller-owned pool (operator scripts), same budget as the app."""

    async def _search(board: chess.Board, multipv: int) -> Sequence[PvLine] | None:
        return await pool.analyse_multipv_lines(
            board, nodes=THREAT_SEARCH_NODES, multipv=multipv, timeout_s=THREAT_SEARCH_TIMEOUT_S
        )

    return _search


def to_engine_lines(lines: Sequence[PvLine]) -> tuple[EngineLine, ...]:
    return tuple(EngineLine(pv=line.pv, cp=line.cp, mate=line.mate) for line in lines)


async def search_player_es(board: chess.Board, search: SearchFn) -> float | None:
    """The player's ES in `board` (player to move) from one single-PV search; None on failure."""
    lines = await search(board, 1)
    if not lines:
        return None
    return player_es(lines[0].cp, lines[0].mate, board.turn)


async def search_null_lines(board: chess.Board, search: SearchFn) -> tuple[EngineLine, ...] | None:
    """The MultiPV lines of the null-move position (the opponent to move again)."""
    lines = await search(null_move_board(board), THREAT_SEARCH_MULTIPV)
    if lines is None:
        return None
    return to_engine_lines(lines)


@dataclass(frozen=True, slots=True)
class GradedQuestion:
    """A graded question: the player's ES before it (stored or searched) and the verdict."""

    es_before: float
    verdict: ThreatVerdict


async def grade_question(
    board: chess.Board,
    es_before: float | None,
    search: SearchFn = shared_pool_search,
) -> GradedQuestion | None:
    """Grade the question at `board` (player to move). None when no question is asked (D-18, or
    the material search hit its node cap) or the engine failed. A stored `es_before` saves the
    position search (D-22)."""
    if board.is_check():
        return None
    if es_before is None:
        es_before = await search_player_es(board, search)
    if not question_eligible(board, es_before) or es_before is None:
        return None
    lines = await search_null_lines(board, search)
    if lines is None:
        return None
    # The material test is pure Python and takes about a second: off the event loop.
    material = await asyncio.to_thread(forced_wins, null_move_board(board))
    # So is the grading itself: confirming a search-only win is a material search of its own
    # (D-72).
    verdict = await asyncio.to_thread(classify_threat, board, es_before, lines, material=material)
    # The node cap ended the material search: the key could miss a threat, so no question.
    if not verdict.complete:
        return None
    return GradedQuestion(es_before=es_before, verdict=verdict)


async def search_arrow_line(
    board: chess.Board, es_before: float, arrow_uci: str
) -> GradedLine | None:
    """D-35: the null-move line of one drawn move (a restricted search at the grader's budget),
    read on its own (what it costs, never a threat: D-55; a parry is quiet: D-65), for the
    false-alarm solution. None on engine failure or when the move is not legal for the opponent
    after the pass."""
    null_board = null_move_board(board)
    try:
        move = chess.Move.from_uci(arrow_uci)
    except ValueError:
        return None
    if move not in null_board.legal_moves:
        return None
    lines = await engine.analyse_multipv_lines(
        null_board,
        nodes=THREAT_SEARCH_NODES,
        multipv=1,
        timeout_s=THREAT_SEARCH_TIMEOUT_S,
        root_moves=[move],
    )
    if not lines:
        return None
    return grade_line(board, es_before, to_engine_lines(lines)[0])
