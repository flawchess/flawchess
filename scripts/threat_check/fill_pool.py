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
them again (candidates that only the question exclusions of Phase 285 turned down are recorded
with the rules version and come back when it changes). Nothing else is updated or deleted. Each window is its own transaction: an interrupted run
keeps what it stored, and a re-run counts the stock again and continues (idempotent). A window the
app's own refill stored in the meantime is skipped (unique index on the pool anchor), and a cell's
stock is counted again before every batch and before it is stored, so a cell another writer filled
in the meantime is not filled twice.

Without `--execute` it is a dry run: a read-only connection (`default_transaction_read_only`),
no engine, no writes. It prints each cell's stock, what is missing and how many candidates one
sample found for it.

The keys are graded by the rules of THIS checkout and stamped with its `THREAT_RULES_VERSION`.
The app serves only windows of its own version, and deletes those of a newer one or below its
regrade floor, so a run from a checkout with other rules is wasted at best. Three guards (Phase 282 review, SEED-261220-e4v):
  - `--db prod --execute` refuses to start when `app/` has uncommitted changes or differs from
    `origin/production` (run `git fetch origin production` first; `--skip-deployed-check`
    overrides it and says so in the banner).
  - Any run refuses a database that holds windows of a HIGHER rules version than this checkout.
  - `--execute` refuses while unserved pool windows of older rules wait for a regrade: after a
    rule round run `regrade_windows.py` first. Those windows still hold their anchors, so a fill
    would build a second pool beside them. A dry run only says so; `--skip-regrade-check`
    overrides it (for a window the regrade cannot decide).

Maia (Phase 285): a threat question is asked only when Maia gives its key enough, so an executing
run loads the Maia model in this process and refuses to start without it. Run it with the group:
`uv run --group maia-inference python scripts/threat_check/fill_pool.py ...` (after
`bin/run_local.sh` or `uv sync --group maia-inference` the plain `uv run` has it too).

Exit codes: 0 every cell full, 2 a cell is still short (supply exhausted: run it again later),
3 the engine answered no search of a batch (nothing was rejected; fix the engine), 4 refused to
start, 130 stopped by Ctrl-C (what was built is stored), 1 a Maia inference raised (the run ends
after the batch, what was built is stored) or any other failure (traceback).
A lost connection is retried for a minute before the run fails; a re-run continues.

Connections: `--workers` (default 4, at most 8) engines and as many connections (prod
`max_connections` is 50). For prod open the tunnel first: `bin/prod_db_tunnel.sh watch`.

Usage:
    uv run python scripts/threat_check/fill_pool.py --db dev
    uv run python scripts/threat_check/fill_pool.py --db dev --execute
    uv run python scripts/threat_check/fill_pool.py --db prod
    uv run python scripts/threat_check/fill_pool.py --db prod --execute --workers 4
    uv run python scripts/threat_check/fill_pool.py --db prod --execute --min-elo 600 --max-elo 1600
    uv run python scripts/threat_check/fill_pool.py --db prod --execute --log-file temp/fill.log
