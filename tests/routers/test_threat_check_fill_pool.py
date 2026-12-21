"""`scripts/threat_check/fill_pool.py` with a stub grader (Phase 282 D-17, AC-11).

The script fills the shared pool per rating cell: it samples candidate blunders of registered
users' games, keeps the ones of the cell, builds windows with the app's builder and stores them.
Here the engine is a stub and the session maker is the test database's; the seed games are
lichess blitz games, whose pinned Elo is the raw rating, in cells no other test seeds.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import random
from typing import Any

import chess
import pytest
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.game import Game
from app.models.threat_check import (
    ThreatCheckAnchorRejection,
    ThreatCheckSession,
    ThreatCheckWindow,
)
from app.repositories.threat_check_repository import NewWindow
from app.services import threat_check_prep as prep
from app.services.threat_check_windows import GradedQuestion
from app.services.threat_check_rules import (
    POOL_FILL_CELL_TARGET,
    POOL_FILL_CELL_WIDTH,
    POOL_FILL_MAX_ELO,
    POOL_FILL_MIN_ELO,
    POOL_RAW_PREFILTER_MARGIN,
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
from tests.threat_check_stubs import AskAll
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
        new_asker=AskAll,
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
    # `stock` is the stock now: what was there plus what this run stored.
    assert more.stock == 3 and more.built == 1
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
        new_asker=AskAll,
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
    assert await fill_pool._store_window(_maker(ctx), window) == "stored"
    # The same pool anchor again (the app's refill got there first): skipped, not an error.
    assert await fill_pool._store_window(_maker(ctx), window) == "duplicate"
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
        new_asker=AskAll,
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
        fill_pool.AnchorRow(
            game_id=game_id, ply=ply, material_loss=3.0, refutation_pv=None, best_move=None
        )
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


# ---------------------------------------------------------------------------
# Phase 282 review: the guards of a run that writes to prod
# ---------------------------------------------------------------------------


async def _run_fill(
    ctx: Ctx, new_grader: Any, *, target: int, workers: int = 1
) -> tuple[CellReport, fill_pool._Stop]:
    stop = fill_pool._Stop()
    reports = await fill_pool.fill(
        session_maker=_maker(ctx),
        new_grader=new_grader,
        new_asker=AskAll,
        execute=True,
        cells=[_CELL],
        target=target,
        workers=workers,
        percents=_ALL_GAMES,
        rng=random.Random(1),
        stop=stop,
        log=lambda _line: None,
    )
    return reports[0], stop


def _pool_window(game_id: int, ply: int = _ANCHOR) -> NewWindow:
    return new_window(
        game_id=game_id,
        question_plies=[ply],
        questions=[Q_THREAT],
        prepared_for=None,
        responder_elo=_CELL_ELO,
    )


async def test_a_cell_another_writer_filled_during_the_search_is_not_filled_twice(ctx: Ctx) -> None:
    """The app's refill (or a second fill process) stores the cell's windows while this run is
    still searching: the batch in hand is not stored on top."""
    stranger_id, _ = await ctx.user("tc-fill-race")
    game_ids = await _candidate_games(ctx, stranger_id, 4)
    other_games = [await ctx.game(stranger_id, rating=_CELL_ELO) for _ in range(2)]
    before = await count(
        ctx.test_engine,
        ThreatCheckWindow,
        ThreatCheckWindow.responder_elo == _CELL_ELO,
        ThreatCheckWindow.prepared_for_user_id.is_(None),
    )

    class RacedGrader(StubGrader):
        raced = False

        async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
            if not RacedGrader.raced:
                RacedGrader.raced = True
                await insert_windows(ctx.test_engine, [_pool_window(g, 20) for g in other_games])
            return await super().grade(board, es_before)

    target = before + 2
    report, _ = await _run_fill(ctx, lambda: RacedGrader({_ANCHOR: _REFUTATION}), target=target)
    assert report.stock == target and report.short == 0
    assert report.built == 0 and report.surplus == 2
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(game_ids)) == 0


class _DeadEngineGrader(StubGrader):
    """Every search comes back empty, as with a crashed or starved engine."""

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
        self.searches += 1
        self.failed_searches += 1
        return None


async def test_an_engine_that_answers_nothing_ends_the_run_as_a_failure(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-fill-dead")
    game_ids = await _candidate_games(ctx, stranger_id, 3)
    report, stop = await _run_fill(ctx, lambda: _DeadEngineGrader({}), target=10_000)
    # One batch, not MAX_BARREN_ROUNDS of them, and not "supply exhausted".
    assert stop.engine_failed and report.rounds == 1 and not report.gave_up
    assert report.failed_searches == report.searches > 0
    assert report.rejected == 0
    rejected = ThreatCheckAnchorRejection.game_id.in_(game_ids)
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, rejected) == 0
    code = fill_pool.exit_code_for([report], execute=True, stop=stop)
    assert code == fill_pool.EXIT_ENGINE_FAILED != fill_pool.EXIT_CELL_SHORT
    assert "failed" in fill_pool.summary([report], execute=True).splitlines()[0]


async def test_a_stop_request_cancels_the_search_and_keeps_what_was_built(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    stranger_id, _ = await ctx.user("tc-fill-stop")
    game_ids = await _candidate_games(ctx, stranger_id, 4)
    stop = fill_pool._Stop()
    original = fill_pool.prep.build_anchored_window
    calls = 0

    async def stopped_on_the_second(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            # Ctrl-C while the second window is being searched: the search never returns.
            stop.request()
            # Long enough to be cancelled, short enough that a missing cancel fails the test
            # (a second window gets stored) instead of hanging it.
            await asyncio.sleep(2)
        return await original(*args, **kwargs)

    monkeypatch.setattr(fill_pool.prep, "build_anchored_window", stopped_on_the_second)
    reports = await fill_pool.fill(
        session_maker=_maker(ctx),
        new_grader=_confirming,
        new_asker=AskAll,
        execute=True,
        cells=[_CELL],
        target=10_000,
        workers=1,
        percents=_ALL_GAMES,
        rng=random.Random(1),
        stop=stop,
        log=lambda _line: None,
    )
    report = reports[0]
    # The window finished before the stop is stored; the run ends without an error.
    assert stop.requested and not stop.engine_failed
    assert report.built == 1
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of(game_ids)) == 1
    assert fill_pool.exit_code_for(reports, execute=True, stop=stop) == fill_pool.EXIT_STOPPED


async def test_a_window_of_a_deleted_game_is_skipped_and_any_other_refusal_ends_the_run(
    ctx: Ctx,
) -> None:
    stranger_id, _ = await ctx.user("tc-fill-gone")
    gone = await ctx.game(stranger_id, rating=_CELL_ELO)
    live = await ctx.game(stranger_id, rating=_CELL_ELO)
    async with _maker(ctx)() as session, session.begin():
        await session.execute(delete(Game).where(Game.id == gone))
    assert await fill_pool._store_window(_maker(ctx), _pool_window(gone)) == "gone"
    # A rejection of the deleted game is skipped, the other one is written.
    written = await fill_pool._store_rejections(_maker(ctx), [(gone, _ANCHOR), (live, _ANCHOR)])
    assert written == 1
    assert (
        await count(
            ctx.test_engine,
            ThreatCheckAnchorRejection,
            ThreatCheckAnchorRejection.game_id == live,
        )
        == 1
    )
    # A constraint that is neither "already in the pool" nor "game gone" is a defect: it used to
    # be counted as a duplicate and the cell ended as "given up".
    broken = dataclasses.replace(_pool_window(live), searches=-1)
    with pytest.raises(IntegrityError):
        await fill_pool._store_window(_maker(ctx), broken)


async def test_a_lost_connection_is_retried_and_other_errors_are_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fill_pool, "DB_RETRY_SECONDS", 0.0)
    lost = OperationalError("insert", {}, ConnectionResetError("tunnel"))
    calls = 0

    async def flaky() -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise lost
        return "stored"

    lines: list[str] = []
    assert await fill_pool._retrying(flaky, log=lines.append) == "stored"
    assert calls == 3 and len(lines) == 2

    async def dead() -> str:
        nonlocal calls
        calls += 1
        raise lost

    calls = 0
    with pytest.raises(OperationalError):
        await fill_pool._retrying(dead)
    assert calls == fill_pool.DB_ATTEMPTS

    async def refused() -> str:
        nonlocal calls
        calls += 1
        raise IntegrityError("insert", {}, Exception("check"))

    calls = 0
    with pytest.raises(IntegrityError):
        await fill_pool._retrying(refused)
    assert calls == 1


async def test_a_connection_lost_while_the_builders_read_their_games_is_retried(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug fix (Phase 282 review): the builders' own read was the one step without a retry."""
    monkeypatch.setattr(fill_pool, "DB_RETRY_SECONDS", 0.0)
    stranger_id, _ = await ctx.user("tc-fill-tunnel")
    await _candidate_games(ctx, stranger_id, 3)
    load_games = prep._load_games
    calls = 0

    async def flaky(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OperationalError("select", {}, ConnectionResetError("tunnel"))
        return await load_games(*args, **kwargs)

    monkeypatch.setattr(prep, "_load_games", flaky)
    report = await _fill(ctx, target=2)
    assert calls > 1
    assert report.built == 2 and report.short == 0


def _git_stub(answers: dict[str, tuple[int, str]]) -> fill_pool.GitFn:
    def git(*args: str) -> tuple[int, str]:
        return answers.get(args[0], (0, ""))

    return git


async def test_only_the_deployed_code_may_write_to_prod() -> None:
    clean = {"status": (0, ""), "rev-parse": (0, "abc1234\n"), "diff": (0, "")}
    assert fill_pool.deployed_code_problem(_git_stub(clean)) is None
    dirty = fill_pool.deployed_code_problem(_git_stub(clean | {"status": (0, " M app/x.py\n")}))
    assert dirty is not None and "uncommitted" in dirty
    no_ref = fill_pool.deployed_code_problem(_git_stub(clean | {"rev-parse": (1, "")}))
    assert no_ref is not None and "git fetch origin production" in no_ref
    differs = fill_pool.deployed_code_problem(_git_stub(clean | {"diff": (1, "")}))
    assert differs is not None and fill_pool.DEPLOYED_REF in differs
    no_git = fill_pool.deployed_code_problem(_git_stub({"status": (127, "")}))
    assert no_git is not None
    assert fill_pool.checkout_label(_git_stub(clean)) == "abc1234"
    assert (
        fill_pool.checkout_label(_git_stub(clean | {"status": (0, " M app/x.py\n")}))
        == "abc1234-dirty"
    )


def _args(*argv: str) -> argparse.Namespace:
    return fill_pool.parse_args(list(argv))


async def test_a_run_refuses_to_start_instead_of_writing_wrong_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fill_pool, "deployed_code_problem", lambda: "app/ has uncommitted changes")
    cells = fill_pool._selected_cells(POOL_FILL_MIN_ELO, POOL_FILL_MAX_ELO)
    refused = fill_pool._refusal(_args("--db", "prod", "--execute"), cells)
    assert refused is not None and "Nothing was written" in refused
    # A dry run and a dev run are not held to the deployed code; the override is explicit.
    assert fill_pool._refusal(_args("--db", "prod"), cells) is None
    assert fill_pool._refusal(_args("--db", "dev", "--execute"), cells) is None
    skipped = _args("--db", "prod", "--execute", "--skip-deployed-check")
    assert fill_pool._refusal(skipped, cells) is None
    url = "postgresql+asyncpg://someone:secret@localhost:15432/flawchess"
    banner = fill_pool._banner(skipped, cells, url)
    assert "localhost:15432/flawchess" in banner and "secret" not in banner
    assert "DEPLOYED CHECK SKIPPED" in banner
    # No cell selected: refused before any connection is opened, not "exit 0, all full".
    empty = _args("--db", "dev", "--min-elo", str(POOL_FILL_MAX_ELO))
    assert await fill_pool.run(empty) == fill_pool.EXIT_REFUSED


