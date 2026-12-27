"""Check that every stored pv line survives the Phase 290 packing, before the release converts it.

The migration `d3a7c5e9f1b2` rewrites `game_flaws.allowed_pv_lines` / `missed_pv_lines` from JSONB to
`smallint[]` while the site is down, so it only compares counts. This script does the full comparison
beforehand, with the migration's own SQL functions: `unpack(pack(line))` must equal the stored
JSONB for every line. A value the format cannot hold makes `pack` raise, which stops the run.

It needs the two functions in the target database: `--install` creates them (a catalog change, no
table lock), `--drop` removes them. The migration replaces and drops them as well. All connections
read the same snapshot, so rows that are updated during the run are neither missed nor read twice, and
the number of rows read must be the number of rows in that snapshot.

Usage:
    uv run python scripts/check_pv_line_packing.py --db prod --install
    uv run python scripts/check_pv_line_packing.py --db prod --connections 3
    uv run python scripts/check_pv_line_packing.py --db prod --drop

--db prod needs bin/prod_db_tunnel.sh running. The database URL is never printed.

Exit codes:
    0  done, and no line differs
    1  at least one line differs, or `pack` raised (see the traceback)
    2  not every row was read
    3  the columns are not JSONB any more, nothing to check
"""

import argparse
import asyncio
import importlib.util
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Literal, NamedTuple

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

_REPO_ROOT: Path = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from app.core.config import db_url_for_target  # noqa: E402

DbTarget = Literal["dev", "benchmark", "prod"]
MIGRATION_PATH: Path = (
    _REPO_ROOT / "alembic/versions/20261227_230000_d3a7c5e9f1b2_phase_290_pack_pv_lines.py"
)
DEFAULT_CONNECTIONS: int = 3
MAX_CONNECTIONS: int = 8
# About 80 MB of heap per statement: a few seconds, so a dropped tunnel costs little.
PAGES_PER_BATCH: int = 10_000
PROGRESS_EVERY_BATCHES: int = 20

EXIT_OK: int = 0
EXIT_DIFFERENT: int = 1
EXIT_INCOMPLETE: int = 2
EXIT_NOT_JSONB: int = 3

_COLUMN_TYPE_SQL: str = (
    "SELECT format_type(atttypid, atttypmod) FROM pg_attribute"
    " WHERE attrelid = 'game_flaws'::regclass AND attname = 'missed_pv_lines'"
)
_PAGES_SQL: str = (
    "SELECT pg_relation_size('game_flaws') / current_setting('block_size')::bigint AS pages"
)
_ROUND_TRIP = "phase_290_unpack_pv_lines(phase_290_pack_pv_lines({c})) IS DISTINCT FROM {c}"
_CHECK_SQL: str = (
    "SELECT count(*) AS flaws,"
    " count(allowed_pv_lines) + count(missed_pv_lines) AS lines,"
    f" count(*) FILTER (WHERE {_ROUND_TRIP.format(c='allowed_pv_lines')})"
    f" + count(*) FILTER (WHERE {_ROUND_TRIP.format(c='missed_pv_lines')}) AS different"
    " FROM game_flaws WHERE ctid >= '({low},0)'::tid AND ctid < '({high},0)'::tid"
)


class CheckResult(NamedTuple):
    flaws: int
    lines: int
    different: int
    table_rows: int


