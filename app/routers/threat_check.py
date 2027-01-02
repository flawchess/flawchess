"""Threat Check router (Phase 273; a Train mode for everyone since Phase 282).

The session routes are open to every authenticated user, registered or guest (282 D-21, as the
Blunder Check routes since 251 D-18). `GET /threat-check/position-threats`, the analysis board's
threat arrows, is for admins only (`current_superuser`, 282 D-50). Every handler scopes
by the authenticated user's id, never a client-supplied one: another user's session id answers
404. Time-dependent handlers take "now" from the `dev_now_utc` dependency.
"""

from __future__ import annotations

import datetime
from collections.abc import Awaitable
from typing import Annotated, Final, TypeVar

import sentry_sdk
import chess
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.dev_clock import dev_now_utc
from app.models.user import User
from app.schemas.blunder_check import BetterMoveRequest, BetterMoveResponse
from app.schemas.disagree_report import DisagreeReportWire
from app.schemas.threat_check import (
    AnsweredQuestion,
    AnswerRequest,
    AnswerResponse,
    BetterMoveSolution,
    GradedLineWire,
    PositionThreatsResponse,
    Prompt,
    ReportRequest,
    ReportResponse,
    SessionResultResponse,
    SolutionQuestion,
    ThreatBetterMoveTask,
    ThreatCheckSessionResponse,
    WindowProgress,
    WindowSolutionResponse,
    WindowStartResponse,
)
from app.schemas.train import GameInfo, GameMoveFlaw, ServerGradedMove
from app.services import threat_check_service as service
from app.services import threat_overlay
from app.services.threat_check_rules import QUESTION_SECONDS
from app.users import current_active_user, current_superuser

router = APIRouter(prefix="/threat-check", tags=["threat-check"])

NowUtc = Annotated[datetime.datetime, Depends(dev_now_utc)]

# threat_check_sessions.id is int4 and the window position SmallInteger: out-of-range path values
# become a 422 before any SQL runs (an asyncpg overflow would reach Sentry as a 500).
_SESSION_ID_MAX: Final = 2**31 - 1
_POSITION_MAX: Final = 2**15 - 1
SessionIdPath = Annotated[int, Path(ge=0, le=_SESSION_ID_MAX)]
PositionPath = Annotated[int, Path(ge=0, le=_POSITION_MAX)]

_NOT_FOUND_DETAIL: Final = "Not found"
_ILLEGAL_MOVE_DETAIL: Final = "Illegal move"
_NO_SUPPLY_DETAIL: Final = "No Threat Check windows available yet"
_INVALID_FEN_DETAIL: Final = "Invalid position"
_ENGINE_UNAVAILABLE_DETAIL: Final = "Engine unavailable"
_LIVE_QUESTION_DETAIL: Final = "Not during a Threat Check question"
# A FEN is at most about 90 characters; the cap keeps junk out before python-chess parses it.
_FEN_MAX_LENGTH: Final = 100
_T = TypeVar("_T")


# The analysis board's threat arrows (282 D-50): superusers, else 403.
AdminUser = Annotated[User, Depends(current_superuser)]
# The drill's routes: any authenticated user, guests included (282 D-21).
Trainer = Annotated[User, Depends(current_active_user)]


async def _guarded(
    session: AsyncSession,
    call: Awaitable[_T],
    *,
    user_id: int,
    session_id: int | None = None,
    position: int | None = None,
) -> _T:
    """Commit on success; 404 / 409 / 422 are expected outcomes (rolled back, not captured)."""
    try:
        result = await call
        await session.commit()
        return result
    except service.ThreatCheckNotFoundError:
        await session.rollback()
        raise HTTPException(status_code=404, detail=_NOT_FOUND_DETAIL) from None
    except service.ThreatCheckConflictError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=exc.reason) from None
    except service.ThreatCheckIllegalMoveError:
        await session.rollback()
        raise HTTPException(status_code=422, detail=_ILLEGAL_MOVE_DETAIL) from None
    except Exception:
        await session.rollback()
        sentry_sdk.set_tag("source", "api")
        sentry_sdk.set_context(
            "threat_check",
            {"user_id": str(user_id), "session_id": str(session_id), "position": str(position)},
        )
        sentry_sdk.capture_exception()
        raise


