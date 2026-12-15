"""The analysis board's threat arrows (Phase 273 D-68, SEED-261208-r4k): the drill's grader on any
position, cached per position. The engine is a stub with flat scores, so
only the material test (D-55 step 2) decides; no Stockfish runs."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import chess
import pytest

from app.services import threat_overlay
from app.services.engine import PvLine
from app.services.threat_grader import ThreatVerdict
from app.services.threat_overlay import PositionThreats

# White to move; Black's rook on d8 hits the undefended knight on d4 (h3 gives White's king air, so
# Rd1+ is no mate). If White passes, Rxd4 wins a knight.
HANGING_KNIGHT = "3r2k1/5ppp/8/8/3N4/7P/5PP1/6K1 w - - 0 1"
# Same, but the decided band of the drill (D-56) would skip it: White is a queen down on top.
HANGING_KNIGHT_LOST = "3rq1k1/5ppp/8/8/3N4/7P/5PP1/6K1 w - - 0 1"
# White is in check: the pass is illegal. Nothing of White's can be taken.
IN_CHECK = "4r1k1/5ppp/8/8/8/7P/5PP1/4K3 w - - 0 1"
# Overlay review 7 (game 3257948, ply 34): the knight on g6 checks and forks the rook on f8; the
# bishop on e2 can take the b5 pawn (Bxb5 Bxb5 Qxb5).
IN_CHECK_FORK = "r4r1k/3Q1ppp/bp4Nn/1p6/8/P3P3/2P1BPPP/R4RK1 b - - 0 18"
# Black is mated: the game is over.
MATED = "6rk/5Npp/8/8/8/8/8/6K1 b - - 0 1"
# Nothing hangs, nothing to force.
QUIET = "6k1/5ppp/8/8/8/7P/5PP1/6K1 w - - 0 1"
# Overlay review 9 (game 3257942, ply 9): the e5 pawn takes the bishop on f4 or the pawn on d4.
PIECE_AND_PAWN = "rnbqk2r/ppp1ppbp/5np1/4p3/3P1B2/2N5/PPP2PPP/R2QKBNR w KQkq - 0 6"
# Overlay review 11 (game 3257942, ply 17): White's knight attacks the rook on a8; Black can take a
# pawn on c2 or e5, and the search nets each capture against Nxa8.
PAWNS_NEXT_TO_A_BIGGER_REPLY = "rn3rk1/ppN1ppbp/6p1/4Pb2/5Bn1/8/PPP2PPP/3RKBNR w K - 1 10"
NOTHING = PositionThreats()


class _FlatSearch:
    """Every line scores 0 cp (the lone search) or the given cp, one line per legal move."""

    def __init__(self, cp: int = 0) -> None:
        self.cp = cp
        self.calls = 0

    async def __call__(self, board: chess.Board, multipv: int) -> Sequence[PvLine] | None:
        self.calls += 1
        moves = list(board.legal_moves)[:multipv]
        return [PvLine(cp=self.cp, mate=None, pv=(move.uci(),)) for move in moves]


class _FailingSearch:
    async def __call__(self, board: chess.Board, multipv: int) -> Sequence[PvLine] | None:
        return None


@pytest.fixture(autouse=True)
def _empty_cache() -> Iterator[None]:
    threat_overlay.clear_cache()
    yield
    threat_overlay.clear_cache()


@pytest.mark.asyncio
async def test_hanging_piece_is_a_threat() -> None:
    threats = await threat_overlay.position_threats(chess.Board(HANGING_KNIGHT), _FlatSearch())
    assert threats == PositionThreats(threats=("d8d4",))


@pytest.mark.asyncio
async def test_decided_position_is_graded_too() -> None:
    """D-68 (seed D4): unlike the drill, the overlay ignores the undecided band. A stub score far
    outside it (White -9) must not hide the hanging knight."""
    threats = await threat_overlay.position_threats(
        chess.Board(HANGING_KNIGHT_LOST), _FlatSearch(cp=-900)
    )
    assert threats is not None
    assert "d8d4" in threats.threats


@pytest.mark.asyncio
async def test_in_check_and_quiet_positions_draw_nothing() -> None:
    search = _FlatSearch()
    assert await threat_overlay.position_threats(chess.Board(IN_CHECK), search) == NOTHING
    assert search.calls == 0
    assert await threat_overlay.position_threats(chess.Board(QUIET), search) == NOTHING


@pytest.mark.asyncio
async def test_in_check_the_paying_captures_are_drawn() -> None:
    """D-69: no pass exists in check, so the grader cannot run; the captures that pay by the static
    exchange are drawn without it (the fork's rook, a loose pawn), never the king. Nxf8 nets the
    exchange (2) and Bxb5 a pawn: within the tier margin, so both are the key (D-70)."""
    search = _FlatSearch()
    threats = await threat_overlay.position_threats(chess.Board(IN_CHECK_FORK), search)
    assert threats is not None
    assert set(threats.threats) == {"g6f8", "e2b5"}
    assert threats.smaller == ()
    assert search.calls == 0


@pytest.mark.asyncio
async def test_a_smaller_capture_next_to_a_bigger_one_is_drawn_apart() -> None:
    """D-70: the drill asks for the biggest threat. A pawn that can be taken next to a piece that
    can be taken is a threat too, drawn translucent: the board must show it to be debugged."""
    threats = await threat_overlay.position_threats(chess.Board(PIECE_AND_PAWN), _FlatSearch())
    assert threats is not None
    assert threats.threats == ("e5f4",)
    assert set(threats.smaller) == {"e5d4", "d8d4"}


@pytest.mark.asyncio
async def test_a_capture_the_player_answers_with_a_bigger_one_is_drawn() -> None:
    """D-70: a capture that pays on its own square needs no forced win and no engine cost. The
    stub scores every line alike, and the material search nets each capture below zero."""
    threats = await threat_overlay.position_threats(
        chess.Board(PAWNS_NEXT_TO_A_BIGGER_REPLY), _FlatSearch()
    )
    assert threats is not None
    assert set(threats.threats) == {"f5c2", "g7e5", "g4e5"}
    assert threats.smaller == ()


@pytest.mark.asyncio
async def test_a_finished_game_draws_nothing() -> None:
    assert await threat_overlay.position_threats(chess.Board(MATED), _FlatSearch()) == NOTHING


@pytest.mark.asyncio
async def test_result_is_cached_per_position_without_clocks() -> None:
    search = _FlatSearch()
    first = await threat_overlay.position_threats(chess.Board(HANGING_KNIGHT), search)
    calls = search.calls
    later = HANGING_KNIGHT.replace(" 0 1", " 12 40")
    again = await threat_overlay.position_threats(chess.Board(later), search)
    assert again == first
    assert search.calls == calls


@pytest.mark.asyncio
async def test_engine_failure_is_none_and_not_cached() -> None:
    board = chess.Board(HANGING_KNIGHT)
    assert await threat_overlay.position_threats(board, _FailingSearch()) is None
    search = _FlatSearch()
    assert await threat_overlay.position_threats(board, search) is not None
    assert search.calls > 0


@pytest.mark.asyncio
async def test_unclear_draws_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the "threat" verdict draws: the costly arrows of an unclear position are no threats."""

    def unclear(*_: object, **__: object) -> ThreatVerdict:
        return ThreatVerdict("unclear", ("d8d4",), ())

    monkeypatch.setattr(threat_overlay, "classify_threat", unclear)
    assert (
        await threat_overlay.position_threats(chess.Board(HANGING_KNIGHT), _FlatSearch()) == NOTHING
    )
