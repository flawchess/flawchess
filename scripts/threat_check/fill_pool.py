"""Fill the shared Threat Check pool to a target stock per rating cell (Phase 282 D-17, AC-11).

The app refills a trainer's band in the background when it runs short, on the API server's CPU.
This script does the first fill, and any later top-up, from the operator's machine: it reads
candidates over the database connection, searches them with a LOCAL engine and writes the
finished windows. Prod's CPU stays free.

What it does (`pool_fill_cells()`: cells 100 pinned Elo wide, 600 to 2600):
  1. Counts each cell's stock: pool windows of the current rules whose game still exists.
  2. In rounds, while a cell is below the target: draws one sample of player-side blunders of
     registered users' fully evaluated games (the app's own candidate query), sorts the
     candidates into the cells by their owner's pinned Elo, and for every cell still short builds
     windows with the app's own builder (`threat_check_prep.build_anchored`, one window per
     game) and stores them. One sample feeds all cells, so a thin cell costs no extra query.
  3. Gives a cell up after MAX_BARREN_ROUNDS rounds in a row that stored nothing for it, and
     says so.

What it writes (only with `--execute`): rows in `threat_check_windows` and
`threat_check_questions` (pool windows, `prepared_for_user_id` NULL), and rows in
`threat_check_anchor_rejections` for candidates the search turned down, so the app never searches
them again. Nothing is updated or deleted. Each window is its own transaction: an interrupted run
keeps what it stored, and a re-run counts the stock again and continues (idempotent). A window the
app's own refill stored in the meantime is skipped (unique index on the pool anchor).

Without `--execute` it is a dry run: a read-only connection (`default_transaction_read_only`),
no engine, no writes. It prints each cell's stock, what is missing and how many candidates one
sample found for it.

The keys are graded by the rules of THIS checkout and stamped with its `THREAT_RULES_VERSION`.
Run it from the main checkout at the deployed commit, never from a branch with other rules.

Connections: `--workers` (default 4, at most 8) engines and as many connections (prod
`max_connections` is 50). For prod open the tunnel first: `bin/prod_db_tunnel.sh watch`.

Usage:
    uv run python scripts/threat_check/fill_pool.py --db dev
    uv run python scripts/threat_check/fill_pool.py --db dev --execute
    uv run python scripts/threat_check/fill_pool.py --db prod
    uv run python scripts/threat_check/fill_pool.py --db prod --execute --workers 4
    uv run python scripts/threat_check/fill_pool.py --db prod --execute --min-elo 600 --max-elo 1600
"""

from __future__ import annotations

import argparse
import asyncio
import random
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Bootstrap project root so `app.*` imports resolve when running as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.core.config import db_url_for_target  # noqa: E402

# The window models carry FKs to games -> users -> oauth_accounts; register the whole chain so
# the statements compile (same reason as scripts/retag_flaws.py).
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401
from app.repositories import threat_check_repository as repo  # noqa: E402
from app.repositories.threat_check_repository import AnchorRow, NewWindow  # noqa: E402
from app.services import threat_check_prep as prep  # noqa: E402
from app.services.engine import EnginePool  # noqa: E402
from app.services.threat_check_rules import (  # noqa: E402
    POOL_FILL_CELL_TARGET,
    POOL_FILL_MAX_ELO,
    POOL_FILL_MIN_ELO,
    POOL_RAW_PREFILTER_MARGIN,
    THREAT_RULES_VERSION,
    pool_fill_cells,
)
from app.services.threat_check_windows import EngineGrader, Grader  # noqa: E402
from app.services.threat_search import pool_search  # noqa: E402

TargetDb = Literal["dev", "prod"]
SessionMaker = async_sessionmaker[AsyncSession]
Cell = tuple[int, int]

DEFAULT_WORKERS: Final[int] = 4
MAX_WORKERS: Final[int] = 8
# TABLESAMPLE percentages of the games table. A round starts at the first; a sample that comes
# back with fewer rows than CANDIDATES_PER_SAMPLE was not cut off by the limit, so the table
# is small (dev) and the next round samples wider. The app's refill stops at 20%.
SAMPLE_PERCENTS: Final[tuple[float, ...]] = (2.0, 20.0, 100.0)
# Candidate rows read per sample, over the whole grid. The thinnest prod cell holds 0.5% of the
# candidates (supply report), so a sample brings it about 20.
CANDIDATES_PER_SAMPLE: Final[int] = 4000
# Rounds in a row that stored nothing for a cell before it is given up.
MAX_BARREN_ROUNDS: Final[int] = 5
EXIT_OK: Final[int] = 0
EXIT_CELL_SHORT: Final[int] = 2


