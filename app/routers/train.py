"""Train router: sessions, solves, reveal, progress, leaderboard, medals and settings.

Train is open to guest accounts. Every handler still scopes strictly by
`current_active_user.id` — never a client-supplied id (V4/IDOR guard) — so
opening the route to guests widens WHO can call these handlers, not what any
one caller can reach. The abuse backstop for guest-created accounts is
`guest_create_limiter` in `app/core/ip_rate_limiter.py` (5 creates per hour per IP,
keyed on the Cloudflare-resolved client IP: `Cf-Connecting-Ip` -> leftmost
`X-Forwarded-For` -> `request.client.host`) plus the one-open-session-per-user
partial unique index `uq_drill_sessions_user_open`. No Train-specific guest ceiling
or foreign-only mode is added.

Every time-dependent handler takes "now" from the `dev_now_utc` dependency
rather than calling `datetime.now()` inline, so the dev clock override can
shift the whole Train calendar (weekday mask, session expiry, due-date
ladder, streak days) without waiting real days. Outside
`ENVIRONMENT == "development"` that dependency IS the real clock — see
`app/core/dev_clock.py`.
"""

from __future__ import annotations

import datetime
from dataclasses import asdict
from typing import Annotated, Final, cast

import sentry_sdk
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.dev_clock import dev_now_utc
from app.models.user import User
from app.repositories import push_repository, train_repository
from app.repositories.blunder_check_repository import GameInfoRow
from app.repositories.library_repository import VisibleTacticSlot
from app.repositories.train_repository import ComposedSession, RevealedFlaw, TrainSettingsRow
from app.schemas.train import (
    CurrentSessionResponse,
    ArchiveList,
    ClaimMedalsRequest,
    GameInfo,
    GameMoveFlaw,
    OnboardingStep,
    PuzzleRevealResponse,
    ReviewRequest,
    ServerGradedMove,
    SolveRequest,
    SolveResponse,
    SolvedResult,
    TacticSlot,
    TrainArchiveItem,
    TrainArchiveResponse,
    TrainBlunderCheckModeProgress,
    TrainSparringModeProgress,
    TrainThreatCheckModeProgress,
    TrainLeaderboardResponse,
    TrainModeProgress,
    TrainModesProgress,
    TrainProgressResponse,
    TrainPuzzle,
    TrainSessionResponse,
    TrainSettingsResponse,
    TimeControlBucketWire,
    TrainSettingsUpdate,
    UnclaimedMedal,
    UnclaimedMedalsResponse,
    VettedMove,
)
from app.services.train_leaderboard import get_weekly_leaderboard
from app.services.train_medals import (
    claim_medals,
    finalize_due_weeks,
    get_unclaimed_medals,
)
from app.services.train_settings_service import TrainSettingsInvalidError, apply_settings_update
from app.users import current_active_user

router = APIRouter(prefix="/train", tags=["train"])


def _game_info_schema(info: GameInfoRow | None) -> GameInfo | None:
    """Map the repository's neutral game facts to the wire schema (same shape blunder check sends)."""
    if info is None:
        return None
    return GameInfo(
        time_control_str=info.time_control_str,
        time_control_bucket=cast(TimeControlBucketWire | None, info.time_control_bucket),
        played_at=info.played_at,
        mover_rating=info.mover_rating,
    )


def _tactic_slot_schema(slot: VisibleTacticSlot | None) -> TacticSlot | None:
    return None if slot is None else TacticSlot(motif=slot.motif, depth=slot.depth)


def _game_move_flaw_schema(flaw: RevealedFlaw | None) -> GameMoveFlaw | None:
    """Map the reveal's flaw block to the wire schema; None for a herring."""
    if flaw is None:
        return None
    return GameMoveFlaw(
        facepalm_score=flaw.facepalm_score,
        facepalm_type=flaw.facepalm_type,
        type_line=flaw.type_line,
        allowed_tactic=_tactic_slot_schema(flaw.allowed_tactic),
        missed_tactic=_tactic_slot_schema(flaw.missed_tactic),
    )


