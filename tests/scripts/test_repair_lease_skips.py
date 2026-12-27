"""Tests for scripts/repair_lease_skips.py (Phase 271 backlog repair, SEED-261202-k8r).

The games here are built from a fake engine whose answer is a function of the position, as
in tests/test_eval_pipeline_ground_truth.py. A "truth" game stores, for every row, the fake
engine's eval of the position AFTER the move and its best move for the position before it.
The lease-skip defect is then injected by hand at the middlegame-entry ply P: row P gets
the eval of position P (the import-time entry eval) and row P+1 loses its best move. The
repair must bring every row back to the truth and nothing else may change.

Cases:
  (a) the repair restores the truth, re-classifies the game (the flaw of the entry move
      comes back), gives the new flaw's node-0 rows a pv, logs the repaired row, and a
      second run finds nothing left to do;
  (b) a dry run writes nothing; a failed search leaves the row alone and trips the gate;
  (c) `[]` lines: the node-0 pv is searched pinned to the stored best move and the line is
      NULLed for tier 4, a real blob next to it is untouched; a mate position and a pin
      mismatch are left alone;
  (d) a confirmed opening-cache row answers a skipped opening position without a search;
  (e) a game that changes between read and write is skipped whole; a re-classify whose
      result differs from the prediction rolls the batch back and stops the run;
  (f) scope: guests, lichess-eval games and games completed before the window are never
      listed; shards are disjoint and complete;
  (g) census counts; D-19 check passes on a repaired row, fails on a stale one and on a
      changed control game;
  (h) residue selector (DATA-GAPS #28): Phase 252 filled the skipped row's best move, so
      the default selector cannot see it; the residue selector repairs it, stays off
      entries whose eval moved and positions past its ply limit, lists only games completed
      before the forward fix, and keeps its own state files.

Every non-guest Game inserted here is deleted in a finally block (eval-lottery isolation).
"""

from __future__ import annotations

import io
import json
import uuid
from collections.abc import AsyncGenerator, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import chess
import chess.pgn
import pytest
import pytest_asyncio
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.pv_lines import PvNode, pack_pv_lines
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import DEDUP_MAX_PLY, GamePosition
from app.models.opening_position_eval import OpeningPositionEval
from app.models.user import User
from app.services.eval_apply import _classify_and_fill_oracle
from scripts import repair_lease_skips as repair_module
from scripts.repair_lease_skips import (
    EXIT_GATE_TRIPPED,
    EXIT_OK,
    RepairStats,
    Shard,
    Target,
    build_work_list,
    run_census,
    run_check,
    run_repair,
)

_USER_ID = 271_100
_GUEST_USER_ID = 271_101

# Ruy Lopez, Breyer: 30 plies, no capture, the final board is not game-over.
_PGN = (
    "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O "
    "9. h3 Nb8 10. d4 Nbd7 11. Nbd2 Bb7 12. Bc2 Re8 13. Nf1 Bf8 14. Ng3 g6 15. a4 c5 *"
)
_PLY_COUNT = 30
# The middlegame entry: white's move, past the opening-cache region.
_ENTRY_PLY = 22
assert _ENTRY_PLY > DEDUP_MAX_PLY and _ENTRY_PLY % 2 == 0
_CALM_CP = 20
_LOST_CP = -400  # every position after white's move at the entry ply
_PV_PLIES = 4
_PHASE_OPENING, _PHASE_MIDDLEGAME = 0, 1
_REAL_BLOB: list[PvNode] = [PvNode(b=10, bm=None, s=None, sm=None, su="")]


def _boards() -> list[chess.Board]:
    game = chess.pgn.read_game(io.StringIO(_PGN))
    assert game is not None
    board = game.board()
    boards = [board.copy()]
    for move in game.mainline_moves():
        board.push(move)
        boards.append(board.copy())
    assert len(boards) == _PLY_COUNT + 1
    return boards


_BOARDS = _boards()
_POSITION_OF_FEN = {b.fen(): i for i, b in enumerate(_BOARDS)}
_SANS = [_BOARDS[i].san(_BOARDS[i + 1].peek()) for i in range(_PLY_COUNT)]


def _truth_eval(position: int) -> int:
    return _LOST_CP if position > _ENTRY_PLY else _CALM_CP


def _line(board: chess.Board, first: chess.Move | None = None, plies: int = _PV_PLIES) -> str:
    """A deterministic legal line: `first` (else the alphabetically first legal move)."""
    board = board.copy()
    moves: list[str] = []
    while len(moves) < plies and not board.is_game_over():
        move = first if (first is not None and not moves) else min(board.legal_moves, key=str)
        moves.append(move.uci())
        board.push(move)
    return " ".join(moves)


def _truth_best(position: int) -> str:
    return _line(_BOARDS[position], plies=1)


class FakeSearcher:
    """The fake engine as a LineSearcher. Records the position index and pin of each call."""

    def __init__(
        self, *, fail: bool = False, ignore_pin: bool = False, fail_positions: Sequence[int] = ()
    ) -> None:
        self.fail = fail
        self.fail_positions = set(fail_positions)
        self.ignore_pin = ignore_pin
        self.calls: list[tuple[int, str | None]] = []
        self.on_first_call: Any = None

    async def evaluate_nodes_with_pv(
        self,
        board: chess.Board,
        *,
        timeout_s: float | None = None,
        root_moves: Sequence[chess.Move] | None = None,
    ) -> tuple[int | None, int | None, str | None, str | None]:
        if self.on_first_call is not None and not self.calls:
            await self.on_first_call()
        position = _POSITION_OF_FEN[board.fen()]
        pin = root_moves[0] if root_moves else None
        self.calls.append((position, pin.uci() if pin else None))
        if self.fail or position in self.fail_positions:
            return None, None, None, None
        pv = _line(board, None if self.ignore_pin else pin)
        return _truth_eval(position), None, pv.split()[0], pv


