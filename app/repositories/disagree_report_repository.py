"""DB access of the "Disagree?" reports of Threat Check questions and Sparring turns (Phase 292)."""

from __future__ import annotations

import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.disagree_report import DisagreeReport
from app.models.sparring import SparringTurn
from app.schemas.disagree_report import ReportReason


async def _upsert(session: AsyncSession, *, constraint: str, values: dict[str, Any]) -> None:
    """A second report on the same question or turn replaces the first."""
    stmt = pg_insert(DisagreeReport).values(**values)
    stmt = stmt.on_conflict_do_update(
        constraint=constraint,
        set_={
            "reason": stmt.excluded.reason,
            "comment": stmt.excluded.comment,
            "rules_version": stmt.excluded.rules_version,
            "created_at": stmt.excluded.created_at,
        },
    )
    await session.execute(stmt)


async def upsert_question_report(
    session: AsyncSession,
    *,
    user_id: int,
    session_window_id: int,
    question_idx: int,
    reason: ReportReason,
    comment: str | None,
    rules_version: int,
    now_utc: datetime.datetime,
) -> None:
    await _upsert(
        session,
        constraint="uq_disagree_reports_user_question",
        values={
            "user_id": user_id,
            "session_window_id": session_window_id,
            "question_idx": question_idx,
            "reason": reason,
            "comment": comment,
            "rules_version": rules_version,
            "created_at": now_utc,
        },
    )


async def upsert_turn_report(
    session: AsyncSession,
    *,
    user_id: int,
    sparring_turn_id: int,
    reason: ReportReason,
    comment: str | None,
    rules_version: int | None,
    now_utc: datetime.datetime,
) -> None:
    """The caller has checked that the turn is the user's."""
    await _upsert(
        session,
        constraint="uq_disagree_reports_sparring_turn",
        values={
            "user_id": user_id,
            "sparring_turn_id": sparring_turn_id,
            "reason": reason,
            "comment": comment,
            "rules_version": rules_version,
            "created_at": now_utc,
        },
    )


async def reports_of_window(
    session: AsyncSession, *, user_id: int, session_window_id: int
) -> dict[int, DisagreeReport]:
    """The trainer's own reports on one served window, by question index."""
    stmt = select(DisagreeReport).where(
        DisagreeReport.user_id == user_id,
        DisagreeReport.session_window_id == session_window_id,
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {row.question_idx: row for row in rows if row.question_idx is not None}


async def reports_of_sparring_game(
    session: AsyncSession, *, sparring_game_id: int
) -> dict[int, DisagreeReport]:
    """The reports on a game's turns, by turn id."""
    stmt = (
        select(DisagreeReport)
        .join(SparringTurn, SparringTurn.id == DisagreeReport.sparring_turn_id)
        .where(SparringTurn.sparring_game_id == sparring_game_id)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {row.sparring_turn_id: row for row in rows if row.sparring_turn_id is not None}
