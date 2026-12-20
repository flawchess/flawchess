"""threat_material.py - the material test of the Threat Check grader (Phase 273 D-55).

A small alpha-beta search on material alone, no engine. The question it answers, for the position
after the player passed (the opponent to move) and for every legal opponent move X: can the opponent
force a net material win, or mate, within X plus THREAT_LINE_DEPTH more plies, whatever the defender
plays? Captures still pending at the end are played out (a capture quiescence), and a side in check
gets up to MATERIAL_SEARCH_CHECK_EXTENSIONS extra plies, so a win is never read in the middle of an
exchange.

Why material alone (D-54): expected score is measured against the player's own best move, so it
cannot tell "takes what I have" from "stops what I was about to take". A forced material win is a
fact about the opponent's move and nothing else. The price is the reverse blind spot: the defender
here keeps material by any legal move, also by one an engine would call a blunder, so a few real
threats are not found (the owner's spot-check, positions 1, 2 and 7). The engine test in
`threat_grader.py` is the second path for what lies past this horizon.

Pure and synchronous: no I/O, no engine. It takes about 0.7 s for a median position and is capped by
MATERIAL_SEARCH_NODE_CAP; callers on the event loop run it in a thread (`threat_search.py`).

`capture_gain` is a separate, search-free helper: the static exchange on one square, which the
grader's parry test reads before and after an opponent move (D-65).

When a position holds several material wins, each one is profiled for the grader's delay test
(D-67): what it forces at every shallower depth, and which pieces its line takes at which ply. See
`ForcedWin.gains` and `ForcedWin.captures`.

Move order (Phase 282 D-10, G1). Several lines can force the same material, and the search returns
the first one it finds, which the grader then reads (delay, trade and parry tests, the deeper
confirmation). So the order moves are tried in is part of the rules. It is a total order that
needs nothing from the move generator and is the same with colours swapped (`_Search._order_key`):
captures by victim and capturer, then promotions, then the to-square, the from-square (the highest
first, squares counted from the back rank of the player who moves first in the search) and the
promotion piece. A port with another move generator (SEED-261204-eji) gets the same lines, and a
position and its mirror image get mirrored lines, node for node. Of four such orders this one
searched the fewest nodes on a quarter of the recorded positions (22.2 M against 23.7 M for the
move generator's order, and 6 positions at the node cap against 8; measured 2026-12-11).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final, Literal

import chess

from app.services.threat_check_rules import (
    MATERIAL_SEARCH_CHECK_EXTENSIONS,
    MATERIAL_SEARCH_NODE_CAP,
    MATERIAL_SEARCH_QUIESCENCE_PLIES,
    THREAT_LINE_DEPTH,
    THREAT_MIN_MATERIAL,
)

# Pawn units, the facepalm scale (1 / 3 / 3 / 5 / 9).
_PIECE_VALUE: Final[dict[chess.PieceType, int]] = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}
# A mate scores _MATE minus the ply it happens at, so a shorter mate is preferred and any score at
# or above _MATE_FLOOR is a mate (no material swing comes near it).
_MATE: Final[int] = 1000
_MATE_FLOOR: Final[int] = _MATE - 200
_INFINITY: Final[int] = _MATE + 1
# Move-ordering bonus that puts every capture ahead of every quiet move.
_CAPTURE_ORDER_BONUS: Final[int] = 100
_VICTIM_ORDER_WEIGHT: Final[int] = 10
# Longest line the search can reach (depth, check extensions, quiescence), with room to spare.
_MAX_PLY: Final[int] = 64
# Static exchange: the king recaptures last, so it is priced above every other piece.
_EXCHANGE_KING_VALUE: Final[int] = 100
_EXCHANGE_VALUE: Final[dict[chess.PieceType, int]] = {
    **_PIECE_VALUE,
    chess.KING: _EXCHANGE_KING_VALUE,
}
# G1 (Phase 282 D-10): the ordering score of a move sits above its tie-break, which is the
# from-square, the to-square (64 each) and the promotion piece (below 8).
_SQUARES: Final[int] = 64
_PROMOTION_SPAN: Final[int] = 8
_ORDER_TIE_SPAN: Final[int] = _SQUARES * _SQUARES * _PROMOTION_SPAN
# XOR that mirrors a square top to bottom (a1 <-> a8).
_RANK_FLIP: Final[int] = 56
# What `forces_win` answers: a win, none, or no answer because the node cap ended the search.
ForcedOutcome = Literal["wins", "holds", "capped"]
# D-67: a win is profiled only when the position holds another material win to compare it with.
_MIN_WINS_TO_COMPARE: Final[int] = 2
# The recursive call `_search_moves` makes for a child node: (alpha, beta, ply) -> value.
_Child = Callable[[int, int, int], int]


@dataclass(frozen=True, slots=True)
class ForcedWin:
    """One opponent move that forces a material win or a mate."""

    move: str
    # Net material the opponent wins against the defence that keeps the most (0 for a mate).
    material: int
    # Line ply after which the player is mated (the threat move = ply 0); None without a mate.
    mate_ply: int | None
    # The threat move and the search's own line: the defence that keeps the most material.
    pv: tuple[str, ...]
    # D-67 profile, empty when the win was not profiled (a mate, the only material win of the
    # position, or the profile's node cap). gains[n] is the material the move forces within n more
    # plies, captures played out, so the last entry is `material`.
    gains: tuple[int, ...] = ()
    # D-67 profile: the defender's pieces the line takes, each as (its square in the searched
    # position, the line ply of the capture; the threat move = ply 0). Read off the shallowest line
    # that forces the full `material`.
    captures: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class MaterialSearch:
    wins: tuple[ForcedWin, ...]
    # False when the node cap ended the search early; `wins` then holds what was found so far.
    complete: bool
    nodes: int


def win_json(win: ForcedWin) -> dict[str, Any]:
    """A forced win as JSON, for the recordings and the grader fixture (`win_from_json` reads it)."""
    return {
        "move": win.move,
        "material": win.material,
        "mate_ply": win.mate_ply,
        "pv": list(win.pv),
        "gains": list(win.gains),
        "captures": [[square, ply] for square, ply in win.captures],
    }


def win_from_json(entry: dict[str, Any]) -> ForcedWin:
    return ForcedWin(
        move=entry["move"],
        material=entry["material"],
        mate_ply=entry["mate_ply"],
        pv=tuple(entry["pv"]),
        gains=tuple(entry.get("gains", ())),
        captures=tuple((square, ply) for square, ply in entry.get("captures", ())),
    )


class _NodeCapReached(Exception):
    pass


def square_flip(side: chess.Color) -> int:
    """XOR that turns a square into the same square counted from `side`'s own back rank: nothing
    for White, a top-to-bottom mirror for Black. A position and its colour-swapped mirror image
    then give the same numbers."""
    return 0 if side == chess.WHITE else _RANK_FLIP


def move_tie_key(move: chess.Move, flip: int) -> int:
    """G1: the canonical tie-break of a move, below `_ORDER_TIE_SPAN`; the lowest goes first. The
    to-square, then the from-square, each the highest first and counted from one side
    (`square_flip`), then the promotion piece."""
    last = _SQUARES - 1
    squares = (last - (move.to_square ^ flip)) * _SQUARES + (last - (move.from_square ^ flip))
    return squares * _PROMOTION_SPAN + (move.promotion or 0)


class _Search:
    def __init__(self, board: chess.Board, node_cap: int, symmetric_order: bool = True) -> None:
        self.board = board
        self.attacker = board.turn
        # G1: None keeps ties in the move generator's order (the rules before Phase 282).
        self.flip = square_flip(board.turn) if symmetric_order else None
        self.node_cap = node_cap
        self.nodes = 0
        self.base = self._material()
        # Triangular principal variation: pv[ply] is the best line found from that ply on.
        self.pv: list[list[chess.Move]] = [[] for _ in range(_MAX_PLY + 1)]

    def _material(self) -> int:
        board = self.board
        mine = board.occupied_co[self.attacker]
        theirs = board.occupied_co[not self.attacker]
        total = 0
        for mask, value in (
            (board.pawns, _PIECE_VALUE[chess.PAWN]),
            (board.knights, _PIECE_VALUE[chess.KNIGHT]),
            (board.bishops, _PIECE_VALUE[chess.BISHOP]),
            (board.rooks, _PIECE_VALUE[chess.ROOK]),
            (board.queens, _PIECE_VALUE[chess.QUEEN]),
        ):
            total += value * ((mask & mine).bit_count() - (mask & theirs).bit_count())
        return total

    def _evaluate(self) -> int:
        """Material the attacker gained since the root, from the side to move's view."""
        gain = self._material() - self.base
        return gain if self.board.turn == self.attacker else -gain

    def _order_key(self, move: chess.Move) -> int:
        board = self.board
        score = 0
        victim = board.piece_type_at(move.to_square)
        if victim is not None:
            mover = board.piece_type_at(move.from_square) or chess.PAWN
            score += (
                _VICTIM_ORDER_WEIGHT * _PIECE_VALUE[victim]
                - _PIECE_VALUE[mover]
                + _CAPTURE_ORDER_BONUS
            )
        elif board.is_en_passant(move):
            score += _VICTIM_ORDER_WEIGHT + _CAPTURE_ORDER_BONUS - _PIECE_VALUE[chess.PAWN]
        if move.promotion:
            score += _VICTIM_ORDER_WEIGHT * _PIECE_VALUE[move.promotion]
        if self.flip is None:
            return -score
        return -score * _ORDER_TIE_SPAN + move_tie_key(move, self.flip)

    def ordered(self, moves: list[chess.Move]) -> list[chess.Move]:
        return sorted(moves, key=self._order_key)

    def _count_node(self) -> None:
        self.nodes += 1
        if self.nodes > self.node_cap:
            raise _NodeCapReached

    def _noisy_moves(self) -> list[chess.Move]:
        board = self.board
        moves = list(board.generate_legal_captures())
        moves += [
            move
            for move in board.generate_legal_moves(board.pawns, chess.BB_BACKRANKS)
            if move.promotion == chess.QUEEN and not board.is_capture(move)
        ]
        return moves

    def _search_moves(
        self, moves: list[chess.Move], best: int, alpha: int, beta: int, ply: int, child: _Child
    ) -> int:
        board = self.board
        for move in self.ordered(moves):
            board.push(move)
            try:
                value = -child(-beta, -alpha, ply + 1)
            finally:
                board.pop()
            if value <= best:
                continue
            best = value
            if value > alpha:
                alpha = value
                self.pv[ply] = [move, *self.pv[ply + 1]]
                if alpha >= beta:
                    break
        return best

    def quiescence(self, alpha: int, beta: int, ply: int, plies_left: int) -> int:
        self._count_node()
        self.pv[ply] = []
        board = self.board
        if board.is_check():
            moves = list(board.legal_moves)
            if not moves:
                return -(_MATE - ply)
            if plies_left <= 0 or ply >= _MAX_PLY:
                return self._evaluate()
            best = -_INFINITY
        else:
            best = self._evaluate()
            if best >= beta or plies_left <= 0 or ply >= _MAX_PLY:
                return best
            alpha = max(alpha, best)
            moves = self._noisy_moves()

        def child(child_alpha: int, child_beta: int, child_ply: int) -> int:
            return self.quiescence(child_alpha, child_beta, child_ply, plies_left - 1)

        return self._search_moves(moves, best, alpha, beta, ply, child)

    def negamax(self, depth: int, alpha: int, beta: int, ply: int, extensions: int) -> int:
        board = self.board
        in_check = board.is_check()
        if in_check and extensions > 0:
            depth += 1
            extensions -= 1
        if depth <= 0:
            return self.quiescence(alpha, beta, ply, MATERIAL_SEARCH_QUIESCENCE_PLIES)
        self._count_node()
        self.pv[ply] = []
        moves = list(board.legal_moves)
        if not moves:
            return -(_MATE - ply) if in_check else 0

        def child(child_alpha: int, child_beta: int, child_ply: int) -> int:
            return self.negamax(depth - 1, child_alpha, child_beta, child_ply, extensions)

        return self._search_moves(moves, -_INFINITY, alpha, beta, ply, child)

    def forced_win(self, move: chess.Move, depth: int, min_material: int) -> ForcedWin | None:
        """The forced win of one root move, or None. A null window first (is there a win at all?),
        then the full window for the value and the line."""
        board = self.board
        board.push(move)
        try:
            gain = -self.negamax(
                depth, -min_material, -min_material + 1, 1, MATERIAL_SEARCH_CHECK_EXTENSIONS
            )
            if gain < min_material:
                return None
            gain = -self.negamax(
                depth, -_INFINITY, -min_material + 1, 1, MATERIAL_SEARCH_CHECK_EXTENSIONS
            )
            line = (move, *self.pv[1])
        finally:
            board.pop()
        mate_ply = _MATE - gain - 1 if gain >= _MATE_FLOOR else None
        return ForcedWin(
            move=move.uci(),
            material=0 if mate_ply is not None else gain,
            mate_ply=mate_ply,
            pv=tuple(m.uci() for m in line),
        )


