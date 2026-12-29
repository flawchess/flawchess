"""The helper processes of the live grader (Phase 288): what happens around a pool that broke, and that
starting one never holds the event loop. No process is started here."""

from __future__ import annotations

import threading
from concurrent.futures.process import BrokenProcessPool
from types import SimpleNamespace
from typing import Any

import chess
import pytest

from app.services import sparring_live, sparring_workers


class _Pool:
    def __init__(self) -> None:
        self.is_open = True

    def shutdown(self, **_: Any) -> None:
        self.is_open = False


class _StartingPool(_Pool):
    """Notes in which thread each job arrives: a real pool starts its processes there."""

    def __init__(self) -> None:
        super().__init__()
        self.started_in: list[threading.Thread] = []

    def submit(self, *_: Any, **__: Any) -> None:
        self.started_in.append(threading.current_thread())


def _pools(monkeypatch: pytest.MonkeyPatch, *pools: _Pool) -> None:
    waiting = list(pools)
    monkeypatch.setattr(sparring_workers, "_executor", None)
    monkeypatch.setattr(sparring_workers, "_new_executor", lambda: waiting.pop(0))


# conftest replaces `live_executor` for every other test.
_live_executor = sparring_workers.live_executor


def test_a_late_report_of_a_broken_pool_leaves_the_new_one_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review: two games held the broken pool. The first replaced it, the second then shut the
    replacement down under everybody else."""
    broken, healthy = _Pool(), _Pool()
    _pools(monkeypatch, broken, healthy)
    held_by_both: Any = _live_executor()
    assert held_by_both is broken
    sparring_workers.drop_broken(BrokenProcessPool(), held_by_both)
    assert _live_executor() is healthy
    sparring_workers.drop_broken(BrokenProcessPool(), held_by_both)
    assert _live_executor() is healthy
    assert (broken.is_open, healthy.is_open) == (False, True)


@pytest.mark.asyncio
async def test_a_new_game_starts_the_helpers_off_the_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review: the first game after a restart stopped every other request for 0.6 s."""
    pool = _StartingPool()
    _pools(monkeypatch, pool)
    monkeypatch.setattr(sparring_workers, "live_executor", _live_executor)
    await sparring_workers.warm_up()
    assert len(pool.started_in) == sparring_workers.LIVE_HELPER_PROCESSES
    assert threading.main_thread() not in pool.started_in


@pytest.mark.asyncio
async def test_a_grading_after_a_restart_starts_them_off_the_event_loop_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A server restarted in the middle of a game: no new game has started the helpers, and the
    first job of a pool starts them where it is submitted."""
    pool = _StartingPool()
    _pools(monkeypatch, pool)
    monkeypatch.setattr(sparring_workers, "live_executor", _live_executor)

    async def grade_turn(*_: Any, executor: Any, **__: Any) -> None:
        assert executor is pool
        executor.submit(sparring_workers._noop)

    monkeypatch.setattr(sparring_live, "grade_turn", grade_turn)
    turn = SimpleNamespace(asks_threat=True)
    open_: Any = SimpleNamespace(board=chess.Board(), turn=turn, elo=1500)
    for _ in range(2):
        await sparring_live._grade_position(open_)
    starts = sparring_workers.LIVE_HELPER_PROCESSES
    assert len(pool.started_in) == starts + 2
    assert threading.main_thread() not in pool.started_in[:starts]
