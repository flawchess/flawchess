"""Stockfish engine wrapper.

Single source of UCI option configuration. The module-level API is backed by
an internal `EnginePool` of size `STOCKFISH_POOL_SIZE` (env var, default 1).
Sign convention is white-perspective and matches app/services/zobrist.py:183-197
byte-for-byte.

On Linux, every Stockfish subprocess is spawned under SCHED_IDLE (see
`_sched_idle_preexec`), so the kernel preempts it instantly whenever any other
runnable task wants CPU. This makes pool sizes equal to the host's vCPU count
safe without starving Uvicorn or Postgres. macOS / Windows fall back to default
scheduling (the relevant `os.sched_setscheduler` API is Linux-only).

Two APIs:
    Module-level (live FastAPI traffic, prod imports):
        start_engine()              -- call from FastAPI lifespan startup.
        stop_engine()               -- call from lifespan shutdown.
        evaluate(board)             -- async; returns (eval_cp, eval_mate); depth-15.
        evaluate_nodes(board)       -- async; returns (eval_cp, eval_mate); 1M nodes.
        evaluate_nodes_with_pv(board) -- async; returns (eval_cp, eval_mate, best_move, pv_string);
                                        zero extra search cost.
        evaluate_nodes_multipv2(board) -- async; returns 7-tuple
                                         (eval_cp, eval_mate, best_move, pv_string,
                                          second_cp, second_mate, second_uci);
                                         multipv=2 at the same 1M-node budget.

        With STOCKFISH_POOL_SIZE=1 (the dev/CI default) this behaves exactly
        like the original singleton. Set STOCKFISH_POOL_SIZE=2+ on prod to get
        N independent UCI processes. Callers gain parallelism only when they
        fan out evaluate() via asyncio.gather — a single sequential awaiter
        sees no speedup regardless of pool size.

    EnginePool (batch jobs that benefit from parallelism, e.g. backfill):
        pool = EnginePool(size=N)
        await pool.start(); ...; await pool.evaluate(board); ...; await pool.stop()

        Use directly when you need a different size than the module-level
        pool (e.g. scripts/remote_eval_worker.py or scripts/opening_cache_repair.py,
        which size their own pool).

On engine crash, evaluate() restarts the affected worker and returns
(None, None). On a plain timeout it returns (None, None) WITHOUT restarting
(see `_acquire_and_analyse`). The caller decides whether to log to Sentry.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
import time
from collections import deque
from collections.abc import Sequence
from typing import Any, NamedTuple

import chess
import sentry_sdk
import chess.engine

from app.services.zobrist import EVAL_CP_MAX_ABS, EVAL_MATE_MAX_ABS

logger = logging.getLogger(__name__)

# STOCKFISH_PATH env var wins when set (prod Docker sets it, CI sets it).
# When unset we probe well-known locations so local dev needs no env var: the
# prod Docker path, then bin/install_stockfish.sh's dev install location, then
# anything named `stockfish` on PATH (e.g. Homebrew / apt). Falls back to the
# Docker path so a missing-binary error still points somewhere sane.
_DOCKER_STOCKFISH_PATH: str = "/usr/local/bin/stockfish"
_DEV_STOCKFISH_PATH: str = os.path.expanduser("~/.local/stockfish/sf")


def _resolve_stockfish_path() -> str:
    env_path = os.environ.get("STOCKFISH_PATH")
    if env_path:
        return env_path
    for candidate in (_DOCKER_STOCKFISH_PATH, _DEV_STOCKFISH_PATH):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    on_path = shutil.which("stockfish")
    if on_path:
        return on_path
    return _DOCKER_STOCKFISH_PATH


_STOCKFISH_PATH: str = _resolve_stockfish_path()
# UCI options live ONLY in this module.
# Bug fix (2026-05-16, FLAWCHESS-56 / FLAWCHESS-3Q): reduced 64 -> 32. With
# the hotfix-era STOCKFISH_POOL_SIZE=4 the pool reserved 4 * 64 = 256MB of
# hash tables alone, a material contributor to the import-time Postgres
# OOM-kill. At depth 15 over import-time evals the smaller hash has negligible
# quality impact (per-position search, not long analysis). Prod has since been
# raised to STOCKFISH_POOL_SIZE=6 stably for several weeks (see pool comment).
_HASH_MB: int = 32
_THREADS: int = 1
# SPEC constraint: depth 15 fixed, no per-call tuning
_DEPTH: int = 15
# Defensive per-eval timeout
_TIMEOUT_S: float = 2.0
# Node-budget constants for full-game analysis drain.
# _NODES_TIMEOUT_S is distinct from _TIMEOUT_S: depth-15 mean ~0.09s; 1M-node
# mean ~0.98s (prod spike 002 p90 = 1.277s). _TIMEOUT_S = 2.0 would time out ~50%
# of node-budget calls on prod. 5.0s = ~4x prod p90 (spike 002).
_NODES_BUDGET: int = 1_000_000  # Lichess fishnet parity
_NODES_TIMEOUT_S: float = 5.0  # 4x prod p90 (1.277s, spike 002)
# PV cap for flaw refutation lines.
# Motif-line depth: tactic-motif tiers 1 and 2 need 1-2 plies, tier 3 needs ~3 plies.
# Cap at 12 for margin. At 12 moves: max 12×5 + 11 = 71 chars — fits Text easily.
PV_CAP_PLIES: int = 12
#
# NOTE (2026-05-29): eval_cp is NOT reproducible across machines/runs, and the
# eval-derived percentiles (achievable_score_gap, score_gap_conv/parity/recovery)
# therefore differ slightly between independently-backfilled DBs (e.g. dev vs prod)
# even for identical imports. Two causes: (1) this wall-clock timeout is
# machine-speed-dependent -- a slower/busier host times out more depth-15 searches,
# leaving eval_cp=NULL, which classify_span() routes to "parity"; (2) the TT
# persists across positions within a pool worker (python-chess only clears on a
# `game=` change, which we don't pass) so depth-15 evals are mildly order-/
# scheduling-dependent. Stockfish has no RNG seed -- its search isn't randomized --
# so there's nothing to seed; determinism would require a node limit + per-position
# hash clear + pinned binary/net. Decided NOT worth fixing: differences are
# sub-percentile and at the +-100cp classification boundary. If dev/prod must match
# exactly, copy eval_cp/eval_mate between DBs rather than re-backfilling each.
#
# Memory accounting for the pool-size decision.
#
# Measured per-worker RSS at 1M-node budget on the dev box (2026-06-12):
#   1 worker:  277 MB    (includes full NNUE net load)
#   4 workers: 1056 MB   (264 MB/worker -- sub-linear: NNUE net is OS page-cache-shared)
#   6 workers: 1586 MB   (264 MB/worker)
#   8 workers: 2083 MB   (260 MB/worker)
# The sub-linear scaling (8x277 would be 2216 MB; actual 2083 MB) confirms the
# 125 MiB NNUE net is shared across workers from the same binary via page cache.
#
# Conservative prod estimate (a stress test with concurrent imports measured ~368 MB/worker at
# depth-15; 1M-node calls are similar in working-set):
#   8 workers x 368 MB = ~2.94 GB Stockfish
#   FastAPI/Uvicorn ~0.3 GB
#   Total estimate:   ~3.24 GB
#   4g mem_limit headroom: ~0.76 GB  (sufficient; import-era OOM needed ~3.7+ GB)
#
# Deploy decision: ship at STOCKFISH_POOL_SIZE=6 first, monitor prod
# API p50/p90 and container RSS for ~24 h, then raise to 8 only if (a) the
# accounting fits 4g with headroom AND (b) API latency is clean. The throughput
# targets (5.83 pos/s, 8.4k games/day) were benchmarked at 6 workers.
#
# Module-level pool size. Default 1 = dev/CI singleton behavior. Prod sets
# STOCKFISH_POOL_SIZE via .env (currently 6; 8 is the target, contingent on
# the memory accounting above). Workers
# run under Linux SCHED_IDLE (see _sched_idle_preexec) so they only consume
# idle CPU and never preempt Uvicorn or Postgres. Read at start_engine() time.
_POOL_SIZE_ENV: str = "STOCKFISH_POOL_SIZE"
_DEFAULT_POOL_SIZE: int = 1

# Module-level pool. None until start_engine() is called.
_pool: EnginePool | None = None


def _sched_idle_preexec() -> None:
    """preexec_fn: switch the just-forked child to SCHED_IDLE before exec.

    Linux SCHED_IDLE makes the process consume only idle CPU. The kernel
    preempts it instantly whenever any other runnable task (Uvicorn worker,
    Postgres, system daemons) wants the core. This lets us safely run as many
    Stockfish workers as we have vCPUs without harming API latency.

    Unprivileged SCHED_IDLE does NOT require CAP_SYS_NICE on Linux 2.6.23+.
    Errors are swallowed: if the kernel rejects the call (containerised host
    with seccomp filter, exotic distro), we'd rather have Stockfish run at
    normal priority than crash the worker spawn.
    """
    try:
        os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))
    except OSError:
        pass
    # PR_SET_PDEATHSIG: ask the kernel to SIGKILL this child the
    # instant its parent dies by any means — mashed ctrl-c (a 2nd SIGINT lands
    # mid-`EnginePool.stop()` and aborts the graceful UCI quit loop), `kill -9`,
    # or a hard interpreter crash. The best-effort `protocol.quit()` in
    # EnginePool.stop() covers the normal exit; this is the kernel-level floor
    # under it so no orphaned `sf` engines leak (~180-320 MB RSS each) and
    # accumulate on a memory-tight workstation. `sf` is stateless, so a hard
    # SIGKILL on parent death loses nothing vs. the graceful quit. The setting
    # survives the execve into the sf binary (no setuid here, so credentials
    # don't change). INVARIANT: PR_SET_PDEATHSIG fires on the spawning *thread's*
    # death, not the process's — safe because both the scripts and uvicorn spawn
    # engines from their main asyncio thread, which dies with the process. If
    # engine spawning ever moves to a thread that can exit while the process
    # lives, this would mis-fire and kill live engines. Errors swallowed for the
    # same reason as SCHED_IDLE above (a seccomp host may block prctl).
    try:
        import ctypes
        import signal

        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG=1
    except Exception:
        pass


def _engine_popen_kwargs() -> dict[str, Any]:
    """Return popen kwargs for Stockfish subprocesses.

    On Linux, request SCHED_IDLE scheduling for the child. On macOS / Windows
    the os.sched_setscheduler API doesn't exist, so we spawn with default
    scheduling.

    Return type is `dict[str, Any]` (not `dict[str, object]`) because
    `chess.engine.popen_uci` declares a typed `setpgrp: bool` keyword in
    addition to `**popen_args: Any`; ty resolves splatted kwargs against the
    typed param first and rejects `object`.
    """
    if sys.platform == "linux":
        return {"preexec_fn": _sched_idle_preexec}
    return {}


def read_pool_size() -> int:
    """Pool size from STOCKFISH_POOL_SIZE (default 1, floor 1, non-integer -> default).

    Public so operator scripts that own their own EnginePool
    (opening_cache_repair.py) size it from the same env var the server uses.
    """
    raw = os.environ.get(_POOL_SIZE_ENV)
    if raw is None or raw == "":
        return _DEFAULT_POOL_SIZE
    try:
        size = int(raw)
    except ValueError:
        return _DEFAULT_POOL_SIZE
    return max(1, size)


async def start_engine() -> None:
    """Start the module-level engine pool. Idempotent: a second call is a no-op."""
    global _pool
    if _pool is not None:
        return
    pool = EnginePool(size=read_pool_size())
    await pool.start()
    _pool = pool
    # Startup confirmation. Deliberately logged on SUCCESS, not only on failure:
    # an operator following the benchmark-lane runbook needs a positive signal
    # that the engine really came up in THIS process, and "no error line" is not
    # one (see the matching note in maia_engine.start_maia).
    logger.info(
        "start_engine: Stockfish pool loaded — %d worker(s), binary %s",
        pool.size,
        _STOCKFISH_PATH,
    )


async def stop_engine() -> None:
    """Stop the module-level engine pool. Safe to call without start (no-op)."""
    global _pool
    if _pool is None:
        return
    try:
        await _pool.stop()
    finally:
        _pool = None


async def evaluate(board: chess.Board) -> tuple[int | None, int | None]:
    """Evaluate position at depth 15. Returns (eval_cp, eval_mate) in white perspective.

    Returns (None, None) if the engine is not started, or on timeout / crash.
    A crash restarts the affected worker before returning so the next caller
    sees a clean state; a timeout keeps the worker as-is.

    Sign convention matches app/services/zobrist.py:183-197 byte-for-byte:
        eval_cp  -- centipawn score from white's perspective; None for mate positions
        eval_mate -- moves to forced mate; positive = white mates, negative = black mates
    """
    if _pool is None:
        return None, None
    return await _pool.evaluate(board)


async def evaluate_nodes(board: chess.Board) -> tuple[int | None, int | None]:
    """Evaluate position at 1M nodes. Returns (eval_cp, eval_mate) in white perspective.

    Lichess-parity budget for full-game analysis drain.
    Returns (None, None) on engine failure — same contract as evaluate().
    Single PV only, no PV string returned (use evaluate_nodes_with_pv for the PV).
    Scalar InfoDict returned directly, handled by existing _score_to_cp_mate().
    """
    if _pool is None:
        return None, None
    return await _pool.evaluate_nodes(board)


async def evaluate_nodes_with_pv(
    board: chess.Board,
    *,
    root_moves: Sequence[chess.Move] | None = None,
) -> tuple[int | None, int | None, str | None, str | None]:
    """Evaluate position at 1M nodes, returning eval + PV data.

    PV capture at zero extra engine cost — the PV falls
    out of the same 1M-node search as evaluate_nodes (info=Info.ALL default).

    Returns (eval_cp, eval_mate, best_move_uci, pv_uci_string):
        eval_cp / eval_mate: same sign convention as evaluate_nodes (white perspective).
        best_move_uci: info["pv"][0].uci() when PV present, else None.
        pv_uci_string: space-joined UCI, capped at PV_CAP_PLIES; None when
            PV absent.

    root_moves: pin the line to these moves, see EnginePool.evaluate_nodes_with_pv (the
    caller checks legality first).

    Returns (None, None, None, None) on engine failure, same contract as evaluate().
    """
    if _pool is None:
        return None, None, None, None
    return await _pool.evaluate_nodes_with_pv(board, root_moves=root_moves)


async def evaluate_nodes_multipv2(
    board: chess.Board,
) -> tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None]:
    """Evaluate position at 1M nodes with multipv=2, returning best + second-best data.

    Returns (eval_cp, eval_mate, best_move, pv_string,
    second_cp, second_mate, second_uci).

    second_uci is str (never None) when the engine ran — empty string indicates a
    single-legal-move position (PvNode.su sentinel;
    forcing_line_gate.PvNode.su is typed `str`, not `str | None`).
    Returns (None, None, None, None, None, None, None) on engine failure or
    when the pool is not started.
    """
    if _pool is None:
        return None, None, None, None, None, None, None
    return await _pool.evaluate_nodes_multipv2(board)


async def evaluate_nodes_multipv5(board: chess.Board) -> list[chess.engine.InfoDict] | None:
    """Evaluate position at 1M nodes with multipv=5, returning the raw per-PV info list.

    Module-level wrapper around `EnginePool.evaluate_nodes_multipv5`
    for the red-herring pool generator's ladder search. Callers must reject positions
    with fewer than 5 legal moves before calling — see
    `EnginePool.evaluate_nodes_multipv5`'s docstring for the full contract.

    Returns None when the pool is not started or on engine failure.
    """
    if _pool is None:
        return None
    return await _pool.evaluate_nodes_multipv5(board)


def _pv_to_best_move(info: chess.engine.InfoDict) -> str | None:
    """Extract the best move UCI string from an InfoDict.

    Returns info["pv"][0].uci() when the PV is present and non-empty, else None.
    Mirrors the _score_to_cp_mate info.get(...) guard style.
    """
    pv = info.get("pv")
    if not pv:
        return None
    return pv[0].uci()


def _pv_to_uci_string(info: chess.engine.InfoDict, cap: int = PV_CAP_PLIES) -> str | None:
    """Build a space-joined UCI PV string from an InfoDict.

    Caps at `cap` plies (default PV_CAP_PLIES=12 for the flaw refutation line).
    Returns None when the PV is absent or empty.
    """
    pv = info.get("pv")
    if not pv:
        return None
    return " ".join(m.uci() for m in pv[:cap])


def _score_to_cp_mate(
    info: chess.engine.InfoDict,
) -> tuple[int | None, int | None]:
    """Extract (eval_cp, eval_mate) from a selected engine info line.

    Sign convention and clamping match zobrist.py:183-197 byte-for-byte.
    """
    pov_score = info.get("score")
    if pov_score is None:
        return None, None
    white_score = pov_score.white()
    eval_cp: int | None = white_score.score(mate_score=None)
    eval_mate: int | None = white_score.mate()
    if eval_cp is not None:
        eval_cp = max(-EVAL_CP_MAX_ABS, min(EVAL_CP_MAX_ABS, eval_cp))
    if eval_mate is not None:
        eval_mate = max(-EVAL_MATE_MAX_ABS, min(EVAL_MATE_MAX_ABS, eval_mate))
    return eval_cp, eval_mate


# python-chess sets these keys to True on a UCI info line whose score is only a
# bound (an aspiration-window fail-low / fail-high). They are not declared on the
# InfoDict TypedDict, so they are tested by membership with a str key.
_BOUND_KEYS: tuple[str, ...] = ("lowerbound", "upperbound")


def _is_bound_line(info: chess.engine.InfoDict) -> bool:
    return any(key in info for key in _BOUND_KEYS)


class _LineCandidates:
    """Per-multipv-index best candidates, in descending preference order."""

    __slots__ = ("exact", "bound", "score_only")

    def __init__(self) -> None:
        self.exact: chess.engine.InfoDict | None = None
        self.bound: chess.engine.InfoDict | None = None
        self.score_only: chess.engine.InfoDict | None = None

    def offer(self, info: chess.engine.InfoDict) -> None:
        """Record `info` as the newest line of its kind; ignore pv-less, score-less lines."""
        if info.get("pv"):
            if _is_bound_line(info):
                self.bound = info
            else:
                self.exact = info
        elif "score" in info:
            # A mated/stalemated root: Stockfish sends only `info depth 0 score mate 0`.
            self.score_only = info

    def pick(self) -> chess.engine.InfoDict | None:
        return self.exact or self.bound or self.score_only


def _select_final_infos(
    infos: Sequence[chess.engine.InfoDict], multipv: int | None
) -> chess.engine.InfoDict | list[chess.engine.InfoDict]:
    """Pick, per multipv index, the last EXACT pv-bearing line of a raw info stream.

    Preference per index: last exact line (pv, no bound key), else last bound line
    (pv), else last score-only line (no pv, e.g. a mated root). Lines with neither
    pv nor score (`info string`, currmove) are ignored. The raw line objects are
    returned as-is, never copied or merged, so a bound key from an earlier line
    cannot leak into a later exact one.

    Return shape: scalar InfoDict when `multipv` is None; list[InfoDict] ordered by
    index otherwise. Never an empty list: when nothing was selected the multipv
    result is a one-element list holding an empty InfoDict, because
    evaluate_nodes_multipv2 indexes [0] unguarded.
    """
    by_index: dict[int, _LineCandidates] = {}
    for info in infos:
        by_index.setdefault(info.get("multipv", 1), _LineCandidates()).offer(info)

    selected = [
        (index, line)
        for index, candidates in sorted(by_index.items())
        if (line := candidates.pick()) is not None
    ]
    if multipv is None:
        index_one = [line for index, line in selected if index == 1]
        return index_one[0] if index_one else chess.engine.InfoDict()
    if not selected:
        return [chess.engine.InfoDict()]
    return [line for _, line in selected]


def _is_complete_iteration(block: Sequence[chess.engine.InfoDict], size: int) -> bool:
    """Every root move of a MultiPV block has an exact score, all at one depth."""
    if len(block) != size or any(_is_bound_line(info) for info in block):
        return False
    return len({info.get("depth") for info in block}) == 1


def _select_complete_iteration_infos(
    infos: Sequence[chess.engine.InfoDict], multipv: int
) -> list[chess.engine.InfoDict]:
    """The lines of the last iteration every MultiPV index finished, in index order.

    Bug fix (Phase 273, overlay review 14): `_select_final_infos` picks the last exact
    line per index on its own. Stockfish prints all MultiPV lines as one block, and the
    block of a search stopped by the node limit mixes two iterations: the index it was
    working on is a bound line with a 2-ply pv, the ones after it still carry the
    previous depth. Per index, the bound line fell back to the block before, where that
    index held another root move, so one move came back twice and another was lost
    (measured: a duplicate in 7.5% of Threat Check's recorded 4-line searches). The
    grader then read the three distinct lines as "few legal moves", measured against
    nothing, and called every costly line a threat.

    A block is the run of pv lines from index 1 up to the next index 1. The last block
    of full size with no bound line and one depth is one finished iteration: distinct
    root moves, scores that compare. With no such block (a search too short to finish
    one), falls back to `_select_final_infos`, which also covers a mated root.
    """
    blocks: list[list[chess.engine.InfoDict]] = []
    for info in infos:
        if not info.get("pv"):
            continue
        if info.get("multipv", 1) == 1 or not blocks:
            blocks.append([])
        blocks[-1].append(info)
    size = max((len(block) for block in blocks), default=0)
    for block in reversed(blocks):
        if _is_complete_iteration(block, size):
            return block
    fallback = _select_final_infos(infos, multipv)
    return fallback if isinstance(fallback, list) else [fallback]


async def _collect_analysis_infos(
    protocol: chess.engine.UciProtocol,
    board: chess.Board,
    limit: chess.engine.Limit,
    multipv: int | None,
    root_moves: Sequence[chess.Move] | None = None,
    fresh_hash: bool = False,
) -> list[chess.engine.InfoDict]:
    """Run one search and return every raw info line Stockfish streamed, in order.

    `root_moves` restricts the root search to those moves (UCI `searchmoves`);
    None sends exactly what every pre-existing caller sent. `fresh_hash`: a new `game` makes
    python-chess send `ucinewgame`, which clears the hash.

    The `with analysis:` block sends UCI `stop` when the caller's
    `asyncio.wait_for` cancels mid-search (AnalysisResult.__exit__ -> stop()), so a
    timeout leaves the protocol reusable. An engine crash surfaces as
    EngineError/EngineTerminatedError out of the iteration.
    """
    analysis = await protocol.analysis(
        board, limit, multipv=multipv, root_moves=root_moves, game=object() if fresh_hash else None
    )
    infos: list[chess.engine.InfoDict] = []
    with analysis:
        async for info in analysis:
            infos.append(info)
    return infos


async def get_stockfish_version() -> str:
    """Read Stockfish version string via UCI handshake.

    Returns e.g. 'Stockfish 18'. Called once by the remote worker CLI at
    startup to populate sf_version in SubmitRequest.
    Opens and immediately quits a single UCI connection; does not use EnginePool.
    """
    transport, protocol = await chess.engine.popen_uci(_STOCKFISH_PATH, **_engine_popen_kwargs())
    version = str(protocol.id.get("name", "unknown"))
    await protocol.quit()
    return version


class _WorkerSlots:
    """The pool's idle workers, handed out in order of arrival, live requests first.

    Bug fix (2026-12-18, Threat Check froze for seconds): this was a plain FIFO `asyncio.Queue`. The
    eval drain queues every position of a game at once (1M nodes each), so the one short search a
    player was waiting for stood behind all of them, and the search timeout does not cover that wait:
    0.2 s became 7.6 s behind a 60-ply game. An `interactive` caller now gets the next worker that
    frees up. A running search is never interrupted, so while live games run, `reserve` keeps a few
    workers free of background searches.
    """

    def __init__(self, size: int = 0) -> None:
        self._size = size
        self._idle: deque[int] = deque()
        self._interactive: deque[asyncio.Future[int]] = deque()
        self._background: deque[asyncio.Future[int]] = deque()
        # The workers handed to background callers, to keep reserved ones free of them.
        self._in_background: set[int] = set()
        self._reserved = 0
        self._reserved_until = 0.0

    def qsize(self) -> int:
        return len(self._idle)

    def reserve(self, workers: int, seconds: float) -> None:
        """Keep `workers` workers free of background searches for the next `seconds` (Phase 288
        D-16). A repeated call extends the time. At most half of the pool: a pool of one has
        nothing to reserve, and the background work never stops.

        The front-of-queue rule alone is not enough for a live game: a player still waits for a
        running search of up to a few seconds, and running searches are not interrupted."""
        self._reserved = min(workers, self._size // 2)
        self._reserved_until = max(self._reserved_until, time.monotonic() + seconds)

    def _background_may_start(self) -> bool:
        if not self._reserved:
            return True
        if time.monotonic() >= self._reserved_until:
            self._reserved = 0
            return True
        return len(self._in_background) < self._size - self._reserved

    async def get(self, *, interactive: bool = False) -> int:
        """The next idle worker; waits for one if all are busy (or, for a background caller,
        reserved)."""
        # An idle worker is handed straight to a waiter that may have it, so one that is left
        # means that nobody else waits for it.
        if self._idle and (interactive or self._background_may_start()):
            return self._take(self._idle.popleft(), interactive)
        waiter: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        (self._interactive if interactive else self._background).append(waiter)
        try:
            return await waiter
        except asyncio.CancelledError:
            # Cancelled between the hand-over and this task's wake-up: the worker would be lost.
            # A waiter cancelled earlier is skipped by `_next_waiter`.
            if waiter.done() and not waiter.cancelled():
                self.put_nowait(waiter.result())
            raise

    def _take(self, idx: int, interactive: bool) -> int:
        if not interactive:
            self._in_background.add(idx)
        return idx

    @staticmethod
    def _next_waiter(waiters: deque[asyncio.Future[int]]) -> asyncio.Future[int] | None:
        while waiters:
            waiter = waiters.popleft()
            if not waiter.done():
                return waiter
        return None

    def put_nowait(self, idx: int) -> None:
        """Release a worker and hand the idle ones out: to the live waiters, then to the
        background ones, as far as the reservation lets them."""
        self._in_background.discard(idx)
        self._idle.append(idx)
        while self._idle and (waiter := self._next_waiter(self._interactive)) is not None:
            waiter.set_result(self._take(self._idle.popleft(), True))
        while self._idle and self._background_may_start():
            waiter = self._next_waiter(self._background)
            if waiter is None:
                return
            waiter.set_result(self._take(self._idle.popleft(), False))

    def clear(self) -> None:
        self._idle.clear()
        self._in_background.clear()


class EnginePool:
    """Parallel Stockfish workers for batch evaluation jobs.

    Owns N independent UCI subprocesses, each with its own protocol. evaluate()
    grabs an idle worker (`_WorkerSlots`), runs one search against its
    process, and releases it. With N callers awaiting
    evaluate() concurrently (e.g. via asyncio.gather), up to N positions
    analyse in parallel.

    On a per-worker crash, that worker restarts in place; siblings keep going.
    A per-worker timeout does NOT restart it — the slot is simply
    released back to the queue. If restart fails, the worker's slot is NOT dropped — it
    stays in the available queue and every future pickup returns None
    almost instantly (see the `protocol is None` early-return in
    `_acquire_and_analyse`). A pool where every worker has permanently failed
    therefore answers
    every evaluate() call near-instantly with (None, None) rather than
    hanging — this is what the entry/full-ply drain "all engine evals
    failed" circuit breakers detect and react to.

    The module-level start_engine() / evaluate() use a pool of size
    STOCKFISH_POOL_SIZE (default 1). Use this class directly when you need
    a different size — e.g. scripts/remote_eval_worker.py or
    scripts/opening_cache_repair.py, which size their own pool.
    """

    def __init__(self, size: int) -> None:
        if size < 1:
            raise ValueError(f"EnginePool size must be >= 1, got {size}")
        self._size = size
        self._transports: list[asyncio.SubprocessTransport | None] = []
        self._protocols: list[chess.engine.UciProtocol | None] = []
        self._available = _WorkerSlots(size)
        self._started = False

    @property
    def size(self) -> int:
        return self._size

    def reserve_interactive(self, workers: int, seconds: float) -> None:
        """Keep workers free of background searches for a while (`_WorkerSlots.reserve`)."""
        self._available.reserve(workers, seconds)

    async def start(self) -> None:
        """Spawn `size` UCI processes. Idempotent: a second call is a no-op."""
        if self._started:
            return
        for _ in range(self._size):
            transport, protocol = await chess.engine.popen_uci(
                _STOCKFISH_PATH, **_engine_popen_kwargs()
            )
            await protocol.configure({"Hash": _HASH_MB, "Threads": _THREADS})
            idx = len(self._transports)
            self._transports.append(transport)
            self._protocols.append(protocol)
            self._available.put_nowait(idx)
        self._started = True

    async def stop(self) -> None:
        """Quit all UCI processes. Safe to call without start (no-op)."""
        for protocol in self._protocols:
            if protocol is None:
                continue
            try:
                await protocol.quit()
            except chess.engine.EngineError, chess.engine.EngineTerminatedError, RuntimeError:
                # RuntimeError: quit() on an already-dead engine writes to a closed
                # uvloop transport ("the handler is closed") — FLAWCHESS-59.
                pass
        self._transports.clear()
        self._protocols.clear()
        self._available.clear()
        self._started = False

    async def _restart_worker(self, idx: int) -> bool:
        """Restart worker at index `idx` after an engine crash. Returns True on success.

        NOT called for a plain analyse timeout — see the
        `except asyncio.TimeoutError` handler in `_acquire_and_analyse`.
        """
        old_protocol = self._protocols[idx]
        if old_protocol is not None:
            try:
                await old_protocol.quit()
            except chess.engine.EngineError, chess.engine.EngineTerminatedError, RuntimeError:
                # RuntimeError: when the engine process died (e.g. SIGINT from dev
                # reload), quit() writes to a closed uvloop transport and raises
                # "the handler is closed" — not an EngineError subclass. Letting it
                # escape aborted the restart and left the dead protocol in the slot,
                # causing a raise-loop on every subsequent pickup (FLAWCHESS-59).
                pass
        try:
            transport, protocol = await chess.engine.popen_uci(
                _STOCKFISH_PATH, **_engine_popen_kwargs()
            )
            await protocol.configure({"Hash": _HASH_MB, "Threads": _THREADS})
        except Exception as exc:
            # A failed respawn leaves this slot permanently dead (every later
            # pickup returns None). That used to be invisible outside a log
            # line — capture so a broken Stockfish binary / OOM host shows up.
            logger.warning("Stockfish worker %d failed to restart", idx, exc_info=True)
            sentry_sdk.set_tag("source", "engine")
            sentry_sdk.set_context("engine_pool", {"worker": idx, "event": "restart_failed"})
            sentry_sdk.capture_exception(exc)
            self._transports[idx] = None
            self._protocols[idx] = None
            return False
        self._transports[idx] = transport
        self._protocols[idx] = protocol
        return True

    async def _acquire_and_analyse(
        self,
        board: chess.Board,
        limit: chess.engine.Limit,
        timeout: float,
        *,
        multipv: int | None = None,
        root_moves: Sequence[chess.Move] | None = None,
        complete_iteration: bool = False,
        fresh_hash: bool = False,
        interactive: bool = False,
    ) -> chess.engine.InfoDict | list[chess.engine.InfoDict] | None:
        """Shared worker-acquisition / analyse / failure-restart path.

        Single implementation behind every public evaluate* method — the
        acquisition, exception handling, restart-on-crash, and slot-release logic
        must never diverge between them. Only genuine difference across
        callers is whether `multipv` and `root_moves` are passed to
        `protocol.analysis()`; everything else (post-processing into (cp, mate), raw InfoDict, or list[InfoDict])
        is the caller's responsibility.

        `complete_iteration` (MultiPV only) returns the lines of the last iteration
        every index finished instead (`_select_complete_iteration_infos`): for a caller
        that compares the lines with each other.

        `fresh_hash` clears the worker's hash first (`ucinewgame`, sent by python-chess when the
        `game` changes; the next search without it clears it once more). A single-threaded search with
        a node limit then gives the same result every time, whatever the worker searched before.

        `interactive` (a player waits for the answer) takes the next free worker before the
        background searches already queued (`_WorkerSlots`).

        Returns the final exact info line(s) of the search (see
        `_select_final_infos`) — a scalar InfoDict when multipv is None, or a
        non-empty list[InfoDict] when multipv is set — or None on failure (not started,
        missing protocol, timeout, or engine crash/restart). Only the crash cases
        restart the worker; a timeout does not.
        """
        if not self._started:
            return None
        # Bug fix (FLAWCHESS-BE): Stockfish dies (SIGABRT in prod,
        # SIGSEGV locally) on positions that cannot arise in a legal game. chess.com
        # custom-position games ship roots such as two full ranks of white pawns, and
        # every ply of such a game used to be fed here by the eval drain — each crash
        # killed a pool worker (respawned, but with a cold NNUE net) and the evals
        # that did come back were meaningless. Refuse the search before taking a
        # worker slot; `Board.is_valid()` is a cheap piece-count / king-count check.
        # The drain-side exclusion lives in eval_apply._collect_full_ply_targets; this
        # guard is defence in depth for every other caller (PV walks, scripts, bots).
        if not board.is_valid():
            return None
        idx = await self._available.get(interactive=interactive)
        try:
            protocol = self._protocols[idx]
            if protocol is None:
                return None
            try:
                # Bug fix (SEED-261112-s4v): about 27% of stored game_positions.pv
                # lines were 1-2 plies long. python-chess's one-shot `analyse()`
                # returns the per-multipv MERGE of every info line (dict.update).
                # When the 1M-node limit lands during an aspiration-window
                # re-search, Stockfish's final info line is a lowerbound/upperbound
                # line with a 1-2 ply pv, and it overwrote depth, score and pv of
                # the last complete iteration. We therefore read the raw line stream
                # and pick the last exact line per multipv index ourselves. The
                # merged `analysis.multipv` / `analysis.info` must not be used
                # either: the merge never removes a `lowerbound: True` key, so an
                # earlier bound line taints a later exact one.
                infos = await asyncio.wait_for(
                    _collect_analysis_infos(
                        protocol, board, limit, multipv, root_moves, fresh_hash
                    ),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                # Bug fix (2026-07-25, FLAWCHESS-8B): a
                # timeout used to share the restart path below. It shouldn't — a
                # timeout means the BOX is slow, not that the engine is broken, so
                # restarting spawned a fresh Stockfish process (NNUE net load, cold
                # TT) on an already-overloaded machine and plausibly amplified one
                # slow position into a block of holes. Prod measured a median of 25
                # holes per holed game, not the 1-2 terminal-only holes the old
                # comments assumed. Keeping the slot is safe: python-chess's
                # cancellation path sends UCI `stop` via AnalysisResult.__exit__ and
                # `Protocol.communicate` serializes the next command behind the stale
                # `bestmove`, so the protocol is NOT desynced (verified against the
                # real binary by test_protocol_reusable_after_cancelled_analyse — do
                # not "restore" the restart without re-running it).
                return None
            except (chess.engine.EngineError, chess.engine.EngineTerminatedError) as exc:
                # A genuine engine failure. Restart the failed worker; its slot
                # returns to the queue regardless of restart success — a
                # permanently-failed worker returns None on its next pickup but does
                # not block sibling workers. Capture before restarting: the caller
                # only sees None (an eval hole), so without this the crash itself
                # never reached Sentry.
                sentry_sdk.set_tag("source", "engine")
                sentry_sdk.set_context("engine_pool", {"worker": idx, "event": "engine_crash"})
                sentry_sdk.capture_exception(exc)
                await self._restart_worker(idx)
                return None
            if complete_iteration and multipv is not None:
                return _select_complete_iteration_infos(infos, multipv)
            return _select_final_infos(infos, multipv)
        finally:
            self._available.put_nowait(idx)

    async def evaluate(self, board: chess.Board) -> tuple[int | None, int | None]:
        """Evaluate a position at depth 15 on the next idle worker."""
        result = await self._acquire_and_analyse(
            board, chess.engine.Limit(depth=_DEPTH), _TIMEOUT_S
        )
        if result is None or isinstance(result, list):
            return None, None
        return _score_to_cp_mate(result)

    async def evaluate_nodes(self, board: chess.Board) -> tuple[int | None, int | None]:
        """Evaluate at 1M nodes on the next idle worker.

        Same contract as evaluate() but uses Limit(nodes=_NODES_BUDGET) and
        _NODES_TIMEOUT_S. Single PV only, no PV string returned (use
        evaluate_nodes_with_pv for the PV).
        Scalar InfoDict returned directly, handled by _score_to_cp_mate() unchanged.
        """
        result = await self._acquire_and_analyse(
            board, chess.engine.Limit(nodes=_NODES_BUDGET), _NODES_TIMEOUT_S
        )
        if result is None or isinstance(result, list):
            return None, None
        return _score_to_cp_mate(result)

    async def evaluate_nodes_with_pv(
        self,
        board: chess.Board,
        *,
        timeout_s: float | None = None,
        root_moves: Sequence[chess.Move] | None = None,
    ) -> tuple[int | None, int | None, str | None, str | None]:
        """Evaluate at 1M nodes, returning (eval_cp, eval_mate, best_move_uci, pv_uci_string).

        PV falls out of the SAME 1M-node search as evaluate_nodes —
        zero extra engine compute. Reuses _NODES_BUDGET; resolves _NODES_TIMEOUT_S when
        timeout_s is None (every server-side caller), else uses timeout_s directly.

        best_move_uci: info["pv"][0].uci() when PV present, else None.
        pv_uci_string: space-joined UCI capped at PV_CAP_PLIES.
        Returns (None, None, None, None) on engine failure, same contract as evaluate().

        timeout_s: the remote worker's retry pass on a slow or
        oversubscribed box passes a longer wall clock here. A 1M-node search
        always terminates, so this is a wall-clock allowance, not a larger search
        budget — no server-side caller passes it.

        root_moves: restrict the root search to these moves (UCI `searchmoves`), so the
        returned pv starts with one of them. python-chess does NOT validate root moves
        and native Stockfish silently ignores an illegal one and searches freely, so
        callers check `board.is_legal(move)` first (and compare pv[0] afterwards).
        """
        result = await self._acquire_and_analyse(
            board,
            chess.engine.Limit(nodes=_NODES_BUDGET),
            timeout_s if timeout_s is not None else _NODES_TIMEOUT_S,
            root_moves=root_moves,
        )
        if result is None or isinstance(result, list):
            return None, None, None, None
        eval_cp, eval_mate = _score_to_cp_mate(result)
        best_move = _pv_to_best_move(result)
        pv_string = _pv_to_uci_string(result)
        return eval_cp, eval_mate, best_move, pv_string

    async def evaluate_nodes_multipv2(
        self,
        board: chess.Board,
        *,
        timeout_s: float | None = None,
    ) -> tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None]:
        """Evaluate at 1M nodes with multipv=2, returning best + second-best per-ply data.

        Returns (eval_cp, eval_mate, best_move, pv_string,
        second_cp, second_mate, second_uci). Reuses _NODES_BUDGET; resolves
        _NODES_TIMEOUT_S when timeout_s is None (every server-side caller), else
        uses timeout_s directly (the node budget stays fixed; only the wall-clock
        allowance changes).

        second_uci is str (never None) when the engine ran — empty string indicates a
        single-legal-move position (PvNode.su sentinel;
        forcing_line_gate.PvNode.su is typed `str`, not `str | None`).
        Returns (None, None, None, None, None, None, None) on engine failure.
        Single-legal-move positions (Stockfish returns one PV) yield
        second_cp=None, second_mate=None, second_uci="".

        timeout_s: the remote worker's retry pass on a slow or
        oversubscribed box passes a longer wall clock here. A 1M-node search
        always terminates, so this is a wall-clock allowance, not a larger search
        budget — no server-side caller passes it.
        """
        result = await self._acquire_and_analyse(
            board,
            chess.engine.Limit(nodes=_NODES_BUDGET),
            timeout_s if timeout_s is not None else _NODES_TIMEOUT_S,
            multipv=2,
        )
        if result is None or not isinstance(result, list):
            return None, None, None, None, None, None, None
        info_list = result
        eval_cp, eval_mate = _score_to_cp_mate(info_list[0])
        best_move = _pv_to_best_move(info_list[0])
        pv_string = _pv_to_uci_string(info_list[0])
        # Guard single-legal-move positions: Stockfish returns len(info_list)==1
        # when only one legal move exists. Set su="" (not None) — PvNode.su is str,
        # not str | None.
        if len(info_list) > 1:
            second_cp, second_mate = _score_to_cp_mate(info_list[1])
            second_pv = info_list[1].get("pv")
            second_uci: str = second_pv[0].uci() if second_pv else ""
        else:
            second_cp = None
            second_mate = None
            second_uci = ""
        return eval_cp, eval_mate, best_move, pv_string, second_cp, second_mate, second_uci

    async def evaluate_nodes_multipv5(
        self, board: chess.Board
    ) -> list[chess.engine.InfoDict] | None:
        """Evaluate at 1M nodes with multipv=5, returning the raw per-PV info list.

        The red-herring pool generator's MultiPV-5 ladder search.
        Reuses `_NODES_BUDGET` and `_NODES_TIMEOUT_S` verbatim — it deliberately
        has no budget constant of its own.

        Callers are responsible for rejecting positions with fewer than 5 legal
        moves BEFORE calling (the cheapest possible reject — see
        `scripts/gen_red_herring_pool.py`'s legal-move-count guard). The
        return may still be shorter than 5 at the margin (Stockfish returns at
        most `len(legal_moves)` PVs), so no caller may index blindly past the
        returned list's actual length.

        Returns None on engine failure (not started, missing protocol, timeout,
        or engine crash/restart) or when the result is not a list.
        """
        result = await self._acquire_and_analyse(
            board, chess.engine.Limit(nodes=_NODES_BUDGET), _NODES_TIMEOUT_S, multipv=5
        )
        if result is None or not isinstance(result, list):
            return None
        return result

    async def analyse_multipv_lines(
        self,
        board: chess.Board,
        *,
        nodes: int,
        multipv: int,
        timeout_s: float,
        root_moves: Sequence[chess.Move] | None = None,
        fresh_hash: bool = False,
        interactive: bool = False,
    ) -> list[PvLine] | None:
        """One MultiPV search at a caller-chosen node budget, as white-POV (cp, mate, pv) lines.

        For callers with their own budget (Threat Check's null-move grader, Phase 273 D-22). Lines
        are in MultiPV order; a line without score is dropped, one without pv keeps an empty pv. The
        pv is capped at PV_CAP_PLIES. `root_moves` restricts the root (UCI `searchmoves`; Threat
        Check's false-alarm line, D-35). Returns None on engine failure (same contract as
        evaluate()).

        The lines are those of the last iteration every index finished, so they are distinct root
        moves at one depth (`_select_complete_iteration_infos`): the grader compares them with
        each other. `fresh_hash` makes the result repeatable, and `interactive` goes ahead of queued
        background searches (`_acquire_and_analyse`).
        """
        result = await self._acquire_and_analyse(
            board,
            chess.engine.Limit(nodes=nodes),
            timeout_s,
            multipv=multipv,
            root_moves=root_moves,
            complete_iteration=True,
            fresh_hash=fresh_hash,
            interactive=interactive,
        )
        if result is None or not isinstance(result, list):
            return None
        return [line for info in result if (line := _info_to_pv_line(info)) is not None]


class PvLine(NamedTuple):
    """One search line: white-POV eval (clamped like evaluate()) and the pv as UCI tokens."""

    cp: int | None
    mate: int | None
    pv: tuple[str, ...]


def _info_to_pv_line(info: chess.engine.InfoDict) -> PvLine | None:
    cp, mate = _score_to_cp_mate(info)
    if cp is None and mate is None:
        return None
    pv = info.get("pv") or []
    return PvLine(cp, mate, tuple(move.uci() for move in pv[:PV_CAP_PLIES]))


async def analyse_multipv_lines(
    board: chess.Board,
    *,
    nodes: int,
    multipv: int,
    timeout_s: float,
    root_moves: Sequence[chess.Move] | None = None,
    fresh_hash: bool = False,
    interactive: bool = False,
) -> list[PvLine] | None:
    """Module-level wrapper of `EnginePool.analyse_multipv_lines` on the shared pool."""
    if _pool is None:
        return None
    return await _pool.analyse_multipv_lines(
        board,
        nodes=nodes,
        multipv=multipv,
        timeout_s=timeout_s,
        root_moves=root_moves,
        fresh_hash=fresh_hash,
        interactive=interactive,
    )


def reserve_interactive(workers: int, seconds: float) -> None:
    """Module-level wrapper of `EnginePool.reserve_interactive` on the shared pool: called with
    every request of a live game (Phase 288 D-16)."""
    if _pool is not None:
        _pool.reserve_interactive(workers, seconds)