def _free_to_capture(
    board: chess.Board, color: chess.Color, attackers: chess.Bitboard, square: chess.Square
) -> chess.Bitboard:
    """The `attackers` of `color` that a pin does not keep from capturing on `square`: a piece
    pinned to its own king may only move along the pin line. Read off `board` as it stands."""
    target = chess.BB_SQUARES[square]
    free = attackers
    for attacker in chess.scan_forward(attackers):
        # `pin_mask` is the whole board for a piece that is not pinned.
        if not board.pin_mask(color, attacker) & target:
            free &= ~chess.BB_SQUARES[attacker]
    return free


def capture_gain(
    board: chess.Board, square: chess.Square, side: chess.Color, *, pins: bool = False
) -> int:
    """What `side` nets by capturing the enemy piece on `square`: a static exchange on that one
    square, the cheapest attacker first, each side stopping when going on would cost it. 0 when
    the capture does not pay or `square` holds no enemy piece.

    Of two attackers of the same value the one nearer to `side`'s own back rank goes first (G1,
    Phase 282 D-10): which of them goes first decides what stands behind it, and the plain square
    order gave a position and its mirror image different exchanges.

    A count of attackers and defenders, not a search: whose turn it is, pins, checks and
    promotions are ignored. That is what the parry test of the grader needs (D-65): "is this
    piece still there to be taken", whatever else the opponent's move did.

    `pins` (rule round 7, `GraderRules.exchange_pins`): a piece pinned to its own king takes part
    only when the capture keeps it on the pin line. For the count that prices a capture as a
    threat (`capture_move_gain`), where "can this piece take back at all" is the question. The
    pins are those of `board` as it stands: one that the exchange itself opens or closes is not
    seen.
    """
    victim = board.piece_type_at(square)
    if victim is None or board.color_at(square) == side:
        return 0
    occupied = board.occupied
    captured = _PIECE_VALUE[victim]
    # gains[i] is what the i-th capture of the exchange takes off the board.
    gains: list[int] = []
    turn = side
    flip = square_flip(side)
    while True:
        # Removing a capturer from `occupied` opens the line for the piece behind it.
        attackers = board.attackers_mask(turn, square, occupied) & occupied
        if pins:
            attackers = _free_to_capture(board, turn, attackers, square)
        if not attackers:
            break
        attacker = min(
            chess.scan_forward(attackers),
            key=lambda sq: (_EXCHANGE_VALUE[board.piece_type_at(sq) or chess.PAWN], sq ^ flip),
        )
        gains.append(captured)
        captured = _EXCHANGE_VALUE[board.piece_type_at(attacker) or chess.PAWN]
        occupied &= ~chess.BB_SQUARES[attacker]
        turn = not turn
    net = 0
    for gain in reversed(gains):
        net = max(0, gain - net)
    return net


