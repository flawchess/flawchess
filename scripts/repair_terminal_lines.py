"""Give last-move flaws their refutation line (Phase 274, incidents #23 and #24).

The refutation line of a flaw on the game's last move starts at the final row (the row
without a move). Two defects left it empty:

* #23: the analysis lanes never searched the final position of a lichess-eval game, so the
  final row got no pv, and tier 4 stored the allowed line as `[]` for good.
* #24: tier 4's board map (`_replay_board_at_ply`) lacked the final position, so it turned
  every NULL line starting there into `[]`, even when the final row held a pv (engine and
  lichess-eval games alike).

Both are fixed going forward in Phase 274. This script repairs the stored data, in two
passes over non-guest, completed games whose final board is not game-over:

    search  (#23) lichess-eval games whose last-move flaw has a NULL or `[]` allowed line and
            whose final row has no pv: search the final position unpinned at the live node
            budget (the final row has no best move), write the pv where it is still empty,
            NULL the `[]` lines.
    relink  (#24) any game whose last-move flaw has a `[]` allowed line while the final row
            already holds a pv that walks at least one legal move: NULL the line. No search.

Each write runs in one transaction under the per-game advisory lock the submit path takes,
re-checks its predicate there, and refreshes `games.blobs_completed_at`. Nothing else is
written: no eval, no best move, no flaw change (CONTEXT D-5). Tier 4 rebuilds the NULL
lines and re-derives their tactic tags in the same write, so no retag run follows. A rerun
only finds what is left (failed searches, new games).

Subcommands:
    census   Read-only counts of a pass's work list.
    repair   The repair. `--dry-run` searches but writes nothing; `--limit-games N` stops
             after N games. Writes a report under reports/terminal-line-repair/.

Rules:
    * Two DB connections at most (prod keeps max_connections=50).
    * Counts only in the output and the report: never a user id, a pv or a move.
    * The search pass runs on dev and prod only: the benchmark's homogenized lichess arm
      carries `lichess_evals_at` but already searched its terminals (CONTEXT D-3). The
      relink pass searches nothing and runs on the benchmark too (#24 hit it).

Usage:
    uv run python scripts/repair_terminal_lines.py census --db prod --pass search
    uv run python scripts/repair_terminal_lines.py repair --db prod --pass search --engines 16
    uv run python scripts/repair_terminal_lines.py repair --db prod --pass relink --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import chess
import sentry_sdk
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import db_url_for_target, settings  # noqa: E402
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401
from app.services.engine import PV_CAP_PLIES, EnginePool  # noqa: E402
from app.services.eval_apply import (  # noqa: E402
    _game_write_lock_key,
    _refresh_blobs_completed,
    _walk_pv_boards,
)
from scripts.repair_lease_skips import _null_line_sql  # noqa: E402
from scripts.repair_short_lines import (  # noqa: E402
    EXIT_GATE_TRIPPED,
    EXIT_OK,
    SEARCH_TIMEOUT_S,
    LineSearcher,
    _LOCK_SQL,
    replay_boards,
)

Pass = Literal["search", "relink"]
RepairDb = Literal["dev", "benchmark", "prod"]
# The search pass is refused here (see the module docstring).
SEARCH_PASS_REFUSED_DBS: frozenset[str] = frozenset({"benchmark"})

# ─── Constants ────────────────────────────────────────────────────────────────

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
REPORT_DIR: Path = REPO_ROOT / "reports" / "terminal-line-repair"

# Games planned per batch (one gather over the engine pool, no DB session open).
GAMES_PER_BATCH: int = 200
# Games written per transaction. Each holds the game's advisory lock until the commit.
GAMES_PER_WRITE_TX: int = 25
# Read, search and write run in sequence, so one connection is in use at a time; the
# second is headroom for the pool's pre-ping (prod keeps max_connections=50).
DB_CONNECTIONS: int = 2
LOCK_TIMEOUT_SQL = sa.text("SET LOCAL lock_timeout = '60s'")
# Postgres ends a session left idle in a transaction by a dropped tunnel after this long
# (the same guard as scripts/repair_lease_skips.py).
IDLE_IN_TRANSACTION_TIMEOUT_MS: int = 120_000
# The run reports a tripped gate when more searches than this share came back empty
# after the retry.
MAX_FAILED_SEARCH_SHARE: float = 0.02
# A walk of the start board plus at least one move: what tier 4 can turn into a line.
MIN_WALK_BOARDS: int = 2

# ─── SQL ──────────────────────────────────────────────────────────────────────

# A flaw whose allowed line starts at the game's final row: the row without a move that
# has no row after it (a mid-game row whose SAN failed at import also has no move).
_BASE_SCOPE_SQL = (
    " FROM game_flaws f"
    " JOIN games g ON g.id = f.game_id AND g.user_id = f.user_id"
    " JOIN users u ON u.id = g.user_id"
    " JOIN game_positions gp ON gp.user_id = f.user_id AND gp.game_id = f.game_id"
    "   AND gp.ply = f.ply + 1"
    " WHERE u.is_guest = false AND g.full_evals_completed_at IS NOT NULL"
    "   AND gp.move_san IS NULL"
    "   AND NOT EXISTS (SELECT 1 FROM game_positions nx WHERE nx.user_id = gp.user_id"
    "     AND nx.game_id = gp.game_id AND nx.ply > gp.ply)"
)
_PASS_SCOPE_SQL: dict[Pass, str] = {
    "search": (
        " AND g.lichess_evals_at IS NOT NULL AND COALESCE(gp.pv, '') = ''"
        " AND (f.allowed_pv_lines IS NULL OR f.allowed_pv_lines = CAST('{}' AS smallint[]))"
    ),
    "relink": (" AND COALESCE(gp.pv, '') <> '' AND f.allowed_pv_lines = CAST('{}' AS smallint[])"),
}


def _work_list_sql(pass_: Pass) -> sa.TextClause:
    return sa.text(
        "SELECT g.id AS game_id, g.user_id, g.pgn, gp.ply AS final_ply, gp.pv AS final_pv,"
        " array_agg(f.ply ORDER BY f.ply) AS flaw_plies,"
        " array_agg(f.ply ORDER BY f.ply)"
        "   FILTER (WHERE f.allowed_pv_lines = CAST('{}' AS smallint[])) AS empty_plies"
        + _BASE_SCOPE_SQL
        + _PASS_SCOPE_SQL[pass_]
        + " AND (CAST(:game_ids AS bigint[]) IS NULL OR g.id = ANY(CAST(:game_ids AS bigint[])))"
        " GROUP BY g.id, g.user_id, g.pgn, gp.ply, gp.pv ORDER BY g.id"
    )


def _census_sql(pass_: Pass) -> sa.TextClause:
    return sa.text(
        "SELECT count(DISTINCT g.id) AS games, count(*) AS flaws,"
        " count(*) FILTER (WHERE g.lichess_evals_at IS NOT NULL) AS flaws_lichess_eval,"
        " count(*) FILTER (WHERE f.allowed_pv_lines = CAST('{}' AS smallint[])) AS lines_empty,"
        " count(*) FILTER (WHERE f.allowed_pv_lines IS NULL) AS lines_null"
        + _BASE_SCOPE_SQL
        + _PASS_SCOPE_SQL[pass_]
    )


# Written only while the final row still has no pv and the game is still a lichess-eval
# game: a re-analysis that got there first wins.
_WRITE_PV_SQL = sa.text(
    "UPDATE game_positions gp SET pv = v.pv"
    " FROM unnest(CAST(:user_ids AS integer[]), CAST(:game_ids AS bigint[]),"
    "   CAST(:plies AS smallint[]), CAST(:pvs AS text[])) AS v(user_id, game_id, ply, pv),"
    " games g"
    " WHERE gp.user_id = v.user_id AND gp.game_id = v.game_id AND gp.ply = v.ply"
    "   AND gp.move_san IS NULL AND COALESCE(gp.pv, '') = ''"
    "   AND g.id = gp.game_id AND g.lichess_evals_at IS NOT NULL"
    " RETURNING gp.game_id"
)

# ─── Records ──────────────────────────────────────────────────────────────────


@dataclass
class GameWork:
    game_id: int
    user_id: int
    final_ply: int
    final_pv: str | None  # as read (relink pass)
    flaw_plies: list[int]
    empty_plies: list[int]  # flaws whose allowed line is `[]` (NULL ones need no change)
    board: chess.Board | None = None
    pv: str | None = None  # found by this run's search (search pass)


@dataclass
class RepairStats:
    """Run counters. Counts only."""

    games: int = 0
    flaws: int = 0
    unreplayable: int = 0  # PGN would not replay to the final row
    game_over: int = 0  # final board is checkmate / stalemate / draw: no line exists
    unwalkable: int = 0  # relink: stored final-row pv has no legal first move
    searched: int = 0
    failed_searches: int = 0  # nothing back after the retry
    pvs_written: int = 0
    concurrently_filled: int = 0  # final row got a pv (or left scope) before the write
    lines_nulled: int = 0  # `[]` allowed lines handed to tier 4

    def counters(self) -> dict[str, int]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


# ─── Steps ────────────────────────────────────────────────────────────────────


async def read_work_list(
    session_maker: async_sessionmaker[AsyncSession],
    pass_: Pass,
    game_ids: Sequence[int] | None,
) -> tuple[list[GameWork], dict[int, str]]:
    """The work list and each game's PGN (kept apart: the PGN is only replayed)."""
    async with session_maker() as session:
        rows = (
            await session.execute(
                _work_list_sql(pass_),
                {"game_ids": list(game_ids) if game_ids is not None else None},
            )
        ).all()
    works = [
        GameWork(
            game_id=int(r.game_id),
            user_id=int(r.user_id),
            final_ply=int(r.final_ply),
            final_pv=r.final_pv,
            flaw_plies=list(r.flaw_plies),
            empty_plies=list(r.empty_plies or []),
        )
        for r in rows
    ]
    return works, {int(r.game_id): str(r.pgn) for r in rows}


