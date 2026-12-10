"""Stats repository: DB queries for rating history and global game stats."""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    Select,
    MetaData,
    SmallInteger,
    String,
    Subquery,
    Table,
    Text,
    and_,
    case,
    cast,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.engine import Row
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.orm import InstrumentedAttribute, aliased
from sqlalchemy.sql.selectable import LateralFromClause
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game import Game
from app.models.game_position import MAX_EXPLORER_PLY, GamePosition, eval_row_on
from app.repositories.query_utils import apply_game_filters

# Trim |eval_cp| >= 2000 (>= ±20 pawns) from eval mean. Decisive positions
# are statistically uninformative for "typical opening character".
EVAL_OUTLIER_TRIM_CP: int = 2000


@dataclass(slots=True)
class OpeningPhaseEntryMetrics:
    """Accumulated phase-entry metrics per opening (full_hash key) for
    middlegame entry (phase=1).

    Per-phase partition invariant: for every opening with at least one
    phase-entry row, ``eval_n_mg + mate_n_mg + null_eval_n_mg + outlier_n_mg``
    equals the phase-entry-row count. The four buckets are mutually exclusive at
    the phase-entry row:

    - ``eval_n_mg``      — eval_cp NOT NULL AND eval_mate IS NULL AND |eval_cp| < 2000 (continuous, in-domain)
    - ``mate_n_mg``      — eval_mate IS NOT NULL (forced-mate; excluded from mean)
    - ``null_eval_n_mg`` — eval_cp IS NULL AND eval_mate IS NULL (no score available)
    - ``outlier_n_mg``   — eval_cp NOT NULL AND eval_mate IS NULL AND |eval_cp| >= 2000 (outlier trim)

    Note: trimmed rows are NOT counted as null_eval; they are explicitly
    classified as outlier_n_mg so the partition invariant remains testable.
    """

    # MG-entry pillar
    eval_sum_mg: float  # signed user-perspective sum, in centipawns
    eval_sumsq_mg: float  # sum of squared signed eval_cp values
    eval_n_mg: int  # phase=1 rows with continuous in-domain eval
    mate_n_mg: int  # phase=1 rows with eval_mate IS NOT NULL
    null_eval_n_mg: int  # phase=1 rows with both eval_cp and eval_mate NULL
    outlier_n_mg: int  # phase=1 rows with |eval_cp| >= 2000


# Standalone MetaData (not Base.metadata) keeps the view invisible to Alembic autogenerate.
_openings_dedup = Table(
    "openings_dedup",
    MetaData(),
    Column("id"),
    Column("eco", String(10)),
    Column("name", String(200)),
    Column("pgn", Text),
    Column("ply_count", SmallInteger),
    Column("fen", String(100)),
    Column("full_hash", BigInteger),
    Column("white_hash", BigInteger),
    Column("black_hash", BigInteger),
)


async def query_rating_history(
    session: AsyncSession,
    user_id: int,
    platform: str,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    *,
    include_bot_games: bool = False,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
) -> list[Row[Any]]:
    """Return one rating data point per (date, time_control_bucket) for a given platform.

    Each row is a (date, rating, time_control_bucket, game_count) tuple where date
    is a Python date object (UTC-normalized from the timestamptz column) and
    game_count is the number of games played that day in that time control
    (drives the chart's daily volume bars).

    Uses DISTINCT ON to keep only the last game's rating per day per time control,
    avoiding redundant per-game rows when multiple games are played on the same day.
    The window count is evaluated before DISTINCT ON, so it sees every game of the day.
    """
    user_rating_expr = case(
        (Game.user_color == "white", Game.white_rating),
        else_=Game.black_rating,
    ).label("user_rating")

    date_col = cast(func.timezone("UTC", Game.played_at), Date).label("date")
    game_count_expr = (
        func.count().over(partition_by=[date_col, Game.time_control_bucket]).label("game_count")
    )

    stmt = (
        select(date_col, user_rating_expr, Game.time_control_bucket, game_count_expr)
        .distinct(date_col, Game.time_control_bucket)
        .where(
            Game.user_id == user_id,
            user_rating_expr.is_not(None),
            Game.played_at.is_not(None),
        )
        # DISTINCT ON requires ORDER BY to start with the same columns;
        # played_at DESC picks the last game of each day per time control.
        .order_by(date_col, Game.time_control_bucket, Game.played_at.desc())
    )

    # Use shared filter helper per CLAUDE.md "Shared Query Filters".
    # platform is wrapped in a single-element list because apply_game_filters
    # expects Sequence[str] | None for the platform arg.
    stmt = apply_game_filters(
        stmt,
        time_control=None,
        platform=[platform],
        rated=None,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
    )

    result = await session.execute(stmt)
    return list(result.fetchall())