def capture_move_gain(board: chess.Board, move: chess.Move, *, pins: bool = True) -> int:
    """What the side to move nets on the square by `move`, a capture made with this piece: the piece
    it takes, minus what the other side nets by taking back there (`capture_gain` for the rest of
    the exchange). 0 when it does not pay, for a move that takes nothing, and for en passant and a
    capture that promotes (the search judges those: the count would price the new queen, not the
    pawn that was risked).

    D-70: the size of a paying capture. `capture_gain` starts with the cheapest attacker; this one
    asks about one move, so a knight and a bishop that can both take the same pawn each get their
    own answer, and a queen that takes a defended pawn gets none.

    Bug fix (rule round 7, the owner's Disagree report on prod window 1217): the exchange after
    the capture counted pieces that are pinned to their king. Bxe5 dxe5 was priced at a pawn
    because the knight on d7 "took back" on e5, although a bishop pinned it to the king: a plain
    trade was shown as the threat. `pins` leaves such a piece out, on both sides, so a capture of
    a piece that only a pinned piece guards pays too. False is the count as it was.
    """
    victim = board.piece_type_at(move.to_square)
    # The king: on the board after a pass the passing side can stand in check (the overlay asks
    # there, D-69), and "taking" the king is no capture.
    if victim is None or victim == chess.KING or move.promotion is not None:
        return 0
    after = board.copy(stack=False)
    after.push(move)
    taken_back = capture_gain(after, move.to_square, after.turn, pins=pins)
    return max(0, _PIECE_VALUE[victim] - taken_back)


