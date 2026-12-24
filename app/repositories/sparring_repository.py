"""DB access of Sparring (Phase 288): games, turns, and what a day has of them.

Reads are scoped by the user, except where a grading job reads by the primary key of a turn that a
scoped request created. Writers of a game lock its row (`game_for_update`), and starts, finishes and
settings saves take the trainer lock first (`threat_check_repository.lock_trainer`).
"""

from __future__ import annotations

import datetime
from collections.abc import Sequence

from sqlalchemy import and_, func, not_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sparring import SparringGame, SparringTurn


async def game_by_uuid(
    session: AsyncSession, *, user_id: int, game_uuid: str, lock: bool = False
) -> SparringGame | None:
    stmt = select(SparringGame).where(
        SparringGame.user_id == user_id, SparringGame.game_uuid == game_uuid
    )
    if lock:
        # The row may be in the session from before the lock.
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return (await session.execute(stmt)).scalar_one_or_none()


async def turn_with_game(
    session: AsyncSession, *, turn_id: int, lock: bool = False
) -> tuple[SparringGame, SparringTurn] | None:
    """The turn and its game, read again from the database (a grading task writes both while a
    request waits); with `lock` the game's row is locked before the turn is read."""
    game_id = select(SparringTurn.sparring_game_id).where(SparringTurn.id == turn_id)
    stmt = (
        select(SparringGame)
        .where(SparringGame.id == game_id.scalar_subquery())
        .execution_options(populate_existing=True)
    )
    if lock:
        stmt = stmt.with_for_update()
    game = (await session.execute(stmt)).scalar_one_or_none()
    if game is None:
        return None
    turn = (
        await session.execute(
            select(SparringTurn)
            .where(SparringTurn.id == turn_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    return None if turn is None else (game, turn)


async def turns_of(session: AsyncSession, *, sparring_game_id: int) -> Sequence[SparringTurn]:
    """The game's turns in playing order, read again from the database."""
    stmt = (
        select(SparringTurn)
        .where(SparringTurn.sparring_game_id == sparring_game_id)
        .order_by(SparringTurn.ply)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalars().all()


async def abandon_open_games(session: AsyncSession, *, user_id: int) -> None:
    await session.execute(
        update(SparringGame)
        .where(SparringGame.user_id == user_id, SparringGame.status == "open")
        .values(status="abandoned")
    )


async def slots_used(session: AsyncSession, *, user_id: int, day: datetime.date, goal: int) -> int:
    """Slots of the day that are gone (D7): one per started game. A finished game that does not count
    was resigned too early; it gives its slot back once the goal is higher than at its start, or the
    raised goal could not be reached (D-51)."""
    given_back = and_(
        SparringGame.status == "finished",
        SparringGame.counts_to_goal.is_(False),
        SparringGame.goal_at_start < goal,
    )
    stmt = (
        select(func.count())
        .select_from(SparringGame)
        .where(SparringGame.user_id == user_id, SparringGame.session_date == day, not_(given_back))
    )
    return (await session.execute(stmt)).scalar_one()


async def counted_games(
    session: AsyncSession, *, user_id: int, day: datetime.date
) -> Sequence[SparringGame]:
    """The day's finished games that count to the goal, in the order they ended."""
    stmt = (
        select(SparringGame)
        .where(
            SparringGame.user_id == user_id,
            SparringGame.session_date == day,
            SparringGame.counts_to_goal,
        )
        .order_by(SparringGame.finished_at, SparringGame.id)
    )
    return (await session.execute(stmt)).scalars().all()


async def day_points(session: AsyncSession, *, user_id: int, day: datetime.date) -> int:
    """Points scored in the day's games that are over."""
    stmt = (
        select(func.coalesce(func.sum(SparringTurn.points_scored), 0))
        .join(SparringGame, SparringGame.id == SparringTurn.sparring_game_id)
        .where(
            SparringGame.user_id == user_id,
            SparringGame.session_date == day,
            SparringGame.status != "open",
        )
    )
    return (await session.execute(stmt)).scalar_one()


async def has_finished_game(
    session: AsyncSession, *, user_id: int, since: datetime.datetime | None = None
) -> bool:
    stmt = select(SparringGame.id).where(
        SparringGame.user_id == user_id, SparringGame.status == "finished"
    )
    if since is not None:
        stmt = stmt.where(SparringGame.finished_at >= since)
    return (await session.execute(select(stmt.exists()))).scalar_one()


async def threat_turns(
    session: AsyncSession, *, user_id: int, game_id: int
) -> Sequence[SparringTurn]:
    """The graded turns of a stored Library game with a threat question, in playing order."""
    stmt = (
        select(SparringTurn)
        .join(SparringGame, SparringGame.id == SparringTurn.sparring_game_id)
        .where(
            SparringGame.user_id == user_id,
            SparringGame.game_id == game_id,
            SparringGame.status == "finished",
            SparringTurn.verdict.is_not(None),
        )
        .order_by(SparringTurn.ply)
    )
    return (await session.execute(stmt)).scalars().all()
