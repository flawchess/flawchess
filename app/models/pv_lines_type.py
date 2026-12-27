"""SQLAlchemy column type of the packed pv lines (Phase 290)."""

from typing import Any

from sqlalchemy import SmallInteger
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator

from app.core.pv_lines import PvNode, pack_pv_lines, unpack_pv_lines


class PackedPvLines(TypeDecorator[list[PvNode]]):
    """`list[PvNode]` in Python, `smallint[]` in the database (format: `app/core/pv_lines.py`).

    None binds as SQL NULL ("not computed yet"). The former JSONB column wrote `null::jsonb` for a
    bound None, which `IS NULL` never matched.

    In SQL expressions use `sqlalchemy.type_coerce(col, ARRAY(SmallInteger))` before subscripting:
    a subscript of this type would bind the index through `process_bind_param`.
    """

    impl = ARRAY(SmallInteger)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> list[int | None] | None:
        return None if value is None else pack_pv_lines(value)

    def process_result_value(self, value: Any, dialect: Dialect) -> list[PvNode] | None:
        return None if value is None else unpack_pv_lines(value)
