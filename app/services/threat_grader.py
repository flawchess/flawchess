"""threat_grader.py - the pure classification core of the Threat Check grader (Phase 273 D-14, D-55).

Engine lines and the material search in, verdict out. No I/O and no engine: the engine searches
live in `app/services/threat_search.py`, the material search in `app/services/threat_material.py`.
The routine game against a bot (SEED-261204-eji) ports both pure modules to TypeScript and tests
them against the same committed fixture (`tests/fixtures/threat_check/grader_fixture.json`).

The rules (D-55). Everything is judged on the position after the player passes (a null move), with
the opponent to move:

1. Eligibility (`question_eligible`, D-18 and D-56): the player is not in check and their expected
   score before passing is inside the undecided band.
2. Material test, on every legal opponent move (`threat_material.forced_wins`): can the opponent
   force a net material win of THREAT_MIN_MATERIAL, or mate, within that move plus
   THREAT_LINE_DEPTH more plies, whatever the defender plays? Then the move is a threat, unless
   another move forces more than THREAT_MATERIAL_TIER_MARGIN above it (D-62): with a queen en
   prise, any move adding a second attack wins something, and only rides on the queen capture.
   Such a rider is no threat by step 3 either (its cost is the same ride).
   A material win also leaves the key when another one makes it a delay (D-67, `_delays`): the
   other move wins as much sooner, or takes the same pieces sooner. With a rook pinned and en
   prise, every waiting move "forces" the rook a move later; only the capture is the threat.
   A capture that pays on its own square is a threat without a search (D-70, `_paying_captures`):
   the static exchange with the capturing piece going first, not netted against what the player
   could take in return, and asked of the engine only for a veto (below). A piece pinned to its
   king takes no part in that exchange (rule round 7). The drill asks for the biggest threat, so the
   tier is set by forced wins and paying captures together; a paying capture below it is a
   ``smaller`` threat (real, drawn translucent on the analysis board, not an accepted arrow).
   A forced mate is above every tier (Phase 282 D-10, G3): next to one, only the fastest mates
   are the key (`_mate_tier`). A slower mate is a delay, a material win rides on the mate, and a
   paying capture is a smaller threat.
   The engine has a veto (Phase 282 D-45, `_vetoed`): the search counts material over a few plies
   and the static exchange looks at one square, so both can take a blunder for a threat. A key move
   or smaller threat outside the engine's lines is scored by a search of its own
   (`ThreatVerdict.unscored` names them, the caller searches and grades again with ``scores``), and
   one that leaves the opponent worse off than before the pass is refuted.
   Rule round 10, from the Disagree reports: a pawn win that only the search sees, and that is gone
   at the end of the engine's own line for the move, is `ThreatVerdict.contested`: the caller
   searches the player's best defences and grades again with ``defences``. One good defence that
   holds the pawn makes the move a near-threat (`_is_held`). And a forced win outside the key that
   costs the player about as much as the key does is marked ``close`` (`_is_close_win`): the key
   stays, and an arrow on that move earns a smaller threat's points.
3. Engine test, on the lines of one MultiPV search: a move is a threat when it costs the player at
   least THREAT_ES_DROP expected score and at least THREAT_STANDOUT_ES_MARGIN more than the last
   (fourth-best) line does. ``gain`` is that cost: the player's ES before the question minus their
   ES at the end of the line (the Lichess sigmoid; a mate is exactly 0 or 1). Next to a forced
   win of step 2 the move must also cost at least as much as the costliest forced win does (D-63):
   a quiet move that adds a second threat to a piece en prise stands out too, but it is a weaker
   way to cash in the same threat, and its own point comes a move later.
   A parry is never a threat by this test (D-65): when the player could take a piece with profit
   and the move takes that capture away (the piece steps aside, is defended, or sells itself),
   what the move costs is the player's lost capture. See `_is_parry`.
4. Verdict: ``threat`` when a move passes step 2 or step 3, and any such move is an accepted arrow.
   ``unclear`` when none does but an engine line costs THREAT_ES_DROP or more: passing is expensive
   without one specific threat behind it (the costly lines are the accepted arrows, next to "No
   threat"). ``none`` otherwise.

Why two tests. Expected score alone is measured against the player's own best move, so a move that
merely parries the player's own threat reads as costly, and material read off an engine line can be
the defender's voluntary sacrifice (the UAT puzzle that started D-54). The material test asks only
what the opponent can force. It is blind past its horizon (a mating attack, a promotion race), and
there the engine test takes over; its comparison with the fourth-best line keeps out the positions
where every opponent move is good because the player needed their own move.

A key by step 3 alone shows no material and no mate, so the drill leaves it out
(`threat_check_asking.py`), unless the loss behind it is forced further on than step 2 sees: the
player's best replies to the threat get a search of their own, and every good one must lose
material (rule round 9, `with_forced_loss`). That changes the line, not the verdict or the key.

Line kinds: ``threat`` (passes step 2 or 3), ``near`` (an engine line costing THREAT_ES_DROP that
does not stand out, or that rides on a heavier forced win or delays another one; or a pawn win that
a good defence holds), ``quiet`` (the
rest, a parry at any cost included). A forced win outside the engine's lines is a line of its own, with the material
search's line as its PV and no engine score.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Literal

import chess

from app.services.eval_utils import eval_cp_to_expected_score, eval_mate_to_expected_score
from app.services.line_material import LINE_LOSS_DEPTHS, quiet_best_line_facts
from app.services.threat_check_rules import (
    FORCED_LOSS_ES_MARGIN,
    FORCED_LOSS_MIN_MATERIAL,
    MATERIAL_SEARCH_NODE_CAP,
    HELD_STAYS_ES_MARGIN,
    PAWN_HELD_ES_MARGIN,
    QUESTION_ES_HIGH,
    QUESTION_ES_LOW,
    THREAT_CLOSE_WIN_MARGIN,
    THREAT_ES_DROP,
    THREAT_LINE_DEPTH,
    THREAT_MATERIAL_TIER_MARGIN,
    THREAT_MIN_MATERIAL,
    THREAT_SEARCH_MULTIPV,
    THREAT_STANDOUT_ES_MARGIN,
    THREAT_VETO_COST,
)
from app.services.threat_material import (
    ForcedOutcome,
    ForcedWin,
    MaterialSearch,
    capture_gain,
    capture_move_gain,
    forced_wins,
    forces_win,
    line_captures,
    move_tie_key,
    square_flip,
)

# `engine_delay` looks at the opponent's second and third move of an engine line (pv[2], pv[4]).
_ENGINE_DELAY_PLIES = 5
# From and to square of a UCI move, without the promotion piece.
_SQUARES_LEN = 4

Verdict = Literal["threat", "unclear", "none"]
LineKind = Literal["threat", "near", "quiet"]


@dataclass(frozen=True, slots=True)
class GraderRules:
    """The thresholds the core reads. Defaults are the registry; the calibration report grades the
    same recorded lines under other values (AC-3)."""

    threat_es_drop: float = THREAT_ES_DROP
    # None turns the engine test off (a calibration variant).
    standout_es_margin: float | None = THREAT_STANDOUT_ES_MARGIN
    # The line the stand-out is measured against: the last one of a full MultiPV search.
    standout_rank: int = THREAT_SEARCH_MULTIPV
    # None turns the material test off (a calibration variant).
    min_material: int | None = THREAT_MIN_MATERIAL
    # None accepts every forced win, however small next to the heaviest (a calibration variant).
    material_tier_margin: int | None = THREAT_MATERIAL_TIER_MARGIN
    line_depth: int = THREAT_LINE_DEPTH
    material_node_cap: int = MATERIAL_SEARCH_NODE_CAP
    # False lets a parry pass the engine test (a calibration variant: the rules before D-65).
    parry_test: bool = True
    # False keeps every forced win of the top tier in the key (a calibration variant: the rules
    # before D-67).
    delay_test: bool = True
    # D-69, from the threat-arrow review (`overlay-review.md`). Each False is a calibration variant:
    # the rule as it was before (`scripts/threat_check/measure_rules.py`).
    # A delay that stands out is exempt only next to a win it costs at least as much as.
    delay_exempt_needs_cost: bool = True
    # A move is never the delay of a move that takes its pieces later.
    same_pieces_outrank: bool = True
    # A capture that pays by the static exchange needs the plain bar, not the stand-out margin.
    capture_plain_bar: bool = True
    # A quiet parry that then takes what was loose before is no threat, though the win is forced.
    parry_forced: bool = True
    # Not taken (D-69), kept as a variant: an engine-only line that plays a forced win of the
    # position later is no threat.
    engine_delay: bool = False
    # D-70: a capture that pays on its own square is a threat by the static exchange alone, and
    # sets the material tier together with the forced wins. False is a calibration variant: the
    # rules before D-70.
    paying_captures: bool = True
    # D-70: what a capture leaves newly en prise comes off its size (a pawn that takes a pawn and
    # no longer guards a bishop wins nothing). False is a calibration variant.
    capture_minus_unguarded: bool = True
    # D-70: a paying capture the material search does not call a forced win joins the key but sets
    # no tier for the forced wins (a bishop taken at the price of the queen must not push a sound
    # pawn win out of the key). False is a calibration variant.
    capture_tier_needs_search: bool = True
    # D-72, overlay review round 3 (2026-12-11). Each False is a calibration variant: the rules
    # before D-72 (`scripts/threat_check/measure_rules.py`).
    # Review 15: a win that starts with a capture and then takes what another win takes sooner is a
    # delay of it, unless the piece it took first guarded that target (D-67's left-out trade clause,
    # with the exception that fitted the owner's labels).
    trade_first_delay: bool = True
    # Review 13: a win only the material search found (no paying capture, no mate) is looked at one
    # step deeper: from the end of its line the defender must not force the material back. Costs a
    # material search per such win, run inside `classify_threat`: a caller on the event loop runs
    # the call in a thread.
    confirm_search_wins: bool = True
    # A win the engine backs is not looked at: a line that costs the player the plain bar
    # (THREAT_ES_DROP) is a real threat even when the search's own line for it does not hold. False
    # is a calibration variant: the candidate as first measured.
    confirm_spares_engine_lines: bool = True
    # D-73, overlay review round 4 (2026-12-11), every recorded key they change labelled by the
    # owner. Each False is a calibration variant: the rules before D-73
    # (`scripts/threat_check/measure_rules.py`).
    # Review 16: an engine line that plays the parry on the opponent's next move, and costs less
    # than a parry among the engine's lines played at once, is a parry itself.
    parry_a_move_later: bool = True
    # Review 19: a first capture that pays nothing on its square and can be taken back is a trade,
    # and what it takes after it is read off the search's line (the profile's shortest line can
    # end before the recapture, when declining it loses as much).
    trade_reads_line: bool = True
    # Round 4 sheet, `seed-1281`: a parry takes away any capture the player had, not only the best
    # one (with two pieces en prise, saving the cheaper one was no parry). A capture that pays on
    # its own square is left to the best-capture reading.
    parry_any_capture: bool = True
    # Round 4 sheet, `anchor-2230789-37-lead2`: a delay of a delay is a delay (a check in front of a
    # trade that is itself in front of another win's capture).
    delay_of_a_delay: bool = True
    # Phase 282 D-10, rule round 5: the three findings of the Phase 273 close review. Each False
    # is a calibration variant: the rules before round 5 (`scripts/threat_check/measure_rules.py`).
    # G1: the material search tries moves in a total, colour-symmetric order
    # (`threat_material._Search._order_key`), so the line the delay, trade and parry tests read
    # does not hang on the move generator, and a position and its mirror image get mirrored keys.
    # Read by the searches run here (the deeper confirmation, and the material search when the
    # caller passes none); a caller that passes `material` chose its order there.
    symmetric_order: bool = True
    # G2: a win in the key whose deeper confirmation (D-72) hit the node cap makes the verdict
    # incomplete (`ThreatVerdict.unconfirmed`), so the drill asks no question there, as with the
    # main search's cap. Before, the cap read as "not won back" and the move stayed silently.
    confirm_cap_incomplete: bool = True
    # G3: a forced mate is above every material tier (`_mate_tier`). Before, next to a mate in 1
    # every slower move that forced material was a full key move (D-70 left it open).
    mate_sets_tier: bool = True
    # Phase 282 D-45 and D-46, rule round 6 (the owner's comments on the round 5 sheet). None and
    # False are calibration variants: the rules before round 6.
    # D-45: a win of the material search, or a paying capture, that costs the player less than this
    # by the engine is refuted: no threat, and it sets no tier.
    veto_cost: float | None = THREAT_VETO_COST
    # D-47: the smaller threats (D-70) are scored and vetoed like the key.
    veto_smaller: bool = True
    # D-46: a win that takes more than the win it delays, and that the engine rates above it, is no
    # delay of it.
    bigger_win_no_delay: bool = True
    # Rule round 7 (2026-12-20), from the owner's Disagree report on prod window 1217. False is a
    # calibration variant: the rules before round 7.
    # The count that prices a capture (`capture_move_gain`, `_capture_floor`) leaves out a piece
    # pinned to its own king, unless the capture keeps it on the pin line. The parry test's own
    # count (`capture_targets`) stays blind to pins on purpose (D-65).
    exchange_pins: bool = True
    # Rule round 10 (2026-12-30), from the Disagree reports
    # (`reports/threat-check/disagree-reports.md`). Each off value is a calibration variant.
    # Reports 5 and 22: a forced win outside the key that costs the player at most this much less
    # than the key does is marked `close`: an arrow on it earns a smaller threat's points
    # (`_is_close_win`). None turns it off. It changes no key and draws no arrow.
    close_win_margin: float | None = THREAT_CLOSE_WIN_MARGIN
    # Reports 10 and 17: a search-only win of the smallest size that the engine's own line for the
    # move does not end with (`_is_contested`), and that one good defence holds (`_is_held`), is no
    # key move but a near-threat.
    small_win_needs_proof: bool = True


DEFAULT_RULES = GraderRules()


@dataclass(frozen=True, slots=True)
class EngineLine:
    """One MultiPV line of the null-move search: the opponent's move first, white-POV score."""

    pv: tuple[str, ...]
    cp: int | None
    mate: int | None


