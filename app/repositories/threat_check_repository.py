"""Database access of the Threat Check drill (Phase 273).

Preparation reads anchor candidates and game stretches and writes prepared windows; serving reads
sessions, windows and keys and writes answers. Every user-facing read is scoped by the
authenticated user's id (IDOR guard). Usernames, emails and owner ids of foreign games never leave
this module.
"""

from __future__ import annotations

import datetime
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

from sqlalchemy import (
    and_,
    case,
    delete,
    exists,
    func,
    literal,
    not_,
    or_,
    select,
    tablesample,
    text,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.drill_solve import DrillMoveQuality
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.threat_check import (
    QuestionVerdict,
    ThreatCheckAnchorRejection,
    ThreatCheckAnswer,
    ThreatCheckQuestion,
    ThreatCheckReport,
    ThreatCheckSession,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
)
from app.models.user import User
from app.repositories.game_flaws_repository import _SEVERITY_INT  # noqa: PLC2701
from app.repositories.query_utils import ANALYTICS_INCLUDED_PLATFORMS, player_only_gate
from app.services.threat_check_rules import (
    BETTER_MOVE_POINTS,
    MIN_QUESTION_PLY,
    NO_THREAT_POINTS,
    THREAT_POINTS,
    THREAT_REGRADE_FROM_VERSION,
    THREAT_RULES_VERSION,
    UNCLEAR_POINTS,
)

ReportReason = Literal["not_a_threat", "threat_missed", "answer_should_count"]
SessionStatus = Literal["prepared", "open", "completed", "expired"]

_BLUNDER = _SEVERITY_INT["blunder"]


# ---------------------------------------------------------------------------
# Preparation: candidates and game stretches
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AnchorRow:
    game_id: int
    ply: int
    material_loss: float
    refutation_pv: str | None
    # Stockfish's best move at the blunder's ply, None when it is not stored (D-33).
    best_move: str | None


@dataclass(frozen=True, slots=True)
class GameRow:
    """What a window needs of one game: the PGN, the responding side and the Elo inputs."""

    game_id: int
    owner_id: int
    pgn: str
    user_color: str
    platform: str
    time_control_bucket: str | None
    time_control_str: str | None
    owner_rating: int | None


@dataclass(frozen=True, slots=True)
class PositionRow:
    ply: int
    eval_cp: int | None
    eval_mate: int | None


def _not_rejected() -> Any:
    """No rejection stands for the blunder: none by verdict (permanent), and none by the question
    exclusions of the CURRENT rules version (Phase 285: one of another version no longer counts,
    so a round that moves the Maia cut gets the anchor back)."""
    return not_(
        exists().where(
            ThreatCheckAnchorRejection.game_id == GameFlaw.game_id,
            ThreatCheckAnchorRejection.ply == GameFlaw.ply,
            or_(
                ThreatCheckAnchorRejection.rules_version.is_(None),
                ThreatCheckAnchorRejection.rules_version == THREAT_RULES_VERSION,
            ),
        )
    )


def _for_audience(own_for: int | None) -> Any:
    """Windows prepared for this trainer, or the pool's (None)."""
    if own_for is None:
        return ThreatCheckWindow.prepared_for_user_id.is_(None)
    return ThreatCheckWindow.prepared_for_user_id == own_for


def _window_last_ply() -> Any:
    """The ply of a stored window's last move: its anchor, or the last question of a row of the
    retired threat-free kind (which has no anchor)."""
    moves = func.array_length(func.string_to_array(ThreatCheckWindow.move_ucis, " "), 1)
    return ThreatCheckWindow.first_ply + moves - 1


def _anchor_select(*, own_for: int | None) -> Any:
    """Owner-side blunders with facepalm inputs scored (D-27: material_loss is the ordering input),
    past the floor, with a stored best move (D-33), never rejected, and not inside a window stored
    for the same audience (this trainer, or the pool).

    Review fix (2026-12-20): only the anchor of a stored window was excluded. Since the lead
    questions run past earlier blunders, a blunder inside a stored window is one of its questions,
    and a window of its own would ask the same positions again (`window_spans` has the other
    half). Windows of older rules count too: a trainer who played one has seen those positions.
    """
    refutation = (
        select(GamePosition.pv)
        .where(
            GamePosition.user_id == GameFlaw.user_id,
            GamePosition.game_id == GameFlaw.game_id,
            GamePosition.ply == GameFlaw.ply + 1,
        )
        .scalar_subquery()
    )
    best_move = (
        select(GamePosition.best_move)
        .where(
            GamePosition.user_id == GameFlaw.user_id,
            GamePosition.game_id == GameFlaw.game_id,
            GamePosition.ply == GameFlaw.ply,
        )
        .scalar_subquery()
    )
    covered = exists().where(
        ThreatCheckWindow.game_id == GameFlaw.game_id,
        ThreatCheckWindow.first_ply < GameFlaw.ply,
        _window_last_ply() >= GameFlaw.ply,
        _for_audience(own_for),
    )
    return select(
        GameFlaw.game_id, GameFlaw.ply, GameFlaw.material_loss, refutation, best_move
    ).where(
        GameFlaw.severity == _BLUNDER,
        GameFlaw.material_loss.isnot(None),
        GameFlaw.ply >= MIN_QUESTION_PLY,
        _not_rejected(),
        not_(covered),
    )


async def window_spans(
    session: AsyncSession, *, game_ids: Sequence[int], own_for: int | None
) -> dict[int, list[tuple[int, int]]]:
    """Per game, the (first ply, last ply) of every window stored for the audience: the plies a
    new window of that game must stay clear of."""
    stmt = select(ThreatCheckWindow.game_id, ThreatCheckWindow.first_ply, _window_last_ply()).where(
        ThreatCheckWindow.game_id.in_(list(game_ids)), _for_audience(own_for)
    )
    spans: dict[int, list[tuple[int, int]]] = {}
    for game_id, first_ply, last_ply in (await session.execute(stmt)).all():
        spans.setdefault(game_id, []).append((first_ply, last_ply))
    return spans


def _anchor_rows(rows: Sequence[Any]) -> list[AnchorRow]:
    return [
        AnchorRow(
            game_id=r[0],
            ply=r[1],
            material_loss=float(r[2]),
            refutation_pv=r[3],
            best_move=r[4],
        )
        for r in rows
    ]


async def own_anchor_candidates(
    session: AsyncSession,
    *,
    user_id: int,
    limit: int,
    exclude: Sequence[tuple[int, int]] = (),
) -> list[AnchorRow]:
    """A random batch of the trainer's own unprepared blunders in fully evaluated games, without
    the (game, ply) pairs in `exclude`: what earlier batches of the same preparation drew."""
    stmt = (
        _anchor_select(own_for=user_id)
        .join(Game, Game.id == GameFlaw.game_id)
        .where(
            GameFlaw.user_id == user_id,
            Game.full_evals_completed_at.isnot(None),
            player_only_gate(GameFlaw.ply, Game.user_color),
        )
    )
    if exclude:
        stmt = stmt.where(tuple_(GameFlaw.game_id, GameFlaw.ply).not_in(list(exclude)))
    stmt = stmt.order_by(func.random()).limit(limit)
    return _anchor_rows((await session.execute(stmt)).all())


def _sampled_foreign_games(
    *, exclude_user_id: int | None, raw_low: int, raw_high: int, sample_percent: float
) -> Any:
    """Non-guest users' fully evaluated games, owner's raw rating in range (TABLESAMPLE), without
    the games of `exclude_user_id` (the trainer a refill runs for; None for the operator fill,
    which builds for everyone)."""
    sampled = tablesample(Game.__table__, func.system(sample_percent), name="g")
    owner_rating = case(
        (sampled.c.user_color == "white", sampled.c.white_rating), else_=sampled.c.black_rating
    )
    stmt = (
        select(sampled.c.id, sampled.c.user_id, sampled.c.user_color)
        .join(User, User.id == sampled.c.user_id)
        .where(
            User.is_guest.is_(False),
            sampled.c.full_evals_completed_at.isnot(None),
            sampled.c.platform.in_(ANALYTICS_INCLUDED_PLATFORMS),
            owner_rating.between(raw_low, raw_high),
        )
    )
    if exclude_user_id is not None:
        stmt = stmt.where(sampled.c.user_id != exclude_user_id)
    return stmt.subquery("sg")


async def pool_anchor_candidates(
    session: AsyncSession,
    *,
    exclude_user_id: int | None,
    raw_low: int,
    raw_high: int,
    sample_percent: float,
    limit: int,
) -> list[AnchorRow]:
    """Owner-side blunders of sampled foreign games not yet in the pool."""
    games = _sampled_foreign_games(
        exclude_user_id=exclude_user_id,
        raw_low=raw_low,
        raw_high=raw_high,
        sample_percent=sample_percent,
    )
    stmt = (
        _anchor_select(own_for=None)
        .join(games, and_(games.c.id == GameFlaw.game_id, games.c.user_id == GameFlaw.user_id))
        .where(player_only_gate(GameFlaw.ply, games.c.user_color))
        .order_by(func.random())
        .limit(limit)
    )
    return _anchor_rows((await session.execute(stmt)).all())


@dataclass(frozen=True, slots=True)
class GameEloInputs:
    """What the pinned Elo of a game's owner is computed from."""

    game_id: int
    platform: str
    time_control_bucket: str | None
    time_control_str: str | None
    owner_rating: int | None


async def game_elo_inputs(session: AsyncSession, *, game_ids: Sequence[int]) -> list[GameEloInputs]:
    """The Elo inputs of the games, without their PGN (Phase 282 D-17: the operator fill sorts
    sampled candidates into rating cells before it loads a game)."""
    if not game_ids:
        return []
    owner_rating = case((Game.user_color == "white", Game.white_rating), else_=Game.black_rating)
    stmt = select(
        Game.id, Game.platform, Game.time_control_bucket, Game.time_control_str, owner_rating
    ).where(Game.id.in_(game_ids))
    return [
        GameEloInputs(
            game_id=r[0],
            platform=r[1],
            time_control_bucket=r[2],
            time_control_str=r[3],
            owner_rating=r[4],
        )
        for r in (await session.execute(stmt)).all()
    ]


async def load_games(session: AsyncSession, *, game_ids: Sequence[int]) -> list[GameRow]:
    if not game_ids:
        return []
    owner_rating = case((Game.user_color == "white", Game.white_rating), else_=Game.black_rating)
    stmt = select(
        Game.id,
        Game.user_id,
        Game.pgn,
        Game.user_color,
        Game.platform,
        Game.time_control_bucket,
        Game.time_control_str,
        owner_rating,
    ).where(Game.id.in_(game_ids), Game.initial_fen.is_(None))
    return [
        GameRow(
            game_id=r[0],
            owner_id=r[1],
            pgn=r[2],
            user_color=r[3],
            platform=r[4],
            time_control_bucket=r[5],
            time_control_str=r[6],
            owner_rating=r[7],
        )
        for r in (await session.execute(stmt)).all()
    ]


async def load_positions(
    session: AsyncSession, *, owner_id: int, game_id: int
) -> list[PositionRow]:
    stmt = (
        select(GamePosition.ply, GamePosition.eval_cp, GamePosition.eval_mate)
        .where(GamePosition.user_id == owner_id, GamePosition.game_id == game_id)
        .order_by(GamePosition.ply)
    )
    return [
        PositionRow(ply=r[0], eval_cp=r[1], eval_mate=r[2]) for r in (await session.execute(stmt))
    ]


# ---------------------------------------------------------------------------
# Preparation: writes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NewQuestion:
    idx: int
    ply: int
    es_before: float
    verdict: int
    key_ucis: str
    lines: list[dict[str, Any]]
    # SEED-261220-e4v: the searches behind the key (`threat_search.evidence_json`); None from a
    # grader that keeps none (a test's stub).
    evidence: list[dict[str, Any]] | None = None
    # Phase 285: Maia's policy of a threat question (`threat_check_asking.policy_json`).
    maia_policy: dict[str, Any] | None = None


@dataclass(frozen=True)
class NewWindow:
    kind: Literal["anchored", "threat_free"]
    prepared_for_user_id: int | None
    game_id: int
    responder_is_white: bool
    responder_elo: int | None
    start_fen: str
    move_ucis: str
    first_ply: int
    prior_uci: str | None
    anchor_ply: int | None
    refutation_uci: str | None
    best_move_uci: str
    anchor_es_after: float | None
    searches: int
    questions: tuple[NewQuestion, ...]


async def insert_window(session: AsyncSession, window: NewWindow) -> int:
    row = ThreatCheckWindow(
        kind=window.kind,
        prepared_for_user_id=window.prepared_for_user_id,
        game_id=window.game_id,
        responder_is_white=window.responder_is_white,
        responder_elo=window.responder_elo,
        start_fen=window.start_fen,
        move_ucis=window.move_ucis,
        first_ply=window.first_ply,
        prior_uci=window.prior_uci,
        anchor_ply=window.anchor_ply,
        refutation_uci=window.refutation_uci,
        best_move_uci=window.best_move_uci,
        anchor_es_after=window.anchor_es_after,
        question_count=len(window.questions),
        searches=window.searches,
        # Phase 282 D-11: the key is graded by the rules of this process.
        rules_version=THREAT_RULES_VERSION,
    )
    session.add(row)
    await session.flush()
    session.add_all(
        ThreatCheckQuestion(
            window_id=row.id,
            idx=q.idx,
            ply=q.ply,
            es_before=q.es_before,
            verdict=q.verdict,
            key_ucis=q.key_ucis,
            lines=q.lines,
            evidence=q.evidence,
            maia_policy=q.maia_policy,
        )
        for q in window.questions
    )
    await session.flush()
    return row.id


async def reject_anchor(
    session: AsyncSession, *, game_id: int, ply: int, by_exclusion: bool = False
) -> None:
    """Record an anchor candidate that built nothing. `by_exclusion` (Phase 285): only the
    question exclusions turned it down, so the row carries the current rules version and stops
    counting when that changes (`_not_rejected`). Otherwise it is a rejection by verdict.

    A rejection by verdict is never written over. One by an exclusion is: by a verdict, or by the
    exclusions of a newer version when the anchor was searched again."""
    stmt = pg_insert(ThreatCheckAnchorRejection).values(
        game_id=game_id, ply=ply, rules_version=THREAT_RULES_VERSION if by_exclusion else None
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[ThreatCheckAnchorRejection.game_id, ThreatCheckAnchorRejection.ply],
        set_={"rules_version": stmt.excluded.rules_version, "rejected_at": func.now()},
        where=ThreatCheckAnchorRejection.rules_version.isnot(None),
    )
    await session.execute(stmt)


# ---------------------------------------------------------------------------
# Windows available to a trainer
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AvailableWindow:
    window_id: int
    kind: Literal["anchored", "threat_free"]
    points_possible: int


def _points_possible() -> Any:
    """D-12, D-16: every question's points, reached or not, summed over the window, plus the
    better move's (D-33), which every sequence offers whether or not its last question is reached."""
    return (
        select(
            func.sum(
                case(
                    (ThreatCheckQuestion.verdict == int(QuestionVerdict.THREAT), THREAT_POINTS),
                    (ThreatCheckQuestion.verdict == int(QuestionVerdict.UNCLEAR), UNCLEAR_POINTS),
                    else_=NO_THREAT_POINTS,
                )
            )
            + BETTER_MOVE_POINTS
        )
        .where(ThreatCheckQuestion.window_id == ThreatCheckWindow.id)
        .scalar_subquery()
    )


def _not_served_to(user_id: int) -> Any:
    return not_(
        exists().where(
            ThreatCheckSessionWindow.user_id == user_id,
            ThreatCheckSessionWindow.window_id == ThreatCheckWindow.id,
        )
    )


def _servable() -> Any:
    """Phase 282 D-12: only keys graded under the current rules are served. A window of an older
    version stays in the table while a session references it (history, an open session played to
    its end). One that nothing references waits for a regrade (`regrade_window_ids`), or is
    deleted when its version is below the regrade floor (`delete_stale_unserved_windows`).

    D-33: and only windows with a best move, since every sequence's possible points count the
    better-move step."""
    return and_(
        ThreatCheckWindow.rules_version == THREAT_RULES_VERSION,
        ThreatCheckWindow.best_move_uci.is_not(None),
    )


def _available(rows: Sequence[Any]) -> list[AvailableWindow]:
    return [
        AvailableWindow(
            window_id=int(r[0]),
            kind=cast(Literal["anchored", "threat_free"], r[1]),
            points_possible=int(r[2]),
        )
        for r in rows
    ]


async def own_prepared_windows(session: AsyncSession, *, user_id: int) -> list[AvailableWindow]:
    """Own windows prepared for the trainer and not served yet, oldest first."""
    stmt = (
        select(ThreatCheckWindow.id, ThreatCheckWindow.kind, _points_possible())
        .where(
            ThreatCheckWindow.prepared_for_user_id == user_id,
            _servable(),
            # Review fix (273 close): a window whose game was deleted was still served as the
            # trainer's own, with no game to open. Pool draws already skip them (`_pool_base`).
            ThreatCheckWindow.game_id.is_not(None),
            _not_served_to(user_id),
        )
        .order_by(ThreatCheckWindow.id)
    )
    return _available((await session.execute(stmt)).all())


def _pool_base(user_id: int) -> Any:
    """Pool windows of the current rules whose game still exists, is not the trainer's own, and
    not served to them."""
    return (
        select(ThreatCheckWindow.id, ThreatCheckWindow.kind, _points_possible())
        .join(Game, Game.id == ThreatCheckWindow.game_id)
        .where(
            ThreatCheckWindow.prepared_for_user_id.is_(None),
            _servable(),
            Game.user_id != user_id,
            _not_served_to(user_id),
        )
    )


async def pool_windows(
    session: AsyncSession,
    *,
    user_id: int,
    kind: Literal["anchored", "threat_free"],
    level: float,
    band: int,
    limit: int,
) -> list[AvailableWindow]:
    """Pool windows of `kind` for the trainer: inside the band in random order first, then the
    rest nearest-first (Blunder Check's foreign draw, Phase 251 UAT)."""
    distance = func.abs(ThreatCheckWindow.responder_elo - literal(level))
    in_band = ThreatCheckWindow.responder_elo.isnot(None) & (distance <= band)
    stmt = (
        _pool_base(user_id)
        .where(ThreatCheckWindow.kind == kind)
        .order_by(
            case((in_band, 0), else_=1),
            case((in_band, func.random()), else_=func.coalesce(distance, 1e6)),
        )
        .limit(limit)
    )
    return _available((await session.execute(stmt)).all())


async def count_pool_in_cell(
    session: AsyncSession, *, low: int, high: int, include_high: bool
) -> int:
    """Pool windows of the current rules whose game still exists, with a pinned Elo in the cell
    (Phase 282 D-17). The stock of the operator fill: counted for everyone, not for one trainer."""
    elo = ThreatCheckWindow.responder_elo
    upper = elo <= high if include_high else elo < high
    stmt = (
        select(func.count())
        .select_from(ThreatCheckWindow)
        .join(Game, Game.id == ThreatCheckWindow.game_id)
        .where(
            ThreatCheckWindow.prepared_for_user_id.is_(None),
            ThreatCheckWindow.kind == "anchored",
            _servable(),
            elo >= low,
            upper,
        )
    )
    return int((await session.execute(stmt)).scalar_one())


async def count_pool_in_band(
    session: AsyncSession,
    *,
    user_id: int,
    level: float,
    band: int,
    kind: Literal["anchored", "threat_free"],
) -> int:
    distance = func.abs(ThreatCheckWindow.responder_elo - literal(level))
    stmt = select(func.count()).select_from(
        _pool_base(user_id).where(ThreatCheckWindow.kind == kind, distance <= band).subquery()
    )
    return int((await session.execute(stmt)).scalar_one())


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------


# classid half (ASCII "THRC", fits signed int4) of the two-int4 pg_advisory_xact_lock form; the
# objid half is the user id. Same key space as INSIGHTS_GENERATION_LOCK_NAMESPACE
# (llm_log_repository), a different classid.
TRAINER_LOCK_NAMESPACE: int = 0x54485243


async def lock_trainer(session: AsyncSession, *, user_id: int) -> None:
    """Serialize one trainer's drill writes until the transaction ends.

    Review fix (273 close): two requests of one trainer at once (a double click on Start or
    Ready, an answer sent again while the first one's engine search runs) both read the state
    before either wrote. The loser hit a unique index (a 500), was told "no supply" next to an
    open session, or was graded in place of the first answer. With the lock the second request
    waits and then reads what the first one wrote.
    """
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:namespace, :user_id)"),
        {"namespace": TRAINER_LOCK_NAMESPACE, "user_id": user_id},
    )


