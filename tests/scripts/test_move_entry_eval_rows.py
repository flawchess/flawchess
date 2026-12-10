"""Phase 281 row move (scripts/move_entry_eval_rows.py, AC-9).

Pure tests pin the plan per layout; DB tests run the real pass with its lock and
re-read, including a game the full pass stamps between the script's read and write.
"""

from __future__ import annotations

import datetime
import io
from collections.abc import Mapping
from typing import Any

import chess
import chess.engine
import chess.pgn
import pytest
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import tests.test_eval_pipeline_ground_truth as gt
from app.models.game import Game
from app.models.game_position import GamePosition
from app.models.user import User
from scripts.move_entry_eval_rows import NO_EVAL, Eval, Row, plan_game, run, GameState
from scripts.repair_lease_skips import Shard
from tests.test_eval_worker_endpoints import _delete_games, _insert_game

_TEST_USER_ID: int = 99283
_N_ROWS: int = 31  # plies 0..30, the final position included
_PHASE_MIDDLEGAME: int = 1
_PHASE_ENDGAME: int = 2
_ROOK: int = 3


def _layout_rows(
    mg_entry: int, span_start: int | None, filled: Mapping[int, int], n_rows: int = _N_ROWS
) -> dict[int, Row]:
    """Rows of a game with a middlegame from ``mg_entry`` and one rook span from
    ``span_start`` to the end; ``filled`` maps ply -> eval_cp."""
    rows: dict[int, Row] = {}
    for ply in range(n_rows):
        in_span = span_start is not None and ply >= span_start
        phase = _PHASE_ENDGAME if in_span else (_PHASE_MIDDLEGAME if ply >= mg_entry else 0)
        rows[ply] = Row(phase, _ROOK if in_span else None, (filled.get(ply), None))
    return rows


def _engine(rows: dict[int, Row]) -> GameState:
    return GameState(1, 1, lichess=False, full_stamped=False, pgn=None, rows=rows)


def _apply(rows: Mapping[int, Row], writes: Mapping[int, Eval]) -> dict[int, Row]:
    return {p: Row(r.phase, r.endgame_class, writes.get(p, r.ev)) for p, r in rows.items()}


def _cp(writes: Mapping[int, Eval]) -> dict[int, int | None]:
    return {p: ev[0] for p, ev in writes.items()}


# ─── Engine games ─────────────────────────────────────────────────────────────


def test_old_layout_shifts_and_second_plan_is_already_new() -> None:
    rows = _layout_rows(12, 22, {12: 40, 22: -90})
    plan = plan_game(_engine(rows))
    assert plan.bucket == "shift"
    assert _cp(plan.writes) == {11: 40, 12: None, 21: -90, 22: None}
    assert not plan.requeue
    assert plan_game(_engine(_apply(rows, plan.writes))).bucket == "already_new"


def test_adjacent_entries_shift_from_old_values() -> None:
    """Entries 20 (middlegame) and 21 (rook span): row 20 holds position 20's eval and
    must end on row 19 while row 21's value lands on row 20, not the other way round."""
    rows = _layout_rows(20, 21, {20: 55, 21: 66})
    plan = plan_game(_engine(rows))
    assert plan.bucket == "shift"
    assert _cp(plan.writes) == {19: 55, 20: 66, 21: None}
    assert plan_game(_engine(_apply(rows, plan.writes))).bucket == "already_new"


def test_adjacent_entries_only_first_row_filled_is_undecidable() -> None:
    """E = {20, 21}, only row 20 filled: old layout with entry 21 failed, or new layout
    with entry 20 failed. Cleared and handed back to the entry pass (D-15)."""
    plan = plan_game(_engine(_layout_rows(20, 21, {20: 55})))
    assert plan.bucket == "undecidable"
    assert plan.writes == {20: NO_EVAL}
    assert plan.requeue


def test_shift_into_an_ambiguous_state_is_cleared_instead() -> None:
    """Only row 21 filled reads as old, but its shift would leave row 20 alone, which the
    second run could not decide: cleared now so a second run changes nothing."""
    plan = plan_game(_engine(_layout_rows(20, 21, {21: 66})))
    assert plan.bucket == "undecidable"
    assert plan.writes == {21: NO_EVAL}


def test_new_layout_is_untouched() -> None:
    plan = plan_game(_engine(_layout_rows(12, 22, {11: 40, 21: -90})))
    assert plan.bucket == "already_new"
    assert not plan.writes


def test_old_and_new_rows_together_are_undecidable() -> None:
    plan = plan_game(_engine(_layout_rows(12, 22, {11: 40, 22: -90})))
    assert plan.bucket == "undecidable"
    assert plan.writes == {11: NO_EVAL, 22: NO_EVAL}