def _progress_items(windows: list[service.WindowProgressData]) -> list[WindowProgress]:
    return [
        WindowProgress(
            position=w.position,
            state=w.state,
            outcome=w.outcome,
            points_scored=w.points_scored,
            points_possible=w.points_possible,
        )
        for w in windows
    ]


def _session_response(progress: service.SessionProgress) -> ThreatCheckSessionResponse:
    return ThreatCheckSessionResponse(
        session_id=progress.session_id,
        window_count=progress.window_count,
        current_position=progress.current_position,
        session_points=progress.session_points,
        windows=_progress_items(progress.windows),
        completed=progress.completed,
    )


def _prompt(prompt: service.PromptData | None) -> Prompt | None:
    if prompt is None:
        return None
    return Prompt(
        question_idx=prompt.question_idx,
        path_ucis=prompt.path_ucis,
        timer_remaining_ms=prompt.timer_remaining_ms,
    )


def _better_move(task: service.BetterMoveData | None) -> ThreatBetterMoveTask | None:
    if task is None:
        return None
    return ThreatBetterMoveTask(
        fen=task.fen,
        key_uci=task.key_uci,
        server_graded_moves=[
            ServerGradedMove(uci=move.uci, tier=move.tier) for move in task.server_graded_moves
        ],
        threat_ucis=task.threat_ucis,
        smaller_ucis=task.smaller_ucis,
    )


def _start_response(data: service.WindowStartData) -> WindowStartResponse:
    return WindowStartResponse(
        position=data.position,
        start_fen=data.start_fen,
        orientation=data.orientation,
        prior_uci=data.prior_uci,
        is_own=data.is_own,
        awaiting_ready=data.awaiting_ready,
        shown_ucis=data.shown_ucis,
        answered=[
            AnsweredQuestion(
                question_idx=a.question_idx,
                result=a.result,
                points_awarded=a.points_awarded,
                arrow_uci=a.arrow_uci,
            )
            for a in data.answered
        ],
        prompt=_prompt(data.prompt),
        question_seconds=QUESTION_SECONDS,
        window_points=data.window_points,
        session_points=data.session_points,
        outcome=data.outcome,
        better_move=_better_move(data.better_move),
    )


