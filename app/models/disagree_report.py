"""A player's disagreement with a grade: a Threat Check question or a Sparring turn.

Phase 282 (D-08, D-13) built it for Threat Check, Phase 292 added Sparring and the shared table. One
row per question or turn and player: a second report replaces the first. The row is the record (no
Umami or Sentry event). `comment` is the user's own text, so the row goes with the account.
"""

from __future__ import annotations

import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

# TEXT + CHECK (low-volume domain column). The first three are about a threat; the next two about a
# Sparring turn's guess and its move.
REPORT_REASONS: tuple[str, ...] = (
    "not_a_threat",
    "threat_missed",
    "answer_should_count",
    "critical_guess_wrong",
    "move_good_enough",
    "other",
)
REPORT_COMMENT_MAX_LENGTH: int = 500


class DisagreeReport(Base):
    __tablename__ = "disagree_reports"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "session_window_id",
            "question_idx",
            name="uq_disagree_reports_user_question",
        ),
        # A turn has one player, so this is one report per player and turn. It also serves the cascade.
        UniqueConstraint("sparring_turn_id", name="uq_disagree_reports_sparring_turn"),
        # D-08: a Threat Check question, which is a window and an index, or a Sparring turn.
        CheckConstraint(
            "num_nonnulls(session_window_id, sparring_turn_id) = 1 "
            "AND (session_window_id IS NULL) = (question_idx IS NULL)",
            name="ck_disagree_reports_source",
        ),
        CheckConstraint("question_idx BETWEEN 1 AND 6", name="ck_disagree_reports_idx"),
        CheckConstraint(
            "reason IN (" + ", ".join(f"'{reason}'" for reason in REPORT_REASONS) + ")",
            name="ck_disagree_reports_reason",
        ),
        CheckConstraint(
            f"comment IS NULL OR char_length(comment) <= {REPORT_COMMENT_MAX_LENGTH}",
            name="ck_disagree_reports_comment",
        ),
        # D-07: without a comment "Other" says nothing.
        CheckConstraint(
            "reason <> 'other' OR comment IS NOT NULL", name="ck_disagree_reports_other_comment"
        ),
        CheckConstraint(
            "session_window_id IS NULL OR rules_version IS NOT NULL",
            name="ck_disagree_reports_rules_version",
        ),
        Index("ix_disagree_reports_session_window", "session_window_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    session_window_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("threat_check_session_windows.id", ondelete="CASCADE"),
        nullable=True,
    )
    question_idx: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    sparring_turn_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sparring_turns.id", ondelete="CASCADE"), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The Threat Check rules of the key the player saw (the window's or the turn's), not those at report
    # time. NULL for a Sparring turn without a threat grade (D-15).
    rules_version: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


__all__ = ["REPORT_COMMENT_MAX_LENGTH", "REPORT_REASONS", "DisagreeReport"]