def test_half_finished_clears_entry_rows_only() -> None:
    rows = _layout_rows(12, 22, {5: 10, 6: 12, 11: 40, 12: 41, 30: 900})
    plan = plan_game(_engine(rows))
    assert plan.bucket == "half_finished"
    assert plan.writes == {11: NO_EVAL, 12: NO_EVAL}
    assert plan.requeue


def test_ply_zero_entry_value_is_dropped() -> None:
    """Custom start already in the middlegame: entry ply 0 has no row (D-03)."""
    rows = _layout_rows(0, 22, {0: 30, 22: -90})
    plan = plan_game(_engine(rows))
    assert plan.bucket == "shift"
    assert _cp(plan.writes) == {0: None, 21: -90, 22: None}


def test_no_evals_and_stamped_games_are_skipped() -> None:
    assert plan_game(_engine(_layout_rows(12, 22, {}))).bucket == "no_evals"
    stamped = GameState(1, 1, False, True, None, _layout_rows(12, 22, {12: 1}))
    assert plan_game(stamped).bucket == "not_in_scope"


# ─── Lichess games ────────────────────────────────────────────────────────────


def _lichess_pgn(missing: set[int], value: Mapping[int, int]) -> str:
    """The ground-truth game with a `%eval` on every move except ``missing``."""
    game = chess.pgn.read_game(io.StringIO(gt._PGN))
    assert game is not None
    for ply, node in enumerate(game.mainline()):
        if ply not in missing:
            node.set_eval(chess.engine.PovScore(chess.engine.Cp(value[ply]), chess.WHITE))
    return str(game)


def _lichess_case(
    missing: set[int], entry_rows: Mapping[int, int], mg_entry: int = 12, span: int | None = 22
) -> tuple[str, dict[int, Row]]:
    pgn_value = {p: 100 + p for p in range(gt._PLY_COUNT)}
    filled = {p: v for p, v in pgn_value.items() if p not in missing} | dict(entry_rows)
    return _lichess_pgn(missing, pgn_value), _layout_rows(mg_entry, span, filled)


def _lichess(pgn: str, rows: dict[int, Row]) -> GameState:
    return GameState(1, 1, lichess=True, full_stamped=True, pgn=pgn, rows=rows)


def test_lichess_entry_row_is_dropped_when_previous_row_is_lichess() -> None:
    """Move 12 has no %eval; the old entry pass put position 12's eval on row 12. Row 11
    holds lichess's eval of position 12 already: row 12's value is a duplicate (D-16)."""
    pgn, rows = _lichess_case({12}, {12: 7})
    plan = plan_game(_lichess(pgn, rows))
    assert plan.bucket == "lichess_fixed"
    assert _cp(plan.writes) == {12: None}
    assert plan_game(_lichess(pgn, _apply(rows, plan.writes))).bucket == "lichess_clean"


def test_lichess_entry_value_moves_when_previous_row_is_empty() -> None:
    pgn, rows = _lichess_case({21, 22}, {22: 7})
    plan = plan_game(_lichess(pgn, rows))
    assert plan.bucket == "lichess_fixed"
    assert _cp(plan.writes) == {21: 7, 22: None}
    assert not plan.requeue, "an unambiguous fix keeps its stamp"
    assert plan_game(_lichess(pgn, _apply(rows, plan.writes))).bucket == "lichess_clean"


def test_lichess_adjacent_fix_reads_as_ambiguous_on_the_second_plan() -> None:
    """Entries 20 and 21 without %eval, row 19 lichess's: row 20 ends up holding
    position 21's eval, which both layouts explain. The second plan skips it."""
    pgn, rows = _lichess_case({20, 21}, {20: 7, 21: 8}, mg_entry=20, span=21)
    plan = plan_game(_lichess(pgn, rows))
    assert plan.bucket == "lichess_fixed"
    assert _cp(plan.writes) == {20: 8, 21: None}
    assert plan.requeue, "re-stamped under the new code, so --old-code-until skips it"
    second = plan_game(_lichess(pgn, _apply(rows, plan.writes)))
    assert second.bucket == "lichess_ambiguous"
    assert not second.writes
    restamped = _lichess_at(pgn, _apply(rows, plan.writes), _AFTER_DEPLOY)
    assert plan_game(restamped, _DEPLOY).bucket == "lichess_ambiguous"


_DEPLOY = datetime.datetime(2026, 12, 11, 9, tzinfo=datetime.timezone.utc)
_BEFORE_DEPLOY = _DEPLOY - datetime.timedelta(days=30)
_AFTER_DEPLOY = _DEPLOY + datetime.timedelta(hours=1)


