"""Sparring: a scored thinking routine over a live bot game (Phase 288, SEED-261204-eji).

The bot plays in the browser; this service asks, grades and scores. Every request about a turn carries the
game's moves so far, so a lost request costs one turn at most and none depends on another one. The server is the
authority on what is asked, on the points and on banking.

A request never waits for a grade with a database connection in hand: it commits, waits for the
turn's task (`sparring_live`), and reads the turn again.
"""

from __future__ import annotations

import asyncio
import datetime
from collections.abc import Callable, Sequence
from typing import Final, cast

import chess
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.disagree_report import DisagreeReport
from app.models.sparring import SparringGame, SparringTurn
from app.models.threat_check import CORRECT_RESULTS, AnswerKind, AnswerResult, QuestionVerdict
from app.repositories import (
    disagree_report_repository,
    sparring_repository as repo,
    threat_check_repository,
    train_repository,
)
from app.schemas.disagree_report import (
    DisagreeReportRequest,
    DisagreeReportWire,
    ReportReason,
)
from app.schemas.normalization import Color, GameResult, Termination
from app.schemas.sparring import (
    AnswerRequest,
    AnswerWire,
    BankReason,
    CheckSummary,
    CriticalFeedback,
    GameOutcomeWire,
    GameStatusWire,
    MoveFeedback,
    MoveRequest,
    NotRankedReason,
    Points,
    SparringDay,
    SparringGameResponse,
    SparringReviewResponse,
    SparringScoreSheet,
    SparringSummaryResponse,
    StartSparringRequest,
    ThreatFeedback,
    ThreatResultWire,
    TurnFeedback,
    TurnRequest,
    TurnReview,
    TurnState,
)
from app.services import engine, sparring_belts, sparring_live, sparring_workers
from app.services.sparring_live import (
    board_at,
    facts_of,
    hidden_threat,
    is_banked,
    is_pending,
    score_of,
    settle,
)
from app.services.sparring_rating import not_ranked_reason, player_rating
from app.services.sparring_rules import (
    ANSWER_WAIT_LIMIT_MS,
    ANSWER_WAIT_NETWORK_MARGIN_MS,
    GOAL_MIN_RESIGN_MOVE,
    RESERVATION_SECONDS,
    RESERVED_WORKERS,
    ROUTINE_FROM_PLY,
)
from app.services.sparring_scoring import Part, TurnScore, move_tier, total
from app.services.threat_grader import null_move_board
from app.services.train_scheduler import local_today

# How long a request waits for grades nobody is held up by: the turn's own (the client asks ahead)
# and the played move's (it shows when it arrives).
GRADE_WAIT_SECONDS: Final[float] = 20.0
# How long the end of the game waits for the last grades.
SUMMARY_WAIT_SECONDS: Final[float] = 6.0
_SQUARES: Final = 4

_RESULT_WIRE: Final[dict[AnswerResult, ThreatResultWire]] = {
    AnswerResult.CAUGHT: "caught",
    AnswerResult.SMALLER_THREAT: "smaller_threat",
    AnswerResult.CORRECT_NONE: "correct_none",
    AnswerResult.ACCEPTED_UNCLEAR: "accepted_unclear",
    AnswerResult.MISSED: "missed",
    AnswerResult.WRONG_ARROW: "wrong_arrow",
    AnswerResult.FALSE_ALARM: "false_alarm",
}
# What a player can disagree with when the threat part lost points.
_THREAT_REASONS: Final[tuple[ReportReason, ...]] = (
    "not_a_threat",
    "threat_missed",
    "answer_should_count",
)
# D-74: arrows on no threat at all. A smaller threat is drawn as one.
_WRONG_ARROW_RESULTS: Final = frozenset({AnswerResult.WRONG_ARROW, AnswerResult.FALSE_ALARM})


class SparringNotFoundError(Exception):
    """No such game of this user (404)."""