def load_migration() -> ModuleType:
    """The migration module: its SQL is the single source of the two functions."""
    spec = importlib.util.spec_from_file_location("phase_290_migration", MIGRATION_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("phase 290 migration not found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def install_functions(engine: AsyncEngine) -> None:
    migration = load_migration()
    async with engine.begin() as conn:
        await conn.exec_driver_sql(migration.PACK_FUNCTION_SQL)
        await conn.exec_driver_sql(migration.UNPACK_FUNCTION_SQL)


async def drop_functions(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        for sql in load_migration().DROP_FUNCTIONS_SQL:
            await conn.exec_driver_sql(sql)


async def _check_ranges(
    engine: AsyncEngine, snapshot: str, lows: list[int], total: int
) -> tuple[int, int, int]:
    """Work off the shared list of page ranges on one connection, all in the given snapshot."""
    flaws = lines = different = 0
    async with engine.connect() as conn:
        await conn.exec_driver_sql(f"SET TRANSACTION SNAPSHOT '{snapshot}'")
        while lows:
            low = lows.pop()
            sql = _CHECK_SQL.format(low=low, high=low + PAGES_PER_BATCH)
            row = (await conn.exec_driver_sql(sql)).one()
            flaws, lines, different = flaws + row[0], lines + row[1], different + row[2]
            if row[2]:
                print(f"  {row[2]} different lines in pages {low} to {low + PAGES_PER_BATCH}")
            if len(lows) % PROGRESS_EVERY_BATCHES == 0:
                print(f"  {total - len(lows)}/{total} page ranges started", flush=True)
    return flaws, lines, different


async def check_all(engine: AsyncEngine, connections: int) -> CheckResult | None:
    """Compare every line of the table; None when the columns are not JSONB.

    The engine must open read-only REPEATABLE READ transactions (`check_engine`).
    """
    async with engine.connect() as conn:
        # Kept open until the end: the other connections import this snapshot. The size is read
        # after the export, so every row the snapshot sees lies within these pages.
        snapshot = str((await conn.exec_driver_sql("SELECT pg_export_snapshot()")).scalar_one())
        if (await conn.exec_driver_sql(_COLUMN_TYPE_SQL)).scalar_one() != "jsonb":
            return None
        pages = int((await conn.exec_driver_sql(_PAGES_SQL)).scalar_one())
        lows = list(range(0, pages + 1, PAGES_PER_BATCH))
        total = len(lows)
        # One AsyncConnection per task: never shared between coroutines.
        parts = await asyncio.gather(
            *(_check_ranges(engine, snapshot, lows, total) for _ in range(connections))
        )
        rows = int((await conn.exec_driver_sql("SELECT count(*) FROM game_flaws")).scalar_one())
    flaws, lines, different = (sum(values) for values in zip(*parts, strict=True))
    return CheckResult(flaws, lines, different, rows)


def check_engine(engine: AsyncEngine) -> AsyncEngine:
    return engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)


def exit_code(result: CheckResult | None) -> int:
    if result is None:
        return EXIT_NOT_JSONB
    if result.different:
        return EXIT_DIFFERENT
    return EXIT_OK if result.flaws == result.table_rows else EXIT_INCOMPLETE


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Full round-trip check of the packed pv lines.")
    parser.add_argument("--db", choices=["dev", "benchmark", "prod"], required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true", help="Create the two SQL functions.")
    mode.add_argument("--drop", action="store_true", help="Drop the two SQL functions.")
    parser.add_argument("--connections", type=int, default=DEFAULT_CONNECTIONS)
    args = parser.parse_args()
    if not 1 <= args.connections <= MAX_CONNECTIONS:
        parser.error(f"--connections must be between 1 and {MAX_CONNECTIONS}")
    return args


async def run(db: DbTarget, *, install: bool, drop: bool, connections: int) -> int:
    engine = create_async_engine(db_url_for_target(db), poolclass=NullPool)
    try:
        if install:
            await install_functions(engine)
            print(f"[{db}] functions created")
            return EXIT_OK
        if drop:
            await drop_functions(engine)
            print(f"[{db}] functions dropped")
            return EXIT_OK
        started = time.monotonic()
        result = await check_all(check_engine(engine), connections)
    finally:
        await engine.dispose()
    if result is None:
        print(f"[{db}] missed_pv_lines is not jsonb: nothing to check")
    else:
        print(
            f"[{db}] {result.flaws} of {result.table_rows} flaws read, {result.lines} lines,"
            f" {result.different} different, {time.monotonic() - started:.0f} s"
        )
    return exit_code(result)


def main() -> None:
    args = parse_args()
    sys.exit(
        asyncio.run(
            run(args.db, install=args.install, drop=args.drop, connections=args.connections)
        )
    )


if __name__ == "__main__":
    main()