#: The current UTC instant, dev-clock-shiftable. Real clock outside development.
NowUtc = Annotated[datetime.datetime, Depends(dev_now_utc)]

# drill_sessions.id is int4; a larger session_id would raise in asyncpg and reach
# Sentry as a 500, so the Query bound turns it into a 422 before any SQL runs.
_SESSION_ID_MAX: Final = 2**31 - 1
# drill_solves.position is SmallInteger; a larger value would overflow in asyncpg and
# reach Sentry as a 500, so the Path bound turns it into a 422 before any SQL runs.
_DRILL_POSITION_MAX: Final = 2**15 - 1
# Archive page size: 20 by default, capped so one request replays at most 50 PGNs.
ARCHIVE_PAGE_SIZE_DEFAULT: Final = 20
ARCHIVE_PAGE_SIZE_MAX: Final = 50
# A huge offset could overflow in asyncpg and reach Sentry as a 500, so the Query
# bound turns it into a 422 before any SQL runs (same reasoning as _SESSION_ID_MAX).
_ARCHIVE_OFFSET_MAX: Final = 2**31 - 1


def _session_response(composed: ComposedSession) -> TrainSessionResponse:
    """Map a repository `ComposedSession` to the wire schema (shared by the read and the compose)."""
    puzzles: list[TrainPuzzle] = []
    for p in composed.puzzles:
        # `ComposedPuzzle.game_id` and `TrainPuzzle.game_id` are both
        # `int | None` — a herring composed from an already-orphaned pool row
        # (its source game deleted before this composition ran) legitimately
        # has `game_id=None` here. No narrowing needed; the client hides the
        # (n/a) Analyze deep-link for a null game_id.
        puzzles.append(
            TrainPuzzle(
                position=p.position,
                game_id=p.game_id,
                ply=p.ply,
                fen=p.fen,
                side_to_move=p.side_to_move,
                last_move_uci=p.last_move_uci,
                key_move_uci=p.key_move_uci,
                puzzle_type=p.puzzle_type,
                runner_up_uci=p.runner_up_uci,
                server_graded_moves=[
                    ServerGradedMove(uci=m.uci, tier=m.tier) for m in p.server_graded_moves
                ],
            )
        )
    solved_results = [
        SolvedResult(
            correct_guess=r.correct_guess,
            move_quality=r.move_quality,
            source=r.source,
            item_status=r.item_status,
            due_date=r.due_date,
        )
        for r in composed.solved_results
    ]
    return TrainSessionResponse(
        session_id=composed.session_id,
        session_date=composed.session_date,
        expires_on=composed.expires_on,
        puzzle_count=composed.puzzle_count,
        requested_count=composed.requested_count,
        solved_count=composed.solved_count,
        blob_pending_count=composed.blob_pending_count,
        puzzles=puzzles,
        solved_results=solved_results,
        own_puzzle_count=composed.own_puzzle_count,
    )


@router.get("/sessions/current", response_model=CurrentSessionResponse)
async def read_current_session(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
) -> CurrentSessionResponse:
    """Today's puzzles session for the landing, null when none is open or done (Phase 269).

    Never composes: the landing shows the fresh state from `/train/progress` on null, and the
    session is composed by `POST /sessions` when the user presses Start. The user id always
    comes from `current_active_user.id` (V4/IDOR guard).
    """
    try:
        current = await train_repository.read_current_session(
            session, user_id=user.id, now_utc=now_utc
        )
        # The resume path's lazy completion may have written (see `_resume_session`).
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id)})
        sentry_sdk.capture_exception()
        raise
    return CurrentSessionResponse(
        today=current.today,
        session=None if current.composed is None else _session_response(current.composed),
    )


@router.post("/sessions", response_model=TrainSessionResponse)
async def compose_or_resume_session(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
) -> TrainSessionResponse:
    """Compose (or resume) a Train session on Start/Resume: the user's SR items plus red herrings
    and other players' blunders. Stamps the session's `entered_at` (Phase 269 D-04).

    The user id always comes from `current_active_user.id` — never from a
    request body or path parameter (V4/IDOR guard).
    """
    try:
        # Phase 269 D-06: composition moved from the page mount to the Start press, so its
        # latency is now on the user's click. The span separates it from the cheap reads.
        with sentry_sdk.start_span(op="train.compose", name="compose_and_materialize_session"):
            composed = await train_repository.compose_and_materialize_session(
                session, user_id=user.id, now_utc=now_utc
            )
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id)})
        sentry_sdk.capture_exception()
        raise
    return _session_response(composed)