@dataclass(frozen=True, slots=True)
class GradedLine:
    """One candidate move as the grader read it (kept for the solution screen and the report)."""

    move: str
    # The engine's line, or the material search's own line for a forced win outside the engine's.
    pv: tuple[str, ...]
    # The player's ES at the end of the engine line and what the line costs them; None for a forced
    # win outside the engine's lines (no engine score exists for it).
    es_after: float | None
    gain: float | None
    # Net material the opponent forces (the material test); 0 when it forces none.
    material: int | None
    # Line ply after which the player is mated (threat move = ply 0); None if never.
    mate_ply: int | None
    # THREAT_LINE_DEPTH when the material test passed on material, else None (kept in the stored
    # shape from the earlier rules, where a win could first show at a deeper depth).
    win_depth: int | None
    kind: LineKind
    # The opponent forces the material or the mate. Not a threat by itself: a forced win far
    # below the heaviest one of the position is a rider (D-62) and stays out of the key.
    forced: bool = False
    # The move only takes away a capture the player could have made with profit (D-65): never a
    # threat or a near line by the engine test, whatever it costs.
    parry: bool = False
    # A forced win that another forced win makes redundant (D-67): the other one wins as much
    # sooner, or takes the same pieces sooner. Out of the key, like a rider.
    delay: bool = False
    # D-70: what the move nets on its own square as a capture (the static exchange with this piece
    # going first); 0 when it is no paying capture.
    pays: int = 0
    # D-70: a paying capture below the material tier. A real threat, but the position holds a
    # bigger one, so it is not an accepted arrow.
    smaller: bool = False
    # Phase 282 D-45: the material side called the move a threat and the engine refuted it, or the
    # trainer drew it and its own line is below the veto's bar (`grade_line`). The line is the
    # engine's, so its second move is the refutation.
    refuted: bool = False
    # Rule round 10: a forced win outside the key that is about as strong as the key by the engine.
    # A drawn arrow on it earns a smaller threat's points. Never shown unless it was drawn: unlike
    # `smaller` it is no answer the drill teaches (a check before the threat can be one). Sparring
    # keeps it with the smaller threats, so its game review does draw it.
    close: bool = False
    # Rule round 10: a win of the smallest size that one good defence holds (`_is_held`): a
    # near-threat whatever it costs.
    held: bool = False


@dataclass(frozen=True, slots=True)
class ThreatVerdict:
    """The grader's answer key for one question."""

    verdict: Verdict
    # Accepted arrows (threat) or the costly arrows of an unclear question, as UCI; empty for none.
    moves: tuple[str, ...]
    lines: tuple[GradedLine, ...]
    # False when the material search hit its node cap: the key may miss a threat, so no question
    # is asked (`threat_search.grade_question`).
    complete: bool = True
    # D-70: the paying captures below the material tier, as UCI. Never empty without a key.
    smaller: tuple[str, ...] = ()
    # G2 (Phase 282 D-10): key moves whose deeper confirmation (D-72) hit the node cap, as UCI.
    # Not empty means `complete` is False.
    unconfirmed: tuple[str, ...] = ()
    # Phase 282 D-45, D-47: key moves and smaller threats by the material side alone that no engine
    # line scores yet, as UCI. The caller searches them and grades again with `scores`; until then
    # they count.
    unscored: tuple[str, ...] = ()
    # Rule round 10: key moves that win a pawn by the search alone and not in the engine's own line,
    # as UCI. The caller searches the player's best defences and grades again with `defences`; until
    # then they count.
    contested: tuple[str, ...] = ()


def is_engine_only(verdict: ThreatVerdict) -> bool:
    """Phase 285 D-02: no key line holds a capture that pays on its own square, a mate or a forced
    material win. The key lines are the verdict's lines of kind "threat" (the accepted first
    moves)."""
    return not any(
        line.pays > 0 or line.mate_ply is not None or (line.material or 0) > 0
        for line in verdict.lines
        if line.kind == "threat"
    )


def player_es(cp: int | None, mate: int | None, player: chess.Color) -> float | None:
    """The player's ES for a white-POV score; None when the line has no score."""
    color: Literal["white", "black"] = "white" if player == chess.WHITE else "black"
    if mate is not None:
        return eval_mate_to_expected_score(mate, color)
    if cp is not None:
        return eval_cp_to_expected_score(cp, color)
    return None


