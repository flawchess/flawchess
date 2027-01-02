"""Which ply the first move of a game gets (Phase 293, D-18).

An even ply is White's move, everywhere: in the stored rows, in the SQL helpers
(`is_opponent_expr`, `mover_color_expr`) and in the flaw walk. So the first move of a game gets
ply 0 when White is to move at its start and ply 1 when Black is. A Black-to-move game of N moves
has the rows 1 to N + 1, no row 0, and `games.ply_count` N + 1 (the last ply, as in every game).

Bug fix (DATA-GAPS #35): plies used to run from 0 whatever the side to move, so both players'
moves were read as the other color's and their mistakes were not found.

Code that walks a PGN numbers its moves from `first_ply`. Code that reads a game's rows by list
index goes through `index_by_ply` first.
"""

from typing import Final

import chess

from app.models.game_position import GamePosition

WHITE_START_PLY: Final[int] = 0
BLACK_START_PLY: Final[int] = 1


def first_ply(start: chess.Board) -> int:
    """The ply of the first move of a game that starts on this board."""
    return WHITE_START_PLY if start.turn == chess.WHITE else BLACK_START_PLY


def first_ply_from_fen(initial_fen: str | None) -> int:
    """`first_ply` from the stored start position (None = the standard start)."""
    return WHITE_START_PLY if initial_fen is None else first_ply(chess.Board(initial_fen))


def index_by_ply(positions: list[GamePosition]) -> list[GamePosition]:
    """The rows with list index == ply, for a list ordered by ply from the game's first ply.

    A Black-to-move game has no row 0. It gets an empty one in front, in memory only: no move,
    no eval, no clock, so every reader treats it like missing data. Other lists, and lists
    already aligned, come back unchanged.
    """
    if not positions or positions[0].ply != BLACK_START_PLY:
        return positions
    return [GamePosition(ply=WHITE_START_PLY), *positions]
