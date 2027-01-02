"""Threat Check sessions, answers and solutions (Phase 273 D-09 to D-13, D-16, D-17, D-35, D-48).

The key (verdicts and accepted moves) stays on the server until a question is answered (AC-9): a
prompt carries only the moves that lead to the question; a grade reveals only its own result; the
solution endpoint refuses while the window is open. Every lookup is scoped by the authenticated
user's id.

A window is played through (Phase 283 D-01): every question is asked whatever the answers before
it, and the window ends with the answer to its last question. Its outcome is CLEARED when every
answer passed, else the kind of the first wrong one (D-05). Two things end it earlier: a session
that closes over it (`_settle_shown_windows`), and nothing else.

Clock (D-11): a prompt's `prompted_at` is when its clock starts, the issue time plus the animation
allowance of the game moves the client plays toward it, and the feedback hold of the answer just
before (Phase 283 D-19; until then of a drawn arrow only, 282 D-39). An answer later than the deadline plus
ANSWER_GRACE_MS is a timeout whatever was sent; a reload settles an expired prompt the same way.

A session belongs to a local day (Phase 282 D-15), as a Blunder Check session does: it gets its
day and its expiry when it is opened, one session is played per session day (a second Start shows
the finished one), and an open session whose day has passed is closed at the next Start, its
unstarted windows going back to the stock. Its size is the trainer's `threat_check_per_session`
(D-16), applied when the session opens and when the setting changes.

An arrow outside the graded lines needs an engine search before its grade is known (D-48). That
search runs with no database connection and no trainer lock (Phase 282 D-22): the answer is
claimed in one short transaction (`answer` and `arrow_uci` written, `result` still empty), searched,
and graded in a second one. A claimed answer whose grading never finished (the process died, the
request was cut) is graded by the next read of its window (`_grade_claimed`).

After the last question of a sequence, whatever the answer there, the trainer plays a move on the
board (Phase 282 D-33), graded as Blunder Check's better move. That answer's response carries the
question's threats, a deliberate exception to AC-9: the task is "you know the threat, now find a good
move". The game's own move stays on the server until the solution. A window whose better move is
still to be played counts as open wherever the session asks for its next window
(`repo.pending_better_moves`), so a reload offers the step again.
"""

from __future__ import annotations

import datetime
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Final, Literal, cast

import chess
import sentry_sdk
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.disagree_report import DisagreeReport
from app.models.drill_solve import DrillMoveQuality
from app.models.threat_check import (
    CORRECT_RESULTS,
    AnswerKind,
    AnswerResult,
    QuestionVerdict,
    ThreatCheckAnswer,
    ThreatCheckQuestion,
    ThreatCheckSession,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
    WindowOutcome,
)
from app.repositories import (
    blunder_check_repository,
    disagree_report_repository,
    train_repository,
)
from app.repositories import threat_check_repository as repo
from app.repositories.blunder_check_repository import GameInfoRow
from app.repositories.train_repository import RevealedFlaw, revealed_flaw_at
from app.schemas.disagree_report import ReportReason
from app.services import threat_check_prep as prep
from app.services.blunder_check_grading import (
    MOVE_QUALITY_BY_TIER,
    MoveTierName,
    better_move_graded_moves,
    is_legal_uci,
    resolve_better_move_tier,
    score_pct,
)
from app.services.threat_check_grading import (
    OUTCOME_FOR_RESULT,
    Grade,
    arrow_matches,
    grade_answer,
    question_points,
)
from app.services.threat_check_rules import (
    ANSWER_GRACE_MS,
    FEEDBACK_HOLD_MS,
    MOVE_ANIMATION_MS,
    QUESTION_SECONDS,
)
from app.services.threat_grader import null_move_board
from app.services.threat_search import search_arrow_line
from app.services.threat_check_windows import SlotPlan, draw_slot_plan
from app.services.train_pool import ServerGradedMove
from app.services.train_scheduler import DEFAULT_TIMEZONE, local_today, session_window
from app.services.train_score import MOVE_QUALITY_TIER
from app.services.trainer_level import trainer_level

VerdictWire = Literal["threat", "unclear", "none"]
ResultWire = Literal[
    "caught",
    "correct_none",
    "accepted_unclear",
    "missed",
    "wrong_arrow",
    "false_alarm",
    "timeout",
    "smaller_threat",
]
OutcomeWire = Literal["cleared", "missed", "wrong_arrow", "false_alarm", "timeout"]
AnswerKindWire = Literal["arrow", "no_threat", "timeout"]
WindowStateWire = Literal["pending", "active", "ended"]

MS_PER_SECOND: Final = 1000
_FULL_TIMER_MS: Final = QUESTION_SECONDS * MS_PER_SECOND
_SQUARES_LEN: Final = 4
# threat_check_answers.server_elapsed_ms is int4.
_INT4_MAX: Final = 2**31 - 1

RESULT_WIRE: Final[dict[AnswerResult, ResultWire]] = {
    AnswerResult.CAUGHT: "caught",
    AnswerResult.CORRECT_NONE: "correct_none",
    AnswerResult.ACCEPTED_UNCLEAR: "accepted_unclear",
    AnswerResult.MISSED: "missed",
    AnswerResult.WRONG_ARROW: "wrong_arrow",
    AnswerResult.FALSE_ALARM: "false_alarm",
    AnswerResult.TIMEOUT: "timeout",
    AnswerResult.SMALLER_THREAT: "smaller_threat",
}
OUTCOME_WIRE: Final[dict[WindowOutcome, OutcomeWire]] = {
    WindowOutcome.CLEARED: "cleared",
    WindowOutcome.MISSED: "missed",
    WindowOutcome.WRONG_ARROW: "wrong_arrow",
    WindowOutcome.FALSE_ALARM: "false_alarm",
    WindowOutcome.TIMEOUT: "timeout",
}
VERDICT_WIRE: Final[dict[QuestionVerdict, VerdictWire]] = {
    QuestionVerdict.THREAT: "threat",
    QuestionVerdict.UNCLEAR: "unclear",
    QuestionVerdict.NONE: "none",
}
_ANSWER_KIND: Final[dict[AnswerKindWire, AnswerKind]] = {
    "arrow": AnswerKind.ARROW,
    "no_threat": AnswerKind.NO_THREAT,
    "timeout": AnswerKind.TIMEOUT,
}
_WRONG_ARROW_RESULTS: Final = frozenset({AnswerResult.WRONG_ARROW, AnswerResult.FALSE_ALARM})


class ThreatCheckNotFoundError(Exception):
    """The session or window does not exist for this user (404)."""


# The 409 a Start answers while the mode is switched off in the settings (Phase 282 D-16).
MODE_OFF_DETAIL: Final = "Threat Check is switched off"
# The 409 of a start, a begin, an answer or a better move on a window of a session that is no longer
# open (Phase 282 D-15: a size change closed it, or the first Start after its day passed did; until
# that Start a session left open overnight can still be played out). Ended windows keep their
# solutions.
SESSION_CLOSED_DETAIL: Final = "Session is not open"
# The 409s of the better-move step (D-33): a second submit, and a window without the step (it ended
# on an earlier question, or is still being played).
BETTER_MOVE_DONE_DETAIL: Final = "Better move already played"
NO_BETTER_MOVE_DETAIL: Final = "No better move to play"
# The 409 of a solution or a report before the window is over, its better move included.
WINDOW_OPEN_DETAIL: Final = "Window is still open"


