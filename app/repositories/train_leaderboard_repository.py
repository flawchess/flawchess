"""Weekly Train leaderboard aggregate queries (puzzle solves and blunder-check windows).

One `GROUP BY user_id` over the week window returns a few hundred rows at most.
Ranking, slicing and visibility live in `app.services.train_leaderboard`.

Sequential awaits only: never run concurrent queries on one AsyncSession
(root CLAUDE.md constraint).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.blunder_check import BlunderCheckWindow
from app.models.drill_solve import DrillSolve, DrillSource
from app.models.sparring import SparringGame, SparringTurn
from app.models.threat_check import ThreatCheckSessionWindow
from app.models.user import User
from app.services.train_score import GUESS_POINTS, MOVE_QUALITY_TIER, MOVE_TIER_POINTS


@dataclass(frozen=True)
class SolveTotals:
    """Summed points and puzzle counts, all solves and accuracy-board solves."""

    points: int
    puzzles: int
    non_filler_points: int  # source in (own puzzle, red herring), see _ACCURACY_SOURCES
    non_filler_puzzles: int


@dataclass(frozen=True)
class WeeklyAggregate:
    """One user's weekly totals plus the fields the visibility policy needs."""

    user_id: int
    totals: SolveTotals
    lichess_username: str | None
    chess_com_username: str | None
    is_guest: bool
    leaderboard_hidden: bool


@dataclass(frozen=True)
class WindowTotals:
    """Summed points and ended-window count of one user's week in a windowed mode (Blunder Check
    or, since Phase 282, Threat Check)."""

    points_scored: int
    points_possible: int
    windows: int


@dataclass(frozen=True)
class WindowAggregate:
    """One user's weekly totals of a windowed mode plus the fields the visibility policy needs."""

    user_id: int
    totals: WindowTotals
    lichess_username: str | None
    chess_com_username: str | None
    is_guest: bool
    leaderboard_hidden: bool


@dataclass(frozen=True)
class SparringTotals:
    """One user's week in Sparring (Phase 288 D8). The two boards count different games: every ranked
    game for the points, only those with all three checks on for the score."""

    points: int
    games: int
    score_points: int
    score_possible: int
    score_games: int


@dataclass(frozen=True)
class SparringAggregate:
    """One user's weekly Sparring totals plus the fields the visibility policy needs."""

    user_id: int
    totals: SparringTotals
    lichess_username: str | None
    chess_com_username: str | None
    is_guest: bool
    leaderboard_hidden: bool


# Per-row points: 1 for a correct guess plus the move tier points. The move CASE is
# built from MOVE_QUALITY_TIER / MOVE_TIER_POINTS (guarded by the parity test), not
# from the raw move_quality value. A NULL move_quality is a legacy row recorded
# before the three-way tier existed and scores 0 move points (else branch).
_GUESS_POINTS_EXPR: ColumnElement[int] = case(
    (DrillSolve.correct_guess.is_(True), GUESS_POINTS), else_=0
)
_MOVE_POINTS_EXPR: ColumnElement[int] = case(
    *[
        (DrillSolve.move_quality == int(quality), MOVE_TIER_POINTS[tier])
        for quality, tier in MOVE_QUALITY_TIER.items()
    ],
    else_=0,
)
_POINTS_EXPR: ColumnElement[int] = _GUESS_POINTS_EXPR + _MOVE_POINTS_EXPR
# D-18: the Accuracy board counts own puzzles and red herrings only. A positive list, so a
# similar player's blunder (FOREIGN_BLUNDER), the retired lichess filler (history rows) and any future source
# earn points but stay off the Accuracy board until someone adds them on purpose.
_ACCURACY_SOURCES: ColumnElement[bool] = DrillSolve.source.in_(
    [int(DrillSource.SR_ITEM), int(DrillSource.RED_HERRING)]
)