"""

from __future__ import annotations

import argparse
import asyncio
import random
import signal
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Sequence
from functools import partial
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Literal

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import (
    DBAPIError,
    IntegrityError,
    InterfaceError,
    OperationalError,
    ProgrammingError,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Bootstrap project root so `app.*` imports resolve when running as a script.
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import db_url_for_target  # noqa: E402

# The window models carry FKs to games -> users -> oauth_accounts; register the whole chain so
# the statements compile (same reason as scripts/retag_flaws.py).
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401
from app.models.threat_check import ThreatCheckWindow  # noqa: E402
from app.models.user import User  # noqa: E402, F401
from app.repositories import threat_check_repository as repo  # noqa: E402
from app.repositories.threat_check_repository import AnchorRow, NewWindow  # noqa: E402
from app.services import maia_engine  # noqa: E402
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
from app.services.threat_check_asking import Asker, MaiaAsker  # noqa: E402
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
# A Maia inference raised (Phase 285). Also what an uncaught exception ends with.
EXIT_FAILED: Final[int] = 1
EXIT_CELL_SHORT: Final[int] = 2
# Every search of a batch came back empty: a dead or starved engine, not a short supply.
EXIT_ENGINE_FAILED: Final[int] = 3
# The run did not start: wrong checkout for prod, a database of newer rules, no cell selected.
EXIT_REFUSED: Final[int] = 4
EXIT_STOPPED: Final[int] = 130

# The branch that tracks the deployed commit (CLAUDE.md, "Version Control").
DEPLOYED_REF: Final[str] = "origin/production"
# Postgres error classes of a refused insert.
_UNIQUE_VIOLATION: Final[str] = "23505"
_FOREIGN_KEY_VIOLATION: Final[str] = "23503"
_POOL_ANCHOR_INDEX: Final[str] = "uq_threat_check_windows_pool_anchor"
# A lost connection (the tunnel reconnecting, a prod reboot) is retried this often, this far
# apart, before the run fails: about a minute, the time the tunnel's watch mode needs.
DB_ATTEMPTS: Final[int] = 7
DB_RETRY_SECONDS: float = 10.0

StoreOutcome = Literal["stored", "duplicate", "gone"]
GitFn = Callable[..., tuple[int, str]]


@dataclass
class CellReport:
    """What happened to one cell. In a dry run only `stock` and `sampled` are set.

    `stock` is the cell's stock as last counted in the database, plus what this run stored since:
    it is counted again before every batch, so windows another writer stored are in it."""

    low: int
    high: int
    target: int
    stock: int
    sampled: int = 0
    built: int = 0
    duplicates: int = 0
    # Built but not stored: the game was deleted since the sample was read.
    gone: int = 0
    # Built but not stored: another writer filled the cell while the batch was searched.
    surplus: int = 0
    rejected: int = 0
    # Phase 285: candidates only the question exclusions turned down (recorded with the rules
    # version, not for good).
    excluded: int = 0
    searches: int = 0
    failed_searches: int = 0
    rounds: int = 0
    barren: int = 0
    gave_up: bool = False

    @property
    def cell(self) -> Cell:
        return (self.low, self.high)

    @property
    def short(self) -> int:
        return max(0, self.target - self.stock)

    @property
    def open(self) -> bool:
        """Still short and not given up: the cell takes part in the next round."""
        return self.short > 0 and not self.gave_up


@dataclass
class _Stop:
    """Why the run ends early. `request()` is the SIGINT / SIGTERM handler: it cancels the batch
    being searched, and the windows that batch has finished are still stored."""

    requested: bool = False
    # Every search of a batch came back empty (see EXIT_ENGINE_FAILED).
    engine_failed: bool = False
    # A Maia inference raised: its exception, as text (see EXIT_FAILED).
    maia_failed: str = ""
    current: asyncio.Future[list[None]] | None = field(default=None, repr=False)

    @property
    def ended(self) -> bool:
        return self.requested or self.engine_failed or bool(self.maia_failed)

    def request(self) -> None:
        self.requested = True
        if self.current is not None and not self.current.done():
            self.current.cancel()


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
    """One sample of pool candidates over the rating range of the cells asked for, each sorted
    into its cell by the owner's pinned Elo. Candidates of cells not asked for are dropped.

    The range follows the cells still open (Phase 282 review): a sample over the whole grid
    brought a thin cell about 20 candidates of 4000 however few cells were left, so the last
    cells cost many rounds, each a new sample of prod's games table."""
    if not cells:
        return Sample(by_cell={}, truncated=False)
    raw_low = min(cell[0] for cell in cells) - POOL_RAW_PREFILTER_MARGIN
    raw_high = max(cell[1] for cell in cells) + POOL_RAW_PREFILTER_MARGIN

    async def read() -> tuple[Sequence[AnchorRow], Sequence[repo.GameEloInputs]]:
        async with session_maker() as session:
            rows = await repo.pool_anchor_candidates(
                session,
                exclude_user_id=None,
                raw_low=raw_low,
                raw_high=raw_high,
                sample_percent=percent,
                limit=CANDIDATES_PER_SAMPLE,
            )
            inputs = await repo.game_elo_inputs(
                session, game_ids=list(dict.fromkeys(r.game_id for r in rows))
            )
        return rows, inputs

    rows, inputs = await _retrying(read)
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


