"""Repository for the Train tables: settings, progress/streak settlement, session
composition and lifecycle (resume, expiry, lazy eviction on resume), solve
recording and reveal.

V4 Information Disclosure mitigation: every function requires `user_id` as a
keyword-only argument. Callers MUST pass the authenticated user's ID (from
the FastAPI-Users `current_active_user` dependency); never accept `user_id`
as a query/path parameter from the client. Mirrors
`app/repositories/user_import_settings_repository.py`.
"""

from __future__ import annotations

import datetime
import random
from collections import Counter
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from typing import Any, Final, Literal, cast

import chess
from sqlalchemy import (
    ColumnElement,
    and_,
    case,
    delete,
    func,
    literal,
    null,
    true,
    Select,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, undefer
from sqlalchemy.sql.expression import SQLColumnExpression

from app.models.blunder_check import BlunderCheckSession, BlunderCheckWindow
from app.models.drill_item import DrillItem, DrillStatus
from app.models.drill_session import DrillSession
from app.models.drill_solve import DrillGuess, DrillMoveQuality, DrillSolve, DrillSource
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.herring_pool import HerringPool
from app.models.sparring import SparringGame
from app.models.threat_check import ThreatCheckSession
from app.models.train_settings import TrainSettings
from app.repositories import (
    blunder_check_repository,
    sparring_repository,
    threat_check_repository,
)
from app.repositories.game_flaws_repository import _SEVERITY_INT
from app.repositories.library_repository import (
    VisibleTacticSlot,
    reply_move_expr,
    visible_tactic_slots,
)
from app.schemas.normalization import Platform, TimeControlBucket
from app.schemas.train import (
    ArchiveList,
    ArchiveSeverity,
    DrillSourceWire,
    OnboardingStep,
    PhoneGrade,
    SolveRecheck,
)
from app.services.best_move_candidates import mover_color_for_ply
from app.services.tactic_detector import TacticMotif
from app.services.blunder_check_feedback import TypeLine, stored_type_line
from app.services.blunder_check_rules import FACEPALM_LIBRARY_LAMBDA
from app.services.facepalm_score import (
    FacepalmType,
    facepalm_expr,
    facepalm_type_expr,
    facepalm_type_from_sql,
)
from app.services.flaws_service import classify_severity
from app.services import train_foreign, train_onboarding
from app.services.blunder_check_selection import (
    USER_LEVEL_SCAN_GAMES,
    level_fallback_elo,
    user_level_elo,
)
from app.services.train_foreign import (
    FOREIGN_FILLER_RECONSTRUCT_SLACK,
    ForeignCandidate,
    ForeignDrawStep,
    best_available_foreign_candidates,
    foreign_candidate_facts,
    foreign_game_limit,
    foreign_raw_bounds,
    pick_foreign_candidates,
)
from app.services.train_onboarding import (
    FirstPuzzleTier,
    PuzzleFacts,
    by_best_prob_desc,
    first_puzzle_tier,
    is_easy,
    wins_material,
)
from app.services.train_pool import (
    MAX_ITEMS_PER_GAME_PER_SESSION,
    PuzzleAnswerKey,
    ServerGradedMove,
    TrainPuzzleType,
    VettedMove,
    answer_key_for,
    answer_key_present,
    blob_pending_stmt,
    classify_puzzle_type,
    compose_slots,
    dead_band_admissible,
    difficulty_floor_admissible,
    fen_and_last_move_at_ply,
    foreign_band_candidates_stmt,
    foreign_nearest_candidates_stmt,
    replay_at_ply,
    full_fen_at_ply,
    herring_stmt,
    legal_answer_key,
    legal_server_graded_moves,
    pick_one_per_game,
    pool_entry_stmt,
    second_best_not_winning_admissible,
    server_graded_moves_for,
    vetted_moves_from_ladder,
    vetted_moves_from_pv_node,
)
from app.services.train_scheduler import (
    BLUNDER_CHECK_NOTICE_DAYS,
    CROSS_MODE_COOLDOWN_DAYS,
    DEFAULT_BLUNDER_CHECK_PER_SESSION,
    DEFAULT_PUZZLES_PER_SESSION,
    DEFAULT_REMINDER_ENABLED,
    DEFAULT_REMINDER_HOUR,
    DEFAULT_SPARRING_GAMES_PER_DAY,
    DEFAULT_THREAT_CHECK_PER_SESSION,
    DEFAULT_TIMEZONE,
    DEFAULT_WEEKDAY_MASK,
    SPARRING_NOTICE_DAYS,
    THREAT_CHECK_NOTICE_DAYS,
    DayOutcome,
    BlunderCheckLevel,
    ItemState,
    TickSnapshot,
    TickView,
    _judge_one_day,
    apply_result,
    day_is_complete,
    is_scheduled_day,
    last_scheduled_day,
    is_session_expired,
    local_today,
    scheduled_days_per_week,
    session_window,
    settle_before_schedule_change,
    tick_days,
)

# item_status wire literal <-> DrillStatus enum. Single mapping so the
# repository and its tests never re-derive this pairing independently.
_STATUS_LITERAL: dict[DrillStatus, Literal["active", "mastered", "parked"]] = {
    DrillStatus.ACTIVE: "active",
    DrillStatus.MASTERED: "mastered",
    DrillStatus.PARKED: "parked",
}

# move_quality wire literal <-> DrillMoveQuality enum. Bidirectional
# so the repository never re-derives either direction independently.
_MOVE_QUALITY_LITERAL: dict[DrillMoveQuality, Literal["good", "inaccuracy", "wrong"]] = {
    DrillMoveQuality.GOOD: "good",
    DrillMoveQuality.INACCURACY: "inaccuracy",
    DrillMoveQuality.WRONG: "wrong",
}
_MOVE_QUALITY_ENUM: dict[Literal["good", "inaccuracy", "wrong"], DrillMoveQuality] = {
    literal: enum_member for enum_member, literal in _MOVE_QUALITY_LITERAL.items()
}


def _resolve_move_quality_tier(
    move_quality: int | None, correct_move: bool
) -> Literal["good", "inaccuracy", "wrong"]:
    """Resolve a stored `drill_solves` row's move-quality tier.

    A non-NULL `move_quality` maps through `_MOVE_QUALITY_LITERAL`. A NULL
    `move_quality` means the row predates the three-way tier (no backfill) —
    degrade from the stored `correct_move` boolean instead: True maps to the
    good tier (the pre-tiering era only ever recorded a full move point), False
    maps to the wrong tier. These legacy rows cannot actually reach the
    landing-screen display path — the landing screen only ever shows the
    CURRENT window's session — so this mapping exists purely to make the type
    total; build nothing further for it.
    Shared by `record_solve`'s lost-claim re-read and `_resume_session`'s
    `solved_results` builder so the rule exists in exactly one place.
    """
    if move_quality is not None:
        return _MOVE_QUALITY_LITERAL[DrillMoveQuality(move_quality)]
    return "good" if correct_move else "wrong"


# due_stmt over-fetches by this factor before the session-wide per-game cap is
# applied in Python (it must span both SR sources — due drill_items AND fresh
# pool picks — so it cannot be a bare SQL LIMIT). A plain `.limit(sr_slots)`
# would under-fill the SR side by exactly the number of same-game duplicates
# in the fetched window; prod's worst observed same-game (game_id, due_date)
# drill_items cluster is 6 items, so 8x leaves headroom while keeping the
# query BOUNDED — deliberately not an unbounded scan.
_DUE_OVERFETCH_FACTOR: int = 8


@dataclass(frozen=True)
class TrainSettingsRow:
    """Internal dataclass for a single train_settings row.

    Frozen (immutable) per CLAUDE.md internal-structured-data rule. Mirrors
    `app.repositories.user_import_settings_repository.ImportSettingsRow`.

    `streak_count`/`shield_level`/`streak_settled_through`/`pool_eligible_since`
    are the per-day tick snapshot fields (part of this row alongside the
    settings fields, not a separate row type).

    `reminder_enabled`/`reminder_hour` are user-owned reminder configuration.
    `reminder_last_sent_on` is the reminder job's own "already sent today"
    watermark -- exposed on this row because the job reads it, never because a
    client writes it. `reminder_intent_at` is the opposite access pattern -- it
    IS client-writable, stamped on the iOS install-affordance tap.
    """

    timezone: str
    weekday_mask: int
    puzzles_per_session: int
    streak_count: int
    shield_level: int
    streak_settled_through: datetime.date | None
    pool_eligible_since: datetime.date | None
    reminder_enabled: bool
    reminder_hour: int
    reminder_last_sent_on: datetime.date | None
    reminder_intent_at: datetime.datetime | None
    # Response-only onboarding state (two seen timestamps and the reveal-tour
    # stage counter) -- exposed on this row because the stamp endpoint and
    # GET/PUT /train/settings all read it, never because a client writes it
    # through the PUT body (that is `stamp_onboarding_step`'s job instead).
    intro_seen_at: datetime.datetime | None
    sr_explained_at: datetime.datetime | None
    reveal_tour_stage: int
    # Phase 251 two-mode Train. Defaults sit at the end so a hand-built row keeps compiling;
    # every reader below passes all five explicitly.
    # `blunder_check_per_session` is the blunder-check session size (0 = mode off).
    # `blunder_check_streak_from` was the local launch day under the every-mode rule (251 D-18);
    # since the any-mode rule (282 D-30) no reader uses it. `streak_credited_on` is the
    # idempotency key of the eager day credit (`apply_day_completion`).
    blunder_check_per_session: int = DEFAULT_BLUNDER_CHECK_PER_SESSION
    blunder_check_level: BlunderCheckLevel | None = None
    blunder_check_notice_from: datetime.datetime | None = None
    blunder_check_streak_from: datetime.date | None = None
    streak_credited_on: datetime.date | None = None
    # Phase 282, the third mode: the Threat Check session size (0 = mode off), the launch notice
    # stamp and the local launch day (unread since the any-mode rule, D-30; kept with its column).
    threat_check_per_session: int = DEFAULT_THREAT_CHECK_PER_SESSION
    threat_check_notice_from: datetime.datetime | None = None
    threat_check_streak_from: datetime.date | None = None
    # Phase 288, the fourth mode: Sparring games a day (0 = mode off) and the launch notice stamp.
    sparring_games_per_day: int = DEFAULT_SPARRING_GAMES_PER_DAY
    sparring_notice_from: datetime.datetime | None = None


@dataclass(frozen=True)
class ComposedPuzzle:
    """Internal dataclass for one puzzle within a composed/resumed session.

    `game_id` is `int | None` — a puzzle's source game link is nullable
    provenance, not the puzzle's identity (`herring_pool_id` is, for a
    herring). `drill_solves.game_id` itself is nullable
    (`ondelete="SET NULL"`), so `None` here is a real, servable case — not
    merely forward-compat typing.

    `key_move_uci`/`puzzle_type`/`runner_up_uci` are the server's answer key,
    attached to every puzzle by `_attach_answer_keys` after composition/resume;
    `None` means no usable key or, for `puzzle_type`, a puzzle the funnel did
    not see.

    `server_graded_moves` is the legal-filtered set of moves whose grade the
    server owns (empty without a legal key), attached by
    `_attach_answer_keys` from the same function the solve path uses.
    """

    position: int
    game_id: int | None
    ply: int
    fen: str
    side_to_move: Literal["white", "black"]
    last_move_uci: str | None
    herring_pool_id: int | None = None
    key_move_uci: str | None = None
    puzzle_type: TrainPuzzleType | None = None
    runner_up_uci: str | None = None
    server_graded_moves: tuple[ServerGradedMove, ...] = ()


@dataclass(frozen=True)
class PositionAnswerKey:
    """One unsolved position's pre-legality answer key plus its composed
    server-graded set, as `_answer_keys_by_position` returns it."""

    key: PuzzleAnswerKey
    server_graded_moves: tuple[ServerGradedMove, ...]


@dataclass(frozen=True)
class ComposedSolvedResult:
    """Internal dataclass for one recorded solve within a composed/resumed session.

    Mirrors `app.schemas.train.SolvedResult` field-for-field — the router maps one
    directly onto the other, same convention as `ComposedPuzzle` ->
    `TrainPuzzle`. `correct_guess`/`move_quality` are the RECORDED OUTCOME of
    an attempt (the same values `record_solve` already wrote to this row),
    never a server-computed score — this dataclass carries no score field and
    the repository must not import from `app.schemas`.

    `source`/`item_status`/`due_date` mirror `SolveResponse`'s own nullability
    exactly — `item_status`/`due_date` are
    `None` for a red-herring, foreign-blunder or legacy-filler solve (no SR bookkeeping),
    populated via the same `_STATUS_LITERAL`/`_wire_source` mappings
    `record_solve`/`reveal_for_puzzle` already use, never re-derived.
    """

    correct_guess: bool
    move_quality: Literal["good", "inaccuracy", "wrong"]
    source: DrillSourceWire
    item_status: Literal["active", "mastered", "parked"] | None
    due_date: datetime.date | None


@dataclass(frozen=True)
class ComposedSession:
    """Internal dataclass returned by `compose_and_materialize_session`.

    `session_id` is `None` when nothing qualified and no `drill_sessions` row
    was written (the plan's explicit "return zero puzzles and write NO
    session row when nothing qualifies" contract) — `session_date` and
    `expires_on` remain populated in that case since they are pure functions
    of `(today, weekday_mask)` and cost nothing to compute regardless of
    whether a row was persisted.

    A caller seeing `puzzle_count < requested_count` must read
    `blob_pending_count` to distinguish a session that's short because
    opportunistic tier-4 analysis hasn't caught up yet from a genuinely
    exhausted pool — see `app.schemas.train.TrainSessionResponse`
    for the wire-level contract this mirrors.

    `solved_results` is one `ComposedSolvedResult` per recorded solve, in
    `position` order — `[]` for a fresh composition and for the
    nothing-qualified case. `solved_count` always equals its length.

    `own_puzzle_count` is the number of the session's `SR_ITEM` rows (the user's own blunders),
    every position, solved or not. It is derived per response (`len(surviving_sr_keys)` on a
    fresh composition, one COUNT on resume) and never persisted; it is stable across resume
    because a `drill_solves` row never changes source. The client reads it only as `=== 0`
    ("no own puzzles", Phase 263 D-12/D-13). Phase 206 D-04 rejected an `sr_puzzle_count`
    field to avoid partial-shortfall notices; that concern left with the persisted session
    flag (Phase 263 D-04), and the "no own puzzles" fact is needed without a session flag.
    """

    session_id: int | None
    session_date: datetime.date
    expires_on: datetime.date
    puzzle_count: int
    requested_count: int
    solved_count: int
    blob_pending_count: int
    puzzles: list[ComposedPuzzle]
    solved_results: list[ComposedSolvedResult]
    own_puzzle_count: int


async def get_settings(session: AsyncSession, *, user_id: int) -> TrainSettingsRow | None:
    """Return the user's train_settings row, or None if it does not exist yet.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
    """
    result = await session.execute(select(TrainSettings).where(TrainSettings.user_id == user_id))
    row = result.scalar_one_or_none()
    if row is None:
        return None
    return TrainSettingsRow(
        timezone=row.timezone,
        weekday_mask=row.weekday_mask,
        puzzles_per_session=row.puzzles_per_session,
        streak_count=row.streak_count,
        shield_level=row.shield_level,
        streak_settled_through=row.streak_settled_through,
        pool_eligible_since=row.pool_eligible_since,
        reminder_enabled=row.reminder_enabled,
        reminder_hour=row.reminder_hour,
        reminder_last_sent_on=row.reminder_last_sent_on,
        reminder_intent_at=row.reminder_intent_at,
        intro_seen_at=row.intro_seen_at,
        sr_explained_at=row.sr_explained_at,
        reveal_tour_stage=row.reveal_tour_stage,
        blunder_check_per_session=row.blunder_check_per_session,
        blunder_check_level=cast("BlunderCheckLevel | None", row.blunder_check_level),
        blunder_check_notice_from=row.blunder_check_notice_from,
        blunder_check_streak_from=row.blunder_check_streak_from,
        streak_credited_on=row.streak_credited_on,
        threat_check_per_session=row.threat_check_per_session,
        threat_check_notice_from=row.threat_check_notice_from,
        threat_check_streak_from=row.threat_check_streak_from,
        sparring_games_per_day=row.sparring_games_per_day,
        sparring_notice_from=row.sparring_notice_from,
    )


async def get_or_create_settings(session: AsyncSession, *, user_id: int) -> TrainSettingsRow:
    """Return the user's train_settings, creating a default row on first touch.

    Mirrors `user_import_settings_repository.get_or_create_settings`'s
    create-on-first-touch shape, using the defaults from
    `app.services.train_scheduler`.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
    """
    existing = await get_settings(session, user_id=user_id)
    if existing is not None:
        return existing
    stmt = pg_insert(TrainSettings).values(
        user_id=user_id,
        timezone=DEFAULT_TIMEZONE,
        weekday_mask=DEFAULT_WEEKDAY_MASK,
        puzzles_per_session=DEFAULT_PUZZLES_PER_SESSION,
        # A brand-new row's tick snapshot starts at zero/never-settled —
        # exactly the state that triggers a full-history replay on first
        # settlement. pool_eligible_since stays NULL until
        # _stamp_pool_eligibility finds real material.
        streak_count=0,
        shield_level=0,
        streak_settled_through=None,
        pool_eligible_since=None,
        # The reminder columns default through this same create-on-first-touch
        # seam, exactly like weekday_mask/puzzles_per_session.
        # reminder_last_sent_on starts NULL -- no user has ever been sent a
        # reminder yet.
        reminder_enabled=DEFAULT_REMINDER_ENABLED,
        reminder_hour=DEFAULT_REMINDER_HOUR,
        reminder_last_sent_on=None,
        # A brand-new user has never expressed install intent -- NULL, same
        # create-on-first-touch seam as every other default here.
        reminder_intent_at=None,
        # A brand-new user has never seen any onboarding stepper -- NULL
        # timestamps and tour stage 0, same create-on-first-touch seam as every
        # other default here.
        intro_seen_at=None,
        sr_explained_at=None,
        reveal_tour_stage=0,
        # D-03: a row created after the deploy gets the default blunder-check size; the other
        # four Phase 251 columns stay NULL so the row never sees the launch notice.
        blunder_check_per_session=DEFAULT_BLUNDER_CHECK_PER_SESSION,
        # Phase 282 D-02: the default Threat Check size; the notice and launch-day stamps stay
        # NULL for a row created after the launch.
        threat_check_per_session=DEFAULT_THREAT_CHECK_PER_SESSION,
        sparring_games_per_day=DEFAULT_SPARRING_GAMES_PER_DAY,
    )
    # ON CONFLICT DO NOTHING: a concurrent first-touch may have already
    # inserted the row between the get_settings check above and this insert;
    # the row's values win either way since they're the same defaults.
    stmt = stmt.on_conflict_do_nothing(index_elements=["user_id"])
    await session.execute(stmt)
    return TrainSettingsRow(
        timezone=DEFAULT_TIMEZONE,
        weekday_mask=DEFAULT_WEEKDAY_MASK,
        puzzles_per_session=DEFAULT_PUZZLES_PER_SESSION,
        streak_count=0,
        shield_level=0,
        streak_settled_through=None,
        pool_eligible_since=None,
        reminder_enabled=DEFAULT_REMINDER_ENABLED,
        reminder_hour=DEFAULT_REMINDER_HOUR,
        reminder_last_sent_on=None,
        reminder_intent_at=None,
        intro_seen_at=None,
        sr_explained_at=None,
        reveal_tour_stage=0,
        blunder_check_per_session=DEFAULT_BLUNDER_CHECK_PER_SESSION,
        blunder_check_level=None,
        blunder_check_notice_from=None,
        blunder_check_streak_from=None,
        streak_credited_on=None,
        threat_check_per_session=DEFAULT_THREAT_CHECK_PER_SESSION,
        threat_check_notice_from=None,
        threat_check_streak_from=None,
        sparring_games_per_day=DEFAULT_SPARRING_GAMES_PER_DAY,
        sparring_notice_from=None,
    )


async def upsert_settings(
    session: AsyncSession,
    *,
    user_id: int,
    timezone: str,
    weekday_mask: int,
    puzzles_per_session: int,
    reminder_enabled: bool,
    reminder_hour: int,
    reminder_intent_at: datetime.datetime | None,
    now_utc: datetime.datetime,
    blunder_check_per_session: int | None = None,
    blunder_check_level: BlunderCheckLevel | None = None,
    threat_check_per_session: int | None = None,
    sparring_games_per_day: int | None = None,
) -> TrainSettingsRow:
    """Insert or update one user's `train_settings` row (PUT /train/settings).

    `INSERT ... ON CONFLICT (user_id) DO UPDATE`, mirroring
    `user_import_settings_repository.upsert_settings`'s atomic-idempotent
    shape. The caller (Pydantic `TrainSettingsUpdate`) has already validated
    `timezone` resolves via `zoneinfo.ZoneInfo` and that `weekday_mask`/
    `puzzles_per_session` are within the table's CHECK bounds — this function
    trusts that and does no re-validation.

    Settle-before-mutate (at per-day tick granularity): settlement runs
    STRICTLY BEFORE any new value is applied, judged against the OLD mask and
    OLD timezone:

    1. `old_row = await get_or_create_settings(...)` — reading this BEFORE
       applying any new value is load-bearing. Reading it AFTER would settle
       every elapsed unsettled scheduled day against the NEW schedule
       instead of the one that was actually in force, silently
       reintroducing the retroactive re-judging a settled day must never
       suffer. A user who was inactive for several elapsed days and then
       reschedules must have those days judged by the OLD schedule.
    2. `today = local_today(old_row.timezone, now_utc)` — resolved from the
       OLD timezone, because a timezone change moves day boundaries, and the
       elapsed days being settled belong to the old frame, not the new one.
    3. `await settle_streak_snapshot(..., settings_row=old_row, today=today)`
       — the single settlement entry point, reused verbatim; no second
       settlement implementation exists here. It leaves the days off since the
       last settled day unsettled, so a caller that changes the mask runs
       `settle_for_new_schedule` next (SEED-261216-s5b).
    4. Only then is the `INSERT ... ON CONFLICT DO UPDATE` applying the new
       `timezone`/`weekday_mask`/`puzzles_per_session` issued.

    Both the settlement UPDATE (if any) and this settings UPSERT run
    sequentially on the same `AsyncSession`, inside the caller's one
    transaction — never `asyncio.gather` (CLAUDE.md) — so a failure in
    either rolls back both, and the snapshot can never advance against a
    schedule that was never persisted.

    A settings change never touches `drill_items.due_date`: item due dates are
    schedule-independent since Phase 244 (D-02), so there is nothing to re-snap
    when `weekday_mask` changes.

    `reminder_last_sent_on` is deliberately NOT a parameter here and does not
    appear in the UPSERT's `values(...)` or `set_` dict below — it is the
    reminder job's own watermark, written only by its claim UPDATE. A settings
    PUT must never move it, so this function structurally cannot write it.

    `reminder_intent_at` IS a parameter here and DOES appear in both
    `values(...)` and `set_` — the opposite access pattern from
    `reminder_last_sent_on`, since it is client-writable on every PUT (unlike
    the reminder job's own watermark, above).

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        timezone: A validated IANA timezone string.
        weekday_mask: 7-bit scheduled-day mask, 0-127.
        puzzles_per_session: Requested puzzle session size, 0-50 (0 = puzzles off).
        reminder_enabled: Whether Train reminder push notifications are on.
        reminder_hour: The local hour (0-23) reminders fire at.
        reminder_intent_at: The instant the user last expressed install
            intent, or None to clear it. Required-but-nullable at the schema
            layer — never defaulted here either.
        now_utc: The current UTC instant. Used ONLY to resolve `today` from
            the OLD (pre-mutation) timezone for the settle-before-mutate
            step — never converted against the NEW timezone being applied.
        blunder_check_per_session: The blunder-check session size, 0-30 (0 = off). None keeps the
            stored value (the PUT contract: pre-release PWA bodies omit it; it also keeps every
            pre-251 direct caller valid). When the written size differs from the stored one the
            same UPSERT clears `blunder_check_notice_from` (D-21: the launch notice's amount
            claim is stale once the user picked a size).
        threat_check_per_session: The Threat Check session size, 0-18 (0 = off). None keeps the
            stored size. A changed size clears `threat_check_notice_from` in the same UPSERT
            (Phase 282 D-19), as for blunder check.
        sparring_games_per_day: Sparring games a day, 0-3 (0 = off), by the same two rules.
        blunder_check_level: The stored level a user without rated games composes at. None keeps
            the stored value.
    """
    old_row = await get_or_create_settings(session, user_id=user_id)
    today = local_today(old_row.timezone, now_utc)
    await settle_streak_snapshot(session, user_id=user_id, settings_row=old_row, today=today)

    # None keeps the stored value; the row always exists here (get_or_create above), so the
    # resolved values are what both the INSERT clause and the UPDATE write.
    resolved_bc_size = (
        old_row.blunder_check_per_session
        if blunder_check_per_session is None
        else blunder_check_per_session
    )
    resolved_bc_level = (
        old_row.blunder_check_level if blunder_check_level is None else blunder_check_level
    )
    resolved_tc_size = (
        old_row.threat_check_per_session
        if threat_check_per_session is None
        else threat_check_per_session
    )
    resolved_sparring = (
        old_row.sparring_games_per_day if sparring_games_per_day is None else sparring_games_per_day
    )
    stmt = pg_insert(TrainSettings).values(
        user_id=user_id,
        timezone=timezone,
        weekday_mask=weekday_mask,
        puzzles_per_session=puzzles_per_session,
        blunder_check_per_session=resolved_bc_size,
        blunder_check_level=resolved_bc_level,
        threat_check_per_session=resolved_tc_size,
        sparring_games_per_day=resolved_sparring,
        reminder_enabled=reminder_enabled,
        reminder_hour=reminder_hour,
        reminder_intent_at=reminder_intent_at,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id"],
        set_={
            "timezone": stmt.excluded.timezone,
            "weekday_mask": stmt.excluded.weekday_mask,
            "puzzles_per_session": stmt.excluded.puzzles_per_session,
            # D-21: a changed blunder-check amount clears the launch notice. Evaluated in SQL
            # against the stored size (SET expressions read the pre-update row), so it cannot
            # race a concurrent write the way a Python-side compare could.
            "blunder_check_notice_from": case(
                (
                    TrainSettings.blunder_check_per_session
                    != stmt.excluded.blunder_check_per_session,
                    null(),
                ),
                else_=TrainSettings.blunder_check_notice_from,
            ),
            "blunder_check_per_session": stmt.excluded.blunder_check_per_session,
            "blunder_check_level": stmt.excluded.blunder_check_level,
            # Phase 282 D-19: a changed Threat Check amount clears its launch notice, in SQL
            # against the stored size for the same reason.
            "threat_check_notice_from": case(
                (
                    TrainSettings.threat_check_per_session
                    != stmt.excluded.threat_check_per_session,
                    null(),
                ),
                else_=TrainSettings.threat_check_notice_from,
            ),
            "threat_check_per_session": stmt.excluded.threat_check_per_session,
            "sparring_notice_from": case(
                (
                    TrainSettings.sparring_games_per_day != stmt.excluded.sparring_games_per_day,
                    null(),
                ),
                else_=TrainSettings.sparring_notice_from,
            ),
            "sparring_games_per_day": stmt.excluded.sparring_games_per_day,
            "reminder_enabled": stmt.excluded.reminder_enabled,
            "reminder_hour": stmt.excluded.reminder_hour,
            "reminder_intent_at": stmt.excluded.reminder_intent_at,
            # reminder_last_sent_on deliberately absent (see this function's
            # docstring): it is the reminder job's own watermark, never moved
            # by a settings PUT.
        },
    )
    # RETURNING: this UPDATE never touches streak_count/shield_level/
    # streak_settled_through/pool_eligible_since — the settle-before-mutate
    # step above is the only writer of those four columns in this function —
    # so read back whatever the row holds after that settlement (either the
    # brand-new insert's server defaults or an existing row's just-settled
    # snapshot) rather than fabricating a value here. reminder_last_sent_on
    # is included here too for the same reason: this UPSERT never writes it,
    # so the returned row must reflect whatever is already persisted, not a
    # fabricated value.
    # The onboarding columns (two seen timestamps and reveal_tour_stage) are
    # ALSO absent from values()/set_ above -- this UPSERT structurally cannot
    # write them (a PUT can never smuggle them in) -- so they are RETURNING'd
    # here for the identical reason reminder_last_sent_on is: the returned row
    # must reflect whatever is already persisted, never a fabricated value.
    stmt = stmt.returning(
        TrainSettings.streak_count,
        TrainSettings.shield_level,
        TrainSettings.streak_settled_through,
        TrainSettings.pool_eligible_since,
        TrainSettings.reminder_last_sent_on,
        TrainSettings.intro_seen_at,
        TrainSettings.sr_explained_at,
        TrainSettings.reveal_tour_stage,
        # The size and level are written above; the notice is read back because the UPSERT may
        # just have cleared it. The two launch-day stamps are never written here.
        TrainSettings.blunder_check_per_session,
        TrainSettings.blunder_check_level,
        TrainSettings.blunder_check_notice_from,
        TrainSettings.blunder_check_streak_from,
        TrainSettings.streak_credited_on,
        TrainSettings.threat_check_per_session,
        TrainSettings.threat_check_notice_from,
        TrainSettings.threat_check_streak_from,
        TrainSettings.sparring_games_per_day,
        TrainSettings.sparring_notice_from,
    )
    result = await session.execute(stmt)
    (
        streak_count,
        shield_level,
        streak_settled_through,
        pool_eligible_since,
        reminder_last_sent_on,
        intro_seen_at,
        sr_explained_at,
        reveal_tour_stage,
        blunder_check_per_session,
        blunder_check_level,
        blunder_check_notice_from,
        blunder_check_streak_from,
        streak_credited_on,
        stored_tc_size,
        threat_check_notice_from,
        threat_check_streak_from,
        stored_sparring,
        sparring_notice_from,
    ) = result.one()
    return TrainSettingsRow(
        timezone=timezone,
        weekday_mask=weekday_mask,
        puzzles_per_session=puzzles_per_session,
        streak_count=streak_count,
        shield_level=shield_level,
        streak_settled_through=streak_settled_through,
        pool_eligible_since=pool_eligible_since,
        reminder_enabled=reminder_enabled,
        reminder_hour=reminder_hour,
        reminder_last_sent_on=reminder_last_sent_on,
        reminder_intent_at=reminder_intent_at,
        intro_seen_at=intro_seen_at,
        sr_explained_at=sr_explained_at,
        reveal_tour_stage=reveal_tour_stage,
        blunder_check_per_session=blunder_check_per_session,
        blunder_check_level=blunder_check_level,
        blunder_check_notice_from=blunder_check_notice_from,
        blunder_check_streak_from=blunder_check_streak_from,
        streak_credited_on=streak_credited_on,
        threat_check_per_session=stored_tc_size,
        threat_check_notice_from=threat_check_notice_from,
        threat_check_streak_from=threat_check_streak_from,
        sparring_games_per_day=stored_sparring,
        sparring_notice_from=sparring_notice_from,
    )


# ---------------------------------------------------------------------------
# Progress
# ---------------------------------------------------------------------------


async def _count_drill_items_by_status(
    session: AsyncSession, *, user_id: int, status: DrillStatus
) -> int:
    """Count a user's `drill_items` rows in a given status (mastered/parked counts).

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        status: The `DrillStatus` to count.
    """
    stmt = (
        select(func.count())
        .select_from(DrillItem)
        .where(DrillItem.user_id == user_id, DrillItem.status == status)
    )
    return (await session.execute(stmt)).scalar_one()


# ---------------------------------------------------------------------------
# Archive (mastered / parked puzzle list)
# ---------------------------------------------------------------------------

#: Which `DrillStatus` each Archive list shows. ACTIVE is deliberately absent:
#: seeing a solution before the next review would defeat spaced repetition. Mastered
#: and parked puzzles never come back to be solved, so their cards show the answer.
ARCHIVE_LIST_STATUS: Final[dict[ArchiveList, DrillStatus]] = {
    "mastered": DrillStatus.MASTERED,
    "parked": DrillStatus.PARKED,
}

#: `game_flaws.severity` as the Archive's wire value (game_flaws is M+B only).
_ARCHIVE_SEVERITY: Final[dict[int, ArchiveSeverity]] = {
    _SEVERITY_INT["mistake"]: "mistake",
    _SEVERITY_INT["blunder"]: "blunder",
}


@dataclass(frozen=True)
class ArchiveItemRow:
    """One Archive row; mirrors `app.schemas.train.TrainArchiveItem` field for field."""

    game_id: int
    ply: int
    fen_after: str | None
    played_move_uci: str | None
    played_move_san: str | None
    best_move: str | None
    reply_move: str | None
    allowed_tactic_motif: TacticMotif | None
    allowed_tactic_depth: int | None
    missed_tactic_motif: TacticMotif | None
    missed_tactic_depth: int | None
    severity: ArchiveSeverity | None
    facepalm_score: float | None
    facepalm_type: FacepalmType | None
    type_line: TypeLine | None
    user_color: Literal["white", "black"]
    last_solved_at: datetime.datetime | None
    fail_count: int
    white_username: str | None
    black_username: str | None
    white_rating: int | None
    black_rating: int | None
    played_at: datetime.datetime | None
    time_control_bucket: TimeControlBucket | None
    time_control_str: str | None


@dataclass(frozen=True)
class ArchivePage:
    """One page of Archive rows plus the unpaged total for the chosen list."""

    rows: list[ArchiveItemRow]
    total: int


def _archive_page_stmt(
    *, user_id: int, status: DrillStatus, limit: int, offset: int
) -> Select[Any]:
    """Build the Archive page query: sort and page first, join `games` after.

    Evicted items stay listed per D-14, so `game_flaws` is an OUTER join on its
    primary key: it cannot drop or multiply rows, and an evicted item's severity
    and tactic columns are null.

    The card draws what the Flaw card draws (Phase 279 D-04): three `game_positions`
    rows are LEFT JOIN LATERAL lookups on their primary key, ply - 1 for the decided-lost gate of
    the tactic slots, ply for the best move, ply + 1 for the opponent's reply. The facepalm
    score and type are the Flaws tab's expressions over the `game_flaws` row; the two `pv`
    columns and the material columns feed the blunder's type line.
    """
    # Deliberately ONE grouped scan: `drill_solves` has no user or game index, so
    # a correlated per-item subquery would be one full scan per item.
    last_solve = (
        select(
            DrillSolve.game_id,
            DrillSolve.ply,
            func.max(DrillSolve.solved_at).label("last_solved_at"),
        )
        .where(
            DrillSolve.user_id == user_id,
            DrillSolve.source == DrillSource.SR_ITEM,
            DrillSolve.solved_at.is_not(None),
        )
        .group_by(DrillSolve.game_id, DrillSolve.ply)
        .subquery("last_solve")
    )
    order_by = (
        last_solve.c.last_solved_at.desc().nulls_last(),
        DrillItem.game_id.desc(),
        DrillItem.ply.desc(),
    )
    # Sorting and paging happen BEFORE `games` is joined, so `pgn` is read only
    # for the page's rows.
    page = (
        select(
            DrillItem.game_id,
            DrillItem.ply,
            DrillItem.fail_count,
            last_solve.c.last_solved_at,
        )
        .outerjoin(
            last_solve,
            and_(last_solve.c.game_id == DrillItem.game_id, last_solve.c.ply == DrillItem.ply),
        )
        .where(DrillItem.user_id == user_id, DrillItem.status == status)
        .order_by(*order_by)
        .limit(limit)
        .offset(offset)
        .subquery("page")
    )

    def position_lateral(name: str, ply_offset: int) -> type[GamePosition]:
        # LATERAL ... LIMIT 1, not a plain outer join (Phase 279 review): `ply + k` is no
        # merge key, and with a plain join the planner may scan the user's whole
        # game_positions slice per alias, as on the Flaws tab before
        # library_repository._flaw_position_lateral. LIMIT 1 is free on the primary key.
        sub = (
            select(GamePosition)
            .where(
                GamePosition.user_id == user_id,
                GamePosition.game_id == page.c.game_id,
                GamePosition.ply == page.c.ply + ply_offset,
            )
            .limit(1)
            .lateral(name)
        )
        return aliased(GamePosition, sub, name=name)

    pos_before = position_lateral("archive_pos_before", -1)
    pos_at = position_lateral("archive_pos_at", 0)
    pos_after = position_lateral("archive_pos_after", 1)

    # The inner join cannot drop rows: drill_items.game_id is ON DELETE CASCADE.
    return (
        select(
            page.c.game_id,
            page.c.ply,
            page.c.fail_count,
            page.c.last_solved_at,
            Game.pgn,
            Game.user_color,
            Game.white_username,
            Game.black_username,
            Game.white_rating,
            Game.black_rating,
            Game.played_at,
            Game.time_control_bucket,
            Game.time_control_str,
            GameFlaw.severity,
            GameFlaw.allowed_tactic_motif,
            GameFlaw.allowed_tactic_confidence,
            GameFlaw.allowed_tactic_depth,
            GameFlaw.missed_tactic_motif,
            GameFlaw.missed_tactic_confidence,
            GameFlaw.missed_tactic_depth,
            GameFlaw.material_loss,
            GameFlaw.material_missed,
            facepalm_expr(FACEPALM_LIBRARY_LAMBDA).label("facepalm_score"),
            # Not labelled `t`: Row.t is a deprecated SQLAlchemy Row attribute.
            facepalm_type_expr().label("facepalm_type"),
            pos_before.eval_cp.label("eval_cp_before"),
            pos_before.eval_mate.label("eval_mate_before"),
            pos_at.ply.label("at_ply"),
            pos_at.best_move.label("best_move"),
            pos_at.pv.label("best_line_pv"),
            reply_move_expr(pos_after).label("reply_move"),
            pos_after.pv.label("refutation_pv"),
        )
        .select_from(page)
        .join(Game, Game.id == page.c.game_id)
        .outerjoin(
            GameFlaw,
            and_(
                GameFlaw.user_id == user_id,
                GameFlaw.game_id == page.c.game_id,
                GameFlaw.ply == page.c.ply,
            ),
        )
        .outerjoin(pos_before, true())
        .outerjoin(pos_at, true())
        .outerjoin(pos_after, true())
        .order_by(
            page.c.last_solved_at.desc().nulls_last(),
            page.c.game_id.desc(),
            page.c.ply.desc(),
        )
    )


@dataclass(frozen=True)
class _ArchiveFacepalm:
    score: float | None
    facepalm_type: FacepalmType | None
    type_line: TypeLine | None


_NO_FACEPALM: Final = _ArchiveFacepalm(score=None, facepalm_type=None, type_line=None)


def _archive_facepalm(row: Any) -> _ArchiveFacepalm:
    """The facepalm badge of one Archive row, as the Flaw card gets it.

    Only a scored blunder has one: the score is a blunder's (the Flaw card shows it on
    blunders only), and an evicted puzzle has no `game_flaws` row to score. The type is
    nulled with the score, as on the Flaws tab (257 D-08). The type line is replayed by
    the Train reveal's rule (`stored_type_line`); no position row at the flaw ply means
    no facts, so no line.
    """
    if row.severity != _SEVERITY_INT["blunder"] or row.facepalm_score is None:
        return _NO_FACEPALM
    type_line = (
        None
        if row.at_ply is None
        else stored_type_line(
            row.pgn,
            row.ply,
            loss=row.material_loss,
            missed=row.material_missed,
            refutation_pv=row.refutation_pv,
            best_line=row.best_line_pv or row.best_move,
        )
    )
    return _ArchiveFacepalm(
        score=float(row.facepalm_score),
        facepalm_type=facepalm_type_from_sql(row.facepalm_type),
        type_line=type_line,
    )


async def get_archive_page(
    session: AsyncSession,
    *,
    user_id: int,
    list_name: ArchiveList,
    limit: int,
    offset: int,
) -> ArchivePage:
    """Return one page of the user's mastered or parked puzzles, newest solve first.

    Sort: latest SR_ITEM solve of this user DESC NULLS LAST, then game_id DESC,
    then ply DESC (D-13). Rows and `total` come from one function so a single
    place owns the "list equals toggle count" invariant.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        list_name: `mastered` or `parked`; ACTIVE cannot be requested.
        limit: Page size.
        offset: Rows to skip.
    """
    status = ARCHIVE_LIST_STATUS[list_name]
    result = await session.execute(
        _archive_page_stmt(user_id=user_id, status=status, limit=limit, offset=offset)
    )
    rows: list[ArchiveItemRow] = []
    for row in result.all():
        # Unlike `load_session_puzzles`, which drops a puzzle whose position cannot
        # be rebuilt, an unreplayable PGN keeps its row here with a null fen: dropping
        # it would make the list shorter than the count and drift the page math.
        replay = replay_at_ply(row.pgn, row.ply)
        # The same gate as the Train reveal and the unfiltered Flaws tab; an evicted
        # item's tactic columns are null, so both slots are too.
        slots = visible_tactic_slots(
            row, eval_cp_before=row.eval_cp_before, eval_mate_before=row.eval_mate_before
        )
        facepalm = _archive_facepalm(row)
        rows.append(
            ArchiveItemRow(
                game_id=row.game_id,
                ply=row.ply,
                fen_after=replay.fen_after if replay is not None else None,
                played_move_uci=replay.next_move_uci if replay is not None else None,
                played_move_san=replay.next_move_san if replay is not None else None,
                best_move=row.best_move,
                reply_move=row.reply_move,
                allowed_tactic_motif=slots.allowed.motif if slots.allowed else None,
                allowed_tactic_depth=slots.allowed.depth if slots.allowed else None,
                missed_tactic_motif=slots.missed.motif if slots.missed else None,
                missed_tactic_depth=slots.missed.depth if slots.missed else None,
                severity=_ARCHIVE_SEVERITY[row.severity] if row.severity is not None else None,
                facepalm_score=facepalm.score,
                facepalm_type=facepalm.facepalm_type,
                type_line=facepalm.type_line,
                user_color=cast(Literal["white", "black"], row.user_color),
                last_solved_at=row.last_solved_at,
                fail_count=row.fail_count,
                white_username=row.white_username,
                black_username=row.black_username,
                white_rating=row.white_rating,
                black_rating=row.black_rating,
                played_at=row.played_at,
                time_control_bucket=cast(TimeControlBucket | None, row.time_control_bucket),
                time_control_str=row.time_control_str,
            )
        )
    # Sequential on the same session: never asyncio.gather on one AsyncSession.
    total = await _count_drill_items_by_status(session, user_id=user_id, status=status)
    return ArchivePage(rows=rows, total=total)


# A mode row's state on the Today card (Phase 251 D-09). Mirrors `app.schemas.train.TrainModeState`.
ModeState = Literal["pending", "in_progress", "done", "off"]


@dataclass(frozen=True)
class ModeProgress:
    """One mode's row: mirrors `app.schemas.train.TrainModeProgress`."""

    size: int
    state: ModeState
    remaining: int
    pending: int
    first_session_done: bool


@dataclass(frozen=True)
class BlunderCheckModeProgress(ModeProgress):
    """The blunder-check row: mirrors `app.schemas.train.TrainBlunderCheckModeProgress`."""

    points_today: int
    has_rated_games: bool
    needs_level: bool


@dataclass(frozen=True)
class ThreatCheckModeProgress(ModeProgress):
    """The Threat Check row: mirrors `app.schemas.train.TrainThreatCheckModeProgress`."""

    points_today: int


@dataclass(frozen=True)
class SparringModeProgress(ModeProgress):
    """The Sparring row: mirrors `app.schemas.train.TrainSparringModeProgress`."""

    points_today: int
    games_counted: int
    slots_used: int


@dataclass(frozen=True)
class ModesProgress:
    """The four modes' rows: mirrors `app.schemas.train.TrainModesProgress`."""

    puzzles: ModeProgress
    blunder_check: BlunderCheckModeProgress
    threat_check: ThreatCheckModeProgress
    sparring: SparringModeProgress


@dataclass(frozen=True)
class ProgressSnapshot:
    """Internal dataclass mirroring `app.schemas.train.TrainProgressResponse`.

    `session_streak_count` counts completed scheduled-day sessions.
    `shield_level` is the plain 0-`SHIELD_CAP` persisted value, always current.
    `streak_reset_notice` is derived from the resulting state, so it survives a
    page reload. `badge_visible` is a display hint only — it gates no
    server-side authorization; the badge's own number still comes from
    `waiting_count`. `modes`, `day_complete`, `pending_count` and
    `blunder_check_notice` are the Phase 251 two-mode read model; Phase 282 adds the third
    mode's row and `threat_check_notice`.
    """

    session_streak_count: int
    shield_level: int
    current_week_completed: int
    current_week_required: int | None
    streak_reset_notice: bool
    mastered_count: int
    parked_count: int
    waiting_count: int
    pool_state: Literal["no_material", "exhausted", "available"]
    next_due_date: datetime.date | None
    badge_visible: bool
    modes: ModesProgress
    day_complete: bool
    pending_count: int
    blunder_check_notice: bool
    threat_check_notice: bool
    sparring_notice: bool


async def _material_flags(session: AsyncSession, *, user_id: int) -> tuple[bool, bool]:
    """Return `(has_drill_items, has_pool_candidates)` — the two EXISTS
    signals `_pool_state` already needed, factored out so `get_progress` can
    also use them (resolved exactly once per request) to decide whether to
    stamp the `pool_eligible_since` watermark.

    `blob_pending_count > 0` alone is deliberately EXCLUDED from "qualifying
    material": a blunder still awaiting tier-4 analysis has no answer key
    yet, so it is not yet drillable.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
    """
    has_drill_items = (
        await session.execute(
            select(select(DrillItem.user_id).where(DrillItem.user_id == user_id).exists())
        )
    ).scalar_one()
    has_pool_candidates = (
        await session.execute(select(pool_entry_stmt(user_id).exists()))
    ).scalar_one()
    return has_drill_items, has_pool_candidates


async def _stamp_pool_eligibility(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    today: datetime.date,
    has_material: bool,
) -> datetime.date | None:
    """Stamp the eligibility watermark once, the first time qualifying
    material is observed; never overwrite an existing one.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        settings_row: The user's current `TrainSettingsRow`.
        today: The local calendar day (from `local_today`).
        has_material: `has_drill_items OR has_pool_candidates` from
            `_material_flags`, resolved once by the caller. Both callers also
            OR in `blunder_check_per_session > 0` (Phase 251): blunder check
            always has foreign supply, so a user with it on has material from
            day one. A caller composing a session calls again with `True`
            once a session row is written: a foreign-blunder-only session is
            a real, completable session, so the eligibility floor `tick_days`
            reads must exist for a user with no own puzzles too (Phase 263).

    Returns:
        `settings_row.pool_eligible_since` unchanged when already set;
        `today` when it was NULL and `has_material` is True (the SAME
        request's tick machine gets a usable floor immediately, rather than
        waiting for the next read); `None` when it was NULL and there is
        still no material.
    """
    if settings_row.pool_eligible_since is not None:
        return settings_row.pool_eligible_since
    if not has_material:
        return None
    # Guarded on IS NULL: a concurrent stamp from another request racing
    # this one is harmless — both would write the same `today` (or the
    # slower one is simply a no-op UPDATE matching zero rows).
    await session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == user_id, TrainSettings.pool_eligible_since.is_(None))
        .values(pool_eligible_since=today)
    )
    return today