@router.post("/sessions/{session_id}/solve", response_model=SolveResponse)
async def solve_puzzle(
    session_id: int,
    body: SolveRequest,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
) -> SolveResponse:
    """Record one puzzle's outcome and advance the interval ladder.

    The user id always comes from `current_active_user.id` — never from a
    request body or path parameter (V4/IDOR guard), mirroring
    `app/routers/users.py`'s update handlers.
    """
    try:
        recorded = await train_repository.record_solve(
            session,
            user_id=user.id,
            session_id=session_id,
            position=body.position,
            guess=body.guess,
            played_move=body.played_move,
            move_quality=body.move_quality,
            now_utc=now_utc,
            # exclude_none keeps unmeasured keys out of the patch so the merge
            # never writes a JSON null value.
            telemetry=(
                body.telemetry.model_dump(exclude_none=True) if body.telemetry is not None else None
            ),
            # The already-validated re-check record, or None.
            recheck=body.recheck,
            # The already-validated phone grade record, or None.
            phone_grade=body.phone_grade,
        )
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id), "session_id": session_id})
        sentry_sdk.capture_exception()
        raise
    if recorded is None:
        await session.rollback()
        raise HTTPException(status_code=404, detail="Puzzle not found")
    await session.commit()
    return SolveResponse(
        correct_guess=recorded.correct_guess,
        correct_move=recorded.correct_move,
        move_quality=recorded.move_quality,
        puzzle_type=recorded.puzzle_type,
        source=recorded.source,
        item_status=recorded.item_status,
        streak=recorded.streak,
        due_date=recorded.due_date,
        session_complete=recorded.session_complete,
        # The domain VettedMove maps field-by-field onto its wire twin — only uci/quality
        # cross the wire.
        vetted_moves=[VettedMove(uci=v.uci, quality=v.quality) for v in recorded.vetted_moves],
        graded_es_before=recorded.graded_es_before,
        graded_es_after=recorded.graded_es_after,
        disagreement=recorded.disagreement,
    )


@router.post("/sessions/{session_id}/solves/{position}/review", status_code=204)
async def record_puzzle_review(
    session_id: Annotated[int, Path(ge=1, le=_SESSION_ID_MAX)],
    position: Annotated[int, Path(ge=0, le=_DRILL_POSITION_MAX)],
    body: ReviewRequest,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
) -> None:
    """Merge one puzzle's review telemetry into the caller's solved row.

    The client flushes once per puzzle on Next and on page unload. Bearer
    auth through `current_active_user` works from a keepalive fetch. The
    user id only ever comes from `current_active_user`. A row that is missing,
    unsolved or owned by someone else is a 404 (not 403) so a foreign id is
    indistinguishable from a missing one. No `now_utc` dependency: the durations
    are client-measured, so the unload fetch needs no dev-clock header.

    The body may also carry the phone's late grading reading,
    which is written write-once to its own column and never into telemetry.
    """
    try:
        found = await train_repository.merge_solve_telemetry(
            session,
            user_id=user.id,
            session_id=session_id,
            position=position,
            # The phone grade record never enters telemetry; it goes to its
            # own column via the separate argument below.
            patch=body.model_dump(exclude_none=True, exclude={"phone_grade"}),
            phone_grade=body.phone_grade,
        )
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id), "session_id": session_id})
        sentry_sdk.capture_exception()
        raise
    if not found:
        await session.rollback()
        raise HTTPException(status_code=404, detail="Puzzle not found")
    await session.commit()


