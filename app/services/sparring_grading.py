"""Live grading of one Sparring turn (Phase 288, SEED-261204-eji D2 to D5).

A turn is a position of a running bot game with the player to move. Two gradings, both without a
database session:

- `grade_turn`, before the player answers: the eval, the best and the second-best move (one MultiPV 2
  search), and, when the threat question is asked, the bot's threat by the Threat Check grader.
- `grade_move`, after the move: what it costs against the best one.

The threat grading differs from the drill's (`threat_search.grade_question`) in what it does with a
position the drill would not ask about, since a game asks on every move (D3): a key by the engine
test alone without a forced loss behind it (D-66), a key Maia gives less than 15%, and a material search that found no threat before it hit
its node cap count as unclear, so that both answers are accepted. A threat it did find is asked for
(D-62). Its veto is bounded, because somebody waits.

`search` is `live_search` in the app: it goes ahead of the queued eval work.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from concurrent.futures import Executor
from dataclasses import dataclass
from functools import partial
from typing import Any, Final, Literal

import chess

from app.services import engine
from app.services.engine import PvLine
from app.services.sparring_rules import (
    CRITICAL_GAP_ES,
    DECIDED_EVAL_CP,
    LIVE_MATERIAL_NODE_CAP,
    LIVE_SEARCH_TIMEOUT_S,
    LIVE_VETO_NODES,
    POSITION_SEARCH_MULTIPV,
    POSITION_SEARCH_NODES,
    SEVERAL_GOOD_GAP_ES,
)
from app.services.threat_check_asking import PolicyFn, key_probability, maia_policy
from app.services.threat_check_rules import THREAT_KEY_MIN_MAIA_PROB
from app.services.threat_grader import (
    GradedLine,
    ThreatVerdict,
    Verdict,
    grade_line,
    is_engine_only,
    null_move_board,
    player_es,
)
from app.services.threat_material import forced_wins_or_shallower
from app.services.threat_search import (
    SearchFn,
    grade_with_veto,
    off_loop,
    prove_forced_losses,
    search_move,
    search_null_lines,
)

# Moves the veto may search on its own for one live question; what is past it stays in the key
# unchecked, as on the analysis board. Nearly every position that needs the veto needs one.
LIVE_VETO_SEARCHES: Final[int] = 2

# Why a question counts as unclear although the grader did not say so (stored for later rule rounds).
UnclearReason = Literal["engine_only", "maia_cut", "node_cap"]


@dataclass(frozen=True, slots=True)
class TopMove:
    """One line of the position search, from the player's side."""

    uci: str
    es: float


@dataclass(frozen=True, slots=True)
class PositionGrade:
    """The position before the player's move, from the player's side."""

    es: float
    cp: int | None
    mate: int | None
    top: tuple[TopMove, ...]

    @property
    def is_decided(self) -> bool:
        """D10: past the eval bar for either side, a forced mate included."""
        return self.mate is not None or (self.cp is not None and abs(self.cp) > DECIDED_EVAL_CP)

    @property
    def has_one_critical_move(self) -> bool:
        """D4: the best move is far ahead of the second."""
        return len(self.top) > 1 and self.top[0].es - self.top[1].es >= CRITICAL_GAP_ES

    @property
    def has_several_good_moves(self) -> bool:
        """D-97: the second move is a good one too. Not the opposite of `has_one_critical_move`: in
        between, the second move is an inaccuracy."""
        return len(self.top) > 1 and self.top[0].es - self.top[1].es < SEVERAL_GOOD_GAP_ES


@dataclass(frozen=True, slots=True)
class ThreatGrade:
    """The answer key of the turn's threat question."""

    verdict: Verdict
    # Accepted arrows, and the smaller threats next to the key (D-13), as UCI.
    moves: tuple[str, ...]
    smaller: tuple[str, ...]
    # The first moves of every graded line: an arrow outside them needs a search of its own.
    graded: tuple[str, ...]
    # Set when a threat was turned into "unclear" because it is not asked for, and when a capped search
    # found none. `threats` then still holds what the analysis board draws.
    unclear_reason: UnclearReason | None = None

    @property
    def threats(self) -> tuple[str, ...]:
        """What the analysis board draws solid: the key of a threat, also one that was too hard to
        ask for. An unclear question without one draws nothing (as `threat_overlay` does)."""
        return self.moves if self.verdict == "threat" or self.unclear_reason else ()


