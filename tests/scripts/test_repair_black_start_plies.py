"""scripts/repair_black_start_plies.py (Phase 293, AC-3, DATA-GAPS #35).

The repaired game must end up as a fresh import and analysis of the same game would: the tests
import one game with the old numbering, repair it, analyse it again with the fake engine of the
pipeline test, and compare every column with the same game imported with the fix in place.
"""

from __future__ import annotations

import datetime
from typing import Any

import chess
import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.services.zobrist as zobrist_module
from app.models.drill_item import DrillItem
from app.models.eval_jobs import TIER_REPAIR, EvalJob
from app.models.game import Game
from app.models.game_best_move import GameBestMove
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.user import User
from scripts.repair_black_start_plies import GameReport, find_games, format_report, run
from tests.test_black_to_move_pipeline import (
    _PLIES,
    _WHITE_TO_MOVE_FEN,
    _chesscom_game,
    _clean_up,
    _entry_pass,
    _fake_engines,
    _full_round,
    _import_game,
    _mirror_move,
    _pgn,
    _played_moves,
    session_maker,  # noqa: F401  (fixture)
    user_id,  # noqa: F401  (fixture)
)

# Two copies of one game differ in these by nature.
_IDENTITY_COLUMNS = frozenset({"id", "game_id", "platform_game_id", "platform_url", "imported_at"})

Maker = async_sessionmaker[AsyncSession]

_LONG_AGO = datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC)


def _comparable(row: sa.RowMapping) -> dict[str, Any]:
    """Every column but the identity ones. Of a timestamp only whether it is set counts."""
    return {
        key: value is not None if isinstance(value, datetime.datetime) else value
        for key, value in row.items()
        if key not in _IDENTITY_COLUMNS
    }


async def _snapshot(maker: Maker, game_id: int) -> dict[str, Any]:
    async with maker() as session:
        # Table columns, not entities: some line columns are deferred on the models.
        game = await session.execute(sa.select(*Game.__table__.c).where(Game.id == game_id))
        rows: dict[str, Any] = {"game": _comparable(game.mappings().one())}
        for model in (GamePosition, GameFlaw, GameBestMove):
            found = await session.execute(
                sa.select(*model.__table__.c).where(model.game_id == game_id).order_by(model.ply)
            )
            rows[model.__tablename__] = [_comparable(r) for r in found.mappings().all()]
    return rows


def _black_start_pgn() -> str:
    return _pgn(
        chess.Board(_WHITE_TO_MOVE_FEN).mirror(), [_mirror_move(m) for m in _played_moves()]
    )


async def _import(
    maker: Maker, owner_id: int, name: str, monkeypatch: pytest.MonkeyPatch, *, old: bool
) -> int:
    """Import the Black-to-move game, with the numbering before the fix when `old`."""
    with monkeypatch.context() as patch:
        if old:
            patch.setattr(zobrist_module, "first_ply", lambda board: 0)
        raw = _chesscom_game(_black_start_pgn(), name, user_is_white=False)
        return await _import_game(maker, owner_id, raw)


async def _set(maker: Maker, game_id: int, **columns: Any) -> None:
    async with maker() as session:
        await session.execute(sa.update(Game).where(Game.id == game_id).values(**columns))
        await session.commit()


async def _jobs(maker: Maker, game_id: int) -> list[tuple[int, str]]:
    async with maker() as session:
        rows = await session.execute(
            sa.select(EvalJob.tier, EvalJob.status).where(EvalJob.game_id == game_id)
        )
        return [(tier, status) for tier, status in rows.all()]


async def _hashes(maker: Maker, game_ids: list[int]) -> list[int]:
    async with maker() as session:
        return list(
            (
                await session.scalars(
                    sa.select(GamePosition.full_hash).where(GamePosition.game_id.in_(game_ids))
                )
            ).all()
        )


