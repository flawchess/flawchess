"""Packed pv lines (Phase 290): the Python codec, its SQL twins and the column type."""

import json
from collections.abc import AsyncIterator
from types import ModuleType
from typing import Any

import pytest
import pytest_asyncio
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.pv_lines import (
    PACKED_MATE_BASE,
    PACKED_MATE_MAX,
    PvNode,
    pack_pv_lines,
    unpack_pv_lines,
)
from scripts import check_pv_line_packing as check_module
from scripts.check_pv_line_packing import load_migration

_PLACEHOLDER = PvNode(b=None, bm=None, s=None, sm=None, su="")


def _node(
    b: int | None = None,
    bm: int | None = None,
    s: int | None = None,
    sm: int | None = None,
    su: str = "",
) -> PvNode:
    return PvNode(b=b, bm=bm, s=s, sm=sm, su=su)


_THIRTEEN_NODES: list[PvNode] = [
    _node(b=30 - k, s=12 - 3 * k, su="g1f3") if k % 2 == 0 else _PLACEHOLDER for k in range(13)
]

LINES: dict[str, list[PvNode]] = {
    "empty": [],
    "centipawns": [_node(b=-120, s=35, su="e2e4")],
    "zero": [_node(b=0, s=0, su="a1a2")],
    "clamped": [_node(b=10000, s=-10000, su="h8h7")],
    "mates": [_node(bm=3, sm=-7, su="d1h5"), _PLACEHOLDER, _node(bm=1, s=900, su="d1h5")],
    "mate_zero": [_node(bm=0, su=""), _node(sm=0, b=5, su="b1c3")],
    "largest_mates": [_node(bm=200, sm=-200, su="c7c8q")],
    "promotions": [_node(b=1, s=2, su=f"a7{file}8{p}") for file in "ab" for p in "nbrq"],
    "corner_squares": [_node(b=1, s=1, su=su) for su in ("a1h8", "h8a1", "h8h8", "a1a1")],
    "no_second_move": [_node(b=44)],
    "even_length": [_node(b=1, s=0, su="e7e5"), _PLACEHOLDER],
    "defender_data": [_node(b=1, s=0, su="e7e5"), _node(b=7, sm=-2, su="b8c6"), _node(b=3)],
    "thirteen_nodes": _THIRTEEN_NODES,
}


@pytest.mark.parametrize("name", LINES)
def test_python_round_trip(name: str) -> None:
    packed = pack_pv_lines(LINES[name])
    assert len(packed) == 3 * len(LINES[name])
    assert all(v is None or -32768 <= v <= 32767 for v in packed)
    assert unpack_pv_lines(packed) == LINES[name]


def test_documented_values() -> None:
    """The format itself, so that it cannot change together with its reader."""
    assert pack_pv_lines([_node(b=-50, sm=-3, su="e2e4")]) == [-50, -20003, 12 * 512 + 28 * 8]
    assert pack_pv_lines([_node(bm=0, s=7, su="a7a8q")]) == [20000, 7, 48 * 512 + 56 * 8 + 5]
    assert pack_pv_lines([_PLACEHOLDER]) == [None, None, None]


@pytest.mark.parametrize(
    "node",
    [
        _node(b=PACKED_MATE_BASE),
        _node(s=-PACKED_MATE_BASE, su="e2e4"),
        _node(bm=PACKED_MATE_MAX + 1),
        _node(sm=-PACKED_MATE_MAX - 1, su="e2e4"),
        _node(b=1, bm=1),
        _node(su="e2e9"),
        _node(su="e7e8k"),
        _node(su="0000"),
        {"b": 1.5, "bm": None, "s": None, "sm": None, "su": ""},
    ],
)
def test_values_that_do_not_fit_raise(node: Any) -> None:
    with pytest.raises(ValueError, match="pv line"):
        pack_pv_lines([node])


def test_broken_length_raises() -> None:
    with pytest.raises(ValueError, match="multiple"):
        unpack_pv_lines([1, 2])