def _connection_lost(exc: BaseException) -> bool:
    if isinstance(exc, DBAPIError):
        return exc.connection_invalidated or isinstance(exc, (OperationalError, InterfaceError))
    return isinstance(exc, (OSError, TimeoutError))


async def _retrying[T](
    op: Callable[[], Awaitable[T]], *, log: Callable[[str], None] | None = None
) -> T:
    """Run one database step, again after a pause when the connection was lost.

    Phase 282 review: a tunnel that reconnected for a few seconds (the home IP rotating, prod's
    nightly reboot) ended the run with the batch in hand, minutes of search, unstored. Every step
    passed here is safe to repeat: reads, and writes that are one transaction each (a window
    stored twice is refused by the pool's unique index and counted as a duplicate)."""
    for attempt in range(1, DB_ATTEMPTS + 1):
        try:
            return await op()
        except (DBAPIError, OSError, TimeoutError) as exc:
            if attempt == DB_ATTEMPTS or not _connection_lost(exc):
                raise
            if log is not None:
                log(
                    f"  connection lost ({type(exc).__name__}), retry {attempt} of {DB_ATTEMPTS - 1}"
                )
            await asyncio.sleep(DB_RETRY_SECONDS)
    raise AssertionError("unreachable: the last attempt returns or raises")


def _violation(exc: IntegrityError) -> StoreOutcome | None:
    """What a refused insert means: the pool already holds this anchor, or the game is gone.
    None for any other constraint: that is a defect and must end the run."""
    state = getattr(exc.orig, "sqlstate", None)
    if state == _UNIQUE_VIOLATION and _POOL_ANCHOR_INDEX in str(exc.orig):
        return "duplicate"
    if state == _FOREIGN_KEY_VIOLATION:
        return "gone"
    return None


async def _store_window(session_maker: SessionMaker, window: NewWindow) -> StoreOutcome:
    """One window in its own transaction. "duplicate": the pool already holds this anchor (the
    app's refill stored it since the sample was read). "gone": its game was deleted since.

    Bug fix (Phase 282 review): every IntegrityError was read as a duplicate, so a window that
    broke any other constraint was skipped silently and its cell ended as "given up"."""
    try:
        async with session_maker() as session, session.begin():
            await repo.insert_window(session, window)
    except IntegrityError as exc:
        outcome = _violation(exc)
        if outcome is None:
            raise
        return outcome
    return "stored"


async def _store_rejections(
    session_maker: SessionMaker,
    rejections: Sequence[tuple[int, int]],
    *,
    by_exclusion: bool = False,
) -> int:
    """The batch's rejections in one transaction; returns how many were written. A rejection
    whose game was deleted since is skipped (bug fix, Phase 282 review: its foreign-key error
    ended the run and lost the other rejections of the batch). `by_exclusion`: the candidates
    only the question exclusions turned down (Phase 285, `repo.reject_anchor`)."""
    written = 0
    async with session_maker() as session, session.begin():
        for game_id, ply in rejections:
            try:
                async with session.begin_nested():
                    await repo.reject_anchor(
                        session, game_id=game_id, ply=ply, by_exclusion=by_exclusion
                    )
            except IntegrityError as exc:
                if _violation(exc) != "gone":
                    raise
                continue
            written += 1
    return written


async def _count_stock(session_maker: SessionMaker, cell: Cell) -> int:
    async def read() -> int:
        async with session_maker() as session:
            return await repo.count_pool_in_cell(
                session, low=cell[0], high=cell[1], include_high=_includes_high(cell)
            )

    return await _retrying(read)


