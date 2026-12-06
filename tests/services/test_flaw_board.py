"""Tests for the flaw-move replay behind the Flaw card's post-move board (Phase 277).

`game_flaws.fen` is placement only, so castling and en passant cannot be played on it
as stored. `replay_flaw_move` restores what the FEN dropped (D-06).
"""

import chess
import pytest

from app.services.flaw_board import ReplayedFlawMove, replay_flaw_move

# After 1. e4 c5: placement only, as game_flaws.fen stores it.
_AFTER_E4_C5 = "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR"


def _placement(full_fen: str) -> str:
    return chess.Board(full_fen).board_fen()


class TestPlainMoves:
    def test_white_move_on_an_even_ply(self) -> None:
        replayed = replay_flaw_move(_AFTER_E4_C5, 2, "Nf3")
        assert replayed == ReplayedFlawMove(
            fen_after="rnbqkbnr/pp1ppppp/8/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R",
            move_uci="g1f3",
        )

    def test_black_move_on_an_odd_ply(self) -> None:
        after_nf3 = "rnbqkbnr/pp1ppppp/8/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R"
        replayed = replay_flaw_move(after_nf3, 3, "Nc6")
        assert replayed is not None
        assert replayed.move_uci == "b8c6"
        assert replayed.fen_after == "r1bqkbnr/pp1ppppp/2n5/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R"

    def test_the_mover_comes_from_the_ply_not_from_the_fen(self) -> None:
        """A stored FEN may say "w" (or nothing): the ply's parity decides."""
        replayed = replay_flaw_move(f"{_AFTER_E4_C5} b KQkq - 0 2", 2, "Nf3")
        assert replayed is not None
        assert replayed.move_uci == "g1f3"

    def test_capture(self) -> None:
        board = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR"
        replayed = replay_flaw_move(board, 2, "exd5")
        assert replayed is not None
        assert replayed.move_uci == "e4d5"
        assert replayed.fen_after == "rnbqkbnr/ppp1pppp/8/3P4/8/8/PPPP1PPP/RNBQKBNR"

    def test_promotion_keeps_the_piece_in_the_uci(self) -> None:
        replayed = replay_flaw_move("8/4P1k1/8/8/8/8/8/4K3", 0, "e8=Q")
        assert replayed is not None
        assert replayed.move_uci == "e7e8q"
        assert replayed.fen_after == "4Q3/6k1/8/8/8/8/8/4K3"


class TestCastling:
    """The placement-only FEN has no castling rights; the replay grants them (D-06)."""

    @pytest.mark.parametrize(
        ("ply", "san", "uci", "fen_after"),
        [
            (0, "O-O", "e1g1", "r3k2r/8/8/8/8/8/8/R4RK1"),
            (0, "O-O-O", "e1c1", "r3k2r/8/8/8/8/8/8/2KR3R"),
            (1, "O-O", "e8g8", "r4rk1/8/8/8/8/8/8/R3K2R"),
            (1, "O-O-O", "e8c8", "2kr3r/8/8/8/8/8/8/R3K2R"),
        ],
    )
    def test_castling_replays(self, ply: int, san: str, uci: str, fen_after: str) -> None:
        replayed = replay_flaw_move("r3k2r/8/8/8/8/8/8/R3K2R", ply, san)
        assert replayed == ReplayedFlawMove(fen_after=fen_after, move_uci=uci)

    def test_no_castling_when_the_king_is_not_at_home(self) -> None:
        """Granting the rights never makes castling legal where it cannot be."""
        assert replay_flaw_move("r3k2r/8/8/8/8/8/8/R4K1R", 0, "O-O") is None


class TestEnPassant:
    """The placement-only FEN has no en-passant square; the replay retries with it."""

    def test_white_captures_en_passant(self) -> None:
        replayed = replay_flaw_move("4k3/8/8/3pP3/8/8/8/4K3", 0, "exd6")
        assert replayed == ReplayedFlawMove(fen_after="4k3/8/3P4/8/8/8/8/4K3", move_uci="e5d6")

    def test_black_captures_en_passant(self) -> None:
        replayed = replay_flaw_move("4k3/8/8/8/3pP3/8/8/4K3", 1, "dxe3")
        assert replayed == ReplayedFlawMove(fen_after="4k3/8/8/8/8/4p3/8/4K3", move_uci="d4e3")

    def test_a_capture_with_no_pawn_to_take_stays_illegal(self) -> None:
        assert replay_flaw_move("4k3/8/8/4P3/8/8/8/4K3", 0, "exd6") is None


class TestNoReplay:
    def test_no_san(self) -> None:
        assert replay_flaw_move(_AFTER_E4_C5, 2, None) is None

    def test_illegal_san(self) -> None:
        assert replay_flaw_move(_AFTER_E4_C5, 2, "Qh7") is None

    def test_malformed_san(self) -> None:
        assert replay_flaw_move(_AFTER_E4_C5, 2, "not a move") is None

    @pytest.mark.parametrize("fen", ["", "not a fen", "8/8/8"])
    def test_unusable_board(self, fen: str) -> None:
        assert replay_flaw_move(fen, 2, "Nf3") is None


def test_real_game_agrees_with_a_full_replay() -> None:
    """Every move of a game with castling and en passant replays from placement alone."""
    sans = (
        "e4 e6 e5 d5 exd6 Bxd6 Nf3 Nf6 Bc4 O-O O-O Nc6 d4 b5 Bxb5 Bb7 Nc3 a5 a4 Qe7 "
        "Bg5 h6 Bh4 g5 Bg3 Bxg3 hxg3 Rad8"
    ).split()
    board = chess.Board()
    for ply, san in enumerate(sans):
        before = board.board_fen()
        move = board.push_san(san)
        replayed = replay_flaw_move(before, ply, san)
        assert replayed is not None, f"ply {ply} ({san}) did not replay"
        assert replayed.move_uci == move.uci()
        assert replayed.fen_after == _placement(board.fen())