async def _create_functions(conn: AsyncConnection) -> None:
    migration = load_migration()
    await conn.exec_driver_sql(migration.PACK_FUNCTION_SQL)
    await conn.exec_driver_sql(migration.UNPACK_FUNCTION_SQL)


@pytest.mark.asyncio
async def test_sql_functions_match_python(test_engine: Any) -> None:
    """The migration's SQL writes what Python reads, and its way back gives the old JSONB."""
    async with test_engine.connect() as conn:
        await _create_functions(conn)
        for name, line in LINES.items():
            row = (
                await conn.execute(
                    sa.text(
                        "SELECT phase_290_pack_pv_lines(CAST(:j AS jsonb)) AS packed,"
                        " phase_290_unpack_pv_lines(phase_290_pack_pv_lines(CAST(:j AS jsonb)))"
                        "   = CAST(:j AS jsonb) AS same"
                    ),
                    {"j": json.dumps(line)},
                )
            ).one()
            assert row.packed == pack_pv_lines(line), name
            assert row.same is True, name
        nulls = await conn.execute(
            sa.text("SELECT phase_290_pack_pv_lines(NULL), phase_290_unpack_pv_lines(NULL)")
        )
        assert tuple(nulls.one()) == (None, None)
        await conn.rollback()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad",
    [
        "null",
        '{"b": 1}',
        '[{"b": 20000, "bm": null, "s": null, "sm": null, "su": ""}]',
        '[{"b": null, "bm": null, "s": -25000, "sm": null, "su": "e2e4"}]',
        '[{"b": 1, "bm": 2, "s": null, "sm": null, "su": ""}]',
        '[{"b": null, "bm": 12768, "s": null, "sm": null, "su": ""}]',
        '[{"b": null, "bm": null, "s": null, "sm": -12768, "su": ""}]',
        '[{"b": 1.5, "bm": null, "s": null, "sm": null, "su": ""}]',
        '[{"b": 1, "bm": null, "s": 1, "sm": null, "su": "e2e9"}]',
    ],
)
async def test_sql_pack_raises_on_values_that_do_not_fit(test_engine: Any, bad: str) -> None:
    """A bad stored value stops the migration instead of turning into something else."""
    async with test_engine.connect() as conn:
        await _create_functions(conn)
        with pytest.raises(DBAPIError):
            await conn.execute(
                sa.text("SELECT phase_290_pack_pv_lines(CAST(:j AS jsonb))"), {"j": bad}
            )
        await conn.rollback()


@pytest.mark.asyncio
async def test_sql_unpack_raises_on_an_incomplete_node(test_engine: Any) -> None:
    """The way back must not drop a value silently."""
    async with test_engine.connect() as conn:
        await _create_functions(conn)
        with pytest.raises(DBAPIError):
            await conn.execute(sa.text("SELECT phase_290_unpack_pv_lines('{1,2,3,4}')"))
        await conn.rollback()


# ─── The migration and the check script on a table with rows ──────────────────
#
# Both name the table without a schema, so a scratch schema first in the search path gives them a
# `game_flaws` of their own.

_SCRATCH_SCHEMA = "phase_290_scratch"
_CREATE_JSONB_TABLE = (
    f"CREATE TABLE {_SCRATCH_SCHEMA}.game_flaws (user_id int, game_id bigint, ply smallint,"
    " fen text, allowed_pv_lines jsonb, missed_pv_lines jsonb,"
    " PRIMARY KEY (user_id, game_id, ply))"
)
_ALL_ROWS = "SELECT ply, allowed_pv_lines::text, missed_pv_lines::text FROM game_flaws ORDER BY ply"


