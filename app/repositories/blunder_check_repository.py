"""DB access for the blunder check (Phase 249).

All SQL lives here. Every query that reads a solver's windows or sessions filters by the
solver's `user_id`, which always comes from the auth dependency (IDOR guard).
"""

from __future__ import annotations

import datetime
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

from sqlalchemy import (
    ColumnElement,
    and_,
    case,
    delete,
    exists,
    func,
    not_,
    or_,
    select,
    tablesample,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, load_only
from sqlalchemy.sql.expression import SQLColumnExpression

from app.models.blunder_check import (
    BETTER_MOVE_OUTCOMES,
    FIRST_ATTEMPT,
    AnswerKind,
    AnswerResult,
    BlunderCheckAnswer,
    BlunderCheckSession,
    BlunderCheckWindow,
    WindowArm,
    WindowCase,
    WindowOutcome,
)
from app.models.drill_session import DrillSession
from app.models.drill_solve import DrillMoveQuality, DrillSolve, DrillSource
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.user import User
from app.repositories.game_flaws_repository import _SEVERITY_INT
from app.repositories.library_repository import (
    NO_TACTIC_SLOTS,
    VisibleTacticSlots,
    visible_tactic_slots,
)
from app.repositories.query_utils import (
    ANALYTICS_INCLUDED_PLATFORMS,
    apply_game_filters,
    player_only_gate,
)
from app.services.blunder_check_rules import (
    FACEPALM_DRILL_LAMBDA,
    FACEPALM_SCORE_MIN,
    REPEAT_GAP_DAYS,
)
from app.services.facepalm_score import facepalm_expr

# The partial unique index that makes the one-open-session invariant a DB guarantee.
_OPEN_SESSION_INDEX: Final = "uq_blunder_check_sessions_user_open"
# A window judges the user's moves only, every other ply: N moves span 2N - 1 plies.
_PLIES_PER_USER_MOVE: Final = 2


@dataclass(frozen=True)
class WindowProgressRow:
    """One window's progress as the session strip needs it."""

    position: int
    outcome: WindowOutcome | None
    started_at: datetime.datetime | None
    points_scored: int
    # A caught or missed blunder whose better move was not played yet (the window is ended but not done).
    better_move_pending: bool


@dataclass(frozen=True)
class SessionProgress:
    """An open or completed session header plus its windows ordered by position."""

    session_id: int
    window_count: int
    windows: list[WindowProgressRow]
    completed: bool = False

    @property
    def pending_better_move_position(self) -> int | None:
        """The latest started window, when it is a caught or missed blunder waiting for its better move.

        Bug fix (Phase 249 review): a reload during the better-move step skipped to the next window,
        because the ended window already had an outcome, and its better-move points could never be
        earned. Such a window stays the session's current one until the better move is played. An
        earlier window's unplayed better move does not count: the session has moved past it.
        """
        started = [row for row in self.windows if row.started_at is not None]
        if not started:
            return None
        latest = max(started, key=lambda row: row.position)
        return latest.position if latest.better_move_pending else None

    @property
    def is_played_out(self) -> bool:
        """Every window has ended and no better move is left to play."""
        return (
            bool(self.windows)
            and all(row.outcome is not None for row in self.windows)
            and self.pending_better_move_position is None
        )


async def session_progress(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    window_count: int,
    completed: bool = False,
) -> SessionProgress:
    """The session's windows as progress rows, ordered by position."""
    rows = (
        await session.execute(
            select(
                BlunderCheckWindow.position,
                BlunderCheckWindow.outcome,
                BlunderCheckWindow.started_at,
                BlunderCheckWindow.points_scored,
                BlunderCheckWindow.better_move_tier,
            )
            .where(
                BlunderCheckWindow.session_id == session_id,
                BlunderCheckWindow.user_id == user_id,
            )
            .order_by(BlunderCheckWindow.position)
        )
    ).all()
    windows = [
        WindowProgressRow(
            position=row.position,
            outcome=None if row.outcome is None else WindowOutcome(row.outcome),
            started_at=row.started_at,
            points_scored=row.points_scored,
            better_move_pending=(
                row.outcome is not None
                and WindowOutcome(row.outcome) in BETTER_MOVE_OUTCOMES
                and row.better_move_tier is None
            ),
        )
        for row in rows
    ]
    return SessionProgress(
        session_id=session_id, window_count=window_count, windows=windows, completed=completed
    )


async def open_session_progress(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> SessionProgress | None:
    """The user's open session with its window progress, or None when there is none.

    An open row whose window has elapsed (`expires_on <= today`) is not current: the read path
    ignores it and never writes (the compose path expires it, see `expire_stale_sessions`).
    """
    header = (
        await session.execute(
            select(BlunderCheckSession.id, BlunderCheckSession.window_count).where(
                BlunderCheckSession.user_id == user_id,
                BlunderCheckSession.status == "open",
                BlunderCheckSession.expires_on > today,
            )
        )
    ).one_or_none()
    if header is None:
        return None
    return await session_progress(
        session, user_id=user_id, session_id=header.id, window_count=header.window_count
    )


async def completed_session_in_window(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> SessionProgress | None:
    """The user's newest completed session still inside its window, or None.

    Bug fix: finishing a session flips it to 'completed', so the open-session lookup stopped
    seeing it and a second Start on an already finished day composed a brand-new session. A done
    day must show its recap until the next session day starts, so compose returns this session
    instead of composing (same rule as the puzzle twin `train_repository.completed_session_in_window`).

    In-window means `expires_on > today`; `expire_stale_sessions` never touches completed rows,
    so this date predicate is the only window authority.
    """
    header = (
        await session.execute(
            select(BlunderCheckSession.id, BlunderCheckSession.window_count)
            .where(
                BlunderCheckSession.user_id == user_id,
                BlunderCheckSession.status == "completed",
                BlunderCheckSession.expires_on > today,
            )
            .order_by(BlunderCheckSession.id.desc())
            .limit(1)
        )
    ).one_or_none()
    if header is None:
        return None
    return await session_progress(
        session,
        user_id=user_id,
        session_id=header.id,
        window_count=header.window_count,
        completed=True,
    )


async def stale_open_session_ids(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> list[int]:
    """The user's open sessions whose window has elapsed (`expires_on <= today`)."""
    stmt = select(BlunderCheckSession.id).where(
        BlunderCheckSession.user_id == user_id,
        BlunderCheckSession.status == "open",
        BlunderCheckSession.expires_on <= today,
    )
    return list((await session.execute(stmt)).scalars().all())


async def expire_stale_sessions(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> None:
    """Close out the user's open sessions whose window has elapsed (`expires_on <= today`).

    Flips them to 'expired', then deletes their windows that were never started (A9): a blunder
    the user was never shown goes back to the pool. Windows that were shown stay stored (D-01),
    so a shown blunder is never served again (the served-set lookup reads them).
    """
    expired_ids = (
        (
            await session.execute(
                update(BlunderCheckSession)
                .where(
                    BlunderCheckSession.user_id == user_id,
                    BlunderCheckSession.status == "open",
                    BlunderCheckSession.expires_on <= today,
                )
                .values(status="expired")
                .returning(BlunderCheckSession.id)
            )
        )
        .scalars()
        .all()
    )
    if not expired_ids:
        return
    await session.execute(
        delete(BlunderCheckWindow)
        .where(
            BlunderCheckWindow.session_id.in_(expired_ids),
            BlunderCheckWindow.user_id == user_id,
            BlunderCheckWindow.started_at.is_(None),
        )
        .execution_options(synchronize_session=False)
    )


async def get_session_date(
    session: AsyncSession, *, user_id: int, session_id: int
) -> datetime.date | None:
    """The local day the user's session was composed on; None for an unknown or foreign id."""
    return (
        await session.execute(
            select(BlunderCheckSession.session_date).where(
                BlunderCheckSession.id == session_id,
                BlunderCheckSession.user_id == user_id,
            )
        )
    ).scalar_one_or_none()


# ---------------------------------------------------------------------------
# Session insert (one-open race)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WindowSelectionRecord:
    """The Phase 261 serve-time record of one blunder window (what was served and why).

    The arm and its probability, the facepalm score as the loader read it plus its five inputs, and
    the type-line facts on the facepalm-type side (`type_swing` None = nothing settled).
    """

    arm: WindowArm
    arm_probability: float
    facepalm_score: float
    played_prob: float
    loss: float
    missed: float
    best_prob: float | None
    reply_prob: float | None
    type_swing: int | None
    type_mate: bool


@dataclass(frozen=True)
class NewWindow:
    """One composed window, ready to insert (the plan 03 composer's output row)."""

    position: int
    game_id: int
    is_own: bool
    window_length: int
    blunder_position: int | None
    first_ply: int
    blunder_ply: int | None
    window_case: WindowCase
    mover_elo: int | None
    start_fen: str
    move_ucis: str
    lead_in_plies: int
    key_uci: str | None
    refutation_uci: str | None
    points_possible: int
    prior_uci: str | None = None
    # Phase 261: None for a herring window (and for a blunder window with no usable record).
    selection: WindowSelectionRecord | None = None
    # Phase 280: 1 for a first serve, 2 or 3 for a repeat (which then carries the repeat arm).
    attempt: int = FIRST_ATTEMPT


def _selection_columns(record: WindowSelectionRecord | None) -> dict[str, Any]:
    """The ten Phase 261 columns of a window row; a missing record leaves all of them NULL."""
    if record is None:
        return {}
    return {
        "selection_arm": int(record.arm),
        "arm_probability": record.arm_probability,
        "facepalm_score": record.facepalm_score,
        "facepalm_played_prob": record.played_prob,
        "facepalm_loss": record.loss,
        "facepalm_missed": record.missed,
        "facepalm_best_prob": record.best_prob,
        "facepalm_reply_prob": record.reply_prob,
        "type_swing": record.type_swing,
        "type_mate": record.type_mate,
    }


def _window_row(*, session_id: int, user_id: int, window: NewWindow) -> BlunderCheckWindow:
    """The frozen window row for a composed `NewWindow` (shared by insert and extension)."""
    return BlunderCheckWindow(
        session_id=session_id,
        position=window.position,
        user_id=user_id,
        game_id=window.game_id,
        is_own=window.is_own,
        window_length=window.window_length,
        blunder_position=window.blunder_position,
        first_ply=window.first_ply,
        blunder_ply=window.blunder_ply,
        window_case=int(window.window_case),
        mover_elo=window.mover_elo,
        start_fen=window.start_fen,
        move_ucis=window.move_ucis,
        lead_in_plies=window.lead_in_plies,
        prior_uci=window.prior_uci,
        key_uci=window.key_uci,
        refutation_uci=window.refutation_uci,
        points_possible=window.points_possible,
        attempt=window.attempt,
        **_selection_columns(window.selection),
    )


async def insert_session(
    session: AsyncSession,
    *,
    user_id: int,
    windows: Sequence[NewWindow],
    now_utc: datetime.datetime,
    session_date: datetime.date,
    expires_on: datetime.date,
) -> int | None:
    """Insert an open session with its frozen windows; return the new id.

    `session_date` is the user's local day (`train_scheduler.local_today`) and `expires_on` the
    first local day the session is no longer current (`train_scheduler.session_window`).

    Returns None when a concurrent request already holds the user's open session (the
    partial unique index fired inside the SAVEPOINT); the caller resumes that session.
    """
    try:
        async with session.begin_nested():
            header = BlunderCheckSession(
                user_id=user_id,
                status="open",
                window_count=len(windows),
                started_at=now_utc,
                session_date=session_date,
                expires_on=expires_on,
            )
            session.add(header)
            # Surfaces uq_blunder_check_sessions_user_open here if a concurrent request won.
            await session.flush()
            for w in windows:
                session.add(_window_row(session_id=header.id, user_id=user_id, window=w))
            await session.flush()
            return header.id
    except IntegrityError as exc:
        # Only the one-open-session index is an expected race loss; any other integrity
        # failure (a CHECK, a bad FK) is a real bug and must surface.
        if _OPEN_SESSION_INDEX not in str(exc.orig):
            raise
        return None


# ---------------------------------------------------------------------------
# Candidate game picks
# ---------------------------------------------------------------------------


async def puzzle_cooled_pairs(
    session: AsyncSession, *, user_id: int, since: datetime.date
) -> list[tuple[int, int]]:
    """(game_id, ply) of every flaw served as a puzzle (SR row) to this user since `since`.

    "Served" means actually shown (owner decision on WR-01): only a row that was attempted
    (`solved_at IS NOT NULL`) counts. Composition pre-inserts every row of a puzzle session with
    `solved_at = NULL` (a status read on every Today mount does it), so without this filter a
    user who only plays blunder check would have their own flaws cooled for puzzles never shown.

    Cross-mode cooldown (Phase 251 D-16): a flaw shown in a puzzle session is ineligible for blunder
    check until `CROSS_MODE_COOLDOWN_DAYS` local days after its last serve. `since` is
    `today - CROSS_MODE_COOLDOWN_DAYS` from the caller's resolved local today, compared with the
    puzzle session's local `session_date`. The scan starts from drill_sessions (filtered on
    user_id and session_date) because drill_solves has no user index. Only own puzzle rows
    (`source == SR_ITEM`) count: herring and foreign-blunder rows carry no own flaw. A row whose game was
    deleted has a NULL `game_id`.
    """
    rows = (
        await session.execute(
            select(DrillSolve.game_id, DrillSolve.ply)
            .join(DrillSession, DrillSession.id == DrillSolve.session_id)
            .where(
                DrillSession.user_id == user_id,
                DrillSession.session_date >= since,
                DrillSolve.source == DrillSource.SR_ITEM,
                DrillSolve.game_id.isnot(None),
                # WR-01: only attempted rows were shown; pre-materialised rows have NULL solved_at.
                DrillSolve.solved_at.isnot(None),
            )
            .distinct()
        )
    ).all()
    return [(int(game_id), int(ply)) for game_id, ply in rows]


def _unserved_qualifying_blunder_exists(
    game_id_col: SQLColumnExpression[int],
    user_color_col: SQLColumnExpression[str],
    user_id: int,
    *,
    flaw_owner_id: int | None = None,
    cooled_pairs: Sequence[tuple[int, int]] = (),
    min_score: float | None = FACEPALM_SCORE_MIN,
) -> ColumnElement[bool]:
    """EXISTS a qualifying blunder (drill facepalm score >= `min_score`) this user was not served yet.

    The score is the query-time expression over the stored facts with the drill lambda
    (`facepalm_expr(FACEPALM_DRILL_LAMBDA)`, 254 D-01 / D-03), not a stored column. Unscored
    rows drop out by SQL semantics. `min_score` defaults to the main arm's cut; None is the
    exploration arm's scored probe (Phase 261, D-10): every scored row qualifies (`IS NOT NULL`,
    the inputs must exist to be snapshotted), served by the same covering index
    ix_game_flaws_facepalm_inputs, so no new index. Only blunders played by the game owner's side qualify
    (`player_only_gate` on `user_color_col`, the game's own color, never the requester's):
    opponent rows carry scores too since SEED-261114-iuv Part A step 4, and the drill must
    never serve the opponent's blunder as the owner's. `user_color_col` is the games row of
    the outer query: `Game.user_color` for the own pick, the TABLESAMPLE alias column for the
    foreign pick. It is correlated like `game_id_col`, so no second games join is added here.

    "Served" is a window of this user on the same game whose blunder_ply is the blunder's ply
    (250 D-17). The own pick reads the flaw rows from ix_game_flaws_facepalm_inputs (it needs
    both the severity and the `flaw_owner_id` pin), the foreign pick from ix_game_flaws_game_id;
    the NOT EXISTS uses ix_blunder_check_windows_user_game.

    `flaw_owner_id` pins game_flaws.user_id (the game owner, redundant with the game id) when
    the caller knows it. Bug fix: without it the own-game pick had no selective predicate on
    game_flaws, so on prod the planner hashed a sequential scan of the whole table (17.8 s for
    one session start).

    `cooled_pairs` are (game_id, ply) flaws served as puzzles inside the cross-mode cooldown
    (D-16); those flaw rows do not count as unserved here.
    """
    # correlate_except: the games table (or the TABLESAMPLE alias) sits two SELECT levels up, past
    # the flaw EXISTS, so auto-correlation would pull it into this FROM list as a cross join.
    already_served = (
        exists()
        .where(
            BlunderCheckWindow.user_id == user_id,
            BlunderCheckWindow.game_id == game_id_col,
            BlunderCheckWindow.blunder_ply == GameFlaw.ply,
        )
        .correlate_except(BlunderCheckWindow)
    )
    score = facepalm_expr(FACEPALM_DRILL_LAMBDA)
    conditions: list[ColumnElement[bool]] = [
        GameFlaw.game_id == game_id_col,
        # Bug fix: the severity was missing, so the partial index ix_game_flaws_facepalm_inputs
        # (WHERE severity = 2) could not serve the probe and every candidate game cost reads of
        # the wide heap rows (17 s uncached for 20k games on prod, 2026-12-15). It also let the
        # few scored mistakes pick a game `load_blunder_flaws` then finds no blunder in.
        GameFlaw.severity == _SEVERITY_INT["blunder"],
        score.isnot(None) if min_score is None else score >= min_score,
        # Owner side only: a parity filter on the flaw rows the index probe already fetched.
        player_only_gate(GameFlaw.ply, user_color_col),
        not_(already_served),
    ]
    if flaw_owner_id is not None:
        conditions.append(GameFlaw.user_id == flaw_owner_id)
    if cooled_pairs:
        conditions.append(tuple_(GameFlaw.game_id, GameFlaw.ply).not_in(list(cooled_pairs)))
    return exists().where(and_(*conditions))


async def pick_own_game_ids(
    session: AsyncSession,
    *,
    user_id: int,
    limit: int,
    exclude_ids: Sequence[int],
    require_facepalm: bool = False,
    cooled_pairs: Sequence[tuple[int, int]] = (),
    min_score: float | None = FACEPALM_SCORE_MIN,
) -> list[int]:
    """Random ids of the user's fully evaluated games (index scan on ix_games_user_full_evals).

    Platform is filtered at load time, not here, to keep the scan on the index. No age
    weighting: ordering by age needs the heap and defeats the index scan. `require_facepalm`
    keeps only games holding a qualifying blunder the user has not been served yet; the EXISTS
    reads ix_game_flaws_facepalm_inputs. `cooled_pairs` (flaws served as puzzles inside
    the cross-mode cooldown, D-16) never count as such a blunder. `min_score` (with
    `require_facepalm`) is the probe's score floor; None drops the cut (Phase 261 exploration).
    """
    stmt = select(Game.id).where(
        Game.user_id == user_id,
        Game.full_evals_completed_at.isnot(None),
        Game.initial_fen.is_(None),
    )
    if exclude_ids:
        stmt = stmt.where(Game.id.notin_(exclude_ids))
    if require_facepalm:
        stmt = stmt.where(
            _unserved_qualifying_blunder_exists(
                Game.id,
                Game.user_color,
                user_id,
                flaw_owner_id=user_id,
                cooled_pairs=cooled_pairs,
                min_score=min_score,
            )
        )
    stmt = stmt.order_by(func.random()).limit(limit)
    return [int(i) for i in (await session.execute(stmt)).scalars().all()]


async def pick_foreign_game_ids(
    session: AsyncSession,
    *,
    user_id: int,
    raw_low: int,
    raw_high: int,
    limit: int,
    exclude_ids: Sequence[int],
    sample_percent: float,
    require_facepalm: bool = False,
    min_score: float | None = FACEPALM_SCORE_MIN,
) -> list[int]:
    """Ids of other users' fully evaluated games whose owner's rating at game time is in range (D-09).

    Uses TABLESAMPLE SYSTEM so the pick never scans the whole games table. Guests are
    excluded (their games never get the full pipeline) and so are the caller's own games.
    `require_facepalm` keeps only games holding a qualifying blunder the caller has not been
    served yet (the NOT EXISTS is scoped to the caller's own windows); `min_score` None drops
    the score cut (Phase 261 exploration probe, scored rows only).
    Only game ids leave the repository: no usernames, emails or owner ids.
    """
    sampled = tablesample(Game.__table__, func.system(sample_percent), name="g")
    owner_rating = case(
        (sampled.c.user_color == "white", sampled.c.white_rating),
        else_=sampled.c.black_rating,
    )
    stmt = (
        select(sampled.c.id)
        .join(User, User.id == sampled.c.user_id)
        .where(
            sampled.c.user_id != user_id,
            User.is_guest.is_(False),
            sampled.c.full_evals_completed_at.isnot(None),
            sampled.c.platform.in_(ANALYTICS_INCLUDED_PLATFORMS),
            owner_rating.between(raw_low, raw_high),
        )
    )
    if exclude_ids:
        stmt = stmt.where(sampled.c.id.notin_(exclude_ids))
    if require_facepalm:
        stmt = stmt.where(
            _unserved_qualifying_blunder_exists(
                sampled.c.id, sampled.c.user_color, user_id, min_score=min_score
            )
        )
    stmt = stmt.limit(limit)
    return [int(i) for i in (await session.execute(stmt)).scalars().all()]


async def pick_nearest_foreign_game_ids(
    session: AsyncSession,
    *,
    user_id: int,
    level: int,
    limit: int,
    pool_size: int,
    exclude_ids: Sequence[int],
    sample_percent: float,
    require_facepalm: bool = False,
    min_score: float | None = FACEPALM_SCORE_MIN,
) -> list[int]:
    """Ids of other users' fully evaluated games whose owner's rating is closest to `level`.

    The fallback of `pick_foreign_game_ids` for a user whose rating band holds too little (a very
    low or very high level, or a small table): no rating range, the `pool_size` sampled games
    nearest to `level` are kept and `limit` of them are returned in random order. The distance is
    on the raw rating, an approximation of the pinned Elo the composer ranks by after loading.
    `require_facepalm` is applied to the nearest pool only, so the blunder probe runs at most
    `pool_size` times however large the sample is. Same guest, own-game, platform and full-eval
    filters as the band pick (and the same `min_score`); only game ids leave the repository.
    """
    sampled = tablesample(Game.__table__, func.system(sample_percent), name="g")
    owner_rating = case(
        (sampled.c.user_color == "white", sampled.c.white_rating),
        else_=sampled.c.black_rating,
    )
    nearest_stmt = (
        select(sampled.c.id.label("id"), sampled.c.user_color.label("user_color"))
        .join(User, User.id == sampled.c.user_id)
        .where(
            sampled.c.user_id != user_id,
            User.is_guest.is_(False),
            sampled.c.full_evals_completed_at.isnot(None),
            sampled.c.platform.in_(ANALYTICS_INCLUDED_PLATFORMS),
            owner_rating.isnot(None),
        )
    )
    if exclude_ids:
        nearest_stmt = nearest_stmt.where(sampled.c.id.notin_(exclude_ids))
    nearest = (
        nearest_stmt.order_by(func.abs(owner_rating - level)).limit(pool_size).subquery("nearest")
    )
    stmt = select(nearest.c.id)
    if require_facepalm:
        stmt = stmt.where(
            _unserved_qualifying_blunder_exists(
                nearest.c.id, nearest.c.user_color, user_id, min_score=min_score
            )
        )
    stmt = stmt.order_by(func.random()).limit(limit)
    return [int(i) for i in (await session.execute(stmt)).scalars().all()]


# ---------------------------------------------------------------------------
# Batch loaders
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CandidateGame:
    """The per-game columns the composer needs (owner rating side resolved by user_color)."""

    game_id: int
    user_color: Literal["white", "black"]
    platform: str
    time_control_bucket: str | None
    time_control_str: str | None
    white_rating: int | None
    black_rating: int | None
    pgn: str


async def load_candidate_games(
    session: AsyncSession, game_ids: Sequence[int]
) -> list[CandidateGame]:
    """Games by id, restricted to the analytics-included platforms and the standard start
    (Phase 293 D-07), ordered by id."""
    if not game_ids:
        return []
    stmt = (
        select(
            Game.id,
            Game.user_color,
            Game.platform,
            Game.time_control_bucket,
            Game.time_control_str,
            Game.white_rating,
            Game.black_rating,
            Game.pgn,
        )
        .where(
            Game.id.in_(game_ids),
            Game.platform.in_(ANALYTICS_INCLUDED_PLATFORMS),
            Game.initial_fen.is_(None),
        )
        .order_by(Game.id)
    )
    return [
        CandidateGame(
            game_id=row[0],
            user_color=cast(Literal["white", "black"], row[1]),
            platform=row[2],
            time_control_bucket=row[3],
            time_control_str=row[4],
            white_rating=row[5],
            black_rating=row[6],
            pgn=row[7],
        )
        for row in (await session.execute(stmt)).all()
    ]


async def load_positions(
    session: AsyncSession, game_ids: Sequence[int]
) -> dict[int, list[GamePosition]]:
    """Per-game position rows ordered by ply, with only the columns the windowing reads."""
    by_game: dict[int, list[GamePosition]] = defaultdict(list)
    if not game_ids:
        return by_game
    stmt = (
        select(GamePosition)
        .options(
            load_only(
                GamePosition.game_id,
                GamePosition.ply,
                GamePosition.eval_cp,
                GamePosition.eval_mate,
                GamePosition.move_san,
                GamePosition.best_move,
                GamePosition.pv,
                # The early-ply floor reads the phase (judge_game).
                GamePosition.phase,
            )
        )
        .where(GamePosition.game_id.in_(game_ids))
        .order_by(GamePosition.game_id, GamePosition.ply)
    )
    for position in (await session.execute(stmt)).scalars().all():
        by_game[position.game_id].append(position)
    return by_game


@dataclass(frozen=True)
class BlunderFlawRow:
    """A stored blunder with its facepalm score (structurally the candidates FlawLike protocol)."""

    ply: int
    severity: int
    is_miss: bool
    facepalm_score: float | None
    # Phase 261: the five stored inputs of the score, snapshotted on the window (same order as
    # the loader's select, rows are built positionally).
    maia_played_prob: float | None
    material_loss: float | None
    material_missed: float | None
    maia_best_prob: float | None
    maia_best_reply_prob: float | None


async def load_blunder_flaws(
    session: AsyncSession, game_ids: Sequence[int]
) -> dict[int, list[BlunderFlawRow]]:
    """Every scored owner-side stored blunder per game, with its score and the five inputs.

    The score is `facepalm_expr(FACEPALM_DRILL_LAMBDA)` over the stored facts (254 D-01 / D-03),
    bound once and used both as the selected `facepalm_score` column and in the filter. Since
    Phase 261 the 0.70 cut (FACEPALM_SCORE_MIN) is no longer applied here: the composer applies it
    per slot at option time, because an exploration slot draws from the whole scored range.
    Unscored rows (a NULL score) are dropped: they can be snapshotted by neither arm.
    The SQL keeps only owner-side blunders (the game's own user_color, so foreign games served
    by the drill keep their owner's blunders); the pure layer re-checks via key plies.
    """
    by_game: dict[int, list[BlunderFlawRow]] = defaultdict(list)
    if not game_ids:
        return by_game
    # One bound expression: the selected value and the filter are the same object.
    score = facepalm_expr(FACEPALM_DRILL_LAMBDA)
    stmt = (
        select(
            GameFlaw.game_id,
            GameFlaw.ply,
            GameFlaw.severity,
            GameFlaw.is_miss,
            score.label("facepalm_score"),
            GameFlaw.maia_played_prob,
            GameFlaw.material_loss,
            GameFlaw.material_missed,
            GameFlaw.maia_best_prob,
            GameFlaw.maia_best_reply_prob,
        )
        .select_from(GameFlaw)
        .join(Game, Game.id == GameFlaw.game_id)
        .where(
            GameFlaw.game_id.in_(game_ids),
            GameFlaw.severity == _SEVERITY_INT["blunder"],
            player_only_gate(GameFlaw.ply, Game.user_color),
            score.isnot(None),
        )
        .order_by(GameFlaw.game_id, GameFlaw.ply)
    )
    for row in (await session.execute(stmt)).all():
        by_game[row[0]].append(BlunderFlawRow(*row[1:]))
    return by_game


# ---------------------------------------------------------------------------
# Served sets (D-10 no-repeats)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ServedSets:
    """What this solver has already been served, per game."""

    served_blunder_plies: dict[int, set[int]]
    judged_ranges: dict[int, list[tuple[int, int]]]


async def served_for_games(
    session: AsyncSession,
    *,
    user_id: int,
    game_ids: Sequence[int],
    cooled_pairs: Sequence[tuple[int, int]] = (),
) -> ServedSets:
    """Blunder plies of every window served and the judged ply ranges of every window served.

    The no-repeat rule is permanent (250 D-17 amends 249 D-10): a blunder counts as served as soon
    as a window carrying it was served, whether or not its ply was ever answered. A window that
    ended on a false alarm before the blunder was reached still burns that blunder, so the
    249 false-alarm exception is gone. The judged range of a window is (first_ply, last judged
    ply): the blunder ply for a blunder window, else the last user move of the window.

    `cooled_pairs` (flaws served as puzzles inside the cross-mode cooldown, D-16) are added to the
    served blunder plies, so the Python judge skips them like a window already served. They never
    enter `judged_ranges`: only blunder plies are cooled, not the surrounding herring runs.
    """
    served: dict[int, set[int]] = defaultdict(set)
    ranges: dict[int, list[tuple[int, int]]] = defaultdict(list)
    if not game_ids:
        return ServedSets(served_blunder_plies=served, judged_ranges=ranges)
    wanted = set(game_ids)
    for cooled_game_id, cooled_ply in cooled_pairs:
        if cooled_game_id in wanted:
            served[cooled_game_id].add(cooled_ply)
    window_stmt = select(
        BlunderCheckWindow.game_id,
        BlunderCheckWindow.first_ply,
        BlunderCheckWindow.blunder_ply,
        BlunderCheckWindow.window_length,
    ).where(BlunderCheckWindow.user_id == user_id, BlunderCheckWindow.game_id.in_(game_ids))
    for game_id, first_ply, blunder_ply, window_length in (
        await session.execute(window_stmt)
    ).all():
        if blunder_ply is not None:
            served[game_id].add(blunder_ply)
        last = (
            blunder_ply
            if blunder_ply is not None
            else first_ply + _PLIES_PER_USER_MOVE * (window_length - 1)
        )
        ranges[game_id].append((first_ply, last))
    return ServedSets(served_blunder_plies=served, judged_ranges=ranges)


# ---------------------------------------------------------------------------
# Repeats of missed blunders (Phase 280)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DueRepeat:
    """A missed blunder whose next chance is due, read from its latest attempt's window."""

    game_id: int
    blunder_ply: int
    is_own: bool
    # The attempt the repeat will be (2 or 3).
    attempt: int
    # Where the blunder sat in the missed attempt's window, so the repeat can start elsewhere.
    missed_position: int | None


def _gap_elapsed(now_utc: datetime.datetime) -> ColumnElement[bool]:
    """The missed attempt ended at least its gap ago (REPEAT_GAP_DAYS, keyed by that attempt).

    The last attempt has no gap entry, so it is never due: the mapping is also the attempt cap.
    """
    return or_(
        *(
            and_(
                BlunderCheckWindow.attempt == attempt,
                BlunderCheckWindow.ended_at <= now_utc - datetime.timedelta(days=days),
            )
            for attempt, days in REPEAT_GAP_DAYS.items()
        )
    )


def _later_attempt_exists(user_id: int) -> ColumnElement[bool]:
    """EXISTS a later attempt at the same blunder that ended, or is waiting in an open session.

    A repeat that was composed but never ended does not use up the chance (its session expired
    or was resized), except while its session is still open: then it must block a second copy,
    for example when the open session is extended.

    "Later" is a higher attempt number, or the same number on a newer row. Bug fix (Phase 280
    review): two windows of one chain can carry the same attempt number. A started repeat stays
    behind unended when its session expires, the blunder is composed again with the same number,
    and a stale tab can still end the first copy. Without the row-id tie-break both copies read
    as the latest attempt and the blunder came back twice.
    """
    later = aliased(BlunderCheckWindow)
    later_session = aliased(BlunderCheckSession)
    return exists().where(
        later.user_id == user_id,
        later.game_id == BlunderCheckWindow.game_id,
        later.blunder_ply == BlunderCheckWindow.blunder_ply,
        or_(
            later.attempt > BlunderCheckWindow.attempt,
            and_(
                later.attempt == BlunderCheckWindow.attempt,
                later.id > BlunderCheckWindow.id,
            ),
        ),
        later_session.id == later.session_id,
        or_(later.outcome.isnot(None), later_session.status == "open"),
    )


def _caught_in_chain(user_id: int) -> ColumnElement[bool]:
    """EXISTS a caught window of the same blunder, at any attempt: a catch ends the chain.

    Bug fix (Phase 280 review): the due test used to look at later attempts only. With two
    copies of one attempt (see `_later_attempt_exists`), a catch on one copy and a late miss on
    the other left the missed copy as the latest row, and a caught blunder was served again.
    """
    caught = aliased(BlunderCheckWindow)
    return exists().where(
        caught.user_id == user_id,
        caught.game_id == BlunderCheckWindow.game_id,
        caught.blunder_ply == BlunderCheckWindow.blunder_ply,
        caught.outcome == int(WindowOutcome.CAUGHT),
    )


def _still_a_facepalm_blunder() -> ColumnElement[bool]:
    """EXISTS the stored blunder, in a fully evaluated game, still scoring at the cut today.

    The stored score of the missed window says the blunder qualified then. A refit of the score
    or a retag can take it below the cut or remove the flaw row. Bug fix (Phase 280 review): such
    a blunder used to be skipped in Python only, so it stayed at the head of the due list for
    good, and a handful of them used up every candidate row of every compose. The game must
    still be fully evaluated, like every game the fresh composer picks.

    A nested loop of two index probes per due window on prod (ix_game_flaws_game_id and the
    games primary key), 57 ms cold for the user with the longest list.
    """
    score = facepalm_expr(FACEPALM_DRILL_LAMBDA)
    return exists().where(
        GameFlaw.game_id == BlunderCheckWindow.game_id,
        GameFlaw.ply == BlunderCheckWindow.blunder_ply,
        GameFlaw.severity == _SEVERITY_INT["blunder"],
        score >= FACEPALM_SCORE_MIN,
        Game.id == GameFlaw.game_id,
        Game.full_evals_completed_at.isnot(None),
    )


async def due_repeats(
    session: AsyncSession,
    *,
    user_id: int,
    now_utc: datetime.datetime,
    limit: int,
    offset: int = 0,
    cooled_pairs: Sequence[tuple[int, int]] = (),
) -> list[DueRepeat]:
    """Missed blunders of this user whose next chance is due, the most wanted first (280 D-01..D-05).

    Due means: the latest attempt was not caught (the blunder was let through, or a repeat ended
    on a false alarm before it), its stored score is at least FACEPALM_SCORE_MIN, its gap has
    passed, the game still exists, no later attempt ended or is pending, no attempt was ever
    caught, and the blunder still qualifies today. A first serve that ended on a false alarm is
    not due: the user never reached that blunder. Windows from before the score snapshot
    (Phase 261) have no stored score and drop out.

    Order: own blunders first, then the higher stored score, then the older miss. `cooled_pairs`
    are flaws attempted as puzzles inside the cross-mode cooldown (D-14); they wait. `offset`
    pages through the list in that order (the composer reads on when a page yields too little).

    Reads the user's windows through ix_blunder_check_windows_user_game; no queue table.
    """
    not_caught = or_(
        BlunderCheckWindow.outcome == int(WindowOutcome.MISSED),
        and_(
            BlunderCheckWindow.attempt > FIRST_ATTEMPT,
            BlunderCheckWindow.outcome == int(WindowOutcome.FALSE_ALARM),
        ),
    )
    conditions: list[ColumnElement[bool]] = [
        BlunderCheckWindow.user_id == user_id,
        BlunderCheckWindow.game_id.isnot(None),
        BlunderCheckWindow.blunder_ply.isnot(None),
        not_caught,
        BlunderCheckWindow.facepalm_score >= FACEPALM_SCORE_MIN,
        _gap_elapsed(now_utc),
        not_(_later_attempt_exists(user_id)),
        not_(_caught_in_chain(user_id)),
        _still_a_facepalm_blunder(),
    ]
    if cooled_pairs:
        conditions.append(
            tuple_(BlunderCheckWindow.game_id, BlunderCheckWindow.blunder_ply).not_in(
                list(cooled_pairs)
            )
        )
    stmt = (
        select(
            BlunderCheckWindow.game_id,
            BlunderCheckWindow.blunder_ply,
            BlunderCheckWindow.is_own,
            BlunderCheckWindow.attempt,
            BlunderCheckWindow.blunder_position,
        )
        .where(*conditions)
        .order_by(
            BlunderCheckWindow.is_own.desc(),
            BlunderCheckWindow.facepalm_score.desc(),
            BlunderCheckWindow.ended_at,
            BlunderCheckWindow.id,
        )
        .limit(limit)
        .offset(offset)
    )
    return [
        DueRepeat(
            game_id=row.game_id,
            blunder_ply=row.blunder_ply,
            is_own=row.is_own,
            attempt=row.attempt + 1,
            missed_position=row.blunder_position,
        )
        for row in (await session.execute(stmt)).all()
    ]


async def first_missed_at(
    session: AsyncSession, *, user_id: int, game_id: int | None, blunder_ply: int
) -> datetime.datetime | None:
    """When this user first let the blunder through (the first serve's end); None when unknown.

    Unknown means the game was deleted since (`game_id` NULL): the attempts can then no longer
    be linked, and the feedback line goes without a date.
    """
    if game_id is None:
        return None
    return (
        await session.execute(
            select(func.min(BlunderCheckWindow.ended_at)).where(
                BlunderCheckWindow.user_id == user_id,
                BlunderCheckWindow.game_id == game_id,
                BlunderCheckWindow.blunder_ply == blunder_ply,
                BlunderCheckWindow.attempt == FIRST_ATTEMPT,
                BlunderCheckWindow.outcome == int(WindowOutcome.MISSED),
            )
        )
    ).scalar_one_or_none()


# ---------------------------------------------------------------------------
# Elo source
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EloSourceRow:
    """One recent rated game of the user: what the rating-band derivation needs."""

    platform: str
    time_control_bucket: str | None
    time_control_str: str | None
    rating: int


async def recent_rated_games(
    session: AsyncSession, *, user_id: int, limit: int
) -> list[EloSourceRow]:
    """The user's most recent rated games against humans (by played_at), user-side rating present.

    250 D-14: the level behind the foreign rating band must not echo a bot's rating, so the rated
    and bot-games predicates come from `apply_game_filters` (never hand-rolled, see
    current_strength_repository for the bot-rating echo this prevents). The platforms are the
    rated-human ones, named explicitly (Phase 278 D-12): FlawChess games are in the default
    population since Phase 278, and an EloSourceRow must carry chess.com or lichess.
    """
    user_rating = case((Game.user_color == "white", Game.white_rating), else_=Game.black_rating)
    stmt = select(
        Game.platform, Game.time_control_bucket, Game.time_control_str, user_rating
    ).where(Game.user_id == user_id, user_rating.isnot(None))
    stmt = apply_game_filters(
        stmt,
        time_control=None,
        platform=ANALYTICS_INCLUDED_PLATFORMS,
        rated=True,
        include_bot_games=False,
        from_date=None,
        to_date=None,
    )
    stmt = stmt.order_by(Game.played_at.desc()).limit(limit)
    return [
        EloSourceRow(
            platform=row[0], time_control_bucket=row[1], time_control_str=row[2], rating=row[3]
        )
        for row in (await session.execute(stmt)).all()
    ]


# ---------------------------------------------------------------------------
# Drill: window lookups, prompts, answers (plan 04)
# ---------------------------------------------------------------------------


async def get_window_for_user(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    for_update: bool = False,
) -> tuple[BlunderCheckSession, BlunderCheckWindow] | None:
    """The caller's session and window at `position`, None for unknown or foreign ids (IDOR guard).

    `for_update` row-locks the window so two concurrent answers to the same window serialize
    (the loser then reads the winner's committed state and gets a 409).
    """
    stmt = (
        select(BlunderCheckSession, BlunderCheckWindow)
        .join(BlunderCheckWindow, BlunderCheckWindow.session_id == BlunderCheckSession.id)
        .where(
            BlunderCheckSession.id == session_id,
            BlunderCheckSession.user_id == user_id,
            BlunderCheckWindow.position == position,
        )
    )
    if for_update:
        stmt = stmt.with_for_update(of=BlunderCheckWindow)
    row = (await session.execute(stmt)).one_or_none()
    if row is None:
        return None
    return row[0], row[1]


async def mark_window_started(
    session: AsyncSession, *, window_id: int, now_utc: datetime.datetime
) -> None:
    """Stamp `started_at` once; a restart keeps the original stamp."""
    await session.execute(
        update(BlunderCheckWindow)
        .where(BlunderCheckWindow.id == window_id, BlunderCheckWindow.started_at.is_(None))
        .values(started_at=now_utc)
        .execution_options(synchronize_session=False)
    )


async def insert_prompt(
    session: AsyncSession,
    *,
    window_id: int,
    move_index: int,
    ply: int,
    prompted_at: datetime.datetime,
) -> None:
    """Pre-insert the unanswered row for a prompt; an existing row keeps its original stamp."""
    await session.execute(
        pg_insert(BlunderCheckAnswer)
        .values(window_id=window_id, move_index=move_index, ply=ply, prompted_at=prompted_at)
        .on_conflict_do_nothing(index_elements=["window_id", "move_index"])
    )


async def answers_for_window(session: AsyncSession, *, window_id: int) -> list[BlunderCheckAnswer]:
    """Every answer row of the window (answered or open), ordered by move_index."""
    stmt = (
        select(BlunderCheckAnswer)
        .where(BlunderCheckAnswer.window_id == window_id)
        .order_by(BlunderCheckAnswer.move_index)
        .execution_options(populate_existing=True)
    )
    return list((await session.execute(stmt)).scalars().all())


async def claim_answer(
    session: AsyncSession,
    *,
    window_id: int,
    move_index: int,
    answer: AnswerKind,
    result: AnswerResult,
    points_awarded: int,
    client_elapsed_ms: int | None,
    server_elapsed_ms: int,
    answered_at: datetime.datetime,
) -> bool:
    """Claim the open prompt row: True when this call answered it, False when already answered.

    `client_elapsed_ms=None` means the server settled the prompt (a stale resume) and the client
    never answered it.

    The `answered_at IS NULL` guard makes a double submit award nothing twice
    (the drill_solves claiming-UPDATE precedent).
    """
    stmt = (
        update(BlunderCheckAnswer)
        .where(
            BlunderCheckAnswer.window_id == window_id,
            BlunderCheckAnswer.move_index == move_index,
            BlunderCheckAnswer.answered_at.is_(None),
        )
        .values(
            answer=int(answer),
            result=int(result),
            points_awarded=points_awarded,
            client_elapsed_ms=client_elapsed_ms,
            server_elapsed_ms=server_elapsed_ms,
            answered_at=answered_at,
        )
        .returning(BlunderCheckAnswer.move_index)
        .execution_options(synchronize_session=False)
    )
    return (await session.execute(stmt)).first() is not None


async def apply_window_result(
    session: AsyncSession,
    *,
    window_id: int,
    points_delta: int,
    outcome: WindowOutcome | None,
    ended_at: datetime.datetime,
) -> None:
    """Add `points_delta` to the window's points in SQL and, when it ended, store the outcome."""
    values: dict[str, Any] = {
        "points_scored": BlunderCheckWindow.points_scored + points_delta,
    }
    if outcome is not None:
        values["outcome"] = int(outcome)
        values["ended_at"] = ended_at
    await session.execute(
        update(BlunderCheckWindow)
        .where(BlunderCheckWindow.id == window_id)
        .values(**values)
        .execution_options(synchronize_session=False)
    )


async def session_points(session: AsyncSession, *, session_id: int) -> int:
    """Sum of every window's points in the session."""
    total = (
        await session.execute(
            select(func.coalesce(func.sum(BlunderCheckWindow.points_scored), 0)).where(
                BlunderCheckWindow.session_id == session_id
            )
        )
    ).scalar_one()
    return int(total)


async def missed_pv_lines_at(
    session: AsyncSession, *, game_id: int | None, ply: int
) -> list[Any] | None:
    """The stored best-move PV blob at a flaw ply, None when the game or blob is gone."""
    if game_id is None:
        return None
    stmt = (
        select(GameFlaw.missed_pv_lines)
        .where(GameFlaw.game_id == game_id, GameFlaw.ply == ply)
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def visible_tactic_slots_at(
    session: AsyncSession, *, game_id: int | None, ply: int
) -> VisibleTacticSlots:
    """The visible tactic tags of the flaw at `ply`, read live (Phase 264 D-03).

    The analysis move strip's gate (`visible_tactic_slots`): confidence floor plus decided-lost
    suppression from the pre-move eval, the `game_positions` row at ply - 1. Nothing for a
    deleted game or a missing flaw row.
    """
    if game_id is None:
        return NO_TACTIC_SLOTS
    before = aliased(GamePosition)
    stmt = (
        select(
            GameFlaw.ply,
            GameFlaw.allowed_tactic_motif,
            GameFlaw.allowed_tactic_confidence,
            GameFlaw.allowed_tactic_depth,
            GameFlaw.missed_tactic_motif,
            GameFlaw.missed_tactic_confidence,
            GameFlaw.missed_tactic_depth,
            before.eval_cp,
            before.eval_mate,
        )
        .outerjoin(
            before,
            and_(
                before.user_id == GameFlaw.user_id,
                before.game_id == GameFlaw.game_id,
                before.ply == GameFlaw.ply - 1,
            ),
        )
        .where(GameFlaw.game_id == game_id, GameFlaw.ply == ply)
        .limit(1)
    )
    row = (await session.execute(stmt)).one_or_none()
    if row is None:
        return NO_TACTIC_SLOTS
    return visible_tactic_slots(row, eval_cp_before=row.eval_cp, eval_mate_before=row.eval_mate)


async def best_move_at(session: AsyncSession, *, game_id: int | None, ply: int) -> str | None:
    """The stored Stockfish best move at a ply, None when the game or the move is gone."""
    if game_id is None:
        return None
    stmt = (
        select(GamePosition.best_move)
        .where(GamePosition.game_id == game_id, GamePosition.ply == ply)
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def earlier_windows_ended(session: AsyncSession, *, session_id: int, position: int) -> bool:
    """True when every window before `position` already has an outcome (window order, T-249-14)."""
    open_earlier = (
        await session.execute(
            select(func.count())
            .select_from(BlunderCheckWindow)
            .where(
                BlunderCheckWindow.session_id == session_id,
                BlunderCheckWindow.position < position,
                BlunderCheckWindow.outcome.is_(None),
            )
        )
    ).scalar_one()
    return open_earlier == 0


async def windows_for_session(
    session: AsyncSession, *, user_id: int, session_id: int
) -> list[BlunderCheckWindow]:
    """The caller's session windows ordered by position; empty for unknown or foreign ids."""
    stmt = (
        select(BlunderCheckWindow)
        .where(BlunderCheckWindow.session_id == session_id, BlunderCheckWindow.user_id == user_id)
        .order_by(BlunderCheckWindow.position)
    )
    return list((await session.execute(stmt)).scalars().all())


async def is_completed(session: AsyncSession, *, user_id: int, session_id: int) -> bool:
    """Whether the caller's session is completed (False for unknown or foreign ids)."""
    stmt = select(BlunderCheckSession.status).where(
        BlunderCheckSession.id == session_id, BlunderCheckSession.user_id == user_id
    )
    return (await session.execute(stmt)).scalar_one_or_none() == "completed"


async def complete_session(
    session: AsyncSession, *, session_id: int, now_utc: datetime.datetime
) -> bool:
    """Mark an open session completed; True only for the call that moved it from open.

    A completed session is left untouched and reports False, so the caller (the streak credit)
    acts exactly once per session however often finish is repeated.
    """
    moved = (
        await session.execute(
            update(BlunderCheckSession)
            .where(BlunderCheckSession.id == session_id, BlunderCheckSession.status == "open")
            .values(status="completed", completed_at=now_utc)
            .returning(BlunderCheckSession.id)
            .execution_options(synchronize_session=False)
        )
    ).scalar_one_or_none()
    return moved is not None


# ---------------------------------------------------------------------------
# Resize of an open session (Phase 251 D-06)
# ---------------------------------------------------------------------------

ResizeOutcome = Literal["none", "expired", "completed", "shortened", "needs_extension"]


async def lock_open_session(session: AsyncSession, *, user_id: int) -> None:
    """Lock the user's open session, if any, until the transaction ends.

    For a transaction that goes on to write `train_settings` and the session: a finish locks the
    session first and the settings row second (its day credit), so everyone must.
    """
    await session.execute(
        select(BlunderCheckSession.id)
        .where(BlunderCheckSession.user_id == user_id, BlunderCheckSession.status == "open")
        .with_for_update()
    )


async def reopen_switched_off_session(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> bool:
    """Open the day's session again that was closed by switching the mode off; False when there is
    none, or when the day already has an open or a completed session.

    Bug fix (SEED-261216-s5b, the twin of Threat Check's `_reopen_switched_off`): size 0 and back
    to N composed a second session on the same day, as often as the user liked, so the Points
    board had no daily limit and a hard window could be thrown away for a fresh session. The day
    keeps its one session with the windows already shown; the caller fits it to the new size like
    any open session (D-06). A session nobody saw anything of is deleted.

    A session closed by its day has `expires_on <= today`, so an 'expired' row still inside its
    window can only come from size 0 (`resize_open_session`).
    """
    taken = aliased(BlunderCheckSession)
    header_id = (
        await session.execute(
            select(BlunderCheckSession.id)
            .where(
                BlunderCheckSession.user_id == user_id,
                BlunderCheckSession.status == "expired",
                BlunderCheckSession.expires_on > today,
                not_(
                    exists().where(
                        taken.user_id == user_id,
                        or_(
                            # Any open one, whatever its day: one open session per user (index).
                            taken.status == "open",
                            and_(taken.status == "completed", taken.expires_on > today),
                        ),
                    )
                ),
            )
            .order_by(BlunderCheckSession.id.desc())
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if header_id is None:
        return False
    remaining = await _count_windows(session, user_id=user_id, session_id=header_id)
    owned = (BlunderCheckSession.id == header_id, BlunderCheckSession.user_id == user_id)
    if remaining == 0:
        await session.execute(
            delete(BlunderCheckSession).where(*owned).execution_options(synchronize_session=False)
        )
        return False
    # Size 0 deleted the never-started windows without touching the count.
    await session.execute(
        update(BlunderCheckSession)
        .where(*owned)
        .values(status="open", window_count=remaining)
        .execution_options(synchronize_session=False)
    )
    return True


async def _delete_unstarted_windows(
    session: AsyncSession, *, user_id: int, session_id: int, from_position: int = 0
) -> None:
    """Delete the session's windows at `from_position` or later that were never shown.

    Only `started_at IS NULL` rows go: a shown window stays stored so its blunder is never
    served again (D-01, A9). The rows were never shown, so no outcome or points exist to lose.
    """
    await session.execute(
        delete(BlunderCheckWindow)
        .where(
            BlunderCheckWindow.session_id == session_id,
            BlunderCheckWindow.user_id == user_id,
            BlunderCheckWindow.position >= from_position,
            BlunderCheckWindow.started_at.is_(None),
        )
        .execution_options(synchronize_session=False)
    )


async def _count_windows(
    session: AsyncSession, *, user_id: int, session_id: int, ended_only: bool = False
) -> int:
    """How many windows the session holds, optionally only the ended ones (outcome set)."""
    stmt = (
        select(func.count())
        .select_from(BlunderCheckWindow)
        .where(
            BlunderCheckWindow.session_id == session_id,
            BlunderCheckWindow.user_id == user_id,
        )
    )
    if ended_only:
        stmt = stmt.where(BlunderCheckWindow.outcome.isnot(None))
    return int((await session.execute(stmt)).scalar_one())


async def resize_open_session(
    session: AsyncSession,
    *,
    user_id: int,
    today: datetime.date,
    new_size: int,
    now_utc: datetime.datetime,
) -> tuple[ResizeOutcome, datetime.date | None]:
    """Apply the D-06 resize rules to the user's open, unexpired session for a new size.

    The session is locked (SELECT ... FOR UPDATE, scoped by `user_id`, never a client-supplied
    session id, T-251-15). With `ended` = windows that have an outcome:

    - `new_size == 0`: the session is marked 'expired' (the mode is not required today, A4) and
      its never-started windows are deleted; points on ended windows stay. -> "expired".
    - `0 < new_size <= ended`: never-started windows are deleted, `window_count` becomes the
      number of rows left (a shown-but-unended window stays, D-01) and the session is completed
      now via `complete_session`. -> "completed" (the caller credits the day).
    - `ended < new_size < window_count`: windows at position >= new_size (all never started,
      windows run in order) are deleted and `window_count` becomes `new_size`. -> "shortened".
    - `new_size > window_count`: nothing is written; the service composes the extra windows and
      appends them. -> "needs_extension".
    - `new_size == window_count`, or no open session: nothing to do. -> "none".

    A completed session is never found here (only `status = 'open'` rows are), so it never
    reopens. No outcome or points value is ever written to an existing window.

    Returns the outcome and the session's day (None without an open session).
    """
    header = (
        await session.execute(
            select(
                BlunderCheckSession.id,
                BlunderCheckSession.window_count,
                BlunderCheckSession.session_date,
            )
            .where(
                BlunderCheckSession.user_id == user_id,
                BlunderCheckSession.status == "open",
                BlunderCheckSession.expires_on > today,
            )
            .with_for_update()
        )
    ).one_or_none()
    if header is None:
        return "none", None
    session_id, window_count = header.id, header.window_count
    if new_size == 0:
        await session.execute(
            update(BlunderCheckSession)
            .where(BlunderCheckSession.id == session_id, BlunderCheckSession.user_id == user_id)
            .values(status="expired")
            .execution_options(synchronize_session=False)
        )
        await _delete_unstarted_windows(session, user_id=user_id, session_id=session_id)
        return "expired", header.session_date
    ended = await _count_windows(session, user_id=user_id, session_id=session_id, ended_only=True)
    if new_size <= ended:
        await _delete_unstarted_windows(session, user_id=user_id, session_id=session_id)
        remaining = await _count_windows(session, user_id=user_id, session_id=session_id)
        await session.execute(
            update(BlunderCheckSession)
            .where(BlunderCheckSession.id == session_id, BlunderCheckSession.user_id == user_id)
            .values(window_count=remaining)
            .execution_options(synchronize_session=False)
        )
        await complete_session(session, session_id=session_id, now_utc=now_utc)
        return "completed", header.session_date
    if new_size < window_count:
        await _delete_unstarted_windows(
            session, user_id=user_id, session_id=session_id, from_position=new_size
        )
        await session.execute(
            update(BlunderCheckSession)
            .where(BlunderCheckSession.id == session_id, BlunderCheckSession.user_id == user_id)
            .values(window_count=new_size)
            .execution_options(synchronize_session=False)
        )
        return "shortened", header.session_date
    if new_size > window_count:
        return "needs_extension", header.session_date
    return "none", header.session_date


async def append_windows(
    session: AsyncSession, *, user_id: int, session_id: int, windows: Sequence[NewWindow]
) -> None:
    """Insert extra composed windows into the user's session and raise `window_count` to match.

    The windows come from `compose_windows(start_position=<current window_count>)`, so their
    positions continue after the existing ones. `window_count` is set to the number of rows the
    session now holds, so a short extension (thin supply) leaves a consistent header. Scoped by
    `user_id`: another user's session id updates nothing.
    """
    if not windows:
        return
    for window in windows:
        session.add(_window_row(session_id=session_id, user_id=user_id, window=window))
    await session.flush()
    total = await _count_windows(session, user_id=user_id, session_id=session_id)
    await session.execute(
        update(BlunderCheckSession)
        .where(BlunderCheckSession.id == session_id, BlunderCheckSession.user_id == user_id)
        .values(window_count=total)
        .execution_options(synchronize_session=False)
    )


# ---------------------------------------------------------------------------
# Better move and solution (plan 05)
# ---------------------------------------------------------------------------


async def claim_better_move(
    session: AsyncSession,
    *,
    window_id: int,
    played_uci: str,
    tier: DrillMoveQuality,
    points: int,
    now_utc: datetime.datetime,
) -> bool:
    """Claim the one better move of a caught or missed window: True when this call stored it.

    The `outcome IN (CAUGHT, MISSED) AND better_move_tier IS NULL` guard makes a double submit
    (or a submit on a cleared/false-alarm window) award nothing (T-249-15). Points are added
    in SQL, never from a client value.
    """
    stmt = (
        update(BlunderCheckWindow)
        .where(
            BlunderCheckWindow.id == window_id,
            BlunderCheckWindow.outcome.in_([int(outcome) for outcome in BETTER_MOVE_OUTCOMES]),
            BlunderCheckWindow.better_move_tier.is_(None),
        )
        .values(
            better_move_uci=played_uci,
            better_move_tier=int(tier),
            better_move_at=now_utc,
            points_scored=BlunderCheckWindow.points_scored + points,
        )
        .returning(BlunderCheckWindow.id)
        .execution_options(synchronize_session=False)
    )
    return (await session.execute(stmt)).first() is not None


@dataclass(frozen=True)
class GameInfoRow:
    """Neutral facts about a game: nothing that identifies its owner (D-09)."""

    time_control_str: str | None
    time_control_bucket: str | None
    played_at: datetime.datetime | None
    mover_rating: int | None


def utc_date_only(played_at: datetime.datetime | None) -> datetime.datetime | None:
    """The UTC date at midnight, for a stranger's game (Phase 263 D-21): an exact start time next to
    the rating and time control narrows a public lichess dump to about one game, so to its owner."""
    if played_at is None:
        return None
    return played_at.astimezone(datetime.timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


async def game_info_for(session: AsyncSession, *, game_id: int) -> GameInfoRow | None:
    """Time control, date and the owner side's rating of a game, None when it no longer exists."""
    owner_rating = case((Game.user_color == "white", Game.white_rating), else_=Game.black_rating)
    row = (
        await session.execute(
            select(Game.time_control_str, Game.time_control_bucket, Game.played_at, owner_rating)
            .where(Game.id == game_id)
            .limit(1)
        )
    ).one_or_none()
    if row is None:
        return None
    return GameInfoRow(
        time_control_str=row[0],
        time_control_bucket=row[1],
        played_at=row[2],
        mover_rating=row[3],
    )
