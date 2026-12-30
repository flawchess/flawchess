"""Wire schemas of the Threat Check API (Phase 273).

No schema sent before an answer carries a verdict or an accepted move (AC-9): a prompt holds the
moves toward the question, an answer response holds that answer's own result. The key appears only
in `WindowSolutionResponse`, which the server refuses while the window is open, and, for the last
question once it is answered, in `ThreatBetterMoveTask` (Phase 282 D-33: the threat is known, the
trainer now looks for a good move). The game's own move appears in the solution only.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.threat_check import REPORT_COMMENT_MAX_LENGTH
from app.repositories.threat_check_repository import ReportReason
from app.schemas.blunder_check import BetterMoveTask, MoveTierWire
from app.schemas.train import GameInfo, GameMoveFlaw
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


class ThreatBetterMoveTask(BetterMoveTask):
    """The better-move step after the last question (D-33): Blunder Check's task plus the position's
    threats to draw, the accepted ones and the smaller ones (D-70)."""

    threat_ucis: list[str]
    smaller_ucis: list[str]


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
    # Set on a window whose better move is still to be played: a reload during the step.
    better_move: ThreatBetterMoveTask | None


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
    better_move: ThreatBetterMoveTask | None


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
    # 282 D-45: the engine refuted the move (it looked like a win and loses to the line's second
    # move). Absent in lines stored before rules version 3.
    refuted: bool = False
    # Rule round 10: a forced win outside the key about as strong as the key. An arrow on it earns a
    # smaller threat's points. Absent in lines stored before rules version 10.
    close: bool = False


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
    # The player's best move, on an earlier question that held a threat (Phase 282 D-34). Null on
    # the last question, where the better-move result names it, and for a deleted game.
    best_uci: str | None = None
    # The trainer's own report on this question (Phase 282 D-13), so a reload shows it as sent.
    report: QuestionReport | None = None


class BetterMoveSolution(BaseModel):
    """The better-move step's result (D-33); no move and no tier when the session closed before one
    was played."""

    best_uci: str
    played_uci: str | None
    tier: MoveTierWire | None
    points_awarded: int
    points_possible: int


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
    # None when the sequence ended before its last question.
    better_move: BetterMoveSolution | None = None
    # D-37: a stranger's game in neutral facts (the date without the time); None on an own window,
    # whose line the client reads from the library card, and for a deleted game.
    game_info: GameInfo | None = None


class PositionThreatsResponse(BaseModel):
    """D-68: the threats of the side that just moved at an analysis-board position (UCI, the drill's
    key, unranked); empty when there is none or on a finished game. `smaller` (D-70) holds the paying
    captures below the material tier: real threats next to a bigger one, drawn translucent."""

    fen: str
    threats: list[str]
    smaller: list[str]