def line_captures(root: chess.Board, pv: Sequence[str]) -> tuple[tuple[str, int], ...]:
    """The defender's pieces the attacker (the side to move in `root`) takes along `pv`, each by
    the square it stood on in `root` and the line ply of the capture. A piece is followed as it
    moves, so a knight that steps aside and is taken there is still the same knight. A rook is not
    followed through castling."""
    board = root.copy(stack=False)
    attacker = board.turn
    origin = {square: square for square in chess.scan_forward(board.occupied)}
    taken: list[tuple[str, int]] = []
    for ply, uci in enumerate(pv):
        move = chess.Move.from_uci(uci)
        target = move.to_square
        if board.is_en_passant(move):
            target = chess.square(
                chess.square_file(move.to_square), chess.square_rank(move.from_square)
            )
        if board.is_capture(move):
            start = origin.pop(target, None)
            if board.turn == attacker and start is not None:
                taken.append((chess.square_name(start), ply))
        if move.from_square in origin:
            origin[move.to_square] = origin.pop(move.from_square)
        board.push(move)
    return tuple(taken)


def _profile(search: _Search, win: ForcedWin, depth: int, min_material: int) -> ForcedWin:
    """`win` with its D-67 profile: the same root move searched at every shallower depth."""
    move = chess.Move.from_uci(win.move)
    gains: list[int] = []
    line = win.pv
    full_win_seen = False
    for plies in range(depth):
        shallow = search.forced_win(move, plies, min_material)
        if shallow is None:
            gains.append(0)
            continue
        # A mate at a shallower depth cannot belong to a material win; read as the full win.
        gain = win.material if shallow.mate_ply is not None else shallow.material
        gains.append(gain)
        if not full_win_seen and gain >= win.material:
            full_win_seen = True
            line = shallow.pv
    gains.append(win.material)
    return replace(win, gains=tuple(gains), captures=line_captures(search.board, line))


