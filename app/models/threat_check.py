"""ORM models of the Threat Check drill (Phase 273, SEED-261204-z0n).

Prepared content and serving are separate tables, because a foreign window is prepared once and
served to many trainers (D-07, D-13):

- `threat_check_windows`: one prepared window (a stretch of one game, seen from the responding
  side), self-sufficient: start FEN plus the game's moves. `prepared_for_user_id` set = an own
  window prepared for that trainer (served once, to them only); NULL = a shared pool window, served
  to any trainer in its rating band whose game it is not.
- `threat_check_questions`: the answer key, one row per question of a window (verdict, accepted
  first moves, graded lines). Never sent to the client before the question is answered (AC-9).
- `threat_check_sessions`: a session header. 'prepared' is the one session prepared ahead for a
  trainer (D-13), 'open' the one being played, 'completed' history.
- `threat_check_session_windows`: the windows of a session in order, with the serving's result.
- `threat_check_answers`: one row per prompted question.
- `threat_check_anchor_rejections`: anchor candidates whose one search did not confirm (D-33,
  D-36), so a later preparation never pays for them again. Since Phase 285 also those that only
  the question exclusions of a rules version turned down, with that version.
- `threat_check_reports` (Phase 282 D-13): a trainer's disagreement with one served question's key,
  one row per user and question, with the rules version of the key it was made against.

Rules version (Phase 282 D-03, D-11): every window stores the `THREAT_RULES_VERSION` its key was
graded under. Unserved windows of an older version are never served (filtered at read); served
history keeps its key and points. Since SEED-261220-e4v an unserved window of an older version is
graded again from the engine answers stored with its questions (`threat_check_regrade`,
`scripts/threat_check/regrade_windows.py`) instead of being deleted; the app deletes only those
below `THREAT_REGRADE_FROM_VERSION`.

Deletion semantics (Blunder Check's): a `users` delete cascades the user's sessions and own
windows; a `games` delete only NULLs `threat_check_windows.game_id`, because the window carries its
own snapshot and may sit in another trainer's session. Pool draws skip windows whose game is gone.
"""

from __future__ import annotations

import datetime
from enum import IntEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, REAL
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class QuestionVerdict(IntEnum):
    """The grader's verdict on one question (stored as SMALLINT)."""

    NONE = 0
    UNCLEAR = 1
    THREAT = 2


class AnswerKind(IntEnum):
    """What the trainer submitted for one question."""

    ARROW = 0
    NO_THREAT = 1
    TIMEOUT = 2


class AnswerResult(IntEnum):
    """Server grade of one answer."""

    CAUGHT = 0  # threat position, an accepted arrow
    CORRECT_NONE = 1  # no-threat position, "No threat"
    ACCEPTED_UNCLEAR = 2  # unclear position, "No threat" or a near-threat arrow
    MISSED = 3  # threat position, "No threat"
    WRONG_ARROW = 4  # threat position, an arrow outside the key
    FALSE_ALARM = 5  # no-threat or unclear position, an arrow outside the key
    TIMEOUT = 6
    SMALLER_THREAT = 7  # threat position, an arrow on a smaller threat than the key's (D-70)


# Results that keep the window going.
CORRECT_RESULTS: frozenset[AnswerResult] = frozenset(
    {
        AnswerResult.CAUGHT,
        AnswerResult.CORRECT_NONE,
        AnswerResult.ACCEPTED_UNCLEAR,
        # D-70 (owner): a real threat was seen, so the sequence goes on, for fewer points.
        AnswerResult.SMALLER_THREAT,
    }
)


class WindowOutcome(IntEnum):
    """Final result of a served window: CLEARED when every answer passed, else the kind of its
    first wrong answer (Phase 283 D-05: a window is played through). On windows served before
    Phase 283 the wrong answer also ended the window."""

    CLEARED = 0
    MISSED = 1
    WRONG_ARROW = 2
    FALSE_ALARM = 3
    TIMEOUT = 4


_VERDICTS = "(0, 1, 2)"
_ANSWER_KINDS = "(0, 1, 2)"
_RESULTS = "(0, 1, 2, 3, 4, 5, 6, 7)"
_OUTCOMES = "(0, 1, 2, 3, 4)"

# Phase 282 D-13: the one-tap reasons of a report. TEXT + CHECK (low-volume domain column).
REPORT_REASONS: tuple[str, ...] = ("not_a_threat", "threat_missed", "answer_should_count")
REPORT_COMMENT_MAX_LENGTH: int = 500


