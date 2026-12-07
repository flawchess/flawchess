"""Server-resolved bot-games scope for analytics request bodies (Phase 278 D-06)."""

from typing import Any

from pydantic import BaseModel, model_validator


class ServerResolvedBotGames(BaseModel):
    """Base for request bodies whose bot-games scope the server decides.

    The router sets `include_bot_games` from the user's "bot games in statistics"
    setting with `model_copy(update=...)`. A client-sent value is dropped before
    validation, so a route that forgets the override falls back to False (bot
    games hidden) instead of honouring the client (code review, Phase 278).
    """

    include_bot_games: bool = False

    @model_validator(mode="before")
    @classmethod
    def _drop_client_include_bot_games(cls, data: Any) -> Any:
        if isinstance(data, dict) and "include_bot_games" in data:
            return {k: v for k, v in data.items() if k != "include_bot_games"}
        return data
