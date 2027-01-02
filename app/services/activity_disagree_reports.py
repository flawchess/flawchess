"""The "Disagree?" reports of Threat Check and Sparring for the activity dashboard.

One row per report (`disagree_reports`, Phases 282 and 292) with what an admin needs to judge it: who made
it, the reason and comment, the key the player saw, what they answered, and the position, as game and ply
and as FENs (the game can be deleted, the window and the Sparring game keep their own moves). A Sparring row
also has the turn's points, its guess and its move, because the review on the analysis board loads only for
the player. Moves are in SAN. `scripts/threat_check/triage_reports.py` regrades the reports about a threat
under the current rules. Read-only.
"""

from __future__ import annotations

import datetime
from typing import Any, Final, Literal, TypedDict, cast

import chess
from sqlalchemy import Date, Row, Select, select
from sqlalchemy import cast as sa_cast
from sqlalchemy.ext.asyncio import AsyncConnection

from app.models.disagree_report import DisagreeReport
from app.models.sparring import SparringGame, SparringTurn
from app.models.threat_check import (
    AnswerResult,
    QuestionVerdict,
    ThreatCheckAnswer,
    ThreatCheckQuestion,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
)
from app.models.user import User
from app.schemas.disagree_report import ReportReason
from app.services.threat_check_rules import THREAT_RULES_VERSION
from app.services.threat_grader import null_move_board
from app.services.train_leaderboard import display_name

Source = Literal["threat_check", "sparring"]
VerdictName = Literal["none", "unclear", "threat"]
ResultName = Literal[
    "caught",
    "correct_none",
    "accepted_unclear",
    "missed",
    "wrong_arrow",
    "false_alarm",
    "timeout",
    "smaller_threat",
]

_VERDICT_NAMES: Final[dict[QuestionVerdict, VerdictName]] = {
    QuestionVerdict.NONE: "none",
    QuestionVerdict.UNCLEAR: "unclear",
    QuestionVerdict.THREAT: "threat",
}
_RESULT_NAMES: Final[dict[AnswerResult, ResultName]] = {
    AnswerResult.CAUGHT: "caught",
    AnswerResult.CORRECT_NONE: "correct_none",
    AnswerResult.ACCEPTED_UNCLEAR: "accepted_unclear",
    AnswerResult.MISSED: "missed",
    AnswerResult.WRONG_ARROW: "wrong_arrow",
    AnswerResult.FALSE_ALARM: "false_alarm",
    AnswerResult.TIMEOUT: "timeout",
    AnswerResult.SMALLER_THREAT: "smaller_threat",
}


class SparringTurnFacts(TypedDict):
    """What a Sparring turn was graded on besides its threat."""

    points_scored: int
    points_possible: int
    # "One critical move" or several; None when the question was not asked or not answered.
    guessed_one: bool | None
    is_critical: bool | None
    # None when the game ended before the move.
    move: str | None
    best_move: str | None
    # Expected score the move cost against the best one.
    move_drop: float | None


class DisagreeReportRow(TypedDict):
    """One report as served to the page."""

    id: int
    source: Source
    day: str
    user_id: int
    # Lichess username, else chess.com, else "Anonymous", as on the Train leaderboards.
    username: str
    reason: ReportReason
    comment: str | None
    # The rules version of the key the player saw, and whether it is still the current one. None for a
    # Sparring turn without a threat grade.
    rules_version: int | None
    rules_current: bool
    # None once the game is deleted.
    game_id: int | None
    # Game ply of the player's move at the question; the position is the board before it.
    ply: int
    player: Literal["white", "black"]
    fen: str
    # The same board after the player passes, the opponent to move: what the grader judges. None when
    # no threat was graded, which includes a position in check.
    pass_fen: str | None
    verdict: VerdictName | None
    # The accepted moves the player was shown; empty for "none".
    key: list[str]
    # The drawn arrow, None for "No threat", a timeout and no answer.
    arrow: str | None
    result: ResultName | None
    # None for Threat Check.
    turn: SparringTurnFacts | None


def _san(board: chess.Board, uci: str) -> str:
    """SAN of the move `uci` by the side to move; a drawn promotion may lack its piece, so the squares
    decide when the move itself is not legal. The UCI as it is when nothing matches."""
    move = chess.Move.from_uci(uci)
    if move not in board.legal_moves:
        same_squares = (
            m
            for m in board.legal_moves
            if (m.from_square, m.to_square) == (move.from_square, move.to_square)
        )
        found = next(same_squares, None)
        if found is None:
            return uci
        move = found
    return board.san(move)


_DAY: Final = sa_cast(DisagreeReport.created_at, Date)
_COMMON: Final = (
    DisagreeReport.id,
    DisagreeReport.created_at,
    _DAY.label("day"),
    DisagreeReport.user_id,
    User.lichess_username,
    User.chess_com_username,
    DisagreeReport.reason,
    DisagreeReport.comment,
    DisagreeReport.rules_version,
)