async def query_results_by_time_control(
    session: AsyncSession,
    user_id: int,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    platform: str | None = None,
    *,
    include_bot_games: bool = False,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
) -> list[Row[Any]]:
    """Return (time_control_bucket, total, wins, draws, losses) via SQL aggregation.

    Excludes games where time_control_bucket is NULL.
    Optionally filtered by platform, from_date/to_date, bot games and opponent gap.
    """
    win_cond = or_(
        and_(Game.result == "1-0", Game.user_color == "white"),
        and_(Game.result == "0-1", Game.user_color == "black"),
    )
    draw_cond = Game.result == "1/2-1/2"
    loss_cond = or_(
        and_(Game.result == "0-1", Game.user_color == "white"),
        and_(Game.result == "1-0", Game.user_color == "black"),
    )

    stmt = (
        select(
            Game.time_control_bucket,
            func.count().label("total"),
            func.count().filter(win_cond).label("wins"),
            func.count().filter(draw_cond).label("draws"),
            func.count().filter(loss_cond).label("losses"),
        )
        .where(
            Game.user_id == user_id,
            Game.time_control_bucket.is_not(None),
        )
        .group_by(Game.time_control_bucket)
    )

    # Use shared filter helper per CLAUDE.md "Shared Query Filters".
    stmt = apply_game_filters(
        stmt,
        time_control=None,
        platform=[platform] if platform is not None else None,
        rated=None,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        color=color,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
    )

    result = await session.execute(stmt)
    return list(result.fetchall())


async def query_results_by_color(
    session: AsyncSession,
    user_id: int,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    platform: str | None = None,
    *,
    include_bot_games: bool = False,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
) -> list[Row[Any]]:
    """Return (user_color, total, wins, draws, losses) via SQL aggregation.

    Excludes games where user_color is NULL.
    Optionally filtered by platform, from_date/to_date, bot games and opponent gap.
    """
    win_cond = or_(
        and_(Game.result == "1-0", Game.user_color == "white"),
        and_(Game.result == "0-1", Game.user_color == "black"),
    )
    draw_cond = Game.result == "1/2-1/2"
    loss_cond = or_(
        and_(Game.result == "0-1", Game.user_color == "white"),
        and_(Game.result == "1-0", Game.user_color == "black"),
    )

    stmt = (
        select(
            Game.user_color,
            func.count().label("total"),
            func.count().filter(win_cond).label("wins"),
            func.count().filter(draw_cond).label("draws"),
            func.count().filter(loss_cond).label("losses"),
        )
        .where(
            Game.user_id == user_id,
            Game.user_color.is_not(None),
        )
        .group_by(Game.user_color)
    )

    # Use shared filter helper per CLAUDE.md "Shared Query Filters".
    stmt = apply_game_filters(
        stmt,
        time_control=None,
        platform=[platform] if platform is not None else None,
        rated=None,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        color=color,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
    )

    result = await session.execute(stmt)
    return list(result.fetchall())