def _profiled(
    board: chess.Board,
    wins: list[ForcedWin],
    depth: int,
    min_material: int,
    node_cap: int,
    symmetric_order: bool,
) -> list[ForcedWin]:
    """The wins with the material ones profiled (D-67), when there are at least two of them: the
    delay test compares material wins with each other. The profile has a node budget of its own;
    when it runs out, the wins not reached stay unprofiled (the grader then keeps them)."""
    material = [win for win in wins if win.mate_ply is None]
    if len(material) < _MIN_WINS_TO_COMPARE:
        return wins
    search = _Search(board, node_cap, symmetric_order)
    profiles: dict[str, ForcedWin] = {}
    try:
        for win in material:
            profiles[win.move] = _profile(search, win, depth, min_material)
    except _NodeCapReached:
        pass
    return [profiles.get(win.move, win) for win in wins]


def forces_win(
    board: chess.Board,
    *,
    depth: int = THREAT_LINE_DEPTH,
    min_material: int = THREAT_MIN_MATERIAL,
    node_cap: int = MATERIAL_SEARCH_NODE_CAP,
    symmetric_order: bool = True,
) -> ForcedOutcome:
    """Whether the side to move in `board` has any move that forces `min_material` or a mate
    within the move plus `depth` plies: `forced_wins` stopped at the first win, without the line
    and the profiles. "capped" when the node cap ends the search first: no answer, and the caller
    says what that means (G2, Phase 282 D-10; it used to read as "no win"). The board is not
    mutated."""
    search = _Search(board.copy(stack=False), node_cap, symmetric_order)
    try:
        wins = any(
            search.forced_win(move, depth, min_material) is not None
            for move in search.ordered(list(search.board.legal_moves))
        )
    except _NodeCapReached:
        return "capped"
    return "wins" if wins else "holds"