def plan(work: GameWork, pgn: str, pass_: Pass, stats: RepairStats) -> bool:
    """Replay the final board. False when the game has nothing to repair."""
    board = replay_boards(pgn, [work.final_ply]).get(work.final_ply)
    if board is None:
        stats.unreplayable += 1
        return False
    if board.is_game_over():
        stats.game_over += 1
        return False
    if pass_ == "relink" and len(_walk_pv_boards(board, work.final_pv, PV_CAP_PLIES)) < (
        MIN_WALK_BOARDS
    ):
        stats.unwalkable += 1
        return False
    work.board = board
    return True


async def search(searcher: LineSearcher, works: Sequence[GameWork], timeout_s: float) -> None:
    """One gather over the pool (no DB session open), then one retry of the empty ones."""

    async def _one(work: GameWork) -> None:
        assert work.board is not None
        _cp, _mate, _best, pv = await searcher.evaluate_nodes_with_pv(
            work.board, timeout_s=timeout_s
        )
        work.pv = pv or None

    await asyncio.gather(*(_one(w) for w in works))
    await asyncio.gather(*(_one(w) for w in works if w.pv is None))


async def _write_pvs(session: AsyncSession, works: Sequence[GameWork]) -> list[GameWork]:
    written_ids = {
        int(r.game_id)
        for r in await session.execute(
            _WRITE_PV_SQL,
            {
                "user_ids": [w.user_id for w in works],
                "game_ids": [w.game_id for w in works],
                "plies": [w.final_ply for w in works],
                "pvs": [w.pv for w in works],
            },
        )
    }
    return [w for w in works if w.game_id in written_ids]


