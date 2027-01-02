"""The ply of a game's first move, and the code that walks a PGN by ply (Phase 293, D-18)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import chess
import pytest

from app.models.game_position import GamePosition
from app.services.accuracy_acpl import compute_game_accuracy_acpl
from app.services.blunder_check_feedback import board_before_ply
from app.services.eval_apply import _collect_full_ply_targets, _replay_board_at_ply
from app.services.eval_entry import _collect_target_specs, _snapshot_boards
from app.services.library_service import _best_move_identity_plies, _book_ply_count
from app.services.ply_numbering import first_ply, index_by_ply
from app.services.train_pool import replay_at_ply
from app.services.zobrist import process_game_pgn

# King and pawn endgames: one with Black to move, one with White to move.
_BLACK_FEN = "8/8/4k3/8/4P3/4K3/8/8 b - - 0 40"
_WHITE_FEN = "8/8/4k3/8/4P3/4K3/8/8 w - - 0 40"
_BLACK_PGN = f'[SetUp "1"]\n[FEN "{_BLACK_FEN}"]\n\n40... Ke5 41. Kd3 Kf4 *'
_WHITE_PGN = f'[SetUp "1"]\n[FEN "{_WHITE_FEN}"]\n\n40. Kd4 Kd6 41. e5+ *'
_MOVES = 3


@dataclass
class _Row:
    ply: int
    eval_cp: int | None = None
    eval_mate: int | None = None


def _row_tuples(pgn: str) -> list[tuple[int, int, int | None, int | None]]:
    processed = process_game_pgn(pgn)
    assert processed is not None
    return [(p["ply"], p["full_hash"], None, None) for p in processed["plies"]]


def test_first_ply_follows_the_side_to_move() -> None:
    assert first_ply(chess.Board()) == 0
    assert first_ply(chess.Board(_WHITE_FEN)) == 0
    assert first_ply(chess.Board(_BLACK_FEN)) == 1


@pytest.mark.parametrize(("pgn", "first"), [(_WHITE_PGN, 0), (_BLACK_PGN, 1)])
def test_import_numbers_the_moves_from_the_first_ply(pgn: str, first: int) -> None:
    processed = process_game_pgn(pgn)
    assert processed is not None
    assert [p["ply"] for p in processed["plies"]] == list(range(first, first + _MOVES + 1))
    assert processed["ply_count"] == first + _MOVES, "ply_count is the last ply"


def test_index_by_ply_pads_only_a_black_start() -> None:
    white = [GamePosition(ply=p) for p in (0, 1, 2)]
    assert index_by_ply(white) is white
    assert index_by_ply([]) == []
    padded = index_by_ply([GamePosition(ply=p) for p in (1, 2, 3)])
    assert [p.ply for p in padded] == [0, 1, 2, 3]
    assert padded[0].move_san is None and padded[0].eval_cp is None
    assert index_by_ply(padded) is padded, "padding twice changes nothing"


def test_every_pgn_walk_puts_the_same_board_on_a_ply() -> None:
    board = chess.Board(_BLACK_FEN)
    expected = {1: board.fen()}
    for ply, san in ((2, "Ke5"), (3, "Kd3"), (4, "Kf4")):
        board.push_san(san)
        expected[ply] = board.fen()

    targets = _collect_full_ply_targets(1, _BLACK_PGN, _row_tuples(_BLACK_PGN), True)
    assert {t.ply: t.board.fen() for t in targets} == expected
    assert [t.ply for t in targets if t.is_terminal] == [4]
    replayed = _replay_board_at_ply(_BLACK_PGN, 1)
    assert replayed is not None
    assert {ply: b.fen() for ply, b in replayed.items()} == expected
    snapshots = _snapshot_boards(_BLACK_PGN, {1, 2, 3})
    assert {ply: b.fen() for ply, b in snapshots.items()} == {p: expected[p] for p in (1, 2, 3)}

    for ply in (1, 2, 3, 4):
        replay = replay_at_ply(_BLACK_PGN, ply)
        assert replay is not None and replay.fen == expected[ply]
    assert replay_at_ply(_BLACK_PGN, 0) is None and replay_at_ply(_BLACK_PGN, 5) is None
    before = board_before_ply(_BLACK_PGN, 2)
    assert before is not None and before[0].fen() == expected[2]
    assert before[1] == chess.Move.from_uci("e3d3")
    assert board_before_ply(_BLACK_PGN, 0) is None


def test_rows_from_before_the_repair_keep_their_own_boards() -> None:
    """Between the deploy and the repair a Black-to-move game still has rows from ply 0. Each
    board must stay on its own hash, or the opening cache would learn wrong evals."""
    rows = [(ply - 1, full_hash, cp, mate) for ply, full_hash, cp, mate in _row_tuples(_BLACK_PGN)]
    targets = _collect_full_ply_targets(1, _BLACK_PGN, rows, True)
    hash_of = {ply: full_hash for ply, full_hash, _cp, _mate in rows}
    assert [t.ply for t in targets] == [0, 1, 2, 3]
    for target in targets:
        processed = process_game_pgn(_BLACK_PGN)
        assert processed is not None
        by_hash = {p["full_hash"]: p["ply"] - 1 for p in processed["plies"]}
        assert by_hash[hash_of[target.ply]] == target.ply
    assert targets[0].board.fen() == _BLACK_FEN


def test_an_entry_at_the_start_position_is_no_target() -> None:
    """Nothing stores the eval of the start position, whichever side is to move."""
    for pgn in (_WHITE_PGN, _BLACK_PGN):
        processed = process_game_pgn(pgn)
        assert processed is not None
        assert _collect_target_specs(processed["plies"]) == []


# ─── Custom starts of either color ────────────────────────────────────────────


def test_accuracy_of_a_custom_start_does_not_charge_its_first_move() -> None:
    """White starts five pawns' worth of eval down and plays perfectly."""
    rows = [_Row(ply, eval_cp=-500) for ply in range(6)] + [_Row(6)]
    standard = compute_game_accuracy_acpl(rows)
    custom = compute_game_accuracy_acpl(rows, custom_start=True)
    assert standard is not None and custom is not None
    assert standard.white_acpl is not None and standard.white_acpl > 100
    assert (custom.white_acpl, custom.black_acpl) == (0, 0)
    assert (custom.white_accuracy, custom.black_accuracy) == (100.0, 100.0)