class Seeder:
    def __init__(self, maker: async_sessionmaker[AsyncSession]) -> None:
        self.maker = maker
        self.game_ids: list[int] = []
        self.user_ids: list[int] = []
        self.cache_hashes: list[int] = []

    async def _ensure_user(self, session: AsyncSession, user_id: int, is_guest: bool) -> None:
        found = await session.execute(select(User).where(User.id == user_id))
        if found.unique().scalar_one_or_none() is None:
            session.add(
                User(
                    id=user_id,
                    email=f"lease-repair-{user_id}@example.com",
                    hashed_password="x",
                    is_guest=is_guest,
                )
            )
            await session.flush()
            self.user_ids.append(user_id)

    async def add_game(
        self,
        *,
        defect: bool = True,
        user_id: int = _USER_ID,
        is_guest: bool = False,
        completed_at: datetime | None = None,
        lichess_evals_at: datetime | None = None,
    ) -> int:
        """A truth game; with `defect` the lease skip is injected at the entry ply. Its
        flaw rows are whatever the live classifier makes of the stored evals."""
        async with self.maker() as session:
            await self._ensure_user(session, user_id, is_guest)
            now = datetime.now(timezone.utc)
            game = Game(
                user_id=user_id,
                platform="lichess",
                platform_game_id=str(uuid.uuid4()),
                platform_url="https://lichess.org/lease-repair-test",
                pgn=_PGN,
                result="0-1",
                user_color="white",
                time_control_str="600+0",
                time_control_bucket="blitz",
                time_control_seconds=600,
                base_time_seconds=600,
                increment_seconds=0.0,
                rated=True,
                is_computer_game=False,
                played_at=now,
                ply_count=_PLY_COUNT,
                evals_completed_at=now,
                full_evals_completed_at=completed_at or now,
                full_pv_completed_at=now,
                blobs_completed_at=now,
                lichess_evals_at=lichess_evals_at,
            )
            session.add(game)
            await session.flush()
            game_id = int(game.id)
            self.game_ids.append(game_id)
            for ply in range(_PLY_COUNT + 1):
                played = ply < _PLY_COUNT
                eval_cp = _truth_eval(ply + 1) if played else None
                best = _truth_best(ply) if played else None
                if defect and ply == _ENTRY_PLY:
                    eval_cp = _truth_eval(ply)  # the import-time entry eval, no shift
                if defect and ply == _ENTRY_PLY + 1:
                    best = None  # position entry+1 was never searched
                session.add(
                    GamePosition(
                        user_id=user_id,
                        game_id=game_id,
                        ply=ply,
                        full_hash=game_id * 1000 + ply,
                        white_hash=0,
                        black_hash=0,
                        phase=_PHASE_MIDDLEGAME if ply >= _ENTRY_PLY else _PHASE_OPENING,
                        move_san=_SANS[ply] if played else None,
                        eval_cp=eval_cp,
                        best_move=best,
                    )
                )
            await session.flush()
            await _classify_and_fill_oracle(session, game_id, {}, None, blobs_pending=True)
            await session.commit()
        return game_id

    async def add_flaw(
        self, game_id: int, ply: int, *, missed: list[Any] | None, allowed: list[Any] | None
    ) -> None:
        async with self.maker() as session:
            session.add(
                GameFlaw(
                    user_id=_USER_ID, game_id=game_id, ply=ply, severity=2, tempo=None,
                    phase=0, is_miss=False, is_lucky=False, is_reversed=False,
                    is_squandered=False, fen="8/8/8/8/8/8/8/8",
                )
            )  # fmt: skip
            await session.flush()
            for column, blob in (("missed_pv_lines", missed), ("allowed_pv_lines", allowed)):
                if blob is not None:
                    await session.execute(
                        text(
                            f"UPDATE game_flaws SET {column} = CAST(:blob AS smallint[])"
                            " WHERE game_id = :game_id AND ply = :ply"
                        ),
                        {"blob": pack_pv_lines(blob), "game_id": game_id, "ply": ply},
                    )
            await session.commit()

    async def add_cache_row(self, full_hash: int, **values: Any) -> None:
        async with self.maker() as session:
            session.add(OpeningPositionEval(full_hash=full_hash, confirmed=True, **values))
            await session.commit()
        self.cache_hashes.append(full_hash)

    async def set_row(self, game_id: int, ply: int, **values: Any) -> None:
        async with self.maker() as session:
            await session.execute(
                update(GamePosition)
                .where(GamePosition.game_id == game_id, GamePosition.ply == ply)
                .values(**values)
            )
            await session.commit()

    async def rows(self, game_id: int) -> dict[int, GamePosition]:
        async with self.maker() as session:
            found = await session.scalars(
                select(GamePosition).where(GamePosition.game_id == game_id)
            )
            return {int(r.ply): r for r in found}

    async def flaw_lines(self, game_id: int) -> dict[int, tuple[str, str]]:
        """{flaw ply: (missed state, allowed state)} with states null / empty / set."""
        async with self.maker() as session:
            found = await session.execute(repair_module._FLAWS_SQL, {"game_ids": [game_id]})
            return {int(r.ply): (r.missed, r.allowed) for r in found}

    async def game(self, game_id: int) -> Game:
        async with self.maker() as session:
            return (await session.execute(select(Game).where(Game.id == game_id))).scalar_one()

    async def cleanup(self) -> None:
        async with self.maker() as session:
            if self.game_ids:
                await session.execute(delete(Game).where(Game.id.in_(self.game_ids)))
            if self.cache_hashes:
                await session.execute(
                    delete(OpeningPositionEval).where(
                        OpeningPositionEval.full_hash.in_(self.cache_hashes)
                    )
                )
            if self.user_ids:
                await session.execute(delete(User).where(User.id.in_(self.user_ids)))
            await session.commit()


