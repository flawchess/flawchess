"""Shared helpers of the Threat Check API tests (Phase 273, extended in Phase 282).

Classes and plain functions only; the fixtures built on them (`clock`, `scheduled`, `ctx`) live in
`tests/routers/conftest.py`. Windows are seeded from the Blunder Check seed game
(`tests/threat_check_seed.py`), so no engine runs.
"""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import chess
import httpx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.main import app
from app.models.threat_check import ThreatCheckSession
from app.models.train_settings import TrainSettings
from app.repositories import threat_check_repository as repo
from app.repositories import train_repository
from app.services.threat_check_rules import MOVE_ANIMATION_MS
from app.services.threat_grader import ThreatVerdict
from app.services.threat_search import GradedQuestion
from tests.blunder_check_seed import (
    SeedBlunder,
    flat_evals,
    register_user,
    seed_judged_game,
    with_user_blunder,
)
from tests.threat_check_seed import SeedQuestion, insert_windows, new_window
from tests.threat_check_stubs import paying_line

T0 = datetime.datetime(2026, 12, 4, 12, 0, tzinfo=datetime.timezone.utc)
BASE = "/api/threat-check/sessions"
SEED_ROWS = 61
BLUNDER_DROP_CP = 600
# Keys that would leak the answer key before an answer (AC-9).
KEY_FIELDS = {"verdict", "key_ucis", "lines", "accepted", "moves", "arrow_line"}


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def advance(self, seconds: float) -> None:
        self.now += datetime.timedelta(seconds=seconds)


@dataclass
class Scheduled:
    preparations: list[int] = field(default_factory=list)
    top_ups: list[int] = field(default_factory=list)
    refills: list[int] = field(default_factory=list)


@dataclass
class Ctx:
    test_engine: Any
    user_ids: list[int] = field(default_factory=list)
    game_ids: list[int] = field(default_factory=list)

    async def user(
        self, prefix: str, *, beta: bool = True, guest: bool = False, admin: bool = False
    ) -> tuple[int, str]:
        user_id, token = await register_user(
            prefix, beta=beta, guest=guest, admin=admin, test_engine=self.test_engine
        )
        self.user_ids.append(user_id)
        return user_id, token

    async def game(
        self, owner_id: int, *, blunder_ply: int | None = None, rating: int = 1500
    ) -> int:
        evals = flat_evals(SEED_ROWS, 0)
        blunders: list[SeedBlunder] = []
        if blunder_ply is not None:
            evals = with_user_blunder(evals, blunder_ply, BLUNDER_DROP_CP)
            blunders = [SeedBlunder(ply=blunder_ply)]
        game_id = await seed_judged_game(
            self.test_engine,
            user_id=owner_id,
            evals_cp=evals,
            blunders=blunders,
            white_rating=rating,
            black_rating=rating,
        )
        self.game_ids.append(game_id)
        return game_id


