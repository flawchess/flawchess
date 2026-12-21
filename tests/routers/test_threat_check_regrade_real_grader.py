"""A stored window through the regrade with the REAL grader (SEED-261220-e4v, review).

`tests/routers/test_threat_check_regrade.py` replaces the grader to steer keys. Here a window is
graded by `grade_question` on a stub search, stored with its evidence, read back from the database
and graded again: the board is rebuilt from the snapshot, the ES comes back from its REAL column,
and the evidence from JSONB.
"""

from __future__ import annotations

from collections.abc import Sequence

import chess
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.threat_check import QuestionVerdict, ThreatCheckQuestion, ThreatCheckWindow
from app.repositories import threat_check_repository as repo
from app.repositories.threat_check_repository import NewQuestion, NewWindow
from app.services import threat_check_regrade as regrade_service
from app.services.engine import PvLine
from app.services.threat_check_prep import line_json
from app.services.threat_check_regrade import regrade_window
from app.services.threat_check_rules import (
    QUESTION_ES_HIGH,
    QUESTION_ES_LOW,
    THREAT_RULES_VERSION,
)
from app.services.threat_grader import question_eligible
from app.services.threat_search import evidence_json, grade_question
from tests.threat_check_api import Ctx
from tests.threat_check_seed import insert_windows
from tests.threat_check_stubs import AskAll

pytestmark = pytest.mark.asyncio

_STALE = THREAT_RULES_VERSION - 1
# Black to move; once black passes, the knight forks king and rook on c7.
_FORK_FEN = "r2qk2r/1p1b1pp1/2n1pn1p/pNbp4/5B2/P2BPN2/1PP2PPP/R2Q1RK1 b kq - 3 10"
_FORK = "b5c7"
_PLY = 19


@pytest.fixture(autouse=True)
def lowered_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repo, "THREAT_REGRADE_FROM_VERSION", _STALE)


async def _stub_engine(
    board: chess.Board, multipv: int, *, deep: bool = False
) -> Sequence[PvLine] | None:
    """Flat lines for the last legal moves: the fork is not among them, so the veto searches it."""
    return [PvLine(cp=0, mate=None, pv=(m.uci(),)) for m in list(board.legal_moves)[-multipv:]]


async def _fork_window(ctx: Ctx, es_before: float) -> int:
    owner_id, _ = await ctx.user("tc-rg-real")
    game_id = await ctx.game(owner_id)
    graded = await grade_question(chess.Board(_FORK_FEN), es_before, _stub_engine)
    assert graded is not None and _FORK in graded.verdict.moves
    question = NewQuestion(
        idx=1,
        ply=_PLY,
        es_before=es_before,
        verdict=int(QuestionVerdict.THREAT),
        key_ucis=" ".join(sorted(graded.verdict.moves)),
        lines=[line_json(line) for line in graded.verdict.lines],
        evidence=evidence_json(graded.evidence),
    )
    window = NewWindow(
        kind="anchored",
        prepared_for_user_id=None,
        game_id=game_id,
        responder_is_white=False,
        responder_elo=1500,
        # The question position itself: the snapshot starts at the anchor.
        start_fen=_FORK_FEN,
        move_ucis="e8g8",
        first_ply=_PLY,
        prior_uci=None,
        anchor_ply=_PLY,
        refutation_uci=_FORK,
        best_move_uci="a5a4",
        anchor_es_after=0.1,
        searches=len(graded.evidence),
        questions=(question,),
    )
    (window_id,) = await insert_windows(ctx.test_engine, [window])
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        row = await session.get(ThreatCheckWindow, window_id)
        assert row is not None
        row.rules_version = _STALE
    return window_id


@pytest.mark.parametrize("es_before", [0.5, QUESTION_ES_HIGH, QUESTION_ES_LOW])
async def test_a_stored_window_regrades_to_its_own_key_with_the_real_grader(
    ctx: Ctx, es_before: float
) -> None:
    # The band's edges are the regression: an ES of exactly the upper edge comes back from the
    # REAL column above it, and the question read as "no longer asked" (the window was deleted).
    window_id = await _fork_window(ctx, es_before)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        before = (
            await session.execute(
                select(
                    ThreatCheckQuestion.es_before,
                    ThreatCheckQuestion.key_ucis,
                    ThreatCheckQuestion.lines,
                ).where(ThreatCheckQuestion.window_id == window_id)
            )
        ).one()
    result = await regrade_window(maker, window_id, search=None, write=True, asker=AskAll())
    assert (result.outcome, result.changed_questions, result.misses) == ("regraded", 0, 0)
    assert result.hits > 1
    async with maker() as session:
        version = (
            await session.execute(
                select(ThreatCheckWindow.rules_version).where(ThreatCheckWindow.id == window_id)
            )
        ).scalar_one()
        after = (
            await session.execute(
                select(ThreatCheckQuestion.key_ucis, ThreatCheckQuestion.lines).where(
                    ThreatCheckQuestion.window_id == window_id
                )
            )
        ).one()
    assert version == THREAT_RULES_VERSION
    assert (after.key_ucis, after.lines) == (before.key_ucis, before.lines)


async def test_the_upper_edge_of_the_band_survives_its_single_precision_column() -> None:
    import struct

    board = chess.Board(_FORK_FEN)
    as_stored = struct.unpack("f", struct.pack("f", QUESTION_ES_HIGH))[0]
    # What the column gives back is outside the band; read as the regrade reads it, it is not.
    assert as_stored > QUESTION_ES_HIGH and not question_eligible(board, as_stored)
    assert regrade_service.stored_es(as_stored) == QUESTION_ES_HIGH
    assert question_eligible(board, regrade_service.stored_es(as_stored))
    # A value clearly outside stays outside: a round that narrows the band still drops it.
    assert regrade_service.stored_es(QUESTION_ES_HIGH + 0.001) == QUESTION_ES_HIGH + 0.001
