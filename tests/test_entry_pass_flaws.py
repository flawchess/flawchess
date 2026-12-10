"""Entry-pass flaw classification on the stored post-move layout (Phase 281, AC-6).

The entry pass classifies flaws only for games that reach the 90% eval-coverage gate with
the rows it wrote, in practice lichess-eval games whose PGN lacks a few `%eval`s. This runs
the real entry pass (`_collect_eval_targets_from_db` -> `_apply_entry_eval_results` ->
`_classify_and_insert_flaws`) over the ground-truth game of
`tests/test_eval_pipeline_ground_truth.py`, seeded as a lichess import would store it
(row k holds the eval of position k+1), and compares the stored flaws with
`classify_game_flaws` on the rows the pass should leave:

- complete: no `%eval` missing. No target, flaws = the truth's flaws (same as before
  Phase 281: the old pass had no target either).
- entry eval missing: row P-1 is empty (no `%eval` on move P-1). The pass stores the eval of
  entry position P there, so the rows and the flaws equal the truth. Before Phase 281 the
  pass tested row P, found it filled and left the gap.
- move P's eval missing: row P is empty, row P-1 holds lichess's eval of P. The pass has
  nothing to fill and the flaws are those of the game with that gap. Before Phase 281 it
  wrote the eval of position P into row P (DATA-GAPS #30), so the classifier saw no change
  over move P and graded move P+1 from position P's eval.
"""

from __future__ import annotations

import datetime
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import tests.test_eval_pipeline_ground_truth as gt
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.user import User
from app.repositories.game_flaws_repository import flaw_record_to_row
from app.services.eval_entry import (
    _apply_entry_eval_results,
    _classify_and_insert_flaws,
    _collect_eval_targets_from_db,
)
from app.services.flaws_service import classify_game_flaws
from tests.test_eval_worker_endpoints import _delete_games, _insert_game

_TEST_USER_ID: int = 99281
_FLAW_KEYS: tuple[str, ...] = (
    "ply",
    "severity",
    "phase",
    "is_miss",
    "is_lucky",
    "is_reversed",
    "is_squandered",
)
_MG_ENTRY: int = gt._MIDDLEGAME_ENTRY_PLY


def _truth_row_eval(ply: int) -> int | None:
    """Row k holds the eval of position k+1; the final row (no move) holds none."""
    return None if ply == gt._PLY_COUNT else gt._TRUTH.eval_cp(ply + 1)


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
                    email=f"entry-flaws-{_TEST_USER_ID}@example.com",
                    hashed_password="fakehash",
                    is_active=True,
                    is_superuser=False,
                    is_verified=True,
                )
            )
            await session.commit()
    return _TEST_USER_ID


async def _seed_lichess_game(
    session_maker: async_sessionmaker[AsyncSession], user_id: int, gaps: frozenset[int]
) -> int:
    """The ground-truth game with lichess-style post-move evals, minus the rows in ``gaps``."""
    game_id = await _insert_game(
        session_maker,
        user_id,
        pgn=gt._PGN,
        evals_completed_at=None,
        lichess_evals_at=datetime.datetime.now(datetime.timezone.utc),
    )
    async with session_maker() as session:
        for ply in range(gt._PLY_COUNT + 1):
            phase, endgame_class = gt._row_phase(min(ply, gt._PLY_COUNT - 1))
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    full_hash=281_600_000 + game_id * 100 + ply,
                    white_hash=0,
                    black_hash=0,
                    phase=phase,
                    endgame_class=endgame_class,
                    eval_cp=None if ply in gaps else _truth_row_eval(ply),
                )
            )
        await session.commit()
    return game_id