async def is_guest(session: AsyncSession, *, user_id: int) -> bool:
    """Whether the trainer is a guest account (their sessions hold foreign windows only)."""
    stmt = select(User.is_guest).where(User.id == user_id)
    return bool((await session.execute(stmt)).scalar_one_or_none())


async def session_with_status(
    session: AsyncSession, *, user_id: int, status: SessionStatus
) -> ThreatCheckSession | None:
    stmt = select(ThreatCheckSession).where(
        ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == status
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def has_session_to_start(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> bool:
    """True when a Start has a session waiting (Phase 282 D-18): an open one whose day has not
    passed, or a prepared one whose windows are all of the current rules. One prepared under
    older rules counts as none, a Start would drop it (`drop_stale_prepared_session`).

    Bug fix (Phase 282 review): an open session of a day that has passed counted too. A trainer
    who left a session unfinished then got no preparation on the next landing, and the Start,
    which closes that session, composed on the spot without own-game windows."""
    stale = exists().where(
        ThreatCheckSessionWindow.session_id == ThreatCheckSession.id,
        ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id,
        ThreatCheckWindow.rules_version != THREAT_RULES_VERSION,
    )
    stmt = select(
        exists().where(
            ThreatCheckSession.user_id == user_id,
            or_(
                and_(ThreatCheckSession.status == "open", ThreatCheckSession.expires_on > today),
                and_(ThreatCheckSession.status == "prepared", not_(stale)),
            ),
        )
    )
    return bool((await session.execute(stmt)).scalar_one())


async def has_completed_session(session: AsyncSession, *, user_id: int) -> bool:
    stmt = select(
        exists().where(
            ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "completed"
        )
    )
    return bool((await session.execute(stmt)).scalar_one())


async def insert_session(
    session: AsyncSession,
    *,
    user_id: int,
    status: SessionStatus,
    windows: Sequence[tuple[AvailableWindow, bool]],
    now_utc: datetime.datetime | None,
    session_date: datetime.date | None = None,
    expires_on: datetime.date | None = None,
) -> ThreatCheckSession:
    """A session with its windows in order; each window comes with its is_own flag. An open
    session carries its local day and its expiry (Phase 282 D-15), a prepared one neither."""
    header = ThreatCheckSession(
        user_id=user_id,
        status=status,
        window_count=len(windows),
        started_at=now_utc,
        session_date=session_date,
        expires_on=expires_on,
    )
    session.add(header)
    await session.flush()
    session.add_all(
        ThreatCheckSessionWindow(
            session_id=header.id,
            position=position,
            user_id=user_id,
            window_id=window.window_id,
            is_own=is_own,
            points_possible=window.points_possible,
        )
        for position, (window, is_own) in enumerate(windows)
    )
    await session.flush()
    return header


async def activate_prepared(
    session: AsyncSession,
    *,
    header: ThreatCheckSession,
    now_utc: datetime.datetime,
    session_date: datetime.date,
    expires_on: datetime.date,
) -> None:
    """Open a prepared session: it gets its local day and its expiry here (Phase 282 D-15).

    Its possible points are counted again: a session can wait for weeks, and one prepared before a
    points change (the better move, 2026-12-27) is played and explained under today's points."""
    slots = await session.execute(
        select(ThreatCheckSessionWindow, _points_possible())
        .join(ThreatCheckWindow, ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id)
        .where(ThreatCheckSessionWindow.session_id == header.id)
    )
    for served, points_possible in slots.all():
        served.points_possible = int(points_possible)
    header.status = "open"
    header.started_at = now_utc
    header.session_date = session_date
    header.expires_on = expires_on
    await session.flush()


async def append_slots(
    session: AsyncSession,
    *,
    header: ThreatCheckSession,
    windows: Sequence[tuple[AvailableWindow, bool]],
) -> None:
    """Add windows after the session's last slot and raise `window_count` to match (a top-up to
    the stored size, or the extension of an open session, Phase 282 D-16)."""
    if not windows:
        return
    session.add_all(
        ThreatCheckSessionWindow(
            session_id=header.id,
            position=header.window_count + offset,
            user_id=header.user_id,
            window_id=window.window_id,
            is_own=is_own,
            points_possible=window.points_possible,
        )
        for offset, (window, is_own) in enumerate(windows)
    )
    header.window_count += len(windows)
    await session.flush()


@dataclass(frozen=True)
class GoneSlot:
    """A session slot whose window lost its game."""

    session_window_id: int
    is_own: bool
    kind: Literal["anchored", "threat_free"]


async def gone_game_slots(session: AsyncSession, *, session_id: int) -> list[GoneSlot]:
    """The session's slots whose window's game was deleted (`game_id` set NULL), in order."""
    stmt = (
        select(ThreatCheckSessionWindow.id, ThreatCheckSessionWindow.is_own, ThreatCheckWindow.kind)
        .join(ThreatCheckWindow, ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id)
        .where(
            ThreatCheckSessionWindow.session_id == session_id,
            ThreatCheckWindow.game_id.is_(None),
        )
        .order_by(ThreatCheckSessionWindow.position)
    )
    return [
        GoneSlot(session_window_id=row[0], is_own=row[1], kind=row[2])
        for row in (await session.execute(stmt)).all()
    ]


async def replace_slot_window(
    session: AsyncSession, *, session_window_id: int, window: AvailableWindow, is_own: bool
) -> None:
    """Put another window into a slot that was never started."""
    row = await session.get(ThreatCheckSessionWindow, session_window_id)
    if row is None:
        return
    row.window_id = window.window_id
    row.is_own = is_own
    row.points_possible = window.points_possible
    await session.flush()


async def remove_slots(
    session: AsyncSession, *, header: ThreatCheckSession, session_window_ids: Sequence[int]
) -> None:
    """Take slots out of a session that was never started and close the gaps in the order."""
    if not session_window_ids:
        return
    removed = set(session_window_ids)
    rows = await session_windows(session, session_id=header.id)
    for row in rows:
        if row.id in removed:
            await session.delete(row)
    # The deletes go first: a moved-up slot would meet the (session, position) key otherwise.
    await session.flush()
    rest = [row for row in rows if row.id not in removed]
    for position, row in enumerate(rest):
        if row.position != position:
            # One at a time, lowest first, for the same key.
            row.position = position
            await session.flush()
    header.window_count = len(rest)
    await session.flush()


async def delete_session(session: AsyncSession, *, header: ThreatCheckSession) -> None:
    await session.delete(header)
    await session.flush()


async def session_windows(
    session: AsyncSession, *, session_id: int
) -> list[ThreatCheckSessionWindow]:
    stmt = (
        select(ThreatCheckSessionWindow)
        .where(ThreatCheckSessionWindow.session_id == session_id)
        .order_by(ThreatCheckSessionWindow.position)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_session_for_user(
    session: AsyncSession, *, user_id: int, session_id: int
) -> ThreatCheckSession | None:
    stmt = select(ThreatCheckSession).where(
        ThreatCheckSession.id == session_id, ThreatCheckSession.user_id == user_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_served_window(
    session: AsyncSession, *, user_id: int, session_id: int, position: int
) -> tuple[ThreatCheckSessionWindow, ThreatCheckWindow] | None:
    stmt = (
        select(ThreatCheckSessionWindow, ThreatCheckWindow)
        .join(ThreatCheckWindow, ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id)
        .where(
            ThreatCheckSessionWindow.user_id == user_id,
            ThreatCheckSessionWindow.session_id == session_id,
            ThreatCheckSessionWindow.position == position,
        )
    )
    row = (await session.execute(stmt)).one_or_none()
    return None if row is None else (row[0], row[1])


async def questions_for(session: AsyncSession, *, window_id: int) -> list[ThreatCheckQuestion]:
    stmt = (
        select(ThreatCheckQuestion)
        .where(ThreatCheckQuestion.window_id == window_id)
        .order_by(ThreatCheckQuestion.idx)
    )
    return list((await session.execute(stmt)).scalars().all())


async def answers_for(session: AsyncSession, *, session_window_id: int) -> list[ThreatCheckAnswer]:
    stmt = (
        select(ThreatCheckAnswer)
        .where(ThreatCheckAnswer.session_window_id == session_window_id)
        .order_by(ThreatCheckAnswer.question_idx)
    )
    return list((await session.execute(stmt)).scalars().all())


async def pending_better_moves(session: AsyncSession, *, session_id: int) -> frozenset[int]:
    """The session's served windows (ids) whose better-move step is still to be played (D-33).

    The step is due once the LAST question has a result, whatever it is, and until a move is
    stored. The window's outcome does not say so: "missed" can also come from an earlier question,
    after which there is no step. This is the one place that rule is written. It does not look at
    the session's status: the callers offer the step in an open session only.
    """
    last_answered = exists().where(
        ThreatCheckAnswer.session_window_id == ThreatCheckSessionWindow.id,
        ThreatCheckAnswer.question_idx == ThreatCheckWindow.question_count,
        ThreatCheckAnswer.result.is_not(None),
    )
    stmt = (
        select(ThreatCheckSessionWindow.id)
        .join(ThreatCheckWindow, ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id)
        .where(
            ThreatCheckSessionWindow.session_id == session_id,
            ThreatCheckSessionWindow.outcome.is_not(None),
            ThreatCheckSessionWindow.better_move_tier.is_(None),
            ThreatCheckWindow.best_move_uci.is_not(None),
            last_answered,
        )
    )
    return frozenset((await session.execute(stmt)).scalars().all())


async def claim_better_move(
    session: AsyncSession,
    *,
    served: ThreatCheckSessionWindow,
    played_uci: str,
    tier: DrillMoveQuality,
    points: int,
    now_utc: datetime.datetime,
) -> bool:
    """Store the one better move of an ended window and add its points; True when this call did.
    The guard makes a double submit award nothing even without the trainer lock the caller
    holds. The points are added in SQL, never from a client value."""
    result = await session.execute(
        update(ThreatCheckSessionWindow)
        .where(
            ThreatCheckSessionWindow.id == served.id,
            ThreatCheckSessionWindow.outcome.is_not(None),
            ThreatCheckSessionWindow.better_move_tier.is_(None),
        )
        .values(
            better_move_uci=played_uci,
            better_move_tier=int(tier),
            better_move_at=now_utc,
            points_scored=ThreatCheckSessionWindow.points_scored + points,
        )
        .execution_options(synchronize_session=False)
    )
    if not getattr(result, "rowcount", 0):
        return False
    await session.refresh(served)
    return True


async def insert_prompt(
    session: AsyncSession,
    *,
    session_window_id: int,
    question_idx: int,
    prompted_at: datetime.datetime,
) -> ThreatCheckAnswer:
    row = ThreatCheckAnswer(
        session_window_id=session_window_id, question_idx=question_idx, prompted_at=prompted_at
    )
    session.add(row)
    await session.flush()
    return row


async def claim_answer(
    session: AsyncSession, *, session_window_id: int, question_idx: int, values: dict[str, Any]
) -> bool:
    """Write the grade only if the question is still open (a double submit loses)."""
    result = await session.execute(
        update(ThreatCheckAnswer)
        .where(
            ThreatCheckAnswer.session_window_id == session_window_id,
            ThreatCheckAnswer.question_idx == question_idx,
            ThreatCheckAnswer.result.is_(None),
        )
        .values(**values)
        # The default session sync updates the loaded row too, so a reload in the same request
        # (start_window settling an expired prompt) sees the grade.
    )
    return bool(getattr(result, "rowcount", 0))


async def has_open_prompt_since(
    session: AsyncSession, *, user_id: int, prompted_after: datetime.datetime
) -> bool:
    """Whether the trainer has an unanswered question prompted after `prompted_after`."""
    stmt = select(
        exists().where(
            ThreatCheckAnswer.session_window_id == ThreatCheckSessionWindow.id,
            ThreatCheckSessionWindow.user_id == user_id,
            ThreatCheckAnswer.result.is_(None),
            ThreatCheckAnswer.prompted_at > prompted_after,
        )
    )
    return bool((await session.execute(stmt)).scalar_one())


async def complete_session(
    session: AsyncSession, *, session_id: int, now_utc: datetime.datetime
) -> bool:
    """Complete an open session; True when this call moved it.

    Bug fix (Phase 282 review): without the status guard a finish that overtook a settings
    change turned a session just closed by size 0 back to 'completed' and credited the day with
    the mode off. Only an open session is completed, as in Blunder Check."""
    result = await session.execute(
        update(ThreatCheckSession)
        .where(ThreatCheckSession.id == session_id, ThreatCheckSession.status == "open")
        .values(status="completed", completed_at=now_utc)
    )
    return bool(getattr(result, "rowcount", 0))


# ---------------------------------------------------------------------------
# Session day, expiry and resize (Phase 282 D-15, D-16)
# ---------------------------------------------------------------------------


async def open_session_in_window(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> ThreatCheckSession | None:
    """The trainer's open session whose day has not passed, or None.

    An open row whose window has elapsed (`expires_on <= today`) is not current: reads ignore it
    and never write (the start path closes it, see `expire_stale_sessions`).
    """
    stmt = select(ThreatCheckSession).where(
        ThreatCheckSession.user_id == user_id,
        ThreatCheckSession.status == "open",
        ThreatCheckSession.expires_on > today,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def completed_session_in_window(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> ThreatCheckSession | None:
    """The trainer's newest completed session still inside its window, or None: the day is done
    and a second Start shows its score instead of opening another session (as Blunder Check)."""
    stmt = (
        select(ThreatCheckSession)
        .where(
            ThreatCheckSession.user_id == user_id,
            ThreatCheckSession.status == "completed",
            ThreatCheckSession.expires_on > today,
        )
        .order_by(ThreatCheckSession.id.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def stale_open_sessions(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> list[ThreatCheckSession]:
    """The trainer's open sessions whose day has passed: what `expire_stale_sessions` closes."""
    stmt = select(ThreatCheckSession).where(
        ThreatCheckSession.user_id == user_id,
        ThreatCheckSession.status == "open",
        ThreatCheckSession.expires_on <= today,
    )
    return list((await session.execute(stmt)).scalars().all())


async def switched_off_session_in_window(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> ThreatCheckSession | None:
    """The trainer's newest session that was closed by switching the mode off and whose day has
    not passed, or None. A session closed by its day has `expires_on <= today`, so an 'expired'
    row still inside its window can only come from size 0 (`resize_open_session`)."""
    stmt = (
        select(ThreatCheckSession)
        .where(
            ThreatCheckSession.user_id == user_id,
            ThreatCheckSession.status == "expired",
            ThreatCheckSession.expires_on > today,
        )
        .order_by(ThreatCheckSession.id.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _delete_unstarted_slots(session: AsyncSession, *, session_ids: Sequence[int]) -> None:
    """Delete the slots of these sessions that were never started. Their windows are then served
    to nobody, so they are back in the trainer's stock or in the pool (`_not_served_to`)."""
    await session.execute(
        delete(ThreatCheckSessionWindow)
        .where(
            ThreatCheckSessionWindow.session_id.in_(session_ids),
            ThreatCheckSessionWindow.started_at.is_(None),
        )
        .execution_options(synchronize_session=False)
    )


async def expire_stale_sessions(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> None:
    """Close the trainer's open sessions whose day has passed (`expires_on <= today`, D-15).

    They become 'expired' and lose the slots that were never started: a window the trainer was
    never shown is served again later. Started windows stay stored, so a shown window is never
    served twice (AC-7). The caller holds the trainer lock and has settled the questions that
    were on the clock (`threat_check_service._settle_shown_windows`).
    """
    expired_ids = (
        (
            await session.execute(
                update(ThreatCheckSession)
                .where(
                    ThreatCheckSession.user_id == user_id,
                    ThreatCheckSession.status == "open",
                    ThreatCheckSession.expires_on <= today,
                )
                .values(status="expired")
                .returning(ThreatCheckSession.id)
                .execution_options(synchronize_session=False)
            )
        )
        .scalars()
        .all()
    )
    if expired_ids:
        await _delete_unstarted_slots(session, session_ids=list(expired_ids))


ResizeOutcome = Literal["none", "expired", "completed", "shortened", "needs_extension"]


async def resize_open_session(
    session: AsyncSession,
    *,
    header: ThreatCheckSession,
    new_size: int,
    now_utc: datetime.datetime,
) -> ResizeOutcome:
    """Apply the resize rules of 251 D-06 to the trainer's open session (Phase 282 D-16).

    With `ended` = slots that have an outcome and no better move left to play (D-33: such a
    window is still the one being played, as in `_progress`):

    - `new_size == 0`: the session becomes 'expired' (the mode is not part of today) and its
      never-started slots are deleted; points on ended windows stay. -> "expired".
    - `0 < new_size <= ended`: never-started slots are deleted, `window_count` becomes the number
      of slots left (a shown but unended window stays) and the session is completed now.
      -> "completed" (the caller credits the day).
    - `ended < new_size < window_count`: the slots from position `new_size` on (all never
      started, windows run in order) are deleted. -> "shortened".
    - `new_size > window_count`: nothing is written; the service composes the extra windows and
      appends them. -> "needs_extension".
    - `new_size == window_count`: nothing to do. -> "none".

    Only an open session is passed in, so a completed one never reopens. No outcome or points
    value of an existing slot is written here; when the resize closes the session the service
    settles a question that was on the clock as a timeout. The caller holds the trainer lock.
    """
    rows = await session_windows(session, session_id=header.id)
    unstarted = [row.id for row in rows if row.started_at is None]
    pending = await pending_better_moves(session, session_id=header.id)
    ended = sum(1 for row in rows if row.outcome is not None and row.id not in pending)
    if new_size == 0:
        header.status = "expired"
        await session.flush()
        await _delete_unstarted_slots(session, session_ids=[header.id])
        return "expired"
    if new_size <= ended:
        await remove_slots(session, header=header, session_window_ids=unstarted)
        header.status = "completed"
        header.completed_at = now_utc
        await session.flush()
        return "completed"
    if new_size < header.window_count:
        surplus = [row.id for row in rows if row.position >= new_size and row.started_at is None]
        await remove_slots(session, header=header, session_window_ids=surplus)
        return "shortened"
    if new_size > header.window_count:
        return "needs_extension"
    return "none"


# ---------------------------------------------------------------------------
# Rules version (Phase 282 D-12): stale keys leave lazily
# ---------------------------------------------------------------------------


async def drop_stale_prepared_session(session: AsyncSession, *, user_id: int) -> bool:
    """Delete the trainer's prepared session when one of its windows was graded under older rules
    (D-12). Its windows go back to the stock (the stale ones are filtered at read; they wait for
    a regrade, or are deleted by the next preparation when below the regrade floor). True when a session was dropped. The caller holds the trainer lock."""
    stale = exists().where(
        ThreatCheckSessionWindow.session_id == ThreatCheckSession.id,
        ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id,
        ThreatCheckWindow.rules_version != THREAT_RULES_VERSION,
    )
    result = await session.execute(
        delete(ThreatCheckSession).where(
            ThreatCheckSession.user_id == user_id,
            ThreatCheckSession.status == "prepared",
            stale,
        )
    )
    return bool(getattr(result, "rowcount", 0))


def _referenced() -> Any:
    return exists().where(ThreatCheckSessionWindow.window_id == ThreatCheckWindow.id)


def _regradable() -> Any:
    """Windows of older rules that a regrade can bring to the current ones (SEED-261220-e4v)."""
    return and_(
        ThreatCheckWindow.rules_version >= THREAT_REGRADE_FROM_VERSION,
        ThreatCheckWindow.rules_version < THREAT_RULES_VERSION,
    )


async def delete_stale_unserved_windows(session: AsyncSession) -> int:
    """Delete the windows no session references whose rules are below the regrade floor (D-12),
    own and pool alike, so their anchors can be prepared again under the current rules. A window
    that sits in any session stays: served history is never regraded, an open session is played
    out on its key, and a prepared session of another trainer is dropped by that trainer's own
    next visit.

    SEED-261220-e4v: until then every unserved window of another version was deleted, and each
    rule round cost a rebuild of the whole pool. A window at or above
    `THREAT_REGRADE_FROM_VERSION` now stays, unserved, until the operator's regrade grades it
    again from its stored engine answers. One of a NEWER version than this process (written by a
    checkout ahead of the app) is still deleted: this app can neither serve nor regrade it."""
    # Never above the current version, whatever the registry says: a floor raised past it by
    # mistake would delete the whole unserved stock of the current rules at every preparation.
    floor = min(THREAT_REGRADE_FROM_VERSION, THREAT_RULES_VERSION)
    result = await session.execute(
        delete(ThreatCheckWindow).where(
            or_(
                ThreatCheckWindow.rules_version < floor,
                ThreatCheckWindow.rules_version > THREAT_RULES_VERSION,
            ),
            not_(_referenced()),
        )
    )
    return int(getattr(result, "rowcount", 0))


# ---------------------------------------------------------------------------
# Regrade (SEED-261220-e4v)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StoredQuestion:
    idx: int
    ply: int
    es_before: float
    verdict: int
    key_ucis: str
    lines: list[dict[str, Any]]
    evidence: list[dict[str, Any]] | None
    # Phase 285: Maia's policy as stored; None on a row of before and for a verdict but "threat".
    maia_policy: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class StoredWindow:
    """A stored window as the regrade reads it. `referenced`: some session holds it, so its key
    and lines are history and stay as they are."""

    window_id: int
    game_id: int | None
    start_fen: str
    move_ucis: str
    first_ply: int
    anchor_ply: int | None
    refutation_uci: str | None
    rules_version: int
    referenced: bool
    questions: tuple[StoredQuestion, ...]
    # The pinned Elo Maia reads the questions at (Phase 285); None for a game without a rating.
    responder_elo: int | None = None


def _lacks_evidence() -> Any:
    return and_(
        ThreatCheckWindow.rules_version == THREAT_RULES_VERSION,
        exists().where(
            ThreatCheckQuestion.window_id == ThreatCheckWindow.id,
            ThreatCheckQuestion.evidence.is_(None),
        ),
    )


def _served_own() -> Any:
    """An own window its trainer has started: it is served once, to them only, so it is history
    and no regrade can make it servable again. (One held by a session that is only prepared is
    not served yet and is worth confirming.)"""
    started = exists().where(
        ThreatCheckSessionWindow.window_id == ThreatCheckWindow.id,
        ThreatCheckSession.id == ThreatCheckSessionWindow.session_id,
        ThreatCheckSession.status != "prepared",
    )
    return and_(ThreatCheckWindow.prepared_for_user_id.is_not(None), started)


async def regrade_window_ids(session: AsyncSession, *, backfill: bool = False) -> list[int]:
    """The windows a regrade run looks at, oldest first: those of older rules at or above the
    regrade floor, referenced or not, without the own windows already served (`_served_own`:
    they would be searched again at every run for nothing). With `backfill` also the windows of
    the current rules with a question that has no stored evidence."""
    wanted = or_(_regradable(), _lacks_evidence()) if backfill else _regradable()
    stmt = (
        select(ThreatCheckWindow.id)
        .where(wanted, not_(_served_own()))
        .order_by(ThreatCheckWindow.id)
    )
    return [int(r) for r in (await session.execute(stmt)).scalars().all()]


async def count_regradable_pool(session: AsyncSession) -> int:
    """Pool windows of older rules that no session references and a regrade would bring back:
    while there are any, a pool fill would build a second pool beside them (their anchors are
    taken). Own windows hold no pool anchor and do not count."""
    stmt = (
        select(func.count())
        .select_from(ThreatCheckWindow)
        .where(
            _regradable(),
            not_(_referenced()),
            ThreatCheckWindow.prepared_for_user_id.is_(None),
        )
    )
    return int((await session.execute(stmt)).scalar_one())


async def load_stored_window(
    session: AsyncSession, *, window_id: int, lock: bool = False
) -> StoredWindow | None:
    """One window with its questions and their evidence; None when it is gone. `lock` takes the
    row lock a regrade writes under, so the app cannot delete or reference the window between
    this read and the write."""
    stmt = select(ThreatCheckWindow).where(ThreatCheckWindow.id == window_id)
    if lock:
        stmt = stmt.with_for_update()
    window = (await session.execute(stmt)).scalar_one_or_none()
    if window is None:
        return None
    # A statement of its own, after the lock (review of SEED-261220-e4v): read together with the
    # row, an EXISTS that waited for the lock would still answer from the snapshot of before the
    # wait, and miss the session row whose insert it waited for.
    referenced = (
        await session.execute(
            select(exists().where(ThreatCheckSessionWindow.window_id == window_id))
        )
    ).scalar_one()
    questions = (
        await session.execute(
            select(
                ThreatCheckQuestion.idx,
                ThreatCheckQuestion.ply,
                ThreatCheckQuestion.es_before,
                ThreatCheckQuestion.verdict,
                ThreatCheckQuestion.key_ucis,
                ThreatCheckQuestion.lines,
                ThreatCheckQuestion.evidence,
                ThreatCheckQuestion.maia_policy,
            )
            .where(ThreatCheckQuestion.window_id == window_id)
            .order_by(ThreatCheckQuestion.idx)
        )
    ).all()
    return StoredWindow(
        window_id=window.id,
        game_id=window.game_id,
        start_fen=window.start_fen,
        move_ucis=window.move_ucis,
        first_ply=window.first_ply,
        anchor_ply=window.anchor_ply,
        refutation_uci=window.refutation_uci,
        rules_version=window.rules_version,
        referenced=bool(referenced),
        questions=tuple(
            StoredQuestion(
                idx=q.idx,
                ply=q.ply,
                es_before=float(q.es_before),
                verdict=q.verdict,
                key_ucis=q.key_ucis,
                lines=q.lines,
                evidence=q.evidence,
                maia_policy=q.maia_policy,
            )
            for q in questions
        ),
        responder_elo=window.responder_elo,
    )


async def _stamp_current(session: AsyncSession, *, window_id: int) -> None:
    await session.execute(
        update(ThreatCheckWindow)
        .where(ThreatCheckWindow.id == window_id)
        .values(rules_version=THREAT_RULES_VERSION)
    )


async def store_regrade(
    session: AsyncSession, *, window_id: int, questions: Sequence[NewQuestion]
) -> None:
    """Write a regrade over a window no session references: every question's verdict, key, lines,
    evidence and Maia policy, and the current rules version. The caller holds the window's row
    lock."""
    for q in questions:
        await session.execute(
            update(ThreatCheckQuestion)
            .where(ThreatCheckQuestion.window_id == window_id, ThreatCheckQuestion.idx == q.idx)
            .values(
                verdict=q.verdict,
                key_ucis=q.key_ucis,
                lines=q.lines,
                evidence=q.evidence,
                maia_policy=q.maia_policy,
            )
        )
    await _stamp_current(session, window_id=window_id)


async def confirm_window(
    session: AsyncSession,
    *,
    window_id: int,
    evidence: Mapping[int, list[dict[str, Any]]],
    policies: Mapping[int, dict[str, Any] | None],
) -> None:
    """A regrade arrived at the stored key: the window gets the current rules version, and the
    evidence and the Maia policy of that grading (by question index). Verdict, key and lines stay
    untouched, so a session that holds the window keeps its history and its points."""
    for idx, records in evidence.items():
        await session.execute(
            update(ThreatCheckQuestion)
            .where(ThreatCheckQuestion.window_id == window_id, ThreatCheckQuestion.idx == idx)
            .values(evidence=records, maia_policy=policies.get(idx))
        )
    await _stamp_current(session, window_id=window_id)


async def delete_window(session: AsyncSession, *, window_id: int) -> None:
    """Delete a window no session references (its questions go with it)."""
    await session.execute(delete(ThreatCheckWindow).where(ThreatCheckWindow.id == window_id))


# ---------------------------------------------------------------------------
# Reports (Phase 282 D-08, D-13)
# ---------------------------------------------------------------------------


async def upsert_report(
    session: AsyncSession,
    *,
    user_id: int,
    session_window_id: int,
    question_idx: int,
    reason: ReportReason,
    comment: str | None,
    rules_version: int,
    now_utc: datetime.datetime,
) -> None:
    """One report per user and question: a second one replaces the first (D-13)."""
    stmt = pg_insert(ThreatCheckReport).values(
        user_id=user_id,
        session_window_id=session_window_id,
        question_idx=question_idx,
        reason=reason,
        comment=comment,
        rules_version=rules_version,
        created_at=now_utc,
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_threat_check_reports_user_question",
        set_={
            "reason": stmt.excluded.reason,
            "comment": stmt.excluded.comment,
            "rules_version": stmt.excluded.rules_version,
            "created_at": stmt.excluded.created_at,
        },
    )
    await session.execute(stmt)


async def best_moves_at(
    session: AsyncSession, *, game_id: int | None, plies: Sequence[int]
) -> dict[int, str]:
    """Ply -> the stored best move of the side to move there, for the solution's earlier questions
    (Phase 282 D-34). Plies without one are left out; empty for a deleted game."""
    if game_id is None or not plies:
        return {}
    stmt = select(GamePosition.ply, GamePosition.best_move).where(
        GamePosition.game_id == game_id,
        GamePosition.ply.in_(plies),
        GamePosition.best_move.is_not(None),
    )
    return {ply: best_move for ply, best_move in (await session.execute(stmt)).all()}


async def reports_for(
    session: AsyncSession, *, user_id: int, session_window_id: int
) -> dict[int, ThreatCheckReport]:
    """The trainer's own reports on one served window, by question index."""
    stmt = select(ThreatCheckReport).where(
        ThreatCheckReport.user_id == user_id,
        ThreatCheckReport.session_window_id == session_window_id,
    )
    return {row.question_idx: row for row in (await session.execute(stmt)).scalars().all()}
