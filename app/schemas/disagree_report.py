"""Wire schemas of the "Disagree?" reports, shared by Threat Check and Sparring (Phase 292)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.disagree_report import REPORT_COMMENT_MAX_LENGTH

ThreatReportReason = Literal["not_a_threat", "threat_missed", "answer_should_count", "other"]
ReportReason = Literal[
    "not_a_threat",
    "threat_missed",
    "answer_should_count",
    "critical_guess_wrong",
    "move_good_enough",
    "other",
]


class DisagreeReportWire(BaseModel):
    """The player's stored report."""

    reason: ReportReason
    comment: str | None


class DisagreeReportRequest(BaseModel):
    reason: ReportReason
    comment: str | None = Field(default=None, max_length=REPORT_COMMENT_MAX_LENGTH)

    @model_validator(mode="after")
    def _clean_comment(self) -> DisagreeReportRequest:
        """A blank comment is none, and "Other" needs one (D-07).

        Bug fix (Phase 282 review): Postgres text cannot hold a NUL character, so a comment with one
        failed in the database: a 500 and a Sentry event any user could trigger."""
        self.comment = (self.comment or "").replace("\x00", "").strip() or None
        if self.reason == "other" and self.comment is None:
            raise ValueError("This reason needs a comment")
        return self
