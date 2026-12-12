"""`scripts/threat_check/fill_pool.py` with a stub grader (Phase 282 D-17, AC-11).

The script fills the shared pool per rating cell: it samples candidate blunders of registered
users' games, keeps the ones of the cell, builds windows with the app's builder and stores them.
Here the engine is a stub and the session maker is the test database's; the seed games are
lichess blitz games, whose pinned Elo is the raw rating, in cells no other test seeds.
"""

from __future__ import annotations

import random

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.threat_check import (
    ThreatCheckAnchorRejection,
    ThreatCheckSession,
    ThreatCheckWindow,
)
from app.repositories.threat_check_repository import NewWindow
from app.services.threat_check_rules import (
    POOL_FILL_CELL_TARGET,
    POOL_FILL_CELL_WIDTH,
    POOL_FILL_MAX_ELO,
    POOL_FILL_MIN_ELO,
    THREAT_CHECK_SIZE_MAX,
    THREAT_RULES_VERSION,
    pool_fill_cells,
)
from scripts.threat_check import fill_pool
from scripts.threat_check.fill_pool import CellReport
from tests.threat_check_api import (
    BASE,
    Q_THREAT,
    Ctx,
    Scheduled,
    StubGrader,
    api_client,
    count,
    set_train_settings,
)
from tests.threat_check_seed import SEED_UCIS, insert_windows, new_window, set_refutation_pv

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("scheduled", "clock")]

_ANCHOR = 30
_REFUTATION = SEED_UCIS[_ANCHOR + 1]
_CELL = (2400, 2500)
_CELL_ELO = 2450
# The test database is small: one sample of every game.
_ALL_GAMES = (100.0,)


def _maker(ctx: Ctx) -> fill_pool.SessionMaker:
    return async_sessionmaker(ctx.test_engine, expire_on_commit=False)


async def _candidate_games(
    ctx: Ctx, owner_id: int, games: int, *, rating: int = _CELL_ELO
) -> list[int]:
    """`games` games of `owner_id` with one blunder each whose refutation the stub confirms."""
    game_ids = []
    for _ in range(games):
        game_id = await ctx.game(owner_id, blunder_ply=_ANCHOR, rating=rating)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=_ANCHOR + 1, pv=_REFUTATION)
        game_ids.append(game_id)
    return game_ids


def _confirming() -> StubGrader:
    return StubGrader({_ANCHOR: _REFUTATION})


async def _fill(
    ctx: Ctx,
    *,
    execute: bool = True,
    target: int = 2,
    cell: tuple[int, int] = _CELL,
    grader: type[StubGrader] | None = None,
    workers: int = 2,
) -> CellReport:
    reports = await fill_pool.fill(
        session_maker=_maker(ctx),
        new_grader=(lambda: StubGrader({})) if grader is None and not execute else _confirming,
        execute=execute,
        cells=[cell],
        target=target,
        workers=workers,
        percents=_ALL_GAMES,
        rng=random.Random(1),
        log=lambda _line: None,
    )
    assert len(reports) == 1
    return reports[0]


def _pool_of(game_ids: list[int]) -> tuple[object, ...]:
    return (
        ThreatCheckWindow.game_id.in_(game_ids),
        ThreatCheckWindow.prepared_for_user_id.is_(None),
    )


async def test_a_dry_run_reports_the_gap_and_writes_nothing(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-dry")
    game_ids = await _candidate_games(ctx, stranger_id, 3)
    report = await _fill(ctx, execute=False)
    assert (report.stock, report.short, report.sampled) == (0, 2, 3)
    assert (report.built, report.searches, report.rejected) == (0, 0, 0)
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(game_ids)) == 0
    assert (
        await count(
            ctx.test_engine,
            ThreatCheckAnchorRejection,
            ThreatCheckAnchorRejection.game_id.in_(game_ids),
        )
        == 0
    )


async def test_an_executing_run_fills_the_cell_to_its_target(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-run")
    game_ids = await _candidate_games(ctx, stranger_id, 4)
    report = await _fill(ctx, target=2)
    assert report.built == 2 and report.short == 0 and not report.gave_up
    stored = _pool_of(game_ids)
    assert await count(ctx.test_engine, ThreatCheckWindow, *stored) == 2
    # Pool windows of the cell, graded under the rules of this checkout.
    assert (
        await count(
            ctx.test_engine,
            ThreatCheckWindow,
            *stored,
            ThreatCheckWindow.responder_elo == _CELL_ELO,
            ThreatCheckWindow.rules_version == THREAT_RULES_VERSION,
            ThreatCheckWindow.kind == "anchored",
        )
        == 2
    )
    assert fill_pool.exit_code_for([report], execute=True) == fill_pool.EXIT_OK


async def test_a_second_run_finds_the_cell_full_and_builds_nothing(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-again")
    game_ids = await _candidate_games(ctx, stranger_id, 4)
    await _fill(ctx, target=2)
    again = await _fill(ctx, target=2)
    assert (again.stock, again.built, again.rounds, again.searches) == (2, 0, 0, 0)
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(game_ids)) == 2
    # A higher target continues from the stock.
    more = await _fill(ctx, target=3)
    assert more.stock == 2 and more.built == 1
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(game_ids)) == 3


