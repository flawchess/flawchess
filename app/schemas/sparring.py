"""Wire schemas of the Sparring API (Phase 288).

`TurnState` is the one answer to every request about a turn: what the player may know of it right now
(AC-5). The answer key never leaves the server during a game: with live feedback on, the state says
right or wrong, never which move the threat was (D2, live feedback); with it off, nothing of a grade
shows before the game is over. After the game, `SparringReviewResponse` gives the analysis board the
threats.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Final, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.models.sparring import BELT_RUNGS
from app.schemas.bots import _MAX_BOT_ELO, _MAX_PERSONA_ID_LENGTH, _MIN_BOT_ELO
from app.schemas.disagree_report import DisagreeReportWire, ReportReason
from app.schemas.normalization import Color
from app.services.sparring_rules import BELT_LADDER, MAX_TAKEN_BACK, MIN_BASE_SECONDS, BeltColor
from app.services.train_score import MoveTier

# Longer than any real game; keeps junk out before the moves are replayed.
MAX_GAME_PLIES: Final = 600
# The limit of an INTEGER column.
_MAX_MS: Final = 2**31 - 1

UciMove = Annotated[str, StringConstraints(pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")]
# Time on the player's clock since the bot's move appeared.
TurnMs = Annotated[int, Field(ge=0, le=_MAX_MS)]
AnswerKindWire = Literal["arrow", "none"]
ThreatResultWire = Literal[
    "caught",
    "smaller_threat",
    "correct_none",
    "accepted_unclear",
    "missed",
    "wrong_arrow",
    "false_alarm",
]
HiddenThreatWire = Literal["spotted", "missed"]
BankReason = Literal["decided", "limit"]
GameStatusWire = Literal["open", "finished", "abandoned"]
GameOutcomeWire = Literal["win", "loss", "draw"]
# Why a game does not count on the boards (D8).
NotRankedReason = Literal["no_rating", "bot_too_weak"]
# Where the player's rating comes from (`app/services/sparring_rating.py`).
SparringRatingSource = Literal["imported_games", "bot_games"]
# Phase 291: whether a win earned a belt, or what it lacked.
BeltOutcome = Literal["earned", "too_low", "too_short", "checks_off"]


class StartSparringRequest(BaseModel):
    """A new game. The uuid is the client's, the same one the finished game is stored under."""

    game_uuid: str
    user_color: Color
    # D-31: named bots only, whose strength is measured.
    persona_id: str = Field(pattern=r"^[a-z0-9-]+$", max_length=_MAX_PERSONA_ID_LENGTH)
    # The bot's rating as shown to the player.
    bot_rating: int = Field(ge=_MIN_BOT_ELO, le=_MAX_BOT_ELO)
    tc_preset: str = Field(pattern=r"^\d{1,5}\+\d{1,3}$")
    check_threat: bool = True
    check_critical: bool = True
    check_blunder: bool = True
    live_feedback: bool = True

    @field_validator("game_uuid")
    @classmethod
    def _canonical_uuid(cls, value: str) -> str:
        try:
            return str(uuid.UUID(value))
        except ValueError as exc:
            raise ValueError("game_uuid must be a valid UUID") from exc

    @field_validator("tc_preset")
    @classmethod
    def _slow_enough(cls, value: str) -> str:
        if int(value.split("+")[0]) < MIN_BASE_SECONDS:
            raise ValueError("Sparring needs a time control of 10+0 or slower")
        return value

    @model_validator(mode="after")
    def _some_check(self) -> StartSparringRequest:
        if not (self.check_threat or self.check_critical or self.check_blunder):
            raise ValueError("At least one check must be on")
        return self


class SparringDay(BaseModel):
    """The local day a game belongs to (D7)."""

    # Games a day by the settings: the goal, and the most that can be started.
    goal: int
    # Games of the day that count to the goal, and slots used (D-51: `slots_used` in the repository).
    counted: int
    slots_used: int
    completed: bool


class SparringGameResponse(BaseModel):
    game_uuid: str
    day: SparringDay
    # D8: whether the game counts on the Points and on the Score % board, and why not.
    counts_points: bool
    counts_score: bool
    not_ranked: NotRankedReason | None


class AnswerWire(BaseModel):
    kind: AnswerKindWire
    arrow_uci: UciMove | None = None

    @model_validator(mode="after")
    def _arrow_matches_kind(self) -> AnswerWire:
        if (self.kind == "arrow") != (self.arrow_uci is not None):
            raise ValueError("An arrow answer needs a move, and only an arrow answer has one")
        return self


class TurnRequest(BaseModel):
    """Every request about a turn carries the game so far, so none depends on an earlier one that
    may have been lost."""

    moves: list[UciMove] = Field(max_length=MAX_GAME_PLIES)


class AnswerRequest(TurnRequest):
    answer: AnswerWire


