"""threat_search.py - the engine half of the Threat Check grader (Phase 273 D-14, D-22).

Runs the searches the pure core (`app/services/threat_grader.py`) needs: one MultiPV search of the
null-move position at the grader's own node budget, and, only when no stored eval exists, one search
of the position itself for the player's ES. It also runs the material search
(`app/services/threat_material.py`, D-55) in a thread, since that one is CPU-bound Python. The search function is injected so tests count searches
with a stub (AC-4) and operator scripts pass their own `EnginePool`.

Evidence (SEED-261220-e4v): `grade_question` returns the searches it consumed as `SearchRecord`s.
They are stored with the question, and `EvidenceSearch` answers from them, so a rule round grades
a stored window again without the engine (`app/services/threat_check_regrade.py`).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Sequence
from concurrent.futures import Executor
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any, Final, Protocol

import chess

from app.services import engine
from app.services.engine import PvLine
from app.services.threat_check_rules import (
    FORCED_LOSS_DEFENCES,
    THREAT_SEARCH_MULTIPV,
    THREAT_SEARCH_NODES,
    THREAT_VETO_NODES,
)
from app.services.threat_grader import (
    EngineLine,
    GradedLine,
    ThreatVerdict,
    classify_threat,
    grade_line,
    is_engine_only,
    null_move_board,
    player_es,
    question_eligible,
    with_forced_loss,
)
from app.services.threat_material import MaterialSearch, forced_wins

# Wall-clock allowance per search. 400k nodes take about 0.8 s on the dev box at one thread; this is a
# guard against a hung or starved worker (SCHED_IDLE on prod), not a budget.
THREAT_SEARCH_TIMEOUT_S: Final[float] = 10.0

# Phase 282 D-45: the veto's searches of one question run at most this many at a time, so one request
# never fills the shared engine pool (6 workers on prod).
VETO_SEARCH_CONCURRENCY: Final[int] = 2


class SearchFn(Protocol):
    """One engine search: the lines in MultiPV order, or None on engine failure. `deep` is the veto's
    budget (Phase 282 D-48): more nodes, and a cleared hash, so a position gets the same score in the
    drill, on the analysis board and in the recordings. With what the worker searched before left in
    the hash, the scores near the bar moved by up to 0.04 and the key with them."""

    def __call__(
        self, board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Awaitable[Sequence[PvLine] | None]: ...


def _nodes(deep: bool) -> int:
    return THREAT_VETO_NODES if deep else THREAT_SEARCH_NODES


async def shared_pool_search(
    board: chess.Board, multipv: int, *, deep: bool = False
) -> Sequence[PvLine] | None:
    """The default search: the app's shared engine pool at the grader's budget."""
    return await engine.analyse_multipv_lines(
        board,
        nodes=_nodes(deep),
        multipv=multipv,
        timeout_s=THREAT_SEARCH_TIMEOUT_S,
        fresh_hash=deep,
    )


async def interactive_search(
    board: chess.Board, multipv: int, *, deep: bool = False
) -> Sequence[PvLine] | None:
    """`shared_pool_search` for a request somebody waits for: it goes ahead of the eval drain's queued
    searches. Session preparation runs in the background and stays with the plain one."""
    return await engine.analyse_multipv_lines(
        board,
        nodes=_nodes(deep),
        multipv=multipv,
        timeout_s=THREAT_SEARCH_TIMEOUT_S,
        fresh_hash=deep,
        interactive=True,
    )


def pool_search(pool: engine.EnginePool) -> SearchFn:
    """A search on a caller-owned pool (operator scripts), same budget as the app."""

    async def _search(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        return await pool.analyse_multipv_lines(
            board,
            nodes=_nodes(deep),
            multipv=multipv,
            timeout_s=THREAT_SEARCH_TIMEOUT_S,
            fresh_hash=deep,
        )

    return _search


# ---------------------------------------------------------------------------
# Evidence: the searches a grading consumed (SEED-261220-e4v)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SearchRecord:
    """One answered search. `nodes` stands for the `deep` flag: a rule round that changes a budget
    then finds no stored answer and searches again."""

    fen: str
    multipv: int
    nodes: int
    lines: tuple[PvLine, ...]


_SearchKey = tuple[str, int, int]


def _search_key(board: chess.Board, multipv: int, deep: bool) -> _SearchKey:
    return (board.fen(), multipv, _nodes(deep))


@dataclass
class _Recorder:
    """A search that keeps every answer it passes on. An empty answer is a failed search (D-44)
    and is not kept."""

    search: SearchFn
    records: dict[_SearchKey, SearchRecord] = field(default_factory=dict)

    async def __call__(
        self, board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        lines = await self.search(board, multipv, deep=deep)
        if lines:
            fen, _, nodes = key = _search_key(board, multipv, deep)
            self.records[key] = SearchRecord(fen, multipv, nodes, tuple(lines))
        return lines


@dataclass
class EvidenceSearch:
    """A search that answers from stored records and asks `fallback` only for what they lack.
    Without a fallback a missing answer is a failed search: the dry run of a regrade.

    `hits`, `misses` and `failed` count this instance's calls. `failed` > 0 means a grading that
    came back empty says nothing about the position."""

    records: Sequence[SearchRecord]
    fallback: SearchFn | None = None
    hits: int = 0
    misses: int = 0
    failed: int = 0
    _by_key: dict[_SearchKey, SearchRecord] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._by_key = {(r.fen, r.multipv, r.nodes): r for r in self.records}

    async def __call__(
        self, board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        record = self._by_key.get(_search_key(board, multipv, deep))
        if record is not None:
            self.hits += 1
            return record.lines
        self.misses += 1
        lines = None if self.fallback is None else await self.fallback(board, multipv, deep=deep)
        if not lines:
            self.failed += 1
        return lines


def evidence_json(records: Iterable[SearchRecord]) -> list[dict[str, Any]]:
    """The stored shape (`threat_check_questions.evidence`)."""
    return [
        {
            "fen": r.fen,
            "multipv": r.multipv,
            "nodes": r.nodes,
            "lines": [{"cp": line.cp, "mate": line.mate, "pv": list(line.pv)} for line in r.lines],
        }
        for r in records
    ]


def evidence_from_json(raw: Sequence[dict[str, Any]] | None) -> tuple[SearchRecord, ...]:
    """The records of a stored question; none for a question stored before the column existed."""
    return tuple(
        SearchRecord(
            fen=str(r["fen"]),
            multipv=int(r["multipv"]),
            nodes=int(r["nodes"]),
            lines=tuple(
                PvLine(cp=line["cp"], mate=line["mate"], pv=tuple(line["pv"]))
                for line in r["lines"]
            ),
        )
        for r in raw or ()
    )


async def off_loop[T](executor: Executor | None, work: Callable[[], T]) -> T:
    """The grader's CPU-bound Python off the event loop: in a thread, as the app runs it, or on a
    caller-owned executor. The material search holds the GIL for about a quarter of a second per
    question, so a regrade of the whole pool passes a process pool (SEED-261220-e4v): threads
    would leave it on one core. `work` must then be picklable (a `partial` of a module function)."""
    if executor is None:
        return await asyncio.to_thread(work)
    return await asyncio.get_running_loop().run_in_executor(executor, work)


def to_engine_lines(lines: Sequence[PvLine]) -> tuple[EngineLine, ...]:
    return tuple(EngineLine(pv=line.pv, cp=line.cp, mate=line.mate) for line in lines)


async def search_player_es(
    board: chess.Board, search: SearchFn, *, deep: bool = False
) -> float | None:
    """The player's ES in `board` (player to move) from one single-PV search; None on failure."""
    lines = await search(board, 1, deep=deep)
    if not lines:
        return None
    return player_es(lines[0].cp, lines[0].mate, board.turn)