@pytest_asyncio.fixture
async def scratch_engine(test_engine: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    """An engine whose `game_flaws` holds every line of `LINES` as JSONB, plus NULLs."""
    engine = create_async_engine(
        test_engine.url,
        poolclass=NullPool,
        connect_args={"server_settings": {"search_path": f"{_SCRATCH_SCHEMA},public"}},
    )
    async with engine.begin() as conn:
        await conn.exec_driver_sql(f"DROP SCHEMA IF EXISTS {_SCRATCH_SCHEMA} CASCADE")
        await conn.exec_driver_sql(f"CREATE SCHEMA {_SCRATCH_SCHEMA}")
        await conn.exec_driver_sql(_CREATE_JSONB_TABLE)
        await conn.exec_driver_sql(
            f"CREATE INDEX ix_game_flaws_blob_backfill ON {_SCRATCH_SCHEMA}.game_flaws (game_id)"
            " WHERE allowed_pv_lines IS NULL"
        )
        await conn.execute(
            sa.text(
                "INSERT INTO game_flaws VALUES"
                " (1, 1, :ply, 'x', CAST(:allowed AS jsonb), CAST(:missed AS jsonb))"
            ),
            [
                {"ply": ply, "allowed": json.dumps(line), "missed": None if ply % 3 else "[]"}
                for ply, line in enumerate(LINES.values())
            ]
            + [{"ply": len(LINES), "allowed": None, "missed": None}],
        )
    yield engine
    async with engine.begin() as conn:
        await conn.exec_driver_sql(f"DROP SCHEMA {_SCRATCH_SCHEMA} CASCADE")
    await engine.dispose()


async def _migrate(engine: AsyncEngine, migration: ModuleType, direction: str) -> None:
    def run(sync_conn: sa.Connection) -> None:
        with Operations.context(MigrationContext.configure(sync_conn)):
            getattr(migration, direction)()

    async with engine.begin() as conn:
        await conn.run_sync(run)


async def _all_rows(engine: AsyncEngine) -> list[tuple[Any, ...]]:
    async with engine.connect() as conn:
        return [tuple(row) for row in await conn.exec_driver_sql(_ALL_ROWS)]


@pytest.mark.asyncio
async def test_migration_converts_the_rows_and_back(scratch_engine: AsyncEngine) -> None:
    migration = load_migration()
    index_sql = (
        "SELECT count(*) FROM pg_indexes"
        f" WHERE schemaname = '{_SCRATCH_SCHEMA}' AND indexname = 'ix_game_flaws_blob_backfill'"
    )
    before = await _all_rows(scratch_engine)

    await _migrate(scratch_engine, migration, "upgrade")
    async with scratch_engine.connect() as conn:
        stored = (
            await conn.exec_driver_sql("SELECT allowed_pv_lines FROM game_flaws ORDER BY ply")
        ).scalars()
        assert list(stored) == [*(pack_pv_lines(line) for line in LINES.values()), None]
        assert (await conn.exec_driver_sql(index_sql)).scalar_one() == 0

    await _migrate(scratch_engine, migration, "downgrade")
    assert await _all_rows(scratch_engine) == before
    async with scratch_engine.connect() as conn:
        assert (await conn.exec_driver_sql(index_sql)).scalar_one() == 1


@pytest.mark.asyncio
async def test_migration_rolls_back_when_the_counts_change(
    scratch_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    migration = load_migration()
    before = await _all_rows(scratch_engine)
    monkeypatch.setattr(
        migration,
        "ALTER_TO_PACKED_SQL",
        "ALTER TABLE game_flaws ALTER COLUMN allowed_pv_lines TYPE smallint[] USING NULL,"
        " ALTER COLUMN missed_pv_lines TYPE smallint[]"
        " USING phase_290_pack_pv_lines(missed_pv_lines)",
    )
    with pytest.raises(RuntimeError, match="changed the counts"):
        await _migrate(scratch_engine, migration, "upgrade")
    assert await _all_rows(scratch_engine) == before


@pytest.mark.asyncio
async def test_migration_notices_a_stopped_container_during_the_rewrite(
    scratch_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the interval the rewrite and its exclusive lock outlive a dead client (290 review)."""
    migration = load_migration()
    monkeypatch.setattr(
        migration,
        "ALTER_TO_PACKED_SQL",
        "DO $$ BEGIN RAISE EXCEPTION 'interval %',"
        " current_setting('client_connection_check_interval'); END $$",
    )
    with pytest.raises(DBAPIError, match="interval 5s"):
        await _migrate(scratch_engine, migration, "upgrade")


async def _run_check(engine: AsyncEngine) -> check_module.CheckResult | None:
    return await check_module.check_all(check_module.check_engine(engine), connections=2)


@pytest.mark.asyncio
async def test_check_script_reads_every_row(scratch_engine: AsyncEngine) -> None:
    await check_module.install_functions(scratch_engine)
    result = await _run_check(scratch_engine)
    empty_lines = len(range(0, len(LINES), 3))
    rows = len(LINES) + 1
    assert result == check_module.CheckResult(rows, len(LINES) + empty_lines, 0, rows)
    assert check_module.exit_code(result) == check_module.EXIT_OK


@pytest.mark.asyncio
async def test_check_script_finds_shapes_the_migration_would_convert_silently(
    scratch_engine: AsyncEngine,
) -> None:
    """An extra key passes `pack` and the migration's counts, so only this comparison sees it."""
    await check_module.install_functions(scratch_engine)
    extra_key = json.dumps([{**_node(b=10, s=5, su="e2e4"), "d": 22}])
    async with scratch_engine.begin() as conn:
        await conn.execute(
            sa.text("UPDATE game_flaws SET missed_pv_lines = CAST(:j AS jsonb) WHERE ply = 1"),
            {"j": extra_key},
        )
    result = await _run_check(scratch_engine)
    assert result is not None and result.different == 1
    assert check_module.exit_code(result) == check_module.EXIT_DIFFERENT


@pytest.mark.asyncio
async def test_check_script_is_not_fooled_by_rows_that_move(
    scratch_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug class: with a snapshot per page range, a row updated during the run could move into a
    range that was already read. The run would miss it and still report success."""
    monkeypatch.setattr(check_module, "PAGES_PER_BATCH", 1)
    await check_module.install_functions(scratch_engine)
    async with scratch_engine.begin() as conn:
        # One row a page, so an updated row always lands on a new page behind the others.
        await conn.exec_driver_sql("ALTER TABLE game_flaws ALTER COLUMN fen SET STORAGE PLAIN")
        await conn.exec_driver_sql("UPDATE game_flaws SET fen = repeat('x', 7000)")
    engine = check_module.check_engine(scratch_engine)
    async with engine.connect() as holder:
        snapshot = (await holder.exec_driver_sql("SELECT pg_export_snapshot()")).scalar_one()
        pages = (await holder.exec_driver_sql(check_module._PAGES_SQL)).scalar_one()
        async with scratch_engine.begin() as writer:
            await writer.exec_driver_sql("UPDATE game_flaws SET fen = repeat('y', 7000)")
        lows = list(range(pages + 1))
        flaws, _, different = await check_module._check_ranges(engine, snapshot, lows, len(lows))
    assert (flaws, different) == (len(LINES) + 1, 0)


@pytest.mark.asyncio
async def test_check_script_reports_an_incomplete_run_and_packed_columns(
    scratch_engine: AsyncEngine,
) -> None:
    result = check_module.CheckResult(flaws=595, lines=1190, different=0, table_rows=600)
    assert check_module.exit_code(result) == check_module.EXIT_INCOMPLETE
    await _migrate(scratch_engine, load_migration(), "upgrade")
    assert await _run_check(scratch_engine) is None
    assert check_module.exit_code(None) == check_module.EXIT_NOT_JSONB


@pytest.mark.asyncio
async def test_check_script_reports_pages_it_did_not_read(
    scratch_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    await check_module.install_functions(scratch_engine)
    monkeypatch.setattr(check_module, "_PAGES_SQL", "SELECT -1")
    result = await _run_check(scratch_engine)
    assert result == check_module.CheckResult(0, 0, 0, len(LINES) + 1)
    assert check_module.exit_code(result) == check_module.EXIT_INCOMPLETE
