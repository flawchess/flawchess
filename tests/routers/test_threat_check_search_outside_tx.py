"""The arrow's own-line search runs outside the request transaction (Phase 282 D-22, AC-10).

An answer that needs a search claims its question in one short transaction, searches with no
database connection and no trainer lock, and writes the grade in a second transaction. A second
answer during the search gets 409, and a claimed answer whose grading was cut off is graded by the
next read of its window.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import chess
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.models.threat_check import AnswerKind, ThreatCheckAnswer, ThreatCheckSessionWindow
from app.repositories.threat_check_repository import TRAINER_LOCK_NAMESPACE
from app.services import threat_check_service
from app.services.threat_grader import GradedLine, LineKind
from tests.threat_check_api import (
    BASE,
    Q_NONE,
    Q_THREAT,
    Clock,
    Ctx,
    answer,
    api_client,
    begin,
    open_session,
    waste_better_move,
)
from tests.threat_check_seed import null_moves

pytestmark = pytest.mark.usefixtures("scheduled")


def _line(arrow_uci: str, es_before: float, kind: LineKind) -> GradedLine:
    return GradedLine(
        move=arrow_uci,
        pv=(arrow_uci,),
        es_after=es_before - 0.2,
        gain=0.2,
        material=3,
        mate_ply=None,
        win_depth=3,
        kind=kind,
    )


@dataclass
class _WatchingSearch:
    """`search_arrow_line` that looks at the database while it "searches": how many pooled
    connections are checked out, and whether the trainer's lock is free."""

    engine: AsyncEngine
    user_id: int
    kind: LineKind = "quiet"
    checked_out: list[int] = field(default_factory=list)
    lock_free: list[bool] = field(default_factory=list)

    async def __call__(
        self, board: chess.Board, es_before: float, arrow_uci: str
    ) -> GradedLine | None:
        # Before this stub opens a connection of its own.
        self.checked_out.append(self.engine.pool.checkedout())  # ty: ignore[unresolved-attribute]  # QueuePool
        async with self.engine.begin() as conn:
            free = await conn.execute(
                text("SELECT pg_try_advisory_xact_lock(:namespace, :user_id)"),
                {"namespace": TRAINER_LOCK_NAMESPACE, "user_id": self.user_id},
            )
            self.lock_free.append(bool(free.scalar_one()))
        return _line(arrow_uci, es_before, self.kind)


class _RequestCut(BaseException):
    """The request ended inside the search, as a cancelled request or a stopped worker does:
    not an `Exception`, so no handler of the service takes it."""


class _DyingSearch:
    """`search_arrow_line` that never comes back: the worker died, the request was cut."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(
        self, board: chess.Board, es_before: float, arrow_uci: str
    ) -> GradedLine | None:
        self.calls += 1
        raise _RequestCut


def _is_request_cut(exc: BaseException) -> bool:
    """`_RequestCut` itself or, through a middleware's task group, a group that holds it."""
    if isinstance(exc, _RequestCut):
        return True
    return isinstance(exc, BaseExceptionGroup) and any(
        _is_request_cut(inner) for inner in exc.exceptions
    )


async def _answer_row(ctx: Ctx, session_id: int, question_idx: int = 1) -> ThreatCheckAnswer:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        stmt = (
            select(ThreatCheckAnswer)
            .join(
                ThreatCheckSessionWindow,
                ThreatCheckSessionWindow.id == ThreatCheckAnswer.session_window_id,
            )
            .where(
                ThreatCheckSessionWindow.session_id == session_id,
                ThreatCheckAnswer.question_idx == question_idx,
            )
        )
        return (await session.execute(stmt)).scalar_one()