async def search_null_lines(board: chess.Board, search: SearchFn) -> tuple[EngineLine, ...] | None:
    """The MultiPV lines of the null-move position (the opponent to move again)."""
    lines = await search(null_move_board(board), THREAT_SEARCH_MULTIPV)
    if lines is None:
        return None
    return to_engine_lines(lines)


async def search_move(
    null_board: chess.Board, move_uci: str, search: SearchFn, *, deep: bool = True
) -> EngineLine | None:
    """The engine's line of one opponent move (Phase 282 D-45): one search of the position after it
    at the veto's budget (or, with `deep` off, the plain one), with the move put in front. A move that ends the game without mate (stalemate, bare kings) is a
    draw and needs no search: the engine returns no line there. None on failure."""
    after = null_board.copy(stack=False)
    after.push(chess.Move.from_uci(move_uci))
    if after.is_game_over() and not after.is_checkmate():
        return EngineLine(pv=(move_uci,), cp=0, mate=None)
    lines = await search(after, 1, deep=deep)
    if not lines:
        return None
    line = lines[0]
    return EngineLine(pv=(move_uci, *line.pv), cp=line.cp, mate=line.mate)


async def search_defences(
    null_board: chess.Board, move_uci: str, search: SearchFn
) -> tuple[EngineLine, ...] | None:
    """The engine's lines of the player's best replies to `move_uci`, at the veto's budget. Empty when
    the move ends the game, None on failure."""
    after = null_board.copy(stack=False)
    after.push(chess.Move.from_uci(move_uci))
    if after.is_game_over():
        return ()
    lines = await search(after, FORCED_LOSS_DEFENCES, deep=True)
    return to_engine_lines(lines) if lines else None