@dataclass(frozen=True, slots=True)
class TurnGrade:
    position: PositionGrade
    # None when no threat question is asked at this turn, or its grading failed.
    threat: ThreatGrade | None


async def live_search(
    board: chess.Board, multipv: int, *, deep: bool = False
) -> Sequence[PvLine] | None:
    """One search for a waiting player on the app's shared pool."""
    return await engine.analyse_multipv_lines(
        board,
        nodes=LIVE_VETO_NODES if deep else POSITION_SEARCH_NODES,
        multipv=multipv,
        timeout_s=LIVE_SEARCH_TIMEOUT_S,
        fresh_hash=deep,
        interactive=True,
    )


async def grade_position(board: chess.Board, search: SearchFn) -> PositionGrade | None:
    """The eval and the two best moves; None when the engine failed."""
    lines = await search(board.copy(stack=False), POSITION_SEARCH_MULTIPV)
    if not lines:
        return None
    sign = 1 if board.turn == chess.WHITE else -1
    top = tuple(
        TopMove(line.pv[0], es)
        for line in lines
        if line.pv and (es := player_es(line.cp, line.mate, board.turn)) is not None
    )
    if not top:
        return None
    best = lines[0]
    return PositionGrade(
        es=top[0].es,
        cp=None if best.cp is None else sign * best.cp,
        mate=None if best.mate is None else sign * best.mate,
        top=top,
    )


async def _unclear_reason(
    verdict: ThreatVerdict, board: chess.Board, elo: float, policy: PolicyFn
) -> UnclearReason | None:
    """Why this threat is not asked for as one; None when it is.

    Bug fix (owner's UAT, D-62): every capped material search counted as unclear, also one that had
    found the threat, so "No threat" was accepted with a queen en prise. The cap is hit where a lot
    hangs, so it hid the plainest threats. It leaves open what else belongs to the key, not whether
    there is a threat (41 of 41 on stored positions). Only a key of nothing but wins whose own
    confirmation was capped (G2) stays open."""
    if set(verdict.moves) <= set(verdict.unconfirmed):
        return "node_cap"
    if is_engine_only(verdict):
        return "engine_only"
    probs = await policy(null_move_board(board).fen(), elo)
    # Without Maia the key cannot be judged, and it is a threat by the grader: it is asked for.
    if probs is not None and key_probability(probs, verdict.moves) < THREAT_KEY_MIN_MAIA_PROB:
        return "maia_cut"
    return None


def _smaller_threats(verdict: ThreatVerdict, *, unclear: bool) -> tuple[str, ...]:
    """The real threats next to the key (D-13), and a win about as strong as the key (rule round 10
    of the grader), as the drill counts it. After a capped search also the material wins the engine
    confirms: whether one of them belongs into the key is what the cap left open, so an arrow on it
    must not be called wrong (D-62). Next to a key that is not asked for (`unclear`) also a pawn win
    that one defence holds: where it stands alone the question is unclear and the arrow counts, and
    a search of its own would call it a false alarm, since it costs little (review of round 10)."""
    wins = (
        line.move
        for line in verdict.lines
        if line.close
        or (unclear and line.held)
        or (not verdict.complete and line.kind == "near" and line.forced)
    )
    return tuple(dict.fromkeys((*verdict.smaller, *wins)))


async def _threat_key(
    verdict: ThreatVerdict, board: chess.Board, elo: float, policy: PolicyFn
) -> ThreatGrade:
    if verdict.verdict != "threat":
        graded = tuple(line.move for line in verdict.lines)
        # A capped material search can miss a threat: "No threat" must not be the only answer.
        kind: Verdict = "none" if verdict.verdict == "none" and verdict.complete else "unclear"
        capped: UnclearReason | None = None if verdict.complete else "node_cap"
        return ThreatGrade(kind, verdict.moves, (), graded, unclear_reason=capped)
    reason = await _unclear_reason(verdict, board, elo, policy)
    return ThreatGrade(
        verdict="threat" if reason is None else "unclear",
        moves=verdict.moves,
        smaller=_smaller_threats(verdict, unclear=reason is not None),
        # Bug fix (owner's UAT): next to an unclear key an arrow on another line that costs the threat
        # bar was a false alarm, while the same arrow outside the graded lines was accepted by its
        # own search. Such a line is left out here, so it gets that search too.
        graded=tuple(line.move for line in verdict.lines if reason is None or line.kind != "near"),
        unclear_reason=reason,
    )


