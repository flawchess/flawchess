"""Sparring router (Phase 288): HTTP only, the mode lives in `app/services/sparring_service.py`.

Open to every authenticated user, guests included, like the other Train modes. Every handler scopes
by the authenticated user's id: another user's game answers 404. A finished game is closed by
`POST /bots/games`, not here (D-17).
"""

from __future__ import annotations

import datetime
from collections.abc import Awaitable
from typing import Annotated, Final, TypeVar

import sentry_sdk
from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.dev_clock import dev_now_utc
from app.models.user import User
from app.schemas.disagree_report import DisagreeReportRequest, DisagreeReportWire
from app.schemas.sparring import (
    MAX_GAME_PLIES,
    AnswerRequest,
    CelebrateBeltsRequest,
    MoveRequest,
    SparringBeltsResponse,
    SparringGameResponse,
    SparringSummaryResponse,
    SparringReviewResponse,
    StartSparringRequest,
    TurnRequest,
    TurnState,
)
from app.services import sparring_belts, sparring_service as service
from app.users import current_active_user

router = APIRouter(prefix="/sparring", tags=["sparring"])

Db = Annotated[AsyncSession, Depends(get_async_session)]
Trainer = Annotated[User, Depends(current_active_user)]
NowUtc = Annotated[datetime.datetime, Depends(dev_now_utc)]
GameUuid = Annotated[
    str, Path(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
]
# games.id is int4: an out-of-range value is a 422, not a database error.
_GAME_ID_MAX: Final = 2**31 - 1
_NOT_FOUND_DETAIL: Final = "Not found"
_INVALID_DETAIL: Final = "Invalid moves"
_T = TypeVar("_T")


async def _guarded(
    session: AsyncSession, call: Awaitable[_T], *, user_id: int, game_uuid: str | None = None
) -> _T:
    """Commit on success; 404 / 409 / 422 are expected outcomes (rolled back, not captured)."""
    try:
        result = await call
        await session.commit()
        return result
    except service.SparringNotFoundError:
        await session.rollback()
        raise HTTPException(status_code=404, detail=_NOT_FOUND_DETAIL) from None
    except service.SparringConflictError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=exc.reason) from None
    except service.SparringInvalidError:
        await session.rollback()
        raise HTTPException(status_code=422, detail=_INVALID_DETAIL) from None
    except Exception:
        await session.rollback()
        sentry_sdk.set_tag("source", "api")
        sentry_sdk.set_context("sparring", {"user_id": str(user_id), "game_uuid": str(game_uuid)})
        sentry_sdk.capture_exception()
        raise


@router.post("/games", response_model=SparringGameResponse)
async def start_game(
    body: StartSparringRequest, session: Db, user: Trainer, now_utc: NowUtc
) -> SparringGameResponse:
    """Start a game and use a slot of the day. 409 `daily_limit` or `mode_off`."""
    user_id = user.id
    return await _guarded(
        session,
        service.start_game(session, user_id=user_id, request=body, now_utc=now_utc),
        user_id=user_id,
        game_uuid=body.game_uuid,
    )


@router.post("/games/{game_uuid}/turn", response_model=TurnState)
async def open_turn(
    game_uuid: GameUuid, body: TurnRequest, session: Db, user: Trainer, now_utc: NowUtc
) -> TurnState:
    """The position in front of the player, after the bot's move. Answers when it is graded."""
    user_id = user.id
    return await _guarded(
        session,
        service.open_turn(
            session, user_id=user_id, game_uuid=game_uuid, request=body, now_utc=now_utc
        ),
        user_id=user_id,
        game_uuid=game_uuid,
    )


@router.post("/games/{game_uuid}/answer", response_model=TurnState)
async def answer_threat(
    game_uuid: GameUuid, body: AnswerRequest, session: Db, user: Trainer, now_utc: NowUtc
) -> TurnState:
    """The threat answer. With live feedback on, the verdict comes back within the wait limit, or
    the question is unscored (`late`)."""
    user_id = user.id
    return await _guarded(
        session,
        service.answer_threat(
            session, user_id=user_id, game_uuid=game_uuid, request=body, now_utc=now_utc
        ),
        user_id=user_id,
        game_uuid=game_uuid,
    )


@router.post("/games/{game_uuid}/move", response_model=TurnState)
async def play_move(
    game_uuid: GameUuid, body: MoveRequest, session: Db, user: Trainer, now_utc: NowUtc
) -> TurnState:
    """The confirmed move with the critical guess."""
    user_id = user.id
    return await _guarded(
        session,
        service.play_move(
            session, user_id=user_id, game_uuid=game_uuid, request=body, now_utc=now_utc
        ),
        user_id=user_id,
        game_uuid=game_uuid,
    )


@router.get("/games/{game_uuid}/summary", response_model=SparringSummaryResponse)
async def get_summary(
    game_uuid: GameUuid, session: Db, user: Trainer, now_utc: NowUtc
) -> SparringSummaryResponse:
    """The score of a game that is over. 409 `not_finished` before that."""
    user_id = user.id
    return await _guarded(
        session,
        service.summary(session, user_id=user_id, game_uuid=game_uuid, now_utc=now_utc),
        user_id=user_id,
        game_uuid=game_uuid,
    )


@router.get("/review/{game_id}", response_model=SparringReviewResponse)
async def get_review(
    game_id: Annotated[int, Path(ge=1, le=_GAME_ID_MAX)], session: Db, user: Trainer
) -> SparringReviewResponse:
    """The turns of a finished Sparring game, for the analysis board (D9, D-70): the threats, the
    answers and the points. Empty for every other game."""
    user_id = user.id
    return await _guarded(
        session,
        service.review_of_game(session, user_id=user_id, game_id=game_id),
        user_id=user_id,
    )


@router.post("/review/{game_id}/turns/{ply}/report", response_model=DisagreeReportWire)
async def report_turn(
    game_id: Annotated[int, Path(ge=1, le=_GAME_ID_MAX)],
    ply: Annotated[int, Path(ge=0, le=MAX_GAME_PLIES)],
    body: DisagreeReportRequest,
    session: Db,
    user: Trainer,
    now_utc: NowUtc,
) -> DisagreeReportWire:
    """Phase 292: disagree with the grade of a turn that lost points. The row is the record: no
    analytics or Sentry event is sent."""
    user_id = user.id
    return await _guarded(
        session,
        service.report_turn(
            session, user_id=user_id, game_id=game_id, ply=ply, request=body, now_utc=now_utc
        ),
        user_id=user_id,
    )


@router.get("/belts", response_model=SparringBeltsResponse)
async def get_belts(session: Db, user: Trainer, now_utc: NowUtc) -> SparringBeltsResponse:
    """The player's belts on every row of bots (Phase 291)."""
    user_id = user.id
    return await _guarded(
        session, sparring_belts.belts(session, user_id=user_id, now_utc=now_utc), user_id=user_id
    )


@router.post("/belts/celebrate", status_code=204)
async def celebrate_belts(
    body: CelebrateBeltsRequest, session: Db, user: Trainer, now_utc: NowUtc
) -> None:
    """The player has seen the modal of these belts."""
    user_id = user.id
    await _guarded(
        session,
        sparring_belts.celebrate(session, user_id=user_id, keys=body.belts, now_utc=now_utc),
        user_id=user_id,
    )