@router.post("/sessions", response_model=ThreatCheckSessionResponse)
async def start_session(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> ThreatCheckSessionResponse:
    """Resume the open session, start the prepared one, or compose one from the pool."""
    progress = await _guarded(
        session, service.start_or_resume(session, user_id=user.id, now_utc=now_utc), user_id=user.id
    )
    if progress is None:
        # Expected while the pool fills for the first time: not a bug, not captured.
        raise HTTPException(status_code=409, detail=_NO_SUPPLY_DETAIL)
    return _session_response(progress)


@router.post("/sessions/prepare", status_code=204)
async def prepare_session(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> None:
    """The Train landing asks for a first session to be prepared (Phase 282 D-18), so the first
    Start does not wait for one. Schedules a background run when the mode is on and neither an
    open nor a prepared session is waiting; otherwise it does nothing. Sent by the Train page
    only, never by the nav badge's progress read (review fix: see `prepare_on_landing`)."""
    await _guarded(
        session,
        service.prepare_on_landing(session, user_id=user.id, now_utc=now_utc),
        user_id=user.id,
    )


@router.get("/sessions/open", response_model=ThreatCheckSessionResponse | None)
async def get_open_session(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> ThreatCheckSessionResponse | None:
    progress = await _guarded(
        session,
        service.get_open_session(session, user_id=user.id, now_utc=now_utc),
        user_id=user.id,
    )
    return None if progress is None else _session_response(progress)


@router.post("/sessions/{session_id}/windows/{position}/start", response_model=WindowStartResponse)
async def start_window(
    session_id: SessionIdPath,
    position: PositionPath,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> WindowStartResponse:
    """Open or reload a window: the Ready gate or the open question (never its key)."""
    data = await _guarded(
        session,
        service.start_window(
            session, user_id=user.id, session_id=session_id, position=position, now_utc=now_utc
        ),
        user_id=user.id,
        session_id=session_id,
        position=position,
    )
    return _start_response(data)


@router.post("/sessions/{session_id}/windows/{position}/begin", response_model=WindowStartResponse)
async def begin_window(
    session_id: SessionIdPath,
    position: PositionPath,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> WindowStartResponse:
    """Ready on the gate: issue the first question (idempotent)."""
    data = await _guarded(
        session,
        service.begin_window(
            session, user_id=user.id, session_id=session_id, position=position, now_utc=now_utc
        ),
        user_id=user.id,
        session_id=session_id,
        position=position,
    )
    return _start_response(data)


@router.post("/sessions/{session_id}/windows/{position}/answers", response_model=AnswerResponse)
async def answer_question(
    session_id: SessionIdPath,
    position: PositionPath,
    body: AnswerRequest,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> AnswerResponse:
    """Grade the open question on the server; the window goes on to its last question (Phase 283)."""
    data = await _guarded(
        session,
        service.answer_question(
            session,
            user_id=user.id,
            session_id=session_id,
            position=position,
            question_idx=body.question_idx,
            kind=body.kind,
            arrow_uci=body.arrow_uci,
            client_elapsed_ms=body.client_elapsed_ms,
            now_utc=now_utc,
        ),
        user_id=user.id,
        session_id=session_id,
        position=position,
    )
    return AnswerResponse(
        question_idx=data.question_idx,
        result=data.result,
        points_awarded=data.points_awarded,
        window_points=data.window_points,
        session_points=data.session_points,
        window_ended=data.window_ended,
        outcome=data.outcome,
        next_prompt=_prompt(data.next_prompt),
        better_move=_better_move(data.better_move),
    )


@router.post(
    "/sessions/{session_id}/windows/{position}/better-move", response_model=BetterMoveResponse
)
async def submit_better_move(
    session_id: SessionIdPath,
    position: PositionPath,
    body: BetterMoveRequest,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> BetterMoveResponse:
    """Grade and score the move played after the last question (Phase 282 D-33); 409 when there is
    none to play or it was already played."""
    data = await _guarded(
        session,
        service.submit_better_move(
            session,
            user_id=user.id,
            session_id=session_id,
            position=position,
            played_uci=body.played_uci,
            client_tier=body.client_tier,
            now_utc=now_utc,
        ),
        user_id=user.id,
        session_id=session_id,
        position=position,
    )
    return BetterMoveResponse(
        tier=data.tier,
        points_awarded=data.points_awarded,
        window_points=data.window_points,
        session_points=data.session_points,
    )


@router.post("/sessions/{session_id}/finish", response_model=SessionResultResponse)
async def finish_session(
    session_id: SessionIdPath,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> SessionResultResponse:
    """Score the session (D-12) and prepare the next one in the background (D-13)."""
    result = await _guarded(
        session,
        service.finish_session(session, user_id=user.id, session_id=session_id, now_utc=now_utc),
        user_id=user.id,
        session_id=session_id,
    )
    return SessionResultResponse(
        session_id=result.session_id,
        session_points=result.session_points,
        points_possible=result.points_possible,
        score_pct=result.score_pct,
        windows=_progress_items(result.windows),
    )


@router.get(
    "/sessions/{session_id}/windows/{position}/solution", response_model=WindowSolutionResponse
)
async def window_solution(
    session_id: SessionIdPath,
    position: PositionPath,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> WindowSolutionResponse:
    """The key and lines of the reached questions; 409 while the window is open (AC-9)."""
    data = await _guarded(
        session,
        service.window_solution(
            session, user_id=user.id, session_id=session_id, position=position, now_utc=now_utc
        ),
        user_id=user.id,
        session_id=session_id,
        position=position,
    )
    return WindowSolutionResponse(
        is_own=data.is_own,
        game_id=data.game_id,
        kind=data.kind,
        outcome=data.outcome,
        orientation=data.orientation,
        window_points=data.window_points,
        points_possible=data.points_possible,
        questions=[
            SolutionQuestion(
                question_idx=q.question_idx,
                ply=q.ply,
                fen=q.fen,
                last_move_uci=q.last_move_uci,
                verdict=q.verdict,
                key_ucis=q.key_ucis,
                lines=[GradedLineWire.model_validate(line) for line in q.lines],
                answer=q.answer,
                arrow_uci=q.arrow_uci,
                result=q.result,
                points_awarded=q.points_awarded,
                points_possible=q.points_possible,
                arrow_line=None
                if q.arrow_line is None
                else GradedLineWire.model_validate(q.arrow_line),
                best_uci=q.best_uci,
                report=None
                if q.report is None
                else DisagreeReportWire(reason=q.report.reason, comment=q.report.comment),
            )
            for q in data.questions
        ],
        played_uci=data.played_uci,
        played_cost=data.played_cost,
        refutation_uci=data.refutation_uci,
        game_flaw=None
        if data.game_flaw is None
        else GameMoveFlaw.model_validate(data.game_flaw, from_attributes=True),
        better_move=None
        if data.better_move is None
        else BetterMoveSolution.model_validate(data.better_move, from_attributes=True),
        game_info=None
        if data.game_info is None
        else GameInfo.model_validate(data.game_info, from_attributes=True),
    )


@router.post("/sessions/{session_id}/windows/{position}/reports", response_model=ReportResponse)
async def report_question(
    session_id: SessionIdPath,
    position: PositionPath,
    body: ReportRequest,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Trainer,
    now_utc: NowUtc,
) -> ReportResponse:
    """Phase 282 D-13: report a disagreement with one question's key; 409 while the window is
    open. The row is the record: no analytics or Sentry event is sent."""
    data = await _guarded(
        session,
        service.report_question(
            session,
            user_id=user.id,
            session_id=session_id,
            position=position,
            question_idx=body.question_idx,
            reason=body.reason,
            comment=body.comment,
            now_utc=now_utc,
        ),
        user_id=user.id,
        session_id=session_id,
        position=position,
    )
    return ReportResponse(question_idx=body.question_idx, reason=data.reason, comment=data.comment)


@router.get("/position-threats", response_model=PositionThreatsResponse)
async def position_threats(
    fen: Annotated[str, Query(min_length=1, max_length=_FEN_MAX_LENGTH)],
    user: AdminUser,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    now_utc: NowUtc,
) -> PositionThreatsResponse:
    """D-68: the analysis board's threat arrows, by the drill's grader on any position (admins only, 282 D-50)."""
    # Review fix (273 close, AC-9): this is the drill's own grader, so while one of the trainer's
    # questions is on the clock it would hand out that question's key (D-68: "not in the Train
    # drills"). Refused for those seconds.
    if await service.has_live_question(session, user_id=user.id, now_utc=now_utc):
        raise HTTPException(status_code=409, detail=_LIVE_QUESTION_DETAIL)
    try:
        board = chess.Board(fen)
    except ValueError:
        raise HTTPException(status_code=422, detail=_INVALID_FEN_DETAIL) from None
    if not board.is_valid():
        raise HTTPException(status_code=422, detail=_INVALID_FEN_DETAIL)
    # Review fix (Phase 282 D-48): the read is done, so the connection goes back to the pool. It
    # was held through the engine searches, seconds per visited position.
    await session.commit()
    threats = await threat_overlay.position_threats(board)
    if threats is None:
        # The engine pool failed or timed out; the pool reports its own failures. The board draws
        # nothing and the next visit asks again (nothing was cached).
        raise HTTPException(status_code=503, detail=_ENGINE_UNAVAILABLE_DETAIL)
    return PositionThreatsResponse(
        fen=fen, threats=list(threats.threats), smaller=list(threats.smaller)
    )