class ThreatCheckConflictError(Exception):
    """The request does not fit the window's state (409)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ThreatCheckIllegalMoveError(Exception):
    """The arrow is not a legal move of the opponent after the pass, or the better move not a legal
    move of the player (422)."""


# ---------------------------------------------------------------------------
# Session progress
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WindowProgressData:
    position: int
    state: WindowStateWire
    outcome: OutcomeWire | None
    points_scored: int
    points_possible: int | None  # None until the window has ended (AC-9)


@dataclass(frozen=True)
class SessionProgress:
    session_id: int
    window_count: int
    current_position: int | None
    session_points: int
    windows: list[WindowProgressData]
    # Phase 282 D-15: the session of a day that is already done (a second Start that day). The
    # client goes straight to its score.
    completed: bool = False


def _outcome_wire(outcome: int | None) -> OutcomeWire | None:
    return None if outcome is None else OUTCOME_WIRE[WindowOutcome(outcome)]


def _state(row: ThreatCheckSessionWindow, is_over: bool) -> WindowStateWire:
    if is_over:
        return "ended"
    return "active" if row.started_at is not None else "pending"


async def _pending_better_moves(
    session: AsyncSession, header: ThreatCheckSession
) -> frozenset[int]:
    """The session's windows (served ids) with a better move to play (D-33). None in a closed
    session: the step cannot be played there."""
    if header.status != "open":
        return frozenset()
    return await repo.pending_better_moves(session, session_id=header.id)


async def _progress(session: AsyncSession, header: ThreatCheckSession) -> SessionProgress:
    rows = await repo.session_windows(session, session_id=header.id)
    # A closed session has no window to play, also when a resize completed it over a window that
    # was shown but never ended (D-16).
    is_open = header.status == "open"
    pending = await _pending_better_moves(session, header)
    # D-33: a window waiting for its better move is not over, so it stays the current one after a
    # reload, and its result waits for the solution.
    over = {row.id for row in rows if row.outcome is not None and row.id not in pending}
    open_positions = [row.position for row in rows if row.id not in over and is_open]
    return SessionProgress(
        session_id=header.id,
        window_count=header.window_count,
        current_position=min(open_positions) if open_positions else None,
        # Bug fix (Phase 282 review): a closed session can hold a window that was shown and never
        # ended. Its points count nowhere else (finish, boards), so they are left out here too.
        session_points=sum(row.points_scored for row in rows if is_open or row.id in over),
        completed=header.status == "completed",
        windows=[
            WindowProgressData(
                position=row.position,
                state=_state(row, row.id in over),
                outcome=_outcome_wire(row.outcome) if row.id in over else None,
                points_scored=row.points_scored,
                # Review fix (273 close, AC-9): a window's possible points give away how many
                # of its questions hold a threat ((points - questions) / 2), so they stay on
                # the server until the window has ended.
                points_possible=row.points_possible if row.id in over or not is_open else None,
            )
            for row in rows
        ],
    )


async def _replace_gone_windows(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int
) -> bool:
    """Phase 282 D-25: a prepared window whose game was deleted since is not served. Its slot
    takes another window (own stock first for an own slot, the pool first for a foreign one, as
    at composition), and is dropped when neither has one. False when the session has no window
    left: it is deleted and the start composes a new one.

    Review finding (273 close): the stock and the pool skip a window without a game, but a
    session prepared before the delete still held it, and it was served with no game to open.
    """
    gone = await repo.gone_game_slots(session, session_id=header.id)
    if not gone:
        return True
    level = await trainer_level(session, user_id=user_id)
    plan = [SlotPlan("own" if slot.is_own else "foreign", slot.kind) for slot in gone]
    picked = await prep.compose_windows(session, user_id=user_id, plan=plan, level=level)
    if not picked and len(gone) == header.window_count:
        await repo.delete_session(session, header=header)
        return False
    for slot, (window, is_own) in zip(gone, picked, strict=False):
        await repo.replace_slot_window(
            session, session_window_id=slot.session_window_id, window=window, is_own=is_own
        )
    unfilled = [slot.session_window_id for slot in gone[len(picked) :]]
    await repo.remove_slots(session, header=header, session_window_ids=unfilled)
    return True


async def _fit_prepared(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int, size: int
) -> None:
    """Phase 282 D-16: a prepared session takes the trainer's current size as it opens. A longer
    one loses its last slots (their windows stay prepared for the next session); a shorter one
    is topped up from the own leftovers and the pool, as far as they reach."""
    if header.window_count > size:
        rows = await repo.session_windows(session, session_id=header.id)
        surplus = [row.id for row in rows if row.position >= size]
        await repo.remove_slots(session, header=header, session_window_ids=surplus)
    elif header.window_count < size:
        await _extend(session, header, user_id=user_id, size=size)


async def _extend(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int, size: int
) -> None:
    """Append the windows the session lacks to reach `size`, from the own stock and the pool."""
    level = await trainer_level(session, user_id=user_id)
    plan = await prep.plan_for_trainer(
        session, user_id=user_id, plan=draw_slot_plan(prep.new_rng(), size - header.window_count)
    )
    windows = await prep.compose_windows(session, user_id=user_id, plan=plan, level=level)
    await repo.append_slots(session, header=header, windows=windows)


async def _settle_shown_windows(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int, now_utc: datetime.datetime
) -> None:
    """End every window of a closing session that was being played: a question on the clock is
    settled as a timeout, and the window ends there (Phase 283 D-08). Its later questions stay
    unanswered and their points count as possible.

    Bug fix (Phase 282 review, two reviewers): a timeout was written only when the client came
    back to the window. A trainer who left a doubtful question, let the day run out or closed
    the session with the size setting, kept the window off the boards: Score % could be held
    near 100% by walking away. The window now ends as the server would have ended it on the next
    read, at the moment its clock ran out (or now, when the session is closed during the clock).

    Phase 283: a window that waits at a Ready gate between two questions (`start_window` put it
    there after a question ran out) ends too when one of its answers was wrong, at its last
    answer. Left open, a played-through window with a mistake could be kept off the boards by
    never pressing Ready again.

    A window at its first Ready gate has no question on the clock and stays without an outcome,
    and so does a claimed answer whose search never finished (it was answered in time)."""
    for slot in await repo.session_windows(session, session_id=header.id):
        if slot.started_at is None or slot.outcome is not None:
            continue
        loaded = await _load(session, user_id=user_id, session_id=header.id, position=slot.position)
        open_row = _open_row(loaded)
        if open_row is None:
            _end_between_questions(loaded)
            continue
        if _is_claimed(open_row):
            continue
        ended_at = min(now_utc, _deadline(open_row))
        await _apply_answer(
            session, loaded, open_row, AnswerKind.TIMEOUT, None, None, ended_at, then="end"
        )
    await session.flush()


async def _complete_and_credit(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int, now_utc: datetime.datetime
) -> None:
    """Complete an open session, credit its day to the streak (D-19) and prepare the next one
    (D-13). Only the call that closes the session credits, so repeating it does nothing. The day
    is the session's own, read scoped by (session id, user id). The caller holds the trainer lock.
    """
    moved = await repo.complete_session(session, session_id=header.id, now_utc=now_utc)
    # `complete_session` is a core UPDATE and does not touch the object.
    await session.refresh(header)
    if moved and header.session_date is not None:
        await train_repository.apply_day_completion(
            session, user_id=user_id, day=header.session_date, now_utc=now_utc
        )
    prep.schedule_preparation(user_id)


async def _complete_if_over(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int, now_utc: datetime.datetime
) -> None:
    """Complete the session with the answer or better move that ends its last window.

    Bug fix (Phase 282 review): only the Next on the last solution completed the session. A
    trainer who played everything and closed the app there lost the day: the next Start expired
    the session, the streak read a missed day and spent a freeze (one finished mode is the whole
    day since D-30)."""
    if header.status != "open":
        return
    progress = await _progress(session, header)
    if all(window.outcome is not None for window in progress.windows):
        await _complete_and_credit(session, header, user_id=user_id, now_utc=now_utc)


async def _reopen_switched_off(
    session: AsyncSession, *, user_id: int, today: datetime.date
) -> ThreatCheckSession | None:
    """Open the day's session again that was closed by switching the mode off; None when there is
    none, or when the day has a completed one already. The caller fits it to the new size like any
    open session (251 D-06).

    Bug fix (Phase 282 review, two reviewers): size 0 and back to N opened a NEW session on the
    same day, as often as the trainer liked: the Points board had no daily limit and a hard
    window could be thrown away for a fresh session. The day keeps its one session (D-15) with
    the windows already shown. A session nobody saw anything of is deleted.

    Runs in the save that switches the mode on, not at the next Start: until then the card
    counted a whole new session, and one already at its new size was not credited."""
    if await repo.completed_session_in_window(session, user_id=user_id, today=today) is not None:
        return None
    header = await repo.switched_off_session_in_window(session, user_id=user_id, today=today)
    if header is None:
        return None
    slots = await repo.session_windows(session, session_id=header.id)
    if not slots:
        await session.delete(header)
        await session.flush()
        return None
    header.status = "open"
    # Size 0 deleted the unstarted slots without touching the count.
    header.window_count = len(slots)
    await session.flush()
    return header


async def start_or_resume(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> SessionProgress | None:
    """The open session, else the day's finished one, else the prepared one (D-13), else a session
    composed now from the prepared own windows and the pool (a first session, a guest, D-07).
    None while the supply is short of a full session: one is then prepared in the background
    (D-64).

    Phase 282: one session per session day (D-15). An open session of a day that has passed is
    closed first; a session finished today is returned as it is (the client shows its score).
    The session opens with the trainer's stored size (D-16). Refused with a conflict while the
    mode is switched off.
    """
    await repo.lock_trainer(session, user_id=user_id)
    settings = await train_repository.get_or_create_settings(session, user_id=user_id)
    size = settings.threat_check_per_session
    if size == 0:
        raise ThreatCheckConflictError(MODE_OFF_DETAIL)
    today = local_today(settings.timezone, now_utc)
    for stale in await repo.stale_open_sessions(session, user_id=user_id, today=today):
        await _settle_shown_windows(session, stale, user_id=user_id, now_utc=now_utc)
        # Its last question ran out while the trainer was away: the session was played to its end.
        await _complete_if_over(session, stale, user_id=user_id, now_utc=now_utc)
    await repo.expire_stale_sessions(session, user_id=user_id, today=today)
    open_header = await repo.session_with_status(session, user_id=user_id, status="open")
    if open_header is not None:
        return await _progress(session, open_header)
    done = await repo.completed_session_in_window(session, user_id=user_id, today=today)
    if done is not None:
        return await _progress(session, done)
    # The save that switches the mode on reopens the day's session. It can miss it when it also
    # moves the timezone to another day and a later save moves it back.
    reopened = await _reopen_switched_off(session, user_id=user_id, today=today)
    if reopened is not None:
        completed_day = await resize_for_settings(
            session, user_id=user_id, new_size=size, now_utc=now_utc
        )
        if completed_day is not None:
            await train_repository.apply_day_completion(
                session, user_id=user_id, day=completed_day, now_utc=now_utc
            )
        return await _progress(session, reopened)
    expires_on = session_window(today, settings.weekday_mask)
    # Phase 282 D-12: a session prepared under older rules is never opened. It is dropped here
    # and the start falls through to the stock of the current rules (or to "being prepared").
    await repo.drop_stale_prepared_session(session, user_id=user_id)
    prepared = await repo.session_with_status(session, user_id=user_id, status="prepared")
    if prepared is not None and await _replace_gone_windows(session, prepared, user_id=user_id):
        await _fit_prepared(session, prepared, user_id=user_id, size=size)
        await repo.activate_prepared(
            session, header=prepared, now_utc=now_utc, session_date=today, expires_on=expires_on
        )
        return await _progress(session, prepared)
    level = await trainer_level(session, user_id=user_id)
    plan = await prep.plan_for_trainer(
        session, user_id=user_id, plan=draw_slot_plan(prep.new_rng(), size)
    )
    windows = await prep.compose_windows(session, user_id=user_id, plan=plan, level=level)
    if len(windows) < len(plan):
        # Bug fix (D-64): a short supply was served as it stood, so a trainer in a thin band got
        # a one-window session. The preparation fills the gaps from their own games and leaves a
        # prepared session (shorter only when nothing more can be built) for the next start.
        prep.schedule_preparation(user_id)
        return None
    # The band is topped up in the background (D-13 minimum stock).
    prep.schedule_pool_refill(user_id, level)
    header = await repo.insert_session(
        session,
        user_id=user_id,
        status="open",
        windows=windows,
        now_utc=now_utc,
        session_date=today,
        expires_on=expires_on,
    )
    return await _progress(session, header)


async def prepare_on_landing(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> bool:
    """Schedule the trainer's first session when the Train landing loads (Phase 282 D-18); True
    when a preparation was scheduled.

    Nothing is prepared while the mode is off. Otherwise an open session of today or a prepared
    one of the current rules means a Start has what it needs. A day already finished still
    prepares the next session when none is waiting (the run scheduled by the finish may have
    failed).

    Review fix (Phase 282, two reviewers): this ran inside `GET /train/progress`, which is also
    the nav badge's read on every page. Every registered user's first page view after a deploy
    (and after every rules bump) then started engine searches in the API process, also for
    users who never open Train. It is its own request now, sent by the Train landing only.
    """
    settings = await train_repository.get_or_create_settings(session, user_id=user_id)
    if settings.threat_check_per_session == 0:
        return False
    today = local_today(settings.timezone, now_utc)
    if await repo.has_session_to_start(session, user_id=user_id, today=today):
        return False
    return prep.schedule_landing_preparation(user_id)


async def resize_for_settings(
    session: AsyncSession, *, user_id: int, new_size: int, now_utc: datetime.datetime
) -> datetime.date | None:
    """Apply a new Threat Check size to the open session (Phase 282 D-16, the rules of 251
    D-06); the session's day when that completed it, for the caller to credit, else None. Runs
    after the new size is stored. A larger size appends windows from the own stock and the pool;
    switching the mode on again goes on with the day's session. A prepared session takes the
    size when it opens (`_fit_prepared`); one shorter than the new size is topped up in the
    background first, so that the added slots can hold own windows too (2026-12-20). A start
    that comes before that run has finished fills the session as before."""
    await repo.lock_trainer(session, user_id=user_id)
    prepared = await repo.session_with_status(session, user_id=user_id, status="prepared")
    # Review fix: a preparation in progress has stored no session yet and read the size before
    # this save (a new trainer raises it while the landing's first preparation runs), so it
    # needs the top-up as much as a stored session that is too short.
    too_short = prep.is_preparing(user_id) if prepared is None else prepared.window_count < new_size
    if new_size > 0 and too_short:
        # The run waits for this transaction: it takes the trainer lock before it reads the size.
        prep.schedule_top_up(user_id)
    settings = await train_repository.get_or_create_settings(session, user_id=user_id)
    today = local_today(settings.timezone, now_utc)
    header = await repo.open_session_in_window(session, user_id=user_id, today=today)
    if header is None and new_size > 0:
        header = await _reopen_switched_off(session, user_id=user_id, today=today)
    if header is None:
        return None
    outcome = await repo.resize_open_session(
        session, header=header, new_size=new_size, now_utc=now_utc
    )
    if outcome == "needs_extension":
        await _extend(session, header, user_id=user_id, size=new_size)
    if outcome in ("completed", "expired"):
        # The day's session is closed: a question on the clock ends as a timeout, and the next
        # session is prepared as after a finish (D-13).
        await _settle_shown_windows(session, header, user_id=user_id, now_utc=now_utc)
        prep.schedule_preparation(user_id)
    return header.session_date if outcome == "completed" else None


async def has_live_question(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> bool:
    """Whether one of the trainer's questions is on the clock right now (answer grace included)."""
    live_for = datetime.timedelta(milliseconds=_FULL_TIMER_MS + ANSWER_GRACE_MS)
    return await repo.has_open_prompt_since(
        session, user_id=user_id, prompted_after=now_utc - live_for
    )


