"""The indexes of game_positions: the migrated schema and the ORM declaration must agree.

game_positions is the largest table, so an index that only one side knows is expensive: a leftover
costs gigabytes and slows every write, a missing one turns a user query into a full scan.
"""

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.schema import CreateIndex

from app.models.game_position import GamePosition

pytestmark = pytest.mark.asyncio

_PRIMARY_KEY_INDEX = "game_positions_pkey"
_ENDGAME_INDEX = "ix_gp_user_endgame_span"
_MIGRATION_FILE = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "20261227_213000_b82ccfd602d7_slim_endgame_index_drop_opening_index.py"
)

_INDEXES_SQL = text(
    "SELECT c.relname AS name, i.indisvalid AS is_valid, pg_get_indexdef(i.indexrelid) AS indexdef "
    "FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "WHERE i.indrelid = 'public.game_positions'::regclass"
)


async def test_migrated_indexes_equal_the_orm_declaration(test_engine: AsyncEngine) -> None:
    async with test_engine.connect() as conn:
        rows = (await conn.execute(_INDEXES_SQL)).all()
    declared = {str(index.name) for index in GamePosition.metadata.tables["game_positions"].indexes}
    assert {row.name for row in rows} == declared | {_PRIMARY_KEY_INDEX}
    assert all(row.is_valid for row in rows)


async def test_endgame_index_keys_and_no_included_columns(test_engine: AsyncEngine) -> None:
    """The span aggregation needs exactly these keys; the evals come from a primary-key probe."""
    async with test_engine.connect() as conn:
        rows = (await conn.execute(_INDEXES_SQL)).all()
    indexdef = next(row.indexdef for row in rows if row.name == _ENDGAME_INDEX)
    assert indexdef == (
        "CREATE INDEX ix_gp_user_endgame_span ON public.game_positions USING btree "
        "(user_id, game_id, endgame_class, ply) WHERE (endgame_class IS NOT NULL)"
    )


async def test_orm_endgame_index_equals_the_migration_sql() -> None:
    """The index is pre-built on prod by hand, so a drift between the three texts stays unnoticed."""
    spec = importlib.util.spec_from_file_location("migration_b82ccfd602d7", _MIGRATION_FILE)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    table = GamePosition.metadata.tables["game_positions"]
    index = next(i for i in table.indexes if i.name == _ENDGAME_INDEX)
    orm_sql = str(CreateIndex(index, if_not_exists=True).compile(dialect=postgresql.dialect()))
    assert orm_sql == migration.CREATE_NEW_SQL.replace("CONCURRENTLY ", "")