@dataclass
class CellReport:
    """What happened to one cell. In a dry run only `stock` and `sampled` are set."""

    low: int
    high: int
    target: int
    stock: int
    sampled: int = 0
    built: int = 0
    duplicates: int = 0
    rejected: int = 0
    searches: int = 0
    rounds: int = 0
    barren: int = 0
    gave_up: bool = False

    @property
    def cell(self) -> Cell:
        return (self.low, self.high)

    @property
    def short(self) -> int:
        return max(0, self.target - self.stock - self.built)

    @property
    def open(self) -> bool:
        """Still short and not given up: the cell takes part in the next round."""
        return self.short > 0 and not self.gave_up


@dataclass
class _Stop:
    """Set by SIGINT / SIGTERM: the run ends after the batch in progress."""

    requested: bool = False


def _includes_high(cell: Cell) -> bool:
    return cell[1] >= POOL_FILL_MAX_ELO


def _in_cell(elo: int | None, cell: Cell) -> bool:
    if elo is None:
        return False
    return cell[0] <= elo <= cell[1] if _includes_high(cell) else cell[0] <= elo < cell[1]


@dataclass(frozen=True)
class Sample:
    """One draw of candidates, sorted into the cells that asked for them."""

    by_cell: dict[Cell, list[AnchorRow]]
    # False when the draw returned fewer rows than its limit: nothing was cut off.
    truncated: bool


async def draw_sample(
    session_maker: SessionMaker, cells: Sequence[Cell], *, percent: float
) -> Sample:
    """One sample of pool candidates over the whole grid, each sorted into its cell by the
    owner's pinned Elo. Candidates of cells not asked for are dropped."""
    async with session_maker() as session:
        rows = await repo.pool_anchor_candidates(
            session,
            exclude_user_id=None,
            raw_low=POOL_FILL_MIN_ELO - POOL_RAW_PREFILTER_MARGIN,
            raw_high=POOL_FILL_MAX_ELO + POOL_RAW_PREFILTER_MARGIN,
            sample_percent=percent,
            limit=CANDIDATES_PER_SAMPLE,
        )
        inputs = await repo.game_elo_inputs(
            session, game_ids=list(dict.fromkeys(r.game_id for r in rows))
        )
    elo = {
        i.game_id: prep.pinned_responder_elo(
            owner_rating=i.owner_rating,
            platform=i.platform,
            time_control_bucket=i.time_control_bucket,
            time_control_str=i.time_control_str,
        )
        for i in inputs
    }
    by_cell: dict[Cell, list[AnchorRow]] = {cell: [] for cell in cells}
    for row in rows:
        cell = next((c for c in cells if _in_cell(elo.get(row.game_id), c)), None)
        if cell is not None:
            by_cell[cell].append(row)
    return Sample(by_cell=by_cell, truncated=len(rows) >= CANDIDATES_PER_SAMPLE)


def _next_percent_index(index: int, sample: Sample, percents: Sequence[float]) -> int:
    """Sample wider next time when this draw was not cut off by its limit (a small table)."""
    return index if sample.truncated else min(index + 1, len(percents) - 1)


def _chunks_by_game(rows: Sequence[AnchorRow], parts: int) -> list[list[AnchorRow]]:
    """Split the candidates into up to `parts` groups that share no game (one window per game
    is the builder's rule, and two builders must never search the same anchor)."""
    games = list(dict.fromkeys(row.game_id for row in rows))
    group = {game_id: index % parts for index, game_id in enumerate(games)}
    chunks: list[list[AnchorRow]] = [[] for _ in range(min(parts, len(games)))]
    for row in rows:
        chunks[group[row.game_id]].append(row)
    return chunks


async def _store_window(session_maker: SessionMaker, window: NewWindow) -> bool:
    """One window in its own transaction; False when the pool already holds this anchor (the
    app's refill stored it since the sample was read)."""
    try:
        async with session_maker() as session, session.begin():
            await repo.insert_window(session, window)
    except IntegrityError:
        return False
    return True


async def _store(session_maker: SessionMaker, built: prep.Built, report: CellReport) -> None:
    for window in built.windows:
        if await _store_window(session_maker, window):
            report.built += 1
        else:
            report.duplicates += 1
    if built.rejections:
        async with session_maker() as session, session.begin():
            for game_id, ply in built.rejections:
                await repo.reject_anchor(session, game_id=game_id, ply=ply)
    report.rejected += len(built.rejections)


