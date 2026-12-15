"""Tests for scripts/repair_lichess_eval_gaps.py (DATA-GAPS #31).

Every non-guest Game inserted here is deleted with its user in the fixture's teardown
(eval-lottery isolation).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock

import chess
import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.user import User
from scripts import repair_lichess_eval_gaps as repair

_USER_ID = 310_100
# Black's last move 3...Nf6?? allows 4. Qxf7#; the game ends there, not in checkmate.
_SANS = ("e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6")
_PGN = "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 1-0"
_LICHESS = (30, 30, 20, 30)
_STAMP = datetime(2026, 11, 3, tzinfo=timezone.utc)


def _engine(*, fail_at: int | None = None) -> AsyncMock:
    """100 + ply at every position, mate in 1 after the last move."""
    board = chess.Board()
    fens = [board.fen()]
    for san in _SANS:
        board.push_san(san)
        fens.append(board.fen())

    def _eval(position: chess.Board) -> tuple[Any, ...]:
        ply = fens.index(position.fen())
        if ply == fail_at:
            return (None, None, None, None, None, None, None)
        if ply == len(_SANS):
            return (None, 1, "h5f7", "h5f7", None, None, "")
        move = next(iter(position.legal_moves)).uci()
        return (100 + ply, None, move, move, None, None, "")

    return AsyncMock(side_effect=_eval)


@pytest_asyncio.fixture
async def maker(test_engine: Any) -> AsyncGenerator[async_sessionmaker[AsyncSession]]:
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        session.add(User(id=_USER_ID, email=f"gap-{uuid.uuid4().hex}@example.com",
                         hashed_password="x"))  # fmt: skip
        await session.commit()
    try:
        yield session_maker
    finally:
        async with session_maker() as session:
            await session.execute(delete(Game).where(Game.user_id == _USER_ID))
            await session.execute(delete(User).where(User.id == _USER_ID))
            await session.commit()


async def _seed(
    maker: async_sessionmaker[AsyncSession], *, lichess: bool = True, covered: int = 4
) -> int:
    async with maker() as session:
        game = Game(
            user_id=_USER_ID,
            platform="lichess",
            platform_game_id=f"gap-{uuid.uuid4().hex}",
            pgn=_PGN,
            result="1-0",
            user_color="white",
            rated=True,
            is_computer_game=False,
            ply_count=len(_SANS),
            evals_completed_at=_STAMP,
            full_evals_completed_at=_STAMP,
            full_pv_completed_at=_STAMP,
            lichess_evals_at=_STAMP if lichess else None,
            white_mistakes=0, black_mistakes=0, white_blunders=0, black_blunders=3,
        )  # fmt: skip
        session.add(game)
        await session.flush()
        evals = [*_LICHESS, 25, 35][:covered]
        for ply, san in enumerate([*_SANS, None]):
            session.add(
                GamePosition(
                    user_id=_USER_ID, game_id=game.id, ply=ply, full_hash=0x310_000 + ply,
                    white_hash=0, black_hash=0, move_san=san, phase=0,
                    eval_cp=evals[ply] if ply < len(evals) else None,
                )
            )  # fmt: skip
        await session.commit()
        return game.id


async def _state(maker: async_sessionmaker[AsyncSession], game_id: int) -> dict[str, Any]:
    async with maker() as session:
        game = (await session.execute(select(Game).where(Game.id == game_id))).scalar_one()
        rows = await session.execute(
            select(GamePosition.eval_cp, GamePosition.eval_mate)
            .where(GamePosition.game_id == game_id)
            .order_by(GamePosition.ply)
        )
        flaws = await session.scalars(select(GameFlaw.ply).where(GameFlaw.game_id == game_id))
        return {
            "evals": [tuple(r) for r in rows.all()],
            "flaws": set(flaws.all()),
            "black_blunders": game.black_blunders,
            "stamps": (game.full_evals_completed_at, game.full_pv_completed_at),
        }


@pytest.fixture(autouse=True)
def _no_maia(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repair.maia_engine, "start_maia", AsyncMock())


async def test_fills_the_gap_and_makes_counts_match(
    maker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repair.engine_service, "evaluate_nodes_multipv2", _engine())
    game_id = await _seed(maker)
    async with maker() as session:
        assert game_id in await repair.find_gap_games(session)

    [report] = await repair.run(maker, [game_id], dry_run=False, db="dev")

    assert report.written and report.filled == 2
    state = await _state(maker, game_id)
    assert state["evals"] == [
        *((cp, None) for cp in _LICHESS), (105, None), (None, 1), (None, None)
    ]  # fmt: skip
    assert state["flaws"] == {5}
    assert state["black_blunders"] == 1
    assert all(stamp is not None and stamp > _STAMP for stamp in state["stamps"])
    async with maker() as session:
        assert game_id not in await repair.find_gap_games(session)


@pytest.mark.parametrize("case", ["dry_run", "failed_search"])
async def test_writes_nothing(
    maker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    """A dry run and a failed search both leave the game as it was, stamps included."""
    fail_at = 5 if case == "failed_search" else None
    monkeypatch.setattr(repair.engine_service, "evaluate_nodes_multipv2", _engine(fail_at=fail_at))
    game_id = await _seed(maker)
    before = await _state(maker, game_id)

    [report] = await repair.run(maker, [game_id], dry_run=case == "dry_run", db="dev")

    assert not report.written
    assert report.filled == (2 if case == "dry_run" else 0)
    assert await _state(maker, game_id) == before


async def test_skips_engine_games_and_complete_games(
    maker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    search = _engine()
    monkeypatch.setattr(repair.engine_service, "evaluate_nodes_multipv2", search)
    game_ids = [await _seed(maker, lichess=False), await _seed(maker, covered=6)]
    async with maker() as session:
        assert not set(game_ids) & set(await repair.find_gap_games(session))
    reports = await repair.run(maker, game_ids, dry_run=False, db="dev")
    assert [r.written for r in reports] == [False, False]
    search.assert_not_awaited()


async def test_keeps_stored_best_moves_lines_and_flaws(
    maker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding 2026-12-15: a new best move or pv next to an existing flaw blob gives
    Train a wrong answer key. Stored values win; a best move the new search disagrees with
    gets its line from a search pinned to it."""
    blob = [{"b": 10, "bm": None, "s": None, "sm": None, "su": "a2a3"}]
    monkeypatch.setattr(repair.engine_service, "evaluate_nodes_multipv2", _engine())
    pinned = AsyncMock(return_value=(1, None, "d7d6", "d7d6 a2a3"))
    monkeypatch.setattr(repair.engine_service, "evaluate_nodes_with_pv", pinned)
    game_id = await _seed(maker)
    stored = {1: ("c7c5", "c7c5 g1f3"), 2: ("g1f3", "g1f3 b8c6"), 5: ("d7d6", None)}
    async with maker() as session:
        for ply, (best_move, pv) in stored.items():
            await session.execute(
                update(GamePosition)
                .where(GamePosition.game_id == game_id, GamePosition.ply == ply)
                .values(best_move=best_move, pv=pv)
            )
        # Make ply 1 a stored flaw that the evals still imply (30 -> 500 for White).
        await session.execute(
            update(GamePosition)
            .where(GamePosition.game_id == game_id, GamePosition.ply.in_([1, 2, 3]))
            .values(eval_cp=500)
        )
        session.add(
            GameFlaw(
                user_id=_USER_ID, game_id=game_id, ply=1, severity=2, tempo=0, phase=0,
                is_miss=False, is_lucky=False, is_reversed=False, is_squandered=False,
                fen="x", allowed_pv_lines=blob, missed_pv_lines=blob,
            )
        )  # fmt: skip
        await session.commit()

    [report] = await repair.run(maker, [game_id], dry_run=False, db="dev")

    assert report.written, report.reason
    pinned.assert_awaited_once()
    async with maker() as session:
        rows = await session.execute(
            select(GamePosition.ply, GamePosition.best_move, GamePosition.pv).where(
                GamePosition.game_id == game_id, GamePosition.ply.in_(stored)
            )
        )
        after = {r[0]: (r[1], r[2]) for r in rows.all()}
        lines = (
            await session.execute(
                select(GameFlaw.allowed_pv_lines, GameFlaw.missed_pv_lines).where(
                    GameFlaw.game_id == game_id, GameFlaw.ply == 1
                )
            )
        ).one()
    assert after == {**stored, 5: ("d7d6", "d7d6 a2a3")}
    assert tuple(lines) == (blob, blob)


def test_only_gaps_filled() -> None:
    before = {0: (30, None, "e2e4", None), 1: (None, None, "e7e5", "e7e5")}
    after = {0: (30, None, "e2e4", "e2e4"), 1: (12, None, "e7e5", "e7e5")}
    assert repair._only_gaps_filled(before, after, {1})
    assert not repair._only_gaps_filled(before, after, {0, 1})
    assert not repair._only_gaps_filled(before, {**after, 0: (31, None, "e2e4", None)}, {1})
    assert not repair._only_gaps_filled(before, {**after, 1: (12, None, "c7c5", "e7e5")}, {1})
    assert not repair._only_gaps_filled(before, {**after, 1: (12, None, "e7e5", "c7c5")}, {1})