async def _null_empty_lines(session: AsyncSession, works: Sequence[GameWork]) -> list[int]:
    """NULL the `[]` allowed lines whose node 0 (the final row) holds a pv now; the
    predicate is re-evaluated under the lock. Returns one game id per line NULLed."""
    keys = [(w, ply) for w in works for ply in w.empty_plies]
    if not keys:
        return []
    done = await session.execute(
        _null_line_sql("allowed_pv_lines", 1),
        {
            "user_ids": [w.user_id for w, _ in keys],
            "game_ids": [w.game_id for w, _ in keys],
            "plies": [ply for _, ply in keys],
        },
    )
    return [int(r.game_id) for r in done]


async def write(
    session_maker: async_sessionmaker[AsyncSession],
    works: Sequence[GameWork],
    pass_: Pass,
    stats: RepairStats,
) -> None:
    """One transaction: per-game locks in id order, the guarded pv write (search pass),
    then the `[]` lines go to tier 4."""
    async with session_maker() as session:
        await session.execute(LOCK_TIMEOUT_SQL)
        for work in sorted(works, key=lambda w: w.game_id):
            await session.execute(_LOCK_SQL, {"lock_key": _game_write_lock_key(work.game_id)})
        ready = list(works)
        if pass_ == "search":
            ready = await _write_pvs(session, works)
            stats.pvs_written += len(ready)
            stats.concurrently_filled += len(works) - len(ready)
        nulled = await _null_empty_lines(session, ready)
        stats.lines_nulled += len(nulled)
        refresh_ids = set(nulled) if pass_ == "relink" else {w.game_id for w in ready}
        for game_id in sorted(refresh_ids):
            await _refresh_blobs_completed(session, game_id)
        await session.commit()