async def _store(
    session_maker: SessionMaker,
    built: prep.Built,
    report: CellReport,
    log: Callable[[str], None],
) -> None:
    # Counted again: the batch took minutes, and the app's refill or a second fill process may
    # have stored windows of this cell since. What the cell no longer lacks is not stored.
    report.stock = await _count_stock(session_maker, report.cell)
    for window in built.windows:
        if report.short <= 0:
            report.surplus += 1
            continue
        outcome = await _retrying(lambda w=window: _store_window(session_maker, w), log=log)
        if outcome == "stored":
            report.built += 1
            report.stock += 1
        elif outcome == "duplicate":
            report.duplicates += 1
        else:
            report.gone += 1
    if built.rejections:
        report.rejected += await _retrying(
            lambda: _store_rejections(session_maker, built.rejections), log=log
        )
    if built.exclusions:
        report.excluded += await _retrying(
            lambda: _store_rejections(session_maker, built.exclusions, by_exclusion=True), log=log
        )


async def _build_batch(
    rows: Sequence[AnchorRow],
    *,
    short: int,
    workers: int,
    session_maker: SessionMaker,
    new_grader: Callable[[], Grader],
    new_asker: Callable[[], Asker],
    rng: random.Random,
    stop: _Stop,
) -> tuple[prep.Built, int, int, str]:
    """Build up to `short` windows from the candidates, on up to `workers` builders at once.
    Returns what was built, the searches it cost, how many of them came back empty, and the
    exception of a Maia inference that raised ("" when none did). A stop request cancels the
    builders; the windows they had finished are returned."""
    # Never more builders than missing windows, and the missing windows are dealt out exactly,
    # so a batch cannot store more than the cell lacks.
    chunks = _chunks_by_game(rows, min(workers, short))
    shares = [
        short // len(chunks) + (1 if i < short % len(chunks) else 0) for i in range(len(chunks))
    ]
    graders = [new_grader() for _ in chunks]
    askers = [new_asker() for _ in chunks]
    parts = [prep.Built() for _ in chunks]
    builders = asyncio.gather(
        *(
            # Bug fix (Phase 282 review): a tunnel lost while a builder read its games ended the
            # run. Safe to repeat: the builder reads everything before its first search.
            _retrying(
                partial(
                    prep.build_anchored,
                    chunk,
                    count=share,
                    prepared_for=None,
                    grader=grader,
                    asker=asker,
                    # One generator per builder, seeded from the run's: builders run interleaved.
                    rng=random.Random(rng.random()),
                    out=part,
                    session_maker=session_maker,
                )
            )
            for chunk, share, grader, asker, part in zip(
                chunks, shares, graders, askers, parts, strict=True
            )
        )
    )
    stop.current = builders
    try:
        await builders
    except asyncio.CancelledError:
        # Ctrl-C: `_Stop.request` cancelled the builders. Anything else is not ours to swallow.
        if not stop.requested:
            raise
    finally:
        stop.current = None
    merged = prep.Built()
    for part in parts:
        merged.windows.extend(part.windows)
        merged.rejections.extend(part.rejections)
        merged.exclusions.extend(part.exclusions)
    return (
        merged,
        sum(grader.searches for grader in graders),
        sum(grader.failed_searches for grader in graders),
        next((failure for asker in askers if (failure := _maia_failure(asker))), ""),
    )


def _maia_failure(asker: Asker) -> str:
    """The exception of an inference that raised on this asker, as text; "" when none did."""
    if not asker.failures:
        return ""
    return getattr(asker, "last_failure", "") or "a Maia inference raised"