@pytest.mark.asyncio
async def test_the_search_holds_no_connection_and_no_trainer_lock(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, token = await ctx.user("tc-search-free")
    search = _WatchingSearch(ctx.test_engine, user_id)
    monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        graded = await answer(client, session_id, 1, "arrow", null_moves(20)[-1])
    assert graded.status_code == 200 and graded.json()["result"] == "false_alarm"
    assert search.checked_out == [0]
    assert search.lock_free == [True]
    row = await _answer_row(ctx, session_id)
    assert row.result is not None and row.answered_at is not None
    assert row.arrow_line is not None and row.arrow_line["kind"] == "quiet"


_SLOW_SEARCH_S = 0.2


@pytest.mark.asyncio
async def test_the_time_of_the_search_is_stored_with_the_grade(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The board froze for seconds behind this search (2026-12-18) and no row said for how long.
    A search that finds nothing counts too: a timeout is the longest wait of all."""

    async def slow_and_empty(board: chess.Board, es_before: float, arrow_uci: str) -> None:
        await asyncio.sleep(_SLOW_SEARCH_S)

    monkeypatch.setattr(threat_check_service, "search_arrow_line", slow_and_empty)
    user_id, token = await ctx.user("tc-search-ms")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        await answer(client, session_id, 1, "no_threat")
        graded = await answer(client, session_id, 2, "arrow", null_moves(22)[-1])
    assert graded.status_code == 200 and graded.json()["result"] == "false_alarm"
    assert (await _answer_row(ctx, session_id, 1)).arrow_search_ms is None
    searched = await _answer_row(ctx, session_id, 2)
    assert searched.arrow_line is None
    assert searched.arrow_search_ms is not None
    assert searched.arrow_search_ms >= int(_SLOW_SEARCH_S * 1000)


@pytest.mark.asyncio
async def test_the_solutions_fallback_search_holds_no_connection(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A wrong arrow whose answer-time search failed is searched again when its solution opens."""

    async def failed(board: chess.Board, es_before: float, arrow_uci: str) -> None:
        return None

    monkeypatch.setattr(threat_check_service, "search_arrow_line", failed)
    user_id, token = await ctx.user("tc-solution-free")
    session_id = await open_session(ctx, user_id, [([20], [Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        await answer(client, session_id, 1, "arrow", null_moves(20)[-1])
        await waste_better_move(client, session_id)
        search = _WatchingSearch(ctx.test_engine, user_id)
        monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
    assert search.checked_out == [0]
    assert solution["questions"][0]["arrow_line"]["kind"] == "quiet"
    assert (await _answer_row(ctx, session_id)).arrow_line is not None


@pytest.mark.asyncio
async def test_a_claimed_answer_is_graded_on_the_next_read(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    dying = _DyingSearch()
    monkeypatch.setattr(threat_check_service, "search_arrow_line", dying)
    user_id, token = await ctx.user("tc-claim-recover")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])])
    arrow = null_moves(20)[-1]
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(4)
        with pytest.raises(BaseException) as cut:  # noqa: PT011  # may arrive in a group
            await answer(client, session_id, 1, "arrow", arrow)
        assert _is_request_cut(cut.value)
        assert dying.calls == 1
        # The claim was committed before the search: the answer is in, the grade is not.
        claimed = await _answer_row(ctx, session_id)
        assert claimed.answer == int(AnswerKind.ARROW) and claimed.arrow_uci == arrow
        assert claimed.result is None and claimed.answered_at is None
        # A second answer cannot take its place.
        again = await answer(client, session_id, 1, "no_threat")
        assert again.status_code == 409
        # The question's clock runs out. The answer came in time, so the reload grades it by the
        # search and does not settle it as a timeout.
        clock.advance(600)
        search = _WatchingSearch(ctx.test_engine, user_id, kind="near")
        monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
        reload = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
    assert search.checked_out == [0] and search.lock_free == [True]
    assert [a["result"] for a in reload["answered"]] == ["accepted_unclear"]
    assert reload["answered"][0]["arrow_uci"] == arrow
    # The window goes on with the next question, on a fresh clock.
    assert reload["prompt"]["question_idx"] == 2
    assert reload["prompt"]["timer_remaining_ms"] > 0
    graded = await _answer_row(ctx, session_id)
    assert graded.result is not None and graded.arrow_line is not None
    # The answer is dated when it came in, not when it was graded.
    assert graded.answered_at is not None
    assert abs((graded.answered_at - claimed.prompted_at).total_seconds() - 4) < 1.5
    assert graded.server_elapsed_ms == claimed.server_elapsed_ms


@pytest.mark.asyncio
async def test_a_reload_during_the_search_does_not_grade_twice(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The request that claimed the answer and a reload that found the claim both search; the
    first to write wins and the second leaves the grade alone."""

    class _Slow:
        calls = 0

        async def __call__(
            self, board: chess.Board, es_before: float, arrow_uci: str
        ) -> GradedLine:
            type(self).calls += 1
            await asyncio.sleep(0.4 if type(self).calls == 1 else 0.05)
            return _line(arrow_uci, es_before, "quiet")

    monkeypatch.setattr(threat_check_service, "search_arrow_line", _Slow())
    user_id, token = await ctx.user("tc-claim-twice")
    session_id = await open_session(ctx, user_id, [([20], [Q_NONE]), ([30], [Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        first_task = asyncio.create_task(answer(client, session_id, 1, "arrow", null_moves(20)[-1]))
        await asyncio.sleep(0.15)
        reload = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        first = await first_task
        progress = (await client.get(f"{BASE}/open")).json()
    assert _Slow.calls == 2
    assert reload["outcome"] == "false_alarm"
    assert first.status_code == 200 and first.json()["result"] == "false_alarm"
    assert first.json()["window_ended"] is True
    # Graded once: the window's points and the session's are not counted twice.
    assert progress["windows"][0]["points_scored"] == 0
    assert progress["session_points"] == 0


@pytest.mark.asyncio
async def test_a_search_that_raises_grades_the_answer_from_the_stored_key(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding (Phase 282): the claim is committed before the search, so a search that
    raised left the answer claimed for good. Every reload searched again and failed, a new
    answer was refused, and the window was stuck until its day ended. The answer is graded from
    the stored key, as after a search that found nothing, and the error goes to Sentry."""

    async def broken(board: chess.Board, es_before: float, arrow_uci: str) -> None:
        raise RuntimeError("engine pool broken")

    captured: list[BaseException] = []
    monkeypatch.setattr(threat_check_service, "search_arrow_line", broken)
    monkeypatch.setattr(threat_check_service.sentry_sdk, "capture_exception", captured.append)
    user_id, token = await ctx.user("tc-search-raises")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])])
    arrow = null_moves(20)[-1]
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(4)
        graded = await answer(client, session_id, 1, "arrow", arrow)
        reload = await client.post(f"{BASE}/{session_id}/windows/0/start")
        # Phase 283: the sequence is played to its end before its solution opens.
        clock.advance(4)
        assert (await answer(client, session_id, 2, "no_threat")).status_code == 200
        await waste_better_move(client, session_id)
        # The solution searches again for the missing line; it opens without it.
        solution = await client.get(f"{BASE}/{session_id}/windows/0/solution")
    assert graded.status_code == 200, graded.text
    # An arrow on a question without a threat, with no line of its own: a false alarm.
    assert graded.json()["result"] == "false_alarm" and graded.json()["window_ended"] is False
    assert graded.json()["next_prompt"]["question_idx"] == 2
    assert solution.status_code == 200, solution.text
    assert solution.json()["questions"][0]["arrow_line"] is None
    assert [type(exc) for exc in captured] == [RuntimeError, RuntimeError]
    row = await _answer_row(ctx, session_id)
    assert row.result is not None and row.answered_at is not None and row.arrow_line is None
    assert reload.status_code == 200, reload.text