async def query_nth_recent_played_at(
    session: AsyncSession,
    user_id: int,
    color: Literal["white", "black"],
    n: int,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
) -> datetime.datetime | None:
    """Return played_at of the user's Nth most recent game as ``color``, or None.

    None means the user has fewer than ``n`` games of that colour under the active
    filters (the current-repertoire cutoff then does not exist, D-01). Filters go
    through apply_game_filters, the only filter implementation (D-02). Served by
    ix_games_user_played_at (user_id, played_at DESC).
    """
    stmt = select(Game.played_at).where(
        Game.user_id == user_id,
        Game.played_at.is_not(None),
    )
    stmt = apply_game_filters(
        stmt,
        time_control,
        platform,
        rated,
        include_bot_games,
        from_date,
        to_date,
        color=color,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
    )
    stmt = stmt.order_by(Game.played_at.desc()).offset(n - 1).limit(1)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def query_top_openings_sql_wdl(
    session: AsyncSession,
    user_id: int,
    color: Literal["white", "black"],
    min_games: int,
    limit: int,
    min_ply: int,
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    time_control: Sequence[str] | None = None,
    platform: Sequence[str] | None = None,
    rated: bool | None = None,
    include_bot_games: bool = False,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
) -> list[Row[Any]]:
    """Return top openings with SQL-side WDL aggregation, ranked by position count.

    Counts distinct games passing through each named opening's position
    (`game_positions.full_hash`), not games tagged with that opening name. This
    matches the count displayed in the UI (which is also position-based — see
    `query_position_wdl_batch` below) so ranking and display agree. Aggregating
    by deepest name tag instead would look right only because the parity filter
    coincidentally hides most deep sub-variation rows.

    Returns (eco, name, display_name, pgn, fen, full_hash, total, wins, draws, losses,
    ply_count) tuples (ply_count is the LAST column; prefer named access). `display_name` equals `name` when the opening's defining ply parity
    matches `color`, else `f"vs. {name}"`. WDL is COUNT(DISTINCT game_id) FILTER
    per condition — game-level columns are stable across a game's
    `game_positions` rows so DISTINCT collapses correctly.
    """
    # Materialize the user's qualifying games FIRST, then
    # join positions against that CTE. The MATERIALIZED optimizer fence forces a
    # hash join over the user's ~30-55k games instead of the planner's nested loop
    # of ~187k random games_pkey probes (80% of the old plan's buffers). Raising
    # the full_hash statistics target alone did NOT flip the plan in prod: the
    # join goes through openings_dedup's DISTINCT ON subquery, which blocks MCV
    # propagation, so the planner kept underestimating the join cardinality. All
    # standard game filters move INTO the CTE so the fence sees the final games set.
    user_games_select = select(
        Game.id.label("id"),
        Game.result.label("result"),
        Game.user_color.label("user_color"),
    ).where(
        Game.user_id == user_id,
        Game.user_color == color,
    )
    user_games_select = apply_game_filters(
        user_games_select,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
    )
    user_games = user_games_select.cte("user_games").prefix_with("MATERIALIZED")

    win_cond = or_(
        and_(user_games.c.result == "1-0", user_games.c.user_color == "white"),
        and_(user_games.c.result == "0-1", user_games.c.user_color == "black"),
    )
    draw_cond = user_games.c.result == "1/2-1/2"
    loss_cond = or_(
        and_(user_games.c.result == "0-1", user_games.c.user_color == "white"),
        and_(user_games.c.result == "1-0", user_games.c.user_color == "black"),
    )

    # Off-color rows are surfaced with a `vs. ` prefix so labels read naturally
    # without dropping coverage. White openings end on odd ply (white's last
    # move), black on even ply.
    user_parity = 1 if color == "white" else 0
    display_name_col = case(
        (
            _openings_dedup.c.ply_count % 2 != user_parity,
            literal("vs. ") + _openings_dedup.c.name,
        ),
        else_=_openings_dedup.c.name,
    ).label("display_name")

    distinct_game_count = func.count(func.distinct(user_games.c.id))

    stmt = (
        select(
            _openings_dedup.c.eco,
            _openings_dedup.c.name,
            display_name_col,
            _openings_dedup.c.pgn,
            _openings_dedup.c.fen,
            _openings_dedup.c.full_hash,
            distinct_game_count.label("total"),
            distinct_game_count.filter(win_cond).label("wins"),
            distinct_game_count.filter(draw_cond).label("draws"),
            distinct_game_count.filter(loss_cond).label("losses"),
            # Opening depth, used by the most-played pipeline to keep the deeper line
            # when two rows share an identical game set (D-06). Already in the GROUP BY.
            _openings_dedup.c.ply_count.label("ply_count"),
        )
        .select_from(_openings_dedup)
        .join(
            GamePosition,
            and_(
                GamePosition.full_hash == _openings_dedup.c.full_hash,
                # Match the (user_id, full_hash) partial index — keeps the JOIN cheap.
                # ply <= MAX_EXPLORER_PLY ensures the partial hash index is used.
                GamePosition.user_id == user_id,
                GamePosition.ply <= MAX_EXPLORER_PLY,
            ),
        )
        .join(user_games, user_games.c.id == GamePosition.game_id)
        .where(_openings_dedup.c.ply_count >= min_ply)
        .group_by(
            _openings_dedup.c.eco,
            _openings_dedup.c.name,
            _openings_dedup.c.ply_count,
            _openings_dedup.c.pgn,
            _openings_dedup.c.fen,
            _openings_dedup.c.full_hash,
        )
        .having(distinct_game_count >= min_games)
        .order_by(distinct_game_count.desc())
        .limit(limit)
    )

    result = await session.execute(stmt)
    return list(result.fetchall())