class MoveRequest(TurnRequest):
    move: UciMove
    # "One critical move" (true) or "several" (false); None when the question was not shown.
    guessed_critical: bool | None = None
    # The client stopped waiting for the verdict (D2): the threat answer is unscored.
    gave_up: bool = False
    # The threat answer once more, for a server that never got it.
    answer: AnswerWire | None = None
    # D-67, for the record only: nothing of it is scored. The moves tried under confirmation and not
    # played, and when each step was taken. None: the step was not asked, or the client does not know.
    taken_back: list[UciMove] = Field(default_factory=list, max_length=MAX_TAKEN_BACK)
    answer_ms: TurnMs | None = None
    guess_ms: TurnMs | None = None
    move_ms: TurnMs | None = None


class Points(BaseModel):
    """Of a turn or a game never below 0. Of a move that was a blunder they are what it took back (D-90)."""

    scored: int
    possible: int


class ThreatFeedback(BaseModel):
    result: ThreatResultWire
    correct: bool
    points: Points
    # D-63: the bot does have a threat, but one too hard to ask for, so every answer was accepted.
    # Whether the player's arrow was that threat. None: no such threat, or another accepted arrow.
    hidden: HiddenThreatWire | None = None
    # D-69: accepted because the bot has good moves and none of them stands out as the threat.
    no_clear_threat: bool = False


class CriticalFeedback(BaseModel):
    """Revealed after the move (D4)."""

    one_critical: bool
    correct: bool
    points: Points


class MoveFeedback(BaseModel):
    # Always false with the blunder check off.
    is_blunder: bool
    # The tier after the question at a critical position (D-92), else None.
    tier: MoveTier | None
    # None when the move does not score: the points were banked before it (D10). 0 of 0 for a move that
    # was only safe, below 0 for a blunder that took back the turn's points (D-90).
    points: Points | None


class TurnFeedback(BaseModel):
    """What a turn's answers and move were worth. A part that was not asked or not scored is None."""

    threat: ThreatFeedback | None = None
    critical: CriticalFeedback | None = None
    move: MoveFeedback | None = None


class TurnState(TurnFeedback):
    """The feedback fields are filled with live feedback only."""

    ply: int
    # False: nothing is asked, confirmed or scored at this turn (D-11, D-12), or the points are banked.
    routine: bool
    asks_threat: bool = False
    graded: bool = False
    # Known once graded.
    ask_critical: bool = False
    banked: BankReason | None = None
    answered: bool = False
    # The grade came too late, the threat question is unscored.
    late: bool = False
    moved: bool = False
    # The points of the game so far; live feedback only.
    points: Points | None = None


class CheckSummary(BaseModel):
    """One line of the result: how often it was judged, how often it was right, the points."""

    count: int
    right: int
    points: Points


class SparringScoreSheet(BaseModel):
    """The statistics of a game that is over: in the result dialog and on the analysis board (D-78)."""

    points: Points
    # None for a check that was off.
    threat: CheckSummary | None
    critical_guess: CheckSummary | None
    critical_move: CheckSummary | None
    safe_move: CheckSummary | None


class BeltKey(BaseModel):
    rung: int = Field(ge=BELT_RUNGS[0], le=BELT_RUNGS[-1])
    belt: BeltColor


class GameBelt(BeltKey):
    """The belt a win earned, or the next one of its row and why the game did not earn it (Phase 291)."""

    outcome: BeltOutcome


class BeltWire(BeltKey):
    # The Score % of the game that earned it.
    score: int
    # Whether its modal was shown.
    celebrated: bool


class SparringBeltsResponse(BaseModel):
    # In the order they were earned.
    belts: list[BeltWire]


class CelebrateBeltsRequest(BaseModel):
    belts: list[BeltKey] = Field(max_length=len(BELT_RUNGS) * len(BELT_LADDER))


class SparringSummaryResponse(SparringScoreSheet):
    status: GameStatusWire
    outcome: GameOutcomeWire | None
    banked: BankReason | None
    # Turns whose grade is still on its way.
    pending: int
    # D-75: the first turn that lost points, where the review opens. None: no turn did.
    first_lost_ply: int | None
    counts_points: bool
    counts_score: bool
    not_ranked: NotRankedReason | None
    counts_to_goal: bool
    day: SparringDay
    # None: not a win, not judged yet, or nothing left to earn on this row.
    belt: GameBelt | None


class TurnReview(TurnFeedback):
    """One turn on the analysis board (D9, D-70): the position after `ply` moves, with the player to
    move."""

    ply: int
    threats: list[str]
    smaller: list[str]
    # D-74: the player's arrow when it was wrong. A right one is among the threats.
    wrong_arrow: str | None
    # 0 of 0: nothing of the turn was scored.
    points: Points
    # Phase 292: what the player can disagree with, by the parts that lost points. Empty: nothing.
    report_reasons: list[ReportReason] = Field(default_factory=list)
    # The player's own report.
    report: DisagreeReportWire | None = None


class SparringReviewResponse(BaseModel):
    # Turns whose grade is still on its way, right after the game.
    pending: int
    turns: list[TurnReview]
    # None: not a finished Sparring game of this player.
    score: SparringScoreSheet | None
