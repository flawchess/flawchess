"""Seed helpers of the Threat Check tests (Phase 273). No test functions live here.

Windows are inserted directly from `SEED_PGN` (the Blunder Check seed game), so every key is
deterministic and no engine runs. The responder is white: questions sit on even plies. Every
caller deletes what it seeds in `finally` (`delete_threat_check_rows` and `delete_games`).
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import chess
import chess.pgn
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.game_position import GamePosition
from app.models.threat_check import (
    QuestionVerdict,
    ThreatCheckAnchorRejection,
    ThreatCheckSession,
    ThreatCheckWindow,
)
from app.repositories import threat_check_repository as repo
from app.repositories.threat_check_repository import NewQuestion, NewWindow
from app.services.threat_grader import null_move_board
from tests.blunder_check_seed import SEED_PGN

VerdictName = Literal["threat", "unclear", "none"]
_VERDICT: dict[VerdictName, QuestionVerdict] = {
    "threat": QuestionVerdict.THREAT,
    "unclear": QuestionVerdict.UNCLEAR,
    "none": QuestionVerdict.NONE,
}
_ES = 0.5


def seed_ucis() -> list[str]:
    game = chess.pgn.read_game(io.StringIO(SEED_PGN))
    assert game is not None
    return [move.uci() for move in game.mainline_moves()]


SEED_UCIS = seed_ucis()


def board_before(ply: int) -> chess.Board:
    board = chess.Board()
    for uci in SEED_UCIS[:ply]:
        board.push_uci(uci)
    return board


def null_moves(ply: int) -> list[str]:
    """The opponent's legal moves at the question before `ply` once the player passes, sorted."""
    return sorted(move.uci() for move in null_move_board(board_before(ply)).legal_moves)


@dataclass(frozen=True)
class SeedQuestion:
    verdict: VerdictName
    # Accepted first moves (indexes into `null_moves(ply)`); empty for "none".
    key_count: int = 1
    # D-70: smaller threats, the moves of `null_moves(ply)` right after the key.
    smaller_count: int = 0


def _smaller_line(move: str) -> dict[str, Any]:
    """A paying capture below the material tier (D-70): a graded line outside the key."""
    return {
        **_line(move),
        "material": 0,
        "win_depth": None,
        "kind": "quiet",
        "pays": 1,
        "smaller": True,
    }


def _line(move: str) -> dict[str, Any]:
    return {
        "move": move,
        "pv": [move],
        "es_after": 0.2,
        "gain": 0.3,
        "material": 3,
        "mate_ply": None,
        "win_depth": 3,
        "kind": "threat",
    }


def new_window(
    *,
    game_id: int,
    question_plies: Sequence[int],
    questions: Sequence[SeedQuestion],
    prepared_for: int | None,
    kind: Literal["anchored", "threat_free"] = "anchored",
    responder_elo: int | None = 1500,
) -> NewWindow:
    first_ply = question_plies[0] - 1
    seeded: list[NewQuestion] = []
    for idx, (ply, question) in enumerate(zip(question_plies, questions, strict=True), start=1):
        key = [] if question.verdict == "none" else null_moves(ply)[: question.key_count]
        smaller = null_moves(ply)[len(key) : len(key) + question.smaller_count]
        seeded.append(
            NewQuestion(
                idx=idx,
                ply=ply,
                es_before=_ES,
                verdict=int(_VERDICT[question.verdict]),
                key_ucis=" ".join(key),
                lines=[_line(move) for move in key] + [_smaller_line(move) for move in smaller],
            )
        )
    return NewWindow(
        kind=kind,
        prepared_for_user_id=prepared_for,
        game_id=game_id,
        responder_is_white=True,
        responder_elo=responder_elo,
        start_fen=board_before(first_ply).fen(),
        move_ucis=" ".join(SEED_UCIS[first_ply : question_plies[-1] + 1]),
        first_ply=first_ply,
        prior_uci=SEED_UCIS[first_ply - 1],
        anchor_ply=question_plies[-1] if kind == "anchored" else None,
        refutation_uci=SEED_UCIS[question_plies[-1] + 1] if kind == "anchored" else None,
        anchor_es_after=0.1 if kind == "anchored" else None,
        searches=len(question_plies),
        questions=tuple(seeded),
    )


async def insert_windows(test_engine, windows: Sequence[NewWindow]) -> list[int]:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        return [await repo.insert_window(session, window) for window in windows]


async def set_refutation_pv(test_engine, *, game_id: int, ply: int, pv: str) -> None:
    """Store the game's punishing line at `ply` (the position row after the blunder at ply - 1)."""
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(GamePosition)
            .where(GamePosition.game_id == game_id, GamePosition.ply == ply)
            .values(pv=pv)
        )


async def delete_threat_check_rows(
    test_engine, *, user_ids: Sequence[int], game_ids: Sequence[int]
) -> None:
    """Sessions of the users, windows prepared for them or cut from the games, rejections."""
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        if user_ids:
            await session.execute(
                delete(ThreatCheckSession).where(ThreatCheckSession.user_id.in_(user_ids))
            )
            await session.execute(
                delete(ThreatCheckWindow).where(
                    ThreatCheckWindow.prepared_for_user_id.in_(user_ids)
                )
            )
        if game_ids:
            await session.execute(
                delete(ThreatCheckWindow).where(ThreatCheckWindow.game_id.in_(game_ids))
            )
            await session.execute(
                delete(ThreatCheckAnchorRejection).where(
                    ThreatCheckAnchorRejection.game_id.in_(game_ids)
                )
            )