class PositionWDL:
    """Position-based WDL stats for a single hash."""

    __slots__ = ("total", "wins", "draws", "losses", "last_played_at", "game_id_sum")

    def __init__(
        self,
        total: int,
        wins: int,
        draws: int,
        losses: int,
        last_played_at: datetime.datetime | None = None,
        game_id_sum: int = 0,
    ):
        self.total = total
        self.wins = wins
        self.draws = draws
        self.losses = losses
        # MAX(games.played_at) for the games contributing to this (full_hash)
        # bucket; surfaces the repertoire card's relative "last played" date and
        # the score popover's "Last played" line. None when no contributing game has a
        # populated played_at (rare; column is nullable on Game).
        self.last_played_at = last_played_at
        # SUM(DISTINCT games.id) over the contributing games: with total it fingerprints
        # the game set. Positions along one line are nested (every game through the
        # deeper position also passes the shallower one), so equal total plus equal id
        # sum is effectively exact for "identical game set" (D-06 dedupe).
        self.game_id_sum = game_id_sum


async def query_position_wdl_batch(
    session: AsyncSession,
    user_id: int,
    hashes: list[int],
    color: Literal["white", "black"] | None = None,
    time_control: Sequence[str] | None = None,
    platform: Sequence[str] | None = None,
    rated: bool | None = None,
    include_bot_games: bool = False,
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
) -> dict[int, PositionWDL]:
    """Return {full_hash: PositionWDL} for games passing through each position.

    Flat single-SELECT aggregation: COUNT(DISTINCT game_id) FILTER (...) handles
    transposition dedup (a game's same hash at multiple plies counts once) at
    aggregate level, so no dedup subquery is needed. Mirrors PR #90's
    query_opening_transitions shape, which proved consistently more
    plan-stable on PG 18 than wrapping a DISTINCT subquery.

    WDL conditions match query_top_openings_sql_wdl. ``total`` is computed
    in Python as ``wins + draws + losses`` (every game has exactly one result,
    so this equals COUNT(DISTINCT game_id) without a fourth aggregate).
    """
    if not hashes:
        return {}

    win_cond = or_(
        and_(Game.result == "1-0", Game.user_color == "white"),
        and_(Game.result == "0-1", Game.user_color == "black"),
    )
    draw_cond = Game.result == "1/2-1/2"
    loss_cond = or_(
        and_(Game.result == "0-1", Game.user_color == "white"),
        and_(Game.result == "1-0", Game.user_color == "black"),
    )

    distinct_game_count = func.count(func.distinct(Game.id))

    stmt = (
        select(
            GamePosition.full_hash,
            distinct_game_count.filter(win_cond).label("wins"),
            distinct_game_count.filter(draw_cond).label("draws"),
            distinct_game_count.filter(loss_cond).label("losses"),
            func.max(Game.played_at).label("last_played_at"),
            func.sum(func.distinct(Game.id)).label("game_id_sum"),
        )
        .join(Game, GamePosition.game_id == Game.id)
        .where(
            GamePosition.user_id == user_id,
            GamePosition.full_hash.in_(hashes),
            # ply <= MAX_EXPLORER_PLY: ensures the partial hash index is used.
            # The explorer is capped at this depth so hashes past this boundary never appear.
            GamePosition.ply <= MAX_EXPLORER_PLY,
        )
        .group_by(GamePosition.full_hash)
    )

    if color is not None:
        stmt = stmt.where(Game.user_color == color)

    stmt = apply_game_filters(
        stmt,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
    )

    result = await session.execute(stmt)
    return {
        row.full_hash: PositionWDL(
            total=row.wins + row.draws + row.losses,
            wins=row.wins,
            draws=row.draws,
            losses=row.losses,
            last_played_at=row.last_played_at,
            game_id_sum=int(row.game_id_sum),
        )
        for row in result.fetchall()
    }