async def grade_with_veto(
    board: chess.Board,
    es_before: float,
    lines: Sequence[EngineLine],
    material: MaterialSearch,
    search: SearchFn,
    *,
    need_complete: bool = False,
    max_searches: int | None = None,
    executor: Executor | None = None,
) -> ThreatVerdict | None:
    """`classify_threat` with the engine's veto (Phase 282 D-45): every key move and smaller
    threat that only the material side found is searched on its own, and the question is graded
    again with the scores. The first such move also asks for the player's ES at the same depth, so
    that the cost compares two equal searches (D-48).
    About one question in eleven needs it; a move that leaves can let another one into the key,
    so it repeats until no new move is unscored. A move is searched once at most, so it ends.
    A pawn win the engine's line speaks against (`ThreatVerdict.contested`, rule round 10) is settled
    in the same loop by a search of the player's best defences.
    `need_complete` skips the searches for a verdict the caller drops anyway. `max_searches` bounds
    what a live request may spend: moves past it stay in the key unchecked. None when a search
    failed: an unchecked key must not be stored or cached."""
    null_board = null_move_board(board)
    scores: list[EngineLine] = []
    defences: dict[str, tuple[EngineLine, ...]] = {}
    deep_es: float | None = None
    slots = asyncio.Semaphore(VETO_SEARCH_CONCURRENCY)

    async def _score(move: str) -> EngineLine | None:
        async with slots:
            return await search_move(null_board, move, search)

    async def _defend(move: str) -> tuple[EngineLine, ...] | None:
        async with slots:
            return await search_defences(null_board, move, search)

    async def _base() -> float | None:
        if deep_es is not None:
            return deep_es
        async with slots:
            # Review fix (D-48): without the move stack, as `search_move` does. The drill's board carries
            # the game and Stockfish scores repetitions from it, so the drill and the analysis board
            # could get different scores for one position.
            return await search_player_es(board.copy(stack=False), search, deep=True)

    while True:
        # Off the loop: confirming a search-only win is a material search of its own (D-72).
        verdict = await off_loop(
            executor,
            partial(
                classify_threat,
                board,
                es_before,
                lines,
                material=material,
                scores=tuple(scores),
                scores_es_before=deep_es,
                defences=dict(defences),
            ),
        )
        searched = {line.pv[0] for line in scores}
        missing = [move for move in verdict.unscored if move not in searched]
        contested = [move for move in verdict.contested if move not in defences]
        if max_searches is not None:
            left = max_searches - len(scores) - len(defences)
            missing = missing[:left]
            contested = contested[: left - len(missing)]
        if not (missing or contested) or (need_complete and not verdict.complete):
            return verdict
        if contested:
            replies = await asyncio.gather(*(_defend(move) for move in contested))
            settled = {
                m: lines for m, lines in zip(contested, replies, strict=True) if lines is not None
            }
            if len(settled) < len(contested):
                return None
            defences |= settled
        if not missing:
            continue
        deep_es, found = await asyncio.gather(
            _base(), asyncio.gather(*(_score(move) for move in missing))
        )
        kept = [line for line in found if line is not None]
        if deep_es is None or len(kept) < len(found):
            return None
        scores += kept