async def fetch_week_aggregates(
    session: AsyncSession, *, week_start: datetime, week_end: datetime
) -> list[WeeklyAggregate]:
    """Per-user totals for solves in the half-open window [week_start, week_end).

    The range predicate also excludes unsolved rows (solved_at NULL). Selects
    columns only, never the User entity (oauth_accounts is lazy="joined").
    """
    stmt = (
        select(
            DrillSolve.user_id,
            func.coalesce(func.sum(_POINTS_EXPR), 0),
            func.count(),
            func.coalesce(func.sum(_POINTS_EXPR).filter(_ACCURACY_SOURCES), 0),
            func.count().filter(_ACCURACY_SOURCES),
            User.lichess_username,
            User.chess_com_username,
            User.is_guest,
            User.leaderboard_hidden,
        )
        .join(User, User.id == DrillSolve.user_id)
        .where(DrillSolve.solved_at >= week_start, DrillSolve.solved_at < week_end)
        .group_by(DrillSolve.user_id, User.id)
    )
    result = await session.execute(stmt)
    return [
        WeeklyAggregate(
            user_id=int(row[0]),
            totals=SolveTotals(
                points=int(row[1]),
                puzzles=int(row[2]),
                non_filler_points=int(row[3]),
                non_filler_puzzles=int(row[4]),
            ),
            lichess_username=row[5],
            chess_com_username=row[6],
            is_guest=bool(row[7]),
            leaderboard_hidden=bool(row[8]),
        )
        for row in result.all()
    ]


async def fetch_week_bc_aggregates(
    session: AsyncSession, *, week_start: datetime, week_end: datetime
) -> list[WindowAggregate]:
    """Per-user blunder-check totals for windows ended in [week_start, week_end).

    Counts every ended window (`outcome IS NOT NULL`) by `ended_at`, whatever the owning
    session's status: a window that ended counts even if its session was later abandoned or
    expired, while a started but never ended window does not (A5). The partial index
    ix_blunder_check_windows_ended_at serves the range. Selects columns only, never the User
    entity (oauth_accounts is lazy="joined").
    """
    stmt = (
        select(
            BlunderCheckWindow.user_id,
            func.coalesce(func.sum(BlunderCheckWindow.points_scored), 0),
            func.coalesce(func.sum(BlunderCheckWindow.points_possible), 0),
            func.count(),
            User.lichess_username,
            User.chess_com_username,
            User.is_guest,
            User.leaderboard_hidden,
        )
        .join(User, User.id == BlunderCheckWindow.user_id)
        .where(
            BlunderCheckWindow.outcome.is_not(None),
            BlunderCheckWindow.ended_at >= week_start,
            BlunderCheckWindow.ended_at < week_end,
        )
        .group_by(BlunderCheckWindow.user_id, User.id)
    )
    result = await session.execute(stmt)
    return [
        WindowAggregate(
            user_id=int(row[0]),
            totals=WindowTotals(
                points_scored=int(row[1]),
                points_possible=int(row[2]),
                windows=int(row[3]),
            ),
            lichess_username=row[4],
            chess_com_username=row[5],
            is_guest=bool(row[6]),
            leaderboard_hidden=bool(row[7]),
        )
        for row in result.all()
    ]


async def fetch_week_tc_aggregates(
    session: AsyncSession, *, week_start: datetime, week_end: datetime
) -> list[WindowAggregate]:
    """Per-user Threat Check totals for windows ended in [week_start, week_end) (Phase 282 D-28).

    The twin of `fetch_week_bc_aggregates` over `threat_check_session_windows`: every ended slot
    (`outcome IS NOT NULL`) counts by `ended_at`, whatever its session's status, and a slot that
    was shown but never ended does not. The partial index
    ix_threat_check_session_windows_ended_at serves the range.
    """
    served = ThreatCheckSessionWindow
    stmt = (
        select(
            served.user_id,
            func.coalesce(func.sum(served.points_scored), 0),
            func.coalesce(func.sum(served.points_possible), 0),
            func.count(),
            User.lichess_username,
            User.chess_com_username,
            User.is_guest,
            User.leaderboard_hidden,
        )
        .join(User, User.id == served.user_id)
        .where(
            served.outcome.is_not(None),
            served.ended_at >= week_start,
            served.ended_at < week_end,
        )
        .group_by(served.user_id, User.id)
    )
    result = await session.execute(stmt)
    return [
        WindowAggregate(
            user_id=int(row[0]),
            totals=WindowTotals(
                points_scored=int(row[1]),
                points_possible=int(row[2]),
                windows=int(row[3]),
            ),
            lichess_username=row[4],
            chess_com_username=row[5],
            is_guest=bool(row[6]),
            leaderboard_hidden=bool(row[7]),
        )
        for row in result.all()
    ]


