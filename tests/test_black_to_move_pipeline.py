"""A game that starts with Black to move, through the import and the eval pipeline (Phase 293, AC-1).

The test plays the same game twice: once from a position with White to move, and once with the
board mirrored, so that Black moves first. The fake engine gives mirrored positions opposite
evals. Everything the pipeline stores must then be mirrored too: the same rows one ply later, the
same flaws and best moves on the other color, the two players' accuracy swapped. Before the fix
(DATA-GAPS #35) the mirrored game's plies started at 0, every move belonged to the other color
and almost none of its flaws were found.

The path is the real one: `normalize_chesscom_game` -> `_flush_batch` -> the entry pass -> the
atomic lease endpoint, the worker cycle and the atomic submit -> the Library's game payload. The
fake engine and Maia are the only stand-ins.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

import chess
import chess.pgn
import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.routers.eval_remote as eval_remote_module
import app.services.eval_apply as eval_apply_module
import scripts.remote_eval_worker as worker_module
from app.core.config import settings
from app.models.game import Game
from app.models.game_best_move import GameBestMove
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.user import User
from app.models.worker_heartbeat import WorkerHeartbeat
from app.routers.eval_remote import WORKER_SCHEMA_VERSION_MIN, _apply_atomic_submit
from app.schemas.eval_remote import AtomicSubmitRequest
from app.schemas.library import GameFlawCard
from app.services import library_service, maia_engine
from app.services.eval_entry import (
    _apply_entry_eval_results,
    _classify_and_insert_flaws,
    _collect_eval_targets_from_db,
    _mark_evals_completed,
)
from app.services.eval_queue_service import TIER_IDLE_BACKLOG, ClaimedJob
from app.services.import_service import _flush_batch
from app.services.normalization import normalize_chesscom_game
from tests.test_eval_worker_endpoints import (
    _TEST_TOKEN,
    _delete_games,
    _delete_opening_cache,
    _make_client,
    _patch_router_session,
)

_TEST_USER_ID: int = 99293
_WORKER_ID: str = "w-293-mirror"
_ATOMIC_LEASE_URL: str = "/api/eval/remote/atomic-lease"

# A middlegame with castling rights left on one side, so the mirror covers those too.
_WHITE_TO_MOVE_FEN: str = "r2q1rk1/pp2bppp/2n1bn2/3p4/3P4/2NB1N2/PP3PPP/R1BQK2R w KQ - 2 12"
_PLIES: int = 40
_BASE_SECONDS: int = 600
_FAKE_MAIA_PROB: float = 0.1
_SECOND_BEST_LOSS_CP: int = 150
# Sizes of the fake evals: blunders, mistakes, inaccuracies and quiet moves all occur.
_EVAL_SIZES_CP: tuple[int, ...] = (350, 120, 60, 10, 5)


# ─── A game and its mirror image ──────────────────────────────────────────────


def _canonical(board: chess.Board) -> chess.Board:
    """The position as White to move: itself, or its mirror image."""
    return board.copy(stack=False) if board.turn == chess.WHITE else board.mirror()


def _mirror_move(move: chess.Move) -> chess.Move:
    return chess.Move(
        chess.square_mirror(move.from_square), chess.square_mirror(move.to_square), move.promotion
    )


def _seed(board: chess.Board) -> int:
    # EPD leaves the move counters out: they are no part of the position.
    return int.from_bytes(hashlib.sha1(_canonical(board).epd().encode()).digest()[:4], "big")  # noqa: S324


def _eval_cp(board: chess.Board) -> int:
    """White-perspective eval, with the opposite sign for the mirrored position."""
    seed = _seed(board)
    size = _EVAL_SIZES_CP[seed % len(_EVAL_SIZES_CP)]
    for_mover = size if (seed // len(_EVAL_SIZES_CP)) % 2 else -size
    return for_mover if board.turn == chess.WHITE else -for_mover


def _pick(board: chess.Board, salt: int = 0) -> chess.Move:
    canonical = _canonical(board)
    legal = sorted(canonical.legal_moves, key=lambda m: m.uci())
    move = legal[(_seed(board) + salt) % len(legal)]
    return move if board.turn == chess.WHITE else _mirror_move(move)


def _pv(board: chess.Board) -> str:
    best = _pick(board)
    after = board.copy()
    after.push(best)
    return best.uci() if after.is_game_over() else f"{best.uci()} {_pick(after).uci()}"


def _played_moves() -> list[chess.Move]:
    """Every third move is the engine's best, so the game has best-move rows too."""
    board = chess.Board(_WHITE_TO_MOVE_FEN)
    moves: list[chess.Move] = []
    for index in range(_PLIES):
        move = _pick(board, salt=0 if index % 3 == 0 else 1)
        board.push(move)
        assert not board.is_game_over(), "premise: the game must not end early"
        moves.append(move)
    return moves


