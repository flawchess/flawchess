"""D-93, D-97: which positions get the critical question (`sparring_live`)."""

from __future__ import annotations

import pytest

from app.models.sparring import SparringGame
from app.services import sparring_live
from app.services.sparring_grading import PositionGrade, TopMove

# The bot's knight has just taken on c3. The queen can take on b7, and the pawn can take back.
_KNIGHT_TOOK_C3 = (
    "e2e4 d7d5 e4d5 d8d5 b1c3 d5a5 d2d4 g8f6 g1f3 c8g4 h2h3 g4h5 g2g4 h5g6 f3e5 f6e4 d1f3 e4c3"
)
# The bot's pawn has just taken on d3. The knight on e4 can take on g3 with check.
_PAWN_TOOK_D3 = (
    "c2c4 e7e5 b1c3 g8f6 g2g3 f8b4 f1g2 b8c6 d1b3 e8g8 g2c6 b4c3 b3c3 d7c6 g1f3 f8e8 d2d4 e5d4 f3d4 "
    "f6e4 c3d3 c6c5 d4b5 d8d3 e2d3"
)
# The first game two moves earlier: the bot has just moved its knight to e4, taking nothing.
_NO_CAPTURE_BEFORE = (
    "e2e4 d7d5 e4d5 d8d5 b1c3 d5a5 d2d4 g8f6 g1f3 c8g4 h2h3 g4h5 g2g4 h5g6 f3e5 f6e4"
)


@pytest.mark.parametrize(
    ("moves", "best", "asked"),
    [
        pytest.param(_KNIGHT_TOOK_C3, "b2c3", False, id="takes back"),
        pytest.param(_KNIGHT_TOOK_C3, "f3b7", True, id="takes elsewhere"),
        pytest.param(_PAWN_TOOK_D3, "e4g3", True, id="takes elsewhere with check"),
        pytest.param(_KNIGHT_TOOK_C3, "e1d2", True, id="no capture after a capture"),
        pytest.param(_NO_CAPTURE_BEFORE, "c3e4", True, id="a capture after no capture"),
    ],
)
def test_only_taking_back_is_too_obvious_to_ask(moves: str, best: str, asked: bool) -> None:
    board = sparring_live.board_at(moves.split())
    second = next(move.uci() for move in board.legal_moves if move.uci() != best)
    position = PositionGrade(0.8, 200, None, (TopMove(best, 0.8), TopMove(second, 0.5)))
    game = SparringGame(check_critical=True)
    assert sparring_live._asks_critical(game, board, position) is asked


@pytest.mark.parametrize(
    ("second_es", "asked"),
    [
        pytest.param(0.4, True, id="one critical move"),
        pytest.param(0.4323, False, id="the second is an inaccuracy, near the critical bar"),
        pytest.param(0.46, False, id="the second is an inaccuracy, near the good bar"),
        pytest.param(0.5, True, id="several good moves"),
    ],
)
def test_no_question_when_the_second_move_is_an_inaccuracy(
    monkeypatch: pytest.MonkeyPatch, second_es: float, asked: bool
) -> None:
    """D-97: the 0.4323 is the owner's game, Nc3 at 0.5239 and Ke2 graded as "several were good"."""
    monkeypatch.setattr(sparring_live, "CRITICAL_DECOY_SHARE", 1.0)
    board = sparring_live.board_at(_NO_CAPTURE_BEFORE.split())
    position = PositionGrade(
        0.5239, 26, None, (TopMove("c3e4", 0.5239), TopMove("f3g5", second_es))
    )
    game = SparringGame(check_critical=True)
    assert sparring_live._asks_critical(game, board, position) is asked