async def _fill_round(
    reports: Sequence[CellReport],
    sample: Sample,
    *,
    session_maker: SessionMaker,
    new_grader: Callable[[], Grader],
    new_asker: Callable[[], Asker],
    workers: int,
    rng: random.Random,
    stop: _Stop,
    log: Callable[[str], None],
) -> None:
    """One round: every open cell builds from its share of the sample."""
    for report in reports:
        if not report.open or stop.ended:
            continue
        rows = sample.by_cell.get(report.cell, [])
        report.rounds += 1
        stored_before = report.built
        # Counted again before the search: another writer may have filled the cell since.
        report.stock = await _count_stock(session_maker, report.cell)
        if rows and report.short > 0:
            built, searches, failed, maia_failure = await _build_batch(
                rows,
                short=report.short,
                workers=workers,
                session_maker=session_maker,
                new_grader=new_grader,
                new_asker=new_asker,
                rng=rng,
                stop=stop,
            )
            report.searches += searches
            report.failed_searches += failed
            await _store(session_maker, built, report, log)
            # Bug fix (Phase 282 review): a dead or starved engine answers no search, no
            # candidate is rejected and nothing is built, which read as "supply exhausted"
            # (exit 2, "run it again later"). It is its own ending now. Not after a stop
            # request: Ctrl-C reaches the engines too and their searches fail.
            if searches > 0 and failed == searches and not stop.requested:
                stop.engine_failed = True
                log(f"  {report.low}-{report.high}: all {searches} searches came back empty")
                return
            # Second review (Phase 285): a Maia inference that raises is read as "no answer" by
            # the build, so nothing is built or rejected and the cell was given up as "supply
            # exhausted" after five rounds of searches. It ends the run, after what the batch
            # built was stored.
            if maia_failure and not stop.requested:
                stop.maia_failed = maia_failure
                log(f"  {report.low}-{report.high}: a Maia inference raised: {maia_failure}")
                return
        if stop.requested:
            return
        report.barren = report.barren + 1 if report.built == stored_before else 0
        report.gave_up = report.short > 0 and report.barren >= MAX_BARREN_ROUNDS
        log(
            f"  {report.low}-{report.high}: {len(rows)} candidates, "
            f"stock {report.stock}/{report.target}" + (" (given up)" if report.gave_up else "")
        )


async def _reports(
    session_maker: SessionMaker, cells: Sequence[Cell], target: int
) -> list[CellReport]:
    return [
        CellReport(
            low=cell[0],
            high=cell[1],
            target=target,
            stock=await _count_stock(session_maker, cell),
        )
        for cell in cells
    ]


def summary(reports: Sequence[CellReport], *, execute: bool) -> str:
    """The closing table; the dry run's column says what one sample found."""
    header = (
        "cell        stock  target  built  dupl  rejected  excluded  searches  failed  rounds  note"
        if execute
        else "cell        stock  target  missing  candidates in one sample"
    )
    lines = [header]
    for r in reports:
        label = f"{r.low}-{r.high}"
        if execute:
            notes = ["GAVE UP, still short" if r.gave_up else ("short" if r.short else "")]
            if r.gone:
                notes.append(f"{r.gone} skipped, game deleted")
            if r.surplus:
                notes.append(f"{r.surplus} not stored, cell filled by another writer")
            note = "; ".join(n for n in notes if n)
            lines.append(
                f"{label:<10} {r.stock:>6} {r.target:>7} {r.built:>6} {r.duplicates:>5} "
                f"{r.rejected:>9} {r.excluded:>9} {r.searches:>9} {r.failed_searches:>7} "
                f"{r.rounds:>7}  {note}"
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
    new_asker: Callable[[], Asker] | None = None,
    execute: bool,
    cells: Sequence[Cell],
    target: int = POOL_FILL_CELL_TARGET,
    workers: int = DEFAULT_WORKERS,
    percents: Sequence[float] = SAMPLE_PERCENTS,
    rng: random.Random | None = None,
    stop: _Stop | None = None,
    log: Callable[[str], None] = print,
) -> list[CellReport]:
    """Fill the cells (or, without `execute`, report what is missing). `new_grader` and
    `new_asker` are needed only to execute; tests pass stubs and their own session maker."""
    stop = stop or _Stop()
    rng = rng or random.Random()
    reports = await _reports(session_maker, cells, target)
    if not execute:
        await _dry_run(reports, session_maker=session_maker, percents=percents)
        return reports
    if new_grader is None or new_asker is None:
        raise ValueError("an executing run needs a grader and an asker")
    percent_index = 0
    round_no = 0
    while any(r.open for r in reports) and not stop.ended:
        round_no += 1
        open_cells = [r.cell for r in reports if r.open]
        sample = await draw_sample(session_maker, open_cells, percent=percents[percent_index])
        log(f"round {round_no}: sample of {percents[percent_index]:g}% of the games")
        await _fill_round(
            reports,
            sample,
            session_maker=session_maker,
            new_grader=new_grader,
            new_asker=new_asker,
            workers=workers,
            rng=rng,
            stop=stop,
            log=log,
        )
        percent_index = _next_percent_index(percent_index, sample, percents)
    return reports


