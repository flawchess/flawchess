"""Window building of the Threat Check drill (Phase 273 D-05, D-06, D-07, D-39, D-33, D-58).

No database access: a game arrives as a `GameStretch` (the mainline and the responding side's
stored ES per ply), and every verdict comes from an injected `Grader`, so the builder
is tested with stubbed verdicts (AC-5) and with a stubbed engine that counts searches (AC-4).

A window is a stretch of one game seen from the responding player. A question is asked before
each of the responder's moves (the position after the opponent's move); positions where the
responder is in check or their ES is outside the band are played through without a question
(D-18), and so is a position whose threat question is not asked (Phase 285: an engine-only key, or
a key Maia gives less than the cut; `threat_check_asking.py`). Every question position lies at or
past `MIN_QUESTION_PLY`.

- An anchored window ends at its anchor (D-06): a stored blunder of the responder whose position
  holds a threat that the game's punishing reply executes (D-33). The anchor is graded first; a
  candidate that does not confirm costs that one search and builds nothing (AC-4), and so does
  one whose anchor question is not asked (Phase 285). The lead
  questions before it walk back over the responder's moves until the drawn count is reached or
  the floor. Until 2026-12-20 the walk also stopped at an earlier flaw of the responder ("the
  replay would continue from a degraded position"); the eval band already keeps a decided
  position out, and the stop cost a fifth of all anchor candidates (see `_lead_plies`).

Every window is anchored (D-58 dropped the threat-free windows of D-21). The stored `kind` still
allows "threat_free" for rows written before that.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal, Protocol

import chess

from app.services.engine import PvLine
from app.services.line_material import quiet_best_line_facts
from app.services.threat_check_asking import Asker, MaiaPolicy
from app.services.threat_check_rules import (
    MIN_QUESTION_PLY,
    OWN_ORIGIN_SHARE,
    QUESTION_ES_HIGH,
    QUESTION_ES_LOW,
    THREAT_CHECK_SESSION_WINDOWS,
    THREAT_LINE_DEPTH,
    ANCHOR_REPLAY_MIN_MATERIAL,
    MAX_PLAYED_THROUGH_MOVES,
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
    initial_fen: str = chess.STARTING_FEN
    # The responder's pinned Elo, as a window of this game stores it (`responder_elo`): the level
    # Maia reads the questions at (Phase 285). None for a game without a rating.
    responder_elo: int | None = None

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
    # Phase 285: Maia's policy of the null-move position, for a threat question (it was read for
    # the Maia cut); None for every other verdict.
    policy: MaiaPolicy | None = None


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


# `after_ply` of a game without a stored window below the anchor: every ply is free.
NO_STORED_WINDOW: Final[int] = -1


def _lead_plies(
    stretch: GameStretch, anchor_ply: int, after_ply: int = NO_STORED_WINDOW
) -> list[int]:
    """The askable responder plies before the anchor, nearest first: back to the ply floor or to
    `after_ply` (the last ply of a window already stored for the same audience), without the
    positions played through.

    Rule change (2026-12-20, owner): the walk no longer stops at an earlier flaw of the responder
    (D-37's "clean stretch"). That stop dropped 20 of 100 anchor candidates before any search,
    because a blunder often follows a mistake one or two moves earlier, and those anchors confirm
    at least as often as the others (27 to 29% of the searched ones against 21%, measured on 2,500
    own blunders, `reports/threat-check/supply-rules-2026-12-20.md`). A window may now hold an
    earlier mistake or blunder of the responder, played through like any other game move.

    What ends the walk before the floor instead: more than MAX_PLAYED_THROUGH_MOVES responder moves
    in a row without a question. The flaw stop also ended it before a long decided stretch; without
    either, a window replayed a dozen moves between two questions.

    Review fix (same day): the flaw stop had also kept two windows of one game apart. Without it
    the window of a later blunder walked back over an earlier one that ends a window of its own,
    and a trainer was asked the same positions twice. The walk now ends above `after_ply`.

    One replay of the game: the walk may reach the floor now, and a board rebuilt per ply would
    cost a replay each.
    """
    askable: dict[int, bool] = {}
    board = chess.Board(stretch.initial_fen)
    floor = max(MIN_QUESTION_PLY, after_ply + 1)
    for ply, uci in enumerate(stretch.moves[:anchor_ply]):
        if ply >= floor and stretch.is_responder_ply(ply):
            askable[ply] = not _skip_without_search(stretch, board, ply)
        board.push_uci(uci)
    plies: list[int] = []
    played_through = 0
    for ply in sorted(askable, reverse=True):
        if askable[ply]:
            plies.append(ply)
            played_through = 0
            continue
        played_through += 1
        if played_through > MAX_PLAYED_THROUGH_MOVES:
            break
    return plies


async def _lead_questions(
    stretch: GameStretch,
    lead_plies: Sequence[int],
    wanted: int,
    grader: Grader,
    anchor_ply: int,
    asker: Asker,
) -> list[BuiltQuestion] | None:
    """Up to `wanted` questions before the anchor, walking back over `lead_plies`. None when
    Maia had no answer for a threat question: the window cannot be judged (Phase 285 D-12).

    Phase 285 (D-09): a graded position whose threat question is not asked (`Asker.decide`) is a
    played-through move like an ungraded one. It counts in the run below, it is no question, and
    the walk goes on past it.

    Bug fix (review of the 2026-12-20 rule change): a lead ply the grader gives no question for
    (the material search's node cap, a failed search, a searched ES outside the band) was dropped
    and the walk went on. `_lead_plies` cannot know those, so a window could still play more than
    MAX_PLAYED_THROUGH_MOVES moves through between two questions, and a candidate could cost a
    search for every ply back to the floor; the flaw stop used to bound both. The run is counted
    here over the skipped and the ungraded moves together, from the last question that stands.
    """
    lead: list[BuiltQuestion] = []
    last_question = anchor_ply
    for ply in lead_plies:
        played_through = (last_question - ply) // _PLIES_PER_TURN - 1
        if len(lead) >= wanted or played_through > MAX_PLAYED_THROUGH_MOVES:
            break
        board = stretch.board_before(ply)
        graded = await grader.grade(board, stretch.es_before.get(ply))
        if graded is None:
            continue
        asking = await asker.decide(board, graded, stretch.responder_elo)
        if asking.not_asked == "no_maia":
            return None
        if asking.asked:
            lead.insert(0, BuiltQuestion(ply=ply, graded=graded, policy=asking.policy))
            last_question = ply
    return lead


async def build_anchored_window(
    stretch: GameStretch,
    candidate: AnchorCandidate,
    question_count: int,
    grader: Grader,
    after_ply: int = NO_STORED_WINDOW,
    *,
    asker: Asker,
) -> BuiltWindow | None:
    """The window ending at `candidate`'s blunder, or None when the anchor does not confirm. Its
    questions lie after `after_ply` (`_lead_plies`).

    Phase 285: None as well when the anchor's threat question is not asked (decided right after
    its grading, before any lead search) or when too few lead questions are. The caller tells
    these from a verdict by `asker.excluded` and `asker.unanswered`, as it tells a failed search
    by the grader's counters: such a candidate is not rejected for good.

    The anchor is graded first, so a candidate that is not executed (D-33) costs its one search
    (two when no stored eval gives the ES) and nothing else (AC-4). The window holds up to
    `question_count` questions, cut to the askable positions before the anchor (D-37). Too few of
    them for WINDOW_MIN_QUESTIONS drops the candidate before any search (D-39: UAT found a
    one-question window pointless).
    """
    ply = candidate.ply
    if ply < MIN_QUESTION_PLY or ply >= len(stretch.moves) or not stretch.is_responder_ply(ply):
        return None
    start_searches = grader.searches
    board = stretch.board_before(ply)
    if _skip_without_search(stretch, board, ply):
        return None
    lead_plies = _lead_plies(stretch, ply, after_ply)
    if len(lead_plies) < WINDOW_MIN_QUESTIONS - 1:
        return None
    graded = await grader.grade(board, stretch.es_before.get(ply))
    if not is_executed(graded, candidate.refutation_uci) or graded is None:
        return None
    asking = await asker.decide(board, graded, stretch.responder_elo)
    if not asking.asked:
        return None
    lead = await _lead_questions(stretch, lead_plies, question_count - 1, grader, ply, asker)
    if lead is None or len(lead) < WINDOW_MIN_QUESTIONS - 1:
        return None
    return _snapshot(
        stretch,
        "anchored",
        [*lead, BuiltQuestion(ply=ply, graded=graded, policy=asking.policy)],
        grader.searches - start_searches,
        anchor_ply=ply,
        refutation_uci=candidate.refutation_uci,
    )