def _lichess_at(pgn: str, rows: dict[int, Row], stamp: datetime.datetime | None) -> GameState:
    return GameState(
        1, 1, lichess=True, full_stamped=True, pgn=pgn, rows=rows, evals_completed_at=stamp
    )


def test_lichess_ambiguous_game_only_the_old_code_wrote_is_cleared() -> None:
    """Review finding (2026-12-10): middlegame entry at 20, endgame island at 21, moves 19
    and 20 without %eval, move 21 with one. The old pass put position 20's eval on row 20
    and skipped entry 21 (row 21 is lichess's). Both layouts explain {20}, and the new
    readers would take row 20 as position 21's eval. Stamped before the new code went
    live, only the old reading is possible: cleared and re-queued."""
    pgn, rows = _lichess_case({19, 20}, {20: 7}, mg_entry=20, span=21)
    assert plan_game(_lichess(pgn, rows)).bucket == "lichess_ambiguous", "no cutoff: skipped"
    assert plan_game(_lichess_at(pgn, rows, _AFTER_DEPLOY), _DEPLOY).bucket == "lichess_ambiguous"
    assert plan_game(_lichess_at(pgn, rows, None), _DEPLOY).bucket == "lichess_ambiguous"
    plan = plan_game(_lichess_at(pgn, rows, _BEFORE_DEPLOY), _DEPLOY)
    assert plan.bucket == "lichess_ambiguous_old"
    assert _cp(plan.writes) == {20: None}
    assert plan.requeue
    cleared = _apply(rows, plan.writes)
    assert plan_game(_lichess_at(pgn, cleared, None), _DEPLOY).bucket == "lichess_clean"


def test_lichess_rows_with_pgn_evals_are_never_written() -> None:
    pgn, rows = _lichess_case(set(), {})
    assert plan_game(_lichess(pgn, rows)).bucket == "lichess_clean"


def test_lichess_game_rewritten_by_our_engine_is_skipped() -> None:
    """Benchmark homogenization: our engine overwrote every row of a lichess game."""
    pgn, _ = _lichess_case({12}, {})
    rows = _layout_rows(12, 22, {p: -p for p in range(gt._PLY_COUNT)})
    assert plan_game(_lichess(pgn, rows)).bucket == "lichess_engine_rows"


# ─── DB runs ──────────────────────────────────────────────────────────────────


@pytest_asyncio.fixture(scope="module")
async def session_maker(test_engine: Any) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest_asyncio.fixture(scope="module")
async def user_id(session_maker: async_sessionmaker[AsyncSession]) -> int:
    async with session_maker() as session:
        existing = await session.execute(select(User).where(User.id == _TEST_USER_ID))
        if existing.unique().scalar_one_or_none() is None:
            session.add(
                User(
                    id=_TEST_USER_ID,
                    email=f"entry-move-{_TEST_USER_ID}@example.com",
                    hashed_password="fakehash",
                    is_active=True,
                    is_superuser=False,
                    is_verified=True,
                )
            )
            await session.commit()
    return _TEST_USER_ID


async def _seed(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    rows: Mapping[int, Row],
    *,
    pgn: str = gt._PGN,
    lichess: bool = False,
) -> int:
    now = datetime.datetime.now(datetime.timezone.utc)
    game_id = await _insert_game(
        session_maker,
        user_id,
        pgn=pgn,
        evals_completed_at=now,
        full_evals_completed_at=now if lichess else None,
        lichess_evals_at=now if lichess else None,
    )
    async with session_maker() as session:
        for ply, row in rows.items():
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    full_hash=281_900_000 + game_id * 100 + ply,
                    white_hash=0,
                    black_hash=0,
                    phase=row.phase,
                    endgame_class=row.endgame_class,
                    eval_cp=row.ev[0],
                    eval_mate=row.ev[1],
                )
            )
        await session.commit()
    return game_id