def api_client(token: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


async def open_session(
    ctx: Ctx,
    user_id: int,
    specs: Sequence[tuple[Sequence[int], Sequence[SeedQuestion]]],
    *,
    is_own: bool = True,
    blunder_ply: int | None = None,
    open_days: int = 1,
) -> int:
    """One window per spec (question plies, questions) in an open session, served as own or as a
    foreign window; returns the session id. `blunder_ply` gives the game a flaw row there.
    `open_days`: days until the next scheduled day (more than 1 on a sparse schedule)."""
    game_id = await ctx.game(user_id, blunder_ply=blunder_ply)
    window_ids = await insert_windows(
        ctx.test_engine,
        [
            new_window(game_id=game_id, question_plies=plies, questions=qs, prepared_for=user_id)
            for plies, qs in specs
        ],
    )
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        available = [w for w in await repo.own_prepared_windows(session, user_id=user_id)]
        by_id = {w.window_id: w for w in available}
        header = await repo.insert_session(
            session,
            user_id=user_id,
            status="open",
            windows=[(by_id[wid], is_own) for wid in window_ids],
            now_utc=T0,
            session_date=T0.date(),
            expires_on=T0.date() + datetime.timedelta(days=open_days),
        )
        return header.id


async def begin(client: httpx.AsyncClient, session_id: int, position: int = 0) -> dict[str, Any]:
    start = await client.post(f"{BASE}/{session_id}/windows/{position}/start")
    assert start.status_code == 200, start.text
    begin = await client.post(f"{BASE}/{session_id}/windows/{position}/begin")
    assert begin.status_code == 200, begin.text
    return begin.json()


async def answer(
    client: httpx.AsyncClient,
    session_id: int,
    idx: int,
    kind: str,
    arrow: str | None = None,
    position: int = 0,
) -> httpx.Response:
    return await client.post(
        f"{BASE}/{session_id}/windows/{position}/answers",
        json={"question_idx": idx, "kind": kind, "arrow_uci": arrow, "client_elapsed_ms": 1500},
    )


async def better_move(
    client: httpx.AsyncClient,
    session_id: int,
    played_uci: str,
    *,
    tier: str = "wrong",
    position: int = 0,
) -> httpx.Response:
    """Submit the better move (D-33) with the tier the browser engine would send."""
    return await client.post(
        f"{BASE}/{session_id}/windows/{position}/better-move",
        json={"played_uci": played_uci, "client_tier": tier},
    )


async def waste_better_move(client: httpx.AsyncClient, session_id: int, position: int = 0) -> None:
    """Play the better-move step with a move that scores nothing, so the window is over and its
    points are those of its questions. Fails when no step is due."""
    start = await client.post(f"{BASE}/{session_id}/windows/{position}/start")
    assert start.status_code == 200, start.text
    task = start.json()["better_move"]
    assert task is not None, "no better move due"
    legal = sorted(move.uci() for move in chess.Board(task["fen"]).legal_moves)
    played = next(uci for uci in legal if uci != task["key_uci"])
    sent = await better_move(client, session_id, played, position=position)
    assert sent.status_code == 200, sent.text
    assert sent.json()["points_awarded"] == 0


def keys(payload: Any) -> set[str]:
    """Every key anywhere in a JSON payload."""
    if isinstance(payload, dict):
        return set(payload) | {k for v in payload.values() for k in keys(v)}
    if isinstance(payload, list):
        return {k for item in payload for k in keys(item)}
    return set()


def anim(moves: int) -> float:
    return moves * MOVE_ANIMATION_MS / 1000


Q_THREAT = SeedQuestion("threat")
Q_NONE = SeedQuestion("none")
Q_UNCLEAR = SeedQuestion("unclear")


class StubGrader:
    """Threat at the anchor plies with the stored refutation as key, none elsewhere."""

    def __init__(self, threats: dict[int, str]) -> None:
        self.threats = threats
        self.searches = 0
        self.failed_searches = 0

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
        self.searches += 1
        ply = len(board.move_stack)
        key = self.threats.get(ply)
        # Phase 285: the key line shows a paying capture, so the key is not engine-only.
        verdict = ThreatVerdict(
            verdict="threat" if key else "none",
            moves=(key,) if key else (),
            lines=(paying_line(key),) if key else (),
        )
        return GradedQuestion(es_before=0.5 if es_before is None else es_before, verdict=verdict)


async def count(test_engine, model: Any, *conditions: Any) -> int:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        stmt = select(func.count()).select_from(model).where(*conditions)
        return int((await session.execute(stmt)).scalar_one())


async def no_refill(**_: Any) -> None:
    return None


async def pool_windows(ctx: Ctx, owner_id: int, count: int, *, elo: int = 1500) -> list[int]:
    game_id = await ctx.game(owner_id, rating=elo)
    return await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=game_id,
                question_plies=[20 + 2 * i],
                questions=[Q_THREAT],
                prepared_for=None,
                responder_elo=elo,
            )
            for i in range(count)
        ],
    )


# ---------------------------------------------------------------------------
# Phase 282: Threat Check as a Train mode (size, session day, streak)
# ---------------------------------------------------------------------------


async def set_train_settings(test_engine, user_id: int, **values: Any) -> None:
    """The trainer's settings row (created with the defaults when absent) with these columns."""
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await train_repository.get_or_create_settings(session, user_id=user_id)
        if values:
            await session.execute(
                update(TrainSettings).where(TrainSettings.user_id == user_id).values(**values)
            )


async def read_train_settings(test_engine, user_id: int) -> TrainSettings:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        return (
            await session.execute(select(TrainSettings).where(TrainSettings.user_id == user_id))
        ).scalar_one()


async def stock_windows(ctx: Ctx, user_id: int, count: int, *, first_ply: int = 20) -> list[int]:
    """`count` own one-question windows (no threat) on one game, prepared and not yet served."""
    game_id = await ctx.game(user_id)
    return await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=game_id,
                question_plies=[first_ply + 2 * i],
                questions=[Q_NONE],
                prepared_for=user_id,
            )
            for i in range(count)
        ],
    )


async def session_slots(ctx: Ctx, session_id: int) -> list[tuple[int, int]]:
    """(position, window id) of the session's slots, in order."""
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        rows = await repo.session_windows(session, session_id=session_id)
        return [(row.position, row.window_id) for row in rows]


async def session_header(ctx: Ctx, session_id: int) -> ThreatCheckSession:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        return (
            await session.execute(
                select(ThreatCheckSession).where(ThreatCheckSession.id == session_id)
            )
        ).scalar_one()


async def play_window(client: httpx.AsyncClient, session_id: int, position: int) -> None:
    """Play a one-question no-threat window to its end with the right answer and a better move
    that scores nothing: one point."""
    begun = await begin(client, session_id, position)
    played = await answer(
        client, session_id, begun["prompt"]["question_idx"], "no_threat", position=position
    )
    assert played.status_code == 200, played.text
    await waste_better_move(client, session_id, position)