async def get_open_session(
    session: AsyncSession, *, user_id: int, now_utc: datetime.datetime
) -> SessionProgress | None:
    """The session a reload goes on with: the open one, else the day's completed one (its last
    solution may still be on screen, D-23), else None. Read-only: never creates a settings row.

    The day comes from the stored settings (the defaults when there are none yet), so a session
    whose day has passed reads as absent without any write (D-15).
    """
    settings = await train_repository.get_settings(session, user_id=user_id)
    timezone = DEFAULT_TIMEZONE if settings is None else settings.timezone
    today = local_today(timezone, now_utc)
    header = await repo.open_session_in_window(session, user_id=user_id, today=today)
    if header is None:
        header = await repo.completed_session_in_window(session, user_id=user_id, today=today)
    return None if header is None else await _progress(session, header)


# ---------------------------------------------------------------------------
# Window state
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PromptData:
    question_idx: int
    # Every move from the window's start position to the question (the client plays the ones it
    # has not shown yet).
    path_ucis: list[str]
    timer_remaining_ms: int


@dataclass(frozen=True)
class AnsweredData:
    question_idx: int
    result: ResultWire
    points_awarded: int
    arrow_uci: str | None


@dataclass(frozen=True)
class BetterMoveData:
    """The better-move task (D-33): the last question's position, the move to find, the moves the
    server grades, and the threats to draw. Never the game's own move."""

    fen: str
    key_uci: str
    server_graded_moves: tuple[ServerGradedMove, ...]
    # As the solution draws them: the accepted threats, and the smaller ones (D-70).
    threat_ucis: list[str]
    smaller_ucis: list[str]


@dataclass(frozen=True)
class WindowStartData:
    position: int
    start_fen: str
    orientation: Literal["white", "black"]
    prior_uci: str | None
    is_own: bool
    awaiting_ready: bool
    # The moves already on the board when nothing is open (an ended window).
    shown_ucis: list[str]
    answered: list[AnsweredData]
    prompt: PromptData | None
    window_points: int
    session_points: int
    outcome: OutcomeWire | None
    # D-33: set on a window whose better move is still to be played (a reload during the step).
    better_move: BetterMoveData | None


@dataclass(frozen=True)
class _Loaded:
    header: ThreatCheckSession
    served: ThreatCheckSessionWindow
    window: ThreatCheckWindow
    questions: list[ThreatCheckQuestion]
    answers: list[ThreatCheckAnswer]


async def _load(session: AsyncSession, *, user_id: int, session_id: int, position: int) -> _Loaded:
    header = await repo.get_session_for_user(session, user_id=user_id, session_id=session_id)
    if header is None or header.status == "prepared":
        raise ThreatCheckNotFoundError
    found = await repo.get_served_window(
        session, user_id=user_id, session_id=session_id, position=position
    )
    if found is None:
        raise ThreatCheckNotFoundError
    served, window = found
    return _Loaded(
        header=header,
        served=served,
        window=window,
        questions=await repo.questions_for(session, window_id=window.id),
        answers=await repo.answers_for(session, session_window_id=served.id),
    )


