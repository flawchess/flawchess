"""Phase 278 AC-5 / AC-12: each endpoint follows the bot-games setting of its surface.

Two parts:

- A surface map: every endpoint that used to take ``opponent_type`` resolves
  ``include_bot_games`` through ``include_bot_games_for`` with the surface the
  CONTEXT assigns it (lists: Library Games and Flaws; statistics: everything
  else). The resolver is wrapped with a recorder in each router module, so a
  router that picks the wrong surface (or skips the resolver) fails here.
- An end-to-end check through the real columns: a FlawChess bot game shows in
  the Library Games list and stays out of Global Stats under the defaults, and
  flipping both settings through the profile PUT swaps that.

Data isolation: the end-to-end test commits Game rows for its own user and
deletes them in ``finally`` (project_eval_lottery_test_isolation).
"""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.main import app
from app.models.game import Game
from app.models.user import User
from app.routers import endgames as endgames_router
from app.routers import insights as insights_router
from app.routers import library as library_router
from app.routers import openings as openings_router
from app.routers import stats as stats_router
from app.schemas.opening_insights import OpeningInsightsRequest
from app.schemas.openings import NextMovesRequest, OpeningsRequest, TimeSeriesRequest
from app.services.bot_games_scope import BotGamesSurface, include_bot_games_for


async def _register_and_login_with_id(client: httpx.AsyncClient) -> tuple[dict[str, str], int]:
    email = f"bot_scope_{uuid.uuid4().hex[:8]}@example.com"
    password = "testpassword123"
    reg = await client.post("/api/auth/register", json={"email": email, "password": password})
    login = await client.post("/api/auth/jwt/login", data={"username": email, "password": password})
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, int(reg.json()["id"])


async def _register_and_login(client: httpx.AsyncClient) -> dict[str, str]:
    headers, _user_id = await _register_and_login_with_id(client)
    return headers


