"""Threat Check sessions, answers and solutions (Phase 273 D-09 to D-13, D-16, D-17, D-35, D-48).

The key (verdicts and accepted moves) stays on the server until a question is answered (AC-9): a
prompt carries only the moves that lead to the question; a grade reveals only its own result; the
solution endpoint refuses while the window is open. Every lookup is scoped by the authenticated
user's id.

Clock (D-11): a prompt's `prompted_at` is when its clock starts, the issue time plus the animation
allowance of the game moves the client plays toward it. An answer later than the deadline plus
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

from app.models.threat_check import (
    CORRECT_RESULTS,
    AnswerKind,
    AnswerResult,
    QuestionVerdict,
    ThreatCheckAnswer,
    ThreatCheckQuestion,
    ThreatCheckReport,
    ThreatCheckSession,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
    WindowOutcome,
)
from app.repositories import threat_check_repository as repo
from app.repositories import train_repository
from app.repositories.train_repository import RevealedFlaw, revealed_flaw_at
from app.services import threat_check_prep as prep
from app.services.blunder_check_grading import score_pct
from app.services.threat_check_grading import (
    OUTCOME_FOR_RESULT,
    Grade,
    arrow_matches,
    grade_answer,
    question_points,
)
from app.services.threat_check_rules import (
    ANSWER_GRACE_MS,
    MOVE_ANIMATION_MS,
    QUESTION_SECONDS,
)
from app.services.threat_grader import null_move_board
from app.services.threat_search import search_arrow_line
from app.services.threat_check_windows import SlotPlan, draw_slot_plan
from app.services.train_scheduler import DEFAULT_TIMEZONE, local_today, session_window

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
# The 409 of a start, a begin or an answer on a window of a session that is no longer open
# (Phase 282 D-15: its day passed, or a size change closed it). Ended windows keep their solutions.
SESSION_CLOSED_DETAIL: Final = "Session is not open"


class ThreatCheckConflictError(Exception):
    """The request does not fit the window's state (409)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ThreatCheckIllegalMoveError(Exception):
    """The arrow is not a legal move of the opponent after the pass (422)."""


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


def _state(row: ThreatCheckSessionWindow) -> WindowStateWire:
    if row.outcome is not None:
        return "ended"
    return "active" if row.started_at is not None else "pending"