# The step->column lookup for `stamp_onboarding_step`. A fixed dict, never a
# string interpolated into SQL and never `getattr` on a request-supplied name.
# Typed `Any` because `ty` does not recognise `InstrumentedAttribute` as a
# `ColumnElement` subtype, mirroring `app/repositories/query_utils.py`'s
# documented widening for the same reason.
_ONBOARDING_COLUMNS: dict[OnboardingStep, Any] = {
    "intro": TrainSettings.intro_seen_at,
    "sr_explained": TrainSettings.sr_explained_at,
}

# The step->target-stage lookup for the reveal-tour steps. Same fixed-dict
# rule as `_ONBOARDING_COLUMNS` above: never `getattr`, never SQL
# interpolation. Together the two dicts partition `OnboardingStep` (pinned by
# a test): a step is either a timestamp step or a tour-stage step.
_REVEAL_TOUR_TARGET_STAGE: dict[OnboardingStep, int] = {
    "reveal_tour_1": 1,
    "reveal_tour_2": 2,
    "reveal_tour_3": 3,
}


async def _advance_reveal_tour_stage(
    session: AsyncSession, *, user_id: int, target_stage: int
) -> None:
    """Advance `reveal_tour_stage` to `target_stage`, forward-only.

    Guarded on `reveal_tour_stage == target_stage - 1`: the stage moves to N
    only from N-1, so a replayed POST, a concurrent duplicate and an
    out-of-order POST all match zero rows and leave the stage unchanged. Same
    first-write-wins spirit as the `IS NULL` guard on the timestamp steps.
    """
    await session.execute(
        update(TrainSettings)
        .where(
            TrainSettings.user_id == user_id,
            TrainSettings.reveal_tour_stage == target_stage - 1,
        )
        .values(reveal_tour_stage=target_stage)
    )


async def stamp_onboarding_step(
    session: AsyncSession, *, user_id: int, step: OnboardingStep, now_utc: datetime.datetime
) -> TrainSettingsRow:
    """Record completion of one onboarding step, forward-only and
    idempotent; never overwrite earlier progress.

    `intro` / `sr_explained` stamp their seen-timestamp first-write-wins.
    `reveal_tour_N` advances `reveal_tour_stage` to N only from N-1, so a
    replayed or out-of-order POST is a no-op and the stage never moves
    backwards. Mirrors `_stamp_pool_eligibility`'s "stamp once, never
    overwrite" shape. `get_or_create_settings` runs first so a user who has
    never touched Train still gets a row before the UPDATE.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        step: The `Literal` step name (validated by FastAPI at the path-
            parameter boundary before this function is ever called).
        now_utc: The current UTC instant. Never `datetime.now()` (the caller
            takes it from the `dev_now_utc` dependency). Unused by the tour
            steps (the stage carries no timestamp).

    Returns:
        The refreshed `TrainSettingsRow` -- unchanged on a replayed POST.
    """
    await get_or_create_settings(session, user_id=user_id)
    target_stage = _REVEAL_TOUR_TARGET_STAGE.get(step)
    if target_stage is not None:
        await _advance_reveal_tour_stage(session, user_id=user_id, target_stage=target_stage)
    else:
        column = _ONBOARDING_COLUMNS[step]
        # Guarded on IS NULL: a replayed POST (or a concurrent one racing this
        # one) can never move an already-stamped timestamp -- the same
        # first-write-wins shape as `_stamp_pool_eligibility`'s guarded UPDATE.
        await session.execute(
            update(TrainSettings)
            .where(TrainSettings.user_id == user_id, column.is_(None))
            .values({column: now_utc})
        )
    refreshed = await get_settings(session, user_id=user_id)
    assert refreshed is not None  # get_or_create_settings above guarantees the row exists.
    return refreshed


async def complete_days_for(session: AsyncSession, *, user_id: int) -> list[datetime.date]:
    """Every local day that is complete for the streak (282 D-30), feeding `tick_days`.

    Reads the dates of the user's completed puzzle, blunder-check and Threat Check sessions and of
    the Sparring games that reached their day's goal (Phase 288 D7)
    (sequential awaits, never `asyncio.gather`) and keeps the days for which `day_is_complete`
    holds: any one mode done. The sizes and the per-mode launch days no longer enter the rule
    (they did under the every-mode rule of 251 D-02 / 282 D-19).

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
    """
    puzzle_days = {
        row[0]
        for row in (
            await session.execute(
                select(DrillSession.session_date).where(
                    DrillSession.user_id == user_id, DrillSession.status == "completed"
                )
            )
        ).all()
    }
    bc_days = {
        row[0]
        for row in (
            await session.execute(
                select(BlunderCheckSession.session_date).where(
                    BlunderCheckSession.user_id == user_id,
                    BlunderCheckSession.status == "completed",
                )
            )
        ).all()
    }
    tc_days = {
        row[0]
        for row in (
            await session.execute(
                select(ThreatCheckSession.session_date).where(
                    ThreatCheckSession.user_id == user_id,
                    ThreatCheckSession.status == "completed",
                )
            )
        ).all()
    }
    sparring_days = {
        row[0]
        for row in (
            await session.execute(
                select(SparringGame.session_date).where(
                    SparringGame.user_id == user_id, SparringGame.completes_day
                )
            )
        ).all()
    }
    return sorted(
        day
        for day in puzzle_days | bc_days | tc_days | sparring_days
        if day_is_complete(
            puzzles_done=day in puzzle_days,
            bc_done=day in bc_days,
            tc_done=day in tc_days,
            sparring_done=day in sparring_days,
        )
    )


async def completed_sessions_on(session: AsyncSession, *, user_id: int, day: datetime.date) -> int:
    """How many sessions of any mode the user completed on local day `day` (four counts).

    `apply_day_completion` credits a day only on its FIRST completed session (282 D-30).

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        day: The local day to count.
    """
    total = 0
    for model in (DrillSession, BlunderCheckSession, ThreatCheckSession):
        total += (
            await session.execute(
                select(func.count())
                .select_from(model)
                .where(
                    model.user_id == user_id,
                    model.session_date == day,
                    model.status == "completed",
                )
            )
        ).scalar_one()
    # Sparring's day is done with the one game that reached the goal, however many are played.
    return total + int(await _sparring_day_done(session, user_id=user_id, day=day))


async def _sparring_day_done(session: AsyncSession, *, user_id: int, day: datetime.date) -> bool:
    return (
        await session.execute(
            select(
                select(SparringGame.id)
                .where(
                    SparringGame.user_id == user_id,
                    SparringGame.session_date == day,
                    SparringGame.completes_day,
                )
                .exists()
            )
        )
    ).scalar_one()


async def day_complete_on(session: AsyncSession, *, user_id: int, day: datetime.date) -> bool:
    """The same rule as `complete_days_for` for one day (four EXISTS reads).

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        day: The local day to test.
    """
    puzzles_done = (
        await session.execute(
            select(
                select(DrillSession.id)
                .where(
                    DrillSession.user_id == user_id,
                    DrillSession.session_date == day,
                    DrillSession.status == "completed",
                )
                .exists()
            )
        )
    ).scalar_one()
    bc_done = (
        await session.execute(
            select(
                select(BlunderCheckSession.id)
                .where(
                    BlunderCheckSession.user_id == user_id,
                    BlunderCheckSession.session_date == day,
                    BlunderCheckSession.status == "completed",
                )
                .exists()
            )
        )
    ).scalar_one()
    tc_done = (
        await session.execute(
            select(
                select(ThreatCheckSession.id)
                .where(
                    ThreatCheckSession.user_id == user_id,
                    ThreatCheckSession.session_date == day,
                    ThreatCheckSession.status == "completed",
                )
                .exists()
            )
        )
    ).scalar_one()
    sparring_done = await _sparring_day_done(session, user_id=user_id, day=day)
    return day_is_complete(
        puzzles_done=puzzles_done, bc_done=bc_done, tc_done=tc_done, sparring_done=sparring_done
    )


async def settle_streak_snapshot(
    session: AsyncSession, *, user_id: int, settings_row: TrainSettingsRow, today: datetime.date
) -> TickView:
    """Advance the per-day tick snapshot over every elapsed scheduled day and
    persist the advance.

    THE SINGLE settlement entry point, shared by `GET /train/progress` (here)
    and `PUT /train/settings` (settle-before-mutate). Reads the user's complete
    days (`complete_days_for`: the any-mode rule of 282 D-30 over completed
    puzzle, blunder-check and Threat Check sessions, order-insensitive — `tick_days` buckets
    internally), builds the input
    `TickSnapshot` from `settings_row`'s three snapshot fields, calls
    `tick_days` (passing `settings_row.pool_eligible_since` as the eligibility
    watermark), and persists the advanced snapshot IF AND ONLY IF
    `view.changed` is True.

    This is a read endpoint that writes, so it is documented plainly here:
    the write is a **compare-and-set UPDATE** guarded on the settlement
    boundary strictly advancing (`streak_settled_through IS NULL OR <
    new_settled_through`). Two concurrent callers that both settle the same
    days compute identical results from the same input snapshot, so a
    duplicate write is harmless — the guard exists only to stop a slower
    request from writing an OLDER boundary over a newer one.
    `streak_settled_through` therefore only ever moves forward, and a call
    with `changed=False` issues no statement at all.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        settings_row: The user's current `TrainSettingsRow` (already
            resolved via `get_or_create_settings`, and — for `get_progress`'s
            caller — already carrying a just-stamped `pool_eligible_since`
            from `_stamp_pool_eligibility` in the SAME transaction).
        today: The local calendar day (from `local_today`).
    """
    completed_session_dates = await complete_days_for(session, user_id=user_id)

    snapshot = TickSnapshot(
        streak_count=settings_row.streak_count,
        shield_level=settings_row.shield_level,
        settled_through=settings_row.streak_settled_through,
    )
    view = tick_days(
        snapshot,
        completed_session_dates,
        weekday_mask=settings_row.weekday_mask,
        today=today,
        pool_eligible_since=settings_row.pool_eligible_since,
    )

    if view.changed:
        await _store_snapshot(session, user_id=user_id, settled=view.settled)

    return view


async def _store_snapshot(session: AsyncSession, *, user_id: int, settled: TickSnapshot) -> None:
    """Persist an advanced snapshot: the compare-and-set UPDATE of `settle_streak_snapshot`."""
    await session.execute(
        update(TrainSettings)
        .where(
            TrainSettings.user_id == user_id,
            or_(
                TrainSettings.streak_settled_through.is_(None),
                TrainSettings.streak_settled_through < settled.settled_through,
            ),
        )
        .values(
            streak_count=settled.streak_count,
            shield_level=settled.shield_level,
            streak_settled_through=settled.settled_through,
        )
    )


async def settle_for_new_schedule(
    session: AsyncSession,
    *,
    user_id: int,
    old_row: TrainSettingsRow,
    settings_row: TrainSettingsRow,
    today_counted: bool,
    now_utc: datetime.datetime,
) -> None:
    """Settle the days lived under the old weekday mask once a save has replaced it
    (SEED-261216-s5b, see `settle_before_schedule_change`).

    Runs up to yesterday in the new timezone: a save that also moves it back a day leaves the day
    the user is in open, and one that moves it ahead settles the day that is over with it. Runs up
    to today when today's training is credited already: the new schedule may contain today, and
    tomorrow's walk would credit the same training again.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        old_row: The settings as they were before the save (its mask and timezone).
        settings_row: The settings as stored by the save (its snapshot and timezone).
        today_counted: Whether today (old timezone) was complete before this save. Not read from
            `streak_credited_on`: that holds one date, and finishing an earlier day's session
            later today overwrites it.
        now_utc: The current UTC instant.
    """
    through = local_today(settings_row.timezone, now_utc) - datetime.timedelta(days=1)
    if today_counted:
        through = max(through, local_today(old_row.timezone, now_utc))
    snapshot = TickSnapshot(
        streak_count=settings_row.streak_count,
        shield_level=settings_row.shield_level,
        settled_through=settings_row.streak_settled_through,
    )
    settled = settle_before_schedule_change(
        snapshot,
        await complete_days_for(session, user_id=user_id),
        weekday_mask=old_row.weekday_mask,
        through=through,
        pool_eligible_since=settings_row.pool_eligible_since,
    )
    if settled != snapshot:
        await _store_snapshot(session, user_id=user_id, settled=settled)


async def _completed_session_exists(
    session: AsyncSession, *, user_id: int
) -> tuple[bool, bool, bool]:
    """`(puzzles, blunder_check, threat_check)`: whether any session of each mode ever completed
    (D-10, D-19).

    Three sequential EXISTS reads, no new column: the flag drives the How it works auto-collapse
    and the pitch line, and a completed row is exactly "the user finished this mode once".
    """
    puzzles = (
        await session.execute(
            select(
                select(DrillSession.id)
                .where(DrillSession.user_id == user_id, DrillSession.status == "completed")
                .exists()
            )
        )
    ).scalar_one()
    blunder_check = (
        await session.execute(
            select(
                select(BlunderCheckSession.id)
                .where(
                    BlunderCheckSession.user_id == user_id,
                    BlunderCheckSession.status == "completed",
                )
                .exists()
            )
        )
    ).scalar_one()
    threat_check = await threat_check_repository.has_completed_session(session, user_id=user_id)
    return puzzles, blunder_check, threat_check