@pytest.mark.asyncio
async def test_repair_equals_a_fresh_import_and_analysis(
    monkeypatch: pytest.MonkeyPatch,
    session_maker: Maker,  # noqa: F811
    user_id: int,  # noqa: F811
) -> None:
    _fake_engines(monkeypatch, session_maker)
    game_ids: list[int] = []
    try:
        fresh = await _import(session_maker, user_id, "repair-293-fresh", monkeypatch, old=False)
        game_ids.append(fresh)
        fresh_import = await _snapshot(session_maker, fresh)
        await _entry_pass(session_maker, fresh, _black_start_pgn())
        await _full_round(monkeypatch, fresh, user_id)
        fresh_analysis = await _snapshot(session_maker, fresh)

        old = await _import(session_maker, user_id, "repair-293-old", monkeypatch, old=True)
        game_ids.append(old)
        await _entry_pass(session_maker, old, _black_start_pgn())
        await _full_round(monkeypatch, old, user_id)
        just_done = await run(session_maker, [old], write=True)
        assert just_done[0].outcome == "SKIPPED: analysis running, run again later"
        await _set(session_maker, old, full_evals_completed_at=_LONG_AGO)
        await _set(session_maker, old, best_moves_completed_at=_LONG_AGO)
        broken = await _snapshot(session_maker, old)
        assert broken["game"]["full_evals_completed_at"], "premise: analysed before the repair"
        assert broken["game_positions"][0]["ply"] == 0, "premise: the old numbering"
        assert broken["game_flaws"] != fresh_analysis["game_flaws"], "premise: wrong flaws"
        async with session_maker() as session:
            found = await find_games(session)
        assert old in found and fresh not in found

        dry = await run(session_maker, [old], write=False)
        assert (dry[0].outcome, dry[0].positions) == ("repaired", _PLIES + 1)
        assert dry[0].flaws_removed == len(broken["game_flaws"])
        assert await _snapshot(session_maker, old) == broken, "a dry run changes nothing"
        assert await _jobs(session_maker, old) == []

        written = await run(session_maker, [old], write=True)
        assert written == dry
        assert await _snapshot(session_maker, old) == fresh_import
        assert await _jobs(session_maker, old) == [(TIER_REPAIR, "pending")]

        again = await run(session_maker, [old, fresh], write=True)
        assert [r.outcome for r in again] == ["already numbered from 1"] * 2
        assert await _snapshot(session_maker, old) == fresh_import
        assert await _snapshot(session_maker, fresh) == fresh_analysis

        await _entry_pass(session_maker, old, _black_start_pgn())
        await _full_round(monkeypatch, old, user_id)
        assert await _snapshot(session_maker, old) == fresh_analysis
    finally:
        await _clean_up(session_maker, game_ids, await _hashes(session_maker, game_ids))


@pytest.mark.asyncio
async def test_games_it_leaves_alone(
    monkeypatch: pytest.MonkeyPatch,
    session_maker: Maker,  # noqa: F811
    user_id: int,  # noqa: F811
) -> None:
    game_ids = [
        await _import(session_maker, user_id, f"repair-293-{name}", monkeypatch, old=True)
        for name in (
            "lichess",
            "puzzle",
            "running",
            "not-analysed",
            "just-analysed",
            "no-best-moves",
            "entry-lease",
            "pgn",
            "guest",
        )
    ]
    (
        lichess,
        puzzle,
        running,
        not_analysed,
        just_analysed,
        no_best_moves,
        entry_lease,
        pgn,
        guest,
    ) = game_ids
    left_alone = game_ids[:-1]
    now = datetime.datetime.now(datetime.UTC)
    try:
        async with session_maker() as session:
            session.add(
                DrillItem(user_id=user_id, game_id=puzzle, ply=3, due_date=datetime.date.today())
            )
            session.add(EvalJob(tier=1, user_id=user_id, game_id=running, status="leased"))
            await session.execute(
                sa.update(GamePosition)
                .where(GamePosition.game_id == pgn, GamePosition.ply == 2)
                .values(move_san="a3")
            )
            await session.commit()
        for game_id in left_alone:
            await _set(session_maker, game_id, full_evals_completed_at=_LONG_AGO)
            await _set(session_maker, game_id, best_moves_completed_at=_LONG_AGO)
        await _set(session_maker, lichess, lichess_evals_at=now)
        # A worker can hold these four without a queue job. Its results come back by ply.
        await _set(session_maker, not_analysed, full_evals_completed_at=None)
        await _set(session_maker, just_analysed, full_evals_completed_at=now)
        await _set(session_maker, no_best_moves, best_moves_completed_at=None)
        lease_end = now + datetime.timedelta(minutes=5)
        await _set(session_maker, entry_lease, entry_eval_lease_expiry=lease_end)
        before = [await _snapshot(session_maker, g) for g in left_alone]
        reports = await run(session_maker, left_alone, write=True)
        assert [r.outcome for r in reports] == [
            "SKIPPED: has lichess evals",
            "SKIPPED: a Train puzzle points at it",
            *["SKIPPED: analysis running, run again later"] * 5,
            "SKIPPED: stored rows differ from the PGN",
        ]
        assert [await _snapshot(session_maker, g) for g in left_alone] == before

        # A guest's game is renumbered, but no automatic lane may analyse it.
        async with session_maker() as session:
            await session.execute(sa.update(User).where(User.id == user_id).values(is_guest=True))
            await session.commit()
        report = (await run(session_maker, [guest], write=True))[0]
        assert (report.outcome, report.queued) == ("repaired", False)
        assert await _jobs(session_maker, guest) == []
    finally:
        async with session_maker() as session:
            await session.execute(sa.update(User).where(User.id == user_id).values(is_guest=False))
            await session.commit()
        await _clean_up(session_maker, game_ids, [])


def test_report_counts_the_outcomes_and_names_a_dry_run() -> None:
    reports = [
        GameReport(1, "repaired", positions=41, flaws_removed=2, queued=True),
        GameReport(2, "repaired", positions=10),
        GameReport(3, "SKIPPED: has lichess evals"),
    ]
    text = format_report(reports, write=False)
    assert "    2  repaired  (e.g. 1, 2)" in text
    assert "positions rebuilt 51, flaw rows removed 2" in text
    assert "queued for analysis 1" in text and "DRY RUN" in text
    assert "DRY RUN" not in format_report(reports, write=True)