async def test_a_database_of_newer_rules_is_refused(ctx: Ctx) -> None:
    assert await fill_pool.newer_rules_in_db(_maker(ctx)) is None
    stranger_id, _ = await ctx.user("tc-fill-newer")
    game_id = await ctx.game(stranger_id, rating=_CELL_ELO)
    (window_id,) = await insert_windows(ctx.test_engine, [_pool_window(game_id, 20)])
    newer = THREAT_RULES_VERSION + 1
    async with _maker(ctx)() as session, session.begin():
        await session.execute(
            update(ThreatCheckWindow)
            .where(ThreatCheckWindow.id == window_id)
            .values(rules_version=newer)
        )
    try:
        assert await fill_pool.newer_rules_in_db(_maker(ctx)) == newer
    finally:
        async with _maker(ctx)() as session, session.begin():
            await session.execute(
                delete(ThreatCheckWindow).where(ThreatCheckWindow.id == window_id)
            )


async def test_a_sample_covers_only_the_cells_still_open(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    async def candidates(_session: Any, **kwargs: Any) -> list[Any]:
        seen.update(kwargs)
        return []

    async def no_inputs(_session: Any, **_kwargs: Any) -> list[Any]:
        return []

    class _Session:
        async def __aenter__(self) -> _Session:
            return self

        async def __aexit__(self, *_exc: object) -> None:
            return None

    monkeypatch.setattr(fill_pool.repo, "pool_anchor_candidates", candidates)
    monkeypatch.setattr(fill_pool.repo, "game_elo_inputs", no_inputs)
    cells = [(2300, 2400), (2400, 2500)]
    # The suppression below: a stand-in for the session maker, only entered and left.
    await fill_pool.draw_sample(
        lambda: _Session(),  # ty: ignore[invalid-argument-type]
        cells,
        percent=2.0,
    )
    assert seen["raw_low"] == 2300 - POOL_RAW_PREFILTER_MARGIN
    assert seen["raw_high"] == 2500 + POOL_RAW_PREFILTER_MARGIN


def test_the_exit_codes_tell_a_short_supply_from_a_stop_and_a_dead_engine() -> None:
    short = CellReport(low=600, high=700, target=2, stock=1)
    full = CellReport(low=600, high=700, target=2, stock=2)
    stopped = fill_pool._Stop(requested=True)
    dead = fill_pool._Stop(engine_failed=True)
    codes = {
        fill_pool.exit_code_for([full], execute=True),
        fill_pool.exit_code_for([short], execute=True),
        fill_pool.exit_code_for([short], execute=True, stop=stopped),
        fill_pool.exit_code_for([short], execute=True, stop=dead),
        fill_pool.EXIT_REFUSED,
    }
    assert codes == {0, 2, 130, 3, 4}


# ---------------------------------------------------------------------------
# The app's own writer next to the fill (review findings, Phase 282)
# ---------------------------------------------------------------------------


async def test_the_apps_writer_skips_a_refused_row_and_keeps_the_rest(ctx: Ctx) -> None:
    """`prep._write` stored a build in one transaction without a savepoint: one pool anchor that
    this script (or another trainer's refill) had stored first, or one game deleted since the
    candidates were read, lost the whole batch and failed the trainer's preparation."""
    stranger_id, _ = await ctx.user("tc-write-skip")
    taken, free, gone = await _candidate_games(ctx, stranger_id, 3)
    assert await fill_pool._store_window(_maker(ctx), _pool_window(taken)) == "stored"
    async with _maker(ctx)() as session, session.begin():
        await session.execute(delete(Game).where(Game.id == gone))
    built = prep.Built(
        windows=[_pool_window(taken), _pool_window(gone), _pool_window(free)],
        rejections=[(gone, _ANCHOR), (free, _ANCHOR + 2)],
    )
    assert await prep._write(built) == 1
    assert await count(ctx.test_engine, ThreatCheckWindow, *_pool_of([taken, free])) == 2
    rejected = ThreatCheckAnchorRejection.game_id == free
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, rejected) == 1


async def test_one_preparation_runs_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """The runs of different trainers were not serialized: each searches on the shared engine
    pool and in this process, next to the players' own answers."""
    running: list[int] = []
    overlaps: list[tuple[int, ...]] = []

    async def one_run(user_id: int) -> None:
        running.append(user_id)
        overlaps.append(tuple(running))
        await asyncio.sleep(0.01)
        running.remove(user_id)

    monkeypatch.setattr(prep, "_prepare_next_session", one_run)
    await asyncio.gather(*(prep.prepare_next_session(user_id) for user_id in (1, 2, 3)))
    assert sorted(overlaps) == [(1,), (2,), (3,)]
    assert prep._preparing == set()