def _moves(window: ThreatCheckWindow) -> list[str]:
    return window.move_ucis.split()


def _path_to(window: ThreatCheckWindow, question: ThreatCheckQuestion) -> list[str]:
    """The moves from the start position to the question (the opponent's move last)."""
    return _moves(window)[: question.ply - window.first_ply]


def _deadline(row: ThreatCheckAnswer) -> datetime.datetime:
    return row.prompted_at + datetime.timedelta(milliseconds=_FULL_TIMER_MS)


def _remaining_ms(row: ThreatCheckAnswer, now_utc: datetime.datetime) -> int:
    return max(0, int((_deadline(row) - now_utc).total_seconds() * MS_PER_SECOND))


def _expired(row: ThreatCheckAnswer, now_utc: datetime.datetime) -> bool:
    return now_utc > _deadline(row) + datetime.timedelta(milliseconds=ANSWER_GRACE_MS)


def _open_row(loaded: _Loaded) -> ThreatCheckAnswer | None:
    return next((row for row in loaded.answers if row.result is None), None)


def _is_claimed(row: ThreatCheckAnswer) -> bool:
    """D-22: the answer is in (an arrow, with the time it took) and its grade is not: the search of
    the drawn move is running, or was cut off before the grade was written."""
    return row.result is None and row.answer is not None


def _claimed_at(row: ThreatCheckAnswer) -> datetime.datetime:
    """When a claimed answer came in: the prompt time plus the elapsed time stored with the claim
    (`answered_at` cannot hold it, the table ties that column to the grade)."""
    return row.prompted_at + datetime.timedelta(milliseconds=row.server_elapsed_ms or 0)


def _question(loaded: _Loaded, idx: int) -> ThreatCheckQuestion:
    return next(q for q in loaded.questions if q.idx == idx)


async def _session_points(session: AsyncSession, session_id: int) -> int:
    rows = await repo.session_windows(session, session_id=session_id)
    return sum(row.points_scored for row in rows)


async def _check_startable(session: AsyncSession, loaded: _Loaded) -> None:
    if loaded.header.status != "open" and loaded.served.outcome is None:
        raise ThreatCheckConflictError(SESSION_CLOSED_DETAIL)
    rows = await repo.session_windows(session, session_id=loaded.header.id)
    pending = await _pending_better_moves(session, loaded.header)
    if any(
        r.position < loaded.served.position and (r.outcome is None or r.id in pending) for r in rows
    ):
        raise ThreatCheckConflictError("An earlier window is still open")


async def _window_start(
    session: AsyncSession, loaded: _Loaded, now_utc: datetime.datetime
) -> WindowStartData:
    open_row = _open_row(loaded)
    prompt = None
    if open_row is not None:
        prompt = PromptData(
            question_idx=open_row.question_idx,
            path_ucis=_path_to(loaded.window, _question(loaded, open_row.question_idx)),
            timer_remaining_ms=_remaining_ms(open_row, now_utc),
        )
    answered = [
        AnsweredData(
            question_idx=row.question_idx,
            result=RESULT_WIRE[AnswerResult(row.result)],
            points_awarded=row.points_awarded,
            arrow_uci=row.arrow_uci,
        )
        for row in loaded.answers
        if row.result is not None
    ]
    shown: list[str] = []
    if open_row is None and answered:
        shown = _path_to(loaded.window, _question(loaded, answered[-1].question_idx))
    return WindowStartData(
        position=loaded.served.position,
        start_fen=loaded.window.start_fen,
        orientation="white" if loaded.window.responder_is_white else "black",
        prior_uci=loaded.window.prior_uci,
        is_own=loaded.served.is_own,
        # The first gate, or one between two questions (Phase 283 D-07).
        awaiting_ready=open_row is None and loaded.served.outcome is None,
        shown_ucis=shown,
        answered=answered,
        prompt=prompt,
        window_points=loaded.served.points_scored,
        session_points=await _session_points(session, loaded.header.id),
        outcome=_outcome_wire(loaded.served.outcome),
        better_move=await _better_move_task(session, loaded),
    )


async def start_window(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    now_utc: datetime.datetime,
) -> WindowStartData:
    """Open (or reload) a window: the Ready gate, or the open prompt with its remaining time. An
    expired prompt is settled as a timeout first, and the window then waits at a Ready gate for its
    next question (Phase 283 D-07): the trainer was away, so no clock starts on their return."""
    await repo.lock_trainer(session, user_id=user_id)
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    await _check_startable(session, loaded)
    if loaded.served.started_at is None:
        loaded.served.started_at = now_utc
    open_row = _open_row(loaded)
    if open_row is not None and _is_claimed(open_row):
        # D-22: an answer whose grading never finished is graded now, before anything reads the
        # window as open (its clock may have run out since, and it was answered in time).
        loaded, _ = await _grade_claimed(
            session,
            loaded,
            _claim_of(open_row),
            user_id=user_id,
            question_idx=open_row.question_idx,
            now_utc=now_utc,
        )
    elif open_row is not None and _expired(open_row, now_utc):
        # Bug fix (Phase 282 review): dated when the clock ran out, as `_settle_shown_windows`
        # does. Dated now, a question left on Sunday and reloaded later counted in the new week.
        ended_at = min(now_utc, _deadline(open_row))
        await _apply_answer(
            session, loaded, open_row, AnswerKind.TIMEOUT, None, None, ended_at, then="gate"
        )
        loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    await session.flush()
    await _complete_if_over(session, loaded.header, user_id=user_id, now_utc=now_utc)
    return await _window_start(session, loaded, now_utc)


async def _issue_owed_question(
    session: AsyncSession, loaded: _Loaded, now_utc: datetime.datetime
) -> bool:
    """Issue the question that the last answer owes the trainer; True when one was issued. Called
    by Ready on a gate between two questions (`begin_window`).

    Two ways lead to such a gate. `start_window` settles a question that ran out while the trainer
    was away and issues none (Phase 283 D-07). And `_write_grade` issues none while the session is
    closed: the mode was switched off during the arrow's search. Switched on again the same day,
    the window had an answer, no question and no outcome, and nothing could be played until the
    day was over (Phase 282 review)."""
    playing = loaded.header.status == "open" and loaded.served.outcome is None
    if not playing or not loaded.answers or _open_row(loaded) is not None:
        return False
    last = _question(loaded, max(row.question_idx for row in loaded.answers))
    await _issue_next(session, loaded, last, now_utc)
    return True


async def _issue_next(
    session: AsyncSession,
    loaded: _Loaded,
    question: ThreatCheckQuestion,
    issued_at: datetime.datetime,
    *,
    hold_ms: int = 0,
) -> PromptData:
    """Issue the question after `question`; its clock starts once the moves to it are played."""
    following = _question(loaded, question.idx + 1)
    prompted_at = _prompt_time(issued_at, following.ply - question.ply, hold_ms=hold_ms)
    row = await repo.insert_prompt(
        session,
        session_window_id=loaded.served.id,
        question_idx=following.idx,
        prompted_at=prompted_at,
    )
    return PromptData(
        question_idx=following.idx,
        path_ucis=_path_to(loaded.window, following),
        timer_remaining_ms=_remaining_ms(row, issued_at),
    )


def _prompt_time(
    now_utc: datetime.datetime, animated_moves: int, *, hold_ms: int = 0
) -> datetime.datetime:
    return now_utc + datetime.timedelta(milliseconds=hold_ms + animated_moves * MOVE_ANIMATION_MS)


async def begin_window(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    now_utc: datetime.datetime,
) -> WindowStartData:
    """Ready on a gate: issue the first question, or the one owed between two questions (Phase 283
    D-07); its clock starts after the moves toward it have animated (D-09). Idempotent."""
    await repo.lock_trainer(session, user_id=user_id)
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    await _check_startable(session, loaded)
    if loaded.served.started_at is None:
        loaded.served.started_at = now_utc
    if not loaded.answers and loaded.served.outcome is None:
        first = loaded.questions[0]
        await repo.insert_prompt(
            session,
            session_window_id=loaded.served.id,
            question_idx=first.idx,
            prompted_at=_prompt_time(now_utc, len(_path_to(loaded.window, first))),
        )
        loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    elif await _issue_owed_question(session, loaded, now_utc):
        loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    return await _window_start(session, loaded, now_utc)


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AnswerOutcomeData:
    question_idx: int
    result: ResultWire
    points_awarded: int
    window_points: int
    session_points: int
    window_ended: bool
    outcome: OutcomeWire | None
    next_prompt: PromptData | None
    # D-33: the step that follows the last question, None after any other answer.
    better_move: BetterMoveData | None


