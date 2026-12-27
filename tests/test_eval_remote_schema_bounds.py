"""Bound-validation tests for worker eval-submit schemas.

An out-of-range value from a buggy/compromised worker used to flow through to the DB and
raise a DBAPIError → 500 → an unresolvable retry-loop. The schemas now reject it at the
API boundary (a ValidationError, which FastAPI renders as 422). These tests assert both
that valid/None payloads still pass and that each out-of-range field is rejected.
"""

from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.eval_remote import (
    EVAL_CP_MAX,
    EVAL_MATE_MAX,
    MAX_PLY,
    AtomicBlobNode,
    AtomicSecondBestEval,
    AtomicSubmitEval,
    EntrySubmitEval,
    FlawBlobSubmitEval,
)


def test_atomic_submit_eval_rejects_out_of_range() -> None:
    with pytest.raises(ValidationError):
        AtomicSubmitEval(ply=1, eval_cp=99999, eval_mate=None, best_move=None, pv=None)


def test_entry_submit_eval_rejects_out_of_range() -> None:
    with pytest.raises(ValidationError):
        EntrySubmitEval(game_id=1, ply=MAX_PLY + 1, eval_cp=None, eval_mate=None)
    # Valid payload still passes.
    EntrySubmitEval(game_id=1, ply=5, eval_cp=50, eval_mate=None)


_BLOB_NODE: dict[str, Any] = {
    "token": "10:missed:0",
    "best_cp": 35,
    "best_mate": None,
    "second_cp": 10,
    "second_mate": None,
    "second_uci": "e2e4",
}


@pytest.mark.parametrize("schema", [FlawBlobSubmitEval, AtomicBlobNode])
@pytest.mark.parametrize(
    "change",
    [
        {},
        {"best_cp": 10_000, "second_cp": -10_000},  # the engine wrapper's clamp
        {"best_cp": None, "best_mate": 200, "second_cp": None, "second_mate": -200},
        {"best_cp": None, "best_mate": 0},
        {"best_cp": EVAL_CP_MAX, "second_cp": -EVAL_CP_MAX},
        {"second_cp": None, "second_uci": None},
        {"second_uci": ""},
        {"second_uci": "a7a8q"},
    ],
)
def test_blob_node_accepts_what_workers_send(
    schema: type[FlawBlobSubmitEval | AtomicBlobNode], change: dict[str, Any]
) -> None:
    node = schema.model_validate(_BLOB_NODE | change)
    assert node.model_dump() == _BLOB_NODE | change


@pytest.mark.parametrize("schema", [FlawBlobSubmitEval, AtomicBlobNode])
@pytest.mark.parametrize(
    "change",
    [
        {"best_cp": EVAL_CP_MAX + 1},  # would read back as "mate 0"
        {"second_cp": -EVAL_CP_MAX - 1},
        {"best_cp": None, "best_mate": EVAL_MATE_MAX + 1},  # would overflow the smallint
        {"second_cp": None, "second_mate": -EVAL_MATE_MAX - 1},
        {"best_mate": 3},  # next to best_cp
        {"second_mate": 3},
        {"second_uci": "e2e9"},
        {"second_uci": "e7e8k"},
        {"second_uci": "0000"},
    ],
)
def test_blob_node_rejects_what_the_packed_line_cannot_hold(
    schema: type[FlawBlobSubmitEval | AtomicBlobNode], change: dict[str, Any]
) -> None:
    """Phase 290 AC-9: a 422 at the API boundary, not a failed write or a wrong mate."""
    with pytest.raises(ValidationError):
        schema.model_validate(_BLOB_NODE | change)


@pytest.mark.parametrize(
    "scores",
    [(EVAL_CP_MAX + 1, None), (-EVAL_CP_MAX - 1, None), (None, EVAL_MATE_MAX + 1), (35, 3)],
)
def test_position_evals_have_the_limits_of_the_packed_line(
    scores: tuple[int | None, int | None],
) -> None:
    """A position's evals become node 0 of a pv line later, also through the opening cache."""
    cp, mate = scores
    with pytest.raises(ValidationError):
        AtomicSubmitEval(ply=1, eval_cp=cp, eval_mate=mate, best_move=None, pv=None)
    with pytest.raises(ValidationError):
        AtomicSecondBestEval(ply=1, second_cp=cp, second_mate=mate, second_uci="e2e4")
