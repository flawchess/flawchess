"""Window building of the Threat Check drill (Phase 273 D-05, D-06, D-07, D-39, D-33, D-58).

No database access: a game arrives as a `GameStretch` (the mainline, the responding side's stored
ES per ply and its flaw plies), and every verdict comes from an injected `Grader`, so the builder
is tested with stubbed verdicts (AC-5) and with a stubbed engine that counts searches (AC-4).

A window is a stretch of one game seen from the responding player. A question is asked before
each of the responder's moves (the position after the opponent's move); positions where the
responder is in check or their ES is outside the band are played through without a question
(D-18). Every question position lies at or past `MIN_QUESTION_PLY`.

- An anchored window ends at its anchor (D-06): a stored blunder of the responder whose position
  holds a threat that the game's punishing reply executes (D-33). The anchor is graded first; a
  candidate that does not confirm costs that one search and builds nothing (AC-4). The lead
  questions before it walk back over the responder's moves until the drawn count is reached, an
  earlier flaw of the responder (the replay would continue from a degraded position) or the floor.

Every window is anchored (D-58 dropped the threat-free windows of D-21). The stored `kind` still
allows "threat_free" for rows written before that.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

import chess

from app.services.engine import PvLine
from app.services.line_material import quiet_best_line_facts
from app.services.threat_check_rules import (
    MIN_QUESTION_PLY,
    OWN_ORIGIN_SHARE,
    QUESTION_ES_HIGH,
    QUESTION_ES_LOW,
    THREAT_CHECK_SESSION_WINDOWS,
    THREAT_LINE_DEPTH,
    ANCHOR_REPLAY_MIN_MATERIAL,
    THREAT_WALK_DESPERADO_EXCLUSION,
    WINDOW_MAX_QUESTIONS,
    WINDOW_MIN_QUESTIONS,
)
from app.services.threat_grader import null_move_board
from app.services.threat_search import (
    GradedQuestion,
    SearchFn,
    grade_question,
    shared_pool_search,
)

WindowKind = Literal["anchored", "threat_free"]
SlotOrigin = Literal["own", "foreign"]

_PLIES_PER_TURN = 2


# ---------------------------------------------------------------------------
# Session plan (D-07, D-58)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SlotPlan:
    """One drawn slot of a session: where its window comes from and what kind it is."""

    origin: SlotOrigin
    kind: WindowKind


def draw_slot_plan(rng: random.Random, size: int = THREAT_CHECK_SESSION_WINDOWS) -> list[SlotPlan]:
    """Draw each slot's origin (own at OWN_ORIGIN_SHARE, D-07). Every window is anchored (D-58)."""
    plan: list[SlotPlan] = []
    for _ in range(size):
        origin: SlotOrigin = "own" if rng.random() < OWN_ORIGIN_SHARE else "foreign"
        plan.append(SlotPlan(origin=origin, kind="anchored"))
    return plan


def draw_question_count(rng: random.Random) -> int:
    """D-39: 3 to 5 questions for every window, whatever its kind."""
    return rng.randint(WINDOW_MIN_QUESTIONS, WINDOW_MAX_QUESTIONS)


# ---------------------------------------------------------------------------
# Inputs and outputs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GameStretch:
    """One game seen from the responding player."""

    game_id: int
    moves: tuple[str, ...]
    responder_is_white: bool
    # The responder's ES before their move at a ply (from stored evals); missing = not stored.
    es_before: Mapping[int, float]
    # Plies of the responder's stored flaws (mistakes and blunders).
    flaw_plies: frozenset[int]
    initial_fen: str = chess.STARTING_FEN

    def board_before(self, ply: int) -> chess.Board:
        board = chess.Board(self.initial_fen)
        for uci in self.moves[:ply]:
            board.push_uci(uci)
        return board

    def is_responder_ply(self, ply: int) -> bool:
        return (ply % _PLIES_PER_TURN == 0) == self.responder_is_white