class ThreatCheckWindow(Base):
    """One prepared window: an own window for one trainer or a shared pool window."""

    __tablename__ = "threat_check_windows"
    __table_args__ = (
        CheckConstraint("kind IN ('anchored', 'threat_free')", name="ck_threat_check_windows_kind"),
        CheckConstraint(
            "(kind = 'anchored') = (anchor_ply IS NOT NULL)", name="ck_threat_check_windows_anchor"
        ),
        CheckConstraint(
            "question_count BETWEEN 1 AND 6", name="ck_threat_check_windows_question_count"
        ),
        CheckConstraint("searches >= 0", name="ck_threat_check_windows_searches"),
        # An anchor is prepared once per trainer and once for the pool.
        Index(
            "uq_threat_check_windows_own_anchor",
            "prepared_for_user_id",
            "game_id",
            "anchor_ply",
            unique=True,
            postgresql_where=text("prepared_for_user_id IS NOT NULL AND anchor_ply IS NOT NULL"),
        ),
        Index(
            "uq_threat_check_windows_pool_anchor",
            "game_id",
            "anchor_ply",
            unique=True,
            postgresql_where=text("prepared_for_user_id IS NULL AND anchor_ply IS NOT NULL"),
        ),
        # Pool draws by band.
        Index(
            "ix_threat_check_windows_pool_elo",
            "responder_elo",
            postgresql_where=text("prepared_for_user_id IS NULL"),
        ),
        Index("ix_threat_check_windows_prepared_for", "prepared_for_user_id"),
        Index("ix_threat_check_windows_game", "game_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # TEXT + CHECK (low-volume domain column), no native ENUM.
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    prepared_for_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    game_id: Mapped[int | None] = mapped_column(
        ForeignKey("games.id", ondelete="SET NULL"), nullable=True
    )
    responder_is_white: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Pinned (lichess-blitz-equivalent) Elo of the responding player at game time; the pool band key.
    responder_elo: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # Snapshot: the board before the opponent move that leads to the first question, and the game's
    # moves from there through the responder's move at the last question (the blunder of an anchored
    # window). `first_ply` is the game ply of the first move in `move_ucis`.
    start_fen: Mapped[str] = mapped_column(Text, nullable=False)
    move_ucis: Mapped[str] = mapped_column(Text, nullable=False)
    first_ply: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    prior_uci: Mapped[str | None] = mapped_column(String(5), nullable=True)
    anchor_ply: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # The game's punishing reply after the blunder (first move of the stored refutation).
    refutation_uci: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # Phase 282 D-33: Stockfish's best move at the last question, the key of the better-move step.
    # A snapshot, so a deleted or re-analysed game cannot change or remove the task. The app stores
    # one on every window and never the blunder itself (`prep._anchor_candidates`); NULL only on a
    # window served before the column existed, which then has no step.
    best_move_uci: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # Responder's ES after the blunder (stored eval), for the own-game "what it cost" line (D-10).
    anchor_es_after: Mapped[float | None] = mapped_column(REAL, nullable=True)
    question_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Engine searches spent on this window, the failed anchor candidates before it included (AC-13).
    searches: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    # Phase 282 D-11: the THREAT_RULES_VERSION the key was graded under. The server default 1 is
    # the D-73 rules every window prepared before this column held; the app always writes the
    # current version, so a write that forgot it would read as stale and never be served.
    rules_version: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ThreatCheckQuestion(Base):
    """The answer key of one question (composite PK window_id + idx)."""

    __tablename__ = "threat_check_questions"
    __table_args__ = (
        CheckConstraint("idx BETWEEN 1 AND 6", name="ck_threat_check_questions_idx"),
        CheckConstraint(f"verdict IN {_VERDICTS}", name="ck_threat_check_questions_verdict"),
    )

    window_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("threat_check_windows.id", ondelete="CASCADE"), primary_key=True
    )
    # 1-based order within the window.
    idx: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    # Game ply of the responder's move at this question (the board before it is the question).
    ply: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    es_before: Mapped[float] = mapped_column(REAL, nullable=False)
    verdict: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Space-separated accepted first moves: the threat moves, or the near-threat moves of an
    # unclear question; '' for none (D-29: first moves only).
    key_ucis: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # The graded null-move lines for the solution screen (pv, kind, gain, material, mate ply).
    lines: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    # SEED-261220-e4v: the engine answers the grading consumed (`threat_search.evidence_json`), so
    # a rule round grades the question again without the engine. NULL on a row stored before the
    # column existed. Deferred: only the regrade reads it, the serving queries never load it.
    # none_as_null: without it a Python None is written as JSON null, which `IS NULL` does not
    # match, and "no evidence" is selected by `IS NULL`.
    evidence: Mapped[list[Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True, deferred=True, default=None
    )
    # Phase 285 (SEED-261220-s7t): Maia's policy of the null-move position and the Elo it was read
    # at, `{"elo": 1480.0, "probs": {"e7e5": 0.4123, ...}}` (`threat_check_asking.policy_json`).
    # Written for a threat question (the Maia cut read it); NULL for the other verdicts and on a
    # row stored before the column existed. The whole policy, not the key's sum: a later rule round
    # reads it for another cut or another key without asking Maia again. Deferred and none_as_null
    # like `evidence`: only the regrade and analyses read it.
    maia_policy: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True, deferred=True, default=None
    )


class ThreatCheckSession(Base):
    """A session header: prepared ahead (D-13), open, completed, or expired (its day passed or the
    mode was switched off, Phase 282 D-15)."""

    __tablename__ = "threat_check_sessions"
    __table_args__ = (
        # Phase 282 D-15: 'expired' joins the set, like blunder_check_sessions (a session past its
        # day, or closed by a size change to 0).
        CheckConstraint(
            "status IN ('prepared', 'open', 'completed', 'expired')",
            name="ck_threat_check_sessions_status",
        ),
        CheckConstraint("window_count >= 1", name="ck_threat_check_sessions_window_count"),
        # D-15: a prepared session has no day; every other status has a day and an expiry.
        CheckConstraint(
            "(session_date IS NULL) = (expires_on IS NULL) "
            "AND (status = 'prepared') = (session_date IS NULL)",
            name="ck_threat_check_sessions_day",
        ),
        Index(
            "uq_threat_check_sessions_user_open",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index(
            "uq_threat_check_sessions_user_prepared",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'prepared'"),
        ),
        # Phase 282: the per-day lookups (completed session on a local day, streak days).
        Index("ix_threat_check_sessions_user_date", "user_id", "session_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    # Phase 282 D-15: the trainer's local day the session was opened on and the first local day it
    # is no longer current (`train_scheduler.session_window`), the window model of
    # blunder_check_sessions. Both NULL while the session is only prepared.
    session_date: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    window_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ThreatCheckSessionWindow(Base):
    """One window of a session, with the serving's result."""

    __tablename__ = "threat_check_session_windows"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "position", name="uq_threat_check_session_windows_session_position"
        ),
        # AC-7: no window is served to the same trainer twice.
        UniqueConstraint(
            "user_id", "window_id", name="uq_threat_check_session_windows_user_window"
        ),
        CheckConstraint(
            f"outcome IS NULL OR outcome IN {_OUTCOMES}",
            name="ck_threat_check_session_windows_outcome",
        ),
        CheckConstraint(
            "(outcome IS NULL) = (ended_at IS NULL)", name="ck_threat_check_session_windows_ended"
        ),
        CheckConstraint(
            "better_move_tier IS NULL OR better_move_tier IN (0, 1, 2)",
            name="ck_threat_check_session_windows_better_move_tier",
        ),
        # D-33: the better move's three columns go together, on an ended window only.
        CheckConstraint(
            "(better_move_uci IS NULL) = (better_move_tier IS NULL) "
            "AND (better_move_at IS NULL) = (better_move_tier IS NULL) "
            "AND (better_move_tier IS NULL OR outcome IS NOT NULL)",
            name="ck_threat_check_session_windows_better_move",
        ),
        Index("ix_threat_check_session_windows_window", "window_id"),
        # Phase 282: feeds the weekly board aggregate (mirrors ix_blunder_check_windows_ended_at).
        Index(
            "ix_threat_check_session_windows_ended_at",
            "ended_at",
            postgresql_where=text("ended_at IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("threat_check_sessions.id", ondelete="CASCADE"), nullable=False
    )
    # 0-based order within the session.
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    window_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("threat_check_windows.id", ondelete="CASCADE"), nullable=False
    )
    # The window's game is the trainer's own (AC-12: no "your game" copy otherwise).
    is_own: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # D-12: every question's points, reached or not, plus the better move's (D-33); frozen when the
    # session opens (a prepared one is counted again then).
    points_possible: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    points_scored: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    outcome: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    started_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ended_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Phase 282 D-33: the move the trainer played after the last question, its tier
    # (DrillMoveQuality: WRONG=0, INACCURACY=1, GOOD=2) and when.
    better_move_uci: Mapped[str | None] = mapped_column(String(5), nullable=True)
    better_move_tier: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    better_move_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ThreatCheckAnswer(Base):
    """One row per prompted question (composite PK session_window_id + question_idx)."""

    __tablename__ = "threat_check_answers"
    __table_args__ = (
        CheckConstraint("question_idx BETWEEN 1 AND 6", name="ck_threat_check_answers_idx"),
        CheckConstraint(
            f"answer IS NULL OR answer IN {_ANSWER_KINDS}", name="ck_threat_check_answers_answer"
        ),
        CheckConstraint(
            f"result IS NULL OR result IN {_RESULTS}", name="ck_threat_check_answers_result"
        ),
        CheckConstraint(
            "(answered_at IS NULL) = (result IS NULL)", name="ck_threat_check_answers_answered_at"
        ),
        CheckConstraint(
            "(answer = 0) = (arrow_uci IS NOT NULL)", name="ck_threat_check_answers_arrow"
        ),
    )

    session_window_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("threat_check_session_windows.id", ondelete="CASCADE"),
        primary_key=True,
    )
    question_idx: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    prompted_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    answer: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    arrow_uci: Mapped[str | None] = mapped_column(String(5), nullable=True)
    result: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    points_awarded: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    answered_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    client_elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    server_elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # D-35, D-48: the restricted search of an arrow outside the graded lines, written when the
    # answer is graded, or when the solution is first opened if that search failed (one graded
    # line, same shape as threat_check_questions.lines).
    arrow_line: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # Wall time of that search, the wait for a pool worker included, in the request that wrote the
    # grade: how long the drill stood still. NULL when the answer needed no search. Not written by
    # the solution's later search.
    arrow_search_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ThreatCheckAnchorRejection(Base):
    """An anchor candidate a search was spent on and that built no window, so that no later
    preparation pays for it again (D-33, D-36).

    `rules_version` NULL: the grader's verdict turned it down (no threat, or the game's reply does
    not execute it, or too few questions before it). Permanent.
    `rules_version` set (Phase 285): only the question exclusions of that rules version turned it
    down (`threat_check_asking.py`: an engine-only key or a key under the Maia cut, at the anchor
    or in the lead). It counts as rejected only while that version is the current one, so a round
    that moves the cut gets the anchor back as a candidate."""

    __tablename__ = "threat_check_anchor_rejections"

    game_id: Mapped[int] = mapped_column(
        ForeignKey("games.id", ondelete="CASCADE"), primary_key=True
    )
    ply: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    rules_version: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    rejected_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ThreatCheckReport(Base):
    """A trainer's disagreement with the key of one served question (Phase 282 D-08, D-13).

    One row per user and question: a second report replaces the first. The row is the record (no
    Umami or Sentry event). `comment` is the user's own text, so the row goes with the account.
    """

    __tablename__ = "threat_check_reports"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "session_window_id",
            "question_idx",
            name="uq_threat_check_reports_user_question",
        ),
        CheckConstraint("question_idx BETWEEN 1 AND 6", name="ck_threat_check_reports_idx"),
        CheckConstraint(
            "reason IN (" + ", ".join(f"'{reason}'" for reason in REPORT_REASONS) + ")",
            name="ck_threat_check_reports_reason",
        ),
        CheckConstraint(
            f"comment IS NULL OR char_length(comment) <= {REPORT_COMMENT_MAX_LENGTH}",
            name="ck_threat_check_reports_comment",
        ),
        Index("ix_threat_check_reports_session_window", "session_window_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    session_window_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("threat_check_session_windows.id", ondelete="CASCADE"),
        nullable=False,
    )
    question_idx: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The rules version of the key the trainer saw (the window's), not the version at report time:
    # an open session is played out on the key it was served with (D-12).
    rules_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


__all__ = [
    "CORRECT_RESULTS",
    "REPORT_COMMENT_MAX_LENGTH",
    "REPORT_REASONS",
    "AnswerKind",
    "AnswerResult",
    "QuestionVerdict",
    "ThreatCheckAnchorRejection",
    "ThreatCheckAnswer",
    "ThreatCheckQuestion",
    "ThreatCheckReport",
    "ThreatCheckSession",
    "ThreatCheckSessionWindow",
    "ThreatCheckWindow",
    "WindowOutcome",
]