async def prove_forced_losses(
    board: chess.Board, verdict: ThreatVerdict, search: SearchFn
) -> ThreatVerdict | None:
    """The verdict of a threat by the engine test alone, with the loss behind it where that loss is
    forced (rule round 9); any other verdict as it is.

    One search per key move, of the player's best replies to it, at the veto's budget. A key line
    whose loss is forced gets that material (or mate) and the best reply (`with_forced_loss`), so
    the key is no longer engine-only and is asked for (`threat_check_asking.py`). The verdict and
    the key stay the same. None when a search failed: the question must not be stored as engine-only
    then."""
    if verdict.verdict != "threat" or not is_engine_only(verdict):
        return verdict
    null_board = null_move_board(board)
    slots = asyncio.Semaphore(VETO_SEARCH_CONCURRENCY)

    async def _replies(move: str) -> tuple[EngineLine, ...] | None:
        async with slots:
            return await search_defences(null_board, move, search)

    moves = tuple(line.move for line in verdict.lines if line.kind == "threat")
    replies = dict(
        zip(moves, await asyncio.gather(*(_replies(move) for move in moves)), strict=True)
    )
    graded: list[GradedLine] = []
    for line in verdict.lines:
        if line.kind != "threat":
            graded.append(line)
            continue
        found = replies[line.move]
        if found is None:
            return None
        graded.append(with_forced_loss(null_board, line, found) or line)
    return replace(verdict, lines=tuple(graded))


@dataclass(frozen=True, slots=True)
class GradedQuestion:
    """A graded question: the player's ES before it (stored or searched), the verdict, and the
    searches the grading consumed (empty from a stub grader)."""

    es_before: float
    verdict: ThreatVerdict
    evidence: tuple[SearchRecord, ...] = ()


async def grade_question(
    board: chess.Board,
    es_before: float | None,
    search: SearchFn = shared_pool_search,
    *,
    executor: Executor | None = None,
) -> GradedQuestion | None:
    """Grade the question at `board` (player to move). None when no question is asked (D-18, or
    the material search hit its node cap) or the engine failed. A stored `es_before` saves the
    position search (D-22). The answer carries every search it consumed (SEED-261220-e4v).
    `executor`: where the CPU-bound Python runs (`off_loop`); the app passes none."""
    if board.is_check():
        return None
    recorded = _Recorder(search)
    if es_before is None:
        es_before = await search_player_es(board, recorded)
    if not question_eligible(board, es_before) or es_before is None:
        return None
    lines = await search_null_lines(board, recorded)
    if lines is None:
        return None
    # The material test is pure Python and takes about a second: off the event loop.
    material = await off_loop(executor, partial(forced_wins, null_move_board(board)))
    verdict = await grade_with_veto(
        board, es_before, lines, material, recorded, need_complete=True, executor=executor
    )
    # The node cap ended the material search: the key could miss a threat, so no question.
    if verdict is None or not verdict.complete:
        return None
    verdict = await prove_forced_losses(board, verdict, recorded)
    if verdict is None:
        return None
    return GradedQuestion(
        es_before=es_before, verdict=verdict, evidence=tuple(recorded.records.values())
    )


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
        # The drill stands still until the answer is graded.
        interactive=True,
    )
    if not lines:
        return None
    return grade_line(board, es_before, to_engine_lines(lines)[0])