@router.get("/sessions/{session_id}/puzzles/{position}/reveal", response_model=PuzzleRevealResponse)
async def reveal_puzzle(
    session_id: int,
    position: int,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
) -> PuzzleRevealResponse:
    """Return the post-attempt answer key for one puzzle.

    409 while `solved_at` is still NULL: the in-game move and the reveal payload
    are unreachable before the attempt is recorded.
    """
    try:
        result = await train_repository.reveal_for_puzzle(
            session, user_id=user.id, session_id=session_id, position=position
        )
    except Exception:
        sentry_sdk.set_context("train", {"user_id": str(user.id), "session_id": session_id})
        sentry_sdk.capture_exception()
        raise
    if result == "not_found":
        raise HTTPException(status_code=404, detail="Puzzle not found")
    if result == "not_attempted":
        raise HTTPException(status_code=409, detail="Puzzle not yet attempted")
    return PuzzleRevealResponse(
        game_id=result.game_id,
        ply=result.ply,
        fen=result.fen,
        played_in_game_san=result.played_in_game_san,
        played_in_game_move_uci=result.played_in_game_move_uci,
        puzzle_type=result.puzzle_type,
        source=result.source,
        has_tactic_lines=result.has_tactic_lines,
        flaw=_game_move_flaw_schema(result.flaw),
        game_info=_game_info_schema(result.game_info),
    )


@router.get("/progress", response_model=TrainProgressResponse)
async def get_train_progress(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
) -> TrainProgressResponse:
    """Return the per-day tick snapshot + honest mastered/parked counts.

    This GET legitimately commits: settlement is lazy-on-read, so a
    successful call may advance `train_settings.streak_count`/
    `shield_level`/`streak_settled_through`/`pool_eligible_since` (a
    guarded, monotonic, idempotent write — see
    `train_repository.settle_streak_snapshot`/`_stamp_pool_eligibility`) in
    addition to the ordinary settings create-on-first-touch.
    """
    try:
        progress = await train_repository.get_progress(session, user_id=user.id, now_utc=now_utc)
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id)})
        sentry_sdk.capture_exception()
        raise
    return TrainProgressResponse(
        session_streak_count=progress.session_streak_count,
        shield_level=progress.shield_level,
        current_week_completed=progress.current_week_completed,
        current_week_required=progress.current_week_required,
        streak_reset_notice=progress.streak_reset_notice,
        mastered_count=progress.mastered_count,
        parked_count=progress.parked_count,
        waiting_count=progress.waiting_count,
        pool_state=progress.pool_state,
        next_due_date=progress.next_due_date,
        badge_visible=progress.badge_visible,
        modes=TrainModesProgress(
            puzzles=TrainModeProgress(**asdict(progress.modes.puzzles)),
            blunder_check=TrainBlunderCheckModeProgress(**asdict(progress.modes.blunder_check)),
            threat_check=TrainThreatCheckModeProgress(**asdict(progress.modes.threat_check)),
            sparring=TrainSparringModeProgress(**asdict(progress.modes.sparring)),
        ),
        day_complete=progress.day_complete,
        pending_count=progress.pending_count,
        blunder_check_notice=progress.blunder_check_notice,
        threat_check_notice=progress.threat_check_notice,
        sparring_notice=progress.sparring_notice,
    )


async def _finalize_medal_weeks(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> None:
    """Lazily finalize closed weeks, then commit.

    A finalization failure must never fail the board: roll back, report to Sentry and
    let the caller serve this week's board as before.
    """
    try:
        await finalize_due_weeks(session, now_utc=now_utc)
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user_id)})
        sentry_sdk.capture_exception()