async def _open_session_has_solves(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> bool:
    """Whether the user's open, unexpired puzzle session has at least one solved puzzle.

    An expired-but-still-open row is treated as absent (read-only, like the waiting count).
    """
    open_session = await open_session_for_user(session, user_id=user_id)
    if open_session is None or is_session_expired(open_session.expires_on, today):
        return False
    solved_count = (
        await session.execute(
            select(func.count())
            .select_from(DrillSolve)
            .where(DrillSolve.session_id == open_session.id, DrillSolve.solved_at.isnot(None))
        )
    ).scalar_one()
    return solved_count > 0


async def _puzzles_mode_progress(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    today: datetime.date,
    waiting_count: int,
    badge_visible: bool,
    first_session_done: bool,
) -> ModeProgress:
    """The puzzles row (D-09): off at size 0, done after today's session, in_progress once a
    puzzle is solved in the open session, else pending.

    `remaining` is the existing `waiting_count`; `pending` keeps the nav badge's semantics
    (`waiting_count` only when `badge_visible`).
    """
    size = settings_row.puzzles_per_session
    state: ModeState = "pending"
    if size == 0:
        state = "off"
    elif await completed_session_in_window(session, user_id=user_id, today=today) is not None:
        state = "done"
    elif await _open_session_has_solves(session, user_id=user_id, today=today):
        state = "in_progress"
    return ModeProgress(
        size=size,
        state=state,
        remaining=waiting_count,
        pending=waiting_count if badge_visible else 0,
        first_session_done=first_session_done,
    )


@dataclass(frozen=True)
class _BlunderCheckSessionState:
    """The session-derived part of the blunder-check row."""

    state: ModeState
    remaining: int
    pending: int
    points_today: int


async def _blunder_check_session_state(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    today: datetime.date,
) -> _BlunderCheckSessionState:
    """State, remaining, badge contribution and points of the blunder-check row (D-09, D-13).

    Off at size 0; done when a completed session is still in its window (its points are the
    summed window scores); in_progress or pending from an open unexpired session (expired rows
    are treated as absent, read-only like the waiting count); otherwise pending with the whole
    size remaining. `pending` is the badge contribution: the remaining count when today is
    scheduled or an unexpired session is open, else 0.
    """
    size = settings_row.blunder_check_per_session
    if size == 0:
        return _BlunderCheckSessionState(state="off", remaining=0, pending=0, points_today=0)
    completed = await blunder_check_repository.completed_session_in_window(
        session, user_id=user_id, today=today
    )
    if completed is not None:
        points = sum(window.points_scored for window in completed.windows)
        return _BlunderCheckSessionState(state="done", remaining=0, pending=0, points_today=points)
    open_progress = await blunder_check_repository.open_session_progress(
        session, user_id=user_id, today=today
    )
    if open_progress is None:
        pending = size if is_scheduled_day(today, settings_row.weekday_mask) else 0
        return _BlunderCheckSessionState(
            state="pending", remaining=size, pending=pending, points_today=0
        )
    ended = sum(1 for window in open_progress.windows if window.outcome is not None)
    if open_progress.pending_better_move_position is not None:
        # Bug fix (SEED-261216-s5b): the session is completed by its last better move, so a window
        # that still waits for one is left to do. Counted as done, the last one left the badge at
        # 0 while the day was still open.
        ended -= 1
    started = any(window.started_at is not None for window in open_progress.windows)
    remaining = open_progress.window_count - ended
    return _BlunderCheckSessionState(
        state="in_progress" if started else "pending",
        remaining=remaining,
        pending=remaining,
        points_today=0,
    )


async def _blunder_check_mode_progress(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    today: datetime.date,
    first_session_done: bool,
) -> BlunderCheckModeProgress:
    """The blunder-check row: the session state plus the level step flags (D-17, D-20).

    `has_rated_games` is a limit-1 read of the rated-human-games source the level derivation
    uses; `needs_level` is true only with neither rated games nor a stored level, so the
    client shows the level step exactly once.
    """
    state = await _blunder_check_session_state(
        session, user_id=user_id, settings_row=settings_row, today=today
    )
    has_rated_games = bool(
        await blunder_check_repository.recent_rated_games(session, user_id=user_id, limit=1)
    )
    return BlunderCheckModeProgress(
        size=settings_row.blunder_check_per_session,
        state=state.state,
        remaining=state.remaining,
        pending=state.pending,
        first_session_done=first_session_done,
        points_today=state.points_today,
        has_rated_games=has_rated_games,
        needs_level=not has_rated_games and settings_row.blunder_check_level is None,
    )


async def _threat_check_mode_progress(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    today: datetime.date,
    first_session_done: bool,
) -> ThreatCheckModeProgress:
    """The Threat Check row (Phase 282 D-15, D-19), by the rules of the blunder-check row.

    Off at size 0; done when a completed session is still in its window (its points are the
    summed window scores); in_progress or pending from an open session of a day that has not
    passed (an expired row reads as absent, read-only); otherwise pending with the whole size
    remaining. `pending` is the badge contribution: the remaining count when today is scheduled
    or a session is open, else 0.
    """
    size = settings_row.threat_check_per_session

    def row(state: ModeState, remaining: int, pending: int, points: int) -> ThreatCheckModeProgress:
        return ThreatCheckModeProgress(
            size=size,
            state=state,
            remaining=remaining,
            pending=pending,
            first_session_done=first_session_done,
            points_today=points,
        )

    if size == 0:
        return row("off", 0, 0, 0)
    completed = await threat_check_repository.completed_session_in_window(
        session, user_id=user_id, today=today
    )
    if completed is not None:
        slots = await threat_check_repository.session_windows(session, session_id=completed.id)
        # Ended windows only, as the result and the boards count them.
        points = sum(slot.points_scored for slot in slots if slot.outcome is not None)
        return row("done", 0, 0, points)
    open_header = await threat_check_repository.open_session_in_window(
        session, user_id=user_id, today=today
    )
    if open_header is None:
        pending = size if is_scheduled_day(today, settings_row.weekday_mask) else 0
        return row("pending", size, pending, 0)
    slots = await threat_check_repository.session_windows(session, session_id=open_header.id)
    # D-33: a sequence waiting for its better move is still to be finished, as the drill sees it.
    better_moves = await threat_check_repository.pending_better_moves(
        session, session_id=open_header.id
    )
    remaining = sum(1 for slot in slots if slot.outcome is None or slot.id in better_moves)
    started = any(slot.started_at is not None for slot in slots)
    return row("in_progress" if started else "pending", remaining, remaining, 0)


async def _threat_check_notice_visible(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    now_utc: datetime.datetime,
) -> bool:
    """Whether the one-time "Threat Check is now a Train mode" notice shows (Phase 282 D-19).

    The twin of `_launch_notice_visible`: true only for a row stamped at launch, within
    `THREAT_CHECK_NOTICE_DAYS` of the stamp, with no Threat Check session completed since.
    Derived on read. New users and guests carry a NULL stamp; a dismissal and a size change
    null it.
    """
    stamp = settings_row.threat_check_notice_from
    if stamp is None:
        return False
    if now_utc >= stamp + datetime.timedelta(days=THREAT_CHECK_NOTICE_DAYS):
        return False
    completed_since = (
        await session.execute(
            select(
                select(ThreatCheckSession.id)
                .where(
                    ThreatCheckSession.user_id == user_id,
                    ThreatCheckSession.status == "completed",
                    ThreatCheckSession.completed_at >= stamp,
                )
                .exists()
            )
        )
    ).scalar_one()
    return not completed_since


async def _sparring_mode_progress(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    today: datetime.date,
) -> SparringModeProgress:
    """The Sparring row (Phase 288 D7), counted in games of the local day.

    Done once the day is complete, also after the goal was raised: then another game can be
    started, but nothing is left to do. A day whose slots are used up without reaching the goal
    (games resigned early or left) has nothing left to do either, so it asks for nothing.
    """
    size = settings_row.sparring_games_per_day
    counted = await sparring_repository.counted_games(session, user_id=user_id, day=today)
    slots_used = await sparring_repository.slots_used(
        session, user_id=user_id, day=today, goal=size
    )
    done = any(game.completes_day for game in counted)
    slots_left = max(0, size - slots_used)
    remaining = 0 if done else min(slots_left, max(0, size - len(counted)))
    state: ModeState = "pending"
    if size == 0:
        state = "off"
    elif done:
        state = "done"
    elif slots_used > 0:
        state = "in_progress"
    return SparringModeProgress(
        size=size,
        state=state,
        remaining=remaining,
        pending=remaining if is_scheduled_day(today, settings_row.weekday_mask) else 0,
        first_session_done=await sparring_repository.has_finished_game(session, user_id=user_id),
        points_today=await sparring_repository.day_points(session, user_id=user_id, day=today),
        games_counted=len(counted),
        slots_used=slots_used,
    )


async def _sparring_notice_visible(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    now_utc: datetime.datetime,
) -> bool:
    """Whether the one-time "Sparring is here" notice shows: by the rules of the notices of the
    other modes, with a finished game in place of a completed session."""
    stamp = settings_row.sparring_notice_from
    if stamp is None or now_utc >= stamp + datetime.timedelta(days=SPARRING_NOTICE_DAYS):
        return False
    return not await sparring_repository.has_finished_game(session, user_id=user_id, since=stamp)


async def dismiss_sparring_notice(session: AsyncSession, *, user_id: int) -> None:
    """Clear the caller's Sparring launch notice. Idempotent; caller commits."""
    await session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == user_id)
        .values(sparring_notice_from=None)
    )


async def dismiss_threat_check_notice(session: AsyncSession, *, user_id: int) -> None:
    """Clear the caller's Threat Check launch notice. Idempotent; caller commits."""
    await session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == user_id)
        .values(threat_check_notice_from=None)
    )


async def _launch_notice_visible(
    session: AsyncSession,
    *,
    user_id: int,
    settings_row: TrainSettingsRow,
    now_utc: datetime.datetime,
) -> bool:
    """Whether the one-time "blunder check is now a Train mode" notice shows (D-21).

    True only for a row stamped at launch (`blunder_check_notice_from`), within
    `BLUNDER_CHECK_NOTICE_DAYS` of the stamp, with no blunder-check session completed since the
    stamp. Derived on read, so completing a session needs no write. New users and guests carry
    a NULL stamp and never see it; a blunder-check amount change nulls it (plan 04).
    """
    stamp = settings_row.blunder_check_notice_from
    if stamp is None:
        return False
    if now_utc >= stamp + datetime.timedelta(days=BLUNDER_CHECK_NOTICE_DAYS):
        return False
    completed_since = (
        await session.execute(
            select(
                select(BlunderCheckSession.id)
                .where(
                    BlunderCheckSession.user_id == user_id,
                    BlunderCheckSession.status == "completed",
                    BlunderCheckSession.completed_at >= stamp,
                )
                .exists()
            )
        )
    ).scalar_one()
    return not completed_since


async def dismiss_blunder_check_notice(session: AsyncSession, *, user_id: int) -> None:
    """Clear the caller's launch notice (sets the stamp to NULL). Idempotent; caller commits.

    Scoped by `user_id` only (V4: never client-supplied), so it can touch no other user's row.
    """
    await session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == user_id)
        .values(blunder_check_notice_from=None)
    )


