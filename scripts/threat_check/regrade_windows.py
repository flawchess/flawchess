"""Regrade the stored Threat Check windows after a rule round (SEED-261220-e4v).

A rules version bump leaves every unserved window stale: the app no longer serves it. Before this
script the app deleted those windows and `fill_pool.py` built the pool anew, 78 minutes of engine
time for the same key in 299 of 300 questions. This script grades the stored windows again by the
rules of THIS checkout, from the engine answers stored with their questions, and asks a LOCAL
engine only for what those lack. Prod's CPU stays free.

Order after the deploy of a rule round (`bin/deploy.sh` has finished and the new app is live):
this script first, then `fill_pool.py` for what it dropped. An app still on the old rules would
delete what this script writes at its next preparation, as it deletes a fill's windows. A stale window still holds its anchor, so a fill before the regrade would build a second
pool beside the first (`fill_pool.py --execute` refuses while regradable windows wait).

What it does to a window (`app/services/threat_check_regrade.py`):
  regraded   no session holds it: key, lines and evidence written in place, current rules version
  deleted    no session holds it and it no longer stands: a question is no longer asked, the
             anchor no longer holds (then also recorded as rejected), or its game is gone
  confirmed  a session holds it and the new rules give the same key: only the rules version (and
             the evidence) change, so it is served again and the session's points do not move
  kept       the key differs or a question is no longer asked, and a session holds it (or it
             is of the current rules, `--backfill`): untouched, as before this script
  undecided  a search failed, or the window changed while it was graded: untouched, run again

`--backfill` also takes the windows of the CURRENT rules whose questions have no stored evidence
(everything prepared before 2026-12-20): they are searched once, and where the search arrives at
the stored key the evidence is stored, so the next rule round needs no engine for them. A key of
the current rules is never changed.

Without `--execute` it is a dry run: a read-only connection (`default_transaction_read_only`), no
engine, no writes. It grades from the stored evidence alone and prints what an executing run
would do; a window that needs a search counts as "needs the engine".

Maia (Phase 285): a threat question is asked only when its key is not engine-only and Maia gives
it at least the cut. The regrade judges every stored question by that, from the Maia policy
stored with it, and asks Maia in THIS process where none is stored: every window prepared before
Phase 285, so the first regrade after it is the Maia pass over the stock (one inference per
threat question, about 80 ms). A window with a question that is not asked is deleted, and an
anchor whose own question is the one is recorded as excluded by this rules version. Both modes
load the model and refuse to start without it: run with
`uv run --group maia-inference python scripts/threat_check/regrade_windows.py ...` (after
`bin/run_local.sh` or `uv sync --group maia-inference` the plain `uv run` has it too).

Guards, as in `fill_pool.py`: `--db prod --execute` refuses a checkout whose `app/` is not
`origin/production`'s (`--skip-deployed-check` overrides it), and any run refuses a database that
holds windows of a HIGHER rules version than this checkout.

Each window is its own transaction, so an interrupted run keeps what it wrote and a re-run goes
on (a regraded window is of the current rules and is not read again). A lost connection is
retried for a minute.

Exit codes: 0 done, 2 some windows are still undecided (run it again), 3 the engine answered no
search at all, 4 refused to start, 130 stopped by Ctrl-C, 1 a window raised an error (it is
named in the summary and left as it was; the other windows are done), a Maia inference raised
(its windows are left undecided) or any other failure.

Workers: `--workers` (default 4, at most 8) windows are graded at a time, each on a process of
its own (the grader's material search is pure Python, about a quarter of a second of CPU per
question, and would otherwise keep the whole run on one core), with as many connections (prod
`max_connections` is 50) and, with `--execute`, as many engines. For prod open the tunnel first:
`bin/prod_db_tunnel.sh watch`.

Usage:
    uv run python scripts/threat_check/regrade_windows.py --db dev
    uv run python scripts/threat_check/regrade_windows.py --db prod
    uv run python scripts/threat_check/regrade_windows.py --db prod --execute --workers 8
    uv run python scripts/threat_check/regrade_windows.py --db prod --execute --backfill \\
        --log-file temp/threat-check/regrade.log
"""

from __future__ import annotations

import argparse
import asyncio
import signal
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import Executor, ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Bootstrap project root so `app.*` imports resolve when running as a script.
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import db_url_for_target  # noqa: E402