def forced_wins(
    null_board: chess.Board,
    *,
    depth: int = THREAT_LINE_DEPTH,
    min_material: int = THREAT_MIN_MATERIAL,
    node_cap: int = MATERIAL_SEARCH_NODE_CAP,
    symmetric_order: bool = True,
) -> MaterialSearch:
    """Every opponent move in `null_board` (the opponent to move) that forces a material win of at
    least `min_material` or a mate within the move plus `depth` plies. The board is not mutated.
    `nodes` counts the search for the wins, not their profiles (D-67). `symmetric_order` False is
    a calibration variant: ties in the move generator's order, as before Phase 282 (G1)."""
    board = null_board.copy(stack=False)
    search = _Search(board, node_cap, symmetric_order)
    wins: list[ForcedWin] = []
    complete = True
    try:
        for move in search.ordered(list(board.legal_moves)):
            win = search.forced_win(move, depth, min_material)
            if win is not None:
                wins.append(win)
    except _NodeCapReached:
        complete = False
    if complete:
        wins = _profiled(board, wins, depth, min_material, node_cap, symmetric_order)
    return MaterialSearch(wins=tuple(wins), complete=complete, nodes=search.nodes)


def forced_wins_or_shallower(
    null_board: chess.Board,
    *,
    depth: int = THREAT_LINE_DEPTH,
    node_cap: int = MATERIAL_SEARCH_NODE_CAP,
) -> MaterialSearch:
    """`forced_wins`, or when the node cap ends it, the deepest shallower search that finishes: the
    analysis board's search (Phase 282 D-49). The result keeps `complete` False then, since a win
    that needs the full depth can be missing. The drill asks no question on a capped search, so it
    has no use for this.

    Bug fix: the board used to draw what the capped search had found so far. In game 1460100 after
    13. Nc3 the cap came before the search reached Bb2, which wins the trapped queen. The waiting
    moves searched first (h4, g4, b4: the queen is still trapped a move later) were drawn as the
    threats, and the delay test (D-67) could not drop them, since a capped search profiles no win.
    Every root move searched to the same depth keeps the comparison between them fair. Each ply
    less costs a fraction of the one above (there 4,020 nodes instead of 804,183)."""
    full = forced_wins(null_board, depth=depth, node_cap=node_cap)
    if full.complete:
        return full
    for shallower in range(depth - 1, -1, -1):
        found = forced_wins(null_board, depth=shallower, node_cap=node_cap)
        if found.complete:
            return replace(found, complete=False)
    return MaterialSearch(wins=(), complete=False, nodes=full.nodes)
