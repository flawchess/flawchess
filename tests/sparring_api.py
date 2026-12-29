"""Shared helpers of the Sparring tests (Phase 288): a legal game, stubbed grades, the HTTP calls.

No engine runs. `Graders` replaces the searches of `sparring_live`: a test says what the position at a
ply looks like, and can hold a grade back to play the slow server.
"""

from __future__ import annotations

import asyncio
import datetime
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import chess
import chess.pgn
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.main import app
from app.models.sparring import SparringGame, SparringTurn
from app.services.sparring_grading import (
    MoveGrade,
    PositionGrade,
    ThreatGrade,
    TopMove,
    TurnGrade,
    UnclearReason,
)
from app.services.threat_grader import GradedLine, Verdict

BASE = "/api/sparring"

# A Ruy Lopez: White (the player in most tests) is to move after 16, 18, ... plies.
GAME = (
    "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 d7d6 c2c3 e8g8 "
    "h2h3 c6a5 b3c2 c7c5 d2d4 d8c7 b1d2 a5c6 d4d5 c6d8 d2f1 f6e8 g2g4 g7g6 f1g3 f7f6"
).split()
# Black's threat arrows after 16 plies that the tests use: legal once White passes.
KEY, SMALLER, ELSEWHERE, UNGRADED = "f6e4", "c6a5", "c8b7", "a6a5"


def grade(
    *,
    cp: int = 30,
    mate: int | None = None,
    es: float = 0.5,
    verdict: Verdict = "threat",
    unclear_reason: UnclearReason | None = None,
    critical: bool = False,
    threat: bool = True,
    smaller: bool | None = None,
) -> TurnGrade:
    """A turn's grade. The two best moves are never one of the game's own. `smaller`: a smaller threat
    beside the key, by default next to a clear one only."""
    gap = 0.2 if critical else 0.02
    position = PositionGrade(
        es=es,
        cp=None if mate is not None else cp,
        mate=mate,
        top=(TopMove("a2a4", es), TopMove("b2b4", es - gap)),
    )
    if not threat:
        return TurnGrade(position, None)
    has_key = verdict != "none"
    return TurnGrade(
        position,
        ThreatGrade(
            verdict=verdict,
            moves=(KEY,) if has_key else (),
            smaller=(SMALLER,) if (verdict == "threat" if smaller is None else smaller) else (),
            graded=(KEY, SMALLER, ELSEWHERE),
            unclear_reason=unclear_reason,
        ),
    )


@dataclass
class Graders:
    """The stubs in place of the three searches."""

    # The grade by ply; `default` for the others. None: the engine failed.
    by_ply: dict[int, TurnGrade | None] = field(default_factory=dict)
    default: TurnGrade | None = field(default_factory=grade)
    # What a move costs, by UCI.
    drops: dict[str, float] = field(default_factory=dict)
    arrow_line: GradedLine | None = None
    # Cleared: position grades wait until it is set.
    open: asyncio.Event = field(default_factory=asyncio.Event)
    # Plies whose grade alone waits, until `released`.
    hold: set[int] = field(default_factory=set)
    released: asyncio.Event = field(default_factory=asyncio.Event)
    # Plies the position grader was asked for, whether with a threat question.
    asked: list[tuple[int, bool]] = field(default_factory=list)
    arrows: list[str] = field(default_factory=list)
    # The Elo Maia was to read each of those positions at.
    elos: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.open.set()

    async def grade_turn(
        self, board: chess.Board, search: Any, *, with_threat: bool, elo: float, executor: Any
    ) -> TurnGrade | None:
        ply = board.ply()
        self.asked.append((ply, with_threat))
        self.elos.append(elo)
        await self.open.wait()
        if ply in self.hold:
            await self.released.wait()
        found = self.by_ply.get(ply, self.default)
        if found is None or with_threat:
            return found
        return TurnGrade(found.position, None)

    async def grade_move(
        self, board: chess.Board, move: chess.Move, position: PositionGrade, search: Any
    ) -> MoveGrade | None:
        drop = self.drops.get(move.uci(), 0.0)
        return MoveGrade(es_after=position.es - drop, drop=drop)

    async def grade_arrow(
        self, board: chess.Board, arrow_uci: str, position: PositionGrade, search: Any
    ) -> GradedLine | None:
        self.arrows.append(arrow_uci)
        return self.arrow_line


