"""The background grading of live Sparring turns (Phase 288, SEED-261204-eji D2).

One task per turn works off whatever the turn has open: the position's grade, an arrow outside the
graded lines, the played move. Requests write what the player did, `kick` the turn and wait for its
task as long as they like; the task goes on when they stop waiting. No database session is open during
a search, and every write locks the game's row and settles the turn's points again, so the order in which
answers and grades arrive does not matter.

The tasks live in this process (prod runs one). After a restart, the next request about the turn starts
the work again from the stored row.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import random
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal

import chess
import sentry_sdk

from app.core import database as db
from app.models.sparring import SparringGame, SparringTurn
from app.models.threat_check import AnswerKind, AnswerResult, QuestionVerdict
from app.repositories import sparring_repository as repo
from app.schemas.sparring import BankReason, HiddenThreatWire
from app.services import sparring_workers
from app.services.best_move_candidates import pinned_elo_for_mover
from app.services.sparring_grading import (
    PositionGrade,
    ThreatGrade,
    TurnGrade,
    grade_arrow,
    grade_move,
    grade_turn,
    live_search,
    top_from_json,
    top_json,
)
from app.services.sparring_rules import (
    CRITICAL_DECOY_SHARE,
    DECIDED_TURNS_TO_BANK,
    MAX_SCORED_TURNS,
    MIN_SCORED_TURNS_TO_BANK,
)
from app.services.sparring_scoring import TurnFacts, TurnScore, score_turn
from app.services.sparring_workers import BrokenProcessPool
from app.services.threat_check_asking import question_elo
from app.services.threat_check_grading import grade_answer
from app.services.threat_check_rules import THREAT_RULES_VERSION
from app.services.threat_grader import LineKind, Verdict

logger = logging.getLogger(__name__)

_SQUARES: Final = 4
# The reason that hides a threat the grader is sure of (D-63, D-66).
_HIDDEN_THREAT_REASON: Final = "maia_cut"
_VERDICTS: Final[dict[Verdict, QuestionVerdict]] = {
    "none": QuestionVerdict.NONE,
    "unclear": QuestionVerdict.UNCLEAR,
    "threat": QuestionVerdict.THREAT,
}

Work = Literal["position", "answer", "move"]


# ---------------------------------------------------------------------------
# Reading a turn
# ---------------------------------------------------------------------------


def board_at(moves: Sequence[str]) -> chess.Board:
    """The position after `moves`, with its history. Raises ValueError on an illegal move."""
    board = chess.Board()
    for uci in moves:
        board.push_uci(uci)
    return board


def position_of(turn: SparringTurn) -> PositionGrade | None:
    """The stored position grade; None while it is missing and when it failed."""
    if turn.es is None or not turn.top_moves:
        return None
    return PositionGrade(turn.es, turn.eval_cp, turn.eval_mate, top_from_json(turn.top_moves))


def hidden_threat(turn: SparringTurn) -> HiddenThreatWire | None:
    """D-63: what the player's answer was to a threat that is there but too hard to ask for. Left out
    are a capped search (`node_cap`), since whether there is a threat is what it leaves open, and
    since D-66 a key by the engine test alone (`engine_only`): no loss behind it is forced."""
    if turn.threat_result != AnswerResult.ACCEPTED_UNCLEAR:
        return None
    if turn.unclear_reason != _HIDDEN_THREAT_REASON:
        return None
    if turn.arrow_uci is None:
        return "missed"
    key = {uci[:_SQUARES] for uci in turn.key_ucis.split()}
    return "spotted" if turn.arrow_uci[:_SQUARES] in key else None


def facts_of(game: SparringGame, turn: SparringTurn) -> TurnFacts:
    return TurnFacts(
        check_blunder=game.check_blunder,
        check_threat=game.check_threat,
        verdict=None if turn.verdict is None else QuestionVerdict(turn.verdict),
        threat_result=None if turn.threat_result is None else AnswerResult(turn.threat_result),
        spotted_hidden_threat=hidden_threat(turn) == "spotted",
        answer_void=turn.answer_void,
        is_critical=turn.is_critical,
        guessed_critical=turn.guessed_critical,
        move_drop=turn.move_drop,
    )


def is_banked(game: SparringGame, ply: int) -> bool:
    return game.banked_at_ply is not None and ply >= game.banked_at_ply


def score_of(game: SparringGame, turn: SparringTurn) -> TurnScore:
    """The turn's points by part; nothing once the points are banked (D10)."""
    return TurnScore() if is_banked(game, turn.ply) else score_turn(facts_of(game, turn))