def _pgn(start: chess.Board, moves: list[chess.Move]) -> str:
    game = chess.pgn.Game()
    game.setup(start)
    game.headers["Result"] = "1-0" if start.turn == chess.WHITE else "0-1"
    node: chess.pgn.GameNode = game
    for index, move in enumerate(moves):
        node = node.add_variation(move)
        # Each side has its own clock; the spent times differ, so a swap shows.
        side, turn = index % 2, index // 2
        node.set_clock(_BASE_SECONDS - (turn + 1) * (7 if side == 0 else 11))
    return str(game)


def _chesscom_game(pgn: str, uuid: str, user_is_white: bool) -> dict[str, Any]:
    user = {"username": "mirror-user", "rating": 1500, "result": "win"}
    other = {"username": "mirror-opponent", "rating": 1500, "result": "resigned"}
    return {
        "uuid": uuid,
        "rules": "chess",
        "white": user if user_is_white else other,
        "black": other if user_is_white else user,
        "pgn": pgn,
        "time_class": "rapid",
        "time_control": str(_BASE_SECONDS),
        "rated": True,
        "url": f"https://www.chess.com/game/live/{uuid}",
        "end_time": 1710498600,
    }


class _MirrorPool:
    """Stands in for the worker's EnginePool."""

    async def evaluate_nodes_with_pv(
        self, board: chess.Board, timeout_s: float | None = None
    ) -> tuple[int | None, int | None, str | None, str | None]:
        return _eval_cp(board), None, _pick(board).uci(), _pv(board)

    async def evaluate_nodes_multipv2(
        self, board: chess.Board, timeout_s: float | None = None
    ) -> tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None]:
        best = _eval_cp(board)
        loss = _SECOND_BEST_LOSS_CP if board.turn == chess.WHITE else -_SECOND_BEST_LOSS_CP
        second = _pick(board, salt=1).uci()
        return best, None, _pick(board).uci(), _pv(board), best - loss, None, second


# ─── The pipeline ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Stored:
    game: Game
    positions: dict[int, GamePosition]
    flaws: dict[int, GameFlaw]
    best_moves: dict[int, GameBestMove]
    card: GameFlawCard


@pytest_asyncio.fixture
async def session_maker(test_engine: Any) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def user_id(session_maker: async_sessionmaker[AsyncSession]) -> int:
    async with session_maker() as session:
        if await session.get(User, _TEST_USER_ID) is None:
            session.add(
                User(
                    id=_TEST_USER_ID,
                    email=f"mirror-{_TEST_USER_ID}@example.com",
                    hashed_password="fakehash",
                    is_active=True,
                    is_superuser=False,
                    is_verified=True,
                )
            )
            await session.commit()
    return _TEST_USER_ID


async def _import_game(
    maker: async_sessionmaker[AsyncSession], user_id: int, raw: dict[str, Any]
) -> int:
    normalized = normalize_chesscom_game(raw, "mirror-user", user_id)
    assert normalized is not None
    async with maker() as session:
        assert await _flush_batch(session, [normalized], user_id) == 1
        await session.commit()
        game_id = await session.scalar(
            select(Game.id).where(Game.user_id == user_id, Game.platform_game_id == raw["uuid"])
        )
    assert game_id is not None
    return int(game_id)


async def _entry_pass(maker: async_sessionmaker[AsyncSession], game_id: int, pgn: str) -> None:
    async with maker() as session:
        targets = await _collect_eval_targets_from_db(session, [game_id], {game_id: pgn})
    async with maker() as session:
        await _apply_entry_eval_results(
            session, targets, [(_eval_cp(t.board), None) for t in targets]
        )
        await _classify_and_insert_flaws(session, [game_id])
        await _mark_evals_completed(session, [game_id])
        await session.commit()


