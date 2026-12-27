"""Tests for scripts/repair_terminal_lines.py (Phase 274, incident #23, AC-6).

A lichess-eval game whose last move is a flaw: the final row (no move) has no pv and the
flaw's allowed line is `[]`. The repair must write the final row's pv, NULL the `[]` line
for tier 4, refresh blobs_completed_at, and change nothing else. Out of scope: engine
games, guests, a game-over final board, a game whose final row got a pv between the read
and the write.

Every non-guest Game inserted here is deleted in a finally block (eval-lottery isolation).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import chess
import pytest
import pytest_asyncio
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.pv_lines import PvNode, pack_pv_lines
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.user import User
from scripts.repair_terminal_lines import RepairStats, run_repair
from scripts.repair_short_lines import EXIT_GATE_TRIPPED, EXIT_OK

_USER_ID = 274_100

# Black's last move 3...Nf6?? allows 4. Qxf7#; the game ends there, not in checkmate.
_PGN = "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 1-0"
_SANS = ("e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6")
# Fool's mate: the last move mates, the final board is game-over.
_MATE_PGN = "1. f3 e5 2. g4 Qh4# 0-1"
_MATE_SANS = ("f3", "e5", "g4", "Qh4#")
_EVALS: tuple[int | None, ...] = (30, 30, 20, 30, 30, None)
_REAL_BLOB: list[PvNode] = [PvNode(b=10, bm=None, s=None, sm=None, su="")]
_PV = "h5f7"


class FakeSearcher:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0
        self.before_answer: Any = None

    async def evaluate_nodes_with_pv(
        self,
        board: chess.Board,
        *,
        timeout_s: float | None = None,
        root_moves: Sequence[chess.Move] | None = None,
    ) -> tuple[int | None, int | None, str | None, str | None]:
        self.calls += 1
        assert root_moves is None, "the final row has no best move to pin"
        if self.before_answer is not None:
            await self.before_answer()
        if self.fail:
            return None, None, None, None
        move = (
            _PV
            if chess.Move.from_uci(_PV) in board.legal_moves
            else next(iter(board.legal_moves)).uci()
        )
        return None, 1, move, move


class Seeder:
    def __init__(self, maker: async_sessionmaker[AsyncSession]) -> None:
        self.maker = maker
        self.game_ids: list[int] = []
        self.user_ids: list[int] = []

    async def _ensure_user(self, session: AsyncSession, user_id: int, is_guest: bool) -> None:
        found = await session.execute(select(User).where(User.id == user_id))
        if found.unique().scalar_one_or_none() is None:
            session.add(
                User(
                    id=user_id,
                    email=f"terminal-repair-{user_id}@example.com",
                    hashed_password="x",
                    is_guest=is_guest,
                )
            )
            await session.flush()
            self.user_ids.append(user_id)

    async def add_game(
        self,
        *,
        lichess: bool = True,
        is_guest: bool = False,
        pgn: str = _PGN,
        sans: Sequence[str] = _SANS,
        allowed: list[Any] | None = None,
        missed: list[Any] | None = None,
        final_pv: str | None = None,
    ) -> int:
        """A completed game with a flaw on its last move and the final row (no move)."""
        user_id = _USER_ID + (1 if is_guest else 0)
        now = datetime.now(timezone.utc)
        async with self.maker() as session:
            await self._ensure_user(session, user_id, is_guest)
            game = Game(
                user_id=user_id,
                platform="lichess",
                platform_game_id=str(uuid.uuid4()),
                platform_url="https://lichess.org/terminal-repair-test",
                pgn=pgn,
                result="1-0",
                user_color="white",
                rated=True,
                is_computer_game=False,
                played_at=now,
                ply_count=len(sans),
                evals_completed_at=now,
                full_evals_completed_at=now,
                full_pv_completed_at=now,
                blobs_completed_at=now,
                lichess_evals_at=now if lichess else None,
            )
            session.add(game)
            await session.flush()
            game_id = int(game.id)
            self.game_ids.append(game_id)
            for ply in range(len(sans) + 1):
                played = ply < len(sans)
                session.add(
                    GamePosition(
                        user_id=user_id, game_id=game_id, ply=ply,
                        full_hash=game_id * 1000 + ply, white_hash=0, black_hash=0, phase=0,
                        move_san=sans[ply] if played else None,
                        eval_cp=_EVALS[ply] if played and ply < len(_EVALS) else None,
                        eval_mate=1 if played and ply == len(sans) - 1 else None,
                        best_move=None, pv=None if played else final_pv,
                    )
                )  # fmt: skip
            flaw_ply = len(sans) - 1
            session.add(
                GameFlaw(
                    user_id=user_id, game_id=game_id, ply=flaw_ply, severity=2, tempo=None,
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
                        {"blob": pack_pv_lines(blob), "game_id": game_id, "ply": flaw_ply},
                    )
            await session.commit()
        return game_id

    async def rows(self, game_id: int) -> dict[int, tuple[Any, ...]]:
        async with self.maker() as session:
            found = await session.execute(
                select(
                    GamePosition.ply, GamePosition.eval_cp, GamePosition.eval_mate,
                    GamePosition.best_move, GamePosition.pv,
                ).where(GamePosition.game_id == game_id)
            )  # fmt: skip
            return {int(r[0]): tuple(r[1:]) for r in found}

    async def allowed_line(self, game_id: int) -> str:
        async with self.maker() as session:
            found = await session.execute(
                text(
                    "SELECT CASE WHEN allowed_pv_lines IS NULL THEN 'null'"
                    " ELSE allowed_pv_lines::text END FROM game_flaws WHERE game_id = :g"
                ),
                {"g": game_id},
            )
            return str(found.scalar_one())

    async def blobs_completed_at(self, game_id: int) -> datetime | None:
        async with self.maker() as session:
            return await session.scalar(select(Game.blobs_completed_at).where(Game.id == game_id))

    async def set_final_pv(self, game_id: int, pv: str) -> None:
        async with self.maker() as session:
            await session.execute(
                update(GamePosition)
                .where(GamePosition.game_id == game_id, GamePosition.move_san.is_(None))
                .values(pv=pv)
            )
            await session.commit()

    async def cleanup(self) -> None:
        async with self.maker() as session:
            if self.game_ids:
                await session.execute(delete(Game).where(Game.id.in_(self.game_ids)))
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


async def _repair(
    seeder: Seeder, tmp_path: Path, searcher: FakeSearcher, game_ids: Sequence[int], **kw: Any
) -> tuple[int, RepairStats]:
    stats = RepairStats()
    code = await run_repair(
        db="dev", session_maker=seeder.maker, pool=searcher, report_dir=tmp_path,
        stats_out=stats, game_ids=game_ids, **kw,
    )  # fmt: skip
    return code, stats


@pytest.mark.asyncio
async def test_repair_writes_final_pv_and_hands_the_line_to_tier_4(
    seeder: Seeder, tmp_path: Path
) -> None:
    game_id = await seeder.add_game(allowed=[], missed=_REAL_BLOB)
    before = await seeder.rows(game_id)

    code, stats = await _repair(seeder, tmp_path, FakeSearcher(), [game_id])

    assert code == EXIT_OK
    after = await seeder.rows(game_id)
    final_ply = len(_SANS)
    assert after[final_ply] == (None, None, None, _PV), "pv only: no eval, no best move"
    assert {p: r for p, r in after.items() if p != final_ply} == {
        p: r for p, r in before.items() if p != final_ply
    }, "no other row changes"
    assert await seeder.allowed_line(game_id) == "null"
    assert await seeder.blobs_completed_at(game_id) is None, "the game goes back to tier 4"
    assert (stats.pvs_written, stats.lines_nulled) == (1, 1)

    _code, again = await _repair(seeder, tmp_path, FakeSearcher(), [game_id])
    assert again.games == 0, "a second run finds nothing left"


@pytest.mark.asyncio
async def test_null_line_gets_the_pv_and_stays_null(seeder: Seeder, tmp_path: Path) -> None:
    game_id = await seeder.add_game(allowed=None, missed=_REAL_BLOB)
    _code, stats = await _repair(seeder, tmp_path, FakeSearcher(), [game_id])
    assert (await seeder.rows(game_id))[len(_SANS)][3] == _PV
    assert await seeder.allowed_line(game_id) == "null"
    assert (stats.pvs_written, stats.lines_nulled) == (1, 0)


@pytest.mark.asyncio
async def test_out_of_scope_games_are_never_listed(seeder: Seeder, tmp_path: Path) -> None:
    engine_game = await seeder.add_game(lichess=False, allowed=[])
    guest_game = await seeder.add_game(is_guest=True, allowed=[])
    has_pv = await seeder.add_game(allowed=[], final_pv="d1d2")
    real_line = await seeder.add_game(allowed=_REAL_BLOB)
    searcher = FakeSearcher()

    _code, stats = await _repair(
        seeder, tmp_path, searcher, [engine_game, guest_game, has_pv, real_line]
    )

    assert stats.games == 0 and searcher.calls == 0
    assert await seeder.allowed_line(engine_game) == "{}"


@pytest.mark.asyncio
async def test_game_over_final_board_is_skipped(seeder: Seeder, tmp_path: Path) -> None:
    game_id = await seeder.add_game(pgn=_MATE_PGN, sans=_MATE_SANS, allowed=[])
    searcher = FakeSearcher()
    _code, stats = await _repair(seeder, tmp_path, searcher, [game_id])
    assert (stats.games, stats.game_over, searcher.calls) == (1, 1, 0)
    assert await seeder.allowed_line(game_id) == "{}"


@pytest.mark.asyncio
async def test_dry_run_writes_nothing(seeder: Seeder, tmp_path: Path) -> None:
    game_id = await seeder.add_game(allowed=[])
    _code, stats = await _repair(seeder, tmp_path, FakeSearcher(), [game_id], dry_run=True)
    assert (stats.pvs_written, stats.lines_nulled) == (1, 1), "counted, not written"
    assert (await seeder.rows(game_id))[len(_SANS)][3] is None
    assert await seeder.allowed_line(game_id) == "{}"


@pytest.mark.asyncio
async def test_failed_search_writes_nothing_and_trips_the_gate(
    seeder: Seeder, tmp_path: Path
) -> None:
    game_id = await seeder.add_game(allowed=[])
    searcher = FakeSearcher(fail=True)
    code, stats = await _repair(seeder, tmp_path, searcher, [game_id])
    assert code == EXIT_GATE_TRIPPED
    assert searcher.calls == 2, "one retry"
    assert stats.failed_searches == 1 and stats.pvs_written == 0
    assert await seeder.allowed_line(game_id) == "{}"


@pytest.mark.asyncio
async def test_final_row_filled_after_the_read_is_left_alone(
    seeder: Seeder, tmp_path: Path
) -> None:
    game_id = await seeder.add_game(allowed=[])
    searcher = FakeSearcher()

    async def _reanalysis_wins() -> None:
        if searcher.calls == 1:
            await seeder.set_final_pv(game_id, "c4f7")

    searcher.before_answer = _reanalysis_wins
    _code, stats = await _repair(seeder, tmp_path, searcher, [game_id])

    assert stats.concurrently_filled == 1 and stats.pvs_written == 0
    assert (await seeder.rows(game_id))[len(_SANS)][3] == "c4f7"
    assert await seeder.allowed_line(game_id) == "{}", "not this run's line to hand over"


# ─── Tier 4 end to end and the relink pass (#24) ──────────────────────────────


async def _tier4_allowed_line(
    seeder: Seeder, monkeypatch: pytest.MonkeyPatch, game_id: int, flaw_ply: int
) -> str:
    """Run tier 4 (lease + submit, fake engine) on the game; return the allowed line."""
    import app.services.eval_apply as eval_apply_module
    from app.schemas.eval_remote import FlawBlobSubmitEval

    monkeypatch.setattr(eval_apply_module, "async_session_maker", seeder.maker)
    lease, sentinels = await eval_apply_module._build_flaw_blob_lease_positions(game_id)
    assert (flaw_ply, "allowed") not in sentinels
    outcome = await eval_apply_module.apply_flaw_blob_results(
        game_id,
        [
            FlawBlobSubmitEval(
                token=p.token, best_cp=None, best_mate=1, second_cp=0, second_mate=None,
                second_uci=None,
            )
            for p in lease
        ],
    )  # fmt: skip
    assert outcome.status == "applied"
    return await seeder.allowed_line(game_id)


@pytest.mark.asyncio
async def test_tier_4_builds_the_line_after_the_search_pass(
    seeder: Seeder, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding 1: the repair is only done once tier 4 turns the NULL line into a
    real one. Before the `_replay_board_at_ply` fix tier 4 wrote `[]` again."""
    game_id = await seeder.add_game(allowed=[], missed=_REAL_BLOB)
    await _repair(seeder, tmp_path, FakeSearcher(), [game_id])
    line = await _tier4_allowed_line(seeder, monkeypatch, game_id, len(_SANS) - 1)
    assert line not in ("{}", "null"), line
    assert line.startswith("{20001,"), "node 0 is a mate in 1"