def is_pending(game: SparringGame, turn: SparringTurn) -> bool:
    """Whether a grade that can still change the turn's points is on its way."""
    if is_banked(game, turn.ply):
        return False
    facts = facts_of(game, turn)
    if turn.graded_at is None:
        return turn.answer is not None or turn.move_uci is not None
    unanswered = (
        turn.verdict is not None and turn.answer is not None and facts.threat_result is None
    )
    ungraded_move = turn.move_uci is not None and turn.move_drop is None
    return unanswered or (ungraded_move and position_of(turn) is not None)


def settle(game: SparringGame, turn: SparringTurn) -> None:
    """Write the turn's points. Called after every change of a turn, with the game's row locked."""
    score = score_of(game, turn)
    turn.points_scored, turn.points_possible = score.scored, score.possible
    if not score.possible:
        turn.scored_at = None
    elif turn.scored_at is None:
        # D-15: the time the player answered or moved, not the time the grade arrived. It never moves,
        # so a turn cannot count in two weeks.
        turn.scored_at = turn.moved_at or turn.answered_at


# ---------------------------------------------------------------------------
# Writing grades
# ---------------------------------------------------------------------------


def _bank_reason(turns: Sequence[SparringTurn], turn: SparringTurn) -> BankReason | None:
    """D10: whether the points are banked at this turn, seen from the graded turns before it."""
    before = [t for t in turns if t.ply < turn.ply and t.id != turn.id]
    graded = [position for t in (*before, turn) if (position := position_of(t)) is not None]
    row = graded[-DECIDED_TURNS_TO_BANK:]
    decided = len(row) == DECIDED_TURNS_TO_BANK and all(position.is_decided for position in row)
    scored = sum(t.scored_at is not None for t in before)
    # D-99: a game decided early goes on scoring until the minimum, and past it if it swings back.
    if decided and scored >= MIN_SCORED_TURNS_TO_BANK:
        return "decided"
    if scored >= MAX_SCORED_TURNS:
        return "limit"
    return None


def _bank(game: SparringGame, turns: Sequence[SparringTurn], turn: SparringTurn) -> None:
    """D10: bank the points if this turn's grade says so.

    Bug fix (review): the grade can arrive after those of later turns, whose points are then past
    the bank too. The boards add up what is stored, so every turn is settled again.
    """
    reason = _bank_reason(turns, turn)
    if reason is None:
        return
    game.banked_at_ply, game.bank_reason = turn.ply, reason
    for other in turns:
        settle(game, other)


def _is_recapture(board: chess.Board, best: chess.Move) -> bool:
    """Taking back on the square of the last capture: too obvious for the critical question (D4).

    Bug fix (D-93): any capture after a capture was left out. A capture elsewhere, when taking back would be
    the wrong move, is among the best positions for the question, and it was never asked there."""
    if not board.move_stack or not board.is_capture(best):
        return False
    if best.to_square != board.peek().to_square:
        return False
    last = board.pop()
    captured = board.is_capture(last)
    board.push(last)
    return captured


def _asks_critical(game: SparringGame, board: chess.Board, position: PositionGrade) -> bool:
    """D4: every critical position, and some of those with several good moves as decoys.

    Bug fix (owner's UAT, D-97): every position that was not critical could be a decoy, also one whose
    second move was an inaccuracy. "Several were good" was wrong there by the move tiers, and near the
    critical bar the truth changed from one search to the next."""
    if not game.check_critical or len(position.top) < 2:
        return False
    if _is_recapture(board, chess.Move.from_uci(position.top[0].uci)):
        return False
    if position.has_one_critical_move:
        return True
    return position.has_several_good_moves and random.random() < CRITICAL_DECOY_SHARE


def _store_threat(turn: SparringTurn, threat: ThreatGrade) -> None:
    turn.verdict = int(_VERDICTS[threat.verdict])
    turn.key_ucis = " ".join(threat.moves)
    turn.smaller_ucis = " ".join(threat.smaller)
    turn.graded_ucis = " ".join(threat.graded)
    turn.unclear_reason = threat.unclear_reason
    turn.threat_rules_version = THREAT_RULES_VERSION


