"""The helper processes of the live grader (Phase 288): what happens around a pool that broke, and that
starting one never holds the event loop. No process is started here."""

from __future__ import annotations

import threading
from concurrent.futures.process import BrokenProcessPool, ProcessPoolExecutor
from typing import Any

import pytest

from app.services import sparring_workers


class _Pool:
    def __init__(self) -> None:
        self.is_open = True

    def shutdown(self, **_: Any) -> None:
        self.is_open = False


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
    started_in: list[threading.Thread] = []

    class _Starting(ProcessPoolExecutor):
        def submit(self, *_: Any, **__: Any) -> Any:
            started_in.append(threading.current_thread())

    pool = _Starting(1)
    monkeypatch.setattr(sparring_workers, "live_executor", lambda: pool)
    await sparring_workers.warm_up()
    assert len(started_in) == sparring_workers.LIVE_HELPER_PROCESSES
    assert threading.main_thread() not in started_in