@router.get("/archive", response_model=TrainArchiveResponse)
async def get_train_archive(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    list_: Annotated[ArchiveList, Query(alias="list")] = "mastered",
    limit: Annotated[int, Query(ge=1, le=ARCHIVE_PAGE_SIZE_MAX)] = ARCHIVE_PAGE_SIZE_DEFAULT,
    offset: Annotated[int, Query(ge=0, le=_ARCHIVE_OFFSET_MAX)] = 0,
) -> TrainArchiveResponse:
    """Return one page of the user's mastered or parked puzzles, newest solve first.

    Read-only, so no commit. The user id comes only from `current_active_user`
    (V4/IDOR guard) and guests are allowed. ACTIVE puzzles cannot be listed:
    `list` admits only `mastered` and `parked`. Items carry the board of the Flaw
    card, best move included: archived puzzles are never served again.
    """
    try:
        page = await train_repository.get_archive_page(
            session, user_id=user.id, list_name=list_, limit=limit, offset=offset
        )
    except Exception:
        sentry_sdk.set_context("train", {"user_id": str(user.id), "list": list_})
        sentry_sdk.capture_exception()
        raise
    return TrainArchiveResponse(
        items=[
            TrainArchiveItem(
                game_id=row.game_id,
                ply=row.ply,
                fen_after=row.fen_after,
                played_move_uci=row.played_move_uci,
                played_move_san=row.played_move_san,
                best_move=row.best_move,
                reply_move=row.reply_move,
                allowed_tactic_motif=row.allowed_tactic_motif,
                allowed_tactic_depth=row.allowed_tactic_depth,
                missed_tactic_motif=row.missed_tactic_motif,
                missed_tactic_depth=row.missed_tactic_depth,
                severity=row.severity,
                facepalm_score=row.facepalm_score,
                facepalm_type=row.facepalm_type,
                type_line=row.type_line,
                user_color=row.user_color,
                last_solved_at=row.last_solved_at,
                fail_count=row.fail_count,
                white_username=row.white_username,
                black_username=row.black_username,
                white_rating=row.white_rating,
                black_rating=row.black_rating,
                played_at=row.played_at,
                time_control_bucket=row.time_control_bucket,
                time_control_str=row.time_control_str,
            )
            for row in page.rows
        ],
        total=page.total,
    )


@router.get("/leaderboard", response_model=TrainLeaderboardResponse)
async def get_train_leaderboard(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
    session_id: Annotated[int | None, Query(ge=1, le=_SESSION_ID_MAX)] = None,
) -> TrainLeaderboardResponse:
    """Return this week's Points and Accuracy leaderboards for the viewer.

    `session_id` is optional: when given, each board's viewer standing also carries
    `rank_without_session`. Only the caller's own session is ever subtracted,
    so another user's session id changes nothing.

    The viewer id comes only from `current_active_user`. Guests are allowed;
    visibility is enforced server-side so a hidden user or guest never
    appears in, or moves a rank on, anyone else's board. The handler
    commits the lazy medal finalization first (an idempotent, guarded write, like
    GET /progress), then reads.
    """
    # Copy what the handler needs out of the User now: FastAPI caches
    # get_async_session per request, so current_active_user loaded this User into the
    # same session, and a rollback in the finalizer expires every instance in it. A
    # later attribute read would then lazy-load (MissingGreenlet under asyncio).
    user_id = user.id
    is_guest = user.is_guest
    hidden = user.leaderboard_hidden
    await _finalize_medal_weeks(session, user_id=user_id, now_utc=now_utc)
    try:
        result = await get_weekly_leaderboard(
            session,
            viewer_id=user_id,
            viewer_is_guest=is_guest,
            viewer_hidden=hidden,
            now_utc=now_utc,
            session_id=session_id,
        )
    except Exception:
        sentry_sdk.set_context("train", {"user_id": str(user_id), "session_id": str(session_id)})
        sentry_sdk.capture_exception()
        raise
    return TrainLeaderboardResponse.model_validate(result)


@router.get("/medals/unclaimed", response_model=UnclaimedMedalsResponse)
async def get_unclaimed_train_medals(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
) -> UnclaimedMedalsResponse:
    """The caller's medals not yet celebrated, newest week first.

    The caller id comes only from `current_active_user`; there is no user parameter and
    the response carries no ids. The lazy finalizer runs first so a week that
    just closed already has its medals here, even if this is the first request of the
    week. Guests never have snapshot rows, so their list is empty.
    """
    # Copy the id out before the finalizer: a rollback there expires the request-cached
    # session's User instance, and a later attribute read would lazy-load.
    user_id = user.id
    await _finalize_medal_weeks(session, user_id=user_id, now_utc=now_utc)
    try:
        items = await get_unclaimed_medals(session, user_id=user_id)
    except Exception:
        sentry_sdk.set_context("train", {"user_id": str(user_id)})
        sentry_sdk.capture_exception()
        raise
    return UnclaimedMedalsResponse(medals=[UnclaimedMedal.model_validate(item) for item in items])