# The window models carry FKs to games -> users -> oauth_accounts; register the whole chain so
# the statements compile (same reason as scripts/threat_check/fill_pool.py).
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401
from app.repositories import threat_check_repository as repo  # noqa: E402
from app.services.engine import EnginePool  # noqa: E402
from app.services.threat_check_asking import Asker, MaiaAsker  # noqa: E402
from app.services.threat_check_regrade import Outcome, Regrade, regrade_window  # noqa: E402
from app.services.threat_check_rules import (  # noqa: E402
    THREAT_REGRADE_FROM_VERSION,
    THREAT_RULES_VERSION,
)
from app.services.threat_search import SearchFn, pool_search  # noqa: E402
from scripts.threat_check.fill_pool import (  # noqa: E402
    DEFAULT_WORKERS,
    EXIT_ENGINE_FAILED,
    EXIT_OK,
    EXIT_REFUSED,
    EXIT_STOPPED,
    MAIA_MISSING,
    MAX_WORKERS,
    _Log,
    _retrying,
    checkout_label,
    deployed_code_problem,
    maia_started,
    newer_rules_in_db,
    schema_behind,
)

SessionMaker = async_sessionmaker[AsyncSession]

# Some windows are still undecided: a search failed, or the app changed them meanwhile.
EXIT_UNDECIDED: Final[int] = 2
# A window raised an error that is no lost connection. The run went on with the others.
EXIT_ERROR: Final[int] = 1
# A progress line after this many windows.
PROGRESS_EVERY: Final[int] = 100
# How many "deleted", "kept" and "undecided" windows are named in the log, with their reason.
MAX_NAMED: Final[int] = 40

_ORDER: Final[tuple[Outcome, ...]] = (
    "regraded",
    "confirmed",
    "kept",
    "deleted",
    "undecided",
    "gone",
)


@dataclass
class Tally:
    """What a run did, or (dry run) would do."""

    outcomes: Counter[Outcome] = field(default_factory=Counter)
    # Windows that were, or would be, written with a key that differs from the stored one.
    changed_windows: int = 0
    changed_questions: int = 0
    anchors_rejected: int = 0
    # Phase 285: anchors whose own question is not asked, recorded with the rules version.
    anchors_excluded: int = 0
    hits: int = 0
    misses: int = 0
    # Windows whose every search was answered from the stored evidence.
    from_evidence: int = 0
    named: list[str] = field(default_factory=list)
    # Windows whose regrade raised: left as they were, every one named.
    errors: list[str] = field(default_factory=list)
    stopped: bool = False

    @property
    def total(self) -> int:
        return sum(self.outcomes.values())

    def add(self, result: Regrade) -> None:
        self.outcomes[result.outcome] += 1
        self.hits += result.hits
        self.misses += result.misses
        self.anchors_rejected += result.anchor_rejected
        self.anchors_excluded += result.anchor_excluded
        if result.outcome not in ("undecided", "gone") and result.misses == 0:
            self.from_evidence += 1
        if result.changed_questions:
            self.changed_windows += 1
            self.changed_questions += result.changed_questions
        if result.reason and len(self.named) < MAX_NAMED:
            self.named.append(f"  window {result.window_id}: {result.outcome}, {result.reason}")

    @property
    def engine_dead(self) -> bool:
        """Searches were needed and not one window came through: a dead or starved engine."""
        return self.total > 0 and self.outcomes["undecided"] == self.total and self.misses > 0


@dataclass
class Stop:
    """Set by SIGINT / SIGTERM: windows not started yet are skipped, those being graded finish."""

    requested: bool = False

    def request(self) -> None:
        self.requested = True