def exit_code_for(
    reports: Sequence[CellReport], *, execute: bool, stop: _Stop | None = None
) -> int:
    """3 when the engine answered no search of a batch, 1 when a Maia inference raised, 130
    after a stop request, 2 when an executing run left a cell below its target."""
    if stop is not None and stop.engine_failed:
        return EXIT_ENGINE_FAILED
    if stop is not None and stop.maia_failed:
        return EXIT_FAILED
    if stop is not None and stop.requested:
        return EXIT_STOPPED
    return EXIT_CELL_SHORT if execute and any(r.short for r in reports) else EXIT_OK


def _git(*args: str) -> tuple[int, str]:
    """A git command in this checkout: its exit code and stdout; 127 when git cannot run."""
    try:
        out = subprocess.run(
            ["git", *args], capture_output=True, text=True, check=False, cwd=PROJECT_ROOT
        )
    except OSError:
        return 127, ""
    return out.returncode, out.stdout


def checkout_label(git: GitFn = _git) -> str:
    """The checkout's commit, with `-dirty` when the code that grades has uncommitted changes."""
    code, head = git("rev-parse", "--short", "HEAD")
    if code != 0 or not head.strip():
        return "unknown"
    _, changes = git("status", "--porcelain", "--", "app/", "scripts/threat_check/")
    return head.strip() + ("-dirty" if changes.strip() else "")


def deployed_code_problem(git: GitFn = _git) -> str | None:
    """Why this checkout must not write keys to prod, or None when its `app/` is the deployed one.

    Phase 282 review: the windows are graded by this checkout's rules and stamped with its
    rules version. From a branch with another version the app serves none of them and deletes
    them at its next preparation; with the same version and other grader code it serves keys
    the deployed rules would not produce, and nothing can tell afterwards."""
    code, changes = git("status", "--porcelain", "--", "app/")
    if code != 0:
        return "git status failed: is this a git checkout?"
    if changes.strip():
        return "app/ has uncommitted changes"
    code, _ = git("rev-parse", "--verify", "--quiet", DEPLOYED_REF)
    if code != 0:
        return f"no {DEPLOYED_REF} here: run `git fetch origin production`"
    code, _ = git("diff", "--quiet", DEPLOYED_REF, "HEAD", "--", "app/")
    if code != 0:
        return f"app/ differs from {DEPLOYED_REF} (fetch it, then check out the deployed commit)"
    return None


# Phase 285: what a run says when it cannot load Maia.
MAIA_MISSING: Final[str] = (
    "Maia is not available in this environment: a threat question is asked only when Maia gives "
    "its key enough, so nothing can be judged. Run it with `uv run --group maia-inference python "
    "...`. Nothing was written."
)
# One ONNX Runtime thread per inference, as in the app: the run's workers call it side by side.
MAIA_THREADS: Final[int] = 1


async def maia_started() -> bool:
    """Load the Maia model in this process (Phase 285); False when it cannot be loaded."""
    await maia_engine.start_maia(intra_op_num_threads=MAIA_THREADS)
    return maia_engine.is_maia_available()