async def test_only_games_of_the_cell_are_used(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-cell")
    # Inside the raw prefilter of the cell (2400 - 500), outside the cell itself.
    outside = await _candidate_games(ctx, stranger_id, 2, rating=2250)
    inside = await _candidate_games(ctx, stranger_id, 1)
    report = await _fill(ctx, target=3)
    assert report.built == 1 and report.gave_up
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(inside)) == 1
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(outside)) == 0
    # The cell is still short: an executing run says so with its exit code.
    assert fill_pool.exit_code_for([report], execute=True) == fill_pool.EXIT_CELL_SHORT
    assert fill_pool.exit_code_for([report], execute=False) == fill_pool.EXIT_OK


async def test_a_guests_games_never_become_pool_windows(ctx: Ctx) -> None:
    guest_id, _ = await ctx.user("tc-fill-guest", guest=True)
    game_ids = await _candidate_games(ctx, guest_id, 2)
    report = await _fill(ctx, target=1)
    assert report.built == 0 and report.gave_up
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(game_ids)) == 0


async def test_the_top_cell_takes_the_clamped_ratings(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-top")
    # 2700 is pinned to the ladder's top, 2600: the last cell includes its upper bound.
    game_ids = await _candidate_games(ctx, stranger_id, 1, rating=2700)
    top = pool_fill_cells()[-1]
    assert top == (POOL_FILL_MAX_ELO - POOL_FILL_CELL_WIDTH, POOL_FILL_MAX_ELO)
    report = await _fill(ctx, target=1, cell=top)
    assert report.built == 1
    assert (
        await count(
            ctx.test_engine,
            ThreatCheckWindow,
            *_pool_of(game_ids),
            ThreatCheckWindow.responder_elo == POOL_FILL_MAX_ELO,
        )
        == 1
    )
    again = await _fill(ctx, target=1, cell=top)
    assert again.stock == 1 and again.built == 0


async def test_turned_down_candidates_are_rejected_and_the_cell_is_given_up(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-reject")
    game_ids = await _candidate_games(ctx, stranger_id, 2)
    reports = await fill_pool.fill(
        session_maker=_maker(ctx),
        # No threat at the anchor: the search turns every candidate down.
        new_grader=lambda: StubGrader({}),
        execute=True,
        cells=[_CELL],
        target=1,
        workers=2,
        percents=_ALL_GAMES,
        rng=random.Random(1),
        log=lambda _line: None,
    )
    report = reports[0]
    assert report.built == 0 and report.gave_up
    assert report.rejected == 2 and report.searches >= 2
    assert report.rounds == fill_pool.MAX_BARREN_ROUNDS
    rejected = ThreatCheckAnchorRejection.game_id.in_(game_ids)
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, rejected) == 2
    # Rejected for good: a later run does not search them again.
    later = await _fill(ctx, target=1)
    assert later.searches == 0 and later.built == 0


async def test_an_anchor_the_app_stored_in_the_meantime_is_skipped(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-dup")
    game_id = await ctx.game(stranger_id, rating=_CELL_ELO)
    window = new_window(
        game_id=game_id,
        question_plies=[_ANCHOR],
        questions=[Q_THREAT],
        prepared_for=None,
        responder_elo=_CELL_ELO,
    )
    assert await fill_pool._store_window(_maker(ctx), window) is True
    # The same pool anchor again (the app's refill got there first): skipped, not an error.
    assert await fill_pool._store_window(_maker(ctx), window) is False
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of([game_id])) == 1


async def test_the_stock_counts_only_pool_windows_of_the_current_rules(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-stock")
    game_id = await ctx.game(stranger_id, rating=_CELL_ELO)

    def window(ply: int, prepared_for: int | None) -> NewWindow:
        return new_window(
            game_id=game_id,
            question_plies=[ply],
            questions=[Q_THREAT],
            prepared_for=prepared_for,
            responder_elo=_CELL_ELO,
        )

    pool_ids = await insert_windows(ctx.test_engine, [window(20, None), window(22, None)])
    # An own window of the same rating is nobody else's stock.
    await insert_windows(ctx.test_engine, [window(24, stranger_id)])
    # A pool window graded under older rules is never served.
    async with _maker(ctx)() as session, session.begin():
        await session.execute(
            update(ThreatCheckWindow)
            .where(ThreatCheckWindow.id == pool_ids[1])
            .values(rules_version=THREAT_RULES_VERSION - 1)
        )
    report = await _fill(ctx, execute=False, target=5)
    assert report.stock == 1 and report.short == 4


async def test_after_the_fill_a_trainer_starts_a_session_of_the_maximum_size(
    ctx: Ctx, scheduled: Scheduled
) -> None:
    """AC-11: no "being prepared" at the slider maximum once the trainer's cell is filled."""
    stranger_id, _ = await ctx.user("tc-fill-supply")
    await _candidate_games(ctx, stranger_id, THREAT_CHECK_SIZE_MAX)
    trainer_id, token = await ctx.user("tc-fill-trainer")
    await set_train_settings(
        ctx.test_engine, trainer_id, threat_check_per_session=THREAT_CHECK_SIZE_MAX
    )
    # Rated games put the trainer's level in the cell.
    for _ in range(3):
        await ctx.game(trainer_id, rating=_CELL_ELO)
    async with api_client(token) as client:
        before = await client.post(BASE)
        assert before.status_code == 409, before.text
    report = await _fill(ctx, target=THREAT_CHECK_SIZE_MAX, workers=4)
    assert report.short == 0
    async with api_client(token) as client:
        started = await client.post(BASE)
    assert started.status_code == 200, started.text
    assert started.json()["window_count"] == THREAT_CHECK_SIZE_MAX
    opened = (ThreatCheckSession.user_id == trainer_id, ThreatCheckSession.status == "open")
    assert await count(ctx.test_engine, ThreatCheckSession, *opened) == 1


async def test_one_sample_feeds_every_short_cell(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-two")
    other_cell = (2200, 2300)
    here = await _candidate_games(ctx, stranger_id, 2)
    there = await _candidate_games(ctx, stranger_id, 2, rating=2250)
    logged: list[str] = []
    reports = await fill_pool.fill(
        session_maker=_maker(ctx),
        new_grader=_confirming,
        execute=True,
        cells=[other_cell, _CELL],
        target=2,
        workers=2,
        percents=_ALL_GAMES,
        rng=random.Random(1),
        log=logged.append,
    )
    assert [(r.cell, r.built, r.rounds) for r in reports] == [(other_cell, 2, 1), (_CELL, 2, 1)]
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(here)) == 2
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(there)) == 2
    # One round, so one sample for both cells.
    assert [line for line in logged if line.startswith("round")] == [
        "round 1: sample of 100% of the games"
    ]


async def test_a_sample_not_cut_off_by_its_limit_is_widened_next_round() -> None:
    percents = (2.0, 20.0, 100.0)
    small = fill_pool.Sample(by_cell={}, truncated=False)
    full = fill_pool.Sample(by_cell={}, truncated=True)
    assert fill_pool._next_percent_index(0, small, percents) == 1
    assert fill_pool._next_percent_index(1, small, percents) == 2
    assert fill_pool._next_percent_index(2, small, percents) == 2
    # A full sample means the table has more to give at this width.
    assert fill_pool._next_percent_index(0, full, percents) == 0


async def test_no_two_builders_share_a_game() -> None:
    rows = [
        fill_pool.AnchorRow(game_id=game_id, ply=ply, material_loss=3.0, refutation_pv=None)
        for game_id in range(7)
        for ply in (20, 30)
    ]
    chunks = fill_pool._chunks_by_game(rows, 3)
    assert len(chunks) == 3
    dealt = sorted((row.game_id, row.ply) for chunk in chunks for row in chunk)
    assert dealt == sorted((row.game_id, row.ply) for row in rows)
    games = [{row.game_id for row in chunk} for chunk in chunks]
    assert all(not (a & b) for i, a in enumerate(games) for b in games[i + 1 :])
    # Fewer games than builders: no empty builder.
    assert len(fill_pool._chunks_by_game(rows[:2], 4)) == 1


async def test_the_grid_and_its_selection() -> None:
    cells = pool_fill_cells()
    assert cells[0][0] == POOL_FILL_MIN_ELO and cells[-1][1] == POOL_FILL_MAX_ELO
    assert all(high - low == POOL_FILL_CELL_WIDTH for low, high in cells)
    assert all(a[1] == b[0] for a, b in zip(cells, cells[1:], strict=False))
    assert fill_pool._selected_cells(POOL_FILL_MIN_ELO, POOL_FILL_MAX_ELO) == cells
    assert fill_pool._selected_cells(1500, 1700) == [(1500, 1600), (1600, 1700)]
    assert fill_pool.parse_args(["--db", "dev"]).execute is False
    assert fill_pool.parse_args(["--db", "dev"]).target == POOL_FILL_CELL_TARGET
    assert fill_pool.parse_args(["--db", "prod", "--execute"]).execute is True
