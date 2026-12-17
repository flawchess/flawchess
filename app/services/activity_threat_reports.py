"""The Threat Check "Disagree?" reports for the activity dashboard.

One row per report (`threat_check_reports`, Phase 282 D-13) with what an admin needs to judge it:
who made it, the reason and comment, the key the trainer saw, what they answered, and the position,
as game and ply and as FENs (the game of a window can be deleted, the window keeps its snapshot).
Moves are in SAN. `scripts/threat_check/triage_reports.py` regrades the same reports under the
current rules. Read-only.
"""

from __future__ import annotations

import datetime
from typing import Final, Literal, TypedDict, cast

import chess
from sqlalchemy import Date, select
from sqlalchemy import cast as sa_cast
from sqlalchemy.ext.asyncio import AsyncConnection

from app.models.threat_check import (
    AnswerResult,
    QuestionVerdict,
    ThreatCheckAnswer,
    ThreatCheckQuestion,
    ThreatCheckReport,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
)
from app.models.user import User
from app.services.threat_check_rules import THREAT_RULES_VERSION
from app.services.threat_grader import null_move_board
from app.services.train_leaderboard import display_name

ReportReason = Literal["not_a_threat", "threat_missed", "answer_should_count"]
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


class ThreatReportRow(TypedDict):
    """One report as served to the page."""

    id: int
    day: str
    user_id: int
    # Lichess username, else chess.com, else "Anonymous", as on the Train leaderboards.
    username: str
    reason: ReportReason
    comment: str | None
    # The rules version of the key the trainer saw, and whether it is still the current one.
    rules_version: int
    rules_current: bool
    # None once the game is deleted.
    game_id: int | None
    # Game ply of the solver's move at the question; the position is the board before it.
    ply: int
    player: Literal["white", "black"]
    fen: str
    # The same board after the solver passes, the opponent to move: what the grader judges.
    pass_fen: str
    verdict: VerdictName
    # The accepted moves the trainer was shown; empty for "none".
    key: list[str]
    # The drawn arrow, None for "No threat" and a timeout.
    arrow: str | None
    result: ResultName | None


def _san(null_board: chess.Board, uci: str) -> str:
    """SAN of the opponent's move `uci`; a drawn promotion may lack its piece, so the squares
    decide when the move itself is not legal. The UCI as it is when nothing matches."""
    move = chess.Move.from_uci(uci)
    if move not in null_board.legal_moves:
        same_squares = (
            m
            for m in null_board.legal_moves
            if (m.from_square, m.to_square) == (move.from_square, move.to_square)
        )
        found = next(same_squares, None)
        if found is None:
            return uci
        move = found
    return null_board.san(move)


async def fetch_threat_check_reports(
    conn: AsyncConnection, window_start: datetime.date, window_end: datetime.date | None
) -> list[ThreatReportRow]:
    """All reports made on the days `window_start` to `window_end` (None: no end), newest first."""
    day = sa_cast(ThreatCheckReport.created_at, Date)
    stmt = (
        select(
            ThreatCheckReport.id,
            day.label("day"),
            ThreatCheckReport.user_id,
            User.lichess_username,
            User.chess_com_username,
            ThreatCheckReport.reason,
            ThreatCheckReport.comment,
            ThreatCheckReport.rules_version,
            ThreatCheckWindow.game_id,
            ThreatCheckWindow.responder_is_white,
            ThreatCheckWindow.start_fen,
            ThreatCheckWindow.move_ucis,
            ThreatCheckWindow.first_ply,
            ThreatCheckQuestion.ply,
            ThreatCheckQuestion.verdict,
            ThreatCheckQuestion.key_ucis,
            ThreatCheckAnswer.arrow_uci,
            ThreatCheckAnswer.result,
        )
        .join(User, User.id == ThreatCheckReport.user_id)
        .join(
            ThreatCheckSessionWindow,
            ThreatCheckSessionWindow.id == ThreatCheckReport.session_window_id,
        )
        .join(ThreatCheckWindow, ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id)
        .join(
            ThreatCheckQuestion,
            (ThreatCheckQuestion.window_id == ThreatCheckWindow.id)
            & (ThreatCheckQuestion.idx == ThreatCheckReport.question_idx),
        )
        .outerjoin(
            ThreatCheckAnswer,
            (ThreatCheckAnswer.session_window_id == ThreatCheckReport.session_window_id)
            & (ThreatCheckAnswer.question_idx == ThreatCheckReport.question_idx),
        )
        .where(day >= window_start)
        .order_by(ThreatCheckReport.created_at.desc(), ThreatCheckReport.id.desc())
    )
    if window_end is not None:
        stmt = stmt.where(day <= window_end)
    rows: list[ThreatReportRow] = []
    for r in (await conn.execute(stmt)).all():
        board = chess.Board(r.start_fen)
        for uci in r.move_ucis.split()[: r.ply - r.first_ply]:
            board.push_uci(uci)
        null_board = null_move_board(board)
        rows.append(
            ThreatReportRow(
                id=r.id,
                day=r.day.isoformat(),
                user_id=r.user_id,
                username=display_name(r.lichess_username, r.chess_com_username),
                reason=cast(ReportReason, r.reason),
                comment=r.comment,
                rules_version=r.rules_version,
                rules_current=r.rules_version == THREAT_RULES_VERSION,
                game_id=r.game_id,
                ply=r.ply,
                player="white" if r.responder_is_white else "black",
                fen=board.fen(),
                pass_fen=null_board.fen(),
                verdict=_VERDICT_NAMES[QuestionVerdict(r.verdict)],
                key=[_san(null_board, uci) for uci in r.key_ucis.split()],
                arrow=None if r.arrow_uci is None else _san(null_board, r.arrow_uci),
                result=None if r.result is None else _RESULT_NAMES[AnswerResult(r.result)],
            )
        )
    return rows