async def _full_round(monkeypatch: pytest.MonkeyPatch, game_id: int, user_id: int) -> None:
    async def _claim(**_kwargs: object) -> ClaimedJob:
        return ClaimedJob(
            game_id=game_id,
            user_id=user_id,
            tier=TIER_IDLE_BACKLOG,
            is_lichess_eval_game=False,
            job_id=None,
        )

    monkeypatch.setattr(eval_remote_module, "claim_eval_job", _claim)
    async with _make_client() as client:
        lease = await client.post(
            _ATOMIC_LEASE_URL,
            params={"scope": "idle", "worker_schema_version": WORKER_SCHEMA_VERSION_MIN},
            headers={"X-Operator-Token": _TEST_TOKEN, "X-Worker-Id": _WORKER_ID},
        )
    assert lease.status_code == 200, lease.text
    evals, blob_nodes, second_best = await worker_module._eval_atomic_game(
        _MirrorPool(),  # ty: ignore[invalid-argument-type]  # duck-typed fake EnginePool
        lease.json()["positions"],
    )
    body = AtomicSubmitRequest.model_validate(
        {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": WORKER_SCHEMA_VERSION_MIN,
            "evals": evals,
            "blob_nodes": blob_nodes,
            "second_best": second_best,
        }
    )
    response = await _apply_atomic_submit(game_id, body, worker_id=_WORKER_ID, last_ip=None)
    assert response.stamp_complete


async def _load(maker: async_sessionmaker[AsyncSession], game_id: int) -> _Stored:
    async with maker() as session:
        game = await session.get(Game, game_id)
        assert game is not None
        positions = (
            await session.scalars(select(GamePosition).where(GamePosition.game_id == game_id))
        ).all()
        flaws = (await session.scalars(select(GameFlaw).where(GameFlaw.game_id == game_id))).all()
        best = (
            await session.scalars(select(GameBestMove).where(GameBestMove.game_id == game_id))
        ).all()
        card = await library_service.get_library_game(session, game_id)
    assert card is not None
    return _Stored(
        game=game,
        positions={p.ply: p for p in positions},
        flaws={f.ply: f for f in flaws},
        best_moves={b.ply: b for b in best},
        card=card,
    )


def _fake_engines(monkeypatch: pytest.MonkeyPatch, maker: async_sessionmaker[AsyncSession]) -> None:
    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(settings, "BENCHMARK_HOMOGENIZE_EVAL_SOURCE", False)
    monkeypatch.setattr(maia_engine, "is_maia_available", lambda: False)
    monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: _FAKE_MAIA_PROB)
    _patch_router_session(monkeypatch, maker)


async def _clean_up(
    maker: async_sessionmaker[AsyncSession], game_ids: list[int], full_hashes: list[int]
) -> None:
    await _delete_games(maker, game_ids)
    await _delete_opening_cache(maker, full_hashes)
    async with maker() as session:
        await session.execute(
            delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == _WORKER_ID)
        )
        await session.commit()


@pytest.mark.asyncio
async def test_black_to_move_start_is_the_mirror_image_of_a_white_one(
    monkeypatch: pytest.MonkeyPatch,
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
) -> None:
    _fake_engines(monkeypatch, session_maker)

    start = chess.Board(_WHITE_TO_MOVE_FEN)
    moves = _played_moves()
    pgns = {
        "white": _pgn(start, moves),
        "black": _pgn(start.mirror(), [_mirror_move(m) for m in moves]),
    }
    stored: dict[str, _Stored] = {}
    game_ids: list[int] = []
    try:
        for side, pgn in pgns.items():
            raw = _chesscom_game(pgn, f"mirror-293-{side}", user_is_white=side == "white")
            game_id = await _import_game(session_maker, user_id, raw)
            game_ids.append(game_id)
            # A link copied while the analysis is pending needs the first ply as well.
            pending = (await _load(session_maker, game_id)).card
            assert (pending.eval_series, pending.first_ply) == (None, int(side == "black"))
            await _entry_pass(session_maker, game_id, pgn)
            await _full_round(monkeypatch, game_id, user_id)
            stored[side] = await _load(session_maker, game_id)
    finally:
        await _clean_up(
            session_maker,
            game_ids,
            [p.full_hash for s in stored.values() for p in s.positions.values()],
        )

    _assert_positions_mirrored(stored["white"], stored["black"])
    _assert_flaws_mirrored(stored["white"], stored["black"])
    _assert_game_mirrored(stored["white"].game, stored["black"].game)
    _assert_card_mirrored(stored["white"].card, stored["black"].card)
    assert (stored["white"].card.first_ply, stored["black"].card.first_ply) == (0, 1)


