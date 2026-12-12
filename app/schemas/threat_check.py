"""Wire schemas of the Threat Check API (Phase 273).

No schema sent before an answer carries a verdict or an accepted move (AC-9): a prompt holds the
moves toward the question, an answer response holds that answer's own result. The key appears only
in `WindowSolutionResponse`, which the server refuses while the window is open.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.threat_check import REPORT_COMMENT_MAX_LENGTH
from app.repositories.threat_check_repository import ReportReason
from app.schemas.train import GameMoveFlaw
from app.services.threat_check_service import (
    AnswerKindWire,
    OutcomeWire,
    ResultWire,
    VerdictWire,
    WindowStateWire,
)

_UCI_PATTERN = r"^[a-h][1-8][a-h][1-8][qrbn]?$"
_MAX_ELAPSED_MS = 3_600_000


class WindowProgress(BaseModel):
    position: int
    state: WindowStateWire
    outcome: OutcomeWire | None
    points_scored: int
    # None until the window has ended: the number gives away how many questions hold a threat.
    points_possible: int | None


class ThreatCheckSessionResponse(BaseModel):
    session_id: int
    window_count: int
    current_position: int | None
    session_points: int
    windows: list[WindowProgress]
    # Phase 282 D-15: true for the session of a day that is already done (a second Start that
    # day returns it); the client shows its score.
    completed: bool = False


class Prompt(BaseModel):
    question_idx: int
    path_ucis: list[str]
    timer_remaining_ms: int


class AnsweredQuestion(BaseModel):
    question_idx: int
    result: ResultWire
    points_awarded: int
    arrow_uci: str | None


class WindowStartResponse(BaseModel):
    position: int
    start_fen: str
    orientation: Literal["white", "black"]
    prior_uci: str | None
    is_own: bool
    awaiting_ready: bool
    shown_ucis: list[str]
    answered: list[AnsweredQuestion]
    prompt: Prompt | None
    question_seconds: int
    window_points: int
    session_points: int
    outcome: OutcomeWire | None


class AnswerRequest(BaseModel):
    question_idx: int = Field(ge=1, le=6)
    kind: AnswerKindWire
    arrow_uci: str | None = Field(default=None, pattern=_UCI_PATTERN)
    client_elapsed_ms: int | None = Field(default=None, ge=0, le=_MAX_ELAPSED_MS)


class AnswerResponse(BaseModel):
    question_idx: int
    result: ResultWire
    points_awarded: int
    window_points: int
    session_points: int
    window_ended: bool
    outcome: OutcomeWire | None
    next_prompt: Prompt | None


class SessionResultResponse(BaseModel):
    session_id: int
    session_points: int
    points_possible: int
    # Floored whole percent, as the Score % board shows it.
    score_pct: int
    windows: list[WindowProgress]


class GradedLineWire(BaseModel):
    move: str
    pv: list[str]
    # None for a forced material win outside the engine's lines (D-55).
    es_after: float | None
    gain: float | None
    material: int | None
    mate_ply: int | None
    win_depth: int | None
    kind: Literal["threat", "near", "quiet"]
    # D-55: the move passed the material test. Absent in lines stored before D-55.
    forced: bool = False
    # D-65: the move only takes away a capture the player had. Absent in lines stored before D-65.
    parry: bool = False
    # D-67: a forced win that another forced win makes redundant. Absent in lines stored before D-67.
    delay: bool = False
    # D-70: what the move nets on its own square as a capture (0: no paying capture), and whether it
    # is a paying capture below the material tier. Absent in lines stored before D-70.
    pays: int = 0
    smaller: bool = False


class ReportRequest(BaseModel):
    """Phase 282 D-13: a disagreement with the key of one reached question."""

    question_idx: int = Field(ge=1, le=6)
    reason: ReportReason
    comment: str | None = Field(default=None, max_length=REPORT_COMMENT_MAX_LENGTH)

    @field_validator("comment")
    @classmethod
    def _without_nul(cls, value: str | None) -> str | None:
        """Bug fix (Phase 282 review): Postgres text cannot hold a NUL character, so a comment
        with one failed in the database: a 500 and a Sentry event any user could trigger."""
        return None if value is None else value.replace("\x00", "")


class ReportResponse(BaseModel):
    question_idx: int
    reason: ReportReason
    comment: str | None


class QuestionReport(BaseModel):
    reason: ReportReason
    comment: str | None


class SolutionQuestion(BaseModel):
    question_idx: int
    # The game ply of the question position: where Analyze opens the game for this question.
    ply: int
    fen: str
    last_move_uci: str
    verdict: VerdictWire
    key_ucis: list[str]
    lines: list[GradedLineWire]
    answer: AnswerKindWire | None
    arrow_uci: str | None
    result: ResultWire
    points_awarded: int
    points_possible: int
    arrow_line: GradedLineWire | None
    # The trainer's own report on this question (Phase 282 D-13), so a reload shows it as sent.
    report: QuestionReport | None = None


class WindowSolutionResponse(BaseModel):
    is_own: bool
    game_id: int | None
    kind: Literal["anchored", "threat_free"]
    outcome: OutcomeWire
    orientation: Literal["white", "black"]
    window_points: int
    points_possible: int
    questions: list[SolutionQuestion]
    played_uci: str | None
    played_cost: float | None
    refutation_uci: str | None
    # The game blunder as a flaw, for the avatar's game-move line; None before the anchor.
    game_flaw: GameMoveFlaw | None = None


class PositionThreatsResponse(BaseModel):
    """D-68: the threats of the side that just moved at an analysis-board position (UCI, the drill's
    key, unranked); empty when there is none or on a finished game. `smaller` (D-70) holds the paying
    captures below the material tier: real threats next to a bigger one, drawn translucent."""

    fen: str
    threats: list[str]
    smaller: list[str]