async def _build_batch(
    rows: Sequence[AnchorRow],
    *,
    short: int,
    workers: int,
    session_maker: SessionMaker,
    new_grader: Callable[[], Grader],
    rng: random.Random,
) -> tuple[prep.Built, int]:
    """Build up to `short` windows from the candidates, on up to `workers` builders at once.
    Returns what was built and the searches it cost."""
    # Never more builders than missing windows, and the missing windows are dealt out exactly,
    # so a batch cannot store more than the cell lacks.
    chunks = _chunks_by_game(rows, min(workers, short))
    shares = [
        short // len(chunks) + (1 if i < short % len(chunks) else 0) for i in range(len(chunks))
    ]
    graders = [new_grader() for _ in chunks]
    parts = [prep.Built() for _ in chunks]
    await asyncio.gather(
        *(
            prep.build_anchored(
                chunk,
                count=share,
                prepared_for=None,
                grader=grader,
                # One generator per builder, seeded from the run's: builders run interleaved.
                rng=random.Random(rng.random()),
                out=part,
                session_maker=session_maker,
            )
            for chunk, share, grader, part in zip(chunks, shares, graders, parts, strict=True)
        )
    )
    merged = prep.Built()
    for part in parts:
        merged.windows.extend(part.windows)
        merged.rejections.extend(part.rejections)
    return merged, sum(grader.searches for grader in graders)


async def _fill_round(
    reports: Sequence[CellReport],
    sample: Sample,
    *,
    session_maker: SessionMaker,
    new_grader: Callable[[], Grader],
    workers: int,
    rng: random.Random,
    stop: _Stop,
    log: Callable[[str], None],
) -> None:
    """One round: every open cell builds from its share of the sample."""
    for report in reports:
        if not report.open or stop.requested:
            continue
        rows = sample.by_cell.get(report.cell, [])
        report.rounds += 1
        stored_before = report.built
        if rows:
            built, searches = await _build_batch(
                rows,
                short=report.short,
                workers=workers,
                session_maker=session_maker,
                new_grader=new_grader,
                rng=rng,
            )
            report.searches += searches
            await _store(session_maker, built, report)
        report.barren = report.barren + 1 if report.built == stored_before else 0
        report.gave_up = report.barren >= MAX_BARREN_ROUNDS
        log(
            f"  {report.low}-{report.high}: {len(rows)} candidates, "
            f"stock {report.stock + report.built}/{report.target}"
            + (" (given up)" if report.gave_up else "")
        )


async def _reports(
    session_maker: SessionMaker, cells: Sequence[Cell], target: int
) -> list[CellReport]:
    async with session_maker() as session:
        return [
            CellReport(
                low=cell[0],
                high=cell[1],
                target=target,
                stock=await repo.count_pool_in_cell(
                    session, low=cell[0], high=cell[1], include_high=_includes_high(cell)
                ),
            )
            for cell in cells
        ]


def summary(reports: Sequence[CellReport], *, execute: bool) -> str:
    """The closing table; the dry run's column says what one sample found."""
    header = (
        "cell        stock  target  built  dupl  rejected  searches  rounds  note"
        if execute
        else "cell        stock  target  missing  candidates in one sample"
    )
    lines = [header]
    for r in reports:
        label = f"{r.low}-{r.high}"
        if execute:
            note = "GAVE UP, still short" if r.gave_up else ("short" if r.short else "")
            lines.append(
                f"{label:<10} {r.stock + r.built:>6} {r.target:>7} {r.built:>6} {r.duplicates:>5} "
                f"{r.rejected:>9} {r.searches:>9} {r.rounds:>7}  {note}"
            )
        else:
            lines.append(f"{label:<10} {r.stock:>6} {r.target:>7} {r.short:>8} {r.sampled:>8}")
    built = sum(r.built for r in reports)
    missing = sum(r.short for r in reports)
    lines.append(
        f"stored {built} windows, {missing} still missing"
        if execute
        else f"dry run: {missing} windows missing, nothing written"
    )
    return "\n".join(lines)


async def _dry_run(
    reports: Sequence[CellReport], *, session_maker: SessionMaker, percents: Sequence[float]
) -> None:
    """What one sample holds for each short cell: the widest draw the table needs, no engine."""
    short_cells = [r.cell for r in reports if r.short > 0]
    if not short_cells:
        return
    sample = await draw_sample(session_maker, short_cells, percent=percents[0])
    for percent in percents[1:]:
        if sample.truncated:
            break
        sample = await draw_sample(session_maker, short_cells, percent=percent)
    for report in reports:
        report.sampled = len(sample.by_cell.get(report.cell, []))