def _question_board(window: ThreatCheckWindow, question: ThreatCheckQuestion) -> chess.Board:
    board = chess.Board(window.start_fen)
    for uci in _path_to(window, question):
        board.push_uci(uci)
    return board


def _check_arrow(board: chess.Board, arrow_uci: str | None) -> None:
    """The arrow must be a legal move of the opponent once the player passes (D-11)."""
    if arrow_uci is None:
        raise ThreatCheckIllegalMoveError
    null_board = null_move_board(board)
    legal = {move.uci()[:_SQUARES_LEN] for move in null_board.legal_moves}
    if arrow_uci[:_SQUARES_LEN] not in legal:
        raise ThreatCheckIllegalMoveError


def _first_grade(
    question: ThreatCheckQuestion,
    kind: AnswerKind,
    arrow_uci: str | None,
    late: bool,
    arrow_line: dict[str, Any] | None = None,
) -> Grade:
    """The grade from the stored key, and with `arrow_line` (D-48) the grade of an arrow outside
    the graded lines by its own search."""
    verdict = QuestionVerdict(question.verdict)
    key_ucis = question.key_ucis.split()
    if arrow_line is not None:
        return grade_answer(
            verdict=verdict,
            key_ucis=key_ucis,
            kind=kind,
            arrow_uci=arrow_uci,
            late=late,
            arrow_line_kind=arrow_line["kind"],
        )
    # D-70: the smaller threats of the question, from its stored lines (none before D-70). Rule
    # round 10: a win about as strong as the key earns the same points, though it is never drawn.
    smaller_ucis = [
        str(line["move"]) for line in question.lines if line.get("smaller") or line.get("close")
    ]
    return grade_answer(
        verdict=verdict,
        key_ucis=key_ucis,
        kind=kind,
        arrow_uci=arrow_uci,
        late=late,
        smaller_ucis=smaller_ucis,
    )


def _elapsed_ms(row: ThreatCheckAnswer, at: datetime.datetime) -> int:
    # Bug fix (273 close review): unclamped, a question left open for 25 days overflowed the
    # int4 column; every later start and answer of that window then failed and the session
    # could not be finished.
    elapsed = int((at - row.prompted_at).total_seconds() * MS_PER_SECOND)
    return min(max(0, elapsed), _INT4_MAX)


@dataclass(frozen=True)
class _Answer:
    """One answer as it is written: what was sent, when, and what the search of the drawn move
    found (None when there was no search or it failed)."""

    kind: AnswerKind
    arrow_uci: str | None
    client_elapsed_ms: int | None
    answered_at: datetime.datetime
    arrow_line: dict[str, Any] | None = None
    # Wall time of that search, set whenever one ran, also when it found nothing.
    search_ms: int | None = None


# What follows the grade of a question that is not the window's last (Phase 283):
# "continue" issues the next question (an answer in play), "gate" leaves it owed until Ready
# (`start_window` settling a question that ran out), "end" ends the window there (a closing session).
_AfterGrade = Literal["continue", "gate", "end"]


def _final_outcome(results: Sequence[tuple[int, AnswerResult]]) -> WindowOutcome:
    """Phase 283 D-05: CLEARED when every answer passed, else the kind of the first wrong one.
    `results`: (question idx, result) of the window's graded answers, in any order."""
    wrong = [result for _, result in sorted(results) if result not in CORRECT_RESULTS]
    return OUTCOME_FOR_RESULT[wrong[0]] if wrong else WindowOutcome.CLEARED


def _graded_results(loaded: _Loaded) -> list[tuple[int, AnswerResult]]:
    return [
        (row.question_idx, AnswerResult(row.result))
        for row in loaded.answers
        if row.result is not None
    ]


def _end_between_questions(loaded: _Loaded) -> None:
    """End a window that waits at a gate between two questions of a closing session, when one of
    its answers was wrong (`_settle_shown_windows`). It ends at its last answer."""
    results = _graded_results(loaded)
    if all(result in CORRECT_RESULTS for _, result in results):
        return
    loaded.served.outcome = int(_final_outcome(results))
    loaded.served.ended_at = max(
        row.answered_at for row in loaded.answers if row.answered_at is not None
    )


async def _write_grade(
    session: AsyncSession,
    loaded: _Loaded,
    row: ThreatCheckAnswer,
    answer: _Answer,
    grade: Grade,
    issued_at: datetime.datetime,
    *,
    then: _AfterGrade = "continue",
) -> PromptData | None:
    """Write the grade of the open question. After the last question the window ends, whatever
    the grade (Phase 283 D-01); before it `then` decides, and "continue" issues the next prompt,
    whose clock starts at `issued_at`."""
    question = _question(loaded, row.question_idx)
    values: dict[str, Any] = {
        "answer": int(answer.kind),
        "arrow_uci": answer.arrow_uci if answer.kind == AnswerKind.ARROW else None,
        "result": int(grade.result),
        "points_awarded": grade.points,
        "answered_at": answer.answered_at,
        "client_elapsed_ms": answer.client_elapsed_ms,
        "server_elapsed_ms": _elapsed_ms(row, answer.answered_at),
    }
    if answer.arrow_line is not None:
        # Left out when there is none: asyncpg writes None to JSONB as null::jsonb, not SQL NULL.
        values["arrow_line"] = answer.arrow_line
    if answer.search_ms is not None:
        values["arrow_search_ms"] = answer.search_ms
    claimed = await repo.claim_answer(
        session,
        session_window_id=row.session_window_id,
        question_idx=row.question_idx,
        values=values,
    )
    if not claimed:
        raise ThreatCheckConflictError("Question already answered")
    served = loaded.served
    served.points_scored += grade.points
    next_prompt = None
    earlier = [(idx, result) for idx, result in _graded_results(loaded) if idx != question.idx]
    results = [*earlier, (question.idx, grade.result)]
    session_closed = then == "continue" and loaded.header.status != "open"
    # Bug fix (Phase 283 review): a size change can close the session while the arrow is searched
    # (D-22), and the resize skips the claimed question. No next question goes out then (below),
    # and since a wrong answer no longer ends the window, one with a mistake stayed unjudged for
    # good: off the boards, its solution refused. It ends here, as a window waiting between two
    # questions of a closing session does (`_end_between_questions`). Without a mistake it stays
    # open, as before: `_issue_owed_question` goes on with it if the session is opened again.
    ends_closed = session_closed and any(result not in CORRECT_RESULTS for _, result in results)
    if question.idx == len(loaded.questions) or then == "end" or ends_closed:
        served.outcome = int(_final_outcome(results))
        served.ended_at = answer.answered_at
    elif then == "continue" and not session_closed:
        # Bug fix (Phase 282 review): no next question goes into a session closed during the
        # search; its answer would be refused.
        # Phase 283 D-19: the client holds every answer's feedback (grade, points badge, a drawn
        # arrow) before it plays the next moves. Until then only a drawn arrow was held (D-39).
        next_prompt = await _issue_next(
            session, loaded, question, issued_at, hold_ms=FEEDBACK_HOLD_MS
        )
    await session.flush()
    return next_prompt


async def _apply_answer(
    session: AsyncSession,
    loaded: _Loaded,
    row: ThreatCheckAnswer,
    kind: AnswerKind,
    arrow_uci: str | None,
    client_elapsed_ms: int | None,
    now_utc: datetime.datetime,
    *,
    then: _AfterGrade = "continue",
) -> tuple[Grade, PromptData | None]:
    """Grade the open question from the stored key and write it, in the caller's transaction. For
    an answer that needs no search: "No threat", a timeout, an arrow among the graded lines.
    `now_utc` is when the answer counts as given (a settled timeout: when its clock ran out)."""
    question = _question(loaded, row.question_idx)
    grade = _first_grade(question, kind, arrow_uci, _expired(row, now_utc))
    answer = _Answer(kind, arrow_uci, client_elapsed_ms, now_utc)
    return grade, await _write_grade(session, loaded, row, answer, grade, now_utc, then=then)


def _needs_search(question: ThreatCheckQuestion, grade: Grade, arrow_uci: str | None) -> bool:
    """D-48, narrowed by D-55: an arrow outside the graded lines gets its own search before the
    grade is written. Every forced win is among the graded lines (in the key, or below its
    material tier: D-62), so the search cannot turn a wrong arrow into a catch: it accepts a
    costly arrow on an unclear or threat-free question and feeds the false-alarm solution
    (D-35)."""
    if grade.result not in _WRONG_ARROW_RESULTS or arrow_uci is None:
        return False
    return arrow_uci[:_SQUARES_LEN] not in _line_moves(question.lines)


def _claim_of(row: ThreatCheckAnswer) -> _Answer:
    """A claimed answer as it was sent, read back from its row."""
    return _Answer(AnswerKind.ARROW, row.arrow_uci, row.client_elapsed_ms, _claimed_at(row))