async def fetch_week_sparring_aggregates(
    session: AsyncSession, *, week_start: datetime, week_end: datetime, hide_quiet: bool = False
) -> list[SparringAggregate]:
    """Per-user Sparring totals for turns scored in [week_start, week_end) (Phase 288 D8, D-15).

    By turn, not by game: a game's points count at once and stay when the game is never finished, and
    a game over midnight on Sunday belongs to both weeks. Only games that count on the Points
    board enter (the Score % games are among them). The partial index ix_sparring_turns_scored_at
    serves the range.

    `hide_quiet` leaves out the running games without live feedback (D-94): on the board of the running
    week the player could look up whether the last answer was right. A closed week counts them.
    """
    in_score = SparringGame.counts_score.is_(True)
    stmt = (
        select(
            SparringGame.user_id,
            func.coalesce(func.sum(SparringTurn.points_scored), 0),
            func.count(SparringGame.id.distinct()),
            func.coalesce(func.sum(SparringTurn.points_scored).filter(in_score), 0),
            func.coalesce(func.sum(SparringTurn.points_possible).filter(in_score), 0),
            func.count(SparringGame.id.distinct()).filter(in_score),
            User.lichess_username,
            User.chess_com_username,
            User.is_guest,
            User.leaderboard_hidden,
        )
        .join(SparringGame, SparringGame.id == SparringTurn.sparring_game_id)
        .join(User, User.id == SparringGame.user_id)
        .where(
            SparringTurn.scored_at >= week_start,
            SparringTurn.scored_at < week_end,
            SparringGame.counts_points.is_(True),
        )
        .group_by(SparringGame.user_id, User.id)
    )
    if hide_quiet:
        stmt = stmt.where(or_(SparringGame.live_feedback.is_(True), SparringGame.status != "open"))
    result = await session.execute(stmt)
    return [
        SparringAggregate(
            user_id=int(row[0]),
            totals=SparringTotals(
                points=int(row[1]),
                games=int(row[2]),
                score_points=int(row[3]),
                score_possible=int(row[4]),
                score_games=int(row[5]),
            ),
            lichess_username=row[6],
            chess_com_username=row[7],
            is_guest=bool(row[8]),
            leaderboard_hidden=bool(row[9]),
        )
        for row in result.all()
    ]


async def fetch_session_contribution(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    week_start: datetime,
    week_end: datetime,
) -> SolveTotals:
    """One session's in-window totals for one user (session delta).

    Scoping by the caller's user id is the IDOR guard: a session id the
    caller does not own matches no rows, contributes SolveTotals(0, 0, 0, 0) and
    reveals nothing about that session. A session spanning the Sunday deadline only
    contributes its in-window solves, matching what the weekly aggregate counted.
    """
    stmt = select(
        func.coalesce(func.sum(_POINTS_EXPR), 0),
        func.count(),
        func.coalesce(func.sum(_POINTS_EXPR).filter(_ACCURACY_SOURCES), 0),
        func.count().filter(_ACCURACY_SOURCES),
    ).where(
        DrillSolve.user_id == user_id,
        DrillSolve.session_id == session_id,
        DrillSolve.solved_at >= week_start,
        DrillSolve.solved_at < week_end,
    )
    row = (await session.execute(stmt)).one()
    return SolveTotals(
        points=int(row[0]),
        puzzles=int(row[1]),
        non_filler_points=int(row[2]),
        non_filler_puzzles=int(row[3]),
    )


__all__ = [
    "SolveTotals",
    "SparringAggregate",
    "SparringTotals",
    "WeeklyAggregate",
    "WindowAggregate",
    "WindowTotals",
    "fetch_session_contribution",
    "fetch_week_aggregates",
    "fetch_week_bc_aggregates",
    "fetch_week_sparring_aggregates",
    "fetch_week_tc_aggregates",
]