def test_accuracy_lands_on_the_player_who_moved() -> None:
    """Black moves first and throws the game away with the second of their moves."""
    evals = [0, 0, 600, 600]
    rows = [_Row(ply, eval_cp=cp) for ply, cp in enumerate(evals, start=1)] + [_Row(5)]
    result = compute_game_accuracy_acpl(rows, custom_start=True)
    assert result is not None
    assert (result.white_acpl, result.black_acpl) == (0, 300)
    assert result.white_accuracy == 100.0
    assert result.black_accuracy is not None and result.black_accuracy < 60


def test_best_label_replays_from_the_start_position() -> None:
    rows = [
        GamePosition(ply=1, move_san="Ke5", best_move="e6e5"),
        GamePosition(ply=2, move_san="Kd3", best_move="e3f3"),
        GamePosition(ply=3, move_san="Kf4", best_move="e5f4"),
        GamePosition(ply=4),
    ]
    assert _best_move_identity_plies(rows, _BLACK_FEN) == {1, 3}


def test_custom_start_has_no_book_moves() -> None:
    class _Game:
        initial_fen: str | None = None

    game: Any = _Game()
    assert _book_ply_count(game, ["e4", "e5"]) == 2
    game.initial_fen = _BLACK_FEN
    assert _book_ply_count(game, ["e4", "e5"]) == 0