@dataclass(frozen=True, slots=True)
class BuiltQuestion:
    ply: int
    graded: GradedQuestion


@dataclass(frozen=True)
class BuiltWindow:
    """A window ready to store: the snapshot and the key of every question."""

    kind: WindowKind
    game_id: int
    responder_is_white: bool
    start_fen: str
    move_ucis: tuple[str, ...]
    first_ply: int
    prior_uci: str | None
    questions: tuple[BuiltQuestion, ...]
    searches: int
    anchor_ply: int | None = None
    refutation_uci: str | None = None


class Grader(Protocol):
    """Grades one question position; `searches` counts the engine searches spent so far and
    `failed_searches` those that returned nothing (no engine, a timeout)."""

    @property
    def searches(self) -> int: ...

    @property
    def failed_searches(self) -> int: ...

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None: ...


@dataclass
class EngineGrader:
    """The production grader: `grade_question` on a search function, counting searches."""

    search: SearchFn = shared_pool_search
    searches: int = field(default=0)
    failed_searches: int = field(default=0)

    async def _counted(
        self, board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        self.searches += 1
        lines = await self.search(board, multipv, deep=deep)
        # An empty answer is no verdict either (D-44): it must not reject an anchor for good.
        if not lines:
            self.failed_searches += 1
        return lines

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
        return await grade_question(board, es_before, self._counted)


# ---------------------------------------------------------------------------
# Anchor candidates (D-33)
# ---------------------------------------------------------------------------


def null_replay_passes(board: chess.Board, refutation_pv: str | None) -> bool:
    """Engine-free prefilter: the stored refutation, replayed with the player passing, still mates or
    wins ANCHOR_REPLAY_MIN_MATERIAL within the line depth, so the threat probably predated the blunder."""
    if not refutation_pv or board.is_check():
        return False
    null_board = null_move_board(board)
    try:
        first = chess.Move.from_uci(refutation_pv.split(" ")[0])
    except ValueError:
        return False
    if first not in null_board.legal_moves:
        return False
    facts = quiet_best_line_facts(
        null_board, refutation_pv, desperado_exclusion=THREAT_WALK_DESPERADO_EXCLUSION
    )
    material = facts.material_at(THREAT_LINE_DEPTH)
    mate = facts.opponent_mate_ply
    return (material is not None and material >= ANCHOR_REPLAY_MIN_MATERIAL) or (
        mate is not None and mate <= THREAT_LINE_DEPTH
    )


@dataclass(frozen=True, slots=True)
class AnchorCandidate:
    """A stored blunder of the responder that may anchor a window."""

    game_id: int
    ply: int
    material_loss: float
    refutation_pv: str | None
    passes_null_replay: bool

    @property
    def refutation_uci(self) -> str | None:
        return self.refutation_pv.split(" ")[0] if self.refutation_pv else None


def order_anchor_candidates(
    candidates: Sequence[AnchorCandidate], rng: random.Random
) -> list[AnchorCandidate]:
    """D-33: null-replay passers first (shuffled), then the rest by material_loss, highest first.

    D-27: `material_loss` orders, it never gates, and the facepalm score is not an input.
    """
    ordered = sorted(candidates, key=lambda c: (c.game_id, c.ply))
    passers = [c for c in ordered if c.passes_null_replay]
    rest = [c for c in ordered if not c.passes_null_replay]
    rng.shuffle(passers)
    rest.sort(key=lambda c: -c.material_loss)
    return passers + rest


def is_executed(graded: GradedQuestion | None, refutation_uci: str | None) -> bool:
    """D-33: the position holds a threat and the game's punishing reply is an accepted arrow."""
    return (
        graded is not None
        and graded.verdict.verdict == "threat"
        and refutation_uci is not None
        and refutation_uci in graded.verdict.moves
    )


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------


def _skip_without_search(stretch: GameStretch, board: chess.Board, ply: int) -> bool:
    """A position played through without a question, known before any search (D-18)."""
    if board.is_check():
        return True
    es = stretch.es_before.get(ply)
    return es is not None and not QUESTION_ES_LOW <= es <= QUESTION_ES_HIGH


def _snapshot(
    stretch: GameStretch,
    kind: WindowKind,
    questions: Sequence[BuiltQuestion],
    searches: int,
    *,
    anchor_ply: int | None = None,
    refutation_uci: str | None = None,
) -> BuiltWindow:
    """From the opponent move before the first question through the responder's last move."""
    first_question = questions[0].ply
    start = first_question - 1
    return BuiltWindow(
        kind=kind,
        game_id=stretch.game_id,
        responder_is_white=stretch.responder_is_white,
        start_fen=stretch.board_before(start).fen(),
        move_ucis=stretch.moves[start : questions[-1].ply + 1],
        first_ply=start,
        prior_uci=stretch.moves[start - 1] if start > 0 else None,
        questions=tuple(questions),
        searches=searches,
        anchor_ply=anchor_ply,
        refutation_uci=refutation_uci,
    )


def _lead_plies(stretch: GameStretch, anchor_ply: int) -> list[int]:
    """The askable responder plies of the clean stretch before the anchor, nearest first: back to
    an earlier flaw of the responder or the ply floor, without the positions played through."""
    plies: list[int] = []
    ply = anchor_ply - _PLIES_PER_TURN
    while ply >= MIN_QUESTION_PLY and ply not in stretch.flaw_plies:
        if not _skip_without_search(stretch, stretch.board_before(ply), ply):
            plies.append(ply)
        ply -= _PLIES_PER_TURN
    return plies


async def _lead_questions(
    stretch: GameStretch, lead_plies: Sequence[int], wanted: int, grader: Grader
) -> list[BuiltQuestion]:
    """Up to `wanted` questions before the anchor, walking back over `lead_plies`."""
    lead: list[BuiltQuestion] = []
    for ply in lead_plies:
        if len(lead) >= wanted:
            break
        graded = await grader.grade(stretch.board_before(ply), stretch.es_before.get(ply))
        if graded is not None:
            lead.insert(0, BuiltQuestion(ply=ply, graded=graded))
    return lead


async def build_anchored_window(
    stretch: GameStretch, candidate: AnchorCandidate, question_count: int, grader: Grader
) -> BuiltWindow | None:
    """The window ending at `candidate`'s blunder, or None when the anchor does not confirm.

    The anchor is graded first, so a candidate that is not executed (D-33) costs its one search
    (two when no stored eval gives the ES) and nothing else (AC-4). The window holds up to
    `question_count` questions, cut to the clean stretch before the anchor (D-37). A stretch too
    short for WINDOW_MIN_QUESTIONS drops the candidate before any search (D-39: UAT found a
    one-question window pointless).
    """
    ply = candidate.ply
    if ply < MIN_QUESTION_PLY or ply >= len(stretch.moves) or not stretch.is_responder_ply(ply):
        return None
    start_searches = grader.searches
    board = stretch.board_before(ply)
    if _skip_without_search(stretch, board, ply):
        return None
    lead_plies = _lead_plies(stretch, ply)
    if len(lead_plies) < WINDOW_MIN_QUESTIONS - 1:
        return None
    graded = await grader.grade(board, stretch.es_before.get(ply))
    if not is_executed(graded, candidate.refutation_uci) or graded is None:
        return None
    lead = await _lead_questions(stretch, lead_plies, question_count - 1, grader)
    if len(lead) < WINDOW_MIN_QUESTIONS - 1:
        return None
    return _snapshot(
        stretch,
        "anchored",
        [*lead, BuiltQuestion(ply=ply, graded=graded)],
        grader.searches - start_searches,
        anchor_ply=ply,
        refutation_uci=candidate.refutation_uci,
    )