async def _progress(session: AsyncSession, header: ThreatCheckSession) -> SessionProgress:
    rows = await repo.session_windows(session, session_id=header.id)
    # A closed session has no window to play, also when a resize completed it over a window that
    # was shown but never ended (D-16).
    is_open = header.status == "open"
    open_positions = [row.position for row in rows if row.outcome is None and is_open]
    return SessionProgress(
        session_id=header.id,
        window_count=header.window_count,
        current_position=min(open_positions) if open_positions else None,
        session_points=sum(row.points_scored for row in rows),
        completed=header.status == "completed",
        windows=[
            WindowProgressData(
                position=row.position,
                state=_state(row),
                outcome=_outcome_wire(row.outcome),
                points_scored=row.points_scored,
                # Review fix (273 close, AC-9): a window's possible points give away how many
                # of its questions hold a threat ((points - questions) / 2), so they stay on
                # the server until the window has ended.
                points_possible=(
                    row.points_possible if row.outcome is not None or not is_open else None
                ),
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
    level = await prep.trainer_level(session, user_id=user_id)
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
    level = await prep.trainer_level(session, user_id=user_id)
    plan = await prep.plan_for_trainer(
        session, user_id=user_id, plan=draw_slot_plan(prep.new_rng(), size - header.window_count)
    )
    windows = await prep.compose_windows(session, user_id=user_id, plan=plan, level=level)
    await repo.append_slots(session, header=header, windows=windows)


async def _settle_shown_windows(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int, now_utc: datetime.datetime
) -> None:
    """End every window of a closing session whose question was on the clock as a timeout.

    Bug fix (Phase 282 review, two reviewers): a timeout was written only when the client came
    back to the window. A trainer who left a doubtful question, let the day run out or closed
    the session with the size setting, kept the window off the boards: Score % could be held
    near 100% by walking away. The window now ends as the server would have ended it on the next
    read, at the moment its clock ran out (or now, when the session is closed during the clock).

    A window at its Ready gate has no question on the clock and stays without an outcome, and so
    does a claimed answer whose search never finished (it was answered in time)."""
    for slot in await repo.session_windows(session, session_id=header.id):
        if slot.started_at is None or slot.outcome is not None:
            continue
        loaded = await _load(session, user_id=user_id, session_id=header.id, position=slot.position)
        open_row = _open_row(loaded)
        if open_row is None or _is_claimed(open_row):
            continue
        ended_at = min(now_utc, _deadline(open_row))
        await _apply_answer(session, loaded, open_row, AnswerKind.TIMEOUT, None, None, ended_at)


async def _complete_by_size(
    session: AsyncSession, header: ThreatCheckSession, *, user_id: int, now_utc: datetime.datetime
) -> None:
    """What follows a resize that completed the session: its question on the clock is settled,
    the day is credited and the next session is prepared, as after a finish."""
    await _settle_shown_windows(session, header, user_id=user_id, now_utc=now_utc)
    if header.session_date is not None:
        await train_repository.apply_day_completion(
            session, user_id=user_id, day=header.session_date, now_utc=now_utc
        )
    prep.schedule_preparation(user_id)


async def _reopen_switched_off(
    session: AsyncSession,
    header: ThreatCheckSession,
    *,
    user_id: int,
    size: int,
    now_utc: datetime.datetime,
) -> SessionProgress | None:
    """Continue the day's session that was closed by switching the mode off, at the current size.

    Bug fix (Phase 282 review, two reviewers): size 0 and back to N opened a NEW session on the
    same day, as often as the trainer liked: the Points board had no daily limit and a hard
    window could be thrown away for a fresh session. The day keeps its one session (D-15): the
    windows already shown stay, and the session is cut or topped up to the size like an open one
    (251 D-06). None when nothing of it was ever shown: it is deleted and the Start goes on."""
    slots = await repo.session_windows(session, session_id=header.id)
    if not slots:
        await session.delete(header)
        await session.flush()
        return None
    header.status = "open"
    # Size 0 deleted the unstarted slots without touching the count.
    header.window_count = len(slots)
    await session.flush()
    outcome = await repo.resize_open_session(session, header=header, new_size=size, now_utc=now_utc)
    if outcome == "needs_extension":
        await _extend(session, header, user_id=user_id, size=size)
    if outcome == "completed":
        await _complete_by_size(session, header, user_id=user_id, now_utc=now_utc)
    return await _progress(session, header)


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
    await repo.expire_stale_sessions(session, user_id=user_id, today=today)
    open_header = await repo.session_with_status(session, user_id=user_id, status="open")
    if open_header is not None:
        return await _progress(session, open_header)
    done = await repo.completed_session_in_window(session, user_id=user_id, today=today)
    if done is not None:
        return await _progress(session, done)
    switched_off = await repo.switched_off_session_in_window(session, user_id=user_id, today=today)
    if switched_off is not None:
        reopened = await _reopen_switched_off(
            session, switched_off, user_id=user_id, size=size, now_utc=now_utc
        )
        if reopened is not None:
            return reopened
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
    level = await prep.trainer_level(session, user_id=user_id)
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
) -> bool:
    """Apply a new Threat Check size to the open session (Phase 282 D-16, the rules of 251
    D-06); True when that completed it. Runs after the new size is stored and before the day
    credit. A larger size appends windows from the own stock and the pool; a prepared session is
    left alone, it takes the size when it opens (`_fit_prepared`)."""
    await repo.lock_trainer(session, user_id=user_id)
    settings = await train_repository.get_or_create_settings(session, user_id=user_id)
    today = local_today(settings.timezone, now_utc)
    header = await repo.open_session_in_window(session, user_id=user_id, today=today)
    if header is None:
        return False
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
    return outcome == "completed"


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
    """The trainer's current open session, or None. Read-only: never creates a settings row.

    The day comes from the stored settings (the defaults when there are none yet), so a session
    whose day has passed reads as absent without any write (D-15).
    """
    settings = await train_repository.get_settings(session, user_id=user_id)
    timezone = DEFAULT_TIMEZONE if settings is None else settings.timezone
    header = await repo.open_session_in_window(
        session, user_id=user_id, today=local_today(timezone, now_utc)
    )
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
    if any(r.position < loaded.served.position and r.outcome is None for r in rows):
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
        awaiting_ready=not loaded.answers and loaded.served.outcome is None,
        shown_ucis=shown,
        answered=answered,
        prompt=prompt,
        window_points=loaded.served.points_scored,
        session_points=await _session_points(session, loaded.header.id),
        outcome=_outcome_wire(loaded.served.outcome),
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
    expired prompt is settled as a timeout first."""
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
        await _apply_answer(session, loaded, open_row, AnswerKind.TIMEOUT, None, None, now_utc)
        loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    await session.flush()
    return await _window_start(session, loaded, now_utc)


def _prompt_time(now_utc: datetime.datetime, animated_moves: int) -> datetime.datetime:
    return now_utc + datetime.timedelta(milliseconds=animated_moves * MOVE_ANIMATION_MS)


async def begin_window(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    now_utc: datetime.datetime,
) -> WindowStartData:
    """Ready on the gate: issue the first question; its clock starts after the opponent's move
    has animated (D-09). Idempotent."""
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
    # D-70: the smaller threats of the question, from its stored lines (none before D-70).
    smaller_ucis = [str(line["move"]) for line in question.lines if line.get("smaller")]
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


async def _write_grade(
    session: AsyncSession,
    loaded: _Loaded,
    row: ThreatCheckAnswer,
    answer: _Answer,
    grade: Grade,
    issued_at: datetime.datetime,
) -> PromptData | None:
    """Write the grade of the open question, end the window when wrong or done, else issue the
    next prompt, whose clock starts at `issued_at`."""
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
    if grade.result not in CORRECT_RESULTS:
        served.outcome = int(OUTCOME_FOR_RESULT[grade.result])
        served.ended_at = answer.answered_at
    elif question.idx == len(loaded.questions):
        served.outcome = int(WindowOutcome.CLEARED)
        served.ended_at = answer.answered_at
    else:
        following = _question(loaded, question.idx + 1)
        prompted_at = _prompt_time(issued_at, following.ply - question.ply)
        new_row = await repo.insert_prompt(
            session,
            session_window_id=served.id,
            question_idx=following.idx,
            prompted_at=prompted_at,
        )
        next_prompt = PromptData(
            question_idx=following.idx,
            path_ucis=_path_to(loaded.window, following),
            timer_remaining_ms=_remaining_ms(new_row, issued_at),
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
) -> tuple[Grade, PromptData | None]:
    """Grade the open question from the stored key and write it, in the caller's transaction. For
    an answer that needs no search: "No threat", a timeout, an arrow among the graded lines."""
    question = _question(loaded, row.question_idx)
    grade = _first_grade(question, kind, arrow_uci, _expired(row, now_utc))
    answer = _Answer(kind, arrow_uci, client_elapsed_ms, now_utc)
    return grade, await _write_grade(session, loaded, row, answer, grade, now_utc)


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
    issued_at = now_utc + datetime.timedelta(seconds=time.monotonic() - search_started)
    await repo.lock_trainer(session, user_id=user_id)
    # The rows in the session are from before the search; another request may have written since.
    session.expire_all()
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    row = next(r for r in loaded.answers if r.question_idx == question_idx)
    if not _is_claimed(row):
        return loaded, _prompt_of(loaded, issued_at)
    grade = _first_grade(question, claim.kind, claim.arrow_uci, False, arrow_line)
    next_prompt = await _write_grade(
        session, loaded, row, replace(claim, arrow_line=arrow_line), grade, issued_at
    )
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    return loaded, next_prompt


def _answer_outcome(
    loaded: _Loaded, question_idx: int, session_points: int, next_prompt: PromptData | None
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
    """Grade the open question on the server (D-12, D-16); a wrong answer ends the window (D-09).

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
    return _answer_outcome(
        loaded, question_idx, await _session_points(session, loaded.header.id), next_prompt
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
    """Score the session once every window ended (unreached questions count as possible points,
    D-12), credit its day to the streak (Phase 282 D-19) and prepare the trainer's next session
    (D-13). Idempotent: a second call credits and schedules nothing, and a session that is
    already closed (finished, or completed by a resize) answers its result."""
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
        moved = await repo.complete_session(session, session_id=session_id, now_utc=now_utc)
        if moved and header.session_date is not None:
            # Only the call that closes the session credits the day, so a repeated finish never
            # does. The day is the session's own, read scoped by (session id, user id).
            await train_repository.apply_day_completion(
                session, user_id=user_id, day=header.session_date, now_utc=now_utc
            )
        prep.schedule_preparation(user_id)
        progress = await _progress(session, await _reloaded(session, header))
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


async def _reloaded(session: AsyncSession, header: ThreatCheckSession) -> ThreatCheckSession:
    """The header as stored after a core UPDATE (`complete_session` does not touch the object)."""
    await session.refresh(header)
    return header


# ---------------------------------------------------------------------------
# Solution (D-10, D-17, D-35)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReportData:
    reason: repo.ReportReason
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
    # Phase 282 D-13: the trainer's own report on this question, if any.
    report: ReportData | None = None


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


async def window_solution(
    session: AsyncSession, *, user_id: int, session_id: int, position: int
) -> SolutionData:
    """The reached questions with their key and lines, after the window ended (AC-9)."""
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    if loaded.served.outcome is None:
        raise ThreatCheckConflictError("Window is still open")
    window = loaded.window
    await _fill_missing_arrow_lines(session, loaded)
    reports = await repo.reports_for(session, user_id=user_id, session_window_id=loaded.served.id)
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
                report=_report_data(reports.get(question.idx)),
            )
        )
    reached_anchor = (
        window.anchor_ply is not None
        and bool(questions)
        and questions[-1].question_idx == len(loaded.questions)
    )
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
    )