def _prompt_of(loaded: _Loaded, at: datetime.datetime) -> PromptData | None:
    """The window's open prompt with its time left at `at`, None when no question is open."""
    open_row = _open_row(loaded)
    if open_row is None:
        return None
    return PromptData(
        question_idx=open_row.question_idx,
        path_ucis=_path_to(loaded.window, _question(loaded, open_row.question_idx)),
        timer_remaining_ms=_remaining_ms(open_row, at),
    )


async def _grade_claimed(
    session: AsyncSession,
    loaded: _Loaded,
    claim: _Answer,
    *,
    user_id: int,
    question_idx: int,
    now_utc: datetime.datetime,
) -> tuple[_Loaded, PromptData | None]:
    """D-22: grade a claimed answer. The transaction is ended first, so the search of the drawn
    move holds no connection and no trainer lock; the grade is written in a second transaction,
    under the lock again. Returns the window as it stands after it and the next prompt.

    Review finding (273 close): the search ran inside the request transaction, so every wrong
    arrow held a pooled connection and the trainer's lock for about a second (up to the search's
    timeout of ten).

    Two requests can be here for the same answer (the one that claimed it, and a reload that found
    the claim): each searches, the first to write wins, and the second finds the grade in place
    and leaves it. A failed search keeps the grade the stored key gives.
    """
    question = _question(loaded, question_idx)
    window = loaded.window
    position = loaded.served.position
    session_id = loaded.header.id
    await session.commit()
    search_started = time.monotonic()
    arrow_line = await _own_line_or_none(window, question, claim.arrow_uci)
    # Review fix (273 close): the next question's clock started at the request's arrival, so the
    # search above came out of the player's time for it. It starts once the grade is known.
    search_s = time.monotonic() - search_started
    issued_at = now_utc + datetime.timedelta(seconds=search_s)
    await repo.lock_trainer(session, user_id=user_id)
    # The rows in the session are from before the search; another request may have written since.
    session.expire_all()
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    row = next(r for r in loaded.answers if r.question_idx == question_idx)
    if not _is_claimed(row):
        return loaded, _prompt_of(loaded, issued_at)
    grade = _first_grade(question, claim.kind, claim.arrow_uci, False, arrow_line)
    next_prompt = await _write_grade(
        session,
        loaded,
        row,
        replace(claim, arrow_line=arrow_line, search_ms=int(search_s * MS_PER_SECOND)),
        grade,
        issued_at,
    )
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    return loaded, next_prompt


def _answer_outcome(
    loaded: _Loaded,
    question_idx: int,
    session_points: int,
    next_prompt: PromptData | None,
    better_move: BetterMoveData | None,
) -> AnswerOutcomeData:
    """What the answer endpoint returns, read off the window after the grade was written."""
    row = next(r for r in loaded.answers if r.question_idx == question_idx)
    return AnswerOutcomeData(
        question_idx=question_idx,
        result=RESULT_WIRE[AnswerResult(row.result)],
        points_awarded=row.points_awarded,
        window_points=loaded.served.points_scored,
        session_points=session_points,
        window_ended=loaded.served.outcome is not None,
        outcome=_outcome_wire(loaded.served.outcome),
        next_prompt=next_prompt,
        better_move=better_move,
    )


async def answer_question(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    question_idx: int,
    kind: AnswerKindWire,
    arrow_uci: str | None,
    client_elapsed_ms: int | None,
    now_utc: datetime.datetime,
) -> AnswerOutcomeData:
    """Grade the open question on the server (D-12, D-16). The window goes on after a wrong answer
    and ends with its last question (Phase 283 D-01).

    An arrow outside the graded lines is claimed, searched with no connection held and graded in
    a second transaction (D-22, `_grade_claimed`); every other answer is graded here in one."""
    # Before the read: two answers to one question must not both read it as open (see
    # `repo.lock_trainer`).
    await repo.lock_trainer(session, user_id=user_id)
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    open_row = _open_row(loaded)
    if loaded.header.status != "open":
        raise ThreatCheckConflictError(SESSION_CLOSED_DETAIL)
    if loaded.served.outcome is not None or open_row is None:
        raise ThreatCheckConflictError("No open question")
    if open_row.question_idx != question_idx:
        raise ThreatCheckConflictError("Not the open question")
    if _is_claimed(open_row):
        # D-22: the first answer's search is running; the claim stands.
        raise ThreatCheckConflictError("Question already answered")
    answer_kind = _ANSWER_KIND[kind]
    question = _question(loaded, question_idx)
    if answer_kind == AnswerKind.ARROW:
        _check_arrow(_question_board(loaded.window, question), arrow_uci)
    grade = _first_grade(question, answer_kind, arrow_uci, _expired(open_row, now_utc))
    if _needs_search(question, grade, arrow_uci):
        claimed = await repo.claim_answer(
            session,
            session_window_id=open_row.session_window_id,
            question_idx=question_idx,
            values={
                "answer": int(AnswerKind.ARROW),
                "arrow_uci": arrow_uci,
                "client_elapsed_ms": client_elapsed_ms,
                "server_elapsed_ms": _elapsed_ms(open_row, now_utc),
            },
        )
        if not claimed:
            raise ThreatCheckConflictError("Question already answered")
        claim = _Answer(AnswerKind.ARROW, arrow_uci, client_elapsed_ms, now_utc)
        loaded, next_prompt = await _grade_claimed(
            session, loaded, claim, user_id=user_id, question_idx=question_idx, now_utc=now_utc
        )
    else:
        answer = _Answer(answer_kind, arrow_uci, client_elapsed_ms, now_utc)
        next_prompt = await _write_grade(session, loaded, open_row, answer, grade, now_utc)
        loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    better_move = await _better_move_task(session, loaded)
    await _complete_if_over(session, loaded.header, user_id=user_id, now_utc=now_utc)
    return _answer_outcome(
        loaded,
        question_idx,
        await _session_points(session, loaded.header.id),
        next_prompt,
        better_move,
    )


# ---------------------------------------------------------------------------
# The better move (D-33)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BetterMoveResult:
    tier: MoveTierName
    points_awarded: int
    window_points: int
    session_points: int


async def _better_move_grades(
    session: AsyncSession, window: ThreatCheckWindow, *, fen: str
) -> tuple[ServerGradedMove, ...]:
    """The moves the server grades, read live as in Blunder Check: empty when the game or its stored
    lines are gone, and the browser then grades every move but the best one.

    Review fix (Phase 282): the engine's second line can be the game's own blunder (7 of 325 dev
    windows), and the list goes to the client with the task. It is left out, since the game's move
    stays hidden until the solution; `resolve_better_move_tier` knows it on its own."""
    if window.anchor_ply is None or window.best_move_uci is None:
        return ()
    lines = await blunder_check_repository.missed_pv_lines_at(
        session, game_id=window.game_id, ply=window.anchor_ply
    )
    graded = better_move_graded_moves(
        blunder_ply=window.anchor_ply,
        key_uci=window.best_move_uci,
        missed_pv_lines=lines,
        fen=fen,
    )
    blunder_uci = _moves(window)[-1]
    return tuple(entry for entry in graded if entry.uci != blunder_uci)


def _better_move_worth(loaded: _Loaded) -> int:
    """What the served window's better move can earn: its frozen possible points without the
    questions'. Not `BETTER_MOVE_POINTS`: that went from 1 to 3 on 2026-12-27, and a window composed
    before it would show 3 points where 1 was awarded, or score above 100%."""
    return loaded.served.points_possible - sum(
        question_points(QuestionVerdict(question.verdict)) for question in loaded.questions
    )


def _better_move_points(loaded: _Loaded, tier: MoveTierName) -> int:
    """All of the step's points for a good or decent move, none for a wrong one (D-33)."""
    return 0 if tier == "wrong" else _better_move_worth(loaded)


def _threats_to_draw(question: ThreatCheckQuestion, row: ThreatCheckAnswer) -> list[str]:
    """The question's accepted threats as the solution names them; none on an unclear position or
    one without a threat (the last question of a sequence is always a threat today)."""
    if question.verdict != int(QuestionVerdict.THREAT):
        return []
    return _solution_key(question, row)


async def _better_move_task(session: AsyncSession, loaded: _Loaded) -> BetterMoveData | None:
    """The step of a window that is due for it, else None. "Due" is `_pending_better_moves`."""
    best_move = loaded.window.best_move_uci
    if best_move is None or loaded.served.id not in await _pending_better_moves(
        session, loaded.header
    ):
        return None
    question = loaded.questions[-1]
    row = next(r for r in loaded.answers if r.question_idx == question.idx)
    fen = _question_board(loaded.window, question).fen()
    return BetterMoveData(
        fen=fen,
        key_uci=best_move,
        server_graded_moves=await _better_move_grades(session, loaded.window, fen=fen),
        threat_ucis=_threats_to_draw(question, row),
        smaller_ucis=[str(line["move"]) for line in question.lines if line.get("smaller")],
    )