def question_eligible(board: chess.Board, es_before: float | None) -> bool:
    """D-18: ask only when the player is not in check and their ES is inside the eval band."""
    if board.is_check() or es_before is None:
        return False
    return QUESTION_ES_LOW <= es_before <= QUESTION_ES_HIGH


def null_move_board(board: chess.Board) -> chess.Board:
    """The position after the player passes, without move stack (the caller's board is untouched)."""
    null_board = board.copy(stack=False)
    null_board.push(chess.Move.null())
    return null_board.copy(stack=False)


def _engine_mate_ply(line: EngineLine, null_board: chess.Board) -> int | None:
    """Line ply of the mate an engine line announces for the opponent (mate in N = ply 2N - 2)."""
    if line.mate is None or line.mate == 0:
        return None
    opponent_mates = (line.mate > 0) == (null_board.turn == chess.WHITE)
    return 2 * abs(line.mate) - 2 if opponent_mates else None


def _costs(
    null_board: chess.Board, es_before: float, lines: Sequence[EngineLine]
) -> list[tuple[EngineLine, float, float]]:
    """(line, the player's ES after it, what it costs the player) for every line with a move and a
    score. The player is the side NOT to move on the null-move board."""
    out: list[tuple[EngineLine, float, float]] = []
    for line in lines:
        if not line.pv:
            continue
        es_after = player_es(line.cp, line.mate, not null_board.turn)
        if es_after is not None:
            out.append((line, es_after, es_before - es_after))
    return out


def _standout_baseline(costs: Sequence[float], rules: GraderRules, legal_moves: int) -> float:
    """The cost of the line the stand-out is measured against, never below zero. With fewer legal
    moves than a full MultiPV search there is nothing to compare with: zero.

    Bug fix (overlay review 14): fewer lines than the rank used to mean zero whatever the reason.
    A search that returned one root move twice (`engine._select_complete_iteration_infos` has the
    cause) left three distinct lines in a position with thirty legal moves, the baseline fell to
    zero and every line at the plain bar was a threat: three arrows on moves that each only dealt
    with the player's own threat. 15 of 1,740 recorded questions had their key from this. The
    engine now returns distinct lines; this is the net below it. A line that is missing although
    the position has the moves is measured against the last line there is, which costs at least
    what the missing one would."""
    if len(costs) >= rules.standout_rank:
        return max(costs[rules.standout_rank - 1], 0.0)
    if costs and legal_moves >= rules.standout_rank:
        return max(costs[-1], 0.0)
    return 0.0


def capture_targets(board: chess.Board) -> dict[chess.Square, int]:
    """The enemy pieces the side to move can take with profit, by square: the static-exchange gain
    of every square it has a legal capture on (en passant left out). Empty when no capture pays."""
    targets: dict[chess.Square, int] = {}
    for move in board.generate_legal_captures():
        if board.is_en_passant(move):
            continue
        gain = capture_gain(board, move.to_square, board.turn)
        if gain > 0:
            targets[move.to_square] = gain
    return targets


def _newly_en_prise(null_board: chess.Board, move: chess.Move, before: int) -> int:
    """What the opponent's capture `move` leaves the player to take that was not there before: the
    player's best paying capture after it, on any square but the capture's own (the recapture is
    in the capture's count already), above `before`, their best one before the pass. Never below
    zero: a capture that also takes a piece out of an attack is not credited for that here.

    Owner UAT (game 3257942, ply 63): exf4 took a loose pawn with the pawn that guarded a bishop
    attacked by the king. The count on f4 said +1; the move loses a bishop for a pawn at once.
    Unlike a capture the player answers with something they had anyway (overlay review 11), the
    loss is the capture's own doing, and one static look sees it.
    """
    after = null_board.copy(stack=False)
    after.push(move)
    left = max(
        (gain for square, gain in capture_targets(after).items() if square != move.to_square),
        default=0,
    )
    return max(0, left - before)


def paying_captures(
    null_board: chess.Board,
    min_material: int = THREAT_MIN_MATERIAL,
    *,
    minus_unguarded: bool = True,
    pins: bool = True,
) -> dict[str, int]:
    """D-70: the opponent's captures that pay on their own square, as UCI with what each nets:
    what it takes there (`capture_move_gain`) minus what it leaves newly en prise
    (`_newly_en_prise`), at least `min_material`. No search and no engine.

    Overlay review 9 to 11. The material test nets a capture against everything the player can do
    within the horizon, also against a capture the player had before the pass (Bxc2 with the
    player's knight on a rook: -1), and the engine rates it against the player's best move. Both
    answer "is taking good", not "does it take something". Owner: a threat the player may ignore
    for a stronger one of their own is still a threat, to be seen and judged. The four-ply horizon
    was arbitrary for this as well: Bxe5 passed and Nxe5 did not, by one ply of the same fork.
    """
    # The player's best paying capture in the question position (the board before the pass).
    question = null_board.copy(stack=False)
    question.turn = not null_board.turn
    before = max(capture_targets(question).values(), default=0)
    paying: dict[str, int] = {}
    # G1: in the material search's own order, so the key lists its moves the same way with
    # colours swapped.
    flip = square_flip(null_board.turn)
    captures = sorted(null_board.generate_legal_captures(), key=lambda m: move_tie_key(m, flip))
    for move in captures:
        gain = capture_move_gain(null_board, move, pins=pins)
        if gain >= min_material and minus_unguarded:
            gain -= _newly_en_prise(null_board, move, before)
        if gain >= min_material:
            paying[move.uci()] = gain
    return paying


def _paying(null_board: chess.Board, rules: GraderRules) -> dict[str, int]:
    """The paying captures of the position; none when the rule or the material test is off."""
    if not rules.paying_captures or rules.min_material is None:
        return {}
    return paying_captures(
        null_board,
        rules.min_material,
        minus_unguarded=rules.capture_minus_unguarded,
        pins=rules.exchange_pins,
    )


