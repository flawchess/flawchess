"""trainer_level.py - the one playing level of a user (Blunder Check's rule, 250 D-14, 251 D-17).

The median pinned (lichess-blitz-equivalent) Elo of the user's recent rated games against humans in
their most-played time control, else the Elo of the level they chose in Train, else 1500. Used
where a user's strength is needed without a game that states it: Threat Check composes at it, and
the Maia flaw scorer falls back to it for a game without a player rating.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import blunder_check_repository, train_repository
from app.services.blunder_check_selection import (
    USER_LEVEL_SCAN_GAMES,
    level_fallback_elo,
    user_level_elo,
)


async def trainer_level(session: AsyncSession, *, user_id: int) -> float:
    """The user's level: median pinned Elo of recent rated games, else the stored level."""
    settings = await train_repository.get_settings(session, user_id=user_id)
    fallback = level_fallback_elo(None if settings is None else settings.blunder_check_level)
    rows = await blunder_check_repository.recent_rated_games(
        session, user_id=user_id, limit=USER_LEVEL_SCAN_GAMES
    )
    return user_level_elo(rows, fallback=fallback)
