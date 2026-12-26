"""Repository for the on-read ranked Endgame Stats sample.

Executes the canonical ranked-games SQL (``ranked_games_sql``) for one user and
one time control. The SQL composes the unchanged Stage A/B prelude
(``selected_users`` + ``recent_capped``), so the returned games are exactly the
games the persisted percentiles rank.

``fetch_bot_games`` reads the bot games a user who turned on "Include bot games in
statistics" sees on the tab in addition. They never feed a percentile.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass

from sqlalchemy import case, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game import Game
from app.repositories.query_utils import apply_game_filters
from app.schemas.normalization import Platform
from app.services.canonical_slice_sql import (
    RECENCY_WINDOW_MONTHS,
    RECENT_GAMES_PER_TC_CAP,
    TimeControlBucket,
    ranked_games_sql,
)


@dataclass(frozen=True)
class RankedGameRow:
    """One game of the per-TC ranked sample, with the display columns the service needs.

    ``user_elo`` is the user's rating at game time. The canonical slice requires both
    ratings, so it is None only for a bot game (``fetch_bot_games``): FlawChess stores no
    player rating without a rating anchor. ``eval_pending`` is True while the game's entry
    evals are not yet completed (the "analyzing" state).
    """

    game_id: int
    played_at: datetime.datetime
    platform: Platform
    time_control_str: str | None
    user_elo: int | None
    eval_pending: bool


async def fetch_ranked_games(
    session: AsyncSession,
    *,
    user_id: int,
    tc: TimeControlBucket,
) -> list[RankedGameRow]:
    """Return the user's ranked sample for one time control, oldest game first.

    V4 Information Disclosure mitigation: the caller MUST pass the authenticated
    user's ID (from the FastAPI-Users dependency ``current_active_user.id``);
    never accept ``user_id`` as a query parameter from the client. ``user_id`` is
    bound via ``.bindparams()`` only, never f-stringed into the SQL (V5).
    """
    result = await session.execute(text(ranked_games_sql(tc)).bindparams(user_id=user_id))
    return [
        RankedGameRow(
            game_id=int(row.game_id),
            played_at=row.played_at,
            platform=row.platform,
            time_control_str=row.time_control_str,
            user_elo=int(row.user_elo),
            eval_pending=bool(row.eval_pending),
        )
        for row in result.fetchall()
    ]


async def fetch_bot_games(
    session: AsyncSession,
    *,
    user_id: int,
    tc: TimeControlBucket,
) -> list[RankedGameRow]:
    """Return the user's bot games of one time control, oldest game first.

    Same recency window and per-TC cap as the ranked sample, counted separately so bot
    games never push a ranked game out. No ±100 Elo rule: most lichess bot games lack the
    bot's rating and many FlawChess ones the player's, and a rule that applies only where
    both exist would pick games arbitrarily.

    ``user_id`` must be the authenticated user's id, as in ``fetch_ranked_games``.
    """
    user_elo = case((Game.user_color == "white", Game.white_rating), else_=Game.black_rating)
    stmt = select(
        Game.id.label("game_id"),
        Game.played_at,
        Game.platform,
        Game.time_control_str,
        user_elo.label("user_elo"),
        Game.evals_completed_at.is_(None).label("eval_pending"),
    ).where(
        Game.user_id == user_id,
        Game.is_computer_game.is_(True),
        Game.played_at >= func.now() - func.make_interval(0, RECENCY_WINDOW_MONTHS),
    )
    stmt = apply_game_filters(
        stmt,
        time_control=[tc],
        platform=None,
        rated=None,
        include_bot_games=True,
        from_date=None,
        to_date=None,
    )
    stmt = stmt.order_by(Game.played_at.desc(), Game.id.desc()).limit(RECENT_GAMES_PER_TC_CAP)
    result = await session.execute(stmt)
    return [
        RankedGameRow(
            game_id=row.game_id,
            played_at=row.played_at,
            platform=row.platform,
            time_control_str=row.time_control_str,
            user_elo=row.user_elo,
            eval_pending=row.eval_pending,
        )
        for row in reversed(result.fetchall())
    ]
