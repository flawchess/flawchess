"""A prepared window whose game was deleted is not served (Phase 282 D-25, AC-15).

The stock and the pool already skip a window without a game. A session prepared before the delete
still held it: at Start its slot takes another window, or is dropped when there is none.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.threat_check import ThreatCheckSession, ThreatCheckSessionWindow
from app.repositories import threat_check_repository as repo
from tests.blunder_check_seed import delete_games
from tests.threat_check_api import (
    BASE,
    Q_THREAT,
    Ctx,
    Scheduled,
    api_client,
    count,
    pool_windows,
)
from tests.threat_check_seed import insert_windows, new_window

pytestmark = pytest.mark.usefixtures("scheduled")

# A band no other test seeds a pool window in, so leaked rows cannot join these draws.
_QUIET_LEVEL = 3300


async def _own_window(ctx: Ctx, user_id: int, ply: int = 20) -> tuple[int, int]:
    """One own window on a game of its own: (window id, game id)."""
    game_id = await ctx.game(user_id, rating=_QUIET_LEVEL)
    (window_id,) = await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=game_id, question_plies=[ply], questions=[Q_THREAT], prepared_for=user_id
            )
        ],
    )
    return window_id, game_id


async def _prepared_session(ctx: Ctx, user_id: int, window_ids: Sequence[int]) -> int:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        by_id = {w.window_id: w for w in await repo.own_prepared_windows(session, user_id=user_id)}
        header = await repo.insert_session(
            session,
            user_id=user_id,
            status="prepared",
            windows=[(by_id[wid], True) for wid in window_ids],
            now_utc=None,
        )
        return header.id


async def _slots(ctx: Ctx, session_id: int) -> list[tuple[int, int, bool]]:
    """(position, window id, is_own) of the session's slots, in order."""
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        stmt = (
            select(
                ThreatCheckSessionWindow.position,
                ThreatCheckSessionWindow.window_id,
                ThreatCheckSessionWindow.is_own,
            )
            .where(ThreatCheckSessionWindow.session_id == session_id)
            .order_by(ThreatCheckSessionWindow.position)
        )
        return [(row[0], row[1], row[2]) for row in (await session.execute(stmt)).all()]


async def _drop_game(ctx: Ctx, game_id: int) -> None:
    await delete_games(ctx.test_engine, [game_id])
    ctx.game_ids.remove(game_id)


@pytest.mark.asyncio
async def test_a_gone_window_is_replaced_from_the_own_stock(ctx: Ctx) -> None:
    user_id, token = await ctx.user("tc-gone-stock")
    gone_id, gone_game = await _own_window(ctx, user_id)
    kept_id, _ = await _own_window(ctx, user_id)
    session_id = await _prepared_session(ctx, user_id, [gone_id, kept_id])
    spare_id, _ = await _own_window(ctx, user_id)
    await _drop_game(ctx, gone_game)
    async with api_client(token) as client:
        started = await client.post(BASE)
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["session_id"] == session_id and body["window_count"] == 2
    assert await _slots(ctx, session_id) == [(0, spare_id, True), (1, kept_id, True)]


@pytest.mark.asyncio
async def test_a_gone_window_is_replaced_from_the_pool_when_the_stock_is_empty(ctx: Ctx) -> None:
    user_id, token = await ctx.user("tc-gone-pool")
    other_id, _ = await ctx.user("tc-gone-pool-other")
    gone_id, gone_game = await _own_window(ctx, user_id)
    kept_id, _ = await _own_window(ctx, user_id)
    session_id = await _prepared_session(ctx, user_id, [kept_id, gone_id])
    (pool_id,) = await pool_windows(ctx, other_id, 1, elo=_QUIET_LEVEL)
    await _drop_game(ctx, gone_game)
    async with api_client(token) as client:
        started = await client.post(BASE)
    assert started.status_code == 200, started.text
    # The slot keeps its place and is served as a foreign window: no "your game" copy.
    assert await _slots(ctx, session_id) == [(0, kept_id, True), (1, pool_id, False)]


@pytest.mark.asyncio
async def test_a_gone_window_with_no_replacement_is_dropped(ctx: Ctx) -> None:
    user_id, token = await ctx.user("tc-gone-dropped")
    first_gone, first_game = await _own_window(ctx, user_id)
    kept_a, _ = await _own_window(ctx, user_id)
    second_gone, second_game = await _own_window(ctx, user_id)
    kept_b, _ = await _own_window(ctx, user_id)
    session_id = await _prepared_session(ctx, user_id, [first_gone, kept_a, second_gone, kept_b])
    await _drop_game(ctx, first_game)
    await _drop_game(ctx, second_game)
    async with api_client(token) as client:
        body = (await client.post(BASE)).json()
        # The shorter session plays from its first slot.
        first = await client.post(f"{BASE}/{session_id}/windows/0/start")
    assert body["window_count"] == 2
    assert [w["position"] for w in body["windows"]] == [0, 1]
    assert await _slots(ctx, session_id) == [(0, kept_a, True), (1, kept_b, True)]
    assert first.status_code == 200, first.text


@pytest.mark.asyncio
async def test_a_session_with_only_gone_windows_is_not_opened(
    ctx: Ctx, scheduled: Scheduled
) -> None:
    user_id, token = await ctx.user("tc-gone-all")
    gone_id, gone_game = await _own_window(ctx, user_id)
    session_id = await _prepared_session(ctx, user_id, [gone_id])
    await _drop_game(ctx, gone_game)
    async with api_client(token) as client:
        # No session to open: the start answers "being prepared" and schedules a preparation.
        assert (await client.post(BASE)).status_code == 409
    assert scheduled.preparations == [user_id]
    gone = ThreatCheckSession.id == session_id
    assert await count(ctx.test_engine, ThreatCheckSession, gone) == 0