async def process_batch(
    session_maker: async_sessionmaker[AsyncSession],
    searcher: LineSearcher | None,
    works: Sequence[GameWork],
    pgns: dict[int, str],
    stats: RepairStats,
    *,
    pass_: Pass,
    dry_run: bool,
    timeout_s: float,
) -> None:
    todo = [w for w in works if plan(w, pgns[w.game_id], pass_, stats)]
    if pass_ == "search":
        assert searcher is not None
        await search(searcher, todo, timeout_s)
        stats.searched += len(todo)
        found = [w for w in todo if w.pv is not None]
        stats.failed_searches += len(todo) - len(found)
        todo = found
    if dry_run:
        stats.pvs_written += len(todo) if pass_ == "search" else 0
        stats.lines_nulled += sum(len(w.empty_plies) for w in todo)
        return
    for start in range(0, len(todo), GAMES_PER_WRITE_TX):
        await write(session_maker, todo[start : start + GAMES_PER_WRITE_TX], pass_, stats)


# ─── Runs ─────────────────────────────────────────────────────────────────────


def _open_engine(db: RepairDb) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        db_url_for_target(db),
        pool_size=DB_CONNECTIONS,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={
            "server_settings": {
                "idle_in_transaction_session_timeout": str(IDLE_IN_TRANSACTION_TIMEOUT_MS)
            }
        },
    )
    print(f"Target: {engine.url.host}:{engine.url.port}/{engine.url.database} ({db})", flush=True)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def failed_share(stats: RepairStats) -> float:
    return stats.failed_searches / stats.searched if stats.searched else 0.0


def write_report(
    report_dir: Path, db: RepairDb, mode: str, stats: RepairStats, elapsed_s: float
) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")
    path = report_dir / f"repair-{mode}-{db}-{stamp}.md"
    share = failed_share(stats)
    lines = [
        f"# Terminal-line repair ({mode}, {db})",
        "",
        f"- finished: {stamp}, elapsed {elapsed_s:.0f} s",
        f"- failed-search share: {share:.4f} (gate: <= {MAX_FAILED_SEARCH_SHARE})"
        + (" **TRIPPED**" if share > MAX_FAILED_SEARCH_SHARE else ""),
        "",
        "| counter | value |",
        "|---|---|",
        *(f"| {k} | {v} |" for k, v in stats.counters().items()),
        "",
    ]
    path.write_text("\n".join(lines))
    return path


