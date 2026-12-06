"""Replay a flawed move on the placement-only board stored with the flaw.

`game_flaws.fen` holds `board_fen()` of the position before the flawed move: piece
placement only, without side to move, castling rights or en-passant square. The Flaw
card shows the position after the move (Phase 277 D-01), so the move has to be replayed
from that board. Castling and en passant are legal only with the state the stored FEN
dropped, so it is restored first (D-06): the move was legal in the game, the stored
board just cannot prove it.
"""

import re
from typing import NamedTuple

import chess

# Rooks on their home squares. python-chess keeps a right only where the rook and its
# king really stand on their home squares (`clean_castling_rights`), so granting all
# four never makes castling legal on a board where it is not possible.
_HOME_ROOKS: chess.Bitboard = chess.BB_A1 | chess.BB_H1 | chess.BB_A8 | chess.BB_H8

# A pawn capture onto the rank an en-passant capture lands on (6 for white, 3 for
# black). Group 1 is the target square.
_PAWN_CAPTURE_TO_EP_RANK = re.compile(r"^[a-h]x([a-h][36])")


class ReplayedFlawMove(NamedTuple):
    """A flawed move replayed on its stored board."""

    fen_after: str
    """`board_fen()` after the move (piece placement only, like `game_flaws.fen`)."""
    move_uci: str
    """The move in UCI, e.g. "e1g1" for short castling or "e7e8q" for a promotion."""


def _parse_flaw_san(board: chess.Board, move_san: str) -> chess.Move | None:
    """Parse *move_san* on *board*, retrying a pawn capture as en passant."""
    try:
        return board.parse_san(move_san)
    except ValueError:
        pass
    capture = _PAWN_CAPTURE_TO_EP_RANK.match(move_san)
    if capture is None:
        return None
    # A pawn capture onto an empty square is an en-passant capture: python-chess
    # accepts it once the target is the en-passant square. It does not check that there
    # is a pawn to take (its move generator trusts the square), so that is checked here:
    # an enemy pawn directly behind the target, seen from the capturing side.
    target = chess.parse_square(capture.group(1))
    behind = target - 8 if board.turn == chess.WHITE else target + 8
    if board.piece_at(target) is not None or board.piece_at(behind) != chess.Piece(
        chess.PAWN, not board.turn
    ):
        return None
    board.ep_square = target
    try:
        return board.parse_san(move_san)
    except ValueError:
        return None


def replay_flaw_move(board_fen: str, ply: int, move_san: str | None) -> ReplayedFlawMove | None:
    """Return the board after the flawed move and the move's UCI, or None.

    Args:
        board_fen: `game_flaws.fen`, the placement before the move.
        ply: the flaw's 0-based ply; white moves on even plies.
        move_san: the played move (`game_positions.move_san` at that ply).

    Returns None when there is no SAN or it cannot be played on the board. That is an
    expected fallback (the card then shows the board before the move), not an error.
    """
    if move_san is None:
        return None
    try:
        board = chess.Board(board_fen)
    except ValueError:
        return None
    board.turn = chess.WHITE if ply % 2 == 0 else chess.BLACK
    board.castling_rights = _HOME_ROOKS
    move = _parse_flaw_san(board, move_san)
    if move is None:
        return None
    board.push(move)
    return ReplayedFlawMove(fen_after=board.board_fen(), move_uci=move.uci())
