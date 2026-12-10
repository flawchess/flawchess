"""The one accessor of the stored eval convention (Phase 281, AC-2, D-02)."""

from __future__ import annotations

from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import aliased

from app.models.game_position import (
    EVAL_ROW_OFFSET,
    GamePosition,
    eval_of_position_lateral_sql,
    eval_row_on,
    eval_row_on_sql,
    eval_row_ply,
)


def test_eval_of_position_q_is_on_row_q_minus_one() -> None:
    assert EVAL_ROW_OFFSET == 1
    assert [eval_row_ply(q) for q in (1, 2, 30)] == [0, 1, 29]


def test_position_zero_has_no_eval_row() -> None:
    """D-03: a custom start in the middlegame has no row before its entry."""
    assert eval_row_ply(0) is None


def test_sql_fragment_and_orm_clause_name_the_same_row() -> None:
    row = aliased(GamePosition, name="ev")
    clause = eval_row_on(row, 7, 11, 20).compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
    )
    assert str(clause) == "ev.user_id = 7 AND ev.game_id = 11 AND ev.ply = 19"
    assert eval_row_on_sql("ev", "7", "11", "20") == (
        "ev.user_id = 7 AND ev.game_id = 11 AND ev.ply = 20 - 1"
    )


def test_lateral_probe_is_one_primary_key_row() -> None:
    """The LIMIT 1 keeps the planner from pulling the probe up into a join (D-07)."""
    sql = eval_of_position_lateral_sql("ep", "s.user_id", "s.game_id", "s.span_min_ply")
    assert sql.startswith("LEFT JOIN LATERAL (")
    assert "s.span_min_ply - 1" in sql
    assert "LIMIT 1" in sql
    assert sql.rstrip().endswith(") ep ON true")