async def get_progress(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> ProgressSnapshot:
    """Return the full Train progress read-model.

    Sequential awaits only — never `asyncio.gather` on this `AsyncSession`
    (CLAUDE.md). Steps: `get_or_create_settings` -> resolve today's local
    date -> `_material_flags` -> `_stamp_pool_eligibility` (so the very call
    that discovers material gives the tick machine a usable floor) ->
    `settle_streak_snapshot` (with a settings row carrying the just-stamped
    watermark) -> mastered/parked counts -> `current_week_required` ->
    `blob_pending_count` -> `waiting_count` -> `_pool_state` (now passed the
    two already-resolved material flags) -> `_next_due_date`.

    `current_week_required` is `scheduled_days_per_week(weekday_mask)` —
    `None` at `weekday_mask == 0` ("train anytime" has no denominator to
    show), else the plain popcount (no special-casing: nothing gates on this
    value any more).

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        now_utc: The current UTC instant (converted to a local date via
            `local_today` — called exactly ONCE in this path).
    """
    settings_row = await get_or_create_settings(session, user_id=user_id)
    today = local_today(settings_row.timezone, now_utc)

    has_drill_items, has_pool_candidates = await _material_flags(session, user_id=user_id)
    # Blunder check always has foreign supply, so a user with it switched on has trainable
    # material from day one (Phase 251, RESEARCH Pitfall 3). Without this a blunder-check-only
    # user keeps a NULL watermark and every scheduled day resolves neutral.
    has_material = (
        has_drill_items
        or has_pool_candidates
        or settings_row.blunder_check_per_session > 0
        # Phase 282: the same holds for Threat Check (the pool is its foreign supply).
        or settings_row.threat_check_per_session > 0
        # Phase 288: a bot is always there to play.
        or settings_row.sparring_games_per_day > 0
    )
    stamped_pool_eligible_since = await _stamp_pool_eligibility(
        session,
        user_id=user_id,
        settings_row=settings_row,
        today=today,
        has_material=has_material,
    )
    if stamped_pool_eligible_since != settings_row.pool_eligible_since:
        settings_row = replace(settings_row, pool_eligible_since=stamped_pool_eligible_since)

    view = await settle_streak_snapshot(
        session, user_id=user_id, settings_row=settings_row, today=today
    )

    mastered_count = await _count_drill_items_by_status(
        session, user_id=user_id, status=DrillStatus.MASTERED
    )
    parked_count = await _count_drill_items_by_status(
        session, user_id=user_id, status=DrillStatus.PARKED
    )

    current_week_required = scheduled_days_per_week(settings_row.weekday_mask)

    blob_pending_count = (await session.execute(blob_pending_stmt(user_id))).scalar_one()
    waiting_count = await get_waiting_puzzle_count(
        session, user_id=user_id, settings_row=settings_row, today=today
    )
    pool_state = await _pool_state(
        session,
        user_id=user_id,
        waiting_count=waiting_count,
        blob_pending_count=blob_pending_count,
        has_drill_items=has_drill_items,
        has_pool_candidates=has_pool_candidates,
    )
    next_due_date = await _next_due_date(session, user_id=user_id, today=today)

    # The nav badge shows only on a scheduled session day, UNLESS an
    # already-open unexpired session still has unsolved puzzles left to rescue
    # (only reachable under a narrowed mask, where session_window can leave a
    # session open across an unscheduled day). is_scheduled_day is the SAME
    # bit-test the off-day tick branch uses — one predicate, two call sites,
    # never re-derived here.
    badge_visible = waiting_count > 0 and (
        is_scheduled_day(today, settings_row.weekday_mask)
        or await _open_unfinished_exists(session, user_id=user_id, today=today)
    )

    puzzles_first_done, bc_first_done, tc_first_done = await _completed_session_exists(
        session, user_id=user_id
    )
    puzzles_mode = await _puzzles_mode_progress(
        session,
        user_id=user_id,
        settings_row=settings_row,
        today=today,
        waiting_count=waiting_count,
        badge_visible=badge_visible,
        first_session_done=puzzles_first_done,
    )
    blunder_check_mode = await _blunder_check_mode_progress(
        session,
        user_id=user_id,
        settings_row=settings_row,
        today=today,
        first_session_done=bc_first_done,
    )
    threat_check_mode = await _threat_check_mode_progress(
        session,
        user_id=user_id,
        settings_row=settings_row,
        today=today,
        first_session_done=tc_first_done,
    )
    notice = await _launch_notice_visible(
        session, user_id=user_id, settings_row=settings_row, now_utc=now_utc
    )
    threat_check_notice = await _threat_check_notice_visible(
        session, user_id=user_id, settings_row=settings_row, now_utc=now_utc
    )
    sparring_mode = await _sparring_mode_progress(
        session, user_id=user_id, settings_row=settings_row, today=today
    )
    sparring_notice = await _sparring_notice_visible(
        session, user_id=user_id, settings_row=settings_row, now_utc=now_utc
    )
    # Bug fix (Phase 282 review): an unscheduled day asks for nothing, but its badge turned red
    # again for a mode left open on the scheduled day before it, which had been completed.
    day_complete = await day_complete_on(session, user_id=user_id, day=today)
    due_day = last_scheduled_day(today, settings_row.weekday_mask)
    if not day_complete and due_day != today:
        day_complete = await day_complete_on(session, user_id=user_id, day=due_day)

    return ProgressSnapshot(
        session_streak_count=view.settled.streak_count,
        shield_level=view.settled.shield_level,
        current_week_completed=view.current_week_completed,
        current_week_required=current_week_required,
        streak_reset_notice=view.streak_reset_notice,
        mastered_count=mastered_count,
        parked_count=parked_count,
        waiting_count=waiting_count,
        pool_state=pool_state,
        next_due_date=next_due_date,
        badge_visible=badge_visible,
        modes=ModesProgress(
            puzzles=puzzles_mode,
            blunder_check=blunder_check_mode,
            threat_check=threat_check_mode,
            sparring=sparring_mode,
        ),
        day_complete=day_complete,
        # D-19: the nav badge is the sum of the modes' pending counts.
        pending_count=puzzles_mode.pending
        + blunder_check_mode.pending
        + threat_check_mode.pending
        + sparring_mode.pending,
        blunder_check_notice=notice,
        threat_check_notice=threat_check_notice,
        sparring_notice=sparring_notice,
    )


async def expire_stale_sessions(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> None:
    """Close out any of the user's open sessions whose window has elapsed.

    `UPDATE drill_sessions SET status='expired' WHERE user_id = :user_id AND
    status = 'open' AND expires_on <= :today`. Touches nothing else: recorded
    `drill_solves` results stay exactly as they are, and unsolved SR items
    keep their existing `due_date` on `drill_items` so they simply resurface
    most-overdue-first next time — no deletion, no leftover puzzle list
    carried forward.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The local calendar day to check expiry against (from
            `local_today`).
    """
    await session.execute(
        update(DrillSession)
        .where(
            DrillSession.user_id == user_id,
            DrillSession.status == "open",
            DrillSession.expires_on <= today,
        )
        .values(status="expired")
    )


async def lock_open_session(session: AsyncSession, *, user_id: int) -> None:
    """Lock the user's open puzzle session, if any, until the transaction ends.

    For a transaction that goes on to write `train_settings` and the session: the last solve locks
    the session first and the settings row second (its day credit), so everyone must.
    """
    await session.execute(
        select(DrillSession.id)
        .where(DrillSession.user_id == user_id, DrillSession.status == "open")
        .with_for_update()
    )


async def expire_open_session(session: AsyncSession, *, user_id: int) -> bool:
    """Flip the user's open puzzle session to 'expired' regardless of its window; True if one moved.

    Used when puzzles are switched off (size 0, D-04): the mode is no longer required today, so
    the open session is closed instead of lingering as an unfinished obligation. Recorded
    `drill_solves` rows (and the leaderboard points they carry) are untouched, exactly like
    `expire_stale_sessions`, and unsolved SR items keep their `due_date`. A completed session is
    never matched (`status = 'open'` only), so it never reopens. Scoped by the auth-derived
    `user_id`.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
    """
    moved = (
        await session.execute(
            update(DrillSession)
            .where(DrillSession.user_id == user_id, DrillSession.status == "open")
            .values(status="expired")
            .returning(DrillSession.id)
        )
    ).scalar_one_or_none()
    return moved is not None


async def _stamp_session_entered(
    session: AsyncSession, *, session_id: int | None, now_utc: datetime.datetime
) -> None:
    """Stamp `entered_at` the first time Start/Resume reaches `compose_and_materialize_session`.

    Phase 269 D-04: composition runs only on Start/Resume, so the compose call itself is the
    "user pressed Start" signal the activity dashboard's first-session funnel counts; the
    separate `POST /train/sessions/{id}/enter` call is gone. First-write-wins: a resume or a
    concurrent call never moves an existing stamp. No-op for `session_id=None` (nothing composed).
    """
    if session_id is None:
        return
    await session.execute(
        update(DrillSession)
        .where(DrillSession.id == session_id, DrillSession.entered_at.is_(None))
        .values(entered_at=now_utc)
    )


async def open_session_for_user(session: AsyncSession, *, user_id: int) -> DrillSession | None:
    """Return the user's single `status='open'` `drill_sessions` row, or None.

    At most one row can match: `uq_drill_sessions_user_open` (a partial
    unique index on `user_id` WHERE `status = 'open'`) is the DB-level
    guarantee this query relies on.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
    """
    result = await session.execute(
        select(DrillSession).where(DrillSession.user_id == user_id, DrillSession.status == "open")
    )
    return result.scalar_one_or_none()


async def completed_session_in_window(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> DrillSession | None:
    """Return the user's latest `status='completed'` session still inside its window.

    Bug fix: completing a session flips it to
    `status='completed'` (`_mark_session_complete_if_done`), so the resume
    path — which only looks at `status='open'` rows — stopped seeing
    it, and the very next compose call built a brand-new session on the same
    day. That defeated the session window ("one session until the next
    scheduled day") and made the 'completed' landing state unreachable after
    a page reload. Compose must treat a completed-but-unexpired session
    exactly like an open one: return it, don't recompose.

    In-window means `expires_on > today` — the strict inequality mirrors
    `is_session_expired`'s inclusive boundary (`today >= expires_on` means
    expired). `expire_stale_sessions` never touches completed rows (it only
    flips `open` -> `expired`), so `status='completed'` rows keep their
    status forever and this date predicate is the only window authority.

    Ordered by id DESC because pre-fix data may legitimately hold several
    completed sessions inside one window; the newest one is the user's
    current recap.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The local calendar day (from `local_today`).
    """
    result = await session.execute(
        select(DrillSession)
        .where(
            DrillSession.user_id == user_id,
            DrillSession.status == "completed",
            DrillSession.expires_on > today,
        )
        .order_by(DrillSession.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _is_untouched_and_resized(
    session: AsyncSession, *, drill_session: DrillSession, requested_count: int
) -> bool:
    """Whether `drill_session` is untouched AND its frozen size has drifted
    from `requested_count` — i.e. whether the next
    `compose_and_materialize_session` call will DISCARD it and compose fresh.

    Read-only: issues one COUNT and never writes. The single source of truth
    for this predicate, shared by the write path
    (`_discard_if_untouched_and_resized`, which acts on it) and the read path
    (`get_waiting_puzzle_count`, which must merely *predict* it). Keeping one
    implementation is load-bearing: when the two drifted, the nav badge kept
    advertising a stale frozen count for a session the very next composition
    was going to throw away.

    Compares against the session's OWN `requested_count` snapshot, NEVER its
    `puzzle_count` — a session can legitimately serve fewer puzzles than
    requested when the pool is short on material (the "short session"
    state), and re-checking that same shortfall on every call would churn the
    session for no reason. `requested_count is None` (pre-migration rows, or a
    test fixture seeding a session directly without going through composition)
    is always treated as "not resized" — the conservative default.

    Only a session with ZERO recorded solves qualifies: once any puzzle has
    been solved, `puzzle_count` is load-bearing for the frozen
    progress denominator and must never move out from under an in-progress
    solve loop.
    """
    if drill_session.requested_count is None or drill_session.requested_count == requested_count:
        return False
    solved_count_stmt = (
        select(func.count())
        .select_from(DrillSolve)
        .where(DrillSolve.session_id == drill_session.id, DrillSolve.solved_at.isnot(None))
    )
    solved_so_far = (await session.execute(solved_count_stmt)).scalar_one()
    return solved_so_far == 0


async def blunder_check_cooled_pairs(
    session: AsyncSession, *, user_id: int, since: datetime.date
) -> list[tuple[int, int]]:
    """(game_id, blunder_ply) of every flaw served in a blunder-check window of this user since `since`.

    "Served" means actually shown (owner decision on WR-01): only a started window counts
    (`started_at IS NOT NULL`). A composed-but-never-started window is deleted by session expiry
    or a resize and its blunder goes back to the pool, so it must not cool the flaw for puzzles.

    Cross-mode cooldown (Phase 251 D-16): a flaw shown in blunder check is ineligible for puzzles
    until `CROSS_MODE_COOLDOWN_DAYS` local days after its last serve. `since` is
    `today - CROSS_MODE_COOLDOWN_DAYS`, from the caller's already-resolved local today (never a
    `.date()` on a UTC instant), compared with the session's own local `session_date`. Windows
    without a flaw (herrings, `blunder_ply` NULL) and windows whose game was deleted
    (`game_id` NULL) carry nothing to cool.

    Read by composition (and, before Phase 269, by the waiting count). The cooldown only
    filters: `drill_items.due_date` is never written, so a cooled due item resurfaces
    most-overdue-first once the window passes (A7).
    """
    rows = (
        await session.execute(
            select(BlunderCheckWindow.game_id, BlunderCheckWindow.blunder_ply)
            .join(BlunderCheckSession, BlunderCheckSession.id == BlunderCheckWindow.session_id)
            .where(
                BlunderCheckSession.user_id == user_id,
                BlunderCheckSession.session_date >= since,
                BlunderCheckWindow.game_id.isnot(None),
                BlunderCheckWindow.blunder_ply.isnot(None),
                # WR-01: a window that was never started was never shown.
                BlunderCheckWindow.started_at.isnot(None),
            )
            .distinct()
        )
    ).all()
    return [(int(game_id), int(ply)) for game_id, ply in rows]


def _not_cooled(
    game_id_col: SQLColumnExpression[int],
    ply_col: SQLColumnExpression[int],
    cooled: Sequence[tuple[int, int]],
) -> ColumnElement[bool]:
    """Predicate keeping rows whose (game_id, ply) is not in the cooled set (true when empty)."""
    if not cooled:
        return true()
    return tuple_(game_id_col, ply_col).not_in(list(cooled))


@dataclass(frozen=True)
class _FreshPoolRow:
    """One own blunder that may enter the drill pool, with its onboarding facts (Phase 284)."""

    game_id: int
    ply: int
    game: Game
    facts: PuzzleFacts


async def _fresh_pool_candidates(
    session: AsyncSession, *, user_id: int, cooled: Sequence[tuple[int, int]]
) -> list[tuple[int, int, Game]]:
    """`_fresh_pool_rows` as plain `(game_id, ply, game)` tuples, in the same order."""
    rows = await _fresh_pool_rows(session, user_id=user_id, cooled=cooled)
    return [(row.game_id, row.ply, row.game) for row in rows]


async def _fresh_pool_rows(
    session: AsyncSession, *, user_id: int, cooled: Sequence[tuple[int, int]]
) -> list[_FreshPoolRow]:
    """Qualifying own blunders that may enter the drill pool as a brand-new item.

    Ordered `Game.played_at DESC`, then game id DESC, then ply ASC. A flaw is skipped when its
    (game, ply) is already a drill item, or when its pre-move position is already one.

    Bug fix (2026-12-05): entry used to dedupe on (game_id, ply) alone, so a position reached
    twice in one game (a repetition: the same board with the same side to move) became two
    independent drill items with separate SR histories. The owner met one position five times in
    a month across two items, and neither could master while the other kept resurfacing it.
    Identity is the Zobrist `full_hash` of the flaw ply's `game_positions` row (hashes are
    pre-push, so that row holds the position the user had to move in); it covers side to move
    and castling rights, so a twin across games is caught too. A drill item in any status blocks
    a twin: a parked or mastered position should not come back under a new key. Earlier plies
    win, so the first occurrence in a game is the one drilled. A flaw without a position row
    has no identity and is admitted on its (game, ply) key alone.
    """
    item_position = aliased(GamePosition)
    existing_result = await session.execute(
        select(DrillItem.game_id, DrillItem.ply, item_position.full_hash)
        .outerjoin(
            item_position,
            and_(
                item_position.user_id == DrillItem.user_id,
                item_position.game_id == DrillItem.game_id,
                item_position.ply == DrillItem.ply,
            ),
        )
        .where(DrillItem.user_id == user_id)
    )
    existing_pairs: set[tuple[int, int]] = set()
    existing_positions: set[int] = set()
    for game_id, ply, full_hash in existing_result.all():
        existing_pairs.add((game_id, ply))
        if full_hash is not None:
            existing_positions.add(full_hash)

    flaw_position = aliased(GamePosition)
    pool_stmt = (
        pool_entry_stmt(user_id)
        .add_columns(flaw_position.full_hash)
        .outerjoin(
            flaw_position,
            and_(
                flaw_position.user_id == GameFlaw.user_id,
                flaw_position.game_id == GameFlaw.game_id,
                flaw_position.ply == GameFlaw.ply,
            ),
        )
        .where(_not_cooled(GameFlaw.game_id, GameFlaw.ply, cooled))
        .order_by(Game.played_at.desc().nulls_last(), GameFlaw.game_id.desc(), GameFlaw.ply.asc())
    )
    candidates: list[_FreshPoolRow] = []
    for flaw, game, full_hash in (await session.execute(pool_stmt)).all():
        key = (flaw.game_id, flaw.ply)
        if key in existing_pairs or full_hash in existing_positions:
            continue
        candidates.append(
            _FreshPoolRow(
                game_id=flaw.game_id,
                ply=flaw.ply,
                game=game,
                facts=PuzzleFacts(
                    puzzle_type=classify_puzzle_type(
                        flaw.missed_pv_lines, mover_color_for_ply(flaw.ply)
                    ),
                    best_prob=flaw.maia_best_prob,
                    wins_material=wins_material(flaw.material_loss, flaw.material_missed),
                ),
            )
        )
        existing_pairs.add(key)
        if full_hash is not None:
            existing_positions.add(full_hash)
    return candidates


async def get_waiting_puzzle_count(
    session: AsyncSession, *, user_id: int, settings_row: TrainSettingsRow, today: datetime.date
) -> int:
    """Read-only count of puzzles waiting, for the nav badge and the landing's fresh count.

    NEVER calls `compose_and_materialize_session` and NEVER calls
    `expire_stale_sessions` — this whole function is a read. Takes
    `settings_row`/`today` as parameters rather than re-resolving them, so a
    caller resolves `get_or_create_settings`/`local_today` exactly once per
    request.

    Branch order, all sequential awaits (never `asyncio.gather` on this
    `AsyncSession`, CLAUDE.md):

    0. Puzzles switched off (`puzzles_per_session == 0`) -> 0.
    1. An open session that is NOT expired -> its `puzzle_count` minus its
       solved `drill_solves` count (floored at 0, mirroring `_resume_session`'s
       solved-count predicate). An expired-but-still-`open` row is skipped in
       Python here, never flipped to `'expired'` — that write belongs solely
       to `expire_stale_sessions`, never to this read path.
       EXCEPTION: an open session that `_is_untouched_and_resized` reports as
       doomed (zero solves + a `requested_count` that no longer matches the
       current `puzzles_per_session`) falls through instead. The next
       composition will discard and recompose it, so its frozen count is
       already dead. Predicting the discard is read-only; the delete stays in
       `_discard_if_untouched_and_resized`.
    2. Otherwise a completed session still inside its window -> 0 (the
       badge hides once today's session is done).
    3. Otherwise `puzzles_per_session`: the session Start would compose.

    Phase 269 D-03 (owner, 2026-12-02): branch 3 used to estimate own material
    (due `drill_items` + untracked pool + herrings, capped at the session size).
    That left out the foreign blunders composition fills every shortfall with
    (Phase 263), so it undercounted users with thin own material: on prod no
    session in the 14 days before 2026-12-02 came up short. Since the Today
    mount no longer composes, this branch is what every user sees until Start,
    so it reports the full session size and accepts a rare overcount.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        settings_row: The caller's already-resolved `TrainSettingsRow`.
        today: The local calendar day (from `local_today`, resolved once per
            request by the caller).
    """
    if settings_row.puzzles_per_session == 0:
        # Puzzles are switched off (D-04): nothing waits, whatever is due or still open. Without
        # this an open session left over from before the switch would keep advertising its
        # unsolved remainder on the nav badge.
        return 0
    open_session = await open_session_for_user(session, user_id=user_id)
    if open_session is not None and not is_session_expired(open_session.expires_on, today):
        # Bug fix: an UNTOUCHED open session whose size has drifted from the
        # current `puzzles_per_session` is about to be discarded and recomposed
        # by the next `compose_and_materialize_session` call
        # (`_discard_if_untouched_and_resized`). Reporting its frozen
        # `puzzle_count` here made the nav badge advertise a number the user had
        # just changed and that no session would ever serve. A session with any
        # recorded solve is NEVER resized (the predicate requires zero solves),
        # so an in-progress session keeps counting down from its own frozen
        # denominator.
        if not await _is_untouched_and_resized(
            session,
            drill_session=open_session,
            requested_count=settings_row.puzzles_per_session,
        ):
            solved_stmt = (
                select(func.count())
                .select_from(DrillSolve)
                .where(DrillSolve.session_id == open_session.id, DrillSolve.solved_at.isnot(None))
            )
            solved_count = (await session.execute(solved_stmt)).scalar_one()
            return max(0, open_session.puzzle_count - solved_count)

    completed = await completed_session_in_window(session, user_id=user_id, today=today)
    if completed is not None:
        return 0
    return settings_row.puzzles_per_session


async def _open_unfinished_exists(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> bool:
    """Whether the user has an open, unexpired session with unsolved
    puzzles left — the nav-badge carve-out that keeps the badge lit on an
    off-day when a half-finished session is still rescuable.

    Deliberately mirrors branch 1 of `get_waiting_puzzle_count` (the open-
    session-not-expired case) as a standalone read-only boolean, rather than
    widening that function's return type — the cost is two extra indexed
    single-row lookups on the progress path, accepted for the smaller diff.
    Never flips an expired-but-still-open row to `'expired'` here; that write
    belongs solely to `expire_stale_sessions`. Window-based (`expires_on`)
    only — what matters is whether the session is still open, not whether
    today happens to be a scheduled day.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The local calendar day (from `local_today`).
    """
    open_session = await open_session_for_user(session, user_id=user_id)
    if open_session is None or is_session_expired(open_session.expires_on, today):
        return False
    solved_stmt = (
        select(func.count())
        .select_from(DrillSolve)
        .where(DrillSolve.session_id == open_session.id, DrillSolve.solved_at.isnot(None))
    )
    solved_count = (await session.execute(solved_stmt)).scalar_one()
    return solved_count < open_session.puzzle_count


async def _next_due_date(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> datetime.date | None:
    """The earliest due date among the user's still-ACTIVE items due
    strictly in the future — the "All caught up!" empty state's date.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The local calendar day (from `local_today`).

    Returns:
        The minimum `drill_items.due_date` among ACTIVE items with
        `due_date > today`, or None when nothing will resurface (`func.min`
        over zero rows is already NULL/None — no special-casing needed).
    """
    stmt = select(func.min(DrillItem.due_date)).where(
        DrillItem.user_id == user_id,
        DrillItem.status == DrillStatus.ACTIVE,
        DrillItem.due_date > today,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def _pool_state(
    session: AsyncSession,
    *,
    user_id: int,
    waiting_count: int,
    blob_pending_count: int,
    has_drill_items: bool,
    has_pool_candidates: bool,
) -> Literal["no_material", "exhausted", "available"]:
    """Discriminate cold-start ("never had material") from a
    genuinely exhausted pool from an available one — the single server-side
    discriminant the two empty-state surfaces branch on (no client-side
    arithmetic).

    Resolution order:
    1. `"no_material"` — the user has zero `drill_items` rows AND zero
       `pool_entry_stmt` candidates AND `blob_pending_count == 0`: never had
       any qualifying material, not even material still being analyzed.
    2. `"exhausted"` — `waiting_count == 0` AND `blob_pending_count == 0`:
       had (or has) material, but nothing is waiting right now and nothing
       is still analyzing.
    3. `"available"` — every other case, including a zero-`drill_items` user
       whose blunders are still being analyzed (`blob_pending_count > 0`):
       that is "catching up", not a cold start.

    Args:
            match every other repository function's shape; the two EXISTS
            queries live in `_material_flags`).
            query this used to run itself now live in `_material_flags`).
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        waiting_count: The result of `get_waiting_puzzle_count` for this
            request (resolved once by the caller, never re-derived here).
        blob_pending_count: The result of `blob_pending_stmt` for this
            request (resolved once by the caller, never re-derived here).
        has_drill_items: The result of `_material_flags` for this request
            (resolved once by the caller, also feeds the
            `_stamp_pool_eligibility` check, never re-derived here).
        has_pool_candidates: The result of `_material_flags` for this
            request (same "resolved once" contract as `has_drill_items`).
    """
    if not has_drill_items and not has_pool_candidates and blob_pending_count == 0:
        return "no_material"
    if waiting_count == 0 and blob_pending_count == 0:
        return "exhausted"
    return "available"


async def load_session_puzzles(
    session: AsyncSession, *, user_id: int, session_id: int
) -> list[ComposedPuzzle]:
    """Return the ordered, not-yet-attempted puzzles for a session (resume path).

    `drill_solves` rows with `solved_at IS NULL`, ordered by `position` (the
    frozen composition order), OUTER-joined to `games` (`game_id` can be NULL
    after a source-game deletion, so an INNER JOIN here would silently drop
    puzzles) and to `herring_pool` for a herring's
    FEN/arriving move. Scoped by `user_id` in the WHERE clause IN ADDITION to
    `session_id` — a session id arriving from a request body/path parameter
    is untrusted client input (IDOR guard); a foreign session id resolves to
    zero rows rather than another user's puzzles.

    Two independent lazy-eviction paths, opposite reasons:
    - A `RED_HERRING` row reads its FEN/arriving move straight off the
      `herring_pool` row (the only herring path, alive game-link or
      not) and is skipped only if the pool row itself is gone, handled
      identically to a broken FEN: drop, never serve. This DOES happen —
      every session composed before the pool was first generated carried a
      NULL `herring_pool_id` (prod, 2026-07-28), and `drill_solves
      .herring_pool_id` is `ON DELETE SET NULL`, so any future pool prune
      orphans in-flight rows the same way. `_mark_session_complete_if_done`
      carries the matching exclusion so a dropped herring cannot
      pin the session open forever.
    - An `SR_ITEM` row is skipped when its `games` row has vanished (the row
      survives its source game's deletion with `game_id` NULL instead of
      being CASCADE-deleted, so an orphaned SR row is unservable but must not
      be served or crash) OR when its backing `game_flaws` row has since
      vanished under reclassification (lazy eviction).
    - A `FOREIGN_BLUNDER` row follows the same rule as an orphaned own puzzle
      (Phase 263 D-08): dropped when the stranger's game was deleted or the
      stranger's flaw row vanished, so a puzzle the solver can no longer be
      served never pins the session open (`_mark_session_complete_if_done`
      carries the matching exclusion). Its FEN is rebuilt from the stranger's
      PGN and the wire `game_id` stays None.

    Rows whose FEN will not reconstruct are also skipped. The session's
    frozen `puzzle_count` is returned UNCHANGED by this function — callers
    must not derive it from `len(puzzles)` here, so `solved_count +
    len(puzzles)` may legitimately be less than `puzzle_count` after an
    eviction.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        session_id: The `drill_sessions.id` to load remaining puzzles for.
    """
    stmt = (
        select(DrillSolve, Game, HerringPool)
        .outerjoin(Game, Game.id == DrillSolve.game_id)
        .outerjoin(HerringPool, HerringPool.id == DrillSolve.herring_pool_id)
        .where(
            DrillSolve.session_id == session_id,
            DrillSolve.user_id == user_id,
            DrillSolve.solved_at.is_(None),
        )
        .order_by(DrillSolve.position.asc())
    )
    rows = (await session.execute(stmt)).all()
    if not rows:
        return []

    flaw_game_ids = {
        solve.game_id
        for solve, _game, _herring in rows
        if solve.source in _OWNER_KEYED_SOURCES and solve.game_id is not None
    }
    existing_flaw_keys = await _existing_owner_flaw_keys(session, flaw_game_ids)

    puzzles: list[ComposedPuzzle] = []
    for solve, game, herring_row in rows:
        if solve.source == DrillSource.LEGACY_SHARP_FILLER:
            # The lichess set is gone (Phase 263 D-03): an unsolved legacy row from a session
            # that was open at deploy cannot be served, so resume skips it. It is also excluded
            # from the completion check, so it never holds the session open.
            continue

        if solve.source == DrillSource.RED_HERRING:
            if herring_row is None:
                continue  # pool row itself is gone — drop, never serve broken
            puzzles.append(
                ComposedPuzzle(
                    position=solve.position,
                    game_id=solve.game_id,
                    ply=solve.ply,
                    fen=herring_row.fen,
                    side_to_move=mover_color_for_ply(solve.ply),
                    last_move_uci=herring_row.arriving_move_uci,
                    herring_pool_id=solve.herring_pool_id,
                )
            )
            continue

        # SR_ITEM and FOREIGN_BLUNDER share one reconstruction: both rebuild the FEN from the
        # game's PGN and check the flaw row keyed on the game OWNER (the solver for SR, the
        # stranger for a foreign puzzle). Only the wire game_id differs (D-10, D-21).
        if game is None:
            continue  # orphaned by a source-game deletion (D-08 for a foreign game): evicted
        # The outer join above guarantees game.id == solve.game_id here, so
        # solve.game_id is non-None whenever game is not None — narrowed
        # explicitly for ty rather than suppressed.
        assert solve.game_id is not None
        if (solve.game_id, solve.ply) not in existing_flaw_keys:
            continue  # lazy eviction: the backing flaw row vanished
        result = fen_and_last_move_at_ply(game.pgn, solve.ply)
        if result is None:
            continue  # never serve a puzzle whose FEN can't reconstruct
        fen, last_move_uci = result
        puzzles.append(
            ComposedPuzzle(
                position=solve.position,
                game_id=_wire_game_id(solve.source, solve.game_id),
                ply=solve.ply,
                fen=fen,
                side_to_move=mover_color_for_ply(solve.ply),
                last_move_uci=last_move_uci,
                herring_pool_id=solve.herring_pool_id,
            )
        )
    return puzzles


# Sources whose puzzle is backed by a live game_flaws row on the game's OWNER.
_OWNER_KEYED_SOURCES: tuple[DrillSource, DrillSource] = (
    DrillSource.SR_ITEM,
    DrillSource.FOREIGN_BLUNDER,
)


async def _existing_owner_flaw_keys(
    session: AsyncSession, game_ids: set[int]
) -> set[tuple[int, int]]:
    """The `(game_id, ply)` keys of `game_flaws` rows that exist for `game_ids`, keyed on the
    game's owner (`Game.user_id == GameFlaw.user_id`), not on the solver.

    For an SR row the owner is the solver, so the set equals what a solver-keyed read returned.
    A foreign puzzle's flaw row belongs to the stranger; keying on the solver would read nothing,
    drop every foreign puzzle on resume and (Phase 263 Pitfall 5) pin the session open.
    """
    if not game_ids:
        return set()
    flaw_rows = await session.execute(
        select(GameFlaw.game_id, GameFlaw.ply)
        .join(Game, and_(Game.id == GameFlaw.game_id, Game.user_id == GameFlaw.user_id))
        .where(GameFlaw.game_id.in_(game_ids))
    )
    return {(gid, ply) for gid, ply in flaw_rows.all()}


async def _resume_session(
    session: AsyncSession,
    *,
    user_id: int,
    drill_session: DrillSession,
    requested_count: int,
    blob_pending_count: int,
    now_utc: datetime.datetime,
) -> ComposedSession:
    """Build a `ComposedSession` for an existing session row.

    Serves both the resume path (an open session: unsolved puzzles
    returned for the loop to continue) and the completed-in-window path (a
    `status='completed'` session: `load_session_puzzles` returns [] and the
    landing screen renders the recap from `solved_count`/`expires_on`).

    One row select of `correct_guess`/`move_quality`/`correct_move`, ordered by
    `position`, feeds `solved_results`; `solved_count` is its length.

    The select carries a set-based LEFT JOIN to `drill_items` on
    `(user_id, game_id, ply)` — never N per-row `_read_drill_item_state`
    calls — so `item_status`/`due_date` ride along for free. A non-`sr_item`
    row (red herring / foreign blunder / legacy filler) never has a matching `drill_items` row
    (that table holds only the user's own qualifying blunders), so the join
    naturally yields NULL for both, which is exactly `SolveResponse`'s own
    nullability rule for those sources. A deleted-game orphan degrades the
    same way: no matching row, NULL/NULL, never an error.

    Lazy completion (Phase 263 orchestrator ruling 3): an open session that has at least one
    solve and nothing servable left is completed here and its day credited, the same pair
    `record_solve` runs. Completion used to run only inside `record_solve`, so a session whose
    last unsolved rows became unservable (a legacy filler at deploy, a deleted foreign or own
    game) stayed open until expiry and its day was never credited. An untouched session with
    nothing servable is left alone (pre-existing SR-orphan behaviour).
    """
    puzzles = await load_session_puzzles(session, user_id=user_id, session_id=drill_session.id)
    solved_rows_stmt = (
        select(
            DrillSolve.correct_guess,
            DrillSolve.move_quality,
            DrillSolve.correct_move,
            DrillSolve.source,
            DrillItem.status,
            DrillItem.due_date,
        )
        .outerjoin(
            DrillItem,
            and_(
                DrillItem.user_id == DrillSolve.user_id,
                DrillItem.game_id == DrillSolve.game_id,
                DrillItem.ply == DrillSolve.ply,
            ),
        )
        .where(DrillSolve.session_id == drill_session.id, DrillSolve.solved_at.isnot(None))
        .order_by(DrillSolve.position)
    )
    solved_rows = (await session.execute(solved_rows_stmt)).all()
    solved_results = [
        ComposedSolvedResult(
            correct_guess=bool(row.correct_guess),
            move_quality=_resolve_move_quality_tier(row.move_quality, bool(row.correct_move)),
            source=_wire_source(row.source),
            item_status=_STATUS_LITERAL[DrillStatus(row.status)]
            if row.status is not None
            else None,
            due_date=row.due_date,
        )
        for row in solved_rows
    ]
    if drill_session.status == "open" and not puzzles and solved_results:
        if await _mark_session_complete_if_done(
            session, session_id=drill_session.id, now_utc=now_utc
        ):
            await apply_day_completion(
                session, user_id=user_id, day=drill_session.session_date, now_utc=now_utc
            )
    # Recomputing is safe: a drill_solves row never changes source, and the count covers every
    # SR_ITEM position (solved or not), so it does not move as the session is worked through.
    own_puzzle_count = (
        await session.execute(
            select(func.count())
            .select_from(DrillSolve)
            .where(
                DrillSolve.session_id == drill_session.id,
                DrillSolve.source == DrillSource.SR_ITEM,
            )
        )
    ).scalar_one()
    return ComposedSession(
        session_id=drill_session.id,
        session_date=drill_session.session_date,
        expires_on=drill_session.expires_on,
        puzzle_count=drill_session.puzzle_count,
        requested_count=requested_count,
        solved_count=len(solved_results),
        blob_pending_count=blob_pending_count,
        puzzles=puzzles,
        solved_results=solved_results,
        own_puzzle_count=own_puzzle_count,
    )


async def _discard_if_untouched_and_resized(
    session: AsyncSession, *, drill_session: DrillSession, requested_count: int
) -> bool:
    """Discard `drill_session` iff it is untouched AND its frozen size has
    drifted from `requested_count`. Returns True if the row was deleted
    (caller must fall through to fresh composition), False if it should be
    resumed exactly as-is.

    Bug fix: a session materialized under a stale `puzzles_per_session` stayed
    frozen at the old size for the rest of the day even after the user changed
    the setting. Until Phase 269 the Today mount composed, so this was the common
    case; since then a session is composed on Start, and this covers a user who
    pressed Start, left without solving, and then changed the size.

    Only a session with ZERO recorded solves is eligible: once any puzzle
    has been solved, `puzzle_count`/`session_id` are load-bearing for the
    frozen progress denominator and must never move out from
    under an in-progress solve loop. Deleting an untouched
    `drill_sessions` row cascades its placeholder `drill_solves` rows
    (`ondelete="CASCADE"`); any `drill_items` padding rows created during the
    original composition are left alone — they are real, valid ACTIVE items
    and the fresh composition below will naturally pick them back up as due.

    The untouched-and-resized test itself lives in `_is_untouched_and_resized`
    (shared with `get_waiting_puzzle_count`, which must predict this discard
    without performing it); see that function for the `requested_count`-vs-
    `puzzle_count` and zero-solves rationale. This function is the WRITE half:
    predicate, then delete.
    """
    if not await _is_untouched_and_resized(
        session, drill_session=drill_session, requested_count=requested_count
    ):
        return False
    await session.execute(delete(DrillSession).where(DrillSession.id == drill_session.id))
    return True


@dataclass(frozen=True)
class _ReconstructedPuzzle:
    """One puzzle after FEN/arriving-move reconstruction, pre-shuffle/pre-insert.

    `herring_pool_id` is non-None only for a `RED_HERRING` row; an `SR_ITEM`
    or `FOREIGN_BLUNDER` row always carries `herring_pool_id=None`. Composition never
    writes a `LEGACY_SHARP_FILLER` row any more (Phase 263 D-03), so there is no
    sharp-set identity here.
    """

    game_id: int | None
    ply: int
    fen: str
    last_move_uci: str | None
    side_to_move: Literal["white", "black"]
    source: int
    herring_pool_id: int | None


@dataclass(frozen=True)
class _SessionCandidates:
    """The SR/herring candidate-selection stage's output. Three fields, three
    DIFFERENT downstream readers in
    `compose_and_materialize_session`: `sr_candidates` feeds the FEN
    reconstruction loop, `herring_candidates` feeds the herring
    reconstruction loop, `new_sr_items` feeds the `DrillItem` inserts inside
    the SAVEPOINT. Not a context object — see `_select_candidates`'s
    docstring for why this is the one cut that removes state-threading
    rather than introducing it.
    """

    sr_candidates: list[tuple[int, int, Game]]
    herring_candidates: list[HerringPool]
    new_sr_items: list[tuple[int, int, Game]]
    # Phase 284 D-12: own blunders an onboarding session did not take, in fill order (easy ones
    # left over, then the rest by descending best-move probability). Empty outside onboarding.
    own_fallback: list[tuple[int, int, Game]] = field(default_factory=list)
    # Phase 284 D-11: an own easy blunder was held back so that the foreign draw can supply the
    # first puzzle. Only a foreign puzzle of the top tier may take that slot
    # (`_foreign_fill`); otherwise the held-back blunder, first in `own_fallback`,
    # gets it back.
    first_puzzle_slot_held: bool = False


def _onboarding_own_picks(
    rows: Sequence[_FreshPoolRow],
    *,
    user_id: int,
    today: datetime.date,
    slots: int,
    taken_games: AbstractSet[int],
) -> tuple[list[tuple[int, int, Game]], list[tuple[int, int, Game]], bool]:
    """The own blunders of an onboarding session and the fill order behind them (Phase 284).

    Picks are own blunders that pass the onboarding cut (D-01, D-04), one per game, most recent
    game first as the pool delivers them. An easy only-one-move blunder that wins material goes
    first, so the session has its first puzzle (D-03). When the own easy blunders hold none, one
    slot is left open for the foreign draw, which looks for one (D-11).

    Args:
        rows: The fresh pool (`_fresh_pool_rows`), most recent game first.
        user_id: Seeds the pick of one blunder per game, with `today`.
        today: The composition's local calendar day.
        slots: Own slots still free after the due repeats.
        taken_games: Games the due repeats already claimed (the per-game session cap).

    Returns:
        `(picks, fallback, slot_held)`: at most `slots` picks; the blunders not picked in fill
        order (D-12), the easy ones left over, then the others by descending best-move
        probability; and whether an easy blunder that had a slot was held back for a foreign
        first puzzle (it is then the first entry of `fallback`).
    """
    free = [row for row in rows if row.game_id not in taken_games]
    easy = [row for row in free if is_easy(row.facts.best_prob)]
    hard = [row for row in free if not is_easy(row.facts.best_prob)]
    one_per_game = pick_one_per_game(
        [(row.game_id, row.ply, row) for row in easy], user_id=user_id, session_date=today
    )
    ordered = [row for _game_id, _ply, row in one_per_game]
    first = next(
        (
            row
            for row in easy
            if first_puzzle_tier(row.facts) == FirstPuzzleTier.EASY_SHARP_WINS_MATERIAL
        ),
        None,
    )
    if first is not None:
        ordered = [first, *(row for row in ordered if row.game_id != first.game_id)]
    take = slots if first is not None else max(slots - 1, 0)
    fallback = ordered[take:] + by_best_prob_desc(hard, [row.facts.best_prob for row in hard])
    return (
        [(row.game_id, row.ply, row.game) for row in ordered[:take]],
        [(row.game_id, row.ply, row.game) for row in fallback],
        take < slots and len(ordered) > take,
    )


async def _select_candidates(
    session: AsyncSession,
    *,
    user_id: int,
    today: datetime.date,
    n: int,
    sr_slots: int,
    herring_slots: int,
    onboarding: bool = False,
) -> _SessionCandidates:
    """The SR-due + SR-pool + herring candidate-selection stage, extracted
    from `compose_and_materialize_session`.

    The SR padding loop and the herring-shortfall cross-backfill loop share
    one `sr_pool` cursor (`pool_idx`) and one `per_game_counts` Counter, so
    this stage must stay one function: extracting the SR side alone would
    force a context object to hand that state back and forth.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The composition's local calendar day.
        n: Requested puzzles per session (`sr_slots + herring_slots`, used
            directly for the herring over-fetch and the shortfall
            arithmetic — not re-derivable losslessly from the two slot
            counts alone at every call site, so it is passed explicitly).
        sr_slots: `compose_slots(n)`'s SR share.
        herring_slots: `compose_slots(n)`'s herring share (`HERRING_SHARE`
            cap — never grown past by this function).
        onboarding: Phase 284: the fresh pool gives only blunders that pass the onboarding cut
            (`_onboarding_own_picks`); the caller passes `herring_slots=0` (D-05). Due repeats
            are served as scheduled (D-13).

    Returns:
        `_SessionCandidates` — `sr_candidates`/`herring_candidates` summing
        to at most `n`, plus `new_sr_items` (the subset of `sr_candidates`
        that needs a brand-new `drill_items` row).
    """
    # The SINGLE session-wide per-game count, threaded through every SR
    # take-site below (the due loop, the sr_needed padding loop, and the
    # herring-shortfall cross-backfill loop) — this shared Counter IS the
    # session-wide 1-per-game guarantee, since due items and fresh pool picks
    # are otherwise resolved independently.
    per_game_counts: Counter[int] = Counter()

    # Cross-mode cooldown (D-16): flaws served in blunder check recently are skipped for THIS
    # session only, in both the due and the pool statements below. A cooled due item keeps its
    # due_date (never written here) and resurfaces once the cooldown ends. Deliberately NOT in
    # pool_entry_stmt, which also feeds _material_flags and the eligibility watermark.
    cooled = await blunder_check_cooled_pairs(
        session, user_id=user_id, since=today - datetime.timedelta(days=CROSS_MODE_COOLDOWN_DAYS)
    )

    # --- SR side: due drill_items first, most-overdue-first ---
    due_stmt = (
        select(DrillItem, Game)
        .join(Game, Game.id == DrillItem.game_id)
        .join(
            GameFlaw,
            and_(
                GameFlaw.user_id == DrillItem.user_id,
                GameFlaw.game_id == DrillItem.game_id,
                GameFlaw.ply == DrillItem.ply,
            ),
            isouter=True,
        )
        .where(
            DrillItem.user_id == user_id,
            DrillItem.status == DrillStatus.ACTIVE,
            DrillItem.due_date <= today,
            GameFlaw.ply.isnot(None),  # lazy eviction: flaw row still exists
            # The flaw row can survive a reclassify with its blob reset to NULL
            # or rewritten as the empty-array sentinel; without this clause an
            # already-tracked item is re-served with a degenerate answer key that
            # classify_puzzle_type silently degrades to "soft" — the entry
            # gate (pool_entry_stmt) and this re-serve scan must apply the
            # same answer-key standard. Such an item is skipped for this
            # session but stays ACTIVE/due (lazy eviction, same as a missing
            # flaw row above), so it resurfaces automatically if a later
            # re-analysis restores a real blob — no deletion or status
            # change is introduced here.
            answer_key_present(GameFlaw.missed_pv_lines),
            # The entry gate (pool_entry_stmt) and this re-serve scan must
            # apply the SAME dead-band standard — the exact precedent the
            # answer-key comment above already sets.
            # The band is read LIVE from the flaw row and is NEVER
            # snapshotted onto the item, so a later reclassification moves
            # an item in or out of service with no backfill of its own. A
            # banded item is skipped for THIS session only — status and
            # due_date untouched, nothing deleted — so it resurfaces
            # automatically if a re-analysis moves it back out.
            dead_band_admissible(GameFlaw.missed_pv_lines, GameFlaw.ply),
            # The entry gate and the re-serve scan must enforce the
            # SAME second-best-still-winning standard, the exact precedent
            # the dead-band comment above already sets. Read LIVE from the
            # flaw row, never snapshotted onto drill_items — an excluded item
            # is skipped for THIS session only (status/due_date untouched)
            # so it resurfaces automatically if re-analysis moves it back.
            second_best_not_winning_admissible(GameFlaw.missed_pv_lines, GameFlaw.ply),
            # Phase 284 D-07 / D-14: the difficulty floor, the same standard at the entry gate
            # and here (the dead-band precedent above). An only-one-move puzzle almost nobody at
            # that level finds is skipped for THIS session only: status and due_date untouched.
            difficulty_floor_admissible(
                GameFlaw.missed_pv_lines, GameFlaw.ply, GameFlaw.maia_best_prob
            ),
            _not_cooled(DrillItem.game_id, DrillItem.ply, cooled),
        )
        .order_by(DrillItem.due_date.asc(), DrillItem.game_id.asc(), DrillItem.ply.asc())
        # Over-fetch (bounded by _DUE_OVERFETCH_FACTOR, never unbounded)
        # because the session-wide per-game cap below is applied in Python AFTER
        # this fetch — it must span both SR sources, so a bare .limit(sr_slots)
        # would under-fill the SR side by exactly the number of same-game
        # duplicates in the fetched window.
        .limit(sr_slots * _DUE_OVERFETCH_FACTOR)
    )
    due_rows = (await session.execute(due_stmt)).all()
    sr_candidates: list[tuple[int, int, Game]] = []
    for drill_item, game in due_rows:
        if len(sr_candidates) >= sr_slots:
            break
        if per_game_counts[drill_item.game_id] >= MAX_ITEMS_PER_GAME_PER_SESSION:
            # This due item is deferred for THIS session only, mirroring the
            # lazy-eviction comment above — it is left completely untouched
            # (status stays ACTIVE, due_date is
            # not modified, nothing is deleted), so due_date ASC puts it
            # first next session and the game self-drains at
            # MAX_ITEMS_PER_GAME_PER_SESSION/session. The due side's order
            # is TRANSIENT (a deferred item comes back next session), unlike
            # the fresh pool's PERMANENT drill_items row — that's why this
            # side stays deterministic most-overdue-first instead of the
            # pool's seeded uniform pick.
            continue
        sr_candidates.append((drill_item.game_id, drill_item.ply, game))
        per_game_counts[drill_item.game_id] += 1

    # --- SR padding pool: fresh qualifying flaws not yet tracked as drill_items ---
    pool_rows = await _fresh_pool_rows(session, user_id=user_id, cooled=cooled)
    own_fallback: list[tuple[int, int, Game]] = []
    first_puzzle_slot_held = False
    if onboarding:
        # Phase 284: only own blunders that pass the onboarding cut, already capped per game.
        sr_pool, own_fallback, first_puzzle_slot_held = _onboarding_own_picks(
            pool_rows,
            user_id=user_id,
            today=today,
            slots=sr_slots - len(sr_candidates),
            taken_games={
                game_id
                for game_id, count in per_game_counts.items()
                if count >= MAX_ITEMS_PER_GAME_PER_SESSION
            },
        )
    else:
        # Cap the fresh pool at MAX_ITEMS_PER_GAME_PER_SESSION per game_id BEFORE
        # it's consumed below. pick_one_per_game groups by
        # game_id in first-appearance order, so the Game.played_at DESC ordering
        # across games above is unchanged — only the WITHIN-game choice (which
        # ply of a blunder-heavy game) is randomized.
        sr_pool = pick_one_per_game(
            [(row.game_id, row.ply, row.game) for row in pool_rows],
            user_id=user_id,
            session_date=today,
        )

    # pool-sourced picks that need a brand-new drill_items row (never the
    # already-tracked due items above).
    new_sr_items: list[tuple[int, int, Game]] = []
    pool_idx = 0
    sr_needed = sr_slots - len(sr_candidates)
    while sr_needed > 0 and pool_idx < len(sr_pool):
        pick = sr_pool[pool_idx]
        pool_idx += 1
        # Session-wide guard — sr_pool already holds at most one entry per
        # game (pick_one_per_game), so this is what stops a fresh-pool pick
        # from colliding with a game the DUE side above already claimed.
        if per_game_counts[pick[0]] >= MAX_ITEMS_PER_GAME_PER_SESSION:
            continue
        per_game_counts[pick[0]] += 1
        sr_candidates.append(pick)
        new_sr_items.append(pick)
        sr_needed -= 1

    # --- Herring side: HerringPool rows carry their own FEN/arriving-move/
    # mover_color — no Game join, no PGN reconstruction. ---
    herring_rows: list[HerringPool] = list(
        (await session.execute(herring_stmt(user_id, exclude_served=True).limit(n))).scalars()
    )
    if not herring_rows:
        # Source exhausted (every candidate already served this user) — repeats allowed.
        herring_rows = list(
            (await session.execute(herring_stmt(user_id, exclude_served=False).limit(n))).scalars()
        )
    # herring_candidates is capped at herring_slots; a short SR side is filled
    # by foreign blunders after reconstruction (_backfill_foreign_blunders), not
    # extra herrings, so a filler-heavy session keeps the 75/25
    # critical/several mix (an 8-puzzle all-filler session is 2 herrings + 6
    # foreign blunders). Any shortfall left after the cross-backfill below is the
    # caller's job too.
    herring_candidates = herring_rows[:herring_slots]

    # --- Cross-backfill, herring-short side only: a short herring side never
    # silently shrinks the session while the SR side has spare material. ---
    shortfall = n - (len(sr_candidates) + len(herring_candidates))
    if shortfall > 0 and len(herring_candidates) < herring_slots:
        # Herring side came up short -> pull extra SR, continuing the same
        # pool_entry_stmt scan from where sr_slots left off.
        while shortfall > 0 and pool_idx < len(sr_pool):
            pick = sr_pool[pool_idx]
            pool_idx += 1
            # Same session-wide guard as the sr_needed padding loop above —
            # never relax the cap even when backfilling a herring shortfall.
            if per_game_counts[pick[0]] >= MAX_ITEMS_PER_GAME_PER_SESSION:
                continue
            per_game_counts[pick[0]] += 1
            sr_candidates.append(pick)
            new_sr_items.append(pick)
            shortfall -= 1

    return _SessionCandidates(
        sr_candidates=sr_candidates,
        herring_candidates=herring_candidates,
        new_sr_items=new_sr_items,
        own_fallback=own_fallback,
        first_puzzle_slot_held=first_puzzle_slot_held,
    )


async def _draw_foreign_candidates(
    session: AsyncSession,
    *,
    solver_id: int,
    step: ForeignDrawStep,
    level: float,
    game_limit: int,
) -> list[ForeignCandidate]:
    """Run one foreign-draw statement and map its rows (Phase 263 D-01, D-05, D-06).

    The single seam of the draw: tests/conftest.py replaces this attribute with an empty stub
    unless a test opts in with `real_foreign_draw` (the draw is global across users, so an
    unstubbed composition test could draw another test's committed games). `step.nearest`
    picks the nearest-first statement, otherwise the band statement around `level`.

    Args:
        session: AsyncSession; the draw only reads.
        solver_id: The solving user (V4: never client-supplied); their own games are excluded.
        step: Sample percentage and band / nearest mode.
        level: The solver's level Elo (blunder check's `user_level_elo`).
        game_limit: Sampled games the statement keeps.

    Returns:
        Candidates unordered; the pick (`pick_foreign_candidates`) ranks them.
    """
    if step.nearest:
        stmt = foreign_nearest_candidates_stmt(
            solver_id, sample_percent=step.sample_percent, level=level, game_limit=game_limit
        )
    else:
        raw_low, raw_high = foreign_raw_bounds(level)
        stmt = foreign_band_candidates_stmt(
            solver_id,
            sample_percent=step.sample_percent,
            raw_low=raw_low,
            raw_high=raw_high,
            game_limit=game_limit,
        )
    rows = (await session.execute(stmt)).all()
    return [
        ForeignCandidate(
            game_id=row.game_id,
            ply=row.ply,
            missed_pv_lines=list(row.missed_pv_lines),
            # The one place the string columns become the project's Literal types: the import
            # pipeline writes only those values, the columns themselves are plain strings.
            platform=cast(Platform, row.platform),
            time_control_bucket=cast(TimeControlBucket | None, row.time_control_bucket),
            time_control_str=row.time_control_str,
            owner_rating=row.owner_rating,
            best_prob=row.maia_best_prob,
            material_loss=row.material_loss,
            material_missed=row.material_missed,
        )
        for row in rows
    ]


async def _served_foreign_positions(session: AsyncSession, *, user_id: int) -> set[tuple[int, int]]:
    """Every `(game_id, ply)` ever served to `user_id` as a foreign blunder, solved or not (D-17).

    One read, excluded in Python by the pick: a correlated NOT EXISTS would scan `drill_solves`
    per candidate and the table has no user or game index (prod 5.7 ms for this read, no new
    index needed). A deleted source game has a NULL `game_id` and can never be drawn again, so
    those rows are skipped.
    """
    rows = await session.execute(
        select(DrillSolve.game_id, DrillSolve.ply).where(
            DrillSolve.user_id == user_id,
            DrillSolve.source == DrillSource.FOREIGN_BLUNDER,
            DrillSolve.game_id.isnot(None),
        )
    )
    return {(game_id, ply) for game_id, ply in rows.all()}


async def _foreign_picks(
    session: AsyncSession,
    *,
    user_id: int,
    today: datetime.date,
    shortfall: int,
    level: float,
    exclude_game_ids: set[int],
    want_sharp: bool,
    onboarding: bool = False,
) -> list[ForeignCandidate]:
    """Escalate through the draw steps until `shortfall` (plus slack) candidates are picked.

    Reads `train_foreign.FOREIGN_FILLER_DRAW_STEPS` through the module attribute so the
    `real_foreign_draw` test fixture can patch it. Hard cap: one statement per step (two).
    The seeded RNG makes the same user and day draw the same candidates from the same sample.

    `onboarding` (Phase 284): each step keeps more games and picks only candidates that pass the
    onboarding cut (D-01, D-16). If both steps together hold too few, the rest is filled from
    everything they drew by descending best-move probability (D-06, D-12), so the session keeps
    its size. No extra statement.
    """
    served = await _served_foreign_positions(session, user_id=user_id)
    rng = random.Random(f"train-foreign:{user_id}:{today.isoformat()}")
    target = shortfall + FOREIGN_FILLER_RECONSTRUCT_SLACK
    game_limit = foreign_game_limit(shortfall, onboarding=onboarding)
    picks: list[ForeignCandidate] = []
    drawn_all: list[ForeignCandidate] = []
    for step in train_foreign.FOREIGN_FILLER_DRAW_STEPS:
        drawn = await _draw_foreign_candidates(
            session, solver_id=user_id, step=step, level=level, game_limit=game_limit
        )
        drawn_all.extend(drawn)
        # Re-picking from this step's candidates with the picked games excluded keeps the one
        # puzzle per game rule across steps.
        picks.extend(
            pick_foreign_candidates(
                drawn,
                level=level,
                served=served,
                exclude_game_ids=exclude_game_ids | {pick.game_id for pick in picks},
                limit=target - len(picks),
                want_sharp=want_sharp and not _has_sharp(picks),
                rng=rng,
                onboarding=onboarding,
            )
        )
        if len(picks) >= target:
            break
    if onboarding and len(picks) < target:
        picks.extend(
            best_available_foreign_candidates(
                drawn_all,
                level=level,
                served=served,
                exclude_game_ids=exclude_game_ids | {pick.game_id for pick in picks},
                limit=target - len(picks),
                rng=rng,
            )
        )
    return picks


def _has_sharp(picks: Sequence[ForeignCandidate]) -> bool:
    """Whether any picked candidate is a sharp puzzle (D-16 asks for one in the first session)."""
    return any(
        classify_puzzle_type(pick.missed_pv_lines, mover_color_for_ply(pick.ply)) == "sharp"
        for pick in picks
    )


async def _backfill_foreign_blunders(
    session: AsyncSession,
    *,
    user_id: int,
    today: datetime.date,
    shortfall: int,
    blunder_check_level: BlunderCheckLevel | None,
    exclude_game_ids: set[int],
    want_sharp: bool,
    onboarding: bool = False,
) -> list[_ReconstructedPuzzle]:
    """Fill `shortfall` puzzles with servable blunders of similarly rated non-guest players.

    The post-reconstruction stage that replaces the lichess sharp filler (Phase 263, D-02): it
    runs after SR and herring reconstruction, so it also absorbs puzzles dropped for an
    unparseable FEN. A session with a full own supply never calls it.

    The solver's level is blunder check's `user_level_elo` (D-05): the median pinned Elo of
    recent rated games, else the stored level's Elo, else 1500. The draw is a seeded random pick
    inside the rating band with no facepalm and no time-control preference (D-14, D-15), at most
    one puzzle per game, never a position already served to this user (D-17). Every pick is
    reconstructed from its owner's PGN (a failed replay is dropped) and trimmed to `shortfall`.
    With `want_sharp` the trim keeps a sharp puzzle whenever one was reconstructed (D-16).

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The composition's local calendar day (seeds the draw).
        shortfall: Number of foreign blunders wanted.
        blunder_check_level: The stored level a user without rated games composes at.
        exclude_game_ids: Games already in the session (herring rows carry other users' games).
        want_sharp: Prefer a sharp puzzle first (a first-ever session, D-16).
        onboarding: Phase 284: draw only puzzles that pass the onboarding cut while they last
            (D-01, D-06), and with `want_sharp` prefer the best first puzzle (D-03, D-11).

    Returns:
        Up to `shortfall` `_ReconstructedPuzzle` entries carrying the stranger's real
        `game_id`; `source=FOREIGN_BLUNDER`, no herring or sharp-set identity.
    """
    level = user_level_elo(
        await blunder_check_repository.recent_rated_games(
            session, user_id=user_id, limit=USER_LEVEL_SCAN_GAMES
        ),
        fallback=level_fallback_elo(blunder_check_level),
    )
    picks = await _foreign_picks(
        session,
        user_id=user_id,
        today=today,
        shortfall=shortfall,
        level=level,
        exclude_game_ids=exclude_game_ids,
        want_sharp=want_sharp,
        onboarding=onboarding,
    )
    if not picks:
        return []
    pgn_rows = await session.execute(
        select(Game.id, Game.pgn).where(Game.id.in_({pick.game_id for pick in picks}))
    )
    pgns: dict[int, str] = {game_id: pgn for game_id, pgn in pgn_rows.all()}
    reconstructed: list[_ReconstructedPuzzle] = []
    # First-puzzle tier of each replayed pick, aligned with `reconstructed`. Outside onboarding
    # only "sharp or not" counts (D-16), so an easy sharp pick ranks like any sharp one there.
    tiers: list[FirstPuzzleTier] = []
    for pick in picks:
        pgn = pgns.get(pick.game_id)
        replay = fen_and_last_move_at_ply(pgn, pick.ply) if pgn is not None else None
        if replay is None:
            continue
        fen, last_move_uci = replay
        tier = first_puzzle_tier(foreign_candidate_facts(pick))
        tiers.append(tier if onboarding else max(tier, FirstPuzzleTier.SHARP))
        reconstructed.append(
            _ReconstructedPuzzle(
                game_id=pick.game_id,
                ply=pick.ply,
                fen=fen,
                last_move_uci=last_move_uci,
                side_to_move=mover_color_for_ply(pick.ply),
                source=DrillSource.FOREIGN_BLUNDER,
                herring_pool_id=None,
            )
        )
    # Bug fix (Phase 263 review WR-01, D-16): the pick only moves a sharp candidate to the front
    # of its own draw step, and `_foreign_picks` appends the nearest step after the band step.
    # When the band step alone covered the shortfall without a sharp pick, the sharp one the
    # nearest step found sat in the reconstruct slack and this trim cut it, so a first-ever
    # session had no sharp puzzle although one was drawn. The same happened when the leading
    # sharp pick failed to replay and another sat in the slack. Moving it to the front makes it
    # survive the trim; it displaces the last-ranked pick, never the per-game cap or D-17.
    # Phase 284: in an onboarding session the pick that survives is the one of the best
    # first-puzzle tier (D-11), which is the first sharp one everywhere else.
    # Bug fix (Phase 284 review): an onboarding draw appends its below-the-cut fill behind the
    # easy picks (D-06), so the slack can hold a hard only-one-move pick. Ranked as a first
    # puzzle it was moved to the front and an easy pick was trimmed for it, although the easy
    # picks covered the shortfall (D-01). Only an EASY pick is worth rescuing there.
    rescue_up_to = FirstPuzzleTier.EASY_SHARP if onboarding else FirstPuzzleTier.SHARP
    best = min(tiers, default=FirstPuzzleTier.NONE)
    if want_sharp and best <= rescue_up_to and tiers.index(best) >= shortfall:
        reconstructed.insert(0, reconstructed.pop(tiers.index(best)))
    return reconstructed[:shortfall]


async def _open_session_is_stale(
    session: AsyncSession,
    *,
    drill_session: DrillSession,
    today: datetime.date,
    n: int,
    read_only: bool,
) -> bool:
    """Whether the open `drill_session` must not be handed back (see `_resolve_existing_session`).

    Write path (`read_only=False`): the caller already expired stale rows, so only the
    untouched-and-resized discard applies, and it deletes the row. Read path: an expired row
    and an untouched resized row are both reported stale without any write.
    """
    if not read_only:
        return await _discard_if_untouched_and_resized(
            session, drill_session=drill_session, requested_count=n
        )
    if is_session_expired(drill_session.expires_on, today):
        return True
    return await _is_untouched_and_resized(session, drill_session=drill_session, requested_count=n)


async def _resolve_existing_session(
    session: AsyncSession,
    *,
    user_id: int,
    today: datetime.date,
    n: int,
    blob_pending_count: int,
    now_utc: datetime.datetime,
    read_only: bool = False,
) -> ComposedSession | None:
    """Resolve a session `compose_and_materialize_session` should hand back
    as-is, or `None` to continue into fresh composition.

    On the write path an open session it resumes is stamped entered (`_stamp_session_entered`).

    `read_only=True` is the Today landing's read (`read_current_session`, Phase 269 D-05): the
    caller has NOT run `expire_stale_sessions`, so an expired open row is treated as absent here
    instead of flipped, and an untouched resized open session is only predicted
    (`_is_untouched_and_resized`) instead of discarded. Both cases fall through to the completed
    check and then to `None`; the next `POST` performs the expiry or the discard. The resume
    path's lazy completion still runs (idempotent, keeps day credit correct).

    Extracted from `compose_and_materialize_session` — the "is there already
    a session to hand back?" decision:

    3. If an open session still exists (after the caller's own
       `expire_stale_sessions` call), RESUME it (`_resume_session`) rather
       than composing a new one. EXCEPTION
       (`_discard_if_untouched_and_resized`): an open session with ZERO
       recorded solves whose frozen `puzzle_count` no longer matches the
       CURRENT `puzzles_per_session` is discarded instead, falling through to
       fresh composition below — this is what lets a same-day settings edit
       actually take effect before the first puzzle is solved.
    3b. Window guard: if a COMPLETED session's window still
       covers today (`completed_session_in_window`), return it instead of
       composing fresh — completing a session must not unlock an immediate
       replacement on reload; the next session arrives when the window rolls
       over. A future ad-hoc "train now" will need an explicit
       opt-out of this guard, not a bypass of the open-session resume above.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The composition's local calendar day (from `local_today`).
        n: Requested puzzles per session (`settings_row.puzzles_per_session`).
        blob_pending_count: Pre-computed by the caller — passed through
            unread here, never re-queried (a second read against the same
            session is a behavior change even when the value happens to
            match).
        now_utc: The current UTC instant, used by the lazy completion in `_resume_session`.

    Returns:
        A `ComposedSession` built from the resumed/completed row, or `None`
        if the caller must compose fresh.
    """
    open_session = await open_session_for_user(session, user_id=user_id)
    if open_session is not None and await _open_session_is_stale(
        session, drill_session=open_session, today=today, n=n, read_only=read_only
    ):
        open_session = None
    if open_session is not None:
        if not read_only:
            # Start/Resume on an open session stamps it entered (Phase 269 D-04). Only here: a
            # completed-in-window session handed back below is never stamped, since a stale
            # landing's Start must not move a pre-269 completed row's NULL `entered_at`, which the
            # activity funnel keys its cohort on.
            await _stamp_session_entered(session, session_id=open_session.id, now_utc=now_utc)
        return await _resume_session(
            session,
            user_id=user_id,
            drill_session=open_session,
            requested_count=n,
            blob_pending_count=blob_pending_count,
            now_utc=now_utc,
        )

    # Step 3b (bug fix): a completed session still inside its window blocks
    # fresh composition — without this, a reload right after finishing a
    # session composed a brand-new one (status='completed' rows are invisible
    # to the open-session resume above), granting unlimited same-day sessions
    # and draining the pool.
    completed = await completed_session_in_window(session, user_id=user_id, today=today)
    if completed is not None:
        return await _resume_session(
            session,
            user_id=user_id,
            drill_session=completed,
            requested_count=n,
            blob_pending_count=blob_pending_count,
            now_utc=now_utc,
        )

    return None


# Puzzle 2 or 3 of the first-ever session holds a "several" puzzle (zero-based
# indices 1 and 2).
_FIRST_SESSION_SEVERAL_SLOTS: tuple[int, ...] = (1, 2)
# A "several" puzzle is any whose answer-key type is not sharp (soft SR item or herring).
_SEVERAL_PUZZLE_TYPES: frozenset[TrainPuzzleType] = frozenset({"soft", "herring"})
# Distinct from the session shuffle seed so the two draws are independent yet reproducible.
_FIRST_SESSION_SEED_SUFFIX = "first-session"


def _first_session_order(
    puzzles: Sequence[_ReconstructedPuzzle],
    types: Sequence[TrainPuzzleType],
    rng: random.Random,
    tiers: Sequence[FirstPuzzleTier] | None = None,
) -> list[_ReconstructedPuzzle]:
    """Reorder an already-shuffled first-ever or onboarding session.

    (a) The first sharp puzzle (in shuffled order) moves to slot 0, keeping the
    relative order of the rest. (b) A "several" puzzle (soft or herring) then
    sits at index 1 or 2: when neither slot holds one, the first several puzzle
    after slot 0 is swapped into a seeded choice of the two slots.

    A session without a sharp puzzle (own-games, all soft) keeps its shuffled
    slot 0; a session without a several puzzle keeps slots 1-2; sessions of one
    or two puzzles clamp the slots so nothing indexes out of range.

    Args:
        puzzles: The shuffled puzzles.
        types: Each puzzle's answer-key type, aligned with `puzzles`.
        rng: Seeded generator picking between the several slots.
        tiers: Phase 284, an onboarding session: each puzzle's first-puzzle tier, aligned with
            `puzzles`. Slot 0 then takes the first puzzle of the BEST tier (an easy
            only-one-move puzzle that wins material, else an easy only-one-move one, else any
            only-one-move one; D-03, D-11) instead of the first sharp one. None keeps (a).
    """
    order = list(range(len(puzzles)))
    if tiers is None:
        tiers = [FirstPuzzleTier.SHARP if t == "sharp" else FirstPuzzleTier.NONE for t in types]
    best = min(tiers, default=FirstPuzzleTier.NONE)
    if best != FirstPuzzleTier.NONE:
        order.insert(0, order.pop(tiers.index(best)))

    slots = [slot for slot in _FIRST_SESSION_SEVERAL_SLOTS if slot < len(order)]
    slot_held_by_several = any(types[order[slot]] in _SEVERAL_PUZZLE_TYPES for slot in slots)
    several_at = next(
        (pos for pos in range(1, len(order)) if types[order[pos]] in _SEVERAL_PUZZLE_TYPES),
        None,
    )
    if slots and not slot_held_by_several and several_at is not None:
        target = rng.choice(slots)
        order[target], order[several_at] = order[several_at], order[target]
    return [puzzles[pos] for pos in order]


async def _prior_session_count(session: AsyncSession, *, user_id: int) -> int:
    """The user's `drill_sessions` rows of any status, counted up to the onboarding cap plus one.

    Zero means a first-ever session; at most `ONBOARDING_MAX_PRIOR_SESSIONS` keeps a session
    with an unfinished tour an onboarding session (Phase 284 D-09). The count stops one past the
    cap, which is all either reader needs. Runs only after `_resolve_existing_session` returned
    None, so a discarded untouched-and-resized first session's row is already deleted and the
    recomposition still counts as first-ever.
    """
    capped = (
        select(DrillSession.id)
        .where(DrillSession.user_id == user_id)
        .limit(train_onboarding.ONBOARDING_MAX_PRIOR_SESSIONS + 1)
        .subquery()
    )
    result = await session.execute(select(func.count()).select_from(capped))
    return result.scalar_one()


async def _composition_puzzle_types(
    session: AsyncSession, *, puzzles: Sequence[_ReconstructedPuzzle]
) -> list[TrainPuzzleType]:
    """Each puzzle's answer-key type (`_composition_puzzle_facts` without the difficulty facts)."""
    facts = await _composition_puzzle_facts(session, puzzles=puzzles)
    return [fact.puzzle_type for fact in facts]


async def _composition_puzzle_facts(
    session: AsyncSession, *, puzzles: Sequence[_ReconstructedPuzzle]
) -> list[PuzzleFacts]:
    """Each puzzle's answer-key type, from the verdict's own derivation, and its difficulty facts.

    One query loads the live `game_flaws` blobs of the SR items and the foreign blunders,
    keyed on the game's OWNER (`Game.user_id == GameFlaw.user_id`): the solver for an SR
    item, the stranger for a foreign blunder. Reading the owner's blob is what lets a sharp
    foreign blunder open the first session (D-16); keyed on the solver it would read nothing and
    classify as "soft". There is no solver filter: the `(game_id, ply)` pairs come from this
    composition, never from client input. Herrings need no query because their
    type is fixed by `answer_key_for`. The type never depends on the key move, so the move
    arguments are None; a missing blob classifies as "soft", the same non-leaking default the
    verdict uses.

    Phase 284: the same rows carry the stored Maia best-move probability and the two material
    values, which rank a puzzle as the first one of an onboarding session. A herring and a
    missing flaw row have none.
    """
    owner_keyed = [
        (puzzle.game_id, puzzle.ply)
        for puzzle in puzzles
        if puzzle.source in _OWNER_KEYED_SOURCES and puzzle.game_id is not None
    ]
    flaws: dict[tuple[int, int], Any] = {}
    if owner_keyed:
        rows = await session.execute(
            select(
                GameFlaw.game_id,
                GameFlaw.ply,
                GameFlaw.missed_pv_lines,
                GameFlaw.maia_best_prob,
                GameFlaw.material_loss,
                GameFlaw.material_missed,
            )
            .join(Game, and_(Game.id == GameFlaw.game_id, Game.user_id == GameFlaw.user_id))
            .where(tuple_(GameFlaw.game_id, GameFlaw.ply).in_(owner_keyed))
        )
        flaws = {(row.game_id, row.ply): row for row in rows}
    facts: list[PuzzleFacts] = []
    for puzzle in puzzles:
        owner_keyed_puzzle = puzzle.source in _OWNER_KEYED_SOURCES and puzzle.game_id is not None
        flaw = flaws.get((puzzle.game_id, puzzle.ply)) if owner_keyed_puzzle else None
        puzzle_type = answer_key_for(
            source=puzzle.source,
            ply=puzzle.ply,
            missed_pv_lines=flaw.missed_pv_lines if flaw is not None else None,
            best_move=None,
            ladder=None,
        ).puzzle_type
        facts.append(
            PuzzleFacts(
                puzzle_type=puzzle_type,
                best_prob=flaw.maia_best_prob if flaw is not None else None,
                wins_material=flaw is not None
                and wins_material(flaw.material_loss, flaw.material_missed),
            )
        )
    return facts


async def _order_first_ever_session(
    session: AsyncSession,
    *,
    user_id: int,
    today: datetime.date,
    items: _AssembledSessionItems,
) -> _AssembledSessionItems:
    """Apply `_first_session_order` to a first-ever or an onboarding composition.

    Returns `items` unchanged for an empty composition and for any session that is neither
    first-ever nor an onboarding session, so later sessions keep the plain shuffle and the only
    leak is that slot 0 of those sessions is never a herring (an onboarding session has no
    herring at all, Phase 284 D-05). `surviving_sr_keys` is set-valued, so it stays correct
    after the reorder.
    """
    if not items.reconstructed or not (items.first_ever or items.onboarding):
        return items
    facts = await _composition_puzzle_facts(session, puzzles=items.reconstructed)
    rng = random.Random(f"{user_id}:{today.isoformat()}:{_FIRST_SESSION_SEED_SUFFIX}")
    ordered = _first_session_order(
        items.reconstructed,
        [fact.puzzle_type for fact in facts],
        rng,
        # Phase 284 D-03: only an onboarding session ranks by difficulty; a first-ever session
        # outside onboarding keeps "the first sharp puzzle".
        tiers=[first_puzzle_tier(fact) for fact in facts] if items.onboarding else None,
    )
    return replace(items, reconstructed=ordered)


@dataclass(frozen=True)
class _AssembledSessionItems:
    """The item-assembly stage's output. Four
    fields, three DIFFERENT downstream readers in
    `compose_and_materialize_session`/`_materialize_session_rows`:
    `reconstructed` feeds the empty-session early return AND the row-insert
    loop, `new_sr_items`/`surviving_sr_keys` together gate which pool-sourced
    picks get a brand-new `drill_items` row. Not a context object — `surviving_sr_keys` is
    carried rather than recomputed because it is derived from the
    POST-shuffle `reconstructed` list, and recomputing it in the materialize
    stage from the same list would just be the identical computation typed
    out twice.
    """

    reconstructed: list[_ReconstructedPuzzle]
    new_sr_items: list[tuple[int, int, Game]]
    surviving_sr_keys: set[tuple[int | None, int]]
    # True when the user has no drill_sessions row of any status. Computed once per composition,
    # after `_resolve_existing_session` returned None (so a discarded untouched-and-resized first
    # session still counts as first-ever), and read twice: by the foreign draw (D-16, prefer a
    # sharp blunder) and by `_order_first_ever_session`.
    first_ever: bool
    # Phase 284: the session was composed as an onboarding session
    # (`train_onboarding.is_onboarding_session`): no herrings, new puzzles above the onboarding
    # cut while supply lasts. Read by `_order_first_ever_session`.
    onboarding: bool = False


async def _foreign_fill(
    session: AsyncSession, *, slot_held: bool, **backfill_kwargs: Any
) -> list[_ReconstructedPuzzle]:
    """`_backfill_foreign_blunders`, giving a held slot back when the draw has no first puzzle.

    Bug fix (Phase 284 review): `_onboarding_own_picks` holds one own easy blunder back so that
    the foreign draw can supply the first puzzle (D-11). The draw filled that slot with whatever
    it had, an easy puzzle that is no first puzzle or, on a thin table, one below the cut, while
    the held-back own easy blunder stayed unused (D-04, D-12: own easy comes before any foreign
    puzzle that is not the first puzzle). Now the slot stays with the foreign draw only if it
    returned a puzzle of the top tier; otherwise its last-ranked puzzle is dropped and the
    caller's own fallback, which starts with the held-back blunder, takes the slot.
    """
    foreign = await _backfill_foreign_blunders(session, **backfill_kwargs)
    if not slot_held or not foreign:
        return foreign
    facts = await _composition_puzzle_facts(session, puzzles=foreign)
    top_tier = FirstPuzzleTier.EASY_SHARP_WINS_MATERIAL
    if any(first_puzzle_tier(fact) == top_tier for fact in facts):
        return foreign
    return foreign[:-1]


def _reconstruct_sr_puzzle(game_id: int, ply: int, game: Game) -> _ReconstructedPuzzle | None:
    """One own blunder as a session puzzle, None when its position cannot be replayed."""
    result = fen_and_last_move_at_ply(game.pgn, ply)
    if result is None:
        return None
    fen, last_move_uci = result
    return _ReconstructedPuzzle(
        game_id=game_id,
        ply=ply,
        fen=fen,
        last_move_uci=last_move_uci,
        side_to_move=mover_color_for_ply(ply),
        source=DrillSource.SR_ITEM,
        herring_pool_id=None,
    )


async def _assemble_session_items(
    session: AsyncSession,
    *,
    user_id: int,
    today: datetime.date,
    n: int,
    reveal_tour_stage: int,
    blunder_check_level: BlunderCheckLevel | None = None,
) -> _AssembledSessionItems:
    """The item-assembly stage: candidate selection, FEN reconstruction,
    foreign-blunder shortfall fill, and the deterministic shuffle. Extracted from `compose_and_materialize_session`.

    4. `_select_candidates` returns due `drill_items` (most-overdue-first)
       padded from `pool_entry_stmt` up to `sr_slots`, plus `herring_stmt` up
       to `herring_slots`.
    5. Reconstruct each puzzle's full FEN + arriving move via
       `fen_and_last_move_at_ply`; a puzzle whose FEN cannot be
       reconstructed is dropped rather than served broken (the
       post-reconstruction foreign stage fills the gap).
       Foreign blunders of similarly rated non-guest players fill EVERY
       residual shortfall after SR + herring reconstruction (Phase 263 D-02),
       not gated on "is this an all-filler session"; a full own supply never
       calls the draw. Computed POST-reconstruction on purpose: it absorbs
       puzzles dropped above for an unparseable FEN, which the
       pre-reconstruction slot arithmetic in `_select_candidates` cannot
       see. This is why the stage is not folded into `_select_candidates` —
       it runs at a different point in the pipeline. It is the only
       residual-shortfall stage: the lichess filler stage is gone (D-02),
       so a draw that comes up short leaves the session short.
    6. If nothing survives, `reconstructed` is empty and the caller must
       write NO `drill_sessions` row. Otherwise shuffle deterministically by
       `(user_id, today)` (a red herring's position must not be
       inferable from ordering).

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The composition's local calendar day.
        n: Requested puzzles per session (`settings_row.puzzles_per_session`).
        reveal_tour_stage: `settings_row.reveal_tour_stage`. With the prior session count it
            decides whether this is an onboarding session (Phase 284 D-02, D-09): no herring
            slots (D-05), own and foreign new puzzles above the onboarding cut (D-01, D-04),
            and the size kept from the best of what is left when those run out (D-06, D-12).
        blunder_check_level: The stored level a user without rated games is
            matched at by the foreign draw.
    """
    prior_sessions = await _prior_session_count(session, user_id=user_id)
    first_ever = prior_sessions == 0
    onboarding = train_onboarding.is_onboarding_session(
        reveal_tour_stage=reveal_tour_stage, prior_sessions=prior_sessions
    )
    # Phase 284 D-05: an onboarding session has no red herring, every slot is a blunder.
    sr_slots, herring_slots = (n, 0) if onboarding else compose_slots(n)

    candidates = await _select_candidates(
        session,
        user_id=user_id,
        today=today,
        n=n,
        sr_slots=sr_slots,
        herring_slots=herring_slots,
        onboarding=onboarding,
    )
    sr_candidates = candidates.sr_candidates
    herring_candidates = candidates.herring_candidates
    new_sr_items = candidates.new_sr_items

    # --- Reconstruct FENs + arriving move, dropping (never backfilling)
    # unparseable puzzles ---
    reconstructed: list[_ReconstructedPuzzle] = []
    for game_id, ply, game in sr_candidates:
        own_puzzle = _reconstruct_sr_puzzle(game_id, ply, game)
        if own_puzzle is not None:
            reconstructed.append(own_puzzle)
    # Own-game herrings are permitted, so a position can legitimately be
    # both a several-fine-moves pool row and the user's own blunder ply —
    # drop the herring before insert rather than colliding on
    # uq_drill_solves_session_puzzle and raising IntegrityError mid-composition.
    sr_keys = {(puzzle.game_id, puzzle.ply) for puzzle in reconstructed}
    for pool_row in herring_candidates:
        if (pool_row.game_id, pool_row.ply) in sr_keys:
            continue
        reconstructed.append(
            _ReconstructedPuzzle(
                game_id=pool_row.game_id,
                ply=pool_row.ply,
                fen=pool_row.fen,
                last_move_uci=pool_row.arriving_move_uci,
                side_to_move=cast(Literal["white", "black"], pool_row.mover_color),
                source=DrillSource.RED_HERRING,
                herring_pool_id=pool_row.id,
            )
        )
    # Foreign blunders fill EVERY residual shortfall after SR + herring reconstruction (D-02),
    # computed POST-reconstruction so a puzzle dropped above for an unparseable FEN is absorbed
    # too. A full own supply never reaches the draw. A first-ever session prefers a sharp foreign
    # blunder (D-16); that only binds where there is a foreign shortfall.
    foreign_shortfall = n - len(reconstructed)
    if foreign_shortfall > 0:
        reconstructed.extend(
            await _foreign_fill(
                session,
                slot_held=candidates.first_puzzle_slot_held,
                user_id=user_id,
                today=today,
                shortfall=foreign_shortfall,
                blunder_check_level=blunder_check_level,
                # Bug-fix comment: a herring row carries ANOTHER user's (game_id, ply), and a
                # foreign pick on that same game would collide on uq_drill_solves_session_puzzle
                # inside the materialize SAVEPOINT and surface as a 500. Exclude those games.
                exclude_game_ids={p.game_id for p in reconstructed if p.game_id is not None},
                # Phase 284 D-11: every onboarding session wants a first puzzle from the draw,
                # not only the first-ever one.
                want_sharp=first_ever or onboarding,
                onboarding=onboarding,
            )
        )

    # Phase 284 D-12: an onboarding session the easy own blunders and the foreign draw left
    # short takes the user's remaining own blunders, easiest first, so it keeps its size (D-06).
    for game_id, ply, game in candidates.own_fallback:
        if len(reconstructed) >= n:
            break
        if any(puzzle.game_id == game_id for puzzle in reconstructed):
            continue  # the per-game session cap, MAX_ITEMS_PER_GAME_PER_SESSION
        fallback_puzzle = _reconstruct_sr_puzzle(game_id, ply, game)
        if fallback_puzzle is None:
            continue
        reconstructed.append(fallback_puzzle)
        new_sr_items.append((game_id, ply, game))

    reconstructed = reconstructed[:n]  # defensive cap; slot arithmetic already sums to <= n

    if not reconstructed:
        return _AssembledSessionItems(
            reconstructed=[],
            new_sr_items=new_sr_items,
            surviving_sr_keys=set(),
            first_ever=first_ever,
            onboarding=onboarding,
        )

    # Deterministic (user_id, session_date)-seeded shuffle so a red
    # herring's slot is never inferable from a fixed SR-then-herring layout,
    # and re-composition (e.g. this same call) is reproducible.
    random.Random(f"{user_id}:{today.isoformat()}").shuffle(reconstructed)

    surviving_sr_keys = {
        (puzzle.game_id, puzzle.ply)
        for puzzle in reconstructed
        if puzzle.source == DrillSource.SR_ITEM
    }

    return _AssembledSessionItems(
        reconstructed=reconstructed,
        new_sr_items=new_sr_items,
        surviving_sr_keys=surviving_sr_keys,
        first_ever=first_ever,
        onboarding=onboarding,
    )


async def _materialize_session_rows(
    session: AsyncSession,
    *,
    user_id: int,
    today: datetime.date,
    n: int,
    settings_row: TrainSettingsRow,
    blob_pending_count: int,
    items: _AssembledSessionItems,
    now_utc: datetime.datetime,
) -> ComposedSession:
    """The row-materialization stage: insert the `DrillItem`/`DrillSession`/
    `DrillSolve` rows for `items` and return the `ComposedSession`. Extracted
    from `compose_and_materialize_session`. Only called once
    `items.reconstructed` is non-empty — the caller handles the empty case
    itself, since that path writes no rows at all.

    7. The `DrillSession` insert (plus any new `drill_items` padding rows) is
       wrapped in a SAVEPOINT (`session.begin_nested()`). A concurrent second
       composition winning the `uq_drill_sessions_user_open` race — or
       colliding on a `drill_items` primary key from the same simultaneous
       padding scan — raises `IntegrityError`; that partial unique index is
       the authority for "at most one open session per user", so
       the loser resumes the winner's session instead of erroring.

    (Sequential awaits only throughout, per CLAUDE.md's AsyncSession rule.)

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        today: The composition's local calendar day.
        n: Requested puzzles per session (`settings_row.puzzles_per_session`).
        settings_row: The caller's already-fetched `train_settings` row.
        blob_pending_count: Pre-computed by the caller — passed through, not
            re-queried.
        items: The item-assembly stage's output.
        now_utc: The current UTC instant, passed to `_resume_session` on the race-loser path.
    """
    try:
        async with session.begin_nested():
            for gid, ply, _game in items.new_sr_items:
                if (gid, ply) not in items.surviving_sr_keys:
                    continue  # dropped for a broken FEN — never track a puzzle we can't serve
                session.add(
                    DrillItem(
                        user_id=user_id,
                        game_id=gid,
                        ply=ply,
                        status=DrillStatus.ACTIVE,
                        streak=0,
                        due_date=today,
                        fail_count=0,
                        ever_correct=False,
                    )
                )

            drill_session = DrillSession(
                user_id=user_id,
                session_date=today,
                status="open",
                puzzle_count=len(items.reconstructed),
                requested_count=n,
                expires_on=session_window(today, settings_row.weekday_mask),
            )
            session.add(drill_session)
            # Populate drill_session.id for the DrillSolve FK below, and
            # surface uq_drill_sessions_user_open here if a concurrent
            # request already won the race.
            await session.flush()

            puzzles: list[ComposedPuzzle] = []
            for position, puzzle in enumerate(items.reconstructed):
                # `drill_solves.game_id` is nullable — a herring composed from
                # an already-orphaned pool row (its source game deleted before
                # this composition ran) legitimately has `game_id=None` here. SR
                # items always carry a non-None `game_id` (sourced via an INNER
                # JOIN to `games` above), so this is never a real NULL
                # constraint violation.
                session.add(
                    DrillSolve(
                        session_id=drill_session.id,
                        position=position,
                        user_id=user_id,
                        game_id=puzzle.game_id,
                        ply=puzzle.ply,
                        source=puzzle.source,
                        herring_pool_id=puzzle.herring_pool_id,
                        solved_at=None,
                    )
                )
                puzzles.append(
                    ComposedPuzzle(
                        position=position,
                        game_id=_wire_game_id(puzzle.source, puzzle.game_id),
                        ply=puzzle.ply,
                        fen=puzzle.fen,
                        side_to_move=puzzle.side_to_move,
                        last_move_uci=puzzle.last_move_uci,
                        herring_pool_id=puzzle.herring_pool_id,
                    )
                )
            await session.flush()
    except IntegrityError:
        # uq_drill_sessions_user_open (the partial unique index enforcing the
        # at-most-one-open-session invariant) is the authority here — a
        # concurrent request won the race, or a simultaneous padding scan
        # collided on a drill_items primary key from the same underlying race.
        # Resume the winner's session instead of surfacing a 500.
        resumed = await open_session_for_user(session, user_id=user_id)
        if resumed is None:
            raise
        return await _resume_session(
            session,
            user_id=user_id,
            drill_session=resumed,
            requested_count=n,
            blob_pending_count=blob_pending_count,
            now_utc=now_utc,
        )

    return ComposedSession(
        session_id=drill_session.id,
        session_date=drill_session.session_date,
        expires_on=drill_session.expires_on,
        puzzle_count=len(puzzles),
        requested_count=n,
        solved_count=0,
        blob_pending_count=blob_pending_count,
        puzzles=puzzles,
        solved_results=[],
        own_puzzle_count=len(items.surviving_sr_keys),
    )


def _wire_game_id(source: int, game_id: int | None) -> int | None:
    """The game id a composed puzzle exposes on the wire: None for a foreign blunder.

    A foreign puzzle's game belongs to another user, so its id must never reach the client
    (D-10, D-21: neutral facts only, no way to open a stranger's game). The `drill_solves` row
    keeps the real id for `uq_drill_solves_session_puzzle` and the owner-keyed key reads.
    """
    return None if source == DrillSource.FOREIGN_BLUNDER else game_id


def _position_answer_key(
    *,
    source: int,
    ply: int,
    blob: list[Any] | None,
    best_move: str | None,
    ladder: list[Any] | None,
    mover_color: str | None,
) -> PositionAnswerKey:
    """Derive one position's key and server-graded set from its composition row.

    The answer key plus the server-graded set, with the SAME source gating for both:
    the SR columns (blob, best move) only for an SR item or a foreign blunder (the
    latter's blob is the game OWNER's row, see `_answer_keys_by_position`) and the
    ladder only for a herring. A herring row can share (game, ply) with a
    `game_flaws` row, which must not be read as an SR blob. The herring's
    color is the STORED `HerringPool.mover_color`, never ply parity; a herring
    row with no pool row yields a null color and no set.
    """
    # A foreign blunder takes `answer_key_for`'s SR branch: its mover is the game owner, which
    # ply parity gives for a servable blunder (`player_only_gate`), like an own puzzle.
    is_sr = source in (DrillSource.SR_ITEM, DrillSource.FOREIGN_BLUNDER)
    is_herring = source == DrillSource.RED_HERRING
    sr_blob = blob if is_sr else None
    sr_best = best_move if is_sr else None
    herring_ladder = ladder if is_herring else None
    key = answer_key_for(
        source=source,
        ply=ply,
        missed_pv_lines=sr_blob,
        best_move=sr_best,
        ladder=herring_ladder,
    )
    graded = server_graded_moves_for(
        source=source,
        ply=ply,
        missed_pv_lines=sr_blob,
        best_move=sr_best,
        ladder=herring_ladder,
        herring_mover_color=(
            cast(Literal["white", "black"], mover_color)
            if is_herring and mover_color is not None
            else None
        ),
        key=key,
    )
    return PositionAnswerKey(key=key, server_graded_moves=tuple(graded))


async def _answer_keys_by_position(
    session: AsyncSession, *, user_id: int, session_id: int
) -> dict[int, PositionAnswerKey]:
    """One query: the unsolved puzzles' answer keys and server-graded sets, keyed
    by `drill_solves.position`.

    Outer-joins the three key sources
    (`game_flaws` live blob + `game_positions.best_move` for an SR item or a
    foreign blunder, `herring_pool.ladder` + `herring_pool.mover_color` for a
    herring); an unsolved retired lichess filler row (`LEGACY_SHARP_FILLER`) matches none of
    them and yields a null key (it is never served, see `load_session_puzzles`). The deferred `GameFlaw.missed_pv_lines` /
    `HerringPool.ladder` columns are loaded because they are named in the select
    (the resume path would otherwise raise MissingGreenlet on the ladder).

    Each value also carries the (pre-legality) server-graded set from
    `server_graded_moves_for`; `mover_color` is selected so a herring's ladder
    band is graded with its stored color.

    Phase 263 (assumption delta): a puzzle's `game_flaws` / `game_positions` rows are keyed by
    the GAME OWNER (`Game.user_id`), not by the solver. For an SR row the owner is the solver by
    construction (SR rows come from `pool_entry_stmt` / `drill_items`, both owner-scoped), so SR
    results do not change; a foreign blunder's rows belong to another user. The flaw and position
    joins are gated on `source IN (SR_ITEM, FOREIGN_BLUNDER)`, so a herring row no longer joins a
    flaw row at all (its blob was already discarded by `_position_answer_key`).

    `user_id` is in the WHERE (V4/IDOR): the owner join only follows (game_id, ply) of rows
    composition wrote for this solver, never a client-supplied id. Source gating of the SR and
    ladder columns lives in `_position_answer_key`.
    """
    owner_keyed = DrillSolve.source.in_((DrillSource.SR_ITEM, DrillSource.FOREIGN_BLUNDER))
    stmt = (
        select(
            DrillSolve.position,
            DrillSolve.source,
            DrillSolve.ply,
            GameFlaw.missed_pv_lines,
            GamePosition.best_move,
            HerringPool.ladder,
            HerringPool.mover_color,
        )
        .select_from(DrillSolve)
        .outerjoin(Game, Game.id == DrillSolve.game_id)
        .outerjoin(
            GameFlaw,
            and_(
                GameFlaw.user_id == Game.user_id,
                GameFlaw.game_id == DrillSolve.game_id,
                GameFlaw.ply == DrillSolve.ply,
                owner_keyed,
            ),
        )
        .outerjoin(
            GamePosition,
            and_(
                GamePosition.user_id == Game.user_id,
                GamePosition.game_id == DrillSolve.game_id,
                GamePosition.ply == DrillSolve.ply,
                owner_keyed,
            ),
        )
        .outerjoin(HerringPool, HerringPool.id == DrillSolve.herring_pool_id)
        .where(
            DrillSolve.session_id == session_id,
            DrillSolve.user_id == user_id,
            DrillSolve.solved_at.is_(None),
        )
    )
    return {
        position: _position_answer_key(
            source=source,
            ply=ply,
            blob=blob,
            best_move=best_move,
            ladder=ladder,
            mover_color=mover_color,
        )
        for position, source, ply, blob, best_move, ladder, mover_color in (
            await session.execute(stmt)
        ).all()
    }


async def _attach_answer_keys(
    session: AsyncSession, *, user_id: int, composed: ComposedSession
) -> ComposedSession:
    """Attach the server answer key to every puzzle of `composed`.

    The single funnel for the fresh, resume and IntegrityError-resume return
    paths of `compose_and_materialize_session` (one query, not one per path).
    Each key is checked for legality against the served FEN: an illegal key or
    runner-up degrades to None and the puzzle is still served. The server-graded
    set is filtered to legal moves and is empty whenever the legal key is null.
    """
    if composed.session_id is None or not composed.puzzles:
        return composed
    keys = await _answer_keys_by_position(session, user_id=user_id, session_id=composed.session_id)
    puzzles: list[ComposedPuzzle] = []
    for puzzle in composed.puzzles:
        entry = keys.get(puzzle.position)
        if entry is None:
            puzzles.append(puzzle)
            continue
        legal = legal_answer_key(entry.key, puzzle.fen)
        puzzles.append(
            replace(
                puzzle,
                key_move_uci=legal.key_uci,
                puzzle_type=legal.puzzle_type,
                runner_up_uci=legal.runner_up_uci,
                server_graded_moves=legal_server_graded_moves(
                    entry.server_graded_moves, puzzle.fen, legal_key_uci=legal.key_uci
                ),
            )
        )
    return replace(composed, puzzles=puzzles)


async def compose_and_materialize_session(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> ComposedSession:
    """Compose or resume a Train session at the full 75/25 mix.

    Runs only when the user presses Start or Resume (Phase 269): the Today landing reads the
    current session through `read_current_session`, which never composes. Every path that hands
    back an open or freshly composed session stamps its `entered_at` (`_stamp_session_entered`,
    first write wins); a completed-in-window session is handed back unstamped.

    0. Puzzles switched off (`puzzles_per_session == 0`, D-04): right after the settings are
       resolved, return the empty `ComposedSession` (no session row, counts 0) before any other
       read or write, so a stray call neither composes nor discards anything.
    1. Resolve `train_settings` (create-on-first-touch), today's local date,
       and the `(sr_slots, herring_slots)` split (`compose_slots`).
    1b. Stamp the `pool_eligible_since` watermark if it is still NULL and
       real material (`_material_flags`) is present — a user
       whose first `drill_items` row is created by THIS composition call
       also gets the eligibility floor immediately, without waiting for a
       `GET /train/progress` read to discover it. Reuses the same
       `_material_flags`/`_stamp_pool_eligibility` pair `get_progress`
       already calls; stamp-if-null only, never an overwrite.
    2. `expire_stale_sessions` closes out a stale open session before
       anything else runs.
    3. If an open session still exists after expiry, RESUME it
       (`load_session_puzzles`) rather than composing a new one — this is the
       only path taken on a second call inside an open session's window,
       including a future ad-hoc "train now" request that hits
       this same endpoint. EXCEPTION
       (`_discard_if_untouched_and_resized`): an open session with ZERO
       recorded solves whose frozen `puzzle_count` no longer matches the
       CURRENT `puzzles_per_session` is discarded instead, falling through to
       fresh composition below — this is what lets a same-day settings edit
       actually take effect before the first puzzle is solved.
    3b. Window guard: if a COMPLETED session's window still
       covers today (`completed_session_in_window`), return it instead of
       composing fresh — completing a session must not unlock an immediate
       replacement on reload; the next session arrives when the window rolls
       over. A future ad-hoc "train now" will need an explicit
       opt-out of this guard, not a bypass of the open-session resume above.
    4. Otherwise compose fresh: due `drill_items` (most-overdue-first) padded
       from `pool_entry_stmt` up to `sr_slots`, plus `herring_stmt` up to
       `herring_slots` (retried with `exclude_served=False` when the source
       is exhausted). A short herring side pulls extra SR picks; any remaining
       shortfall (short SR side or dropped FENs) is filled by foreign blunders
       of similarly rated players after reconstruction.

       Both SR sources are capped at
       `MAX_ITEMS_PER_GAME_PER_SESSION` per `game_id`, SESSION-WIDE, via one
       shared `per_game_counts` Counter threaded through the due loop, the
       `sr_needed` padding loop, and the herring-shortfall cross-backfill
       loop. A due item deferred by the cap is skipped for THIS session only
       and left completely untouched (`status` stays `ACTIVE`, `due_date` is
       not modified, nothing deleted) — it resurfaces `due_date`-first next
       session. The fresh-pool side's within-game choice is instead a
       seeded UNIFORM RANDOM pick (`pick_one_per_game`), never earliest-ply
       — a permanently-tracked `drill_items` row makes an earliest-ply bias
       there permanent, unlike the due side's transient ordering. A
       cap-shortened SR side is filled by foreign blunders, never by relaxing the
       cap.
    5. Reconstruct each puzzle's full FEN + arriving move via
       `fen_and_last_move_at_ply`; a puzzle whose FEN cannot be
       reconstructed is dropped rather than served broken (the
       post-reconstruction foreign stage fills the gap).
    6. If nothing survives, return zero puzzles and write NO `drill_sessions`
       row. Otherwise shuffle deterministically by `(user_id, today)` (a red
       herring's position must not be inferable from ordering), reorder a
       user's first-ever session to open on a sharp puzzle with a "several"
       puzzle at puzzle 2 or 3, and materialize the session header plus one
       pre-inserted `DrillSolve` per puzzle.
    7. The `DrillSession` insert (plus any new `drill_items` padding rows) is
       wrapped in a SAVEPOINT (`session.begin_nested()`). A concurrent second
       composition winning the `uq_drill_sessions_user_open` race — or
       colliding on a `drill_items` primary key from the same simultaneous
       padding scan — raises `IntegrityError`; that partial unique index is
       the authority for "at most one open session per user", so
       the loser resumes the winner's session instead of erroring.
    8. Every return path (resume, completed session, fresh,
       IntegrityError-resume) passes through
       `_attach_answer_keys`, which attaches the server answer key, puzzle
       type and sharp runner-up to each puzzle.

    Sequential awaits only — never `asyncio.gather` on this `AsyncSession`
    (CLAUDE.md: AsyncSession is not safe for concurrent use).

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        now_utc: The current UTC instant (converted to a local date via
            `local_today` using the user's stored timezone).
    """
    settings_row = await get_or_create_settings(session, user_id=user_id)
    n = settings_row.puzzles_per_session
    today = local_today(settings_row.timezone, now_utc)

    if n == 0:
        # Puzzles are switched off (D-04). Without this guard a call would try to compose an
        # empty session or `_discard_if_untouched_and_resized` an untouched one whose frozen
        # size no longer matches 0. Nothing is read or written: the settings PUT already closed any open
        # session (`expire_open_session`), and the eligibility stamp is owned by get_progress.
        return ComposedSession(
            session_id=None,
            session_date=today,
            expires_on=session_window(today, settings_row.weekday_mask),
            puzzle_count=0,
            requested_count=0,
            solved_count=0,
            blob_pending_count=0,
            puzzles=[],
            solved_results=[],
            own_puzzle_count=0,
        )

    has_drill_items, has_pool_candidates = await _material_flags(session, user_id=user_id)
    await _stamp_pool_eligibility(
        session,
        user_id=user_id,
        settings_row=settings_row,
        today=today,
        has_material=(
            has_drill_items
            or has_pool_candidates
            or settings_row.blunder_check_per_session > 0
            or settings_row.threat_check_per_session > 0
            or settings_row.sparring_games_per_day > 0
        ),
    )

    await expire_stale_sessions(session, user_id=user_id, today=today)

    blob_pending_count = (await session.execute(blob_pending_stmt(user_id))).scalar_one()

    resolved = await _resolve_existing_session(
        session,
        user_id=user_id,
        today=today,
        n=n,
        blob_pending_count=blob_pending_count,
        now_utc=now_utc,
    )
    if resolved is not None:
        return await _attach_answer_keys(session, user_id=user_id, composed=resolved)

    items = await _assemble_session_items(
        session,
        user_id=user_id,
        today=today,
        n=n,
        reveal_tour_stage=settings_row.reveal_tour_stage,
        blunder_check_level=settings_row.blunder_check_level,
    )
    # First-ever and onboarding sessions only, after the shuffle and before materialize
    # (positions are frozen into drill_solves.position).
    items = await _order_first_ever_session(session, user_id=user_id, today=today, items=items)
    if not items.reconstructed:
        return ComposedSession(
            session_id=None,
            session_date=today,
            expires_on=session_window(today, settings_row.weekday_mask),
            puzzle_count=0,
            requested_count=n,
            solved_count=0,
            blob_pending_count=blob_pending_count,
            puzzles=[],
            solved_results=[],
            own_puzzle_count=0,
        )

    materialized = await _materialize_session_rows(
        session,
        user_id=user_id,
        today=today,
        n=n,
        settings_row=settings_row,
        blob_pending_count=blob_pending_count,
        items=items,
        now_utc=now_utc,
    )
    # Fix-site comment (Phase 263): a user with no own material is filled by foreign blunders and
    # the old static-set term that stamped the floor before composition is gone. A composed session
    # is completable, so its streak floor must exist: without this stamp such a user accrues no
    # streak however many sessions they finish. Stamp-if-NULL, so a second call is a no-op. Not a
    # "pool non-empty" EXISTS before composition: the foreign draw is a TABLESAMPLE, so that probe
    # would stamp nondeterministically (research, Eligibility).
    await _stamp_pool_eligibility(
        session,
        user_id=user_id,
        settings_row=settings_row,
        today=today,
        has_material=True,
    )
    await _stamp_session_entered(session, session_id=materialized.session_id, now_utc=now_utc)
    return await _attach_answer_keys(session, user_id=user_id, composed=materialized)


@dataclass(frozen=True)
class CurrentSession:
    """`read_current_session`'s result: the user's local day and today's session, if any."""

    today: datetime.date
    composed: ComposedSession | None


async def read_current_session(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> CurrentSession:
    """The Today landing's read of today's puzzles session; never composes (Phase 269 D-01).

    `composed` is the open session (its unsolved puzzles, for Resume) or the completed session
    still inside its window (for the recap), with answer keys attached exactly as
    `compose_and_materialize_session` returns them. It is `None` when there is no session to
    show: puzzles switched off, no settings row yet, no open or completed-in-window session, or
    an open session the next `POST` would expire or discard (D-05). The landing then shows the
    fresh state with the count from `/train/progress`. `today` is the user's local day (UTC
    without a settings row, the same default `get_or_create_settings` would store).

    Writes nothing except the resume path's idempotent lazy completion (see `_resume_session`):
    no settings row is created, no session is composed, expired or discarded.

    Args:
        session: AsyncSession. Caller commits (the lazy completion may have written).
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        now_utc: The current UTC instant (from the `dev_now_utc` dependency).
    """
    settings_row = await get_settings(session, user_id=user_id)
    if settings_row is None:
        return CurrentSession(today=now_utc.astimezone(datetime.timezone.utc).date(), composed=None)
    today = local_today(settings_row.timezone, now_utc)
    if settings_row.puzzles_per_session == 0:
        return CurrentSession(today=today, composed=None)
    blob_pending_count = (await session.execute(blob_pending_stmt(user_id))).scalar_one()
    resolved = await _resolve_existing_session(
        session,
        user_id=user_id,
        today=today,
        n=settings_row.puzzles_per_session,
        blob_pending_count=blob_pending_count,
        now_utc=now_utc,
        read_only=True,
    )
    if resolved is None:
        return CurrentSession(today=today, composed=None)
    composed = await _attach_answer_keys(session, user_id=user_id, composed=resolved)
    return CurrentSession(today=today, composed=composed)


# ---------------------------------------------------------------------------
# Solve
# ---------------------------------------------------------------------------


def _wire_source(source: int) -> DrillSourceWire:
    """Convert a `DrillSource` integer to its published wire string — the
    SINGLE mapping site for this conversion. Both
    `record_solve` (via `RecordedSolve.source`) and `reveal_for_puzzle`
    call this rather than each hand-rolling their own ternary. Exhaustive
    over `DrillSource` and raises on an unrecognized member rather than
    defaulting — a two-way `if/else` here would silently mislabel a third
    source as `"red_herring"` with no exception and no test failure unless a
    test explicitly checks that source's wire value.

    Args:
        source: A `DrillSource` value (or the raw stored SMALLINT).

    Returns:
        The published wire string for that source.

    Raises:
        ValueError: `source` is not a recognized `DrillSource` member.
    """
    if source == DrillSource.SR_ITEM:
        return "sr_item"
    if source == DrillSource.RED_HERRING:
        return "red_herring"
    if source == DrillSource.LEGACY_SHARP_FILLER:
        return "sharp_filler"
    if source == DrillSource.FOREIGN_BLUNDER:
        return "foreign_blunder"
    raise ValueError(f"Unrecognized DrillSource value: {source!r}")


@dataclass(frozen=True)
class RecordedSolve:
    """Internal dataclass returned by `record_solve`.

    `move_quality` is the three-way scoring tier; `correct_move` is the SR
    ladder verdict (`move_quality != "wrong"`). Both are always populated with
    the FIRST recorded outcome, even on a re-submit with a different tier.

    `source` mirrors `puzzle_type`'s shape — populated from
    `_wire_source(solve_row.source)`, landing on `SolveResponse` synchronously
    with the solve mutation so the three frontend predicates never depend on
    the separate, asynchronous reveal fetch.

    `vetted_moves` is the server-certified "also fine" set — a property of the
    PUZZLE, populated on every return
    path (claimed and lost-claim alike). `graded_es_before`/`graded_es_after`
    are ATTEMPT-scoped: non-null only when THIS call claimed the row AND the
    played move matched a vetted entry (the key-move override), None on
    every other path including a lost-claim re-submit — the first recorded
    outcome wins, and this call's graded numbers would describe a move that
    was never recorded.

    `graded_es_*` also cover a played sharp runner-up the server graded from
    its own blob. `disagreement` is true when the server accepted a confirmed
    phone disagreement: attempt-scoped like graded ES
    on the claimed path, read back from the stored `recheck.accepted` on the
    lost-claim path (the first recorded outcome wins).
    """

    correct_guess: bool
    correct_move: bool
    move_quality: Literal["good", "inaccuracy", "wrong"]
    puzzle_type: Literal["sharp", "soft", "herring"]
    source: DrillSourceWire
    item_status: Literal["active", "mastered", "parked"] | None
    streak: int | None
    due_date: datetime.date | None
    session_complete: bool
    vetted_moves: list[VettedMove]
    graded_es_before: float | None
    graded_es_after: float | None
    disagreement: bool


@dataclass(frozen=True)
class SolveClassification:
    """`_classify_and_certify_solve`'s result: the puzzle type and the
    server-certified "also fine" set, computed from ONE read of the live
    blob/ladder so the two can never disagree.

    Also carries the solve-time answer key derived through
    `answer_key_for` (the same function composition uses): `key_uci` and, for a
    sharp SR item, `runner_up_uci` feed the disagreement inequality checks. `graded_moves`
    is every move whose grade the server owns: the vetted entries plus,
    for a sharp SR item, the runner-up. `vetted_moves` stays the DISPLAY list
    (a sharp runner-up must never render as "also fine").
    """

    puzzle_type: Literal["sharp", "soft", "herring"]
    vetted_moves: list[VettedMove]
    key_uci: str | None = None
    runner_up_uci: str | None = None
    graded_moves: list[ServerGradedMove] = field(default_factory=list)


async def _classify_herring_solve(
    session: AsyncSession, *, solve: DrillSolve
) -> SolveClassification:
    """A red herring is always `"herring"`; its vetted set is the good-band subset
    of its `herring_pool` ladder and its key is the ladder's top entry."""
    if solve.herring_pool_id is None:
        return SolveClassification(puzzle_type="herring", vetted_moves=[])
    pool_row = (
        await session.execute(
            select(HerringPool)
            .options(undefer(HerringPool.ladder))
            .where(HerringPool.id == solve.herring_pool_id)
        )
    ).scalar_one_or_none()
    if pool_row is None:
        # A pool row can legitimately have been pruned/regenerated --
        # `drill_solves.herring_pool_id` is ON DELETE SET NULL, but a
        # not-yet-nulled stale pointer is the same shape
        # (test_completion_ignores_herring_with_missing_pool_row covers
        # this elsewhere). Serve no vetted moves rather than failing.
        return SolveClassification(puzzle_type="herring", vetted_moves=[])
    # V4 IDOR note: `HerringPool` carries no user scoping BY DESIGN
    # (the pool is identity-blind at serve time), so the guard is
    # that `solve.herring_pool_id` was read from a `DrillSolve` row
    # already filtered by `DrillSolve.user_id == user_id` in
    # `record_solve`'s own SELECT -- a foreign `(session_id, position)`
    # returns None from that SELECT and `record_solve` returns 404
    # before this function is ever called.
    #
    # Mover color is the STORED `HerringPool.mover_color` column, NEVER
    # ply parity (the generator's own board is
    # authoritative; a pool row's ply does not reconcile with the
    # parity convention). The SR branch does the opposite -- parity,
    # never a stored color -- for the opposite reason (see
    # `pool_entry_stmt`'s parity rationale).
    # cast, not a ternary: the CHECK-constrained column is trusted
    # verbatim, matching `_ReconstructedPuzzle.side_to_move`'s pattern --
    # a ternary would silently map a corrupt value to "black".
    mover = cast(Literal["white", "black"], pool_row.mover_color)
    vetted = vetted_moves_from_ladder(pool_row.ladder, mover)
    key = answer_key_for(
        source=solve.source,
        ply=solve.ply,
        missed_pv_lines=None,
        best_move=None,
        ladder=pool_row.ladder,
    )
    # The graded set comes from the SAME function composition uses for the
    # pre-attempt payload, so the two lists cannot drift.
    return SolveClassification(
        puzzle_type="herring",
        vetted_moves=vetted,
        key_uci=key.key_uci,
        graded_moves=server_graded_moves_for(
            source=solve.source,
            ply=solve.ply,
            missed_pv_lines=None,
            best_move=None,
            ladder=pool_row.ladder,
            herring_mover_color=mover,
            key=key,
        ),
    )


def _classify_legacy_filler_solve() -> SolveClassification:
    """A retired lichess filler row is `"sharp"` with no vetted set and no key.

    Fix-site comment (Phase 263 D-03, research Pitfall 6): the static set is gone, but a browser
    on a pre-deploy session that already has a solve still shows the filler and posts its solve
    (migration c4e6a8b0d375 deletes the untouched open sessions, whose first solve gets a 404
    until the page reloads). With no key `_resolve_grade` records the client's asserted tier
    instead of misgrading against a key it can no longer derive, or returning a 404 that would
    strand the client on "Couldn't save your result". The client-asserted tier is the existing
    accepted trust boundary for keyless puzzles.

    Takes no argument (Phase 263 review IN-02): the row was accepted only to be deleted, since
    the set that held this puzzle's key no longer exists and nothing can be read from it."""
    return SolveClassification(puzzle_type="sharp", vetted_moves=[])


async def _classify_sr_solve(
    session: AsyncSession, *, solve: DrillSolve, flaw_owner_id: int
) -> SolveClassification:
    """An SR-path row (an SR item or a foreign blunder) reads the LIVE
    `game_flaws.missed_pv_lines` blob -- never a snapshot -- so a
    reclassified-away flaw naturally falls through `classify_puzzle_type`'s
    None-blob default of `"soft"` rather than failing the solve.

    `flaw_owner_id` keys the `game_flaws` / `game_positions` reads: the solver for an SR item
    (the owner by construction), the game's owner for a foreign blunder (Phase 263, whose rows
    belong to another user). The access scope stays `DrillSolve.user_id` in `record_solve`."""
    flaw_row = (
        await session.execute(
            select(GameFlaw)
            .options(undefer(GameFlaw.missed_pv_lines))
            .where(
                GameFlaw.user_id == flaw_owner_id,
                GameFlaw.game_id == solve.game_id,
                GameFlaw.ply == solve.ply,
            )
        )
    ).scalar_one_or_none()
    missed_pv_lines = flaw_row.missed_pv_lines if flaw_row is not None else None
    mover_color = mover_color_for_ply(solve.ply)
    # The deep best move's UCI, read from the already-stored
    # game_positions.best_move at the flaw's OWN ply (decision-keyed,
    # un-shifted -- row `ply`'s best move for the pre-move position; see
    # eval_apply's tier-4b reader for the same convention). No blob or
    # worker-pipeline change. NULL / no row / nulled game link all degrade to
    # the su-only list inside vetted_moves_from_pv_node -- never a failed solve.
    # Read whenever the row has a game, so the solve-time key is derived from
    # exactly the composition-time inputs (the key must exist even for a
    # blob-less row).
    best_uci: str | None = None
    if solve.game_id is not None:
        best_uci = (
            await session.execute(
                select(GamePosition.best_move).where(
                    GamePosition.user_id == flaw_owner_id,
                    GamePosition.game_id == solve.game_id,
                    GamePosition.ply == solve.ply,
                )
            )
        ).scalar_one_or_none()
    key = answer_key_for(
        source=solve.source,
        ply=solve.ply,
        missed_pv_lines=missed_pv_lines,
        best_move=best_uci,
        ladder=None,
    )
    vetted_moves = (
        vetted_moves_from_pv_node(missed_pv_lines[0], mover_color, best_uci=best_uci)
        if missed_pv_lines
        else []
    )
    # The same function composition uses, so the pre-attempt
    # list and the path-1 list cannot drift. It appends the sharp runner-up
    # AFTER the vetted entries so a key always wins a UCI tie.
    graded_moves = server_graded_moves_for(
        source=solve.source,
        ply=solve.ply,
        missed_pv_lines=missed_pv_lines,
        best_move=best_uci,
        ladder=None,
        herring_mover_color=None,
        key=key,
    )
    return SolveClassification(
        puzzle_type=key.puzzle_type,
        vetted_moves=vetted_moves,
        key_uci=key.key_uci,
        runner_up_uci=key.runner_up_uci,
        graded_moves=graded_moves,
    )


async def _classify_and_certify_solve(
    session: AsyncSession, *, solve: DrillSolve
) -> SolveClassification:
    """Server-side puzzle-type classification AND key certification at solve
    time.

    Dispatches explicitly on the row's source (raising on an unknown value, the `_wire_source`
    pattern). The herring and legacy-filler returns sit above the `game_flaws` read so the "no blob read
    for those sources" invariant holds. An SR item reads its own flaw rows; a foreign blunder
    reads the GAME OWNER's rows (one `Game.user_id` lookup), and a vanished game degrades to the
    no-blob classification (soft, no key), the SR-orphan behaviour.
    The point of merging classification and certification into one function is
    that ONE blob/ladder read feeds the puzzle type, the certified key and the
    graded moves -- they can never be computed from two different reads of a
    live blob. The solve-time key/runner-up/type go through
    `answer_key_for`, the same function composition uses.
    """
    if solve.source == DrillSource.RED_HERRING:
        return await _classify_herring_solve(session, solve=solve)
    if solve.source == DrillSource.LEGACY_SHARP_FILLER:
        return _classify_legacy_filler_solve()
    if solve.source == DrillSource.SR_ITEM:
        return await _classify_sr_solve(session, solve=solve, flaw_owner_id=solve.user_id)
    if solve.source == DrillSource.FOREIGN_BLUNDER:
        owner_id = (
            await session.execute(select(Game.user_id).where(Game.id == solve.game_id))
        ).scalar_one_or_none()
        if owner_id is None:
            return SolveClassification(puzzle_type="soft", vetted_moves=[])
        return await _classify_sr_solve(session, solve=solve, flaw_owner_id=owner_id)
    raise ValueError("Unrecognized DrillSource value")


def _matching_server_graded_move(
    played_move: str, graded: list[ServerGradedMove]
) -> ServerGradedMove | None:
    """The server-graded entry the played move matches, or None for an off-key move.

    A plain first-match lookup by exact UCI equality -- the override
    predicate, a sibling of `_compute_correct_guess` (the other server
    override of a client assertion).
    """
    for entry in graded:
        if entry.uci == played_move:
            return entry
    return None


def _compute_correct_guess(
    guess: Literal["critical", "several"], puzzle_type: Literal["sharp", "soft", "herring"]
) -> bool:
    """Grade the metacognition guess against the server-computed puzzle type.

    "critical" is correct only for a sharp puzzle; "several" is correct for
    both "soft" (avoid-the-blunder) and "herring" (several fine moves) —
    those two share the same correct answer to this guess.
    """
    if puzzle_type == "sharp":
        return guess == "critical"
    return guess == "several"


@dataclass(frozen=True)
class ResolvedGrade:
    """`_resolve_grade`'s decision: the recorded tier, the guess verdict, whether a
    phone disagreement was accepted and the server-graded ES pair (None
    unless a server-graded move matched)."""

    effective_quality: Literal["good", "inaccuracy", "wrong"]
    correct_guess: bool
    disagreement: bool
    graded_es_before: float | None
    graded_es_after: float | None


def _disagreement_accepted(
    *,
    played_move: str,
    client_tier: Literal["good", "inaccuracy", "wrong"],
    classification: SolveClassification,
    recheck: SolveRecheck | None,
) -> bool:
    """Should this solve's confirmed phone disagreement earn the guess point?

    Pure. True only when every check below holds; otherwise the claim is still
    stored but grades exactly as without it. The checks:

    - a recheck arrived and its outcome is "confirmed" (a "resolved"
      re-check means the phone agreed with the key after all);
    - both payload ES pairs, the 1.5 s pair and the 3 s pair, classify as good
      (`classify_severity` of key minus played is None), i.e. the phone's own
      numbers actually say the played move is as good as the key;
    - the LIVE puzzle type is sharp (the live type decides, not the
      type the client was sent; a soft or herring puzzle already credits
      "several" and has no sharp-key disagreement to resolve);
    - the server has a key, and the played move is neither the key (not a
      disagreement) nor the sharp runner-up (the server grades that itself);
    - the client's asserted tier is "good".

    An inaccuracy-triggered re-check always fails the 1.5 s
    check, so it never earns the guess point here; its upgraded tier reaches the
    record through the client tier (path 3 of `_resolve_grade`).
    """
    if recheck is None or recheck.outcome != "confirmed":
        return False
    fast_good = classify_severity(recheck.key_es - recheck.played_es) is None
    slow_good = classify_severity(recheck.key_es_recheck - recheck.played_es_recheck) is None
    return (
        fast_good
        and slow_good
        and classification.puzzle_type == "sharp"
        and classification.key_uci is not None
        and played_move != classification.key_uci
        and played_move != classification.runner_up_uci
        and client_tier == "good"
    )


def _resolve_grade(
    *,
    guess: Literal["critical", "several"],
    played_move: str,
    client_tier: Literal["good", "inaccuracy", "wrong"],
    classification: SolveClassification,
    recheck: SolveRecheck | None,
) -> ResolvedGrade:
    """The one pure grading decision for a solve.

    1. A played move the server grades itself (a vetted entry or the sharp
       runner-up) takes the server's tier and ES pair and DISCARDS the
       client's. Wins over a confirmed claim.
    2. Else an accepted confirmed phone disagreement: tier "good" and
       either guess earns the point.
    3. Else the client's tier and the server-computed guess verdict.
    """
    graded = _matching_server_graded_move(played_move, classification.graded_moves)
    if graded is not None:
        return ResolvedGrade(
            effective_quality=graded.tier,
            correct_guess=_compute_correct_guess(guess, classification.puzzle_type),
            disagreement=False,
            graded_es_before=graded.es_before,
            graded_es_after=graded.es_after,
        )
    if _disagreement_accepted(
        played_move=played_move,
        client_tier=client_tier,
        classification=classification,
        recheck=recheck,
    ):
        return ResolvedGrade("good", True, True, None, None)
    return ResolvedGrade(
        effective_quality=client_tier,
        correct_guess=_compute_correct_guess(guess, classification.puzzle_type),
        disagreement=False,
        graded_es_before=None,
        graded_es_after=None,
    )


async def _advance_drill_item(
    session: AsyncSession,
    *,
    user_id: int,
    game_id: int,
    ply: int,
    correct_move: bool,
    now_utc: datetime.datetime,
) -> tuple[Literal["active", "mastered", "parked"], int, datetime.date]:
    """Advance one `drill_items` row's SR state after a claimed SR-source solve.

    Loads the current `TrainSettingsRow` (create-on-first-touch — a session
    could not have been composed without one, but this stays defensive),
    converts `now_utc` to the user's local session day, and delegates the
    actual state transition to the pure `apply_result`.
    """
    settings_row = await get_or_create_settings(session, user_id=user_id)
    today = local_today(settings_row.timezone, now_utc)
    item_row = (
        await session.execute(
            select(DrillItem).where(
                DrillItem.user_id == user_id,
                DrillItem.game_id == game_id,
                DrillItem.ply == ply,
            )
        )
    ).scalar_one()
    state = ItemState(
        status=DrillStatus(item_row.status),
        streak=item_row.streak,
        due_date=item_row.due_date,
        fail_count=item_row.fail_count,
        ever_correct=item_row.ever_correct,
    )
    new_state = apply_result(state, correct_move=correct_move, today=today)
    await session.execute(
        update(DrillItem)
        .where(DrillItem.user_id == user_id, DrillItem.game_id == game_id, DrillItem.ply == ply)
        .values(
            status=int(new_state.status),
            streak=new_state.streak,
            due_date=new_state.due_date,
            fail_count=new_state.fail_count,
            ever_correct=new_state.ever_correct,
        )
    )
    return _STATUS_LITERAL[new_state.status], new_state.streak, new_state.due_date


async def _read_drill_item_state(
    session: AsyncSession, *, user_id: int, game_id: int, ply: int
) -> tuple[Literal["active", "mastered", "parked"], int, datetime.date] | None:
    """Read a `drill_items` row's current (item_status, streak, due_date), or None."""
    item_row = (
        await session.execute(
            select(DrillItem).where(
                DrillItem.user_id == user_id,
                DrillItem.game_id == game_id,
                DrillItem.ply == ply,
            )
        )
    ).scalar_one_or_none()
    if item_row is None:
        return None
    return _STATUS_LITERAL[DrillStatus(item_row.status)], item_row.streak, item_row.due_date


async def _mark_session_complete_if_done(
    session: AsyncSession, *, session_id: int, now_utc: datetime.datetime
) -> bool:
    """Complete the session once every still-servable puzzle has been recorded.

    "Still servable" means two DIFFERENT things depending on `source`
    (`drill_solves.game_id` is nullable with `SET NULL`, so a deleted game
    does not delete the row):

    - `SR_ITEM`: excluded from `remaining` when EITHER its `games` row OR its
      `game_flaws` row has vanished. An orphaned SR row can never be
      attempted (the game it drills is gone), so it must not block
      completion. The `Game.id.isnot(None)` clause is MANDATORY: a deleted
      game does not CASCADE-delete the `drill_solves` row (`SET NULL`), so an
      orphaned SR row survives forever with `solved_at IS NULL` and would pin
      `remaining` above zero, leaving the session stuck on "resume" (the same
      stuck-session shape as the vanished flaw row described below).
    - `FOREIGN_BLUNDER` (Phase 263, D-08): treated exactly like `SR_ITEM`. It is excluded
      when the stranger's `games` row was deleted or the stranger's `game_flaws` row vanished,
      so a puzzle that can no longer be served never pins the session open. The flaw join is
      keyed on the game owner (`Game.user_id`), the stranger for this source.
    - `RED_HERRING`: never excluded by EITHER of the two SR clauses below (an
      unsolved herring with a nulled game link is still perfectly servable off
      its `herring_pool` row, and must keep counting toward `remaining`
      until solved — the opposite of the SR-orphan treatment above). It is
      excluded by its OWN third clause when the `herring_pool` row itself does
      not resolve; see the bug-fix note below.

    Bug fix: a herring whose `herring_pool` row does not resolve is excluded
    from `remaining`. `load_session_puzzles` has always
    skipped such a row ("drop, never serve broken"), so counting it here made it
    unservable AND unsatisfiable: `remaining` could never reach 0 and the session
    stuck on "resume" until `expires_on` passed. This is the same stuck-session
    shape as the SR orphan cases above, and it is reachable in normal operation, not
    just across a migration — `drill_solves.herring_pool_id` is `ON DELETE SET
    NULL`, so deleting ANY `herring_pool` row (a prune, a regeneration) orphans
    the pointer on every in-flight session that drew it. The clause tests the
    JOINED ROW (`HerringPool.id`), not `DrillSolve.herring_pool_id`, so a stale
    non-NULL id pointing at a deleted pool row is caught too. Observed in prod on
    2026-07-28: every session composed before the pool was first generated
    carried `herring_pool_id IS NULL` and was unfinishable.

    Bug fix: excludes SR-source rows whose backing
    `game_flaws` row has vanished under reclassification. `load_session_puzzles`
    documents this as "lazy eviction" (a delete-then-insert reclassify can
    drop the flaw row a `drill_solves` SR item points at) and simply skips
    serving such a row rather than deleting it — leaving it `solved_at IS
    NULL` forever. Before this fix, this count still treated that row as
    outstanding, so `remaining` could never reach 0 and the session got stuck
    showing "resume" indefinitely (only self-healing once `expires_on`
    passed). The LEFT OUTER JOIN mirrors `load_session_puzzles`'s own
    `existing_flaw_keys` check, keyed the same way: (user_id, game_id, ply).

    The `status = 'open'` guard makes the UPDATE a no-op on a session that's
    already completed, so re-running this after an idempotent re-submit never
    stomps a real `completed_at` with a later timestamp.
    """
    remaining_stmt = (
        select(func.count())
        .select_from(DrillSolve)
        .outerjoin(Game, Game.id == DrillSolve.game_id)
        .outerjoin(
            GameFlaw,
            # Keyed on the game's OWNER (Game.user_id), not DrillSolve.user_id: for an SR row
            # they are the same user, for a foreign blunder the flaw row is the stranger's.
            and_(
                GameFlaw.user_id == Game.user_id,
                GameFlaw.game_id == DrillSolve.game_id,
                GameFlaw.ply == DrillSolve.ply,
            ),
        )
        .outerjoin(HerringPool, HerringPool.id == DrillSolve.herring_pool_id)
        .where(
            DrillSolve.session_id == session_id,
            DrillSolve.solved_at.is_(None),
            or_(
                DrillSolve.source.notin_(_OWNER_KEYED_SOURCES),
                GameFlaw.game_id.isnot(None),
            ),
            # Mandatory parallel leniency clause — an orphaned SR or foreign row
            # (source-game deleted) must be excluded here the same way an
            # orphaned herring must NOT be. See docstring above.
            or_(
                DrillSolve.source.notin_(_OWNER_KEYED_SOURCES),
                Game.id.isnot(None),
            ),
            # The herring's own leniency clause, mirroring
            # `load_session_puzzles`'s `if herring_row is None: continue`. A
            # herring that cannot be served must not block completion. Tests
            # the JOINED ROW, not `DrillSolve.herring_pool_id` — the pool row
            # can be deleted out from under a live non-NULL id (SET NULL fires
            # on the FK, but a stale id would still read non-NULL to a naive
            # column check on a row loaded earlier in the same transaction).
            or_(
                DrillSolve.source != DrillSource.RED_HERRING,
                HerringPool.id.isnot(None),
            ),
            # Fix-site comment (Phase 263 orchestrator ruling 3): the lichess set is gone, so NO
            # unsolved source-2 row can be served any more (`load_session_puzzles` skips it).
            # The old clause excluded only rows with a NULL identity column, which left a
            # session whose remaining rows were prod-style legacy fillers (non-NULL ids) unable
            # to complete. Every unsolved legacy row is excluded now.
            DrillSolve.source != DrillSource.LEGACY_SHARP_FILLER,
        )
    )
    remaining = (await session.execute(remaining_stmt)).scalar_one()
    if remaining == 0:
        await session.execute(
            update(DrillSession)
            .where(DrillSession.id == session_id, DrillSession.status == "open")
            .values(status="completed", completed_at=now_utc)
        )
    return remaining == 0


def _credited_by_this_walk(
    settings_row: TrainSettingsRow, settled: TickSnapshot, day: datetime.date
) -> bool:
    """Whether the lazy walk of THIS call judged the complete day `day` as fulfilled.

    True when `day` is a scheduled day the user was eligible on, lay beyond the boundary stored
    before the walk and lies within the boundary after it. `settings_row` is the row as read
    before the walk (for several credits in a row: before the first one's). A day settled by an
    EARLIER call (judged missed then, completed late now) is not covered: that one still earns its
    freeze as a late completion.
    """
    before = settings_row.streak_settled_through
    eligible_since = settings_row.pool_eligible_since
    return (
        is_scheduled_day(day, settings_row.weekday_mask)
        and eligible_since is not None
        and day >= eligible_since
        and (before is None or day > before)
        and settled.settled_through is not None
        and day <= settled.settled_through
    )


async def apply_day_completion(
    session: AsyncSession,
    *,
    user_id: int,
    day: datetime.date,
    now_utc: datetime.datetime,
    just_completed: int = 1,
    walked_from: TrainSettingsRow | None = None,
) -> bool:
    """Credit `day` to the streak IMMEDIATELY when it becomes complete (282 D-30),
    correctly composed with the lazy miss walk so neither path can
    double-count or skip a scheduled day.

    THE single eager entry point: a puzzle session's last solve (`record_solve`)
    and a blunder-check or Threat Check finish all call it, and the FIRST
    finished session of `day` (any mode, 282 D-30) is the one that credits. Returns True when it
    credited, False when it wrote nothing.

    Both branches below route through `_judge_one_day` — the SAME shared
    primitive `tick_days`'s lazy walk uses — so this function derives NO
    shield or count value of its own; a divergence gate greps for exactly
    one shield-credit clamp occurrence in the whole `app/` tree, in
    `app/services/train_scheduler.py`.

    Order of operations, all sequential awaits on this ONE `AsyncSession`
    (CLAUDE.md — never `asyncio.gather`):

    1. `get_or_create_settings` + `local_today` for the current settings row.
       `day` comes from a session row the caller already resolved scoped by
       `(id, user_id)` (IDOR guard), never from the client.
    2. `settle_streak_snapshot` FIRST — the lazy walk runs before the
       completion is applied, so every scheduled day whose window has
       already closed is judged before this write, and a completion on a
       later day can never let an earlier missed scheduled day escape
       judgement. `session_window(today, mask)` is
       strictly after `today`, so today's own scheduled day is never judged
       by this walk — there is no conflict between the two paths on the
       current day.
    3. Return False without writing when `day_complete_on(day)` is False (no
       session of any mode is finished that day) or `streak_credited_on == day` (see the
       bug-fix paragraph below).
    4. Choose exactly ONE `DayOutcome` from the POST-settle snapshot
       (`view.settled`), never a stale pre-settle one:
       `"fulfilled"` when `day` is scheduled AND
       (`settled_through` is None OR `day > settled_through`);
       otherwise `"credit_only"` — an off-day session or a late
       completion of an already-frozen day. `"credit_only"` returns
       `streak_count`/`settled_through`
       unchanged by construction, so the two branches differ ONLY in which
       discriminant is passed.
    5. Persist the already-bounded integers `_judge_one_day` returned — never
       a SQL-side `shield_level + 1` expression, which would bypass the cap
       and could violate `ck_train_settings_shield_level`. The fulfilled
       write keeps the same compare-and-set guard `settle_streak_snapshot`
       uses (so a concurrent settler cannot be overwritten with an older
       boundary); the credit-only write needs no boundary guard because it
       never moves the boundary. Both also set `streak_credited_on = day`.

    Bug fix: several completion events per day are normal (one per mode). The
    stored `streak_credited_on` ("last credited day") is the idempotency key:
    a day already credited is never credited again, and both UPDATEs are
    guarded on `streak_credited_on IS DISTINCT FROM day` so a concurrent
    duplicate cannot credit twice either.

    An abandoned session needs no code here: only completed sessions ever
    complete a day (the callers gate on the claim that just completed the
    session), so a started-and-abandoned session is judged by the lazy walk as
    a plain missed scheduled day, never by this eager path.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        day: The local day (`session_date`) of the session that just completed.
        now_utc: The current UTC instant.
        just_completed: How many sessions of `day` the caller has just completed. A finish
            completes one; a settings save can complete one per mode (282 D-35 review).
        walked_from: The settings row as read before the first credit, when the caller credits
            several days in a row: the walk of the first credit can judge the later days too, and
            they must count as credited by it. None for a single credit (the row read here).
    """
    await get_or_create_settings(session, user_id=user_id)
    # Bug fix (Phase 282 review): the row was read without a lock. A progress read that settled the
    # day between this read and the write below made the guarded UPDATE match nothing, and the day
    # and its make-up freeze were both lost. Every writer of these columns waits here now; the
    # order stays session rows first, then the settings row.
    await session.execute(
        select(TrainSettings.user_id).where(TrainSettings.user_id == user_id).with_for_update()
    )
    settings_row = await get_or_create_settings(session, user_id=user_id)
    today = local_today(settings_row.timezone, now_utc)

    view = await settle_streak_snapshot(
        session, user_id=user_id, settings_row=settings_row, today=today
    )
    settled = view.settled

    if settings_row.streak_credited_on == day:
        return False
    # Bug fix (Phase 282 D-30 review): under the any-mode rule a day is complete with its FIRST
    # finished session, and that finish credited it (same transaction) or the walk judged it.
    # `streak_credited_on` holds one date only, so a later session of the same day (a Blunder
    # Check session of Monday finished on Tuesday, after Tuesday was credited) passed the key
    # check above and minted a spurious freeze as a "late completion". Only the first counts.
    completed = await completed_sessions_on(session, user_id=user_id, day=day)
    if completed != just_completed:
        return False

    not_yet_credited = TrainSettings.streak_credited_on.is_distinct_from(day)
    if _credited_by_this_walk(walked_from or settings_row, settled, day):
        # Bug fix (Phase 282 review): a session finished after its day had passed (a blunder-check
        # or Threat Check session stays playable until the next Start) was credited twice. The
        # session is already completed when this runs, so the walk above judged its day as
        # fulfilled (streak +1, freeze +1) and moved the boundary onto it; the code below then
        # saw "an already-settled day" and added a second freeze as a late completion. The walk's
        # credit is the day's credit: only the idempotency key is stamped.
        stamped = await session.execute(
            update(TrainSettings)
            .where(TrainSettings.user_id == user_id, not_yet_credited)
            .values(streak_credited_on=day)
        )
        return stamped.rowcount > 0  # ty: ignore[unresolved-attribute]  # SQLAlchemy DML result carries rowcount

    fulfilled = is_scheduled_day(day, settings_row.weekday_mask) and (
        settled.settled_through is None or day > settled.settled_through
    )
    outcome: DayOutcome = "fulfilled" if fulfilled else "credit_only"
    judged = _judge_one_day(settled, day=day, outcome=outcome)

    if outcome == "fulfilled":
        new_settled_through = judged.settled_through
        result = await session.execute(
            update(TrainSettings)
            .where(
                TrainSettings.user_id == user_id,
                not_yet_credited,
                or_(
                    TrainSettings.streak_settled_through.is_(None),
                    TrainSettings.streak_settled_through < new_settled_through,
                ),
            )
            .values(
                streak_count=judged.streak_count,
                shield_level=judged.shield_level,
                streak_settled_through=new_settled_through,
                streak_credited_on=day,
            )
        )
    else:
        result = await session.execute(
            update(TrainSettings)
            .where(TrainSettings.user_id == user_id, not_yet_credited)
            .values(shield_level=judged.shield_level, streak_credited_on=day)
        )
    return result.rowcount > 0  # ty: ignore[unresolved-attribute]  # SQLAlchemy DML result carries rowcount


def _merged_telemetry(patch: dict[str, object]) -> ColumnElement[Any]:
    """SQL expression merging `patch` into `drill_solves.telemetry`.

    `coalesce(telemetry, '{}'::jsonb) || patch`: the existing keys survive, the
    patch keys are added or overwritten (last write wins per key), and a SQL NULL
    column becomes a JSON object holding only the patch. Atomic in the single
    UPDATE it is embedded in, so there is no read-modify-write race. Never pass a
    patch containing JSON null values (callers use `model_dump(exclude_none=True)`).
    """
    return func.coalesce(DrillSolve.telemetry, literal({}, JSONB)).op("||", return_type=JSONB)(
        literal(patch, JSONB)
    )


async def merge_solve_telemetry(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    patch: dict[str, object],
    phone_grade: PhoneGrade | None = None,
) -> bool:
    """Merge a review-flush telemetry patch into the caller's solved row.

    One UPDATE, no SELECT first, no join to `drill_sessions` and no session-status
    check: a flush for the last puzzle always lands after the session completed,
    and it is the user's own row, so completed and expired sessions are accepted.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        session_id: The `drill_sessions.id` (untrusted client input, resolved
            only in combination with `user_id`).
        position: The puzzle's frozen 0-based order within the session.
        patch: Validated review telemetry keys, no None values.
        phone_grade: The validated late phone grading reading,
            or None. Written write-once to `drill_solves.phone_grade` in the same
            UPDATE (an existing record always wins); never merged into telemetry.

    Returns:
        False when the row does not exist, belongs to another user, or is not
        solved yet (the router maps this to 404, no existence oracle).
    """
    values: dict[str, Any] = {"telemetry": _merged_telemetry(patch)}
    if phone_grade is not None:
        # Write-once: an existing record (from the solve POST or an earlier
        # flush) wins, atomically inside this one UPDATE. Deliberately NOT a WHERE
        # guard: that would make a second flush affect 0 rows, which the route
        # reports as 404, and would drop that flush's telemetry.
        values["phone_grade"] = func.coalesce(
            DrillSolve.phone_grade, literal(phone_grade.model_dump(), JSONB)
        )
    result = await session.execute(
        update(DrillSolve)
        .where(
            DrillSolve.session_id == session_id,
            DrillSolve.position == position,
            DrillSolve.user_id == user_id,
            DrillSolve.solved_at.is_not(None),
        )
        .values(**values)
    )
    return result.rowcount == 1  # ty: ignore[unresolved-attribute]  # SQLAlchemy DML result carries rowcount


async def record_solve(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    guess: Literal["critical", "several"],
    played_move: str,
    move_quality: Literal["good", "inaccuracy", "wrong"],
    now_utc: datetime.datetime,
    telemetry: dict[str, object] | None = None,
    recheck: SolveRecheck | None = None,
    phone_grade: PhoneGrade | None = None,
) -> RecordedSolve | None:
    """Record one puzzle's outcome and advance the interval ladder.

    1. Resolve the `drill_solves` row by `(session_id, position)`, scoped by
       `user_id` in the WHERE clause (IDOR guard) — a foreign or
       invented `session_id` resolves to nothing, so this returns None and
       the router raises 404.
    2. Compute `correct_guess` server-side from the LIVE blob
       (`_classify_and_certify_solve`) — the client can never assert either
       verdict it does not own. The SAME blob read also certifies the vetted
       "also fine" set; when `played_move` matches a vetted entry, the server
       recomputes `move_quality` from its own stored evals and DISCARDS the
       client's asserted tier (the key-move override — `move_quality` joins
       `correct_guess` on the list of verdicts the client does not own).
       Off-key moves keep the client's assertion unchanged (an accepted
       residual).
    3. Claim the row with a conditional UPDATE carrying `solved_at IS NULL`
       in its WHERE clause. This is the WHOLE concurrency guarantee: under
       READ COMMITTED, a second concurrent UPDATE blocks on
       the row lock, then re-evaluates its WHERE clause against the first
       transaction's now-committed row once unblocked — so at most one
       transaction ever claims a zero-to-nonzero `solved_at` transition.
       When the claim affects zero rows, the puzzle was already recorded:
       re-read the stored outcome and skip `apply_result` entirely — no
       second ladder advance.
    4. For an SR-source row ONLY, advance `drill_items` via `apply_result`
       (`_advance_drill_item` on a win, `_read_drill_item_state` on a loss —
       either way returning the CURRENT state, never a stale pre-solve one).
       A red-herring row touches no `drill_items` row.
    5. Recompute session completion (`_mark_session_complete_if_done`) after
       every call, win or lose — idempotent via the `status = 'open'` guard.
    6. When THIS call's claim (`solved_at IS NULL` -> now
       set) is what just completed the session, call
       `apply_day_completion` inside the SAME transaction — a rollback can
       never leave a half-applied tick. Gated on `claimed AND
       session_complete`, not `session_complete` alone: a lost-claim
       re-submit of an already-solved final puzzle also sees
       `session_complete=True` but must not apply a second tick.

    Sequential awaits only — never `asyncio.gather` on this `AsyncSession`.

    Args:
        session: AsyncSession. Caller commits.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        session_id: The `drill_sessions.id` the puzzle belongs to (untrusted
            client input — resolved only in combination with `user_id`).
        position: The puzzle's frozen 0-based order within the session.
        guess: The user's pre-attempt "critical vs several fine" guess.
        played_move: The move the user actually played (UCI).
        move_quality: The three-way move-quality tier asserted by the client
            (an accepted trust boundary). For a key move this assertion is
            DISCARDED in favor of the server's own tier — see step 2 above.
            `correct_move` — what feeds `apply_result` and the SR ladder — is
            derived from the post-override `effective_quality` as
            `!= "wrong"`, so an inaccuracy still passes the ladder.
        now_utc: The current UTC instant.
        telemetry: Validated solve-telemetry keys (no None
            values), merged into `drill_solves.telemetry` inside the claim UPDATE.
            None leaves the column untouched (SQL NULL). Never read by grading.
        recheck: The validated disagreement re-check, or
            None. Every re-check is stored in `drill_solves.recheck` with the
            server-added `accepted` flag; only an accepted one changes grading
            (see `_disagreement_accepted`). None leaves the column SQL NULL.
        phone_grade: The validated phone grading
            reading, or None. Audit-only: stored in `drill_solves.phone_grade`
            by the claim UPDATE and NEVER passed to `_resolve_grade`. None
            leaves the column SQL NULL.

    Returns:
        `RecordedSolve`, or None when no `(session_id, position)` row exists
        for this `user_id` (the router maps this to 404).
    """
    solve_row = (
        await session.execute(
            select(DrillSolve).where(
                DrillSolve.session_id == session_id,
                DrillSolve.position == position,
                DrillSolve.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if solve_row is None:
        return None

    classification = await _classify_and_certify_solve(session, solve=solve_row)
    puzzle_type = classification.puzzle_type
    guess_int = int(DrillGuess.CRITICAL if guess == "critical" else DrillGuess.SEVERAL)
    # One pure decision. A played server-graded move (vetted entry or sharp
    # runner-up) takes the server's tier and discards the client's; else an
    # accepted confirmed phone disagreement credits either guess; else the
    # client's tier stands (an accepted residual for off-key moves).
    resolved = _resolve_grade(
        guess=guess,
        played_move=played_move,
        client_tier=move_quality,
        classification=classification,
        recheck=recheck,
    )
    correct_guess = resolved.correct_guess
    effective_quality = resolved.effective_quality
    # correct_move is DERIVED from move_quality — this is what keeps the SR
    # ladder's semantics unchanged (an inaccuracy passes, since it derives to
    # True here). Both derivations read `effective_quality` (the value AFTER
    # the key-move override above), never the raw client argument — an
    # overridden key move must pass the SR ladder on the server's tier.
    correct_move = effective_quality != "wrong"
    move_quality_int = int(_MOVE_QUALITY_ENUM[effective_quality])

    claim_values: dict[str, Any] = {
        "guess": guess_int,
        "played_move": played_move,
        "correct_move": correct_move,
        "move_quality": move_quality_int,
        "correct_guess": correct_guess,
        "solved_at": now_utc,
    }
    # Add the column ONLY when there is a patch. Omitting it keeps "no
    # telemetry" a true SQL NULL (asyncpg would write Python None as a JSON null
    # VALUE, which `IS NULL` skips and which would break the later `||` merge).
    if telemetry is not None:
        claim_values["telemetry"] = _merged_telemetry(telemetry)
    # Every re-check is stored, accepted or not, so answer-key quality can
    # be judged from prod solves. Omitted when absent so the column stays SQL
    # NULL (see the telemetry comment above); a plain set, one write per
    # solve (the claim UPDATE is guarded by solved_at IS NULL).
    if recheck is not None:
        claim_values["recheck"] = {**recheck.model_dump(), "accepted": resolved.disagreement}
    # The phone's grading reading is written once by this claim UPDATE (the
    # solved_at IS NULL guard makes the first write win). Omitted when absent
    # so the column stays SQL NULL (see the telemetry comment above).
    # Deliberately not an input to _resolve_grade above.
    if phone_grade is not None:
        claim_values["phone_grade"] = phone_grade.model_dump()
    claim_result = await session.execute(
        update(DrillSolve)
        .where(
            DrillSolve.session_id == session_id,
            DrillSolve.position == position,
            DrillSolve.user_id == user_id,
            DrillSolve.solved_at.is_(None),
        )
        .values(**claim_values)
    )
    claimed = claim_result.rowcount == 1  # ty: ignore[unresolved-attribute]  # SQLAlchemy DML result carries rowcount

    item_status: Literal["active", "mastered", "parked"] | None = None
    streak: int | None = None
    due_date: datetime.date | None = None
    # Attempt-scoped graded evals — set only on the claimed path below, and
    # only for a key-move override (see RecordedSolve's docstring).
    graded_es_before: float | None = None
    graded_es_after: float | None = None
    disagreement = False
    is_sr = solve_row.source == DrillSource.SR_ITEM

    if claimed:
        stored_correct_guess, stored_correct_move, stored_move_quality = (
            correct_guess,
            correct_move,
            effective_quality,
        )
        graded_es_before = resolved.graded_es_before
        graded_es_after = resolved.graded_es_after
        disagreement = resolved.disagreement
        # `solve_row.game_id` is `int | None` since the column is nullable.
        # `DrillItem.game_id` stays NOT NULL + CASCADE
        # (SR items are always sourced from the user's own live or lazily
        # evicted game), so when an SR row's game link has been nulled, the
        # backing `drill_items` row was never created in the first place for
        # this puzzle to exist in a servable session (load_session_puzzles
        # already excludes orphaned SR rows) — there is nothing to advance.
        if is_sr and solve_row.game_id is not None:
            item_status, streak, due_date = await _advance_drill_item(
                session,
                user_id=user_id,
                game_id=solve_row.game_id,
                ply=solve_row.ply,
                correct_move=correct_move,
                now_utc=now_utc,
            )
    else:
        # Lost the claim race (or this is a plain re-submit): the FIRST
        # recorded outcome wins — re-read it rather than trusting this call's
        # (possibly different) guess/correct_move/move_quality arguments.
        stored = (
            await session.execute(
                select(
                    DrillSolve.correct_guess,
                    DrillSolve.correct_move,
                    DrillSolve.move_quality,
                    DrillSolve.recheck,
                ).where(
                    DrillSolve.session_id == session_id,
                    DrillSolve.position == position,
                    DrillSolve.user_id == user_id,
                )
            )
        ).one()
        stored_correct_guess = bool(stored.correct_guess)
        stored_correct_move = bool(stored.correct_move)
        # Legacy-tier fallback lives once in _resolve_move_quality_tier
        # — shared with _resume_session's solved_results builder.
        stored_move_quality = _resolve_move_quality_tier(stored.move_quality, stored_correct_move)
        # First recorded outcome wins: the stored record's accepted flag, not this call's.
        disagreement = isinstance(stored.recheck, dict) and stored.recheck.get("accepted") is True
        # Same nullability narrowing as the claimed branch above.
        if is_sr and solve_row.game_id is not None:
            item_state = await _read_drill_item_state(
                session, user_id=user_id, game_id=solve_row.game_id, ply=solve_row.ply
            )
            if item_state is not None:
                item_status, streak, due_date = item_state

    session_complete = await _mark_session_complete_if_done(
        session, session_id=session_id, now_utc=now_utc
    )
    # Eager tick: only when THIS call's claim is what just completed the
    # session. `claimed=True` means `solved_at` was NULL before this call
    # (the `solved_at IS NULL` claim guard), so before this call the
    # session could not yet have been complete; if it is complete now, this
    # is exactly the transition point, and `_mark_session_complete_if_done`'s
    # own `status = 'open'` guard means that UPDATE fires at most once. A
    # lost-claim / re-submit call (claimed=False) can still see
    # session_complete=True on an already-completed session — gating on
    # `claimed` too is what keeps that resubmit from applying a second tick
    # (the acceptance test this guards: re-submitting an already-solved
    # final puzzle must not grant another shield credit).
    if claimed and session_complete:
        # Resolve the session day scoped by (id, user_id) (IDOR guard): a foreign or invented
        # session_id resolves to nothing and credits nothing.
        session_date = (
            await session.execute(
                select(DrillSession.session_date).where(
                    DrillSession.id == session_id, DrillSession.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if session_date is not None:
            await apply_day_completion(session, user_id=user_id, day=session_date, now_utc=now_utc)

    return RecordedSolve(
        correct_guess=stored_correct_guess,
        correct_move=stored_correct_move,
        move_quality=stored_move_quality,
        puzzle_type=puzzle_type,
        source=_wire_source(solve_row.source),
        item_status=item_status,
        streak=streak,
        due_date=due_date,
        session_complete=session_complete,
        vetted_moves=classification.vetted_moves,
        graded_es_before=graded_es_before,
        graded_es_after=graded_es_after,
        disagreement=disagreement,
    )


# ---------------------------------------------------------------------------
# Reveal
# ---------------------------------------------------------------------------

# Sentinel strings the router maps to 404/409 — kept distinct from a real
# RevealedPuzzle so a caller can never mistake one for the other.
RevealNotFound = Literal["not_found"]
RevealNotAttempted = Literal["not_attempted"]


@dataclass(frozen=True)
class RevealedFlaw:
    """The game move of a personalized puzzle as a flaw, for the avatar's "Game move:" line.

    `facepalm_score` (raw 0..1) and `facepalm_type` drive the badge and its score popover, and
    the score is the line's text only when it would otherwise be empty (264 D-23); both None
    for a mistake or an unscored blunder. `type_line` and the two tactic slots are already
    gated: a slot that is None is not shown (264 D-01, D-02). Nothing here identifies a game or
    its owner, so a foreign puzzle carries the block too.
    """

    facepalm_score: float | None
    facepalm_type: FacepalmType | None
    type_line: TypeLine | None
    allowed_tactic: VisibleTacticSlot | None
    missed_tactic: VisibleTacticSlot | None


@dataclass(frozen=True)
class RevealedPuzzle:
    """Internal dataclass returned by `reveal_for_puzzle` on a solved puzzle.

    `game_id` is `int | None`: a red herring whose source game was deleted, and ALWAYS for a
    foreign blunder (never sent, D-21: the game is a stranger's); an orphaned `SR_ITEM` or
    `FOREIGN_BLUNDER` returns `RevealNotFound` instead (see the function docstring).
    `game_info` is set for a foreign blunder only: neutral facts, nothing that identifies
    the game's owner (D-21).
    """

    game_id: int | None
    ply: int
    fen: str
    played_in_game_san: str | None
    # The game move as UCI (SAN -> UCI derivation below) so
    # the client can dispatch its own reveal-time engine search. Same
    # post-attempt 409 gate as every other answer-key field.
    played_in_game_move_uci: str | None
    puzzle_type: Literal["sharp", "soft", "herring"]
    source: DrillSourceWire
    has_tactic_lines: bool
    # What is known about the game move as a flaw (Phase 264); None for a herring, whose game
    # move is good.
    flaw: RevealedFlaw | None
    game_info: blunder_check_repository.GameInfoRow | None = None


async def _game_move_facepalm(
    session: AsyncSession, *, flaw_owner_id: int, game_id: int, ply: int
) -> tuple[float | None, FacepalmType | None]:
    """The facepalm score and type of the blunder at `ply`, for the line's "??" / "???" badge.

    `flaw_owner_id` is the game's owner: the solver for an own puzzle, the stranger for a
    foreign blunder. The badge reflects the blunder's own facepalm score, whoever played it.

    The library's live score (`facepalm_expr(FACEPALM_LIBRARY_LAMBDA)`, raw 0..1) and type
    (`facepalm_type_expr`), so the badge and its popover agree with the analysis move strip
    (264 D-23). The client derives "???" with `isFacepalmBlunder`, the same 70% cut as
    FACEPALM_STATS_MIN. A mistake, an unscored row and a missing row give (None, None); the
    type is nulled with the score, as every library reader does. Only sent behind the reveal's
    post-attempt gate.
    """
    row = (
        await session.execute(
            select(facepalm_expr(FACEPALM_LIBRARY_LAMBDA), facepalm_type_expr()).where(
                GameFlaw.user_id == flaw_owner_id,
                GameFlaw.game_id == game_id,
                GameFlaw.ply == ply,
                GameFlaw.severity == _SEVERITY_INT["blunder"],
            )
        )
    ).one_or_none()
    if row is None or row[0] is None:
        return None, None
    return float(row[0]), facepalm_type_from_sql(row[1])


# The game_positions rows the flaw block reads, as ply offsets from the flaw ply: the pre-move
# eval (decided-lost gate), the best line at the flaw ply, the refutation line after it.
_FLAW_BLOCK_PLY_OFFSETS: Final = (-1, 0, 1)


async def _revealed_flaw(
    session: AsyncSession, *, game: Game, flaw_row: GameFlaw | None, flaw_owner_id: int, ply: int
) -> RevealedFlaw:
    """The flaw block of a personalized puzzle's game move (Phase 264 D-01, D-02, D-07).

    One extra query: the stored lines and the pre-move eval, three `game_positions` rows by
    primary key. The type line is replayed from the stored Stockfish lines by the function
    blunder check uses (`stored_type_line`), never read off the stored decaying means. A missing
    flaw row gives an empty block.
    """
    facepalm_score, facepalm_type = await _game_move_facepalm(
        session, flaw_owner_id=flaw_owner_id, game_id=game.id, ply=ply
    )
    if flaw_row is None:
        return RevealedFlaw(
            facepalm_score=facepalm_score,
            facepalm_type=facepalm_type,
            type_line=None,
            allowed_tactic=None,
            missed_tactic=None,
        )
    rows = (
        await session.execute(
            select(
                GamePosition.ply,
                GamePosition.pv,
                GamePosition.best_move,
                GamePosition.eval_cp,
                GamePosition.eval_mate,
            ).where(
                GamePosition.user_id == game.user_id,
                GamePosition.game_id == game.id,
                GamePosition.ply.in_([ply + offset for offset in _FLAW_BLOCK_PLY_OFFSETS]),
            )
        )
    ).all()
    by_ply = {row.ply: row for row in rows}
    before, at, after = by_ply.get(ply - 1), by_ply.get(ply), by_ply.get(ply + 1)
    slots = visible_tactic_slots(
        flaw_row,
        eval_cp_before=before.eval_cp if before is not None else None,
        eval_mate_before=before.eval_mate if before is not None else None,
    )
    # No row at the flaw ply: no facts, the same as blunder check's composer.
    type_line = (
        None
        if at is None
        else stored_type_line(
            game.pgn,
            ply,
            loss=flaw_row.material_loss,
            missed=flaw_row.material_missed,
            refutation_pv=after.pv if after is not None else None,
            best_line=at.pv or at.best_move,
        )
    )
    return RevealedFlaw(
        facepalm_score=facepalm_score,
        facepalm_type=facepalm_type,
        type_line=type_line,
        allowed_tactic=slots.allowed,
        missed_tactic=slots.missed,
    )


async def revealed_flaw_at(session: AsyncSession, *, game_id: int, ply: int) -> RevealedFlaw | None:
    """The flaw block of the game owner's blunder at `ply`, for a surface that holds only the
    game and the ply (Threat Check's anchor, Phase 273). None when the game or its flaw row is gone.

    The same block the puzzle reveal builds (`_revealed_flaw`), keyed on the game's owner, so a
    foreign game gives its owner's tags; nothing in it identifies the owner.
    """
    game = (await session.execute(select(Game).where(Game.id == game_id))).scalar_one_or_none()
    if game is None:
        return None
    flaw_row = (
        await session.execute(
            select(GameFlaw).where(
                GameFlaw.user_id == game.user_id, GameFlaw.game_id == game.id, GameFlaw.ply == ply
            )
        )
    ).scalar_one_or_none()
    if flaw_row is None:
        return None
    return await _revealed_flaw(
        session, game=game, flaw_row=flaw_row, flaw_owner_id=game.user_id, ply=ply
    )


async def _owner_move_san(
    session: AsyncSession, *, owner_id: int, game_id: int, ply: int
) -> str | None:
    """The move the game's owner played at `ply` (`game_positions.move_san`), None when absent."""
    position_row = (
        await session.execute(
            select(GamePosition.move_san).where(
                GamePosition.user_id == owner_id,
                GamePosition.game_id == game_id,
                GamePosition.ply == ply,
            )
        )
    ).one_or_none()
    return position_row.move_san if position_row is not None else None


def _foreign_game_info(game: Game) -> blunder_check_repository.GameInfoRow:
    """Neutral facts of a stranger's game from the loaded row (D-21, Phase 249 D-09).

    Time control, bucket, date and the owner side's rating. Nothing that identifies the owner:
    no user id, no username, no platform game id or url. `played_at` keeps its datetime type
    (the wire schema is shared with blunder check) but carries the UTC date only, at midnight.
    """
    mover_rating = game.white_rating if game.user_color == "white" else game.black_rating
    # Bug fix (Phase 263 review WR-02, D-21): this sent the stranger's start time to the second.
    # D-21 allows the date, the footer shows only the date, and an exact start time next to the
    # rating and time control narrows a public lichess game dump to about one row, so to the
    # owner's username. Truncated to the UTC date here; blunder check's own footer is untouched.
    return blunder_check_repository.GameInfoRow(
        time_control_str=game.time_control_str,
        time_control_bucket=game.time_control_bucket,
        played_at=blunder_check_repository.utc_date_only(game.played_at),
        mover_rating=mover_rating,
    )


async def reveal_for_puzzle(
    session: AsyncSession, *, user_id: int, session_id: int, position: int
) -> RevealedPuzzle | RevealNotFound | RevealNotAttempted:
    """Return the post-attempt answer key for one puzzle (reveal gate).

    Resolves the `drill_solves` row scoped by `user_id` AND `session_id`
    (IDOR guard) — a foreign or invented `(session_id, position)`
    returns `"not_found"`. `solved_at IS NULL` returns `"not_attempted"`: the
    puzzle type and in-game move are unreachable before the attempt is
    recorded.

    `Game` and `HerringPool` are OUTER joins — a `RED_HERRING` row's source
    game can be gone (still fully revealable off its `herring_pool` row), and
    an `SR_ITEM` or `FOREIGN_BLUNDER` row's source game can also be gone
    (`SET NULL`). AFTER the `not_attempted` gate: when `game is None` and the
    source is `SR_ITEM` or `FOREIGN_BLUNDER`, this returns `"not_found"`, as if
    the row did not exist (D-09: the solved foreign puzzle's outcome stays in
    `drill_solves`, the position is just not re-openable). There is no "reveal
    an orphaned item" state to invent; the puzzle simply cannot be re-shown once
    its source game is gone.

    A `FOREIGN_BLUNDER` reveal is built from the game owner's rows (the game is
    a stranger's): the played move is the owner's `game_positions.move_san`
    (D-20; the client labels it neutrally, never as the solver's), the puzzle
    type and the flaw block come from the owner's `game_flaws` row, and
    `game_info` carries only time control, bucket, date and the mover's rating
    (D-21: no username, email or user id, and `game_id` is None). The herring /
    own-puzzle ownership gate on "played in game" below is NOT loosened for this:
    it guards a different case (a herring from another user's game).
    `has_tactic_lines` is False for a foreign blunder: the pointer would need the
    withheld game id. The library game and tactic-lines endpoints are intentionally
    NOT owner-scoped (any signed-in user may read any game by id), so the nulled wire
    `game_id` is the control that keeps a foreign puzzle away from the stranger's game.

    The answer key here is deliberately thin — the puzzle type, the in-game
    move (SAN + UCI), and a tactic-lines pointer.
    The best move, the best line, and every displayed eval are computed
    CLIENT-SIDE by the grading engine (`useTrainGradingEngine.ts`'s
    `gradeMove` and reveal-time searches) — never derived here, never stored,
    never sent over the wire — because a server-stored Stockfish eval and the
    client's own WASM search are not guaranteed to agree bit-for-bit
    (Stockfish evals are not reproducible across machines), and this endpoint
    must never be a second, contradicting source of truth for a number the
    reveal panel displays.

    `has_tactic_lines` is a pointer, not a payload — the client fetches the
    steppable PV line from the pre-existing
    `GET /api/library/flaws/{game_id}/{ply}/tactic-lines` endpoint; this
    function does not re-derive any PV-to-SAN walk.

    Args:
        session: AsyncSession.
        user_id: Authenticated user's internal PK (V4: never client-supplied).
        session_id: The `drill_sessions.id` the puzzle belongs to.
        position: The puzzle's frozen 0-based order within the session.
    """
    row = (
        await session.execute(
            select(DrillSolve, Game, HerringPool)
            .outerjoin(Game, Game.id == DrillSolve.game_id)
            .outerjoin(HerringPool, HerringPool.id == DrillSolve.herring_pool_id)
            .where(
                DrillSolve.session_id == session_id,
                DrillSolve.position == position,
                DrillSolve.user_id == user_id,
            )
        )
    ).one_or_none()
    if row is None:
        return "not_found"
    solve, game, herring_row = row
    if solve.solved_at is None:
        return "not_attempted"
    if game is None and solve.source in _OWNER_KEYED_SOURCES:
        # An orphaned SR or foreign row is unservable/unrevealable: report it as
        # if the row did not exist. Never invent a new "reveal with an empty FEN"
        # state for this case.
        return "not_found"
    if solve.source == DrillSource.LEGACY_SHARP_FILLER:
        # Phase 263 D-03: the lichess set that held this puzzle's FEN is gone, so a retired
        # filler is not re-openable, the same as an orphaned own puzzle. The client's pre-deploy
        # filler already showed its answer card from the solve response.
        return "not_found"

    # Bug fix: the SAN lookup is scoped to the SOLVING user's own game, not
    # the source game's owner. `herring_pool` is a globally shared,
    # identity-blind pool, so a RED_HERRING row's `game_id` routinely points at
    # ANOTHER user's game — 453 of 499 served herrings in prod. Looking the
    # move up by `game.user_id` would label a stranger's move "Played in
    # game" in the solver's reveal (observed: a herring from another user's
    # game rendered the reveal card "Best move / Played in game: a3"), which
    # states something false: the solving user never played that move. A move
    # is only "played in game" when the solving user owns the source game, so
    # the ownership test is an explicit gate here rather than an implicit
    # empty-result from the row filter — the intent has to survive the next
    # reader. Own-game herrings and every SR_ITEM keep the label. Skipped
    # entirely when `game is None` (only reachable for a herring at this point) —
    # `played_in_game_san` degrades to None.
    played_in_game_san: str | None = None
    if game is not None and game.user_id == user_id:
        played_in_game_san = await _owner_move_san(
            session, owner_id=user_id, game_id=game.id, ply=solve.ply
        )
    elif game is not None and solve.source == DrillSource.FOREIGN_BLUNDER:
        # D-20: a foreign blunder's move is the stranger's, read off the owner's
        # rows and shown under neutral labels by the client ("Played in that
        # game"), never as the solver's. The herring gate above is deliberately
        # left strict; this is a separate source-keyed branch.
        played_in_game_san = await _owner_move_san(
            session, owner_id=game.user_id, game_id=game.id, ply=solve.ply
        )

    # game_flaws.fen is board_fen() only (no castling/en-passant) —
    # reconstruct the full FEN the same way composition did. A herring always
    # reads its FEN off the pool row (never the PGN), alive game-link or not —
    # the exception to "game is None -> degrade" above.
    if solve.source == DrillSource.RED_HERRING:
        fen = herring_row.fen if herring_row is not None else ""
    else:
        # The not_found gate above already excluded (game is None and the
        # source is SR_ITEM or FOREIGN_BLUNDER), so game is guaranteed non-None
        # here — narrowed explicitly for ty rather than suppressed.
        assert game is not None
        fen = full_fen_at_ply(game.pgn, solve.ply) or ""

    # The game move as UCI: SAN -> UCI with the same never-raise try/except
    # shape as the parse_san guards in flaws_service.
    played_in_game_move_uci: str | None = None
    if fen and played_in_game_san is not None:
        try:
            board = chess.Board(fen)
            played_in_game_move_uci = board.parse_san(played_in_game_san).uci()
        except ValueError, chess.IllegalMoveError, AssertionError:
            played_in_game_move_uci = None  # never raise on an unparseable move_san

    # Only a personalized puzzle (own or foreign) replays a flaw; a herring's game move is
    # good.
    flaw: RevealedFlaw | None = None
    game_info: blunder_check_repository.GameInfoRow | None = None
    if solve.source == DrillSource.RED_HERRING:
        puzzle_type: Literal["sharp", "soft", "herring"] = "herring"
        has_tactic_lines = False
    else:
        # Same not_found-gate invariant as above: SR_ITEM / FOREIGN_BLUNDER
        # imply game is not None by this point.
        assert game is not None
        foreign = solve.source == DrillSource.FOREIGN_BLUNDER
        # The flaw belongs to the game's owner: the solver for an own puzzle, the
        # stranger for a foreign blunder (never key it on the solver).
        flaw_owner_id = game.user_id if foreign else user_id
        flaw_row = (
            await session.execute(
                select(GameFlaw)
                .options(undefer(GameFlaw.missed_pv_lines))
                .where(
                    GameFlaw.user_id == flaw_owner_id,
                    GameFlaw.game_id == game.id,
                    GameFlaw.ply == solve.ply,
                )
            )
        ).scalar_one_or_none()
        missed_pv_lines = flaw_row.missed_pv_lines if flaw_row is not None else None
        puzzle_type = classify_puzzle_type(missed_pv_lines, mover_color_for_ply(solve.ply))
        # A foreign puzzle never points at the tactic-lines endpoint (T-263-18): the pointer
        # needs the withheld game id. That endpoint is intentionally NOT owner-scoped (it serves
        # any game by id), so the nulled wire game_id is the control, and this gate keeps the
        # client from being told to call it.
        has_tactic_lines = (
            not foreign
            and flaw_row is not None
            and (
                flaw_row.missed_tactic_motif is not None
                or flaw_row.allowed_tactic_motif is not None
            )
        )
        flaw = await _revealed_flaw(
            session, game=game, flaw_row=flaw_row, flaw_owner_id=flaw_owner_id, ply=solve.ply
        )
        if foreign:
            game_info = _foreign_game_info(game)

    return RevealedPuzzle(
        game_id=_wire_game_id(solve.source, solve.game_id),
        ply=solve.ply,
        fen=fen,
        played_in_game_san=played_in_game_san,
        played_in_game_move_uci=played_in_game_move_uci,
        puzzle_type=puzzle_type,
        # _wire_source is exhaustive over DrillSource; a two-way ternary here
        # would fail silently (no exception) for the third source.
        source=_wire_source(solve.source),
        has_tactic_lines=has_tactic_lines,
        flaw=flaw,
        game_info=game_info,
    )


__all__ = [
    "ComposedPuzzle",
    "ComposedSession",
    "ProgressSnapshot",
    "RecordedSolve",
    "RevealedFlaw",
    "RevealedPuzzle",
    "TrainSettingsRow",
    "apply_day_completion",
    "complete_days_for",
    "completed_session_in_window",
    "compose_and_materialize_session",
    "completed_sessions_on",
    "day_complete_on",
    "expire_stale_sessions",
    "get_or_create_settings",
    "get_progress",
    "get_settings",
    "get_waiting_puzzle_count",
    "load_session_puzzles",
    "open_session_for_user",
    "record_solve",
    "reveal_for_puzzle",
    "revealed_flaw_at",
    "settle_streak_snapshot",
    "upsert_settings",
]
