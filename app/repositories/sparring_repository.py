"""DB access of Sparring (Phase 288): games, turns, what a day has of them, and the belts (Phase 291).

Reads are scoped by the user, except where a grading job reads by the primary key of a turn that a
scoped request created. Writers of a game lock its row (`game_for_update`), and starts, finishes and
settings saves take the trainer lock first (`threat_check_repository.lock_trainer`).
"""

from __future__ import annotations

import datetime
from collections.abc import Collection, Sequence

from sqlalchemy import and_, case, exists, func, not_, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game import Game
from app.models.sparring import SparringBelt, SparringGame, SparringTurn
from app.models.user_rating_anchors import TimeControlBucket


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


async def recent_bot_results(
    session: AsyncSession, *, user_id: int, persona_ids: Collection[str], min_plies: int, limit: int
) -> list[tuple[str, TimeControlBucket, float]]:
    """The player's latest games against these bots, as (bot, time control, score). Without Sparring games, where
    the questions help the player, and without games from a chosen position."""
    is_draw = Game.result == "1/2-1/2"
    is_win = (Game.result == "1-0") == (Game.user_color == "white")
    in_sparring = exists().where(
        SparringGame.user_id == Game.user_id, SparringGame.game_uuid == Game.platform_game_id
    )
    stmt = (
        select(
            Game.persona_id,
            Game.time_control_bucket,
            case((is_draw, 0.5), (is_win, 1.0), else_=0.0),
        )
        .where(
            Game.user_id == user_id,
            Game.platform == "flawchess",
            Game.persona_id.in_(persona_ids),
            Game.time_control_bucket.is_not(None),
            Game.ply_count >= min_plies,
            Game.initial_fen.is_(None),
            not_(in_sparring),
        )
        .order_by(Game.played_at.desc())
        .limit(limit)
    )
    return [(row[0], row[1], float(row[2])) for row in (await session.execute(stmt)).all()]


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


async def finished_game_of(
    session: AsyncSession, *, user_id: int, game_id: int
) -> SparringGame | None:
    """The finished Sparring game behind a Library game; None for every other game."""
    stmt = select(SparringGame).where(
        SparringGame.user_id == user_id,
        SparringGame.game_id == game_id,
        SparringGame.status == "finished",
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def unjudged_wins(session: AsyncSession, *, user_id: int) -> Sequence[SparringGame]:
    """Won games nobody has judged for a belt yet, the oldest first."""
    stmt = (
        select(SparringGame)
        .where(
            SparringGame.user_id == user_id,
            SparringGame.outcome == "win",
            SparringGame.belt_checked_at.is_(None),
        )
        .order_by(SparringGame.finished_at, SparringGame.id)
    )
    return (await session.execute(stmt)).scalars().all()


async def belts_of(
    session: AsyncSession, *, user_id: int, rung: int | None = None
) -> Sequence[SparringBelt]:
    """The player's belts in the order they were earned, of one row or of all."""
    stmt = select(SparringBelt).where(SparringBelt.user_id == user_id)
    if rung is not None:
        stmt = stmt.where(SparringBelt.rung == rung)
    return (
        (await session.execute(stmt.order_by(SparringBelt.earned_at, SparringBelt.id)))
        .scalars()
        .all()
    )


async def mark_belts_celebrated(
    session: AsyncSession,
    *,
    user_id: int,
    keys: Sequence[tuple[int, str]],
    at: datetime.datetime,
) -> None:
    await session.execute(
        update(SparringBelt)
        .where(
            SparringBelt.user_id == user_id,
            SparringBelt.celebrated_at.is_(None),
            tuple_(SparringBelt.rung, SparringBelt.belt).in_(keys),
        )
        .values(celebrated_at=at)
    )