def _threat_check_reports() -> Select[Any]:
    return (
        select(
            *_COMMON,
            ThreatCheckWindow.game_id,
            ThreatCheckWindow.responder_is_white.label("is_white"),
            ThreatCheckWindow.start_fen,
            ThreatCheckWindow.move_ucis,
            ThreatCheckWindow.first_ply,
            ThreatCheckQuestion.ply,
            ThreatCheckQuestion.verdict,
            ThreatCheckQuestion.key_ucis,
            ThreatCheckAnswer.arrow_uci,
            ThreatCheckAnswer.result,
        )
        .join(User, User.id == DisagreeReport.user_id)
        .join(
            ThreatCheckSessionWindow,
            ThreatCheckSessionWindow.id == DisagreeReport.session_window_id,
        )
        .join(ThreatCheckWindow, ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id)
        .join(
            ThreatCheckQuestion,
            (ThreatCheckQuestion.window_id == ThreatCheckWindow.id)
            & (ThreatCheckQuestion.idx == DisagreeReport.question_idx),
        )
        .outerjoin(
            ThreatCheckAnswer,
            (ThreatCheckAnswer.session_window_id == DisagreeReport.session_window_id)
            & (ThreatCheckAnswer.question_idx == DisagreeReport.question_idx),
        )
    )


def _sparring_reports() -> Select[Any]:
    return (
        select(
            *_COMMON,
            SparringGame.game_id,
            SparringGame.user_is_white.label("is_white"),
            SparringGame.moves,
            SparringTurn.ply,
            SparringTurn.verdict,
            SparringTurn.key_ucis,
            SparringTurn.arrow_uci,
            SparringTurn.threat_result.label("result"),
            SparringTurn.points_scored,
            SparringTurn.points_possible,
            SparringTurn.guessed_critical,
            SparringTurn.is_critical,
            SparringTurn.move_uci,
            SparringTurn.top_moves,
            SparringTurn.move_drop,
        )
        .join(User, User.id == DisagreeReport.user_id)
        .join(SparringTurn, SparringTurn.id == DisagreeReport.sparring_turn_id)
        .join(SparringGame, SparringGame.id == SparringTurn.sparring_game_id)
    )


def _played(board: chess.Board, ucis: list[str]) -> chess.Board:
    for uci in ucis:
        board.push_uci(uci)
    return board


def _turn_facts(r: Row[Any], board: chess.Board) -> SparringTurnFacts:
    best = r.top_moves[0]["uci"] if r.top_moves else None
    return SparringTurnFacts(
        points_scored=r.points_scored,
        points_possible=r.points_possible,
        guessed_one=r.guessed_critical,
        is_critical=r.is_critical,
        move=None if r.move_uci is None else _san(board, r.move_uci),
        best_move=None if best is None else _san(board, best),
        move_drop=r.move_drop,
    )


def _report_row(
    r: Row[Any], source: Source, board: chess.Board, turn: SparringTurnFacts | None
) -> DisagreeReportRow:
    null_board = None if r.verdict is None else null_move_board(board)
    # A Sparring turn can have an answer without a grade; its arrow is then named by its squares.
    arrow_board = board if null_board is None else null_board
    return DisagreeReportRow(
        id=r.id,
        source=source,
        day=r.day.isoformat(),
        user_id=r.user_id,
        username=display_name(r.lichess_username, r.chess_com_username),
        reason=cast(ReportReason, r.reason),
        comment=r.comment,
        rules_version=r.rules_version,
        rules_current=r.rules_version == THREAT_RULES_VERSION,
        game_id=r.game_id,
        ply=r.ply,
        player="white" if r.is_white else "black",
        fen=board.fen(),
        pass_fen=None if null_board is None else null_board.fen(),
        verdict=None if r.verdict is None else _VERDICT_NAMES[QuestionVerdict(r.verdict)],
        key=[] if null_board is None else [_san(null_board, uci) for uci in r.key_ucis.split()],
        arrow=None if r.arrow_uci is None else _san(arrow_board, r.arrow_uci),
        result=None if r.result is None else _RESULT_NAMES[AnswerResult(r.result)],
        turn=turn,
    )


async def fetch_disagree_reports(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date | None
) -> list[DisagreeReportRow]:
    """All reports made on the days `window_start` to `window_end` (None: no end), newest first."""

    async def rows_of(stmt: Select[Any]) -> list[Row[Any]]:
        stmt = stmt.where(_DAY >= window_start)
        if window_end is not None:
            stmt = stmt.where(_DAY <= window_end)
        return list((await conn.execute(stmt)).all())

    found: list[tuple[datetime.datetime, DisagreeReportRow]] = []
    for r in await rows_of(_threat_check_reports()):
        board = _played(chess.Board(r.start_fen), r.move_ucis.split()[: r.ply - r.first_ply])
        found.append((r.created_at, _report_row(r, "threat_check", board, None)))
    for r in await rows_of(_sparring_reports()):
        board = _played(chess.Board(), r.moves.split()[: r.ply])
        found.append((r.created_at, _report_row(r, "sparring", board, _turn_facts(r, board))))
    found.sort(key=lambda entry: (entry[0], entry[1]["id"]), reverse=True)
    return [row for _, row in found]