async def _write_position(
    turn_id: int, grade: TurnGrade | None, *, graded_at: datetime.datetime, ms: int
) -> None:
    async with db.async_session_maker() as session:
        found = await repo.turn_with_game(session, turn_id=turn_id, lock=True)
        if found is None or found[1].graded_at is not None:
            return
        game, turn = found
        turn.graded_at, turn.grade_ms = graded_at, ms
        if grade is not None:
            position = grade.position
            turn.es, turn.eval_cp, turn.eval_mate = position.es, position.cp, position.mate
            turn.top_moves = top_json(position)
            turn.is_critical = position.has_one_critical_move
            if grade.threat is not None:
                _store_threat(turn, grade.threat)
            if game.banked_at_ply is None:
                _bank(game, await repo.turns_of(session, sparring_game_id=game.id), turn)
            if not is_banked(game, turn.ply):
                board = board_at(game.moves.split()[: turn.ply])
                turn.critical_asked = _asks_critical(game, board, position)
        settle(game, turn)
        await session.commit()


async def _write_result(turn_id: int, result: AnswerResult) -> None:
    async with db.async_session_maker() as session:
        found = await repo.turn_with_game(session, turn_id=turn_id, lock=True)
        if found is None:
            return
        game, turn = found
        turn.threat_result = int(result)
        settle(game, turn)
        await session.commit()


async def _write_move(turn_id: int, drop: float) -> None:
    async with db.async_session_maker() as session:
        found = await repo.turn_with_game(session, turn_id=turn_id, lock=True)
        if found is None:
            return
        game, turn = found
        turn.move_drop = drop
        settle(game, turn)
        await session.commit()


# ---------------------------------------------------------------------------
# The work of one turn
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Open:
    """A turn's next piece of work, read without a lock and used after its session is closed."""

    work: Work
    board: chess.Board
    turn: SparringTurn
    elo: float


def _next_work(turn: SparringTurn, failed: set[Work]) -> Work | None:
    if turn.graded_at is None:
        return "position"
    if turn.verdict is not None and turn.answer is not None and turn.threat_result is None:
        return "answer"
    if turn.move_uci is not None and turn.move_drop is None and turn.es is not None:
        return None if "move" in failed else "move"
    return None


def _maia_elo(player_rating: int | None) -> float:
    """The Elo Maia reads the threat question at, on the scale of the drill (`pinned_responder_elo`):
    the Lichess blitz equivalent.

    Bug fix (owner's UAT): the stored rating, Lichess rapid (D-53), went to Maia as it was. That is
    about 200 points too high for most players, so threats counted as fair to ask that the drill
    leaves out for the same player."""
    if player_rating is None:
        return question_elo(None)
    return pinned_elo_for_mover(
        raw_rating=player_rating,
        platform="lichess",
        time_control_bucket="rapid",
        is_correspondence=False,
    )


async def _open_work(turn_id: int, failed: set[Work]) -> _Open | None:
    async with db.async_session_maker() as session:
        found = await repo.turn_with_game(session, turn_id=turn_id)
    if found is None:
        return None
    game, turn = found
    work = _next_work(turn, failed)
    if work is None:
        return None
    board = board_at(game.moves.split()[: turn.ply])
    return _Open(work, board, turn, _maia_elo(game.player_rating))


async def _grade_position(open_: _Open) -> TurnGrade | None:
    """The turn's grade, in the helper processes; in a thread when they broke."""

    async def grade(executor: Any) -> TurnGrade | None:
        return await grade_turn(
            open_.board,
            live_search,
            with_threat=open_.turn.asks_threat,
            elo=open_.elo,
            executor=executor,
        )

    executor = await sparring_workers.ready_executor()
    try:
        return await grade(executor)
    except BrokenProcessPool as exc:
        sparring_workers.drop_broken(exc, executor)
        return await grade(None)