def middlegame_entry_subquery(game_ids: Select[Any], name: str = "phase_entry") -> Subquery:
    """The per-game middlegame-entry eval: columns game_id, eval_cp, eval_mate.

    The batch definition of the middlegame entry (first phase=1 row by ply per game) used
    by the opening avg-eval pillar. ``middlegame_entry_lateral`` is its per-game LATERAL
    twin used by the score-over-time expected series; keep the two in step (parity test
    in tests/test_openings_time_series.py). eval_cp / eval_mate are the eval of the
    middlegame-entry POSITION, white-perspective (callers sign-flip by user colour). It is
    stored on the row before the entry row (post-move convention, ``eval_row_on``), read by
    a LEFT JOIN, so a game whose entry is at ply 0 or has no stored eval keeps its row with
    NULL evals.

    Phase 281 (DATA-GAPS #29): this read the entry row's own eval before, the eval AFTER
    the entry move, so the pillar judged the user one move after the middlegame began.

    ``game_ids`` is a one-column Select of game ids to restrict the scan to. Do NOT
    add a user_id predicate to the entry scan: measured slower (1.15 to 1.3 s on the
    heaviest dev user).
    """
    entry = (
        select(
            GamePosition.user_id.label("user_id"),
            GamePosition.game_id.label("game_id"),
            GamePosition.ply.label("entry_ply"),
        )
        .where(
            GamePosition.phase == 1,
            GamePosition.game_id.in_(game_ids),
        )
        .distinct(GamePosition.game_id)
        .order_by(GamePosition.game_id, GamePosition.ply)
    ).subquery(f"{name}_row")
    entry_ev = aliased(GamePosition, name=f"{name}_ev")
    return (
        select(
            entry.c.game_id,
            entry_ev.eval_cp.label("eval_cp"),
            entry_ev.eval_mate.label("eval_mate"),
        )
        .select_from(entry)
        .outerjoin(
            entry_ev, eval_row_on(entry_ev, entry.c.user_id, entry.c.game_id, entry.c.entry_ply)
        )
    ).subquery(name)