async def waiting_for_regrade(session_maker: SessionMaker) -> int:
    """Unserved pool windows of older rules that `regrade_windows.py` would bring back."""
    async with session_maker() as session:
        return await repo.count_regradable_pool(session)


def regrade_notice(waiting: int, *, execute: bool, skip: bool) -> tuple[str | None, bool]:
    """What to say about `waiting` pool windows of older rules, and whether the run must not
    start. An executing run is refused unless the check is skipped; a dry run only reports."""
    if not waiting:
        return None, False
    refused = execute and not skip
    return (
        f"{waiting} unserved pool windows of older rules wait for a regrade: run "
        "scripts/threat_check/regrade_windows.py first (they still hold their anchors)."
        + (" Nothing was written." if refused else ""),
        refused,
    )


def checkout_migrations() -> tuple[str | None, frozenset[str]]:
    """The Alembic head of this checkout and every revision it knows (no database needed)."""
    scripts = ScriptDirectory.from_config(AlembicConfig(str(PROJECT_ROOT / "alembic.ini")))
    known = frozenset(rev.revision for rev in scripts.walk_revisions())
    return scripts.get_current_head(), known


async def schema_behind(
    session_maker: SessionMaker,
    migrations: Callable[[], tuple[str | None, frozenset[str]]] = checkout_migrations,
) -> str | None:
    """Why this checkout cannot work on the database: it is at an older migration than the
    checkout's head, so columns the run reads are missing, or it carries no revision at all (an
    empty or missing `alembic_version`). None when it is at the head, or at a revision this
    checkout does not know (a newer app; `newer_rules_in_db` judges that).

    Phase 285: found by a dry regrade against prod before the deploy. Every window raised an
    error on the missing `maia_policy` column, and the dry run still ended with exit 0."""
    try:
        async with session_maker() as session:
            stored = (
                await session.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar_one_or_none()
    except ProgrammingError:
        # No `alembic_version` table: a database Alembic never touched.
        stored = None
    head, known = migrations()
    if stored is None:
        return (
            "the database carries no migration revision (`alembic_version` is empty or "
            f"missing), this checkout is at {head}. Nothing was written."
        )
    if stored == head or stored not in known:
        return None
    return (
        f"the database is at migration {stored}, this checkout at {head}: deploy (or run "
        "`alembic upgrade head`) first. Nothing was written."
    )


async def newer_rules_in_db(session_maker: SessionMaker) -> int | None:
    """The highest rules version stored, when it is above this checkout's: an app with newer
    rules wrote to this database, and it would delete what this run stores."""
    async with session_maker() as session:
        newest = (
            await session.execute(select(func.max(ThreatCheckWindow.rules_version)))
        ).scalar_one()
    return newest if newest is not None and newest > THREAT_RULES_VERSION else None


def _selected_cells(min_elo: int, max_elo: int) -> list[Cell]:
    return [cell for cell in pool_fill_cells() if min_elo <= cell[0] < max_elo]


class _Log:
    """Prints a line and, with `--log-file`, appends it there. The script keeps its own log so
    the run needs no `| tee`: a pipe hid the exit code and broke on Ctrl-C (Phase 282 review)."""

    def __init__(self, path: Path | None) -> None:
        self._file = path.open("a", encoding="utf-8") if path is not None else None

    def __call__(self, line: str) -> None:
        print(line, flush=True)
        if self._file is not None:
            self._file.write(line + "\n")
            self._file.flush()

    def close(self) -> None:
        if self._file is not None:
            self._file.close()


def _refusal(args: argparse.Namespace, cells: Sequence[Cell]) -> str | None:
    """Why the run does not start, before any connection is opened."""
    if not cells:
        return "no cell of the grid lies in that range"
    if args.db == "prod" and args.execute and not args.skip_deployed_check:
        problem = deployed_code_problem()
        if problem is not None:
            return f"not the deployed code: {problem}. Nothing was written."
    return None


def _banner(args: argparse.Namespace, cells: Sequence[Cell], url: str) -> str:
    mode = "EXECUTE: writes windows and rejections" if args.execute else "dry run: read-only"
    target = make_url(url)
    unchecked = ", DEPLOYED CHECK SKIPPED" if args.db == "prod" and args.skip_deployed_check else ""
    return (
        f"fill_pool --db {args.db} ({mode}), database {target.host}:{target.port}/"
        f"{target.database}, rules version {THREAT_RULES_VERSION}, checkout {checkout_label()}"
        f"{unchecked}, {len(cells)} cells, target {args.target}, workers {args.workers}"
    )


async def run(args: argparse.Namespace) -> int:
    log = _Log(Path(args.log_file) if args.log_file else None)
    try:
        return await _run(args, log)
    finally:
        log.close()


async def _run(args: argparse.Namespace, log: _Log) -> int:
    cells = _selected_cells(args.min_elo, args.max_elo)
    refusal = _refusal(args, cells)
    if refusal is not None:
        log(refusal)
        return EXIT_REFUSED
    execute: bool = args.execute
    # Phase 285: before any connection is opened. Without Maia no window can be judged.
    if execute and not await maia_started():
        log(MAIA_MISSING)
        return EXIT_REFUSED
    url = db_url_for_target(args.db)
    log(_banner(args, cells, url))
    # A dry run cannot write: every transaction on its connections is read-only.
    connect_args = {} if execute else {"server_settings": {"default_transaction_read_only": "on"}}
    engine = create_async_engine(
        url,
        pool_size=args.workers,
        max_overflow=0,
        # A pooled connection the tunnel dropped is replaced when it is next used.
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    stop = _Stop()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.request)
        except NotImplementedError:
            # Windows (Git Bash): no loop signal handlers. Ctrl-C then ends the run between two
            # windows at worst, and every stored window is already committed.
            pass
    pool: EnginePool | None = None
    started = time.monotonic()
    try:
        behind = await schema_behind(session_maker)
        if behind is not None:
            log(behind)
            return EXIT_REFUSED
        newer = await newer_rules_in_db(session_maker)
        if newer is not None:
            log(
                f"the database holds windows of rules version {newer}, this checkout is at "
                f"{THREAT_RULES_VERSION}: it is older than the app. Nothing was written."
            )
            return EXIT_REFUSED
        notice, refused = regrade_notice(
            await waiting_for_regrade(session_maker),
            execute=execute,
            skip=args.skip_regrade_check,
        )
        if notice is not None:
            log(notice)
        if refused:
            return EXIT_REFUSED
        if execute:
            pool = EnginePool(size=args.workers)
            await pool.start()
            search = pool_search(pool)
        reports = await fill(
            session_maker=session_maker,
            new_grader=(lambda: EngineGrader(search=search)) if pool is not None else None,
            new_asker=MaiaAsker if execute else None,
            execute=execute,
            cells=cells,
            target=args.target,
            workers=args.workers,
            stop=stop,
            log=log,
        )
    finally:
        if pool is not None:
            await pool.stop()
        await engine.dispose()
    log(summary(reports, execute=execute))
    ending = " (stopped early)" if stop.requested else ""
    if stop.engine_failed:
        ending = " (ENGINE FAILED: no search of a batch was answered; nothing was rejected)"
    if stop.maia_failed:
        ending = (
            f" (MAIA FAILED: {stop.maia_failed}; what was built is stored, nothing was rejected)"
        )
    log(f"{time.monotonic() - started:.0f} s{ending}")
    return exit_code_for(reports, execute=execute, stop=stop)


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
    parser.add_argument("--log-file", help="append every line the run prints to this file")
    parser.add_argument(
        "--skip-deployed-check",
        action="store_true",
        help=f"write to prod although app/ is not {DEPLOYED_REF}'s (the keys may be wrong)",
    )
    parser.add_argument(
        "--skip-regrade-check",
        action="store_true",
        help="fill although pool windows of older rules wait for regrade_windows.py",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(parse_args())))
