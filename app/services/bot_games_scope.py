"""Which bot-games setting governs a surface (Phase 278, SEED-261207-b7g).

The Opponent filter is gone. Two persistent user settings decide whether bot
games (``games.is_computer_game``, FlawChess games included) are part of a
surface's population:

- ``users.bot_games_in_lists`` (default on): the Library Games and Flaws lists.
- ``users.bot_games_in_statistics`` (default off): Openings, Endgames, Global
  Stats and the Library Stats tab.

Routers resolve the flag here and pass it to ``apply_game_filters`` as
``include_bot_games``; the frontend never sends it (D-06), so a surface cannot
pick the wrong setting and a stale client cannot override it.
"""

from typing import Literal

from app.models.user import User

BotGamesSurface = Literal["lists", "statistics"]


def include_bot_games_for(user: User, surface: BotGamesSurface) -> bool:
    """Return the user's bot-games setting for *surface*."""
    if surface == "lists":
        return user.bot_games_in_lists
    return user.bot_games_in_statistics