async def _run_entry_pass(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> set[int]:
    async with session_maker() as session:
        targets = await _collect_eval_targets_from_db(session, [game_id], {game_id: gt._PGN})
    results: list[tuple[int | None, int | None]] = [
        (gt._fake_eval_cp(t.board.fen()), None) for t in targets
    ]
    async with session_maker() as session:
        await _apply_entry_eval_results(session, targets, results)
        await _classify_and_insert_flaws(session, [game_id])
        await session.commit()
    return {t.ply for t in targets}


async def _stored(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> tuple[Game, dict[int, int | None], set[tuple[Any, ...]]]:
    async with session_maker() as session:
        game = await session.get(Game, game_id)
        rows = (
            await session.execute(
                select(GamePosition.ply, GamePosition.eval_cp).where(
                    GamePosition.game_id == game_id
                )
            )
        ).all()
        flaws = (
            await session.execute(select(GameFlaw).where(GameFlaw.game_id == game_id))
        ).scalars()
        flaw_keys = {tuple(getattr(f, k) for k in _FLAW_KEYS) for f in flaws}
    assert game is not None
    return game, {ply: cp for ply, cp in rows}, flaw_keys


def _expected_flaws(game: Game, row_evals: dict[int, int | None]) -> set[tuple[Any, ...]]:
    """classify_game_flaws on in-memory rows carrying ``row_evals``, as stored flaw keys."""
    positions = []
    for ply in sorted(row_evals):
        phase, endgame_class = gt._row_phase(min(ply, gt._PLY_COUNT - 1))
        positions.append(
            GamePosition(
                user_id=game.user_id,
                game_id=game.id,
                ply=ply,
                full_hash=0,
                white_hash=0,
                black_hash=0,
                phase=phase,
                endgame_class=endgame_class,
                eval_cp=row_evals[ply],
            )
        )
    result = classify_game_flaws(game, positions)
    assert isinstance(result, list), "premise: the expected rows pass the coverage gate"
    rows = [flaw_record_to_row(user_id=game.user_id, game_id=game.id, flaw=f) for f in result]
    return {tuple(r[k] for k in _FLAW_KEYS) for r in rows}


_TRUTH_ROWS: dict[int, int | None] = {p: _truth_row_eval(p) for p in range(gt._PLY_COUNT + 1)}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("case", "gaps", "expected_targets", "expected_rows"),
    [
        ("complete", frozenset(), set(), _TRUTH_ROWS),
        ("entry_eval_missing", frozenset({_MG_ENTRY - 1}), {_MG_ENTRY}, _TRUTH_ROWS),
        (
            "move_p_eval_missing",
            frozenset({_MG_ENTRY}),
            set(),
            {**_TRUTH_ROWS, _MG_ENTRY: None},
        ),
    ],
)
async def test_entry_pass_flaws_on_lichess_game(
    case: str,
    gaps: frozenset[int],
    expected_targets: set[int],
    expected_rows: dict[int, int | None],
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
) -> None:
    game_id = await _seed_lichess_game(session_maker, user_id, gaps)
    try:
        targets = await _run_entry_pass(session_maker, game_id)
        game, rows, flaws = await _stored(session_maker, game_id)

        assert targets == expected_targets, case
        assert rows == expected_rows, f"{case}: stored rows differ from the expected layout"
        expected = _expected_flaws(game, expected_rows)
        assert expected, "premise: the fake evals produce flaws, or the comparison is empty"
        assert flaws == expected, f"{case}: stored flaws differ from classify_game_flaws"
        if expected_rows == _TRUTH_ROWS:
            assert flaws == _expected_flaws(game, _TRUTH_ROWS)
    finally:
        await _delete_games(session_maker, [game_id])


@pytest.mark.asyncio
async def test_entry_pass_never_overwrites_a_filled_row(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """A row the full pass (or lichess) filled between collection and write keeps its eval."""
    game_id = await _seed_lichess_game(session_maker, user_id, frozenset({_MG_ENTRY - 1}))
    try:
        async with session_maker() as session:
            targets = await _collect_eval_targets_from_db(session, [game_id], {game_id: gt._PGN})
        assert [t.ply for t in targets] == [_MG_ENTRY]
        async with session_maker() as session:
            await session.execute(
                update(GamePosition)
                .where(GamePosition.game_id == game_id, GamePosition.ply == _MG_ENTRY - 1)
                .values(eval_cp=4242)
            )
            await session.commit()
        async with session_maker() as session:
            await _apply_entry_eval_results(session, targets, [(-17, None)])
            await session.commit()
        _game, rows, _flaws = await _stored(session_maker, game_id)
        assert rows[_MG_ENTRY - 1] == 4242
        assert rows[_MG_ENTRY] == _truth_row_eval(_MG_ENTRY)
    finally:
        await _delete_games(session_maker, [game_id])