async def fill(
    *,
    session_maker: SessionMaker,
    new_grader: Callable[[], Grader] | None,
    execute: bool,
    cells: Sequence[Cell],
    target: int = POOL_FILL_CELL_TARGET,
    workers: int = DEFAULT_WORKERS,
    percents: Sequence[float] = SAMPLE_PERCENTS,
    rng: random.Random | None = None,
    stop: _Stop | None = None,
    log: Callable[[str], None] = print,
) -> list[CellReport]:
    """Fill the cells (or, without `execute`, report what is missing). `new_grader` is needed
    only to execute; tests pass a stub and their own session maker."""
    stop = stop or _Stop()
    rng = rng or random.Random()
    reports = await _reports(session_maker, cells, target)
    if not execute:
        await _dry_run(reports, session_maker=session_maker, percents=percents)
        return reports
    if new_grader is None:
        raise ValueError("an executing run needs a grader")
    percent_index = 0
    round_no = 0
    while any(r.open for r in reports) and not stop.requested:
        round_no += 1
        open_cells = [r.cell for r in reports if r.open]
        sample = await draw_sample(session_maker, open_cells, percent=percents[percent_index])
        log(f"round {round_no}: sample of {percents[percent_index]:g}% of the games")
        await _fill_round(
            reports,
            sample,
            session_maker=session_maker,
            new_grader=new_grader,
            workers=workers,
            rng=rng,
            stop=stop,
            log=log,
        )
        percent_index = _next_percent_index(percent_index, sample, percents)
    return reports


def exit_code_for(reports: Sequence[CellReport], *, execute: bool) -> int:
    """2 when an executing run left a cell below its target."""
    return EXIT_CELL_SHORT if execute and any(r.short for r in reports) else EXIT_OK


def _git_head() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False
        )
    except OSError:
        return "unknown"
    return out.stdout.strip() or "unknown"


def _selected_cells(min_elo: int, max_elo: int) -> list[Cell]:
    return [cell for cell in pool_fill_cells() if min_elo <= cell[0] < max_elo]


async def run(args: argparse.Namespace) -> int:
    cells = _selected_cells(args.min_elo, args.max_elo)
    if not cells:
        print("no cell of the grid lies in that range")
        return EXIT_OK
    execute: bool = args.execute
    mode = "EXECUTE: writes windows and rejections" if execute else "dry run: read-only"
    print(
        f"fill_pool --db {args.db} ({mode}), rules version {THREAT_RULES_VERSION}, "
        f"checkout {_git_head()}, {len(cells)} cells, target {args.target}, workers {args.workers}"
    )
    # A dry run cannot write: every transaction on its connections is read-only.
    connect_args = {} if execute else {"server_settings": {"default_transaction_read_only": "on"}}
    engine = create_async_engine(
        db_url_for_target(args.db),
        pool_size=args.workers,
        max_overflow=0,
        connect_args=connect_args,
    )
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    stop = _Stop()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda: setattr(stop, "requested", True))
        except NotImplementedError:
            # Windows (Git Bash): no loop signal handlers. Ctrl-C then ends the run between two
            # windows at worst, and every stored window is already committed.
            pass
    pool = EnginePool(size=args.workers) if execute else None
    started = time.monotonic()
    try:
        if pool is not None:
            await pool.start()
            search = pool_search(pool)
        reports = await fill(
            session_maker=session_maker,
            new_grader=(lambda: EngineGrader(search=search)) if pool is not None else None,
            execute=execute,
            cells=cells,
            target=args.target,
            workers=args.workers,
            stop=stop,
        )
    finally:
        if pool is not None:
            await pool.stop()
        await engine.dispose()
    print(summary(reports, execute=execute))
    print(f"{time.monotonic() - started:.0f} s" + (" (stopped early)" if stop.requested else ""))
    return exit_code_for(reports, execute=execute)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--db", choices=["dev", "prod"], required=True)
    parser.add_argument(
        "--execute", action="store_true", help="search and write; without it the run is a dry run"
    )
    parser.add_argument(
        "--workers", type=int, default=DEFAULT_WORKERS, choices=range(1, MAX_WORKERS + 1)
    )
    parser.add_argument(
        "--target", type=int, default=POOL_FILL_CELL_TARGET, help="windows per cell"
    )
    parser.add_argument(
        "--min-elo", type=int, default=POOL_FILL_MIN_ELO, help="first cell's lower bound"
    )
    parser.add_argument(
        "--max-elo", type=int, default=POOL_FILL_MAX_ELO, help="cells below this bound"
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(parse_args())))
