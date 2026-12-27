"""Packed storage format of `game_flaws.allowed_pv_lines` / `missed_pv_lines` (Phase 290).

A line is a list of `PvNode` dicts in Python and a flat `smallint[]` in the database, three
values per node:

    best     best move's eval
    second   second-best move's eval
    move     second-best move

An eval is white-perspective centipawns as they are, or a mate as +/-(20000 + N), and NULL for no
value. "Mate 0" is stored as +20000. A move is `from * 512 + to * 8 + promotion` (python-chess square
numbers and piece types, 0 = no promotion), and NULL for no second move (`su == ""`).

SQL NULL in the column means "not computed yet", `{}` means "no line" (both as before, when the
second one was `[]`).

The SQL twins of `pack_pv_lines` / `unpack_pv_lines` live in the Phase 290 migration, and the SQL
decoding of node 0 in `app/services/train_pool.py`. A change of the format needs all three.
"""

from collections.abc import Sequence
from typing import Final, TypedDict

import chess

# Offset of a stored mate. Centipawns are clamped to 10,000 and mates to 200 by the engine wrapper
# (`EVAL_CP_MAX_ABS`, `EVAL_MATE_MAX_ABS`), so the two ranges cannot meet.
PACKED_MATE_BASE: Final[int] = 20000
# Largest mate distance that still fits into a smallint.
PACKED_MATE_MAX: Final[int] = 32767 - PACKED_MATE_BASE
# smallint values per node: best, second, move.
PACKED_NODE_WIDTH: Final[int] = 3

_MOVE_FROM_FACTOR: Final[int] = 512
_MOVE_TO_FACTOR: Final[int] = 8


class PvNode(TypedDict):
    """Per-node shape of allowed_pv_lines / missed_pv_lines.

    All cp values are white-perspective (matching game_positions.eval_cp).
    The gate converts to side-to-move perspective at read time.

    Keys:
        b:  best_cp -- centipawn eval of the best move, or None if the best
            move is a forced mate.
        bm: best_mate -- mate-in-N for the best move (positive = white is
            mating, negative = black is mating), or None if not a mate.
        s:  second_cp -- centipawn eval of the second-best move, or None if
            there is no legal second move or the second-best is a forced mate.
        sm: second_mate -- mate-in-N for the second-best move (same sign
            convention as bm), or None.
        su: second-best move in UCI notation (e.g. "e2e4"), or empty string
            if there is no legal second move.
    """

    b: int | None
    bm: int | None
    s: int | None
    sm: int | None
    su: str


def _build_uci_codes() -> dict[str, int]:
    """Every UCI string the format can hold (any from/to square, with or without promotion)."""
    promotions = {"": 0} | {
        chess.piece_symbol(p): p for p in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
    }
    return {
        f"{from_name}{to_name}{symbol}": from_sq * _MOVE_FROM_FACTOR
        + to_sq * _MOVE_TO_FACTOR
        + code
        for from_sq, from_name in enumerate(chess.SQUARE_NAMES)
        for to_sq, to_name in enumerate(chess.SQUARE_NAMES)
        for symbol, code in promotions.items()
    }


_CODE_BY_UCI: Final[dict[str, int]] = _build_uci_codes()
_UCI_BY_CODE: Final[dict[int, str]] = {code: uci for uci, code in _CODE_BY_UCI.items()}


def _pack_score(cp: int | None, mate: int | None) -> int | None:
    if mate is not None:
        if cp is not None:
            raise ValueError("pv line node has both a centipawn and a mate score")
        if not isinstance(mate, int) or abs(mate) > PACKED_MATE_MAX:
            raise ValueError("pv line mate score does not fit the packed format")
        return mate - PACKED_MATE_BASE if mate < 0 else mate + PACKED_MATE_BASE
    if cp is None:
        return None
    if not isinstance(cp, int) or abs(cp) >= PACKED_MATE_BASE:
        # A larger value would silently read back as a mate.
        raise ValueError("pv line centipawn score does not fit the packed format")
    return cp


def _pack_move(uci: str) -> int | None:
    if uci == "":
        return None
    code = _CODE_BY_UCI.get(uci)
    if code is None:
        raise ValueError("pv line second move is not a UCI move")
    return code


def pack_pv_lines(nodes: Sequence[PvNode]) -> list[int | None]:
    """The stored `smallint[]` value of a line. Raises ValueError for a value that cannot be stored."""
    packed: list[int | None] = []
    for node in nodes:
        packed.append(_pack_score(node["b"], node["bm"]))
        packed.append(_pack_score(node["s"], node["sm"]))
        packed.append(_pack_move(node["su"]))
    return packed


def _unpack_score(value: int | None) -> tuple[int | None, int | None]:
    """(centipawns, mate) of a stored score."""
    if value is None:
        return None, None
    if value >= PACKED_MATE_BASE:
        return None, value - PACKED_MATE_BASE
    if value <= -PACKED_MATE_BASE:
        return None, value + PACKED_MATE_BASE
    return value, None


def unpack_pv_lines(packed: Sequence[int | None]) -> list[PvNode]:
    """The nodes of a stored line (inverse of `pack_pv_lines`)."""
    if len(packed) % PACKED_NODE_WIDTH != 0:
        raise ValueError("packed pv line length is not a multiple of the node width")
    nodes: list[PvNode] = []
    for i in range(0, len(packed), PACKED_NODE_WIDTH):
        best_cp, best_mate = _unpack_score(packed[i])
        second_cp, second_mate = _unpack_score(packed[i + 1])
        move = packed[i + 2]
        nodes.append(
            PvNode(
                b=best_cp,
                bm=best_mate,
                s=second_cp,
                sm=second_mate,
                su="" if move is None else _UCI_BY_CODE[move],
            )
        )
    return nodes