def middlegame_entry_lateral(
    user_id: int, game_id: ColumnElement[int] | InstrumentedAttribute[int], name: str = "mg_entry"
) -> LateralFromClause:
    """LATERAL form of the middlegame-entry row: columns eval_cp, eval_mate for ONE game.

    Same entry and eval as ``middlegame_entry_subquery`` (first phase=1 row by ply, the
    eval of that position read from the row before it, white-perspective; callers
    sign-flip by user colour and give mate precedence over cp). The two selections are kept in step by
    tests/test_openings_time_series.py::TestMiddlegameEntryParity. This one exists
    because the subquery has to read and sort every phase=1 row of the matched games
    (+1.3 to +1.8 s for the heaviest dev user), whereas this does a first-row lookup per
    game over the (user_id, game_id, ply) primary key. Join it with ``LEFT JOIN ... ON
    true`` so a game without a phase=1 row keeps a row with NULL evals.

    The user_id predicate is what lets the primary key serve the lookup; every position
    of a game carries the game owner's user_id, so it never changes the picked row. The
    eval row is a second primary-key lookup (LEFT JOIN, so a ply-0 entry gives NULLs).
    """
    entry_ev = aliased(GamePosition, name=f"{name}_ev")
    return (
        select(entry_ev.eval_cp.label("eval_cp"), entry_ev.eval_mate.label("eval_mate"))
        .select_from(GamePosition)
        .outerjoin(entry_ev, eval_row_on(entry_ev, user_id, GamePosition.game_id, GamePosition.ply))
        .where(
            GamePosition.user_id == user_id,
            GamePosition.game_id == game_id,
            GamePosition.phase == 1,
        )
        .order_by(GamePosition.ply)
        .limit(1)
        .lateral(name)
    )


