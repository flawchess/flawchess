"""Helper processes for the live grader's pure-Python half (Phase 288, SEED-261204-eji D2).

The material search of the threat grader holds the interpreter lock for about a third of a second per
position, sometimes for two. In threads, eight live games at once shared one core: 27% of the
grades missed the 3 s limit and the event loop stood still for up to 0.5 s, which every other request
of the server feels. In two processes of their own all but a few make it (`PLAN.md`, package 3).

The pool starts with the first live game and ends with the app. When it cannot start or breaks (a
killed helper), the work falls back to a thread: slower, never wrong.
"""

from __future__ import annotations

import logging
import multiprocessing
import signal
from concurrent.futures import Executor, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Final

import sentry_sdk

logger = logging.getLogger(__name__)

LIVE_HELPER_PROCESSES: Final[int] = 2
# Imported once by the fork server, so that the helpers share its memory (the module pulls in half of
# the app). Without it each helper took 84 MB of its own; `PLAN.md` has the measured numbers.
_PRELOAD: Final[list[str]] = ["app.services.threat_search"]

_executor: ProcessPoolExecutor | None = None


def _ignore_interrupt() -> None:
    """Ctrl-C reaches the whole process group; the helpers end with the app, not before it."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def _noop() -> None:
    """Something to submit, so that the processes exist before the first grading."""


def live_executor() -> Executor | None:
    """The helper pool, started on the first call; None when it cannot start (use a thread)."""
    global _executor
    if _executor is None:
        try:
            # Not "fork": the app has threads (onnxruntime, asyncio) whose locks a fork copies.
            context = multiprocessing.get_context("forkserver")
            context.set_forkserver_preload(_PRELOAD)
            _executor = ProcessPoolExecutor(
                LIVE_HELPER_PROCESSES,
                mp_context=context,
                initializer=_ignore_interrupt,
            )
        except (OSError, ValueError) as exc:
            logger.warning("sparring: no helper processes, grading in threads", exc_info=exc)
            sentry_sdk.set_tag("source", "sparring")
            sentry_sdk.capture_exception(exc)
            return None
    return _executor


def warm_up() -> None:
    """Start the processes ahead of the first grading (a new game). Never raises."""
    executor = live_executor()
    if executor is None:
        return
    try:
        for _ in range(LIVE_HELPER_PROCESSES):
            executor.submit(_noop)
    except (OSError, RuntimeError) as exc:
        drop_broken(exc)


def drop_broken(exc: BaseException) -> None:
    """Forget a pool that broke; the next call starts a new one."""
    global _executor
    logger.warning("sparring: helper processes broke, starting new ones", exc_info=exc)
    sentry_sdk.set_tag("source", "sparring")
    sentry_sdk.capture_exception(exc)
    stop_live_executor()


def stop_live_executor() -> None:
    """End the helpers (app shutdown). Safe to call without a start."""
    global _executor
    executor, _executor = _executor, None
    if executor is not None:
        executor.shutdown(wait=False, cancel_futures=True)


__all__ = [
    "LIVE_HELPER_PROCESSES",
    "BrokenProcessPool",
    "drop_broken",
    "live_executor",
    "stop_live_executor",
    "warm_up",
]