# (method, path, query params, json body, router module, expected surface)
_ENDPOINTS: list[tuple[str, str, dict[str, Any], dict[str, Any] | None, Any, BotGamesSurface]] = [
    ("GET", "/api/library/games", {}, None, library_router, "lists"),
    ("GET", "/api/library/flaws", {}, None, library_router, "lists"),
    ("GET", "/api/library/flaw-stats", {}, None, library_router, "statistics"),
    ("GET", "/api/library/flaw-comparison", {}, None, library_router, "statistics"),
    (
        "GET",
        "/api/library/facepalm-comparison",
        {"color": "white"},
        None,
        library_router,
        "statistics",
    ),
    ("GET", "/api/library/tactic-comparison", {}, None, library_router, "statistics"),
    ("GET", "/api/stats/rating-history", {}, None, stats_router, "statistics"),
    ("GET", "/api/stats/global", {}, None, stats_router, "statistics"),
    ("GET", "/api/stats/most-played-openings", {}, None, stats_router, "statistics"),
    (
        "POST",
        "/api/stats/bookmark-phase-entry-metrics",
        {},
        {"bookmarks": []},
        stats_router,
        "statistics",
    ),
    ("GET", "/api/endgames/ranked-stats", {}, None, endgames_router, "statistics"),
    ("GET", "/api/endgames/stats", {}, None, endgames_router, "statistics"),
    ("GET", "/api/endgames/games", {"endgame_class": "rook"}, None, endgames_router, "statistics"),
    ("POST", "/api/openings/positions", {}, {}, openings_router, "statistics"),
    ("POST", "/api/openings/time-series", {}, {"bookmarks": []}, openings_router, "statistics"),
    ("POST", "/api/openings/next-moves", {}, {"target_hash": 1}, openings_router, "statistics"),
    ("POST", "/api/insights/openings", {}, {"color": "white"}, insights_router, "statistics"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path", "params", "body", "module", "surface"),
    _ENDPOINTS,
    ids=[e[1] for e in _ENDPOINTS],
)
async def test_endpoint_resolves_its_surface(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
    params: dict[str, Any],
    body: dict[str, Any] | None,
    module: Any,
    surface: BotGamesSurface,
) -> None:
    seen: list[BotGamesSurface] = []

    def _recording(user: User, s: BotGamesSurface) -> bool:
        seen.append(s)
        return include_bot_games_for(user, s)

    recorder: Callable[[User, BotGamesSurface], bool] = _recording
    monkeypatch.setattr(module, "include_bot_games_for", recorder)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        headers = await _register_and_login(client)
        # AC-12: a stale client's opponent_type is ignored, never rejected.
        stale_params = {**params, "opponent_type": "human"}
        if method == "GET":
            resp = await client.get(path, params=stale_params, headers=headers)
        else:
            resp = await client.post(path, params=stale_params, json=body, headers=headers)

    assert resp.status_code == 200, resp.text
    assert seen, "the endpoint must resolve include_bot_games from the user's setting"
    assert set(seen) == {surface}


async def _seed(
    session_maker: async_sessionmaker[AsyncSession],
    *,
    user_id: int,
    platform: str,
    is_computer_game: bool,
    rated: bool,
) -> int:
    async with session_maker() as session:
        game = Game(
            user_id=user_id,
            platform=platform,
            platform_game_id=f"bgs-{uuid.uuid4().hex[:10]}",
            pgn="1. e4 e5 1-0",
            result="1-0",
            user_color="white",
            rated=rated,
            is_computer_game=is_computer_game,
            time_control_str="600+0",
            time_control_bucket="rapid",
            time_control_seconds=600,
            played_at=datetime.datetime(2026, 6, 1, tzinfo=datetime.timezone.utc),
        )
        session.add(game)
        await session.commit()
        await session.refresh(game)
        return game.id


def _global_total(body: dict[str, Any]) -> int:
    return sum(row["total"] for row in body["by_time_control"])


def _endgame_tab_bot_games(body: dict[str, Any]) -> int:
    return sum(tc["bot_games"] for tc in body["tcs"])


@pytest.mark.asyncio
async def test_settings_move_a_flawchess_game_between_surfaces(test_engine: Any) -> None:
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        headers, user_id = await _register_and_login_with_id(client)
        try:
            human_id = await _seed(
                session_maker,
                user_id=user_id,
                platform="lichess",
                is_computer_game=False,
                rated=True,
            )
            bot_id = await _seed(
                session_maker,
                user_id=user_id,
                platform="flawchess",
                is_computer_game=True,
                rated=False,
            )

            # Defaults: bot games in the lists, not in statistics. The Rated default
            # (rated=true) does not hide the unrated bot game (D-04).
            games = await client.get(
                "/api/library/games", params={"rated": "true", "limit": 100}, headers=headers
            )
            stats = await client.get("/api/stats/global", headers=headers)
            assert {g["game_id"] for g in games.json()["games"]} == {human_id, bot_id}
            assert _global_total(stats.json()) == 1
            endgames = await client.get("/api/endgames/ranked-stats", headers=headers)
            assert endgames.json() == {"tcs": []}

            put = await client.put(
                "/api/users/me/profile",
                json={"bot_games_in_lists": False, "bot_games_in_statistics": True},
                headers=headers,
            )
            assert put.status_code == 200

            games = await client.get(
                "/api/library/games", params={"rated": "true", "limit": 100}, headers=headers
            )
            stats = await client.get("/api/stats/global", headers=headers)
            assert {g["game_id"] for g in games.json()["games"]} == {human_id}
            assert _global_total(stats.json()) == 2
            # The Endgames Stats tab shows the bot game too, and drops it again when the
            # setting goes off.
            endgames = await client.get("/api/endgames/ranked-stats", headers=headers)
            assert _endgame_tab_bot_games(endgames.json()) == 1
            await client.put(
                "/api/users/me/profile", json={"bot_games_in_statistics": False}, headers=headers
            )
            endgames = await client.get("/api/endgames/ranked-stats", headers=headers)
            assert endgames.json() == {"tcs": []}
        finally:
            async with session_maker() as session:
                await session.execute(delete(Game).where(Game.user_id == user_id))
                await session.commit()


@pytest.mark.parametrize(
    ("model", "body"),
    [
        (OpeningsRequest, {}),
        (TimeSeriesRequest, {"bookmarks": []}),
        (NextMovesRequest, {"target_hash": 1}),
        (OpeningInsightsRequest, {"color": "white"}),
    ],
    ids=lambda v: v.__name__ if isinstance(v, type) else "",
)
def test_client_cannot_set_include_bot_games(model: Any, body: dict[str, Any]) -> None:
    """The scope is server-resolved (D-06): a client-sent value is dropped, never honoured.

    A route that forgets the router's model_copy override then hides bot games
    instead of following the client (code review, Phase 278).
    """
    parsed = model.model_validate({**body, "include_bot_games": True})
    assert parsed.include_bot_games is False
    # The router override still applies.
    assert parsed.model_copy(update={"include_bot_games": True}).include_bot_games is True