def capture_threats(
    null_board: chess.Board, rules: GraderRules = DEFAULT_RULES
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The paying captures of a position on their own, as (key, smaller threats): the ones within
    the tier margin of the biggest, and the rest. For the analysis board when the side to move is
    in check (D-69, D-70): no pass exists there, so neither search can run and the static count is
    all there is."""
    paying = _paying(null_board, rules)
    floor = _tier_floor({}, paying, rules)
    key = tuple(move for move, gain in paying.items() if gain >= floor)
    return key, tuple(move for move in paying if move not in key)


def _is_parry(
    null_board: chess.Board,
    move: str,
    targets: dict[chess.Square, int],
    any_capture: bool = False,
    pins: bool = True,
) -> bool:
    """D-65: the opponent's move only takes away a capture the player had. `targets` are the
    player's profitable captures in the question position; the move is a parry when the best of
    them is worth less after it (the piece stepped aside, got a defender, was shielded, or took
    something itself).

    UAT: White had just played Nxe4 and Black could take back. After a pass, the three safe
    retreats of that knight each cost Black 0.43 to 0.46 expected score against 0.23 for the
    fourth line, stood out, and were shown as threats. They cost what Black's recapture was
    worth: expected score is measured against the player's own best move (D-54), and the
    comparison with the fourth-best line only helps when most moves parry.

    The count is static (`capture_gain`), so a check or a mate threat that leaves the piece en
    prise is no parry: the capture is still there, and what such a move costs is its own doing.

    `any_capture` (D-73, `parry_any_capture`): the move is a parry when any of the
    player's captures is worth less after it. Round 4 sheet, `seed-1281`: a knight (3) and a
    bishop (2) were both en prise. The bishop saved itself by taking a guarded knight (Bxb8 exf5
    Bh2, a trade), the best capture was still there, and the line stood out as a threat at 0.22,
    which is what the second capture was worth. A capture that pays on its own square is left to
    the first reading: taking a loose piece is the threat itself (D-70), whatever it guards on the
    way (`anchor-120490-50-lead1`: Qxd3 took a knight and guarded the one on d1; the owner: keep).
    """
    if not targets:
        return False
    parry = chess.Move.from_uci(move)
    after = null_board.copy(stack=False)
    after.push(parry)
    player = not null_board.turn
    if max(capture_gain(after, square, player) for square in targets) < max(targets.values()):
        return True
    if not any_capture or capture_move_gain(null_board, parry, pins=pins) > 0:
        return False
    return any(capture_gain(after, square, player) < gain for square, gain in targets.items())


def _parry_cost(
    null_board: chess.Board,
    costs: Sequence[tuple[EngineLine, float, float]],
    wins: dict[str, ForcedWin],
    targets: dict[chess.Square, int],
    rules: GraderRules,
) -> float | None:
    """What the costliest parry (D-65) among the engine's lines costs, None when none is one."""
    return max(
        (
            gain
            for line, _, gain in costs
            if line.pv[0] not in wins
            and _is_parry(
                null_board, line.pv[0], targets, rules.parry_any_capture, rules.exchange_pins
            )
        ),
        default=None,
    )


def _parries_a_move_later(
    null_board: chess.Board,
    line: EngineLine,
    gain: float,
    parry_cost: float | None,
    targets: dict[chess.Square, int],
    rules: GraderRules,
) -> bool:
    """D-73 (`parry_a_move_later`): the engine line's third move is a parry (D-65) in the
    position after its first two, with the player's capture still there before it, and the line
    costs less than a parry played at once. The first move only made the capture too dear for one
    move.

    Overlay review 16: with a knight en prise, Bc7 hit the queen first (Bc7 Qe8 Nc3) and cost 0.35
    against 0.39 for the retreat Nc3. The capture is still there by the static count, so D-65 saw
    no parry, and the line stood out against a fourth line that saved nothing.

    Both halves are needed (measured 2026-12-11). The cost alone turns on engine noise where a
    second idea costs about what the parry does (`seed-1281`: 0.224 against 0.228). The line alone
    takes out a pawn that steps off its attacked square with a fork (`anchor-114789-21`: c4 Qe4
    d5, the reply played in the game), which costs far more than any parry there."""
    if not rules.parry_a_move_later or parry_cost is None or gain >= parry_cost:
        return False
    if len(line.pv) < 3:
        return False
    board = null_board.copy(stack=False)
    for uci in line.pv[:2]:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            return False
        board.push(move)
    player = not null_board.turn
    if max(capture_gain(board, square, player) for square in targets) < max(targets.values()):
        return False
    return _is_parry(board, line.pv[2], targets, rules.parry_any_capture, rules.exchange_pins)


def _engine_kind(
    gain: float,
    standout_floor: float | None,
    win: ForcedWin | None,
    keyed: bool,
    parry: bool,
    rules: GraderRules,
    later_win: bool = False,
) -> LineKind:
    # `keyed`: the material side put the move in the key (a forced win of the top tier that is no
    # delay, or a paying capture in the tier, D-70).
    # `later_win`: the line cannot be a threat by the engine test (next to a forced mate, G3; or
    # the `engine_delay` variant).
    if keyed:
        return "threat"
    if parry or gain < rules.threat_es_drop:
        return "quiet"
    # A rider (D-62) cannot stand out: what it costs is the heavier threat it rides on. Neither
    # can a delay (D-67): one that stands out on its own is never taken out of the key.
    stands_out = win is None and standout_floor is not None and gain >= standout_floor
    return "threat" if stands_out and not later_win else "near"


def _capture_floor(
    null_board: chess.Board,
    move: str,
    costs: Sequence[tuple[EngineLine, float, float]],
    top_tier: frozenset[str],
    rules: GraderRules,
) -> float | None:
    """D-69 (`capture_plain_bar`): the engine-test floor of a capture that pays by the static
    exchange on its square: D-63's bar without the stand-out margin, so the plain threat bar when
    the position holds no forced win. None when the move is no such capture.

    Overlay review 6: Qxc2 took a loose pawn and cost 0.18, as much as two quiet moves, so it did
    not stand out; the material test saw no win because the player takes a pawn back that was
    loose before the pass too. The engine cost keeps out a capture that loses to a tactic."""
    if not rules.capture_plain_bar or rules.standout_es_margin is None:
        return None
    capture = chess.Move.from_uci(move)
    if not null_board.is_capture(capture) or null_board.is_en_passant(capture):
        return None
    paid = capture_gain(null_board, capture.to_square, null_board.turn, pins=rules.exchange_pins)
    if paid <= 0:
        return None
    return max((gain for line, _, gain in costs if line.pv[0] in top_tier), default=0.0)


def _plays_a_win_later(line: EngineLine, wins: dict[str, ForcedWin], rules: GraderRules) -> bool:
    """A variant, not in the registry (`engine_delay`): the engine line plays a forced win of the position on one of
    the opponent's next two moves, so its first move only delays that win (overlay review 1: O-O
    with the forced Qe4+ two moves later)."""
    if not rules.engine_delay:
        return False
    return any(move in wins for move in line.pv[2:_ENGINE_DELAY_PLIES:2])


def _is_parry_win(
    null_board: chess.Board,
    win: ForcedWin,
    targets: dict[chess.Square, int],
    rules: GraderRules,
) -> bool:
    """D-69 (`parry_forced`): a forced win whose move is a parry (D-65) and whose line then
    takes a piece the opponent could already take with profit, for no more than that capture was
    worth before. Overlay review 2: Ba5 saved a bishop and a knight, then Nxb5 took a pawn that
    was en prise before. A retreat that wins something new (a fork) stays a threat."""
    if not rules.parry_forced or win.mate_ply is not None:
        return False
    # A capture is judged as a capture: taking a loose piece is the threat itself.
    if null_board.is_capture(chess.Move.from_uci(win.move)):
        return False
    if not _is_parry(null_board, win.move, targets, rules.parry_any_capture, rules.exchange_pins):
        return False
    taken = win.captures or line_captures(null_board, win.pv)
    if not taken:
        return False
    loose = capture_targets(null_board)
    return win.material <= loose.get(chess.parse_square(taken[0][0]), 0)


def _standout_floor(
    costs: Sequence[tuple[EngineLine, float, float]],
    top_tier: frozenset[str],
    rules: GraderRules,
    legal_moves: int,
) -> float | None:
    """The least cost that makes an engine line a threat by the engine test, None when the test is
    off: the stand-out margin above the baseline, and (D-63) no less than the costliest forced win.

    UAT: with a knight en prise, Qxg5 (taking it) cost 0.50 and the quiet Bd6 cost 0.27 and stood
    out, so "Also a threat: Bd6" was shown, though Bd6 only added a mate threat one move later to
    the knight that was already hanging. A forced win outside the engine's lines sets no bar: it
    costs less than every line the search returned.
    """
    if rules.standout_es_margin is None:
        return None
    gains = [gain for _, _, gain in costs]
    forced_cost = max((gain for line, _, gain in costs if line.pv[0] in top_tier), default=0.0)
    baseline = _standout_baseline(gains, rules, legal_moves)
    return max(baseline + rules.standout_es_margin, forced_cost)


def _tier_floor(wins: dict[str, ForcedWin], paying: dict[str, int], rules: GraderRules) -> int:
    """The least material that is in the tier (D-62): the tier margin below the heaviest material
    threat of the position, forced wins and paying captures together (D-70: the drill asks for the
    biggest threat). A mate sets no tier here: G3 handles it before the tier is asked for
    (`_mate_tier`)."""
    margin = rules.material_tier_margin
    sizes = [win.material for win in wins.values() if win.mate_ply is None] + list(paying.values())
    return max(sizes) - margin if margin is not None and sizes else 0


def _mate_tier(
    wins: dict[str, ForcedWin], rules: GraderRules
) -> tuple[frozenset[str], frozenset[str]] | None:
    """G3 (Phase 282 D-10, `mate_sets_tier`): (the fastest forced mates, the slower ones) when
    the position holds a forced mate, else None.

    A mate is the biggest threat there is, and the drill asks for the biggest threat (D-70). Next
    to a forced mate the key is the fastest mate, or mates when several are as fast. Everything
    else is below it: a slower mate is a delay (D-67: only the imminent threat counts), a material
    win rides on the mate (D-62), a paying capture is a smaller threat (D-70), and no engine line
    is a threat (a line that costs as much as a mate is a mate past the search's horizon, so a
    slower one).

    Phase 273 close review: next to Qh7#, seven knight moves that each forced material were full
    key moves, and the analysis board drew 21 solid arrows on a crafted position. 10 of 913
    recorded threat questions."""
    if not rules.mate_sets_tier:
        return None
    mates = {move: win.mate_ply for move, win in wins.items() if win.mate_ply is not None}
    if not mates:
        return None
    fastest = min(mates.values())
    return (
        frozenset(move for move, ply in mates.items() if ply == fastest),
        frozenset(move for move, ply in mates.items() if ply > fastest),
    )


def _top_tier(wins: dict[str, ForcedWin], floor: int) -> frozenset[str]:
    """The forced wins that are threats (D-62): every mate, and the material wins at or above the
    tier floor. The rest ride on a heavier threat."""
    return frozenset(
        win.move for win in wins.values() if win.mate_ply is not None or win.material >= floor
    )


def _standing_out(
    costs: Sequence[tuple[EngineLine, float, float]], rules: GraderRules, legal_moves: int
) -> dict[str, float]:
    """The moves that pass the two numbers of the engine test on their own, with what they cost:
    the threat bar and the stand-out margin above the baseline. Empty when the engine test is
    off."""
    if rules.standout_es_margin is None:
        return {}
    baseline = _standout_baseline([gain for _, _, gain in costs], rules, legal_moves)
    bar = max(baseline + rules.standout_es_margin, rules.threat_es_drop)
    return {line.pv[0]: gain for line, _, gain in costs if gain >= bar}


def _full_win_depth(win: ForcedWin, material: int) -> int:
    """Plies after its move at which `win` first forces `material`; past the horizon if never."""
    return next((plies for plies, gain in enumerate(win.gains) if gain >= material), len(win.gains))


def _wins_as_much_sooner(other: ForcedWin, win: ForcedWin) -> bool:
    """`other` has forced at least as much as `win` at every depth, and `win`'s full material
    sooner. "At every depth" is what keeps a capture that wins part at once and the rest later:
    measured by the full win alone it looks slow next to a quiet move that wins it all in one go."""
    never_behind = all(theirs >= ours for theirs, ours in zip(other.gains, win.gains, strict=True))
    return never_behind and _full_win_depth(other, win.material) < _full_win_depth(
        win, win.material
    )


def _takes_the_same_sooner(other: ForcedWin, win: ForcedWin) -> bool:
    """Every piece `win` takes, `other` takes too and no later, at least one of them sooner."""
    ours = dict(win.captures)
    theirs = dict(other.captures)
    if not ours or any(
        square not in theirs or theirs[square] > ply for square, ply in ours.items()
    ):
        return False
    return any(theirs[square] < ply for square, ply in ours.items())


def _is_trade(null_board: chess.Board, move: chess.Move, pins: bool = True) -> bool:
    """`move` is a capture that pays nothing on its square and that the defender can legally take
    back there. The legal move is asked for because the static count knows no pins."""
    if capture_move_gain(null_board, move, pins=pins) != 0:
        return False
    after = null_board.copy(stack=False)
    after.push(move)
    return any(reply.to_square == move.to_square for reply in after.generate_legal_captures())


def _trades_first(
    null_board: chess.Board, other: ForcedWin, win: ForcedWin, rules: GraderRules
) -> bool:
    """D-72 (`trade_first_delay`): `win` starts with a capture, and
    every other piece its line takes `other` takes sooner, for at least as much in all. Unless the
    piece `win` took first guarded one of them: taking the defender is a threat of its own.

    Overlay review 15: Bxg1 Rxg1 dxe4 stood next to dxe4. A bishop for a knight that guarded
    nothing, then the pawn dxe4 takes at once. `_takes_the_same_sooner` asks that `other` take
    every piece of `win`, and dxe4 does not take the knight; the profiles are equal because the
    played-out captures of depth 0 run through the recapture and the pawn. D-67 left its trade
    clause out because the owner kept three trade-first moves, each a capture of the defender
    (R5.11, R5.14, R5.15), which this exception keeps. The guard test is the plain attack on the
    square in the position after the pass: a guard from behind another piece is not seen.

    D-73 (`trade_reads_line`), overlay review 19: gxh5 took a guarded pawn, and the profile
    listed that pawn alone, because not taking back loses as much as taking back and losing b2
    (Qxh5 Bxb2+). With nothing after the first capture the clause never fired. A first capture
    that pays nothing on its square, and that the defender can legally take back, reads the rest
    off the search's line. The legal recapture is asked for because the static count knows no
    pins: at `anchor-971216-16` it priced Qxe4+ at nothing since a pinned knight "guards" e4 (the
    owner: keep Qxe4+, a pawn with check)."""
    move = chess.Move.from_uci(win.move)
    if not null_board.is_capture(move) or null_board.is_en_passant(move):
        return False
    first = chess.square_name(move.to_square)
    rest = {square: ply for square, ply in win.captures if square != first}
    if not rest and rules.trade_reads_line and _is_trade(null_board, move, rules.exchange_pins):
        rest = {sq: ply for sq, ply in line_captures(null_board, win.pv) if sq != first}
    if not rest or other.material < win.material:
        return False
    theirs = dict(other.captures)
    if any(square not in theirs or theirs[square] >= ply for square, ply in rest.items()):
        return False
    defender = not null_board.turn
    return not any(
        move.to_square in null_board.attackers(defender, chess.parse_square(square))
        for square in rest
    )


def _makes_redundant(
    null_board: chess.Board, other: ForcedWin, win: ForcedWin, rules: GraderRules
) -> bool:
    """D-67's two tests of `win` against `other`. D-69 (`same_pieces_outrank`): `other` cannot
    make `win` redundant by winning as much sooner when `win` takes the same pieces sooner. A check
    in front of a capture scores more at depth 0 than the capture itself, since the played-out
    captures run through the forced recapture (overlay review 4: Nd3+ in front of Bxd2+)."""
    if _takes_the_same_sooner(other, win):
        return True
    if rules.trade_first_delay and _trades_first(null_board, other, win, rules):
        return True
    if rules.same_pieces_outrank and _takes_the_same_sooner(win, other):
        return False
    return _wins_as_much_sooner(other, win)


def _exempt_from(
    win: ForcedWin,
    other: ForcedWin,
    standing_out: dict[str, float],
    cost: dict[str, float],
    rules: GraderRules,
) -> bool:
    """D-69 (`delay_exempt_needs_cost`): `win` stands out, and the engine does not rate
    `other` above it. A delayed version of a big win always stands out, because it is the same win
    (overlay review 5 and 8: Rfd8 behind Qxc3, b4 behind Nc7+). A win outside the engine's lines
    costs less than every line.

    Phase 282 D-46 (`bigger_win_no_delay`): neither does a win need the stand-out margin when it
    takes more than `other` and costs the plain bar and more than `other` does. Round 5 sheet,
    `anchor-246976-43-lead1`: g5 won a pinned knight (3, 0.30) and read as a delay of Bxf6+ (2,
    0.16), which takes on f6 sooner; it missed the margin by 0.008. The same win played later
    takes no more, so it stays a delay."""
    other_cost = cost.get(other.move, -1.0)
    if win.move in standing_out and standing_out[win.move] >= other_cost:
        return True
    win_cost = cost.get(win.move, -1.0)
    return (
        rules.bigger_win_no_delay
        and win.material > other.material
        and win_cost >= rules.threat_es_drop
        and win_cost > other_cost
    )


def _delays(
    null_board: chess.Board,
    wins: dict[str, ForcedWin],
    top_tier: frozenset[str],
    standing_out: dict[str, float],
    cost: dict[str, float],
    rules: GraderRules,
) -> frozenset[str]:
    """D-67: the material wins of the top tier that another one makes redundant. Such a move
    leaves the key (a drawn arrow on it is a wrong arrow), like a rider.

    The owner's spot-check: with a rook pinned and en prise the key held 25 moves, since every
    waiting move "forces" the rook one move later; with a bishop trapped it held 16. Only the
    imminent threat counts. Two tests, each against another material win of the top tier:

    - it wins as much sooner (`_wins_as_much_sooner`): a waiting move, or a slower second idea;
    - it takes the same pieces sooner (`_takes_the_same_sooner`): a check or an extra attacker put
      in front of the same capture.

    Never a delay: a mate, a move that passes the engine test on its own (the engine's own choice
    of threat: the quiet move that keeps a king in the centre next to a capture that only wins the
    exchange), a win the search could not profile, and wins that only make each other redundant
    (`_redundant_next_to_a_win_that_stays`). Tried and left out: "the same capture after
    a trade" (the owner called removing the defender a threat of its own three times out of four);
    `_trades_first` is that clause with an exception for the defender (D-72, D-73).
    """
    if not rules.delay_test:
        return frozenset()
    profiled = [
        wins[move] for move in sorted(top_tier) if wins[move].mate_ply is None and wins[move].gains
    ]
    # For each win, the wins that make it redundant.
    by_cost = rules.delay_exempt_needs_cost
    made_redundant_by = {
        win.move: frozenset(
            other.move
            for other in profiled
            if other is not win
            and _makes_redundant(null_board, other, win, rules)
            and not (by_cost and _exempt_from(win, other, standing_out, cost, rules))
        )
        for win in profiled
        if by_cost or win.move not in standing_out
    }
    return _redundant_next_to_a_win_that_stays(
        frozenset(win.move for win in profiled), made_redundant_by, rules.delay_of_a_delay
    )


def _redundant_next_to_a_win_that_stays(
    moves: frozenset[str], made_redundant_by: dict[str, frozenset[str]], chained: bool = False
) -> frozenset[str]:
    """The moves that a win staying in the key makes redundant.

    Two wins can each make the other redundant, one by each test: a capture that only pays after
    the exchange (it wins nothing at once) next to a check that takes the same pawn a move later.
    They are the same threat in two move orders. Dropping every move that anything makes redundant
    would lose both, so a move leaves the key only for a win that itself stays: settled step by
    step from the wins nothing makes redundant, and wins that only point at each other at the end
    all stay. It keeps a move in 6 of 2,527 recorded positions (in 4 of them the key would
    otherwise lose every material win).

    `chained` (D-73, `delay_of_a_delay`): a move that only a delay makes redundant is a delay
    too, where it stayed before. Round 4 sheet, `anchor-2230789-37-lead2`: d6+ was the check in
    front of exf5, exf5 left as a trade in front of Qxb7's pawn, and d6+ came back into the key
    with nothing left to be the delay of.
    """
    staying: set[str] = set()
    delays: set[str] = set()
    undecided = set(moves)
    settled = True
    while settled:
        settled = False
        for move in sorted(undecided):
            others = made_redundant_by.get(move, frozenset())
            if not others & staying and not others <= delays:
                continue
            leaves = bool(others & staying) or (chained and bool(others & delays))
            (delays if leaves else staying).add(move)
            undecided.discard(move)
            settled = True
    return frozenset(delays)


def _win_depth(win: ForcedWin | None, rules: GraderRules) -> int | None:
    return rules.line_depth if win is not None and win.mate_ply is None else None


def grade_line(
    board: chess.Board,
    es_before: float,
    line: EngineLine,
    rules: GraderRules = DEFAULT_RULES,
) -> GradedLine | None:
    """Read one engine line on its own (the restricted search of a drawn arrow, D-35): what it
    costs, never a threat. A forced win is always in the key, and a move outside the engine's top
    lines cannot stand out from them. A parry is quiet at any cost (D-65). `board` is the question
    position, the player to move. None when the line has no move or no score.

    Bug fix (Phase 282, owner's report): the veto's bar (D-48) is read here too. `refuted` was only
    set on moves the material side had called a threat, so a drawn exf3 that took a bishop and lost
    the queen to Rxe7 was explained as a parry ("only saves a piece you could have taken")."""
    null_board = null_move_board(board)
    costs = _costs(null_board, es_before, [line])
    if not costs:
        return None
    _, es_after, gain = costs[0]
    parry = _is_parry(
        null_board,
        line.pv[0],
        _targets(board, rules),
        rules.parry_any_capture,
        rules.exchange_pins,
    )
    return GradedLine(
        move=line.pv[0],
        pv=line.pv,
        es_after=es_after,
        gain=gain,
        material=0,
        mate_ply=_engine_mate_ply(line, null_board),
        win_depth=None,
        kind="near" if gain >= rules.threat_es_drop and not parry else "quiet",
        parry=parry,
        refuted=rules.veto_cost is not None and gain < rules.veto_cost,
    )


def _distinct_first_moves(lines: Sequence[EngineLine]) -> list[EngineLine]:
    """Drop a line whose first move an earlier line already has.

    A MultiPV index can carry a stale line from an earlier iteration when the node limit lands in an
    aspiration re-search (see engine._select_final_infos), so the same root move can appear twice.
    The earlier MultiPV index is the fresher, better-ranked one. The grader's own search no longer
    returns such lines (`engine._select_complete_iteration_infos`, overlay review 14); recorded
    lines and that function's fallback still can, and `_standout_baseline` covers the lost line.
    """
    seen: set[str] = set()
    kept: list[EngineLine] = []
    for line in lines:
        if line.pv and line.pv[0] in seen:
            continue
        if line.pv:
            seen.add(line.pv[0])
        kept.append(line)
    return kept


def _first_moves(lines: Sequence[GradedLine], kind: LineKind) -> tuple[str, ...]:
    return tuple(dict.fromkeys(line.move for line in lines if line.kind == kind))


def _material_search(null_board: chess.Board, rules: GraderRules) -> MaterialSearch:
    if rules.min_material is None:
        return MaterialSearch(wins=(), complete=True, nodes=0)
    return forced_wins(
        null_board,
        depth=rules.line_depth,
        min_material=rules.min_material,
        node_cap=rules.material_node_cap,
        symmetric_order=rules.symmetric_order,
    )


def _targets(board: chess.Board, rules: GraderRules) -> dict[chess.Square, int]:
    return capture_targets(board) if rules.parry_test else {}


def _material_key(
    null_board: chess.Board,
    costs: Sequence[tuple[EngineLine, float, float]],
    wins: dict[str, ForcedWin],
    parry_wins: frozenset[str],
    paying: dict[str, int],
    rules: GraderRules,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """What the material side says: (the forced wins of the top tier, the delays among the wins,
    the moves it puts in the key)."""
    # A parry win sets no tier: the wins next to it are judged among themselves.
    tier_wins = {m: w for m, w in wins.items() if m not in parry_wins}
    mate_tier = _mate_tier(tier_wins, rules)
    if mate_tier is not None:
        # G3: the fastest mates are the key; nothing else is compared.
        fastest, slower = mate_tier
        return fastest, slower, fastest
    # Two floors (D-70). The captures are measured against the heaviest threat of any kind. The
    # forced wins only against what the search confirms: a capture it does not call a forced win
    # may be refuted by a tactic, and such a capture once pushed a sound pawn win out of the key
    # (`seed-1109`: Bxf4 takes a bishop and loses the queen to a discovered attack).
    tier_floor = _tier_floor(tier_wins, paying, rules)
    confirmed = (
        {move: gain for move, gain in paying.items() if move in tier_wins}
        if rules.capture_tier_needs_search
        else paying
    )
    top_tier = _top_tier(tier_wins, _tier_floor(tier_wins, confirmed, rules))
    legal_moves = null_board.legal_moves.count()
    standing_out = _standing_out(costs, rules, legal_moves)
    cost = {line.pv[0]: gain for line, _, gain in costs}
    delays = _delays(null_board, wins, top_tier, standing_out, cost, rules)
    # D-70: a paying capture in the tier is in the key by what it takes on its own square,
    # whatever the search made of it (netted to nothing, a rider, a delay or a parry).
    in_tier = frozenset(move for move, gain in paying.items() if gain >= tier_floor)
    return top_tier, delays, (top_tier - delays) | in_tier


def _is_close_win(
    null_board: chess.Board,
    win: ForcedWin,
    gain: float,
    key_moves: frozenset[str],
    wins: Mapping[str, ForcedWin],
    key_cost: float,
    rules: GraderRules,
) -> bool:
    """Rule round 10 (`close_win_margin`): `win`, a forced win outside the key, is about as strong
    as the key, whose costliest move costs the player `key_cost`.

    Disagree report 22: Qxf4 won a rook by force, like the key move Rxe1+, and earned nothing. The
    search counted 3 for it and 5 for the key move, by one ply of the same tactic. Report 5: Qf6+
    won two pawns as fast as the key move Qxg6+ won another one, and was out as the delay of a third
    move that is itself a delay (D-73). That chain stays: the owner took d6+ out of the key by it,
    with the same profile (`anchor-2230789-37-lead2`). So the key does not change, and the arrow
    earns a smaller threat's points.

    What D-62 and D-67 took out of the key on purpose gets no credit: a rider or a waiting move wins
    nothing at once (the profile's first entry), and a check or a trade in front of a key move that
    wins no more than the key does is made redundant by it. Nor does another promotion on a key move's squares, which the arrow
    matches already."""
    if rules.close_win_margin is None or rules.min_material is None or not key_moves:
        return False
    if win.mate_ply is not None or not win.gains or win.gains[0] < rules.min_material:
        return False
    if gain < max(rules.threat_es_drop, key_cost - rules.close_win_margin):
        return False
    if any(move[:_SQUARES_LEN] == win.move[:_SQUARES_LEN] for move in key_moves):
        return False
    return not any(
        _makes_redundant(null_board, wins[move], win, rules) for move in key_moves if move in wins
    )


def _grade_lines(
    null_board: chess.Board,
    es_before: float,
    lines: Sequence[EngineLine],
    wins: dict[str, ForcedWin],
    targets: dict[chess.Square, int],
    paying: dict[str, int],
    rules: GraderRules,
) -> list[GradedLine]:
    costs = _costs(null_board, es_before, _distinct_first_moves(lines))
    parry_wins = frozenset(
        win.move for win in wins.values() if _is_parry_win(null_board, win, targets, rules)
    )
    mated = _mate_tier(wins, rules) is not None
    top_tier, delays, key_moves = _material_key(null_board, costs, wins, parry_wins, paying, rules)
    floor = _standout_floor(costs, top_tier, rules, null_board.legal_moves.count())
    parry_cost = _parry_cost(null_board, costs, wins, targets, rules)
    graded: list[GradedLine] = []
    for line, es_after, gain in costs:
        win = wins.get(line.pv[0])
        # A forced win is judged by the material test, which counts from the board as it stands.
        parry = line.pv[0] in parry_wins or (
            win is None
            and (
                _is_parry(
                    null_board,
                    line.pv[0],
                    targets,
                    rules.parry_any_capture,
                    rules.exchange_pins,
                )
                or _parries_a_move_later(null_board, line, gain, parry_cost, targets, rules)
            )
        )
        capture_floor = _capture_floor(null_board, line.pv[0], costs, top_tier, rules)
        line_floor = floor if capture_floor is None else capture_floor
        kind = _engine_kind(
            gain,
            line_floor,
            win,
            line.pv[0] in key_moves,
            parry,
            rules,
            later_win=mated or _plays_a_win_later(line, wins, rules),
        )
        graded.append(
            GradedLine(
                move=line.pv[0],
                pv=line.pv,
                es_after=es_after,
                gain=gain,
                material=0 if win is None else win.material,
                mate_ply=_engine_mate_ply(line, null_board) if win is None else win.mate_ply,
                win_depth=_win_depth(win, rules),
                kind=kind,
                forced=win is not None,
                parry=parry,
                delay=line.pv[0] in delays and kind != "threat",
                pays=paying.get(line.pv[0], 0),
                # A capture below the tier that passes the engine test (D-63's bar: it costs as
                # much as the forced win) is a threat by that test, not a smaller one.
                smaller=line.pv[0] in paying and kind != "threat",
            )
        )
    # A key move outside the engine's lines costs less than every line in them. One that is in the
    # key by the engine test alone counts too: next to it a cheaper win is not close.
    key_cost = max(
        (gain for (_, _, gain), line in zip(costs, graded, strict=True) if line.kind == "threat"),
        default=0.0,
    )
    if not mated:
        graded = [
            replace(line, close=True)
            if (win := wins.get(line.move)) is not None
            and not (line.kind == "threat" or line.parry or line.smaller)
            and _is_close_win(null_board, win, gain, key_moves, wins, key_cost, rules)
            else line
            for (_, _, gain), line in zip(costs, graded, strict=True)
        ]
    seen = {line.move for line in graded}
    # A forced win the engine's lines do not hold: a line of its own, with the search's line.
    graded += [
        GradedLine(
            move=win.move,
            pv=win.pv,
            es_after=None,
            gain=None,
            material=win.material,
            mate_ply=win.mate_ply,
            win_depth=_win_depth(win, rules),
            kind="threat" if win.move in key_moves else "quiet",
            forced=True,
            delay=win.move in delays and win.move not in key_moves,
            pays=paying.get(win.move, 0),
            smaller=win.move in paying and win.move not in key_moves,
        )
        for win in wins.values()
        if win.move not in seen
    ]
    seen |= set(wins)
    # D-70: a paying capture neither the engine's lines nor the material search hold: a line of
    # its own, the capture alone (no search stands behind it).
    graded += [
        GradedLine(
            move=move,
            pv=(move,),
            es_after=None,
            gain=None,
            material=0,
            mate_ply=None,
            win_depth=None,
            kind="threat" if move in key_moves else "quiet",
            pays=gain,
            smaller=move not in key_moves,
        )
        for move, gain in paying.items()
        if move not in seen
    ]
    return graded


def _won_back(null_board: chess.Board, win: ForcedWin, rules: GraderRules) -> ForcedOutcome:
    """D-72 (`confirm_search_wins`): "wins" when, from the end of `win`'s line, the defender to
    move, the defender forces back at least what `win` won (or mates), by the same material
    search. "holds" when not, when the line ends with the attacker to move, and when the line
    cannot be replayed on the board (a win handed in from outside the search). "capped" when the
    search hit its node cap: no answer (G2, Phase 282 D-10; `_refuted_wins` says what follows).

    Overlay review 13: Nxf6+ gxf6 Bb7 Rb8 Bxa6 won a pawn on the last ply the search looks at,
    and Rb6 trapped the bishop on the next. The mirror of the search's known blind spot: there a
    win lies past the horizon, here the loss does."""
    end = null_board.copy(stack=False)
    for uci in win.pv:
        move = chess.Move.from_uci(uci)
        if move not in end.legal_moves:
            return "holds"
        end.push(move)
    if end.turn == null_board.turn:
        return "holds"
    return forces_win(
        end,
        depth=rules.line_depth,
        min_material=win.material,
        node_cap=rules.material_node_cap,
        symmetric_order=rules.symmetric_order,
    )


def _costs_the_plain_bar(line: GradedLine, rules: GraderRules) -> bool:
    return line.gain is not None and line.gain >= rules.threat_es_drop


def _is_contested(
    null_board: chess.Board,
    line: GradedLine,
    played: Mapping[str, tuple[float, tuple[str, ...]]],
    rules: GraderRules,
) -> bool:
    """Rule round 10 (`small_win_needs_proof`): a win of the smallest size that costs less than the
    threat bar, and that the engine's own line for the move does not end with. `played` holds what
    the engine says about single moves: (cost, line).

    That line is one reply of many, and another search of the same position can show another: it only
    raises the doubt. The player's best defences settle it (`_is_held`). Only the smallest wins are
    asked: a bigger one can lie past the end of the engine's line (`anchor-404989-117`: b7 queens in
    a won pawn ending, the owner's answer, and twelve plies of king moves show nothing)."""
    if not rules.small_win_needs_proof or line.material is None or rules.min_material is None:
        return False
    if line.material > rules.min_material or line.move not in played:
        return False  # without an engine line `ThreatVerdict.unscored` asks for one first
    cost, pv = played[line.move]
    if cost >= rules.threat_es_drop:
        return False
    lost = _lost_material(null_board, pv)
    return lost is not None and lost < line.material


def _is_held(
    null_board: chess.Board, move: str, material: int, defences: Sequence[EngineLine]
) -> bool:
    """Whether one good defence against `move` keeps the material: within PAWN_HELD_ES_MARGIN of the
    best of `defences` (the engine's lines of the player's best replies), and not `material` down
    at the end of its line. A line too short to tell keeps nothing.

    Disagree report 10: Ng5 hit a pawn, one precise reply held it, and the engine did not take it.
    Report 17: Bb4 won a pawn that White was worse off for taking.

    Such a move becomes a near-threat, not nothing: a question with no other threat is unclear, so
    that both "No threat" and the arrow count. The engine's line alone would have been too little:
    of 96 key moves of stored questions that it speaks against, 28 win the pawn against every good
    defence ("clean pawn wins are threats", the owner)."""
    scored = [
        (es, reply)
        for reply in defences
        if (es := player_es(reply.cp, reply.mate, not null_board.turn)) is not None
    ]
    best = max((es for es, _ in scored), default=0.0)
    for es, reply in scored:
        if es < best - PAWN_HELD_ES_MARGIN or _mated_ply(null_board, reply) is not None:
            continue
        lost = _lost_material(null_board, (move, *reply.pv))
        if lost is not None and lost < material:
            return True
    return False


@dataclass(frozen=True, slots=True)
class _WinCheck:
    """What `_refuted_wins` found, as UCI moves."""

    # The forced wins that are none after all.
    refuted: frozenset[str]
    # Those among them that only a good defence of the engine speaks against: near-threats.
    held: frozenset[str]
    # Wins whose engine line speaks against them, without the defences that would settle it.
    contested: frozenset[str]
    # Wins whose confirmation hit the node cap.
    capped: frozenset[str]


def _strongest_held(
    graded: Sequence[GradedLine],
    held: Collection[str],
    contested: Collection[str],
    played: Mapping[str, tuple[float, tuple[str, ...]]],
) -> str | None:
    """The move of `held` that costs the player clearly more (HELD_STAYS_ES_MARGIN) than every threat
    left in `graded`, None without one or without a threat left.

    Owner's spot-check of round 10 (window 4644): Rd3 was the engine's best move by far (0.14), and
    left the key because the best defence's line ended a move before the pawn fell. Nd3 stayed, which
    costs the player nothing, so the best arrow on the board was a wrong one. That a defence holds
    the pawn is a doubt, and it must not put a weaker move above the one the engine likes best. With
    no threat left the question is unclear and the arrow counts anyway.

    A threat without a score, or one that is `contested` itself, ends the comparison: the caller
    searches it first and grades the question again. It may be held as well then, and the question
    unclear (Rh3 behind Rg3+, window 4539). A mate has no score and outranks every pawn."""
    left = [line.move for line in graded if line.kind == "threat"]
    if not held or not left or any(m not in played or m in contested for m in left):
        return None
    strongest = max(sorted(held), key=lambda move: played[move][0])
    top = max(played[move][0] for move in left)
    return strongest if played[strongest][0] >= top + HELD_STAYS_ES_MARGIN else None


def _refuted_wins(
    null_board: chess.Board,
    es_before: float,
    lines: Sequence[EngineLine],
    wins: dict[str, ForcedWin],
    targets: dict[chess.Square, int],
    paying: dict[str, int],
    played: Mapping[str, tuple[float, tuple[str, ...]]],
    defences: Mapping[str, Sequence[EngineLine]],
    rules: GraderRules,
) -> _WinCheck:
    """`confirm_search_wins`: the forced wins that are none after all, because the defender wins the
    material back past the horizon or (rule round 10) holds it by the engine. Only a win
    that is in the key by the search alone is looked at (a paying capture is a threat by what it
    takes, D-70; a mate is not material), and a win that leaves can let another one into the key
    (a rider, a delay), so the key is graded again until every such win in it is confirmed.

    `confirm_spares_engine_lines`: a win whose engine line costs the plain bar is not looked at.
    What is tested is the search's own line, and its last move can be a greedy capture the opponent
    would not play. At `seed-1109` the search ends Bxe4's line with a knight taking a pawn into a
    pin, which f3 wins back, while Bxe4 is the engine's first line by a wide margin: the pawn
    D-70's guard rule kept in the key would have left it again.

    G2 (Phase 282 D-10): a confirmation the node cap ended has no answer. The win stays in the key
    (an unfinished refutation takes no threat off the board) and is handed back as capped, so the
    verdict can say that its key is not certain. Close review: 1 of 40 confirmations in 1,740
    recorded questions (`seed-88`, dxc4), silently, and whether the cap is hit hangs on move
    order."""
    refuted: set[str] = set()
    confirmed: set[str] = set()
    capped: set[str] = set()
    held: set[str] = set()
    kept: set[str] = set()
    contested: set[str] = set()
    while True:
        left = {move: win for move, win in wins.items() if move not in refuted}
        graded = _grade_lines(null_board, es_before, lines, left, targets, paying, rules)
        unchecked = [
            line.move
            for line in graded
            if line.kind == "threat"
            and line.forced
            and line.pays == 0
            and line.mate_ply is None
            and line.move not in confirmed
            and not (rules.confirm_spares_engine_lines and _costs_the_plain_bar(line, rules))
        ]
        if not unchecked:
            strongest = _strongest_held(graded, held, contested, played)
            if strongest is not None:
                # Back into the key, and through the confirmation it skipped as a held win.
                kept.add(strongest)
                held.remove(strongest)
                refuted.remove(strongest)
                continue
            return _WinCheck(*map(frozenset, (refuted, held, contested - refuted, capped)))
        doubted = {
            line.move
            for line in graded
            if line.move in unchecked and _is_contested(null_board, line, played, rules)
        }
        for move in unchecked:
            if move in doubted and move not in defences:
                contested.add(move)
            elif move in doubted - kept and _is_held(
                null_board, move, wins[move].material, defences[move]
            ):
                refuted.add(move)
                held.add(move)
                continue
            outcome = _won_back(null_board, wins[move], rules)
            (refuted if outcome == "wins" else confirmed).add(move)
            if outcome == "capped":
                capped.add(move)


def _vetoed(
    cost: Mapping[str, float],
    wins: dict[str, ForcedWin],
    paying: dict[str, int],
    rules: GraderRules,
) -> frozenset[str]:
    """Phase 282 D-45: the moves of the material side that the engine refutes, by what they cost the
    player. A forced mate is never one.

    Round 5 sheet: Qxd4 took a pawn and lost to Be3 (`seed-505`), Bxg5 took one and lost a piece to
    Nxe4 (`seed-88`), g5 chased a knight and won nothing (`anchor-1103236-24-lead1`). The cost is
    measured against the player's ES before the pass, their best move included, so a capture the
    player answers with something they had anyway does not go below zero for that (D-70 keeps it). A
    move below the bar gives the player something new, after a free move."""
    if rules.veto_cost is None:
        return frozenset()
    refuted: set[str] = set()
    for move in wins.keys() | paying.keys():
        win = wins.get(move)
        if move not in cost or (win is not None and win.mate_ply is not None):
            continue
        if cost[move] < rules.veto_cost:
            refuted.add(move)
    return frozenset(refuted)


def _with_scores(
    graded: Sequence[GradedLine],
    scored: Sequence[tuple[EngineLine, float, float]],
    refuted: frozenset[str],
    held: frozenset[str],
) -> tuple[GradedLine, ...]:
    """The graded lines with the engine's own searches of single moves (D-45) filled in: the engine's
    line and cost on a move the material side found (its own line can hold any reply that loses as
    much within its horizon), and a quiet line for each refuted move, so the solution shows what
    refutes it. A win that a good defence holds (`_is_held`) is a near-threat."""
    by_move = {line.pv[0]: (line, es_after, gain) for line, es_after, gain in scored}
    out: list[GradedLine] = []
    for line in graded:
        score = by_move.get(line.move) if line.gain is None else None
        if score is not None:
            line = replace(line, pv=score[0].pv, es_after=score[1], gain=score[2])
        if line.move in held and line.kind == "quiet":
            line = replace(line, kind="near", held=True)
        out.append(replace(line, refuted=True) if line.move in refuted else line)
    seen = {line.move for line in graded}
    out += [
        GradedLine(
            move=move,
            pv=line.pv,
            es_after=es_after,
            gain=gain,
            material=0,
            mate_ply=None,
            win_depth=None,
            kind="near" if move in held else "quiet",
            held=move in held,
            refuted=move in refuted,
        )
        for move, (line, es_after, gain) in by_move.items()
        if move in refuted | held and move not in seen
    ]
    return tuple(out)


def _unscored(graded: Sequence[GradedLine], rules: GraderRules) -> tuple[str, ...]:
    """The moves a veto could still take out: no mate, and no engine score. The key first, then the
    smaller threats (Phase 282 D-47: a blunder earns no point and no thin arrow either), so a caller
    with a limit spends it on the accepted arrows."""
    if rules.veto_cost is None:
        return ()
    unscored = [line for line in graded if line.gain is None and line.mate_ply is None]
    key = [line.move for line in unscored if line.kind == "threat"]
    smaller = [line.move for line in unscored if line.smaller and rules.veto_smaller]
    return tuple(key + smaller)


def classify_threat(
    board: chess.Board,
    es_before: float,
    lines: Sequence[EngineLine],
    rules: GraderRules = DEFAULT_RULES,
    material: MaterialSearch | None = None,
    scores: Sequence[EngineLine] = (),
    scores_es_before: float | None = None,
    defences: Mapping[str, Sequence[EngineLine]] = MappingProxyType({}),
) -> ThreatVerdict:
    """Grade one question (D-55). `board` is P with the player to move; never mutated. `material`
    is the material search of the null-move position; it is run here when not passed. A caller on
    the event loop runs this call in a thread: confirming a search-only win (D-72) is a material
    search of its own, up to about a second per win. `scores` are the engine's lines of single
    moves outside `lines` (D-45): they can veto a move, and they never take part in the stand-out
    comparison. `scores_es_before` is the player's ES searched as deep as they were (D-48); their
    cost is measured from it, and from `es_before` without it. `defences` are the engine's lines of
    the player's best replies to a `contested` move (rule round 10), by that move.

    Raises ValueError when the player is in check (the null move is illegal, D-18).
    """
    if board.is_check():
        raise ValueError("null move is illegal: the player is in check")
    null_board = null_move_board(board)
    if material is None:
        material = _material_search(null_board, rules)
    wins = {win.move: win for win in material.wins}
    targets = _targets(board, rules)
    paying = _paying(null_board, rules)
    scored = _costs(null_board, es_before if scores_es_before is None else scores_es_before, scores)
    played = {line.pv[0]: (gain, line.pv) for line, _, gain in scored}
    played |= {
        line.pv[0]: (gain, line.pv)
        for line, _, gain in _costs(null_board, es_before, _distinct_first_moves(lines))
    }
    cost = {move: gain for move, (gain, _) in played.items()}
    vetoed = _vetoed(cost, wins, paying, rules)
    wins = {move: win for move, win in wins.items() if move not in vetoed}
    paying = {move: gain for move, gain in paying.items() if move not in vetoed}
    check = _WinCheck(frozenset(), frozenset(), frozenset(), frozenset())
    if rules.confirm_search_wins:
        check = _refuted_wins(
            null_board, es_before, lines, wins, targets, paying, played, defences, rules
        )
        wins = {move: win for move, win in wins.items() if move not in check.refuted}
    graded = _with_scores(
        _grade_lines(null_board, es_before, lines, wins, targets, paying, rules),
        scored,
        vetoed,
        check.held,
    )
    threats = _first_moves(graded, "threat")
    if threats:
        smaller = tuple(dict.fromkeys(line.move for line in graded if line.smaller))
        # G2: only a capped win that is still in the key leaves the key uncertain.
        unconfirmed = (
            tuple(move for move in threats if move in check.capped)
            if rules.confirm_cap_incomplete
            else ()
        )
        complete = material.complete and not unconfirmed
        return ThreatVerdict(
            "threat",
            threats,
            graded,
            complete,
            smaller,
            unconfirmed,
            unscored=_unscored(graded, rules),
            contested=tuple(move for move in threats if move in check.contested),
        )
    near = _first_moves(graded, "near")
    if near:
        return ThreatVerdict("unclear", near, graded, material.complete)
    return ThreatVerdict("none", (), graded, material.complete)


# ---------------------------------------------------------------------------
# Forced losses behind an engine-only key (rule round 9)
# ---------------------------------------------------------------------------


def _lost_material(null_board: chess.Board, pv: Sequence[str]) -> int | None:
    """What the opponent is up at the deepest quiet point of `pv`, a line from `null_board` on;
    None when the line is too short to tell. Every capture counts, as in the rest of the grader
    (D-31)."""
    facts = quiet_best_line_facts(null_board, " ".join(pv), desperado_exclusion=False)
    settled = (facts.material_at(depth) for depth in reversed(LINE_LOSS_DEPTHS))
    return next((material for material in settled if material is not None), None)


def _mated_ply(null_board: chess.Board, reply: EngineLine) -> int | None:
    """The line ply (the threat is ply 0) at which `reply`, a line from the position after the
    threat, ends in the opponent's mate; None when it does not."""
    from_null_board = _engine_mate_ply(reply, null_board)
    # That count starts with the opponent to move. Here the threat and the reply come first.
    return None if from_null_board is None else from_null_board + 2


def with_forced_loss(
    null_board: chess.Board, line: GradedLine, replies: Sequence[EngineLine]
) -> GradedLine | None:
    """`line`, a key line by the engine test alone, with the loss behind it when that loss is
    forced; None when it is not.

    `replies` are the engine's lines of the player's best moves after the threat. The loss is forced
    when every reply within FORCED_LOSS_ES_MARGIN of the best one ends FORCED_LOSS_MIN_MATERIAL
    down or mated. One reply that keeps the material is enough against it, and so is one whose line
    is too short to tell. The line then shows the best reply, and the least the player loses."""
    scored = [
        (es, reply)
        for reply in replies
        if (es := player_es(reply.cp, reply.mate, not null_board.turn)) is not None
    ]
    if not scored:
        return None
    best_es, best = max(scored, key=lambda entry: entry[0])
    losses: list[int] = []
    for es, reply in scored:
        if es < best_es - FORCED_LOSS_ES_MARGIN or _mated_ply(null_board, reply) is not None:
            continue
        lost = _lost_material(null_board, (line.move, *reply.pv))
        if lost is None or lost < FORCED_LOSS_MIN_MATERIAL:
            return None
        losses.append(lost)
    return replace(
        line,
        pv=(line.move, *best.pv),
        material=min(losses) if losses else line.material,
        mate_ply=_mated_ply(null_board, best),
        forced=True,
    )