# ---------------------------------------------------------------------------
# Reports (Phase 282 D-08, D-13)
# ---------------------------------------------------------------------------


def _report_data(row: ThreatCheckReport | None) -> ReportData | None:
    if row is None:
        return None
    return ReportData(reason=cast(repo.ReportReason, row.reason), comment=row.comment)


async def report_question(
    session: AsyncSession,
    *,
    user_id: int,
    session_id: int,
    position: int,
    question_idx: int,
    reason: repo.ReportReason,
    comment: str | None,
    now_utc: datetime.datetime,
) -> ReportData:
    """Store the trainer's disagreement with one question's key (D-13). Only a question the
    trainer reached in a window that has ended can be reported: before that the key is not shown,
    so there is nothing to disagree with (409). A second report replaces the first. The stored
    rules version is the window's: the key the trainer saw."""
    loaded = await _load(session, user_id=user_id, session_id=session_id, position=position)
    if loaded.served.outcome is None:
        raise ThreatCheckConflictError("Window is still open")
    if not any(
        row.question_idx == question_idx and row.result is not None for row in loaded.answers
    ):
        raise ThreatCheckNotFoundError
    cleaned = (comment or "").strip() or None
    await repo.upsert_report(
        session,
        user_id=user_id,
        session_window_id=loaded.served.id,
        question_idx=question_idx,
        reason=reason,
        comment=cleaned,
        rules_version=loaded.window.rules_version,
        now_utc=now_utc,
    )
    return ReportData(reason=reason, comment=cleaned)