async def regrade(
    *,
    session_maker: SessionMaker,
    search: SearchFn | None,
    asker: Asker,
    execute: bool,
    backfill: bool = False,
    workers: int = DEFAULT_WORKERS,
    limit: int | None = None,
    stop: Stop | None = None,
    executor: Executor | None = None,
    log: Callable[[str], None] = print,
) -> Tally:
    """Regrade the stale windows (and, with `backfill`, the current ones without evidence).
    `search` is the engine for what the stored evidence lacks; a dry run passes None. `asker`
    says which graded threat questions are asked (Phase 285); one for the whole run. `executor`
    runs the grader's CPU-bound Python (the script's process pool; None: threads). Tests pass a
    stub and their own session maker."""
    stop = stop or Stop()

    async def read_ids() -> list[int]:
        async with session_maker() as session:
            return await repo.regrade_window_ids(session, backfill=backfill)

    window_ids = (await _retrying(read_ids, log=log))[:limit]
    log(f"{len(window_ids)} windows to look at")
    tally = Tally()
    slots = asyncio.Semaphore(workers)

    async def one(window_id: int) -> None:
        async with slots:
            if stop.requested:
                tally.stopped = True
                return
            # Safe to repeat after a lost connection: a read, a grading, and one transaction
            # that checks under the row lock that the window is as it was read.
            try:
                result = await _retrying(
                    lambda: regrade_window(
                        session_maker,
                        window_id,
                        search=search,
                        write=execute,
                        asker=asker,
                        executor=executor,
                    ),
                    log=log,
                )
            except Exception as exc:  # noqa: BLE001 - one window must not end the run
                # Review of SEED-261220-e4v: the first error of any window (a deadlock with a
                # game being deleted, a malformed row) ended the whole run without a summary.
                # Its transaction is rolled back, so the window is as it was.
                tally.errors.append(f"  window {window_id}: {type(exc).__name__}: {exc}"[:300])
                result = Regrade(window_id, "undecided")
            tally.add(result)
            if tally.total % PROGRESS_EVERY == 0:
                log(f"  {tally.total} of {len(window_ids)}")

    await asyncio.gather(*(one(window_id) for window_id in window_ids))
    return tally