@dataclass
class Player:
    """One account playing Sparring over HTTP."""

    test_engine: Any
    user_id: int
    token: str

    async def call(self, method: str, path: str, json: Any = None) -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.request(
                method, path, json=json, headers={"Authorization": f"Bearer {self.token}"}
            )

    async def start(self, **values: Any) -> httpx.Response:
        body = {
            "game_uuid": str(uuid.uuid4()),
            "user_color": "white",
            "persona_id": "wall-1400",
            "bot_rating": 1400,
            "tc_preset": "600+0",
            **values,
        }
        return await self.call("POST", f"{BASE}/games", body)

    async def new_game(self, **values: Any) -> str:
        response = await self.start(**values)
        assert response.status_code == 200, response.text
        return response.json()["game_uuid"]

    async def _state(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        response = await self.call("POST", path, body)
        assert response.status_code == 200, response.text
        return response.json()

    async def turn(self, game: str, plies: int) -> dict[str, Any]:
        return await self._state(f"{BASE}/games/{game}/turn", {"moves": GAME[:plies]})

    async def answer(self, game: str, plies: int, arrow: str | None = None) -> dict[str, Any]:
        return await self._state(
            f"{BASE}/games/{game}/answer", {"moves": GAME[:plies], "answer": answer_body(arrow)}
        )

    async def move(self, game: str, plies: int, **values: Any) -> dict[str, Any]:
        body = {"moves": GAME[:plies], "move": GAME[plies], **values}
        return await self._state(f"{BASE}/games/{game}/move", body)

    async def play_turn(
        self, game: str, plies: int, arrow: str | None = KEY, **values: Any
    ) -> dict[str, Any]:
        """A whole turn: graded, answered, moved."""
        state = await self.turn(game, plies)
        if state["ask_critical"]:
            values.setdefault("guessed_critical", True)
        if state["asks_threat"] and not state["banked"]:
            await self.answer(game, plies, arrow)
        return await self.move(game, plies, **values)

    async def finish(
        self, game: str, *, plies: int = 24, result: str = "1-0", how: str = "resignation"
    ) -> int:
        """Store the finished game the way the client does; returns the Library game's id."""
        response = await self.call(
            "POST",
            "/api/bots/games",
            {
                "game_uuid": game,
                "pgn": pgn_of(GAME[:plies], result=result, how=how),
                "user_color": "white",
                "bot_elo": 1500,
                "play_style_blend": 0.5,
                "tc_preset": "600+0",
                "persona_id": "wall-1400",
                "persona_name": "Bruno the Bear",
                "bot_rating": 1400,
            },
        )
        assert response.status_code == 200, response.text
        return response.json()["game_id"]

    async def summary(self, game: str) -> dict[str, Any]:
        response = await self.call("GET", f"{BASE}/games/{game}/summary")
        assert response.status_code == 200, response.text
        return response.json()

    async def row(self, game: str) -> SparringGame:
        maker = async_sessionmaker(self.test_engine, expire_on_commit=False)
        async with maker() as session:
            stmt = select(SparringGame).where(SparringGame.game_uuid == game)
            return (await session.execute(stmt)).scalar_one()

    async def turns(self, game: str) -> list[SparringTurn]:
        maker = async_sessionmaker(self.test_engine, expire_on_commit=False)
        async with maker() as session:
            stmt = (
                select(SparringTurn)
                .join(SparringGame, SparringGame.id == SparringTurn.sparring_game_id)
                .where(SparringGame.game_uuid == game)
                .order_by(SparringTurn.ply)
            )
            return list((await session.execute(stmt)).scalars().all())


def answer_body(arrow: str | None) -> dict[str, Any]:
    return {"kind": "none"} if arrow is None else {"kind": "arrow", "arrow_uci": arrow}


def pgn_of(moves: Sequence[str], *, result: str, how: str) -> str:
    game = chess.pgn.Game()
    game.headers["Event"] = "FlawChess Bot Game"
    game.headers["Result"] = result
    game.headers["Termination"] = how
    node: chess.pgn.GameNode = game
    clock = 600.0
    for i, uci in enumerate(moves):
        node = node.add_variation(chess.Move.from_uci(uci))
        node.set_clock(clock - i)
    return str(game)


def utc(day: int, hour: int = 12, *, month: int = 12) -> datetime.datetime:
    return datetime.datetime(2026, month, day, hour, 0, tzinfo=datetime.UTC)