async def _grade_answer(open_: _Open) -> AnswerResult:
    """The threat answer by the stored key; an arrow outside the graded lines gets its own search
    first (Threat Check D-48). When that search fails, the key alone decides."""
    turn = open_.turn
    assert turn.verdict is not None and turn.answer is not None  # `_next_work`
    keys, smaller = turn.key_ucis.split(), turn.smaller_ucis.split()
    if turn.verdict == QuestionVerdict.UNCLEAR:
        # Bug fix (review): the biggest threat was too hard to ask for, and an arrow on the real
        # capture next to it was called a false alarm.
        keys += smaller

    def grade(arrow_line_kind: LineKind | None = None) -> AnswerResult:
        assert turn.verdict is not None and turn.answer is not None
        return grade_answer(
            verdict=QuestionVerdict(turn.verdict),
            key_ucis=keys,
            kind=AnswerKind(turn.answer),
            arrow_uci=turn.arrow_uci,
            late=False,
            arrow_line_kind=arrow_line_kind,
            smaller_ucis=smaller,
        ).result

    result = grade()
    position, arrow = position_of(turn), turn.arrow_uci
    if result not in (AnswerResult.WRONG_ARROW, AnswerResult.FALSE_ALARM):
        return result
    if position is None or arrow is None:
        return result
    if arrow[:_SQUARES] in {uci[:_SQUARES] for uci in turn.graded_ucis.split()}:
        return result
    line = await grade_arrow(open_.board, arrow, position, live_search)
    return result if line is None else grade(line.kind)


async def _work_once(turn_id: int, open_: _Open, failed: set[Work], at: datetime.datetime) -> None:
    if open_.work == "position":
        started = time.monotonic()
        grade = await _grade_position(open_)
        elapsed = time.monotonic() - started
        await _write_position(
            turn_id,
            grade,
            graded_at=at + datetime.timedelta(seconds=elapsed),
            ms=round(elapsed * 1000),
        )
        return
    if open_.work == "answer":
        await _write_result(turn_id, await _grade_answer(open_))
        return
    position = position_of(open_.turn)
    assert position is not None and open_.turn.move_uci is not None  # `_next_work`
    move = chess.Move.from_uci(open_.turn.move_uci)
    graded = await grade_move(open_.board, move, position, live_search)
    if graded is None:
        # A later request tries again (a new task); this one must not loop.
        failed.add("move")
        return
    await _write_move(turn_id, graded.drop)


@dataclass(slots=True)
class _Job:
    # The turn changed since the task last looked.
    again: bool = True
    failed: set[Work] = field(default_factory=set)
    task: asyncio.Task[None] | None = None


_jobs: dict[int, _Job] = {}


async def _run(turn_id: int, job: _Job, at: datetime.datetime) -> None:
    try:
        while True:
            job.again = False
            open_ = await _open_work(turn_id, job.failed)
            if open_ is not None:
                await _work_once(turn_id, open_, job.failed, at)
            elif not job.again:
                return
    except Exception as exc:
        # The turn stays ungraded, so unscored; the game does not notice.
        with sentry_sdk.isolation_scope():
            sentry_sdk.set_tag("source", "sparring")
            sentry_sdk.set_context("sparring", {"turn_id": turn_id})
            sentry_sdk.capture_exception(exc)
        logger.exception("sparring: grading a turn failed")
    finally:
        _jobs.pop(turn_id, None)


def kick(turn_id: int, *, now_utc: datetime.datetime) -> asyncio.Task[None]:
    """Make sure that somebody works on the turn, and return the task to wait for. Call it after the
    commit of what changed."""
    job = _jobs.get(turn_id)
    if job is None or job.task is None:
        job = _Job()
        job.task = asyncio.create_task(_run(turn_id, job, now_utc), name="sparring-turn")
        _jobs[turn_id] = job
    job.again = True
    return job.task


async def wait(task: asyncio.Task[None], seconds: float) -> bool:
    """Wait for the turn's open work, at most this long; the work goes on either way."""
    done, _ = await asyncio.wait({task}, timeout=max(0.0, seconds))
    return bool(done)


async def wait_for_turns(turn_ids: Sequence[int], seconds: float) -> None:
    """Wait for whatever of these turns is still being graded (the end of a game)."""
    tasks = {job.task for i in turn_ids if (job := _jobs.get(i)) is not None and job.task}
    if tasks:
        await asyncio.wait(tasks, timeout=seconds)


async def stop() -> None:
    """End every task and the helper processes (app shutdown)."""
    tasks = [job.task for job in _jobs.values() if job.task is not None]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    sparring_workers.stop_live_executor()
