"""Live searches go ahead of the eval drain's queued ones (Threat Check froze for seconds)."""

from __future__ import annotations

import asyncio
from typing import Any

import chess
import pytest

from app.services import threat_overlay, threat_search
from app.services.engine import PvLine, _WorkerSlots
from tests.services.engine_fakes import ScriptedAnalysisProtocol, make_info, make_pool

# White to move; after the pass Black can play Nf6-e4.
_FEN = "rnbqkb1r/pppppppp/5n2/8/8/5N2/PPPPPPPP/RNBQKB1R w KQkq - 2 2"


async def _settle() -> None:
    """Let every started task run until it waits."""
    for _ in range(5):
        await asyncio.sleep(0)


async def test_a_live_search_goes_ahead_of_queued_background_searches() -> None:
    protocol = ScriptedAnalysisProtocol([make_info(10, cp=10, pv="e2e4", multipv=1)])
    pool = make_pool(protocol)
    worker = await pool._available.get()  # a search is running on the only worker

    drained = [chess.Board() for _ in range(3)]
    drain = [asyncio.create_task(pool.evaluate_nodes(board)) for board in drained]
    await _settle()
    live = chess.Board(_FEN)
    arrow = asyncio.create_task(
        pool.analyse_multipv_lines(live, nodes=1, multipv=1, timeout_s=1.0, interactive=True)
    )
    await _settle()
    pool._available.put_nowait(worker)
    await asyncio.gather(arrow, *drain)

    assert [id(board) for board in protocol.boards] == [id(b) for b in (live, *drained)]
    assert pool._available.qsize() == 1


async def test_a_cancelled_waiter_does_not_lose_the_worker() -> None:
    slots = _WorkerSlots()
    waiting = asyncio.create_task(slots.get())
    handed = asyncio.create_task(slots.get(interactive=True))
    await _settle()
    # One is cancelled while it waits, the other after the worker was handed to it.
    waiting.cancel()
    slots.put_nowait(0)
    handed.cancel()
    results = await asyncio.gather(waiting, handed, return_exceptions=True)

    assert all(isinstance(result, asyncio.CancelledError) for result in results)
    assert slots.qsize() == 1


async def test_the_drawn_arrow_and_the_overlay_search_as_live_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[bool] = []

    async def engine_call(board: chess.Board, **kwargs: Any) -> list[PvLine]:
        seen.append(kwargs.get("interactive", False))
        return []

    monkeypatch.setattr(threat_search.engine, "analyse_multipv_lines", engine_call)
    board = chess.Board(_FEN)
    await threat_search.search_arrow_line(board, 0.5, "f6e4")
    assert seen == [True]

    threat_overlay.clear_cache()
    await threat_overlay.position_threats(board)
    assert len(seen) > 1 and all(seen)

    # Session preparation is background work.
    seen.clear()
    await threat_search.shared_pool_search(board, 1)
    assert seen == [False]