class SparringConflictError(Exception):
    """The request does not fit the state (409); `reason` is a closed vocabulary for the client."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class SparringInvalidError(Exception):
    """Moves that are not a legal game, or an arrow that is no move of the bot (422)."""


# ---------------------------------------------------------------------------
# Starting a game (D7, D8)
# ---------------------------------------------------------------------------


def not_ranked_of(game: SparringGame) -> NotRankedReason | None:
    """Why a started game does not count, as decided at its start: the player's rating may have changed, or its
    source."""
    if game.counts_points:
        return None
    return "no_rating" if game.player_rating is None else "bot_too_weak"


async def _day(session: AsyncSession, *, user_id: int, day: datetime.date) -> SparringDay:
    settings = await train_repository.get_or_create_settings(session, user_id=user_id)
    goal = settings.sparring_games_per_day
    counted = await repo.counted_games(session, user_id=user_id, day=day)
    return SparringDay(
        goal=goal,
        counted=len(counted),
        slots_used=await repo.slots_used(session, user_id=user_id, day=day, goal=goal),
        completed=any(game.completes_day for game in counted),
    )


async def start_game(
    session: AsyncSession,
    *,
    user_id: int,
    request: StartSparringRequest,
    now_utc: datetime.datetime,
) -> SparringGameResponse:
    """Open a game and use a slot of the day. The same uuid again returns the same game."""
    await threat_check_repository.lock_trainer(session, user_id=user_id)
    game = await repo.game_by_uuid(session, user_id=user_id, game_uuid=request.game_uuid)
    if game is None:
        game = await _new_game(session, user_id=user_id, request=request, now_utc=now_utc)
    engine.reserve_interactive(RESERVED_WORKERS, RESERVATION_SECONDS)
    # Not awaited: the first start takes 0.6 s, and the first question comes at move 6.
    sparring_workers.warm_up()
    return SparringGameResponse(
        game_uuid=game.game_uuid,
        day=await _day(session, user_id=user_id, day=game.session_date),
        counts_points=game.counts_points,
        counts_score=game.counts_score,
        not_ranked=not_ranked_of(game),
    )


async def _new_game(
    session: AsyncSession,
    *,
    user_id: int,
    request: StartSparringRequest,
    now_utc: datetime.datetime,
) -> SparringGame:
    settings = await train_repository.get_or_create_settings(session, user_id=user_id)
    day = local_today(settings.timezone, now_utc)
    goal = settings.sparring_games_per_day
    if goal == 0:
        raise SparringConflictError("mode_off")
    if await repo.slots_used(session, user_id=user_id, day=day, goal=goal) >= goal:
        raise SparringConflictError("daily_limit")
    await repo.abandon_open_games(session, user_id=user_id)
    rating = await player_rating(session, user_id=user_id)
    counts = not_ranked_reason(rating, request.bot_rating) is None
    all_checks = request.check_threat and request.check_critical and request.check_blunder
    game = SparringGame(
        user_id=user_id,
        game_uuid=request.game_uuid,
        status="open",
        session_date=day,
        goal_at_start=goal,
        user_is_white=request.user_color == "white",
        persona_id=request.persona_id,
        bot_rating=request.bot_rating,
        player_rating=None if rating is None else rating.value,
        tc_preset=request.tc_preset,
        check_threat=request.check_threat,
        check_critical=request.check_critical,
        check_blunder=request.check_blunder,
        live_feedback=request.live_feedback,
        counts_points=counts,
        counts_score=counts and all_checks,
        moves="",
        counts_to_goal=False,
        completes_day=False,
        started_at=now_utc,
    )
    session.add(game)
    await session.flush()
    return game


# ---------------------------------------------------------------------------
# A turn
# ---------------------------------------------------------------------------


def _replay(moves: Sequence[str]) -> chess.Board:
    try:
        return board_at(moves)
    except ValueError as exc:
        raise SparringInvalidError from exc


def _has_routine(board: chess.Board) -> bool:
    """D-11, D-12: past the opening, a position that is new in this game, and a choice to make."""
    if board.ply() < ROUTINE_FROM_PLY or board.is_repetition(2):
        return False
    return board.legal_moves.count() > 1


async def _fit_moves(
    session: AsyncSession, game: SparringGame, moves: list[str], turns: Sequence[SparringTurn]
) -> SparringTurn | None:
    """Take over the client's moves and return the turn at their end, if there is one already. They must continue the stored game, with one exception.

    The client asks for a grade as soon as the bot has chosen its move, before the move is on the
    board. A reload in that moment lets the bot choose again, and it can choose differently: the
    last bot move may be replaced as long as the player has not acted on it.
    """
    stored = game.moves.split()
    common = next(
        (i for i, (a, b) in enumerate(zip(stored, moves, strict=False)) if a != b),
        min(len(stored), len(moves)),
    )
    current = next((t for t in turns if t.ply == len(moves)), None)
    if common == len(moves):
        return current
    if common < len(stored):
        last = next((t for t in turns if t.ply == len(stored)), None)
        bot_moved_last = _is_players_turn(game, len(stored))
        acted = last is not None and (last.answer is not None or last.move_uci is not None)
        if common != len(stored) - 1 or not bot_moved_last or acted:
            raise SparringConflictError("moves_differ")
        if last is not None:
            if game.banked_at_ply == last.ply:
                # Bug fix (review): the points stayed banked by a position that never came on the board,
                # and the rest of the game had no questions.
                game.banked_at_ply, game.bank_reason = None, None
            await session.delete(last)
            await session.flush()
            current = None if current is last else current
    game.moves = " ".join(moves)
    return current


def _is_players_turn(game: SparringGame, ply: int) -> bool:
    return (ply % 2 == 0) == game.user_is_white


async def _enter_turn(
    session: AsyncSession, *, user_id: int, game_uuid: str, moves: list[str]
) -> tuple[SparringGame, SparringTurn | None, chess.Board]:
    """Lock the game, bring its moves up to date, and find or create the turn at their end. The
    turn is None when it has no routine."""
    game = await repo.game_by_uuid(session, user_id=user_id, game_uuid=game_uuid, lock=True)
    if game is None:
        raise SparringNotFoundError
    if game.status != "open":
        raise SparringConflictError("game_over")
    engine.reserve_interactive(RESERVED_WORKERS, RESERVATION_SECONDS)
    board = _replay(moves)
    ply = len(moves)
    if not _is_players_turn(game, ply) or board.is_game_over():
        raise SparringInvalidError
    turns = await repo.turns_of(session, sparring_game_id=game.id)
    turn = await _fit_moves(session, game, moves, turns)
    if turn is None and not is_banked(game, ply) and _has_routine(board):
        turn = SparringTurn(
            sparring_game_id=game.id,
            ply=ply,
            asks_threat=game.check_threat and not board.is_check(),
        )
        session.add(turn)
        await session.flush()
    return game, turn, board


async def _reload(
    session: AsyncSession, turn: SparringTurn, *, lock: bool = False
) -> tuple[SparringGame, SparringTurn]:
    found = await repo.turn_with_game(session, turn_id=turn.id, lock=lock)
    if found is None:
        # The bot chose another move after a reload (`_fit_moves`): this turn never happened.
        raise SparringConflictError("moves_differ")
    return found


async def _state(
    session: AsyncSession, game: SparringGame, turn: SparringTurn | None, ply: int
) -> TurnState:
    banked = cast(BankReason | None, game.bank_reason) if is_banked(game, ply) else None
    points: Points | None = None
    if game.live_feedback:
        turns = await repo.turns_of(session, sparring_game_id=game.id)
        points = Points(
            scored=sum(t.points_scored for t in turns),
            possible=sum(t.points_possible for t in turns),
        )
    if turn is None:
        return TurnState(ply=ply, routine=False, banked=banked, points=points)
    state = TurnState(
        ply=ply,
        routine=banked is None,
        asks_threat=turn.asks_threat,
        graded=turn.graded_at is not None,
        ask_critical=turn.critical_asked,
        banked=banked,
        answered=turn.answer is not None,
        late=turn.answer_void,
        moved=turn.move_uci is not None,
        points=points,
    )
    if game.live_feedback and banked is None:
        _add_feedback(state, game, turn)
    return state


def _points(part: Part) -> Points:
    return Points(scored=part.scored, possible=part.possible)


def _no_clear_threat(turn: SparringTurn) -> bool:
    """D-69: unclear by the grader's own verdict: passing is expensive, but no single move is the
    threat. With an `unclear_reason` it is unclear for another cause, which this must not claim."""
    return (
        turn.threat_result == AnswerResult.ACCEPTED_UNCLEAR
        and turn.verdict == QuestionVerdict.UNCLEAR
        and turn.unclear_reason is None
    )


def _add_feedback(state: TurnFeedback, game: SparringGame, turn: SparringTurn) -> None:
    """D2, D4, D5: right or wrong after the threat answer, the rest after the move. Never which move
    the threat was: that is for the review (`review_of_game`)."""
    score = score_of(game, turn)
    if score.threat is not None and turn.threat_result is not None:
        result = AnswerResult(turn.threat_result)
        state.threat = ThreatFeedback(
            result=_RESULT_WIRE[result],
            correct=result in CORRECT_RESULTS,
            points=_points(score.threat),
            hidden=hidden_threat(turn),
            no_clear_threat=_no_clear_threat(turn),
        )
    if turn.move_uci is None:
        return
    if score.guess is not None and turn.is_critical is not None:
        state.critical = CriticalFeedback(
            one_critical=turn.is_critical,
            correct=score.guess.scored > 0,
            points=_points(score.guess),
        )
    # D-92: at a decoy the move is judged by the blunder check alone, as on any other turn.
    at_critical = facts_of(game, turn).scores_critical_move
    if turn.move_drop is not None and (game.check_blunder or at_critical):
        parts = [p for p in (score.critical_move, score.safe_move) if p is not None]
        state.move = MoveFeedback(
            is_blunder=score.is_blunder,
            tier=move_tier(turn.move_drop) if at_critical else None,
            points=_points(total(parts)) if parts else None,
        )


async def open_turn(
    session: AsyncSession,
    *,
    user_id: int,
    game_uuid: str,
    request: TurnRequest,
    now_utc: datetime.datetime,
) -> TurnState:
    """The bot has chosen its move: grade the position in front of the player, and answer when the
    grade is there."""
    game, turn, _ = await _enter_turn(
        session, user_id=user_id, game_uuid=game_uuid, moves=request.moves
    )
    if turn is None:
        return await _state(session, game, None, len(request.moves))
    if turn.graded_at is None:
        await session.commit()
        await sparring_live.wait(sparring_live.kick(turn.id, now_utc=now_utc), GRADE_WAIT_SECONDS)
        game, turn = await _reload(session, turn)
    return await _state(session, game, turn, len(request.moves))


def _check_arrow(board: chess.Board, arrow_uci: str) -> None:
    """The arrow must be a legal move of the bot once the player passes."""
    legal = {move.uci()[:_SQUARES] for move in null_move_board(board).legal_moves}
    if arrow_uci[:_SQUARES] not in legal:
        raise SparringInvalidError


def _take_answer(
    turn: SparringTurn, board: chess.Board, answer: AnswerWire, now_utc: datetime.datetime
) -> None:
    """The first answer counts; a repeated request changes nothing."""
    if not turn.asks_threat or turn.answer is not None:
        return
    if answer.arrow_uci is not None:
        _check_arrow(board, answer.arrow_uci)
    turn.answer = int(AnswerKind.NO_THREAT if answer.kind == "none" else AnswerKind.ARROW)
    turn.arrow_uci = answer.arrow_uci
    turn.answered_at = now_utc


async def answer_threat(
    session: AsyncSession,
    *,
    user_id: int,
    game_uuid: str,
    request: AnswerRequest,
    now_utc: datetime.datetime,
) -> TurnState:
    """The player's threat answer. With live feedback on, the verdict within the wait limit, or the
    question is unscored (D2). Without it nobody waits and a late grade still counts (D-27)."""
    deadline = asyncio.get_running_loop().time() + (
        (ANSWER_WAIT_LIMIT_MS - ANSWER_WAIT_NETWORK_MARGIN_MS) / 1000
    )
    game, turn, board = await _enter_turn(
        session, user_id=user_id, game_uuid=game_uuid, moves=request.moves
    )
    if turn is None or is_banked(game, turn.ply):
        return await _state(session, game, turn, len(request.moves))
    if turn.move_uci is None:
        _take_answer(turn, board, request.answer, now_utc)
    await session.commit()
    task = sparring_live.kick(turn.id, now_utc=now_utc)
    if game.live_feedback:
        await sparring_live.wait(task, deadline - asyncio.get_running_loop().time())
        game, turn = await _reload(session, turn, lock=True)
        still_open = turn.graded_at is None or (
            turn.verdict is not None and turn.answer is not None and turn.threat_result is None
        )
        if still_open:
            turn.answer_void = True
            settle(game, turn)
            await session.flush()
    return await _state(session, game, turn, len(request.moves))


def _extend_moves(game: SparringGame, played: list[str]) -> None:
    """Add the played move to the stored game.

    Bug fix (review): after an outage an old move is sent again next to the current turn. It used
    to cut the stored game back to that move, and the current turn was then graded on the wrong
    board. A move the game has already gone past only has to be the one in it.
    """
    stored = game.moves.split()
    if len(stored) < len(played):
        game.moves = " ".join(played)
    elif stored[: len(played)] != played:
        raise SparringConflictError("moves_differ")


def _take_move(
    game: SparringGame,
    turn: SparringTurn,
    board: chess.Board,
    request: MoveRequest,
    now_utc: datetime.datetime,
) -> None:
    """Store the confirmed move with what goes with it. The first one counts."""
    try:
        move = chess.Move.from_uci(request.move)
    except chess.InvalidMoveError:
        # "a1a1" has the shape of a move and is none: it was a 500.
        raise SparringInvalidError from None
    if move not in board.legal_moves:
        raise SparringInvalidError
    if turn.move_uci is not None:
        return
    _extend_moves(game, [*request.moves, request.move])
    if request.answer is not None and turn.answer is None:
        _take_answer(turn, board, request.answer, now_utc)
        # Live, the player has seen no verdict in time, so the question is unscored.
        turn.answer_void = game.live_feedback
    if request.gave_up and game.live_feedback:
        turn.answer_void = True
    if turn.critical_asked:
        turn.guessed_critical = request.guessed_critical
    turn.move_uci, turn.moved_at = request.move, now_utc
    turn.taken_back = " ".join(request.taken_back)
    turn.answer_ms, turn.guess_ms, turn.move_ms = (
        request.answer_ms,
        request.guess_ms,
        request.move_ms,
    )
    settle(game, turn)


async def play_move(
    session: AsyncSession,
    *,
    user_id: int,
    game_uuid: str,
    request: MoveRequest,
    now_utc: datetime.datetime,
) -> TurnState:
    """The confirmed move, graded while the bot thinks. With live feedback on, the answer comes with
    the grade."""
    game, turn, board = await _enter_turn(
        session, user_id=user_id, game_uuid=game_uuid, moves=request.moves
    )
    if turn is None or is_banked(game, turn.ply):
        return await _state(session, game, turn, len(request.moves))
    _take_move(game, turn, board, request, now_utc)
    await session.commit()
    task = sparring_live.kick(turn.id, now_utc=now_utc)
    if game.live_feedback:
        await sparring_live.wait(task, GRADE_WAIT_SECONDS)
    game, turn = await _reload(session, turn)
    return await _state(session, game, turn, len(request.moves))


# ---------------------------------------------------------------------------
# The end of a game (D7, D-17)
# ---------------------------------------------------------------------------


def _outcome(result: GameResult, user_is_white: bool) -> GameOutcomeWire:
    if result == "1/2-1/2":
        return "draw"
    return "win" if (result == "1-0") == user_is_white else "loss"


def resigned_too_early(outcome: GameOutcomeWire, termination: Termination, plies: int) -> bool:
    """D7: the player resigned before move 10."""
    return (
        termination == "resignation" and outcome == "loss" and plies // 2 + 1 < GOAL_MIN_RESIGN_MOVE
    )


async def finish_game(
    session: AsyncSession,
    *,
    user_id: int,
    game_uuid: str,
    game_id: int,
    result: GameResult,
    termination: Termination,
    user_color: Color,
    plies: int,
    now_utc: datetime.datetime,
) -> None:
    """Close the Sparring game of a bot game that was just stored, and credit its day. Does nothing
    for a regular bot game and for a game that is closed already. The caller commits.

    An abandoned game can still finish: it ended offline, and a new one was started before its
    store request came through.
    """
    if await repo.game_by_uuid(session, user_id=user_id, game_uuid=game_uuid) is None:
        return
    await threat_check_repository.lock_trainer(session, user_id=user_id)
    game = await repo.game_by_uuid(session, user_id=user_id, game_uuid=game_uuid, lock=True)
    if game is None or game.status == "finished":
        return
    outcome = _outcome(result, user_color == "white")
    game.status, game.outcome, game.finished_at = "finished", outcome, now_utc
    game.game_id = game_id
    game.counts_to_goal = not resigned_too_early(outcome, termination, plies)
    await session.flush()
    settings = await train_repository.get_or_create_settings(session, user_id=user_id)
    if await _complete_day(
        session, user_id=user_id, day=game.session_date, goal=settings.sparring_games_per_day
    ):
        await train_repository.apply_day_completion(
            session, user_id=user_id, day=game.session_date, now_utc=now_utc
        )


async def _complete_day(
    session: AsyncSession, *, user_id: int, day: datetime.date, goal: int
) -> bool:
    """Mark the day complete when its games reach the goal; True when this call did. A mode that was
    switched off during the game counts like a goal of one."""
    counted = await repo.counted_games(session, user_id=user_id, day=day)
    if len(counted) < max(1, goal) or any(game.completes_day for game in counted):
        return False
    counted[-1].completes_day = True
    await session.flush()
    return True


async def resize_for_settings(
    session: AsyncSession, *, user_id: int, new_size: int, today: datetime.date
) -> datetime.date | None:
    """A new daily goal (D7). Lowered to what is played already, it completes the day, which the
    caller credits; raised, a complete day stays complete. The caller holds the trainer lock."""
    if new_size == 0:
        return None
    done = await _complete_day(session, user_id=user_id, day=today, goal=new_size)
    return today if done else None


# ---------------------------------------------------------------------------
# After the game
# ---------------------------------------------------------------------------


def _check_summary(
    parts: Sequence[Part | None], right: Callable[[Part], bool] = lambda part: part.scored > 0
) -> CheckSummary:
    present = [part for part in parts if part is not None]
    return CheckSummary(
        count=len(present),
        right=sum(right(part) for part in present),
        points=_points(total(present)),
    )


def _blunder_summary(scores: Sequence[TurnScore]) -> CheckSummary:
    """D-90: the points do not say which moves were safe, both kinds can be 0 of 0."""
    judged = [score for score in scores if score.safe_move is not None]
    return CheckSummary(
        count=len(judged),
        right=sum(not score.is_blunder for score in judged),
        points=_points(total(score.safe_move for score in judged)),
    )


def _score_sheet(game: SparringGame, scores: Sequence[TurnScore]) -> SparringScoreSheet:
    """The one place that adds up a game by check, for the result dialog and the review (D-78)."""
    return SparringScoreSheet(
        points=_points(total(part for score in scores for part in score.parts)),
        threat=_check_summary([s.threat for s in scores]) if game.check_threat else None,
        critical_guess=_check_summary([s.guess for s in scores]) if game.check_critical else None,
        critical_move=_check_summary(
            [s.critical_move for s in scores], lambda part: part.scored == part.possible
        )
        if game.check_critical
        else None,
        safe_move=_blunder_summary(scores) if game.check_blunder else None,
    )


async def _finished_game(session: AsyncSession, *, user_id: int, game_uuid: str) -> SparringGame:
    game = await repo.game_by_uuid(session, user_id=user_id, game_uuid=game_uuid)
    if game is None:
        raise SparringNotFoundError
    if game.status == "open":
        # AC-5: without live feedback nothing shows before the end.
        raise SparringConflictError("not_finished")
    return game


async def summary(
    session: AsyncSession, *, user_id: int, game_uuid: str, now_utc: datetime.datetime
) -> SparringSummaryResponse:
    """The score of a game that is over, by check. Waits a little for the last grades."""
    game = await _finished_game(session, user_id=user_id, game_uuid=game_uuid)
    turns = await repo.turns_of(session, sparring_game_id=game.id)
    pending = [turn.id for turn in turns if is_pending(game, turn)]
    if pending:
        await session.commit()
        for turn_id in pending:
            sparring_live.kick(turn_id, now_utc=now_utc)
        await sparring_live.wait_for_turns(pending, SUMMARY_WAIT_SECONDS)
    if game.outcome == "win" and game.belt_checked_at is None:
        await sparring_belts.settle(session, user_id=user_id, now_utc=now_utc)
    # Bug fix (review): only the turns were read again. A grade that arrived during the wait can have banked
    # the points, and another request can have judged the belt: the result then showed points that were
    # never stored, or no belt.
    await session.refresh(game)
    turns = await repo.turns_of(session, sparring_game_id=game.id)
    scores = [score_of(game, turn) for turn in turns]
    return SparringSummaryResponse(
        **dict(_score_sheet(game, scores)),
        status=cast(GameStatusWire, game.status),
        outcome=cast(GameOutcomeWire | None, game.outcome),
        banked=cast(BankReason | None, game.bank_reason),
        pending=sum(is_pending(game, turn) for turn in turns),
        first_lost_ply=next(
            (turn.ply for turn, s in zip(turns, scores, strict=True) if s.scored < s.possible), None
        ),
        counts_points=game.counts_points,
        counts_score=game.counts_score,
        not_ranked=not_ranked_of(game),
        counts_to_goal=game.counts_to_goal,
        day=await _day(session, user_id=user_id, day=game.session_date),
        belt=await sparring_belts.belt_of_game(
            session, game=game, points=sparring_belts.points_of(game, turns)
        ),
    )


def _lost(part: Part | None) -> bool:
    return part is not None and part.scored < part.possible


def report_reasons(game: SparringGame, turn: SparringTurn) -> list[ReportReason]:
    """What the player can disagree with (Phase 292 D-06, D-16): the reasons of the parts that lost points.
    Empty for a turn with full points, one without points, and one whose grade is still on its way."""
    score = score_of(game, turn)
    if is_pending(game, turn) or score.scored >= score.possible:
        return []
    reasons: list[ReportReason] = []
    if _lost(score.threat):
        reasons.extend(_THREAT_REASONS)
    if _lost(score.guess):
        reasons.append("critical_guess_wrong")
    # D-17: a blunder after a wrong threat answer is 0 of 0, there was nothing left to take back.
    if score.is_blunder or _lost(score.critical_move):
        reasons.append("move_good_enough")
    return [*reasons, "other"]


def _report_wire(row: DisagreeReport | None) -> DisagreeReportWire | None:
    if row is None:
        return None
    return DisagreeReportWire(reason=cast(ReportReason, row.reason), comment=row.comment)


def _review_of_turn(
    game: SparringGame, turn: SparringTurn, report: DisagreeReport | None = None
) -> TurnReview:
    has_threats = turn.verdict == QuestionVerdict.THREAT or turn.unclear_reason is not None
    score = score_of(game, turn)
    review = TurnReview(
        ply=turn.ply,
        threats=turn.key_ucis.split() if has_threats else [],
        smaller=turn.smaller_ucis.split() if has_threats else [],
        # Only an answer that was scored: next to one that was not, nothing would explain the arrow.
        wrong_arrow=turn.arrow_uci
        if score.threat is not None and turn.threat_result in _WRONG_ARROW_RESULTS
        else None,
        points=Points(scored=score.scored, possible=score.possible),
        report_reasons=report_reasons(game, turn),
        report=_report_wire(report),
    )
    _add_feedback(review, game, turn)
    return review


async def review_of_game(
    session: AsyncSession, *, user_id: int, game_id: int
) -> SparringReviewResponse:
    """D9, D-70, D-78: the turns of a finished game, for its moves on the analysis board, and its
    score. A turn with neither threats nor points is left out."""
    game = await repo.finished_game_of(session, user_id=user_id, game_id=game_id)
    if game is None:
        return SparringReviewResponse(pending=0, turns=[], score=None)
    turns = await repo.turns_of(session, sparring_game_id=game.id)
    reports = await disagree_report_repository.reports_of_sparring_game(
        session, sparring_game_id=game.id
    )
    reviews = [_review_of_turn(game, turn, reports.get(turn.id)) for turn in turns]
    return SparringReviewResponse(
        pending=sum(is_pending(game, turn) for turn in turns),
        turns=[r for r in reviews if r.points.possible or r.threats or r.smaller],
        score=_score_sheet(game, [score_of(game, turn) for turn in turns]),
    )


async def report_turn(
    session: AsyncSession,
    *,
    user_id: int,
    game_id: int,
    ply: int,
    request: DisagreeReportRequest,
    now_utc: datetime.datetime,
) -> DisagreeReportWire:
    """Store the player's disagreement with the grade of one turn (Phase 292 D-06, D-16). A second report
    replaces the first. 409 `not_reportable` for a reason the review does not offer there."""
    game = await repo.finished_game_of(session, user_id=user_id, game_id=game_id)
    if game is None:
        raise SparringNotFoundError
    turns = await repo.turns_of(session, sparring_game_id=game.id)
    turn = next((turn for turn in turns if turn.ply == ply), None)
    if turn is None:
        raise SparringNotFoundError
    if request.reason not in report_reasons(game, turn):
        raise SparringConflictError("not_reportable")
    await disagree_report_repository.upsert_turn_report(
        session,
        user_id=user_id,
        sparring_turn_id=turn.id,
        reason=request.reason,
        comment=request.comment,
        rules_version=turn.threat_rules_version,
        now_utc=now_utc,
    )
    return DisagreeReportWire(reason=request.reason, comment=request.comment)