@router.post("/medals/claim", status_code=204)
async def claim_train_medals(
    body: ClaimMedalsRequest,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
) -> None:
    """Mark the shown medals as celebrated.

    The caller id comes only from `current_active_user`; the body carries only
    (week_start, board) keys, so a foreign or unknown key matches nothing.
    Only the posted keys are claimed, never "all unclaimed": a medal finalized between
    the read and the tap stays unclaimed for the next visit. A repeat is a no-op and a
    guest has nothing to claim, both 204. No analytics event: the `celebrated_at` row is
    the record.
    """
    user_id = user.id
    try:
        await claim_medals(
            session,
            user_id=user_id,
            keys=[(key.week_start, key.board) for key in body.medals],
            now_utc=now_utc,
        )
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user_id)})
        sentry_sdk.capture_exception()
        raise


async def _settings_response(
    session: AsyncSession, settings_row: TrainSettingsRow, *, user_id: int
) -> TrainSettingsResponse:
    """Project a settings row plus the account-level mobile-subscription fact.

    Shared by GET/PUT /settings and POST /onboarding/{step} so all three return
    the identical shape the client `setQueryData`s into one cache.
    """
    return TrainSettingsResponse(
        timezone=settings_row.timezone,
        weekday_mask=settings_row.weekday_mask,
        puzzles_per_session=settings_row.puzzles_per_session,
        blunder_check_per_session=settings_row.blunder_check_per_session,
        blunder_check_level=settings_row.blunder_check_level,
        threat_check_per_session=settings_row.threat_check_per_session,
        sparring_games_per_day=settings_row.sparring_games_per_day,
        reminder_enabled=settings_row.reminder_enabled,
        reminder_hour=settings_row.reminder_hour,
        reminder_intent_at=settings_row.reminder_intent_at,
        intro_seen_at=settings_row.intro_seen_at,
        sr_explained_at=settings_row.sr_explained_at,
        reveal_tour_stage=settings_row.reveal_tour_stage,
        has_mobile_subscription=await push_repository.has_mobile_subscription(
            session, user_id=user_id
        ),
    )


@router.get("/settings", response_model=TrainSettingsResponse)
async def get_train_settings(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
) -> TrainSettingsResponse:
    """Return the user's Train settings, creating the defaults on first touch."""
    settings_row = await train_repository.get_or_create_settings(session, user_id=user.id)
    await session.commit()
    return await _settings_response(session, settings_row, user_id=user.id)


@router.put("/settings", response_model=TrainSettingsResponse)
async def update_train_settings(
    body: TrainSettingsUpdate,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
) -> TrainSettingsResponse:
    """Persist the user's Train settings (timezone, weekday mask, session size).

    Deliberately does NOT re-snap existing `drill_items.due_date` values when
    `weekday_mask` changes: a due date landing on a newly unscheduled day
    simply means the item is already due (`due_date <= today`), which
    composition already handles correctly — a re-snap would add a
    migration-shaped side effect for no behavioral gain (the one place this
    handler deliberately does NOT follow `users.py`'s diff-driven-side-effect
    pattern).

    This PUT settles every elapsed unsettled scheduled day using the OLD
    `weekday_mask`/timezone BEFORE persisting the new values
    (`train_repository.upsert_settings`'s settle-before-mutate step), so a user
    who reschedules after inactive days has those days judged by the schedule
    that was in force.

    The handler delegates to `train_settings_service.apply_settings_update`: the session sizes
    (puzzles 0-50, blunder check 0-30, Threat Check 0-18 in steps of 3) are editable at any time
    and the change acts on today's open sessions and today's streak in the same request (Phase
    251 D-04, D-06, Phase 282 D-16). A body that would leave every size at 0 answers 422 (D-05).

    This endpoint also round-trips `reminder_enabled`/`reminder_hour`.

    Also round-trips `reminder_intent_at`. It is required-but-nullable on
    `TrainSettingsUpdate` (not defaulted), so a body that omits the key 422s rather than
    silently clearing a previously-recorded install intent -- the full-replace contract's
    loud-failure guarantee.
    """
    try:
        settings_row = await apply_settings_update(
            session,
            user_id=user.id,
            timezone=body.timezone,
            weekday_mask=body.weekday_mask,
            puzzles_per_session=body.puzzles_per_session,
            blunder_check_per_session=body.blunder_check_per_session,
            blunder_check_level=body.blunder_check_level,
            threat_check_per_session=body.threat_check_per_session,
            sparring_games_per_day=body.sparring_games_per_day,
            reminder_enabled=body.reminder_enabled,
            reminder_hour=body.reminder_hour,
            reminder_intent_at=body.reminder_intent_at,
            now_utc=now_utc,
        )
    except TrainSettingsInvalidError as exc:
        # Every mode off (D-05) once the optional fields are resolved against the stored row:
        # expected user input, so no Sentry capture. Nothing was written (the check runs first).
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await session.commit()
    return await _settings_response(session, settings_row, user_id=user.id)