async def query_opening_phase_entry_metrics_batch(
    session: AsyncSession,
    user_id: int,
    hashes: list[int],
    color: Literal["white", "black"] | None = None,
    time_control: Sequence[str] | None = None,
    platform: Sequence[str] | None = None,
    rated: bool | None = None,
    include_bot_games: bool = False,
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    hash_column: Literal["full", "white", "black"] = "full",
) -> dict[int, OpeningPhaseEntryMetrics]:
    """Return {hash: OpeningPhaseEntryMetrics} for games passing through each position.

    Aggregates middlegame-entry (phase=1) eval metrics in a single SQL pass. The
    phase-entry row per game is identified via DISTINCT ON
    ``(game_id, phase ORDER BY ply)`` filtered to phase=1.

    Outlier trim: |eval_cp| >= EVAL_OUTLIER_TRIM_CP rows are excluded from the eval mean
    and counted separately as outlier_n_mg. Mate rows (eval_mate IS NOT NULL) are
    excluded and counted as mate_n_mg. This preserves the per-phase partition invariant:
    eval_n_mg + mate_n_mg + null_eval_n_mg + outlier_n_mg == phase_entry_row_count.

    Sign convention: eval_cp is signed at SQL level via ``case(user_color='white', 1, else=-1) * eval_cp``
    matching the endgame_service._classify_endgame_bucket convention.

    Performance note: the dedup set is a CTE referenced twice (Postgres materializes it);
    phase_entry is restricted via IN over that CTE, then JOINed back. Run EXPLAIN ANALYZE
    on heavy users pre-merge.

    Uses apply_game_filters() from query_utils — same filter set as query_position_wdl_batch
    (CLAUDE.md "Shared Query Filters"). AsyncSession is not safe for concurrent use — callers
    must await this sequentially, not concurrently.
    """
    if not hashes:
        return {}

    # Resolve the hash column. Bookmark callers may filter by white_hash or
    # black_hash (match_side="mine"/"opponent"); most-played callers use full_hash.
    hash_col_map = {
        "full": GamePosition.full_hash,
        "white": GamePosition.white_hash,
        "black": GamePosition.black_hash,
    }
    hash_col = hash_col_map[hash_column]

    # Step 1: Dedup (hash, game_id) for the opening filter, materialized as a CTE so
    # Postgres only evaluates the user_id+hash scan once even though we reference it
    # from the phase_entry derivation below. DO NOT replace with .subquery() — when
    # referenced twice, a plain subquery is rendered as two independent inline derived
    # tables and PG does not CSE them, doubling the heavy DISTINCT-ON scan. PG 12+'s
    # CTE-inlining rules auto-materialize CTEs with >1 reference, which is exactly
    # what we want here. Measured on prod (25-hash batch, PR #93 verification):
    #   user 45 (39k games):  CTE 1298ms  vs  subquery 1527ms  (+18%, ~2x buffers)
    #   user 13 (22k games):  CTE  963ms  vs  subquery 1166ms  (+21%)
    #   user 43 ( 229 games): CTE   28ms  vs  subquery   41ms  (+45%, high variance)
    dedup_select = (
        select(
            hash_col.label("position_hash"),
            Game.id.label("game_id"),
            Game.user_color.label("user_color"),
        )
        .join(Game, GamePosition.game_id == Game.id)
        .where(
            GamePosition.user_id == user_id,
            hash_col.in_(hashes),
            # ply <= MAX_EXPLORER_PLY: ensures the partial hash index is used.
            GamePosition.ply <= MAX_EXPLORER_PLY,
        )
        .distinct(hash_col, Game.id)
    )
    if color is not None:
        dedup_select = dedup_select.where(Game.user_color == color)
    dedup_select = apply_game_filters(
        dedup_select,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
    )
    dedup_subq = dedup_select.cte("dedup")

    # Step 2: Per-game phase-entry ROW (not just ply) via DISTINCT ON.
    # Inlines eval_cp / eval_mate into the phase_entry subquery so the heavy
    # gp_entry JOIN is eliminated entirely (was a Bitmap Heap Scan over
    # (game_id, ply) without a composite index — ~100k row scans for a heavy user).
    # Restricted to dedup's game_id set so the scan is ~10x smaller than the full
    # user partition.
    phase_entry_subq = middlegame_entry_subquery(select(dedup_subq.c.game_id))

    # Sign expression mirrors endgame_service._classify_endgame_bucket convention.
    sign_expr = case((dedup_subq.c.user_color == "white", 1), else_=-1)
    user_eval_expr = sign_expr * phase_entry_subq.c.eval_cp  # signed cp; NULL when eval_cp NULL

    # Eval-state predicates. Trim threshold = EVAL_OUTLIER_TRIM_CP.
    has_continuous_in_domain_eval = and_(
        phase_entry_subq.c.eval_cp.isnot(None),
        phase_entry_subq.c.eval_mate.is_(None),
        func.abs(phase_entry_subq.c.eval_cp) < EVAL_OUTLIER_TRIM_CP,
    )
    has_mate = phase_entry_subq.c.eval_mate.isnot(None)
    has_null_eval = and_(
        phase_entry_subq.c.eval_cp.is_(None),
        phase_entry_subq.c.eval_mate.is_(None),
    )
    has_outlier_eval = and_(
        phase_entry_subq.c.eval_cp.isnot(None),
        phase_entry_subq.c.eval_mate.is_(None),
        func.abs(phase_entry_subq.c.eval_cp) >= EVAL_OUTLIER_TRIM_CP,
    )

    agg_select = (
        select(
            dedup_subq.c.position_hash,
            # --- MG-entry aggregations (phase=1, filtered upstream) ---
            func.coalesce(
                func.sum(user_eval_expr).filter(has_continuous_in_domain_eval),
                0.0,
            ).label("eval_sum_mg"),
            func.coalesce(
                func.sum(user_eval_expr * user_eval_expr).filter(has_continuous_in_domain_eval),
                0.0,
            ).label("eval_sumsq_mg"),
            func.count().filter(has_continuous_in_domain_eval).label("eval_n_mg"),
            func.count().filter(has_mate).label("mate_n_mg"),
            func.count().filter(has_null_eval).label("null_eval_n_mg"),
            func.count().filter(has_outlier_eval).label("outlier_n_mg"),
        )
        .select_from(dedup_subq)
        .join(phase_entry_subq, phase_entry_subq.c.game_id == dedup_subq.c.game_id)
        .group_by(dedup_subq.c.position_hash)
    )

    result = await session.execute(agg_select)
    return {
        row[0]: OpeningPhaseEntryMetrics(
            eval_sum_mg=float(row[1]),
            eval_sumsq_mg=float(row[2]),
            eval_n_mg=int(row[3]),
            mate_n_mg=int(row[4]),
            null_eval_n_mg=int(row[5]),
            outlier_n_mg=int(row[6]),
        )
        for row in result.fetchall()
    }