async def submit_better_move(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    played_uci: str,
    client_tier: MoveTierName,
    now_utc: datetime.datetime,
) -> BetterMoveResult:
    """Grade and score the one better move of a window (D-33): the best move is good, the game's
    blunder wrong, a stored alternative has its own tier, and only a move the server cannot grade
    takes the browser engine's. The trainer lock serializes two submits; the guarded UPDATE is the
    second line of defence against a double award."""
    await repo.lock_trainer(session, user_id=user_id)
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    if loaded.served.better_move_tier is not None:
        raise ThreatCheckConflictError(BETTER_MOVE_DONE_DETAIL)
    if loaded.header.status != "open":
        raise ThreatCheckConflictError(SESSION_CLOSED_DETAIL)
    window = loaded.window
    best_move = window.best_move_uci
    if best_move is None or loaded.served.id not in await _pending_better_moves(
        session, loaded.header
    ):
        raise ThreatCheckConflictError(NO_BETTER_MOVE_DETAIL)
    fen = _question_board(window, loaded.questions[-1]).fen()
    if not is_legal_uci(fen, played_uci):
        raise ThreatCheckIllegalMoveError
    tier = resolve_better_move_tier(
        played_uci=played_uci,
        key_uci=best_move,
        blunder_uci=_moves(window)[-1],
        graded_moves=await _better_move_grades(session, window, fen=fen),
        client_tier=client_tier,
    )
    points = _better_move_points(loaded, tier)
    claimed = await repo.claim_better_move(
        session,
        served=loaded.served,
        played_uci=played_uci,
        tier=MOVE_QUALITY_BY_TIER[tier],
        points=points,
        now_utc=now_utc,
    )
    if not claimed:
        raise ThreatCheckConflictError(BETTER_MOVE_DONE_DETAIL)
    await _complete_if_over(session, loaded.header, user_id=user_id, now_utc=now_utc)
    return BetterMoveResult(
        tier=tier,
        points_awarded=points,
        window_points=loaded.served.points_scored,
        session_points=await _session_points(session, session_id),
    )


# ---------------------------------------------------------------------------
# Finish (D-12, D-13)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SessionResult:
    session_id: int
    session_points: int
    points_possible: int
    score_pct: int
    windows: list[WindowProgressData]


async def finish_session(
    session: AsyncSession, *, user_id: int, session_id: int, now_utc: datetime.datetime
) -> SessionResult:
    """Score the session once every window ended, its better move included (unreached questions and
    steps count as possible points, D-12, D-33). Its last answer or better move has completed it
    (`_complete_if_over`), so this reads the result; a session still open here (played out before
    that rule) is completed as it would have been. A session that is already closed answers its
    result."""
    # Bug fix (Phase 282 review): the finish took no trainer lock, so it could overtake a
    # settings change (a session extended a moment earlier was closed with its new windows
    # unplayed). It queues behind the resize now and reads the session as the resize left it.
    await repo.lock_trainer(session, user_id=user_id)
    header = await repo.get_session_for_user(session, user_id=user_id, session_id=session_id)
    if header is None or header.status == "prepared":
        raise ThreatCheckNotFoundError
    progress = await _progress(session, header)
    if header.status == "open":
        if any(w.outcome is None for w in progress.windows):
            raise ThreatCheckConflictError("Session has open windows")
        await _complete_and_credit(session, header, user_id=user_id, now_utc=now_utc)
        progress = await _progress(session, header)
    # A session closed by a size change or by its day can hold a window that was shown and never
    # ended (D-16). It is not part of the result: the score counts the windows that were played
    # to an end, as the boards do.
    ended = [w for w in progress.windows if w.outcome is not None]
    possible = sum(w.points_possible or 0 for w in ended)
    # Bug fix (Phase 282 review): the points were the session's total, which includes a window
    # that never ended while the possible points leave it out: 5 of 3, "166%". Both sides count
    # the ended windows now, as the boards do.
    points = sum(w.points_scored for w in ended)
    return SessionResult(
        session_id=session_id,
        session_points=points,
        points_possible=possible,
        # Bug fix (Phase 282 UAT): this was rounded to one decimal and the end screen's ring rounded
        # it again, so a session of 46 of 140 points read 33% there and 32% on the Score % board,
        # which floors. Floored here like the board and like Blunder Check's result.
        score_pct=score_pct(points, possible),
        windows=ended,
    )


# ---------------------------------------------------------------------------
# Solution (D-10, D-17, D-35)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReportData:
    reason: ReportReason
    comment: str | None


@dataclass(frozen=True)
class SolutionQuestionData:
    question_idx: int
    # D-40 (revised, UAT round 2): the game ply of this question's position. Analyze opens the
    # game there for the question on screen (for the anchor: the position before the blunder).
    ply: int
    fen: str
    last_move_uci: str
    verdict: VerdictWire
    key_ucis: list[str]
    lines: list[dict[str, Any]]
    answer: AnswerKindWire | None
    arrow_uci: str | None
    result: ResultWire
    points_awarded: int
    points_possible: int
    # D-35: the drawn move's own line when it is not among `lines`.
    arrow_line: dict[str, Any] | None
    # D-34: the player's best move here, on an earlier question that held a threat. None on the
    # last question, whose best move is the better-move step's, and without the game.
    best_uci: str | None
    # Phase 282 D-13: the trainer's own report on this question, if any.
    report: ReportData | None = None


@dataclass(frozen=True)
class BetterMoveSolutionData:
    """The better-move step's result (D-33). `played_uci` and `tier` are None when the session
    closed before a move was played."""

    best_uci: str
    played_uci: str | None
    tier: MoveTierName | None
    points_awarded: int
    points_possible: int


@dataclass(frozen=True)
class SolutionData:
    is_own: bool
    game_id: int | None
    kind: Literal["anchored", "threat_free"]
    outcome: OutcomeWire
    orientation: Literal["white", "black"]
    window_points: int
    points_possible: int
    questions: list[SolutionQuestionData]
    # Anchored window that reached its anchor: the game move and the reply that punished it
    # (D-42, own and foreign games); what the move cost for the trainer's own game only (D-10).
    played_uci: str | None
    played_cost: float | None
    refutation_uci: str | None
    # UAT: the game blunder as a flaw (tags, type line, facepalm score), the block the puzzle
    # reveal and Blunder Check show; None before the anchor and for a deleted game or flaw.
    game_flaw: RevealedFlaw | None
    # D-33: None when the sequence ended before its last question.
    better_move: BetterMoveSolutionData | None
    # D-37: neutral facts of a stranger's game; None on an own window (the client shows the library
    # card's line) and for a deleted game.
    game_info: GameInfoRow | None


_KIND_WIRE: Final[dict[AnswerKind, AnswerKindWire]] = {v: k for k, v in _ANSWER_KIND.items()}


def _line_moves(lines: Sequence[dict[str, Any]]) -> set[str]:
    return {str(line["move"])[:_SQUARES_LEN] for line in lines}


async def _search_own_line(
    window: ThreatCheckWindow, question: ThreatCheckQuestion, arrow_uci: str | None
) -> dict[str, Any] | None:
    """One restricted search of a drawn move outside the graded lines (D-35, D-48), in the stored
    line shape. None when the move is among the graded lines, not legal, or the engine failed."""
    if arrow_uci is None or arrow_uci[:_SQUARES_LEN] in _line_moves(question.lines):
        return None
    board = _question_board(window, question)
    null_legal = [m.uci() for m in null_move_board(board).legal_moves]
    full_uci = next((u for u in null_legal if u[:_SQUARES_LEN] == arrow_uci[:_SQUARES_LEN]), None)
    if full_uci is None:
        return None
    graded = await search_arrow_line(board, question.es_before, full_uci)
    return None if graded is None else prep.line_json(graded)


async def _own_line_or_none(
    window: ThreatCheckWindow, question: ThreatCheckQuestion, arrow_uci: str | None
) -> dict[str, Any] | None:
    """`_search_own_line`, with a search that raises treated as one that found nothing.

    Bug fix (Phase 282 review): an answer is claimed (and committed) before its search, so a
    search that RAISED (not one that returned nothing) left the answer claimed for good: every
    reload ran the same search and failed, a new answer got 409, and the window was stuck until
    its day ended. The answer is graded from the stored key instead, and the solution, which
    searches again for a line that is still missing, opens without it.
    """
    try:
        return await _search_own_line(window, question, arrow_uci)
    except Exception as exc:
        sentry_sdk.set_tag("source", "threat_check")
        sentry_sdk.set_context(
            "threat_check", {"window_id": window.id, "question_idx": question.idx}
        )
        sentry_sdk.capture_exception(exc)
        return None