@router.post("/onboarding/{step}", response_model=TrainSettingsResponse)
async def stamp_onboarding_step(
    step: OnboardingStep,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
    now_utc: NowUtc,
) -> TrainSettingsResponse:
    """Record completion of one bot-onboarding step.

    Only a COMPLETED stepper counts: the client calls this once the user
    reaches the stepper's last step, never on an abandoned/partial one — an
    abandoned stepper leaves its state untouched and replays next time.
    `intro` / `sr_explained` stamp their seen-timestamp first-write-wins;
    `reveal_tour_N` advances `reveal_tour_stage` to N, forward-only (a replayed
    or out-of-order POST is a no-op). Returns
    the full `TrainSettingsResponse` so the client can `setQueryData` on the
    shared `['train','settings']` cache without a second fetch.

    `step` arrives as a `Literal` path parameter — FastAPI 422s any value
    outside `OnboardingStep`'s five names (including the retired
    walkthrough name) before this body ever runs, so there is no
    hand-rolled validation and no body schema at all.

    The user id always comes from `current_active_user.id` — never from a
    request body or path parameter (V4/IDOR guard), mirroring every other
    `/train/*` handler in this file.
    """
    try:
        settings_row = await train_repository.stamp_onboarding_step(
            session, user_id=user.id, step=step, now_utc=now_utc
        )
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id)})
        sentry_sdk.capture_exception()
        raise
    return await _settings_response(session, settings_row, user_id=user.id)


@router.post("/blunder-check-notice/dismiss", status_code=204)
async def dismiss_blunder_check_notice(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
) -> None:
    """Dismiss the one-time "blunder check is now a Train mode" launch notice (D-21).

    No body, idempotent: it clears only the caller's own stamp (user id from
    `current_active_user`, never client-supplied) and answers 204 whether or not a stamp was set.
    """
    try:
        await train_repository.dismiss_blunder_check_notice(session, user_id=user.id)
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id)})
        sentry_sdk.capture_exception()
        raise


@router.post("/sparring-notice/dismiss", status_code=204)
async def dismiss_sparring_notice(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
) -> None:
    """Dismiss the one-time Sparring launch notice (Phase 288), as the two below."""
    try:
        await train_repository.dismiss_sparring_notice(session, user_id=user.id)
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id)})
        sentry_sdk.capture_exception()
        raise


@router.post("/threat-check-notice/dismiss", status_code=204)
async def dismiss_threat_check_notice(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    user: Annotated[User, Depends(current_active_user)],
) -> None:
    """Dismiss the one-time "Threat Check is now a Train mode" launch notice (Phase 282 D-19).

    No body, idempotent: it clears only the caller's own stamp (user id from
    `current_active_user`, never client-supplied) and answers 204 whether or not a stamp was set.
    """
    try:
        await train_repository.dismiss_threat_check_notice(session, user_id=user.id)
        await session.commit()
    except Exception:
        await session.rollback()
        sentry_sdk.set_context("train", {"user_id": str(user.id)})
        sentry_sdk.capture_exception()
        raise


__all__ = ["router"]