async def _stored(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> tuple[dict[int, int | None], datetime.datetime | None]:
    async with session_maker() as session:
        rows = (
            await session.execute(
                select(GamePosition.ply, GamePosition.eval_cp).where(
                    GamePosition.game_id == game_id
                )
            )
        ).all()
        stamp = (
            await session.execute(select(Game.evals_completed_at).where(Game.id == game_id))
        ).scalar_one()
    return {p: cp for p, cp in rows}, stamp


@pytest.mark.asyncio
async def test_run_moves_rows_and_second_run_changes_nothing(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    pgn, lichess_rows = _lichess_case({21, 22}, {22: 7})
    ids = [
        await _seed(session_maker, user_id, _layout_rows(20, 21, {20: 55, 21: 66})),
        await _seed(session_maker, user_id, _layout_rows(20, 21, {20: 55})),
        await _seed(session_maker, user_id, _layout_rows(12, 22, {11: 40, 21: -90})),
        await _seed(session_maker, user_id, lichess_rows, pgn=pgn, lichess=True),
    ]
    shifted, undecidable, new_layout, lichess = ids
    try:
        dry = await run(session_maker, dry_run=True, only_ids=ids)
        assert (await _stored(session_maker, shifted))[0][20] == 55, "dry run wrote"
        assert dry.counts["written"] == 0

        first = await run(session_maker, dry_run=False, only_ids=ids)
        assert first.counts["shift"] == 1
        assert first.counts["undecidable"] == 1
        assert first.counts["already_new"] == 1
        assert first.counts["lichess_fixed"] == 1
        assert first.counts["written"] == 3
        assert first.counts["rows_written"] == dry.counts["rows_planned"] == 3 + 1 + 2
        assert first.lichess_written == [lichess]

        rows, stamp = await _stored(session_maker, shifted)
        assert (rows[19], rows[20], rows[21]) == (55, 66, None)
        assert stamp is not None
        rows, stamp = await _stored(session_maker, undecidable)
        assert rows[20] is None and stamp is None, "cleared and back in the entry lease"
        rows, _ = await _stored(session_maker, lichess)
        assert (rows[20], rows[21], rows[22], rows[23]) == (120, 7, None, 123)

        second = await run(session_maker, dry_run=False, only_ids=ids)
        assert second.counts["rows_planned"] == 0
        assert second.counts["written"] == 0
    finally:
        await _delete_games(session_maker, ids)


@pytest.mark.asyncio
async def test_old_code_until_clears_ambiguous_games_once(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """Prod run with --old-code-until: the ambiguous old-layout game is cleared and
    re-queued, the adjacent fix re-queued; once the entry pass re-stamps both under the
    new code, a second run writes nothing."""
    deploy = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)
    amb_pgn, amb_rows = _lichess_case({19, 20}, {20: 7}, mg_entry=20, span=21)
    fix_pgn, fix_rows = _lichess_case({20, 21}, {20: 7, 21: 8}, mg_entry=20, span=21)
    ids = [
        await _seed(session_maker, user_id, amb_rows, pgn=amb_pgn, lichess=True),
        await _seed(session_maker, user_id, fix_rows, pgn=fix_pgn, lichess=True),
    ]
    ambiguous, fixed = ids
    try:
        first = await run(session_maker, dry_run=False, only_ids=ids, old_code_until=deploy)
        assert first.counts["lichess_ambiguous_old"] == 1
        assert first.counts["lichess_fixed"] == 1
        assert sorted(first.requeued) == sorted(ids)
        assert sorted(first.lichess_written) == sorted(ids)
        rows, stamp = await _stored(session_maker, ambiguous)
        assert rows[20] is None and stamp is None
        rows, stamp = await _stored(session_maker, fixed)
        assert (rows[20], rows[21]) == (8, None) and stamp is None

        # The entry pass under the new code: row 19 = position 20, row 20 = position 21.
        async with session_maker() as session:
            for gid in ids:
                for ply, cp in ((19, 19_020), (20, 19_021)):
                    await session.execute(
                        update(GamePosition)
                        .where(GamePosition.game_id == gid, GamePosition.ply == ply)
                        .where(GamePosition.eval_cp.is_(None))
                        .values(eval_cp=cp)
                    )
            await session.execute(
                update(Game)
                .where(Game.id.in_(ids))
                .values(evals_completed_at=deploy + datetime.timedelta(minutes=5))
            )
            await session.commit()

        second = await run(session_maker, dry_run=False, only_ids=ids, old_code_until=deploy)
        assert second.counts["lichess_clean"] == 1, "refilled rows 19 and 20: the new layout"
        assert second.counts["lichess_ambiguous"] == 1, "the fix: re-stamped, left alone"
        assert second.counts["rows_planned"] == 0
        assert second.counts["written"] == 0
    finally:
        await _delete_games(session_maker, ids)


@pytest.mark.asyncio
async def test_game_stamped_between_read_and_write_is_left_alone(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """D-14: the full pass completes the game after the script read it. Under the lock
    the script sees the stamp, plans again and skips; the full pass's rows stay."""
    game_id = await _seed(session_maker, user_id, _layout_rows(12, 22, {12: 40, 22: -90}))
    full_pass_rows = {p: 1000 + p for p in range(_N_ROWS - 1)}

    async def full_pass_completes(pending: list[int]) -> None:
        assert pending == [game_id]
        async with session_maker() as session:
            for ply, cp in full_pass_rows.items():
                await session.execute(
                    update(GamePosition)
                    .where(GamePosition.game_id == game_id, GamePosition.ply == ply)
                    .values(eval_cp=cp)
                )
            await session.execute(
                update(Game)
                .where(Game.id == game_id)
                .values(full_evals_completed_at=datetime.datetime.now(datetime.timezone.utc))
            )
            await session.commit()

    try:
        result = await run(
            session_maker, dry_run=False, only_ids=[game_id], before_write=full_pass_completes
        )
        assert result.counts["shift"] == 1
        assert result.counts["changed_under_lock"] == 1
        assert result.counts["written"] == 0
        rows, _ = await _stored(session_maker, game_id)
        assert {p: rows[p] for p in full_pass_rows} == full_pass_rows
    finally:
        await _delete_games(session_maker, [game_id])


@pytest.mark.asyncio
async def test_shards_split_the_games_without_overlap(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    ids = [
        await _seed(session_maker, user_id, _layout_rows(12, 22, {12: 40, 22: -90}))
        for _ in range(6)
    ]
    try:
        halves = [
            await run(session_maker, dry_run=True, only_ids=ids, shard=Shard(k, 2))
            for k in range(2)
        ]
        assert [h.counts["shift"] for h in halves] == [
            sum(1 for gid in ids if Shard(k, 2).holds(gid)) for k in range(2)
        ]
        assert sum(h.counts["games_scanned"] for h in halves) == len(ids)
        assert all(h.last_id == max(ids) for h in halves)
    finally:
        await _delete_games(session_maker, ids)


def test_half_finished_game_refilled_in_the_new_layout_is_left_alone() -> None:
    """Review 2026-12-10: after a clear and the entry pass's refill of rows 11 and 21,
    the half-finished branch cleared them again on every run."""
    refilled = _layout_rows(12, 22, {5: 10, 6: 12, 11: 40, 21: -90, 30: 900})
    plan = plan_game(_engine(refilled))
    assert plan.bucket == "half_finished_already_new"
    assert not plan.writes and not plan.requeue


async def _seed_truth_game(
    session_maker: async_sessionmaker[AsyncSession], user_id: int, filled: Mapping[int, int]
) -> int:
    """The ground-truth game (entries 12, 22, 26) with evals on the rows of ``filled``."""
    rows = {}
    for ply in range(gt._PLY_COUNT + 1):
        phase, endgame_class = gt._row_phase(min(ply, gt._PLY_COUNT - 1))
        rows[ply] = Row(phase, endgame_class, (filled.get(ply), None))
    return await _seed(session_maker, user_id, rows)


@pytest.mark.asyncio
async def test_script_entry_pass_script_converges(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """A half-finished game: the first run clears its entry rows and re-queues it, the
    real entry pass refills the rows before the entries, the second run writes nothing."""
    from app.services.eval_entry import _apply_entry_eval_results, _collect_eval_targets_from_db

    full_pass_rows = {p: 20 + p for p in range(6)}
    old_entry_rows = {p: -300 - p for p in gt._ENTRY_PLIES}
    game_id = await _seed_truth_game(session_maker, user_id, full_pass_rows | old_entry_rows)
    try:
        first = await run(session_maker, dry_run=False, only_ids=[game_id])
        assert first.counts["half_finished"] == 1
        assert first.requeued == [game_id]
        rows, stamp = await _stored(session_maker, game_id)
        assert stamp is None
        assert all(rows[p] is None for p in gt._ENTRY_PLIES)

        async with session_maker() as session:
            targets = await _collect_eval_targets_from_db(session, [game_id], {game_id: gt._PGN})
        assert sorted(t.ply for t in targets) == sorted(gt._ENTRY_PLIES)
        async with session_maker() as session:
            await _apply_entry_eval_results(session, targets, [(55, None) for _ in targets])
            await session.commit()
        rows, _ = await _stored(session_maker, game_id)
        assert {p: rows[p] for p in gt._ENTRY_EVAL_ROWS} == dict.fromkeys(gt._ENTRY_EVAL_ROWS, 55)

        second = await run(session_maker, dry_run=False, only_ids=[game_id])
        assert second.counts["half_finished_already_new"] == 1
        assert second.counts["rows_planned"] == 0
        assert second.counts["written"] == 0
        assert (await _stored(session_maker, game_id))[0] == rows
    finally:
        await _delete_games(session_maker, [game_id])