def _negated(value: int | None) -> int | None:
    return None if value is None else -value


def _assert_positions_mirrored(white: _Stored, black: _Stored) -> None:
    assert sorted(white.positions) == list(range(_PLIES + 1))
    assert sorted(black.positions) == list(range(1, _PLIES + 2))
    for ply, w in white.positions.items():
        b = black.positions[ply + 1]
        assert b.eval_cp == _negated(w.eval_cp), f"eval of row {ply}"
        assert b.clock_seconds == w.clock_seconds
        assert (b.phase, b.endgame_class) == (w.phase, w.endgame_class)
        assert (b.white_hash == 0) == (w.black_hash == 0)
        expected_best = (
            None if w.best_move is None else _mirror_move(chess.Move.from_uci(w.best_move)).uci()
        )
        assert b.best_move == expected_best, f"best move of row {ply}"
    evaluated = {ply for ply, w in white.positions.items() if w.eval_cp is not None}
    assert evaluated == set(range(_PLIES)), "premise: every move has an eval"


_FLAW_COLUMNS: tuple[str, ...] = (
    "severity",
    "tempo",
    "phase",
    "is_miss",
    "is_lucky",
    "is_reversed",
    "is_squandered",
    "allowed_tactic_motif",
    "allowed_tactic_depth",
    "missed_tactic_motif",
    "missed_tactic_depth",
)


def _assert_flaws_mirrored(white: _Stored, black: _Stored) -> None:
    assert {ply % 2 for ply in white.flaws} == {0, 1}, "premise: both players made mistakes"
    assert sorted(black.flaws) == [ply + 1 for ply in sorted(white.flaws)]
    for ply, w in white.flaws.items():
        b = black.flaws[ply + 1]
        for column in _FLAW_COLUMNS:
            assert getattr(b, column) == getattr(w, column), f"{column} of the flaw at ply {ply}"
    assert white.best_moves, "premise: the game has best-move rows"
    assert sorted(black.best_moves) == [ply + 1 for ply in sorted(white.best_moves)]
    for ply, row in white.best_moves.items():
        assert black.best_moves[ply + 1].best_cp == _negated(row.best_cp)
        assert black.best_moves[ply + 1].second_cp == _negated(row.second_cp)


def _assert_game_mirrored(white: Game, black: Game) -> None:
    assert white.initial_fen is not None and black.initial_fen is not None
    assert (white.ply_count, black.ply_count) == (_PLIES, _PLIES + 1)
    assert white.white_accuracy != white.black_accuracy, "premise: the players can be told apart"
    for column in ("accuracy", "acpl", "blunders", "mistakes", "inaccuracies"):
        white_first = (getattr(white, f"white_{column}"), getattr(white, f"black_{column}"))
        assert None not in white_first
        assert (getattr(black, f"black_{column}"), getattr(black, f"white_{column}")) == white_first


def _assert_card_mirrored(white: GameFlawCard, black: GameFlawCard) -> None:
    assert white.eval_series is not None and black.eval_series is not None
    assert white.moves is not None and black.moves is not None
    assert len(white.moves) == len(black.moves) == _PLIES
    for w, b in zip(white.eval_series, black.eval_series, strict=True):
        assert b.ply == w.ply + 1
        assert (b.clock_seconds, b.move_seconds) == (w.clock_seconds, w.move_seconds)
        assert b.best_move_tier == w.best_move_tier, f"label of the move at ply {w.ply}"
    assert "best" in {p.best_move_tier for p in white.eval_series}, "premise: some best moves"
    markers = [
        [(m.ply - first, m.severity, m.tags, m.is_user) for m in card.flaw_markers or []]
        for card, first in ((white, 0), (black, 1))
    ]
    assert markers[0] and markers[0] == markers[1]
    assert white.opening_ply_count == black.opening_ply_count == 0