@pytest.mark.asyncio
async def test_relink_nulls_empty_lines_with_a_stored_final_pv(
    seeder: Seeder, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#24: an engine game whose final row holds a walkable pv but whose line is `[]`."""
    game_id = await seeder.add_game(lichess=False, allowed=[], missed=_REAL_BLOB, final_pv=_PV)
    before = await seeder.rows(game_id)

    code, stats = await _repair(seeder, tmp_path, FakeSearcher(), [game_id], pass_="relink")

    assert code == EXIT_OK
    assert (stats.games, stats.searched, stats.lines_nulled) == (1, 0, 1)
    assert await seeder.rows(game_id) == before, "relink writes no row"
    assert await seeder.allowed_line(game_id) == "null"
    assert await seeder.blobs_completed_at(game_id) is None
    line = await _tier4_allowed_line(seeder, monkeypatch, game_id, len(_SANS) - 1)
    assert line not in ("{}", "null"), line


@pytest.mark.asyncio
async def test_relink_skips_unwalkable_pv_game_over_and_dry_run(
    seeder: Seeder, tmp_path: Path
) -> None:
    unwalkable = await seeder.add_game(allowed=[], final_pv="a1a8")  # not a legal move
    mate = await seeder.add_game(pgn=_MATE_PGN, sans=_MATE_SANS, allowed=[], final_pv="e1f2")
    _code, stats = await _repair(
        seeder, tmp_path, FakeSearcher(), [unwalkable, mate], pass_="relink"
    )
    assert (stats.games, stats.unwalkable, stats.game_over, stats.lines_nulled) == (2, 1, 1, 0)
    assert await seeder.allowed_line(unwalkable) == "{}"

    walkable = await seeder.add_game(allowed=[], final_pv=_PV)
    _code, dry = await _repair(
        seeder, tmp_path, FakeSearcher(), [walkable], pass_="relink", dry_run=True
    )
    assert dry.lines_nulled == 1
    assert await seeder.allowed_line(walkable) == "{}", "a dry run writes nothing"


@pytest.mark.asyncio
async def test_a_mid_game_row_without_a_move_is_not_the_final_row(
    seeder: Seeder, tmp_path: Path
) -> None:
    """Review finding 4: a row whose SAN failed at import has no move either."""
    game_id = await seeder.add_game(allowed=[])
    async with seeder.maker() as session:
        await session.execute(
            update(GamePosition)
            .where(GamePosition.game_id == game_id, GamePosition.ply == len(_SANS) - 1)
            .values(move_san=None)
        )
        await session.execute(
            text("UPDATE game_flaws SET ply = :p WHERE game_id = :g"),
            {"p": len(_SANS) - 2, "g": game_id},
        )
        await session.commit()
    _code, stats = await _repair(seeder, tmp_path, FakeSearcher(), [game_id])
    assert stats.games == 0


@pytest.mark.asyncio
async def test_search_pass_is_refused_on_the_benchmark(seeder: Seeder, tmp_path: Path) -> None:
    """Review finding 4: homogenized benchmark games carry lichess_evals_at."""
    with pytest.raises(SystemExit):
        await run_repair(
            db="benchmark", pass_="search", session_maker=seeder.maker, pool=FakeSearcher(),
            report_dir=tmp_path,
        )  # fmt: skip