def _ignore_interrupt() -> None:
    """In a grading process: Ctrl-C reaches the whole process group, and the run is stopped by
    the main process (`Stop`), which lets the windows in hand finish. A grading process that died
    of it would break the pool under them."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def summary(tally: Tally, *, execute: bool) -> str:
    would = "" if execute else "would be "
    undecided = "undecided (run again)" if execute else "need the engine (--execute)"
    label = {
        "regraded": f"{would}regraded in place",
        "confirmed": f"{would}confirmed (a session holds them, same key)",
        "kept": "kept as they are (the key differs, or a question is not asked)",
        "deleted": f"{would}deleted",
        "undecided": undecided,
        "gone": "gone before they were read",
    }
    lines = [f"{tally.outcomes[o]:6d}  {label[o]}" for o in _ORDER if tally.outcomes[o]]
    lines.append(
        f"{tally.changed_windows:6d}  windows where the rules give another key than the stored "
        f"one ({tally.changed_questions} questions)"
    )
    lines.append(f"{tally.anchors_rejected:6d}  anchors {would}rejected")
    lines.append(
        f"{tally.anchors_excluded:6d}  anchors {would}recorded as excluded by rules version "
        f"{THREAT_RULES_VERSION} (their question is not asked)"
    )
    lines.append(
        f"{tally.from_evidence:6d}  windows graded from stored evidence alone; "
        f"searches answered from it: {tally.hits}, not: {tally.misses}"
    )
    if tally.errors:
        lines.append(f"{len(tally.errors):6d}  windows raised an error and were left as they were:")
    return "\n".join([*lines, *tally.errors, *tally.named])


def exit_code_for(tally: Tally, *, execute: bool, maia_failures: int = 0) -> int:
    if tally.stopped:
        return EXIT_STOPPED
    # Review fix (Phase 285): a dry run in which windows raised an error ended with exit 0.
    # Second review: an inference that raises is read as "no answer", so its windows are
    # undecided; without this the run ended as "need the engine" or "ENGINE FAILED".
    if tally.errors or maia_failures:
        return EXIT_ERROR
    if not execute:
        return EXIT_OK
    if tally.engine_dead:
        return EXIT_ENGINE_FAILED
    return EXIT_UNDECIDED if tally.outcomes["undecided"] else EXIT_OK


def _refusal(args: argparse.Namespace) -> str | None:
    """Why the run does not start, before any connection is opened."""
    if args.db == "prod" and args.execute and not args.skip_deployed_check:
        problem = deployed_code_problem()
        if problem is not None:
            return f"not the deployed code: {problem}. Nothing was written."
    return None


def _banner(args: argparse.Namespace, url: str) -> str:
    mode = "EXECUTE: writes keys, deletes windows" if args.execute else "dry run: read-only"
    target = make_url(url)
    unchecked = ", DEPLOYED CHECK SKIPPED" if args.db == "prod" and args.skip_deployed_check else ""
    backfill = ", with backfill" if args.backfill else ""
    return (
        f"regrade_windows --db {args.db} ({mode}), database {target.host}:{target.port}/"
        f"{target.database}, rules version {THREAT_RULES_VERSION} (regrades from "
        f"{THREAT_REGRADE_FROM_VERSION}), checkout {checkout_label()}{unchecked}{backfill}, "
        f"workers {args.workers}"
    )


async def run(args: argparse.Namespace) -> int:
    log = _Log(Path(args.log_file) if args.log_file else None)
    try:
        return await _run(args, log)
    finally:
        log.close()


async def _run(args: argparse.Namespace, log: _Log) -> int:
    refusal = _refusal(args)
    if refusal is not None:
        log(refusal)
        return EXIT_REFUSED
    execute: bool = args.execute
    # Phase 285: before any connection is opened. A dry run needs Maia too, or it could not say
    # which windows stand.
    if not await maia_started():
        log(MAIA_MISSING)
        return EXIT_REFUSED
    url = db_url_for_target(args.db)
    log(_banner(args, url))
    # A dry run cannot write: every transaction on its connections is read-only.
    connect_args = {} if execute else {"server_settings": {"default_transaction_read_only": "on"}}
    engine = create_async_engine(
        url,
        pool_size=args.workers,
        max_overflow=0,
        # A pooled connection the tunnel dropped is replaced when it is next used.
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    stop = Stop()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.request)
        except NotImplementedError:
            # Windows (Git Bash): no loop signal handlers. Every regraded window is committed.
            pass
    pool: EnginePool | None = None
    graders = ProcessPoolExecutor(max_workers=args.workers, initializer=_ignore_interrupt)
    started = time.monotonic()
    try:
        behind = await schema_behind(session_maker)
        if behind is not None:
            log(behind)
            return EXIT_REFUSED
        newer = await newer_rules_in_db(session_maker)
        if newer is not None:
            log(
                f"the database holds windows of rules version {newer}, this checkout is at "
                f"{THREAT_RULES_VERSION}: it is older than the app. Nothing was written."
            )
            return EXIT_REFUSED
        if execute:
            pool = EnginePool(size=args.workers)
            await pool.start()
        asker = MaiaAsker()
        tally = await regrade(
            session_maker=session_maker,
            search=pool_search(pool) if pool is not None else None,
            asker=asker,
            execute=execute,
            backfill=args.backfill,
            workers=args.workers,
            limit=args.limit,
            stop=stop,
            executor=graders,
            log=log,
        )
    finally:
        graders.shutdown(cancel_futures=True)
        if pool is not None:
            await pool.stop()
        await engine.dispose()
    log(summary(tally, execute=execute))
    log(
        f"Maia: {asker.inferences} inferences, {asker.stored_hits} questions judged from a stored "
        f"policy, {asker.excluded} questions not asked, {asker.unanswered} without an answer"
    )
    ending = " (stopped early)" if tally.stopped else ""
    if asker.failures:
        ending = f" (MAIA FAILED: {asker.failures} inferences raised, last: {asker.last_failure})"
    elif execute and tally.engine_dead:
        ending = " (ENGINE FAILED: no search was answered; nothing was written)"
    log(f"{time.monotonic() - started:.0f} s{ending}")
    return exit_code_for(tally, execute=execute, maia_failures=asker.failures)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--db", choices=["dev", "prod"], required=True)
    parser.add_argument(
        "--execute", action="store_true", help="search and write; without it the run is a dry run"
    )
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="also search the windows of the current rules that have no stored evidence",
    )
    parser.add_argument(
        "--workers", type=int, default=DEFAULT_WORKERS, choices=range(1, MAX_WORKERS + 1)
    )
    parser.add_argument("--limit", type=int, default=None, help="at most this many windows")
    parser.add_argument("--log-file", help="append every line the run prints to this file")
    parser.add_argument(
        "--skip-deployed-check",
        action="store_true",
        help="write to prod although app/ is not origin/production's (the keys may be wrong)",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(parse_args())))
