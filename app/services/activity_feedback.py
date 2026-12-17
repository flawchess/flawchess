"""The user feedback for the activity dashboard.

One row per submission (`feedback`, from the floating button or the milestone ask) with who left it
and the page they were on. Read-only.
"""

from __future__ import annotations

import datetime
from typing import TypedDict, cast

from sqlalchemy import Date, select
from sqlalchemy import cast as sa_cast
from sqlalchemy.ext.asyncio import AsyncConnection

from app.models.feedback import Feedback
from app.models.user import User
from app.schemas.feedback import FeedbackSource
from app.services.train_leaderboard import display_name


class FeedbackRow(TypedDict):
    """One submission as served to the page."""

    id: int
    day: str
    user_id: int
    # Lichess username, else chess.com, else "Anonymous", as on the Train leaderboards.
    username: str
    text: str
    # 1-5 stars, None when the user gave none.
    rating: int | None
    # Path and query as the client sent them: untrusted, the page only links same-origin paths.
    page_url: str
    source: FeedbackSource


async def fetch_feedback(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date | None
) -> list[FeedbackRow]:
    """All feedback left on the days `window_start` to `window_end` (None: no end), newest first."""
    day = sa_cast(Feedback.created_at, Date)
    stmt = (
        select(
            Feedback.id,
            day.label("day"),
            Feedback.user_id,
            User.lichess_username,
            User.chess_com_username,
            Feedback.text,
            Feedback.rating,
            Feedback.page_url,
            Feedback.source,
        )
        .join(User, User.id == Feedback.user_id)
        .where(day >= window_start)
        .order_by(Feedback.created_at.desc(), Feedback.id.desc())
    )
    if window_end is not None:
        stmt = stmt.where(day <= window_end)
    return [
        FeedbackRow(
            id=r.id,
            day=r.day.isoformat(),
            user_id=r.user_id,
            username=display_name(r.lichess_username, r.chess_com_username),
            text=r.text,
            rating=r.rating,
            page_url=r.page_url,
            source=cast(FeedbackSource, r.source),
        )
        for r in (await conn.execute(stmt)).all()
    ]