def _lacks_arrow_line(question: ThreatCheckQuestion, row: ThreatCheckAnswer) -> bool:
    """A wrong arrow outside the graded lines whose answer-time search failed (D-35, D-48)."""
    if row.arrow_line is not None or row.result is None:
        return False
    if AnswerResult(row.result) not in _WRONG_ARROW_RESULTS or row.arrow_uci is None:
        return False
    return row.arrow_uci[:_SQUARES_LEN] not in _line_moves(question.lines)


async def _fill_missing_arrow_lines(session: AsyncSession, loaded: _Loaded) -> None:
    """D-35, D-48: the drawn move's own line when it is outside the graded lines. The answer
    stores it (D-48); this is the fallback for a wrong arrow whose answer-time search failed.
    The search runs with no connection held (D-22): the read transaction is ended first and the
    lines are written in a new one."""
    missing = [
        (row, _question(loaded, row.question_idx))
        for row in loaded.answers
        if _lacks_arrow_line(_question(loaded, row.question_idx), row)
    ]
    if not missing:
        return
    await session.commit()
    found = [
        (row, await _own_line_or_none(loaded.window, question, row.arrow_uci))
        for row, question in missing
    ]
    for row, line in found:
        if line is not None:
            row.arrow_line = line
    await session.flush()


def _solution_key(question: ThreatCheckQuestion, row: ThreatCheckAnswer) -> list[str]:
    """The stored key, plus a caught arrow that was outside it (D-48), so the solution names the
    drawn move as the threat."""
    key = question.key_ucis.split()
    line = row.arrow_line
    if line is None or AnswerResult(row.result) != AnswerResult.CAUGHT:
        return key
    return key if arrow_matches(str(line["move"]), key) else [*key, str(line["move"])]


async def _can_reopen(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int, now_utc: datetime.datetime
) -> bool:
    """The session was closed by switching the mode off and its day is not over, so switching the
    mode on opens it again (`_reopen_switched_off`)."""
    if header.status != "expired" or header.expires_on is None:
        return False
    settings = await train_repository.get_or_create_settings(session, user_id=user_id)
    return header.expires_on > local_today(settings.timezone, now_utc)


async def _check_window_over(
    session: AsyncSession, loaded: _Loaded, *, user_id: int, now_utc: datetime.datetime
) -> None:
    """Refuse while the window is being played, its better move included (D-33): the solution names
    the game's blunder and the best move.

    Bug fix (Phase 282 review): a closed session counted as over at once, so switching the mode off
    showed the solution, and switching it on again still offered the step for its point. A session
    that can be opened again today keeps such a solution back."""
    header = loaded.header
    playable = header.status == "open" or await _can_reopen(
        session, header, user_id=user_id, now_utc=now_utc
    )
    waits = playable and loaded.served.id in await repo.pending_better_moves(
        session, session_id=header.id
    )
    if loaded.served.outcome is None or waits:
        raise ThreatCheckConflictError(WINDOW_OPEN_DETAIL)


def _better_move_solution(loaded: _Loaded, *, reached_end: bool) -> BetterMoveSolutionData | None:
    best_move = loaded.window.best_move_uci
    if best_move is None or not reached_end:
        return None
    stored = loaded.served.better_move_tier
    tier = None if stored is None else MOVE_QUALITY_TIER[DrillMoveQuality(stored)]
    return BetterMoveSolutionData(
        best_uci=best_move,
        played_uci=loaded.served.better_move_uci,
        tier=tier,
        points_awarded=0 if tier is None else _better_move_points(loaded, tier),
        points_possible=_better_move_worth(loaded),
    )


async def _earlier_best_moves(session: AsyncSession, loaded: _Loaded) -> dict[int, str]:
    """Question idx -> the player's best move, for the reached questions before the last one that
    held a threat (D-34): a sequence that ended early has no better-move step, so nothing else
    would show what to play. Read live, so a deleted game has none."""
    plies = {
        question.idx: question.ply
        for question in loaded.questions[:-1]
        if QuestionVerdict(question.verdict) == QuestionVerdict.THREAT
        and any(
            row.question_idx == question.idx and row.result is not None for row in loaded.answers
        )
    }
    by_ply = await repo.best_moves_at(
        session, game_id=loaded.window.game_id, plies=list(plies.values())
    )
    return {idx: by_ply[ply] for idx, ply in plies.items() if ply in by_ply}


async def _foreign_game_info(session: AsyncSession, loaded: _Loaded) -> GameInfoRow | None:
    """The game line of a stranger's game (D-37), as Blunder Check's, with the date only. The
    rating is the game owner's, who is always the responding player (`prep` builds it so)."""
    if loaded.served.is_own or loaded.window.game_id is None:
        return None
    info = await blunder_check_repository.game_info_for(session, game_id=loaded.window.game_id)
    if info is None:
        return None
    return replace(info, played_at=blunder_check_repository.utc_date_only(info.played_at))


async def window_solution(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    now_utc: datetime.datetime,
) -> SolutionData:
    """The reached questions with their key and lines, after the window ended (AC-9)."""
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    await _check_window_over(session, loaded, user_id=user_id, now_utc=now_utc)
    window = loaded.window
    await _fill_missing_arrow_lines(session, loaded)
    reports = await disagree_report_repository.reports_of_window(
        session, user_id=user_id, session_window_id=loaded.served.id
    )
    best_moves = await _earlier_best_moves(session, loaded)
    questions: list[SolutionQuestionData] = []
    for row in loaded.answers:
        if row.result is None:
            continue
        question = _question(loaded, row.question_idx)
        path = _path_to(window, question)
        questions.append(
            SolutionQuestionData(
                question_idx=question.idx,
                ply=question.ply,
                fen=_question_board(window, question).fen(),
                last_move_uci=path[-1],
                verdict=VERDICT_WIRE[QuestionVerdict(question.verdict)],
                key_ucis=_solution_key(question, row),
                lines=list(question.lines),
                answer=None if row.answer is None else _KIND_WIRE[AnswerKind(row.answer)],
                arrow_uci=row.arrow_uci,
                result=RESULT_WIRE[AnswerResult(row.result)],
                points_awarded=row.points_awarded,
                points_possible=question_points(QuestionVerdict(question.verdict)),
                arrow_line=row.arrow_line,
                best_uci=best_moves.get(question.idx),
                report=_report_data(reports.get(question.idx)),
            )
        )
    reached_end = bool(questions) and questions[-1].question_idx == len(loaded.questions)
    reached_anchor = window.anchor_ply is not None and reached_end
    anchor_question = loaded.questions[-1]
    cost = None
    if loaded.served.is_own and reached_anchor and window.anchor_es_after is not None:
        cost = round(anchor_question.es_before - window.anchor_es_after, 4)
    game_flaw = None
    if reached_anchor and window.game_id is not None and window.anchor_ply is not None:
        game_flaw = await revealed_flaw_at(session, game_id=window.game_id, ply=window.anchor_ply)
    return SolutionData(
        is_own=loaded.served.is_own,
        # D-40 (UAT): the game itself is opened for foreign windows too, as Blunder Check does.
        game_id=window.game_id,
        kind="anchored" if window.anchor_ply is not None else "threat_free",
        outcome=OUTCOME_WIRE[WindowOutcome(loaded.served.outcome)],
        orientation="white" if window.responder_is_white else "black",
        window_points=loaded.served.points_scored,
        points_possible=loaded.served.points_possible,
        questions=questions,
        played_uci=_moves(window)[-1] if reached_anchor else None,
        played_cost=cost,
        refutation_uci=window.refutation_uci if reached_anchor else None,
        game_flaw=game_flaw,
        better_move=_better_move_solution(loaded, reached_end=reached_end),
        game_info=await _foreign_game_info(session, loaded),
    )


# ---------------------------------------------------------------------------
# Reports (Phase 282 D-08, D-13)
# ---------------------------------------------------------------------------


def _report_data(row: DisagreeReport | None) -> ReportData | None:
    if row is None:
        return None
    return ReportData(reason=cast(ReportReason, row.reason), comment=row.comment)


async def report_question(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    question_idx: int,
    reason: ReportReason,
    comment: str | None,
    now_utc: datetime.datetime,
) -> ReportData:
    """Store the trainer's disagreement with one question's key (D-13). Only a question the
    trainer reached in a window that has ended can be reported: before that the key is not shown,
    so there is nothing to disagree with (409). A second report replaces the first. The stored
    rules version is the window's: the key the trainer saw."""
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    await _check_window_over(session, loaded, user_id=user_id, now_utc=now_utc)
    if not any(
        row.question_idx == question_idx and row.result is not None for row in loaded.answers
    ):
        raise ThreatCheckNotFoundError
    await disagree_report_repository.upsert_question_report(
        session,
        user_id=user_id,
        session_window_id=loaded.served.id,
        question_idx=question_idx,
        reason=reason,
        comment=comment,
        rules_version=loaded.window.rules_version,
        now_utc=now_utc,
    )
    return ReportData(reason=reason, comment=comment)