@pytest_asyncio.fixture
async def maker(test_engine: Any) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def seeder(maker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[Seeder, None]:
    seeded = Seeder(maker)
    try:
        yield seeded
    finally:
        await seeded.cleanup()


def _freeze(tmp_path: Path, game_ids: Sequence[int], tag: str = "dev-all") -> None:
    """Pin the work list to this test's games: the worker database is shared."""
    (tmp_path / f"{tag}-worklist.json").write_text(json.dumps({"game_ids": list(game_ids)}))


async def _repair(
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    searcher: FakeSearcher,
    **kwargs: Any,
) -> tuple[int, RepairStats]:
    stats = RepairStats()
    code = await run_repair(
        db="dev", session_maker=maker, pool=searcher, report_dir=tmp_path, state_dir=tmp_path,
        stats_out=stats, **kwargs,
    )  # fmt: skip
    return code, stats


def _assert_truth(rows: dict[int, GamePosition], *, except_plies: Sequence[int] = ()) -> None:
    for ply in range(_PLY_COUNT):
        if ply in except_plies:
            continue
        assert rows[ply].eval_cp == _truth_eval(ply + 1), f"eval of row {ply}"
        assert rows[ply].best_move == _truth_best(ply), f"best move of row {ply}"
    assert rows[_PLY_COUNT].eval_cp is None and rows[_PLY_COUNT].best_move is None


# ─── (a) the repair restores the truth ────────────────────────────────────────


async def test_defect_fixture_has_the_symptoms(seeder: Seeder) -> None:
    """The premise: the injected defect hides the flaw of the entry move."""
    broken = await seeder.add_game()
    clean = await seeder.add_game(defect=False)
    assert _ENTRY_PLY not in await seeder.flaw_lines(broken)
    assert _ENTRY_PLY in await seeder.flaw_lines(clean)


async def test_repair_restores_the_truth(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await seeder.add_game()
    clean_id = await seeder.add_game(defect=False)
    # The clean game's entry flaw has NULL lines and no node-0 pv: an open line to fill.
    _freeze(tmp_path, [game_id, clean_id])
    searcher = FakeSearcher()

    code, stats = await _repair(maker, tmp_path, searcher)

    assert code == EXIT_OK
    rows = await seeder.rows(game_id)
    _assert_truth(rows)
    assert rows[_ENTRY_PLY + 1].pv == _line(_BOARDS[_ENTRY_PLY + 1])
    # Node 0 of the missed line: searched pinned to the stored best move.
    assert rows[_ENTRY_PLY].pv == _line(_BOARDS[_ENTRY_PLY])
    assert (_ENTRY_PLY, _truth_best(_ENTRY_PLY)) in searcher.calls
    assert (await seeder.flaw_lines(game_id))[_ENTRY_PLY] == ("null", "null")
    assert (await seeder.game(game_id)).blobs_completed_at is None
    _assert_truth(await seeder.rows(clean_id))
    assert stats.skipped_positions == 1 and stats.searched_skipped == 1
    assert stats.eval_rows_written == 1 and stats.eval_rows_changed == 1
    assert stats.flaws_added == 1 and stats.flaws_removed == 0
    assert stats.games_reclassified == 1
    assert stats.repaired_entries == 1 and stats.repaired_entry_flaws == 1
    assert stats.failed_searches == 0 and stats.concurrently_changed == 0
    logged = (tmp_path / "dev-all-repaired-rows.txt").read_text().split()
    assert logged == [str(game_id), str(_ENTRY_PLY)]
    assert list(tmp_path.glob("repair-full-*.md"))

    # A second run from a fresh work list finds nothing left.
    (tmp_path / "dev-all-cursor.json").unlink()
    again = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, again)
    assert code == EXIT_OK and again.calls == [] and stats.candidate_games == 0


async def test_repair_fails_without_the_eval_write(
    seeder: Seeder,
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutation check kept as a test: without the eval on the row before, the flaw of the
    entry move does not come back."""
    game_id = await seeder.add_game()
    _freeze(tmp_path, [game_id])
    monkeypatch.setattr(repair_module, "_set_eval", lambda *args: False)
    await _repair(maker, tmp_path, FakeSearcher())
    assert _ENTRY_PLY not in await seeder.flaw_lines(game_id)


# ─── (b) dry run, failed search ───────────────────────────────────────────────


async def test_dry_run_writes_nothing(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await seeder.add_game()
    _freeze(tmp_path, [game_id])
    code, stats = await _repair(maker, tmp_path, FakeSearcher(), dry_run=True, sample=10)
    assert code == EXIT_OK
    rows = await seeder.rows(game_id)
    assert rows[_ENTRY_PLY].eval_cp == _CALM_CP and rows[_ENTRY_PLY + 1].best_move is None
    assert _ENTRY_PLY not in await seeder.flaw_lines(game_id)
    assert stats.flaws_added == 1 and stats.eval_rows_written == 1 and stats.games_written == 0
    assert not (tmp_path / "dev-all-cursor.json").exists()
    assert not (tmp_path / "dev-all-repaired-rows.txt").exists()


async def test_failed_search_leaves_the_row_and_trips_the_gate(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await seeder.add_game()
    _freeze(tmp_path, [game_id])
    code, stats = await _repair(maker, tmp_path, FakeSearcher(fail=True))
    assert code == EXIT_GATE_TRIPPED and stats.failed_searches == 1
    rows = await seeder.rows(game_id)
    assert rows[_ENTRY_PLY].eval_cp == _CALM_CP and rows[_ENTRY_PLY + 1].best_move is None


class _FailsOnce(FakeSearcher):
    """Fails the phase-1 search of one position (both tries), then answers: the state a
    loaded box produces when a later node-0 search of the same position succeeds."""

    def __init__(self, position: int) -> None:
        super().__init__()
        self.position = position
        self.failures_left = 2

    async def evaluate_nodes_with_pv(
        self,
        board: chess.Board,
        *,
        timeout_s: float | None = None,
        root_moves: Sequence[chess.Move] | None = None,
    ) -> tuple[int | None, int | None, str | None, str | None]:
        if _POSITION_OF_FEN[board.fen()] == self.position and self.failures_left:
            self.failures_left -= 1
            return None, None, None, None
        return await super().evaluate_nodes_with_pv(
            board, timeout_s=timeout_s, root_moves=root_moves
        )


# ─── (c) `[]` lines ───────────────────────────────────────────────────────────

_LINE_FLAW_PLY = 24  # a hand-made flaw row past the opening region; node 0 = rows 24, 25


async def _game_with_empty_missed_line(seeder: Seeder) -> int:
    game_id = await seeder.add_game(defect=False)
    await seeder.add_flaw(game_id, _LINE_FLAW_PLY, missed=[], allowed=_REAL_BLOB)
    return game_id


async def test_empty_line_gets_a_pinned_pv_and_goes_to_tier_4(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await _game_with_empty_missed_line(seeder)
    _freeze(tmp_path, [game_id])
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher)
    assert code == EXIT_OK
    rows = await seeder.rows(game_id)
    assert rows[_LINE_FLAW_PLY].pv == _line(_BOARDS[_LINE_FLAW_PLY])
    assert (_LINE_FLAW_PLY, _truth_best(_LINE_FLAW_PLY)) in searcher.calls
    assert rows[_LINE_FLAW_PLY + 1].pv is None  # the allowed line has a real blob
    assert (await seeder.flaw_lines(game_id))[_LINE_FLAW_PLY] == ("null", "set")
    assert (await seeder.game(game_id)).blobs_completed_at is None
    _assert_truth(rows)
    assert stats.lines_nulled >= 1 and stats.games_reclassified == 0


async def test_mate_scored_node0_is_searched_like_any_other(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """Review F3: the live code has no mate rule, so a `[]` line on a mate-scored node 0
    is repaired too (tier 4 writes `[]` again when the pv walks fewer than 2 nodes)."""
    game_id = await _game_with_empty_missed_line(seeder)
    await seeder.set_row(game_id, _LINE_FLAW_PLY - 1, eval_cp=None, eval_mate=3)
    _freeze(tmp_path, [game_id])
    searcher = FakeSearcher()
    await _repair(maker, tmp_path, searcher)
    assert (_LINE_FLAW_PLY, _truth_best(_LINE_FLAW_PLY)) in searcher.calls
    assert (await seeder.rows(game_id))[_LINE_FLAW_PLY].pv == _line(_BOARDS[_LINE_FLAW_PLY])
    assert (await seeder.flaw_lines(game_id))[_LINE_FLAW_PLY][0] == "null"


async def test_failed_skipped_search_blocks_the_node0_search_of_that_row(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """Review F1: when the search of a skipped position fails, a node-0 search of the same
    row must not write its best move and pv. The row would leave D-11 with the stale eval
    still on the row before, and no later pass could find it."""
    game_id = await seeder.add_game()
    skipped = _ENTRY_PLY + 1
    await seeder.add_flaw(game_id, skipped, missed=[], allowed=_REAL_BLOB)
    _freeze(tmp_path, [game_id])
    searcher = _FailsOnce(skipped)
    _code, stats = await _repair(maker, tmp_path, searcher)
    rows = await seeder.rows(game_id)
    assert rows[skipped].best_move is None and rows[skipped].pv is None
    assert rows[_ENTRY_PLY].eval_cp == _CALM_CP  # the stale entry eval is still findable
    assert (await seeder.flaw_lines(game_id))[skipped] == ("empty", "set")
    assert stats.node0_deferred == 1 and stats.failed_searches == 1
    # The next pass repairs the row whole.
    (tmp_path / "dev-all-cursor.json").unlink(missing_ok=True)
    await _repair(maker, tmp_path, FakeSearcher())
    rows = await seeder.rows(game_id)
    assert rows[skipped].best_move == _truth_best(skipped)
    assert rows[_ENTRY_PLY].eval_cp == _LOST_CP
    assert _ENTRY_PLY in await seeder.flaw_lines(game_id)


async def test_pin_mismatch_is_not_written(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await _game_with_empty_missed_line(seeder)
    # A stored best move that is legal but not the fake engine's first choice.
    other = sorted(m.uci() for m in _BOARDS[_LINE_FLAW_PLY].legal_moves)[-1]
    await seeder.set_row(game_id, _LINE_FLAW_PLY, best_move=other)
    _freeze(tmp_path, [game_id])
    _code, stats = await _repair(maker, tmp_path, FakeSearcher(ignore_pin=True))
    rows = await seeder.rows(game_id)
    assert rows[_LINE_FLAW_PLY].pv is None and rows[_LINE_FLAW_PLY].best_move == other
    assert (await seeder.flaw_lines(game_id))[_LINE_FLAW_PLY] == ("empty", "set")
    assert stats.pin_mismatch >= 1


# ─── (d) opening cache ────────────────────────────────────────────────────────

_CACHED_PLY = 12
_CACHED_CP = 55


async def test_cached_opening_position_is_filled_without_a_search(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await seeder.add_game(defect=False)
    await seeder.set_row(game_id, _CACHED_PLY, best_move=None)
    pv = _line(_BOARDS[_CACHED_PLY])
    # P-5: a confirmed cache row with a pv but no best move.
    await seeder.add_cache_row(game_id * 1000 + _CACHED_PLY, eval_cp=_CACHED_CP, pv=pv)
    _freeze(tmp_path, [game_id])
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher)
    assert code == EXIT_OK and stats.cache_filled == 1
    assert _CACHED_PLY not in [position for position, _ in searcher.calls]
    rows = await seeder.rows(game_id)
    assert rows[_CACHED_PLY].best_move == pv.split()[0] and rows[_CACHED_PLY].pv == pv
    assert rows[_CACHED_PLY - 1].eval_cp == _CACHED_CP  # the cache's eval of the position


# ─── (e) guards ───────────────────────────────────────────────────────────────


async def test_game_changed_after_the_read_is_skipped(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await seeder.add_game()
    _freeze(tmp_path, [game_id])
    searcher = FakeSearcher()

    async def concurrent_write() -> None:
        await seeder.set_row(game_id, 3, eval_cp=77)

    searcher.on_first_call = concurrent_write
    code, stats = await _repair(maker, tmp_path, searcher)
    assert code == EXIT_OK and stats.concurrently_changed == 1 and stats.games_written == 0
    rows = await seeder.rows(game_id)
    assert rows[3].eval_cp == 77
    assert rows[_ENTRY_PLY].eval_cp == _CALM_CP and rows[_ENTRY_PLY + 1].best_move is None


async def test_classify_mismatch_rolls_back_and_stops(
    seeder: Seeder,
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    game_id = await seeder.add_game()
    _freeze(tmp_path, [game_id])

    async def no_reclassify(*args: Any, **kwargs: Any) -> bool:
        return False

    monkeypatch.setattr(repair_module, "_classify_and_fill_oracle", no_reclassify)
    code, stats = await _repair(maker, tmp_path, FakeSearcher())
    assert code == EXIT_GATE_TRIPPED
    assert stats.classify_mismatch == 1 and stats.failed_batches == 1
    rows = await seeder.rows(game_id)
    assert rows[_ENTRY_PLY].eval_cp == _CALM_CP and rows[_ENTRY_PLY + 1].best_move is None
    assert not (tmp_path / "dev-all-cursor.json").exists()


async def test_changed_line_state_after_the_read_is_skipped(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """Tier 4 filled the other line while the searches ran: the game is left alone."""
    game_id = await seeder.add_game(defect=False)
    await seeder.add_flaw(game_id, _LINE_FLAW_PLY, missed=[], allowed=None)
    _freeze(tmp_path, [game_id])
    searcher = FakeSearcher()

    async def tier4_fills_allowed() -> None:
        async with maker() as session:
            await session.execute(
                text(
                    "UPDATE game_flaws SET allowed_pv_lines = CAST(:blob AS smallint[])"
                    " WHERE game_id = :game_id AND ply = :ply"
                ),
                {"blob": pack_pv_lines(_REAL_BLOB), "game_id": game_id, "ply": _LINE_FLAW_PLY},
            )
            await session.commit()

    searcher.on_first_call = tier4_fills_allowed
    _code, stats = await _repair(maker, tmp_path, searcher)
    assert stats.concurrently_changed == 1 and stats.games_written == 0
    assert (await seeder.flaw_lines(game_id))[_LINE_FLAW_PLY] == ("empty", "set")
    assert (await seeder.rows(game_id))[_LINE_FLAW_PLY].pv is None


async def test_row_update_never_replaces_a_stored_best_move_or_pv(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession]
) -> None:
    """Claim 7 at the SQL layer, below the plan and the fingerprint: the UPDATE keeps a
    stored best move and a stored pv whatever the plan carries."""
    game_id = await seeder.add_game(defect=False)
    await seeder.set_row(game_id, 5, pv="stored pv")
    stored_best = (await seeder.rows(game_id))[5].best_move
    async with maker() as session:
        await session.execute(
            repair_module._UPDATE_ROWS_SQL,
            {
                "user_ids": [_USER_ID], "game_ids": [game_id], "plies": [5],
                "set_evals": [False], "eval_cps": [999], "eval_mates": [None],
                "best_moves": ["a1a2"], "pvs": ["a1a2 a2a3"],
            },
        )  # fmt: skip
        await session.commit()
    row = (await seeder.rows(game_id))[5]
    assert row.best_move == stored_best and row.pv == "stored pv"
    assert row.eval_cp == _truth_eval(6)  # set_eval false: the eval is not written either


async def test_null_line_sql_touches_only_empty_lines_with_a_node0_pv(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession]
) -> None:
    """Claim 7: a real blob is never NULLed, and a `[]` stays while node 0 has no pv."""
    game_id = await seeder.add_game(defect=False)
    await seeder.add_flaw(game_id, _LINE_FLAW_PLY, missed=[], allowed=_REAL_BLOB)
    await seeder.set_row(game_id, _LINE_FLAW_PLY + 1, pv="node0 pv of the allowed line")
    keys = {"user_ids": [_USER_ID], "game_ids": [game_id], "plies": [_LINE_FLAW_PLY]}
    async with maker() as session:
        for _line_kind, column, offset in repair_module.LINE_COLUMNS:
            await session.execute(repair_module._null_line_sql(column, offset), keys)
        await session.commit()
    # missed: `[]` but node 0 (row 24) has no pv; allowed: node 0 has a pv but a real blob.
    assert (await seeder.flaw_lines(game_id))[_LINE_FLAW_PLY] == ("empty", "set")


async def test_fingerprint_tells_cp_from_mate(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession]
) -> None:
    game_id = await seeder.add_game(defect=False)

    async def fingerprint() -> str:
        async with maker() as session:
            found = await session.execute(repair_module._FINGERPRINT_SQL, {"game_ids": [game_id]})
            return str(found.one().fp)

    await seeder.set_row(game_id, 3, eval_cp=3, eval_mate=None)
    as_cp = await fingerprint()
    await seeder.set_row(game_id, 3, eval_cp=None, eval_mate=3)
    assert await fingerprint() != as_cp


async def test_cursor_of_another_work_list_stops_the_run(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """Review F5: a refrozen list with the old cursor would skip its first games."""
    first = await seeder.add_game()
    await _freeze_and_run(maker, tmp_path, [first])
    second = await seeder.add_game()
    _freeze(tmp_path, [second])
    with pytest.raises(repair_module.CursorMismatch):
        await _repair(maker, tmp_path, FakeSearcher())
    assert (await seeder.rows(second))[_ENTRY_PLY + 1].best_move is None


async def _freeze_and_run(
    maker: async_sessionmaker[AsyncSession], tmp_path: Path, game_ids: Sequence[int]
) -> None:
    _freeze(tmp_path, game_ids)
    code, _stats = await _repair(maker, tmp_path, FakeSearcher())
    assert code == EXIT_OK


# ─── (e2) pipelined batches ───────────────────────────────────────────────────


async def test_pipelined_batches_repair_every_game_in_order(
    seeder: Seeder,
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Batch N+1 is searched while batch N is written; the end state and the cursor are
    those of a serial run."""
    monkeypatch.setattr(repair_module, "GAMES_PER_BATCH", 1)
    game_ids = [await seeder.add_game() for _ in range(4)]
    _freeze(tmp_path, game_ids)
    events: list[str] = []
    real_write = repair_module.write_games

    async def logged_write(*args: Any, **kwargs: Any) -> Any:
        events.append("write start")
        try:
            return await real_write(*args, **kwargs)
        finally:
            events.append("write end")

    class Logging(FakeSearcher):
        async def evaluate_nodes_with_pv(self, board: chess.Board, **kwargs: Any) -> Any:
            events.append("search")
            return await super().evaluate_nodes_with_pv(board, **kwargs)

    monkeypatch.setattr(repair_module, "write_games", logged_write)
    code, stats = await _repair(maker, tmp_path, Logging())
    assert code == EXIT_OK and stats.games_written == 4 and stats.games_done == 4
    for game_id in game_ids:
        _assert_truth(await seeder.rows(game_id))
    assert json.loads((tmp_path / "dev-all-cursor.json").read_text())["index"] == 4
    # Writes never overlap each other, and a write follows the searches of its own batch.
    assert "write start\nwrite start" not in "\n".join(events)
    assert events[0] == "search" and events.count("write start") == 4


async def test_failed_write_stops_before_the_next_batch_is_written(
    seeder: Seeder,
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The write of batch 2 fails while batch 3 is already searched: the cursor stays
    after batch 1 and batch 3 is not written."""
    monkeypatch.setattr(repair_module, "GAMES_PER_BATCH", 1)
    game_ids = [await seeder.add_game() for _ in range(3)]
    _freeze(tmp_path, game_ids)
    real_write = repair_module.write_games
    calls = 0

    async def second_write_fails(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise repair_module.RowCountMismatch
        return await real_write(*args, **kwargs)

    monkeypatch.setattr(repair_module, "write_games", second_write_fails)
    code, stats = await _repair(maker, tmp_path, FakeSearcher())
    assert code == EXIT_GATE_TRIPPED and stats.failed_batches == 1 and calls == 2
    assert json.loads((tmp_path / "dev-all-cursor.json").read_text())["index"] == 1
    _assert_truth(await seeder.rows(game_ids[0]))
    for game_id in game_ids[1:]:
        assert (await seeder.rows(game_id))[_ENTRY_PLY + 1].best_move is None
    # The same command resumes and finishes the rest.
    monkeypatch.setattr(repair_module, "write_games", real_write)
    code, _stats = await _repair(maker, tmp_path, FakeSearcher())
    assert code == EXIT_OK
    for game_id in game_ids:
        _assert_truth(await seeder.rows(game_id))


async def test_script_connections_end_orphaned_transactions(
    test_engine: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tunnel drop mid-write left a prod backend idle in transaction holding the batch's
    advisory locks, and every relaunch failed on the lock timeout. The script's own
    connections ask Postgres to end such a session."""
    url = test_engine.url.render_as_string(hide_password=False)
    monkeypatch.setattr(repair_module, "db_url_for_target", lambda _db: url)
    engine, session_maker = repair_module._open_engine("dev")
    try:
        async with session_maker() as session:
            setting = await session.execute(
                text("SELECT setting FROM pg_settings WHERE name = :name"),
                {"name": "idle_in_transaction_session_timeout"},
            )
            value = setting.scalar_one()
    finally:
        await engine.dispose()
    assert value == str(repair_module.IDLE_IN_TRANSACTION_TIMEOUT_MS)


def test_failed_batch_line_names_the_driver_error(capsys: pytest.CaptureFixture[str]) -> None:
    """The console line carries the driver message, not only "DBAPIError"."""
    orig = Exception("canceling statement due to lock timeout\nCONTEXT: advisory lock")
    exc = DBAPIError("SELECT pg_advisory_xact_lock(1)", None, orig)
    options = repair_module.RunOptions(
        Target("dev", "all", Shard(), Path(".")), False, False, None, None, 0, 1.0
    )
    repair_module._report_failed_batch(exc, options, [1])
    line = capsys.readouterr().out
    assert "DBAPIError: canceling statement due to lock timeout);" in line
    assert "CONTEXT" not in line


# ─── (f) scope ────────────────────────────────────────────────────────────────


async def test_out_of_scope_ids_in_the_list_are_never_written(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """Claim 6 at write time (review F2): a stale or hand-edited list cannot bring a guest
    game, a lichess-eval game or a game from before the window into the repair."""
    now = datetime.now(timezone.utc)
    guest = await seeder.add_game(user_id=_GUEST_USER_ID, is_guest=True)
    lichess = await seeder.add_game(lichess_evals_at=now)
    old = await seeder.add_game(completed_at=datetime(2026, 7, 2, tzinfo=timezone.utc))
    _freeze(tmp_path, [guest, lichess, old])
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher)
    assert code == EXIT_OK and searcher.calls == [] and stats.games_written == 0
    for game_id in (guest, lichess, old):
        assert (await seeder.rows(game_id))[_ENTRY_PLY + 1].best_move is None


async def test_game_leaving_the_scope_after_the_read_is_skipped(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """The daily resweep clears the completion stamp of a holed game mid-run: the game
    has no fingerprint under the lock and is not written."""
    game_id = await seeder.add_game()
    _freeze(tmp_path, [game_id])
    searcher = FakeSearcher()

    async def resweep() -> None:
        async with maker() as session:
            await session.execute(
                update(Game).where(Game.id == game_id).values(full_evals_completed_at=None)
            )
            await session.commit()

    searcher.on_first_call = resweep
    _code, stats = await _repair(maker, tmp_path, searcher)
    assert stats.concurrently_changed == 1 and stats.games_written == 0
    assert (await seeder.rows(game_id))[_ENTRY_PLY + 1].best_move is None


# ─── (g) work list ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────


async def test_work_list_scope_and_shards(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    now = datetime.now(timezone.utc)
    wanted = [await seeder.add_game() for _ in range(6)]
    guest = await seeder.add_game(user_id=_GUEST_USER_ID, is_guest=True)
    lichess = await seeder.add_game(lichess_evals_at=now)
    old = await seeder.add_game(completed_at=datetime(2026, 7, 2, tzinfo=timezone.utc))
    edge = await seeder.add_game(
        completed_at=datetime(2026, 7, 3, tzinfo=timezone.utc) + timedelta(seconds=1)
    )
    async with maker() as session:
        listed = set(await build_work_list(session, Target("dev", "all", Shard(), tmp_path)))
        halves = [
            set(await build_work_list(session, Target("dev", "all", Shard(k, 2), tmp_path)))
            for k in (0, 1)
        ]
    assert set(wanted) <= listed and edge in listed
    assert not {guest, lichess, old} & listed
    assert halves[0].isdisjoint(halves[1]) and halves[0] | halves[1] == listed
    assert Target("dev", "all", Shard(1, 2), tmp_path).path("cursor").name == (
        "dev-all-shard1of2-cursor.json"
    )


# ─── (g) census and check ─────────────────────────────────────────────────────


async def test_census_counts(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    broken = await seeder.add_game()
    lined = await _game_with_empty_missed_line(seeder)
    await seeder.set_row(lined, _CACHED_PLY, best_move=None)
    await seeder.add_cache_row(lined * 1000 + _CACHED_PLY, eval_cp=_CACHED_CP)
    _freeze(tmp_path, [broken, lined])
    totals = await run_census(
        db="dev", session_maker=maker, report_dir=tmp_path, state_dir=tmp_path
    )
    assert totals["games"] == 2 and totals["games_any"] == 2
    assert totals["skipped"] == 2 and totals["skipped_le"] == 1 and totals["skipped_cached"] == 1
    assert totals["games_skipped"] == 2
    # `lined`: the `[]` missed line at ply 24, plus the truth flaw at the entry ply with
    # two NULL lines (rows 22 and 23 carry no pv).
    assert totals["lines"] == 3 and totals["lines_blob_null"] == 2 and totals["lines_mate"] == 0
    assert totals["node0_searches"] == 3 and totals["gap"] == 0
    assert list(tmp_path.glob("census-*.md"))


async def test_check_passes_on_repaired_rows_and_fails_on_stale_ones(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await seeder.add_game()
    control_id = await seeder.add_game(defect=False)
    await seeder.add_flaw(control_id, _LINE_FLAW_PLY, missed=_REAL_BLOB, allowed=_REAL_BLOB)
    async with maker() as session:  # close the control game's open entry-flaw lines
        await session.execute(
            text(
                "UPDATE game_flaws SET missed_pv_lines = CAST('{1,NULL,NULL}' AS smallint[]),"
                " allowed_pv_lines = CAST('{1,NULL,NULL}' AS smallint[]) WHERE game_id = :game_id"
            ),
            {"game_id": control_id},
        )
        await session.commit()
    _freeze(tmp_path, [game_id, control_id])
    shared: dict[str, Any] = {
        "db": "dev", "session_maker": maker, "report_dir": tmp_path, "state_dir": tmp_path,
    }  # fmt: skip

    assert await run_check(**shared, snapshot=True) == EXIT_OK
    assert list(json.loads((tmp_path / "dev-all-control.json").read_text())) == [str(control_id)]
    await _repair(maker, tmp_path, FakeSearcher())
    assert await run_check(**shared, pool=FakeSearcher()) == EXIT_OK

    # A stale row in the log: its stored eval sits with its own position, not the next.
    stale_id = await seeder.add_game()
    (tmp_path / "dev-all-repaired-rows.txt").write_text(f"{stale_id} {_ENTRY_PLY}\n")
    assert await run_check(**shared, pool=FakeSearcher()) == EXIT_GATE_TRIPPED

    # A control game that changed.
    (tmp_path / "dev-all-repaired-rows.txt").write_text(f"{game_id} {_ENTRY_PLY}\n")
    await seeder.set_row(control_id, 5, eval_cp=99)
    assert await run_check(**shared, pool=FakeSearcher()) == EXIT_GATE_TRIPPED


# ─── (h) residue selector (DATA-GAPS #28) ─────────────────────────────────────

_Q = _ENTRY_PLY + 1  # the skipped position after the entry move
_RESIDUE_TAG = "dev-all-residue"


async def _residue_game(seeder: Seeder, *, defect: bool = True) -> int:
    """The #28 state: the lease skipped position Q (row Q-1 keeps the entry eval), then
    Phase 252 D-02 gave row Q the line's first move and pv, erasing the D-11 marker. The
    move at Q carries a flaw (its lines are real blobs, so no line work is pending)."""
    game_id = await seeder.add_game(defect=defect)
    await seeder.set_row(game_id, _Q, best_move=_truth_best(_Q), pv=_line(_BOARDS[_Q]))
    await seeder.add_flaw(game_id, _Q, missed=_REAL_BLOB, allowed=_REAL_BLOB)
    return game_id


@pytest.fixture
def residue_reaches_q(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixture's entry is past the opening region; move the residue ply limit to Q."""
    monkeypatch.setattr(repair_module, "RESIDUE_MAX_PLY", _Q)


@pytest.mark.usefixtures("residue_reaches_q")
async def test_default_selector_cannot_see_the_residue(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """The premise of #28: with the marker gone, the 2026-12 run left the stale eval."""
    game_id = await _residue_game(seeder)
    _freeze(tmp_path, [game_id])
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher)
    assert code == EXIT_OK and searcher.calls == [] and stats.candidate_games == 0
    assert (await seeder.rows(game_id))[_ENTRY_PLY].eval_cp == _truth_eval(_ENTRY_PLY)


@pytest.mark.usefixtures("residue_reaches_q")
async def test_residue_repair_restores_the_truth(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await _residue_game(seeder)
    _freeze(tmp_path, [game_id], _RESIDUE_TAG)
    shared: dict[str, Any] = {
        "db": "dev", "session_maker": maker, "report_dir": tmp_path, "state_dir": tmp_path,
        "selector": "residue",
    }  # fmt: skip
    assert await run_check(**shared, snapshot=True) == EXIT_OK
    # The residue candidate is no control game.
    assert json.loads((tmp_path / f"{_RESIDUE_TAG}-control.json").read_text()) == {}
    searcher = FakeSearcher()

    code, stats = await _repair(maker, tmp_path, searcher, selector="residue")

    assert code == EXIT_OK
    assert (_Q, None) in searcher.calls
    _assert_truth(await seeder.rows(game_id))
    # The entry move's flaw comes back and the one booked on the next move goes.
    assert set(await seeder.flaw_lines(game_id)) == {_ENTRY_PLY}
    assert stats.skipped_positions == 1 and stats.eval_rows_changed == 1
    assert stats.flaws_added == 1 and stats.flaws_removed == 1
    logged = (tmp_path / f"{_RESIDUE_TAG}-repaired-rows.txt").read_text().split()
    assert logged == [str(game_id), str(_ENTRY_PLY)]
    assert list(tmp_path.glob(f"repair-full-{_RESIDUE_TAG}-*.md"))
    assert not (tmp_path / "dev-all-cursor.json").exists()  # the 2026-12 state is untouched

    assert await run_check(**shared, pool=FakeSearcher()) == EXIT_OK

    # Repaired, row Q-1 no longer sits next to row Q-2's eval: a second run finds nothing.
    (tmp_path / f"{_RESIDUE_TAG}-cursor.json").unlink()
    again = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, again, selector="residue")
    assert code == EXIT_OK and again.calls == [] and stats.candidate_games == 0


@pytest.mark.usefixtures("residue_reaches_q")
async def test_residue_leaves_an_entry_whose_eval_moved(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    """A correct entry row after a swinging move is far from the row before: not selected."""
    game_id = await _residue_game(seeder, defect=False)
    _freeze(tmp_path, [game_id], _RESIDUE_TAG)
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher, selector="residue")
    assert code == EXIT_OK and searcher.calls == [] and stats.candidate_games == 0


async def test_residue_stops_at_its_ply_limit(
    seeder: Seeder,
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At the real limit (ply 20) the fixture's Q = 23 is out of reach, in SQL and Python."""
    assert _Q > repair_module.RESIDUE_MAX_PLY
    game_id = await _residue_game(seeder)
    _freeze(tmp_path, [game_id], _RESIDUE_TAG)
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher, selector="residue")
    assert code == EXIT_OK and searcher.calls == [] and stats.candidate_games == 0
    # The Python rule on its own (the SQL above only narrows to candidate games).
    rows = await seeder.rows(game_id)
    flaw = repair_module.StoredFlaw(_Q, 2, "set", "set")
    work = repair_module.GameWork(
        await seeder.game(game_id), [rows[p] for p in sorted(rows)], {_Q: flaw}, ""
    )
    assert repair_module._residue_plies(work) == set()
    monkeypatch.setattr(repair_module, "RESIDUE_MAX_PLY", _Q)
    assert repair_module._residue_plies(work) == {_Q}


@pytest.mark.usefixtures("residue_reaches_q")
async def test_residue_census_counts(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    residue = await _residue_game(seeder)
    clean = await _residue_game(seeder, defect=False)
    _freeze(tmp_path, [residue, clean], _RESIDUE_TAG)
    totals = await run_census(
        db="dev", session_maker=maker, report_dir=tmp_path, state_dir=tmp_path,
        selector="residue",
    )  # fmt: skip
    assert totals == {"games": 2, "games_residue": 1, "positions": 1}
    assert list(tmp_path.glob(f"census-{_RESIDUE_TAG}-*.md"))


async def test_residue_work_list_ends_at_the_forward_fix(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    fix = repair_module.FORWARD_FIX_AT
    before = await seeder.add_game(completed_at=fix - timedelta(seconds=1))
    after = await seeder.add_game(completed_at=fix)
    residue_target = Target("dev", "all", Shard(), tmp_path, "residue")
    async with maker() as session:
        residue = set(await build_work_list(session, residue_target))
        skipped = set(await build_work_list(session, Target("dev", "all", Shard(), tmp_path)))
    assert before in residue and after not in residue
    assert {before, after} <= skipped
    assert residue_target.path("cursor").name == "dev-all-residue-cursor.json"


@pytest.mark.usefixtures("residue_reaches_q")
async def test_residue_takes_the_opening_cache_answer(
    seeder: Seeder,
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every prod residue position sits in the opening region, where the cache answers."""
    monkeypatch.setattr(repair_module, "DEDUP_MAX_PLY", _Q)
    game_id = await _residue_game(seeder)
    await seeder.add_cache_row(
        game_id * 1000 + _Q, eval_cp=_truth_eval(_Q), best_move=_truth_best(_Q),
        pv=_line(_BOARDS[_Q]),
    )  # fmt: skip
    _freeze(tmp_path, [game_id], _RESIDUE_TAG)
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher, selector="residue")
    assert code == EXIT_OK and stats.cache_filled == 1
    assert _Q not in [position for position, _ in searcher.calls]
    _assert_truth(await seeder.rows(game_id))


@pytest.mark.usefixtures("residue_reaches_q")
async def test_residue_needs_an_entry_row(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await _residue_game(seeder)
    await seeder.set_row(game_id, _ENTRY_PLY, phase=_PHASE_OPENING)  # row Q-1 is no entry
    _freeze(tmp_path, [game_id], _RESIDUE_TAG)
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher, selector="residue")
    assert code == EXIT_OK and searcher.calls == [] and stats.candidate_games == 0


@pytest.mark.usefixtures("residue_reaches_q")
@pytest.mark.parametrize(("gap", "selected"), [(15, True), (16, False)])
async def test_residue_eval_gap_boundary(
    seeder: Seeder,
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    gap: int,
    selected: bool,
) -> None:
    game_id = await _residue_game(seeder)
    await seeder.set_row(game_id, _ENTRY_PLY - 1, eval_cp=_truth_eval(_ENTRY_PLY) + gap)
    _freeze(tmp_path, [game_id], _RESIDUE_TAG)
    searcher = FakeSearcher()
    code, stats = await _repair(maker, tmp_path, searcher, selector="residue")
    assert code == EXIT_OK
    assert ((_Q, None) in searcher.calls) is selected
    assert stats.candidate_games == int(selected)


@pytest.mark.usefixtures("residue_reaches_q")
@pytest.mark.parametrize(("stored", "written"), [(-390, False), (-371, False), (-370, True)])
async def test_residue_keeps_an_eval_within_noise(
    seeder: Seeder,
    maker: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    stored: int,
    written: bool,
) -> None:
    """A selected row whose fresh eval (-400) is within RESIDUE_MIN_EVAL_CHANGE_CP of the
    stored one was a quiet move, not a stale row: nothing is written, nothing re-graded."""
    assert repair_module.RESIDUE_MIN_EVAL_CHANGE_CP == 30
    game_id = await _residue_game(seeder)
    await seeder.set_row(game_id, _ENTRY_PLY - 1, eval_cp=stored)
    await seeder.set_row(game_id, _ENTRY_PLY, eval_cp=stored)
    _freeze(tmp_path, [game_id], _RESIDUE_TAG)
    code, stats = await _repair(maker, tmp_path, FakeSearcher(), selector="residue")
    assert code == EXIT_OK and stats.skipped_positions == 1
    entry_eval = (await seeder.rows(game_id))[_ENTRY_PLY].eval_cp
    assert entry_eval == (_truth_eval(_Q) if written else stored)
    assert stats.residue_within_noise == int(not written)
    assert stats.eval_rows_changed == int(written)
    log = tmp_path / f"{_RESIDUE_TAG}-repaired-rows.txt"
    assert log.exists() is written


@pytest.mark.usefixtures("residue_reaches_q")
async def test_residue_pv_never_contradicts_the_kept_best_move(
    seeder: Seeder, maker: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    game_id = await _residue_game(seeder)
    other = next(m.uci() for m in _BOARDS[_Q].legal_moves if m.uci() != _truth_best(_Q))
    await seeder.set_row(game_id, _Q, best_move=other, pv=None)
    _freeze(tmp_path, [game_id], _RESIDUE_TAG)
    code, _ = await _repair(maker, tmp_path, FakeSearcher(), selector="residue")
    assert code == EXIT_OK
    row_q = (await seeder.rows(game_id))[_Q]
    # The fresh search's pv (headed by the truth best move) is refused; the node-0 search
    # of the new entry flaw's allowed line, pinned to the kept move, gives the pv instead.
    assert row_q.best_move == other and row_q.pv is not None
    assert row_q.pv.split()[0] == other