async def run_repair(
    *,
    db: RepairDb,
    pass_: Pass = "search",
    dry_run: bool = False,
    limit_games: int | None = None,
    engines: int | None = None,
    search_timeout_s: float = SEARCH_TIMEOUT_S,
    game_ids: Sequence[int] | None = None,
    session_maker: async_sessionmaker[AsyncSession] | None = None,
    pool: LineSearcher | None = None,
    report_dir: Path = REPORT_DIR,
    stats_out: RepairStats | None = None,
) -> int:
    """Returns EXIT_OK, or EXIT_GATE_TRIPPED when too many searches failed."""
    if pass_ == "search" and db in SEARCH_PASS_REFUSED_DBS:
        raise SystemExit(f"the search pass does not run on --db {db} (CONTEXT D-3)")
    if settings.SENTRY_DSN:
        sentry_sdk.init(dsn=settings.SENTRY_DSN, environment=settings.ENVIRONMENT)
    owned_engine = None
    if session_maker is None:
        owned_engine, session_maker = _open_engine(db)
    owned_pool: EnginePool | None = None
    searcher = pool
    if searcher is None and pass_ == "search":
        owned_pool = EnginePool(engines or os.cpu_count() or 1)
        await owned_pool.start()
        searcher = owned_pool
    stats = stats_out if stats_out is not None else RepairStats()
    started = time.monotonic()
    try:
        works, pgns = await read_work_list(session_maker, pass_, game_ids)
        works = works[:limit_games] if limit_games is not None else works
        stats.games = len(works)
        stats.flaws = sum(len(w.flaw_plies) for w in works)
        print(f"work list ({pass_}): {stats.games} games, {stats.flaws} flaws", flush=True)
        for start in range(0, len(works), GAMES_PER_BATCH):
            await process_batch(
                session_maker, searcher, works[start : start + GAMES_PER_BATCH], pgns, stats,
                pass_=pass_, dry_run=dry_run, timeout_s=search_timeout_s,
            )  # fmt: skip
            print(f"  {min(start + GAMES_PER_BATCH, len(works))}/{len(works)} games", flush=True)
    finally:
        if owned_pool is not None:
            await owned_pool.stop()
        if owned_engine is not None:
            await owned_engine.dispose()
    mode = f"{pass_}-{'dryrun' if dry_run else 'full'}"
    path = write_report(report_dir, db, mode, stats, time.monotonic() - started)
    print(f"report: {path}", flush=True)
    for key, value in stats.counters().items():
        print(f"  {key}: {value}", flush=True)
    return EXIT_GATE_TRIPPED if failed_share(stats) > MAX_FAILED_SEARCH_SHARE else EXIT_OK


async def run_census(*, db: RepairDb, pass_: Pass) -> dict[str, int]:
    engine, session_maker = _open_engine(db)
    try:
        async with session_maker() as session:
            row = (await session.execute(_census_sql(pass_))).one()
    finally:
        await engine.dispose()
    counts = {k: int(v) for k, v in row._mapping.items()}
    for key, value in counts.items():
        print(f"  {key}: {value}", flush=True)
    return counts


# ─── CLI ──────────────────────────────────────────────────────────────────────


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("census", "read-only counts"), ("repair", "repair one pass")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--db", choices=["dev", "benchmark", "prod"], required=True)
        p.add_argument("--pass", dest="pass_", choices=["search", "relink"], required=True)
        if name == "repair":
            p.add_argument("--dry-run", action="store_true", help="plan and search, write nothing")
            p.add_argument("--limit-games", type=int)
            p.add_argument("--engines", type=int)
            p.add_argument("--search-timeout-s", type=float, default=SEARCH_TIMEOUT_S)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "census":
        asyncio.run(run_census(db=args.db, pass_=args.pass_))
        return EXIT_OK
    return asyncio.run(
        run_repair(
            db=args.db,
            pass_=args.pass_,
            dry_run=args.dry_run,
            limit_games=args.limit_games,
            engines=args.engines,
            search_timeout_s=args.search_timeout_s,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