async def grade_turn(
    board: chess.Board,
    search: SearchFn,
    *,
    with_threat: bool,
    elo: float,
    policy: PolicyFn = maia_policy,
    executor: Executor | None = None,
) -> TurnGrade | None:
    """Grade the position in front of the player. None when the engine failed on the position.

    The three inputs are independent and run at once: two searches on workers of the pool, the
    material search (pure Python) in a thread or on `executor`."""
    board = board.copy(stack=False)
    if not with_threat or board.is_check():
        position = await grade_position(board, search)
        return None if position is None else TurnGrade(position, None)
    position, lines, material = await asyncio.gather(
        grade_position(board, search),
        search_null_lines(board, search),
        off_loop(
            executor,
            partial(
                forced_wins_or_shallower, null_move_board(board), node_cap=LIVE_MATERIAL_NODE_CAP
            ),
        ),
    )
    if position is None:
        return None
    if lines is None:
        return TurnGrade(position, None)
    verdict = await grade_with_veto(
        board,
        position.es,
        lines,
        material,
        search,
        max_searches=LIVE_VETO_SEARCHES,
        executor=executor,
    )
    if verdict is None:
        return TurnGrade(position, None)
    # D-66: a trapped queen falls after the material search's horizon, and it is a threat all the
    # same. A search that failed proves nothing: the key stays engine-only, so both answers count.
    proven = await prove_forced_losses(board, verdict, search)
    return TurnGrade(position, await _threat_key(proven or verdict, board, elo, policy))


@dataclass(frozen=True, slots=True)
class MoveGrade:
    """What the played move costs against the best one, in expected score."""

    es_after: float
    drop: float


def _final_es(after: chess.Board, player: chess.Color) -> float | None:
    """The player's score of a finished game; None while it goes on."""
    outcome = after.outcome(claim_draw=False)
    if outcome is None:
        return None
    if outcome.winner is None:
        return 0.5
    return 1.0 if outcome.winner == player else 0.0


async def grade_move(
    board: chess.Board, move: chess.Move, position: PositionGrade, search: SearchFn
) -> MoveGrade | None:
    """Grade the move the player confirmed. A move among the two best is read off the position
    search; any other gets a search of the position after it, at the same budget."""
    uci = move.uci()
    es_after = next((top.es for top in position.top if top.uci == uci), None)
    if es_after is None:
        after = board.copy(stack=False)
        after.push(move)
        es_after = _final_es(after, board.turn)
        if es_after is None:
            lines = await search(after, 1)
            es_after = player_es(lines[0].cp, lines[0].mate, board.turn) if lines else None
        if es_after is None:
            return None
    # The two searches differ, so a move can come out better than the best one.
    return MoveGrade(es_after=es_after, drop=max(0.0, position.es - es_after))


async def grade_arrow(
    board: chess.Board, arrow_uci: str, position: PositionGrade, search: SearchFn
) -> GradedLine | None:
    """The drawn move's own line, for an arrow outside the graded ones (Threat Check D-48): it can
    be accepted where there is no clear threat."""
    board = board.copy(stack=False)
    line = await search_move(null_move_board(board), arrow_uci, search, deep=False)
    return None if line is None else grade_line(board, position.es, line)


def top_json(position: PositionGrade) -> list[dict[str, Any]]:
    """The stored shape of the two best moves (`sparring_turns.top_moves`)."""
    return [{"uci": move.uci, "es": round(move.es, 4)} for move in position.top]


def top_from_json(raw: Sequence[dict[str, Any]]) -> tuple[TopMove, ...]:
    return tuple(TopMove(str(entry["uci"]), float(entry["es"])) for entry in raw)
