"""Move entry evals to the post-move row (Phase 281, SEED-261202-e4n, DATA-GAPS #29/#30).

Until Phase 281 the import-time entry pass stored the eval of entry position P on row P;
every other writer stores it on row P-1 (post-move). The code now writes row P-1. This
operator script moves the rows the old code wrote. Idempotent: a second run changes 0
rows. One pass over the games by id, two populations:

Engine games without the full-eval stamp (`lichess_evals_at IS NULL AND
full_evals_completed_at IS NULL`, holding any eval). E = the game's entry plies
(`entry_specs`, ply 0 included), E-1 = the rows before them, F = the rows holding an
eval. The layout is read from F (CONTEXT D-15):
    shift         F within E and not within E-1: the old layout. Each row r of E and of
                  E-1 gets the old value of row r+1 if r+1 is an entry, else NULL; all
                  rows of a game in one UPDATE from values read under the lock, so
                  adjacent entries (20 and 21) do not overwrite each other. A ply-0
                  entry's value has no row and is dropped (D-03). A shift whose result
                  would not read as the new layout is cleared instead.
    already_new   F within E-1 and not within E: moved already, or written by the new
                  code. Untouched.
    undecidable   F within both (e.g. E = {20, 21}, only row 20 filled) or within
                  neither: rows F cleared, `evals_completed_at` set NULL, so the entry
                  pass redoes the game under the new code (D-15).
    half_finished F holds a row outside E and E-1: a full-pass round wrote some rows
                  (D-05). The entry rows and the rows before them are cleared and
                  `evals_completed_at` set NULL; the game stays in the full-pass queue,
                  whose next round rewrites every row. The other rows are kept: a game
                  with Path-B results and no evals would sit on canary n's judged line.
                  A half-finished game whose entry rows already read as the new layout
                  (the entry pass refilled it after a clear) is left alone.

Lichess-eval games (`lichess_evals_at IS NOT NULL`, stamped or not). The PGN decides,
per row (D-16): a row whose move carries a `%eval` is lichess's and never touched. On
the other rows the same evidence rule runs, with the hypotheses narrowed to the rows
the entry pass could write (old: entry rows whose move has no `%eval`; new: rows before
an entry whose move has no `%eval`):
    lichess_fixed       old layout: the shift rule above restricted to rows without a
                        `%eval`. Row P-1 held by lichess keeps its value and the entry
                        value on row P is dropped as a duplicate; row P-1 empty receives it.
    lichess_ambiguous   both hypotheses fit (adjacent entries): skipped and counted. The
                        state a fix leaves for adjacent entries reads like this, so
                        clearing it would undo the fix on the second run. A fix that
                        leaves this state re-queues the game, so the entry pass re-stamps
                        it under the new code.
    lichess_ambiguous_old  the same state in a game whose entry stamp is older than
                        `--old-code-until` (the moment the new code went live): only the
                        old code wrote it, so it is the old layout. Its rows are cleared
                        and the game re-queued, like lichess_mixed. A fixed or re-queued
                        game is re-stamped after the cutoff, so a second run skips it.
                        Prod only: on dev and the benchmark the first runs found no such
                        game, and a re-queue on the benchmark reaches armed games only.
    lichess_mixed       neither fits: the rows are cleared and `evals_completed_at` set
                        NULL; the entry pass fills the empty rows before the entries.
    lichess_engine_rows our engine rewrote the rows (benchmark homogenization): fewer
                        than LICHESS_MATCH_MIN of the `%eval` rows hold the PGN value.
                        Skipped: those games hold one convention already.
The ids of the lichess games written are appended to a file (D-16: their flaws are not
reclassified here; Deferred).

Safety (D-14): the full pass writes under `pg_advisory_xact_lock(_game_write_lock_key)`.
Each game is written in a transaction that takes the same lock, re-reads the stamps and
the rows and plans again; a game whose plan changed since the read is skipped and
counted (`changed_under_lock`). Small batches, so a submit waits milliseconds. Two
connections. `--shard K/N` keeps md5(id) % N == K (Git Bash safe, no Unix-only calls).

Usage (cwd at the main checkout for credentials):
    python scripts/move_entry_eval_rows.py --db dev --dry-run
    python scripts/move_entry_eval_rows.py --db dev
    python scripts/move_entry_eval_rows.py --db benchmark --shard 0/4
    python scripts/move_entry_eval_rows.py --db prod --old-code-until 2026-12-11T09:00:00+00:00
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import chess.pgn
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import db_url_for_target  # noqa: E402
from app.services.eval_apply import _game_write_lock_key  # noqa: E402
from app.services.eval_entry import entry_specs  # noqa: E402
from app.services.zobrist import PlyData, pgn_eval_columns  # noqa: E402
from scripts.repair_lease_skips import Shard, parse_shard  # noqa: E402

DEFAULT_BATCH_GAMES = 200
DEFAULT_WRITE_BATCH_GAMES = 20  # games per write transaction: the advisory locks held
DEADLOCK_RETRIES = 3
DEADLOCK_SQLSTATE = "40P01"
LICHESS_MATCH_MIN = 0.9  # share of `%eval` rows that must hold the PGN value
PROGRESS_EVERY_BATCHES = 25
DEFAULT_OUT_DIR = Path("temp/entry-eval-move")

Eval = tuple[int | None, int | None]
NO_EVAL: Eval = (None, None)
Layout = Literal["empty", "old", "new", "both", "neither"]
Bucket = Literal[
    "no_evals",
    "shift",
    "already_new",
    "undecidable",
    "half_finished",
    "half_finished_no_entry_rows",
    "half_finished_already_new",
    "lichess_clean",
    "lichess_fixed",
    "lichess_ambiguous",
    "lichess_ambiguous_old",
    "lichess_mixed",
    "lichess_engine_rows",
    "lichess_no_pgn_evals",
    "lichess_unparseable",
    "not_in_scope",
]
WRITE_BUCKETS: frozenset[str] = frozenset(
    {
        "shift",
        "undecidable",
        "half_finished",
        "lichess_fixed",
        "lichess_ambiguous_old",
        "lichess_mixed",
    }
)
LICHESS_WRITE_BUCKETS: frozenset[str] = frozenset(
    {"lichess_fixed", "lichess_ambiguous_old", "lichess_mixed"}
)


@dataclass(frozen=True)
class Row:
    phase: int | None
    endgame_class: int | None
    ev: Eval

    @property
    def filled(self) -> bool:
        return self.ev != NO_EVAL


@dataclass(frozen=True)
class GameState:
    game_id: int
    user_id: int
    lichess: bool
    full_stamped: bool
    pgn: str | None
    rows: Mapping[int, Row]
    evals_completed_at: datetime | None = None  # the entry stamp


@dataclass
class Plan:
    bucket: Bucket
    writes: dict[int, Eval] = field(default_factory=dict)  # ply -> new (eval_cp, eval_mate)
    requeue: bool = False  # set evals_completed_at NULL
    stray_rows: int = 0  # lichess rows without a %eval outside the entry rows, left alone


# ─── Pure planning ────────────────────────────────────────────────────────────


def _ply_data(ply: int, row: Row) -> PlyData:
    return {
        "ply": ply,
        "phase": row.phase if row.phase is not None else 0,
        "endgame_class": row.endgame_class,
        "eval_cp": None,
        "eval_mate": None,
        "white_hash": 0,
        "black_hash": 0,
        "full_hash": 0,
        "move_san": None,
        "clock_seconds": None,
        "piece_count": 0,
        "backrank_sparse": False,
        "mixedness": 0,
    }


def entry_plies(rows: Mapping[int, Row]) -> set[int]:
    return {s.ply for s in entry_specs([_ply_data(p, rows[p]) for p in sorted(rows)])}


def layout(filled: set[int], old_rows: set[int], new_rows: set[int]) -> Layout:
    """Which writer layout can have produced ``filled`` (rows an entry pass wrote).

    Old code wrote a subset of ``old_rows``, new code a subset of ``new_rows`` (subsets:
    an engine result can fail). Presence evidence only (D-15).
    """
    if not filled:
        return "empty"
    old_fits = filled <= old_rows
    new_fits = filled <= new_rows
    if old_fits and new_fits:
        return "both"
    if old_fits:
        return "old"
    if new_fits:
        return "new"
    return "neither"


def shift_writes(rows: Mapping[int, Row], written: set[int], held: set[int]) -> dict[int, Eval]:
    """New values of the rows an old-layout move touches, from the old values only.

    ``written`` are the rows the old entry pass filled (each holds the eval of its own
    position). Row r (r or r+1 in ``written``, r not ``held`` by lichess) gets the old
    value of row r+1 when r+1 was written, else NULL. Only changed rows are returned.
    """
    targets = written | {p - 1 for p in written if p >= 1 and (p - 1) not in held}
    writes: dict[int, Eval] = {}
    for r in sorted(targets):
        new = rows[r + 1].ev if (r + 1) in written else NO_EVAL
        current = rows[r].ev if r in rows else NO_EVAL
        if r in rows and new != current:
            writes[r] = new
    return writes


def _filled_after(rows: Mapping[int, Row], writes: Mapping[int, Eval]) -> set[int]:
    return {p for p, row in rows.items() if writes.get(p, row.ev) != NO_EVAL}


def _clear(plies: set[int], bucket: Bucket) -> Plan:
    return Plan(bucket, writes=dict.fromkeys(sorted(plies), NO_EVAL), requeue=True)


def plan_engine_game(rows: Mapping[int, Row]) -> Plan:
    filled = {p for p, row in rows.items() if row.filled}
    if not filled:
        return Plan("no_evals")
    entries = entry_plies(rows)
    before = {p - 1 for p in entries if p >= 1}
    entry_rows = filled & (entries | before)
    if filled - (entries | before):
        if not entry_rows:
            return Plan("half_finished_no_entry_rows")
        # Bug fix (review 2026-12-10): this branch had no "already moved" exit. A game it
        # cleared and re-queued keeps its other rows, so once the entry pass refilled the
        # rows before the entries, every later run cleared and re-queued it again and a
        # second run never read 0. New layout: done. Both layouts fit (adjacent entries,
        # one engine result failed): left to the full pass, which rewrites every row of
        # these games, rather than cleared on every run.
        if layout(entry_rows, entries, before) in ("new", "both"):
            return Plan("half_finished_already_new")
        return _clear(entry_rows, "half_finished")
    verdict = layout(filled, entries, before)
    if verdict == "new":
        return Plan("already_new")
    if verdict != "old":
        return _clear(filled, "undecidable")
    writes = shift_writes(rows, filled, held=set())
    if layout(_filled_after(rows, writes), entries, before) not in ("new", "empty"):
        return _clear(filled, "undecidable")
    return Plan("shift", writes=writes)


def pgn_move_evals(pgn: str) -> list[Eval | None] | None:
    """Per mainline move: its `%eval` as stored, or None when the move has none."""
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
    except ValueError, UnicodeDecodeError:
        return None
    if game is None:
        return None
    out: list[Eval | None] = []
    for node in game.mainline():
        pov = node.eval()
        out.append(None if pov is None else pgn_eval_columns(pov))
    return out


def plan_lichess_game(
    rows: Mapping[int, Row], pgn: str | None, *, stamped_by_old_code: bool = False
) -> Plan:
    """D-16 per row from the PGN. ``stamped_by_old_code``: the entry stamp predates the
    new code, so an ambiguous state is the old layout (lichess_ambiguous_old)."""
    move_evals = pgn_move_evals(pgn) if pgn else None
    if move_evals is None:
        return Plan("lichess_unparseable")
    held = {p for p, ev in enumerate(move_evals) if ev is not None}
    if not held:
        return Plan("lichess_no_pgn_evals")
    matches = sum(1 for p in held if p in rows and rows[p].ev == move_evals[p])
    if matches < LICHESS_MATCH_MIN * len(held):
        return Plan("lichess_engine_rows")

    entries = entry_plies(rows)
    before = {p - 1 for p in entries if p >= 1}
    unheld_filled = {p for p, row in rows.items() if row.filled and p not in held}
    filled = unheld_filled & (entries | before)
    stray = len(unheld_filled - filled)
    old_rows = {p for p in entries if p not in held}
    new_rows = {p for p in before if p not in held}
    verdict = layout(filled, old_rows, new_rows)
    if verdict in ("empty", "new"):
        return Plan("lichess_clean", stray_rows=stray)
    if verdict == "both":
        # Review fix (2026-12-10): skipping every ambiguous game left the old layout in
        # games only the old code wrote (prod dry run: 14, adjacent entries such as a
        # middlegame entry at 20 and an endgame island at 21). There the old reading is
        # the only one, so the rows are cleared and the entry pass redoes them.
        if stamped_by_old_code:
            plan = _clear(filled, "lichess_ambiguous_old")
            plan.stray_rows = stray
            return plan
        return Plan("lichess_ambiguous", stray_rows=stray)
    if verdict == "neither":
        plan = _clear(filled, "lichess_mixed")
        plan.stray_rows = stray
        return plan
    writes = shift_writes(rows, filled, held)
    after = _filled_after(rows, writes) - held
    after_layout = layout(after & (entries | before), old_rows, new_rows)
    if after_layout not in ("new", "empty", "both"):
        plan = _clear(filled, "lichess_mixed")
        plan.stray_rows = stray
        return plan
    # A fix that leaves the ambiguous state re-queues the game: the entry pass re-stamps
    # it under the new code, so a second run with --old-code-until does not read the
    # fixed rows as old (lichess_ambiguous_old) and clear them.
    return Plan("lichess_fixed", writes=writes, requeue=after_layout == "both", stray_rows=stray)


def plan_game(state: GameState, old_code_until: datetime | None = None) -> Plan:
    if state.lichess:
        stamped_by_old_code = (
            old_code_until is not None
            and state.evals_completed_at is not None
            and state.evals_completed_at < old_code_until
        )
        return plan_lichess_game(state.rows, state.pgn, stamped_by_old_code=stamped_by_old_code)
    if state.full_stamped:
        return Plan("not_in_scope")
    return plan_engine_game(state.rows)


# ─── DB ───────────────────────────────────────────────────────────────────────

_CANDIDATES_SQL = sa.text(
    """
    SELECT g.id, g.user_id, g.lichess_evals_at IS NOT NULL AS lichess,
           g.full_evals_completed_at IS NOT NULL AS full_stamped, g.evals_completed_at
    FROM games g
    WHERE g.id > :after
      AND (CAST(:only_ids AS bigint[]) IS NULL OR g.id = ANY(CAST(:only_ids AS bigint[])))
      AND (g.lichess_evals_at IS NOT NULL
           OR (g.full_evals_completed_at IS NULL
               AND EXISTS (SELECT 1 FROM game_positions gp
                           WHERE gp.user_id = g.user_id AND gp.game_id = g.id
                             AND (gp.eval_cp IS NOT NULL OR gp.eval_mate IS NOT NULL))))
    ORDER BY g.id
    LIMIT :n
    """
)
_PGN_SQL = sa.text("SELECT id, pgn FROM games WHERE id = ANY(CAST(:ids AS bigint[]))")
_ROWS_SQL = sa.text(
    "SELECT game_id, ply, phase, endgame_class, eval_cp, eval_mate FROM game_positions "
    "WHERE game_id = ANY(CAST(:ids AS bigint[]))"
)
_GAME_UNDER_LOCK_SQL = sa.text(
    "SELECT user_id, lichess_evals_at IS NOT NULL AS lichess, "
    "full_evals_completed_at IS NOT NULL AS full_stamped, evals_completed_at, "
    "CASE WHEN lichess_evals_at IS NOT NULL THEN pgn END AS pgn FROM games WHERE id = :id"
)
_WRITE_SQL = sa.text(
    """
    UPDATE game_positions gp SET eval_cp = v.cp, eval_mate = v.mate
    FROM unnest(CAST(:plies AS smallint[]), CAST(:cps AS integer[]), CAST(:mates AS integer[]))
         AS v(ply, cp, mate)
    WHERE gp.user_id = :user_id AND gp.game_id = :game_id AND gp.ply = v.ply
    """
)
_REQUEUE_SQL = sa.text("UPDATE games SET evals_completed_at = NULL WHERE id = :id")


def _rows_by_game(result_rows: Sequence[sa.Row]) -> dict[int, dict[int, Row]]:
    out: dict[int, dict[int, Row]] = {}
    for gid, ply, phase, ec, cp, mate in result_rows:
        out.setdefault(gid, {})[ply] = Row(phase, ec, (cp, mate))
    return out


async def _read_batch(
    session: AsyncSession, after: int, n: int, only_ids: Sequence[int] | None, shard: Shard
) -> tuple[int | None, list[GameState]]:
    """The next ``n`` candidates after id ``after``: (last candidate id, the shard's games).

    The shard is applied before the rows and PGNs are read, so shards split the read work."""
    games = (
        await session.execute(
            _CANDIDATES_SQL,
            {"after": after, "n": n, "only_ids": list(only_ids) if only_ids is not None else None},
        )
    ).all()
    if not games:
        return None, []
    kept = [g for g in games if shard.holds(g.id)]
    if not kept:
        return games[-1].id, []
    rows = _rows_by_game((await session.execute(_ROWS_SQL, {"ids": [g.id for g in kept]})).all())
    lichess_ids = [g.id for g in kept if g.lichess]
    pgns: dict[int, str] = {}
    if lichess_ids:
        pgns = dict((await session.execute(_PGN_SQL, {"ids": lichess_ids})).tuples().all())
    states = [
        GameState(
            g.id,
            g.user_id,
            g.lichess,
            g.full_stamped,
            pgns.get(g.id),
            rows.get(g.id, {}),
            g.evals_completed_at,
        )
        for g in kept
    ]
    return games[-1].id, states


async def _write_game(
    session: AsyncSession, state: GameState, plan: Plan, old_code_until: datetime | None
) -> str:
    """Lock, re-read, re-plan, write. Returns 'written' or 'changed_under_lock'."""
    await session.execute(
        sa.text("SELECT pg_advisory_xact_lock(:k)"), {"k": _game_write_lock_key(state.game_id)}
    )
    game = (await session.execute(_GAME_UNDER_LOCK_SQL, {"id": state.game_id})).one_or_none()
    if game is None:
        return "changed_under_lock"
    rows = _rows_by_game((await session.execute(_ROWS_SQL, {"ids": [state.game_id]})).all()).get(
        state.game_id, {}
    )
    fresh = plan_game(
        GameState(
            state.game_id,
            game.user_id,
            game.lichess,
            game.full_stamped,
            game.pgn,
            rows,
            game.evals_completed_at,
        ),
        old_code_until,
    )
    if (fresh.bucket, fresh.writes, fresh.requeue) != (plan.bucket, plan.writes, plan.requeue):
        return "changed_under_lock"
    plies = sorted(plan.writes)
    if plies:
        await session.execute(
            _WRITE_SQL,
            {
                "user_id": state.user_id,
                "game_id": state.game_id,
                "plies": plies,
                "cps": [plan.writes[p][0] for p in plies],
                "mates": [plan.writes[p][1] for p in plies],
            },
        )
    if plan.requeue:
        await session.execute(_REQUEUE_SQL, {"id": state.game_id})
    return "written"


def _is_deadlock(exc: DBAPIError) -> bool:
    orig = exc.orig
    code = getattr(orig, "sqlstate", None) or getattr(
        getattr(orig, "__cause__", None), "sqlstate", None
    )
    return code == DEADLOCK_SQLSTATE


async def _write_chunk(
    session_maker: async_sessionmaker[AsyncSession],
    chunk: list[tuple[GameState, Plan]],
    old_code_until: datetime | None,
) -> tuple[Counter[str], list[tuple[GameState, Plan]]]:
    """Write one chunk in one transaction. Returns the counts and the games written."""
    for attempt in range(DEADLOCK_RETRIES):
        outcome: Counter[str] = Counter()
        written: list[tuple[GameState, Plan]] = []
        try:
            async with session_maker() as session, session.begin():
                for state, plan in chunk:
                    result = await _write_game(session, state, plan, old_code_until)
                    outcome[result] += 1
                    if result == "written":
                        outcome["rows_written"] += len(plan.writes)
                        outcome["games_requeued"] += int(plan.requeue)
                        written.append((state, plan))
            return outcome, written
        except DBAPIError as exc:
            if not _is_deadlock(exc) or attempt == DEADLOCK_RETRIES - 1:
                raise
            await asyncio.sleep(0.1 * (attempt + 1))
    raise AssertionError("unreachable")


BeforeWriteHook = Callable[[list[int]], Awaitable[None]]


@dataclass
class RunResult:
    counts: Counter[str]
    lichess_written: list[int]
    last_id: int
    requeued: list[int] = field(default_factory=list)  # evals_completed_at set NULL

    def record(self, games: Sequence[tuple[GameState, Plan]]) -> None:
        self.lichess_written.extend(
            s.game_id for s, p in games if p.bucket in LICHESS_WRITE_BUCKETS
        )
        self.requeued.extend(s.game_id for s, p in games if p.requeue)


async def run(
    session_maker: async_sessionmaker[AsyncSession],
    *,
    dry_run: bool,
    shard: Shard = Shard(),
    batch_games: int = DEFAULT_BATCH_GAMES,
    write_batch_games: int = DEFAULT_WRITE_BATCH_GAMES,
    start_after_id: int = 0,
    only_ids: Sequence[int] | None = None,
    old_code_until: datetime | None = None,
    before_write: BeforeWriteHook | None = None,
    progress: Callable[[RunResult, float], None] | None = None,
) -> RunResult:
    """One pass over the candidates by id. ``old_code_until``: the moment the new code went
    live (lichess_ambiguous_old). ``before_write`` is a test seam: it runs after the read
    and planning of a batch, before any game of it is locked."""
    result = RunResult(Counter(), [], start_after_id)
    started = time.monotonic()
    batches = 0
    while True:
        async with session_maker() as session:
            last_id, states = await _read_batch(
                session, result.last_id, batch_games, only_ids, shard
            )
        if last_id is None:
            break
        result.last_id = last_id
        pending: list[tuple[GameState, Plan]] = []
        for state in states:
            plan = plan_game(state, old_code_until)
            result.counts[plan.bucket] += 1
            result.counts["games_scanned"] += 1
            result.counts["lichess_stray_rows"] += plan.stray_rows
            if plan.bucket in WRITE_BUCKETS and (plan.writes or plan.requeue):
                result.counts["rows_planned"] += len(plan.writes)
                pending.append((state, plan))
        if pending and not dry_run:
            if before_write is not None:
                await before_write([s.game_id for s, _ in pending])
            for i in range(0, len(pending), write_batch_games):
                chunk = pending[i : i + write_batch_games]
                outcome, written = await _write_chunk(session_maker, chunk, old_code_until)
                result.counts.update(outcome)
                result.record(written)
        elif dry_run:
            result.record(pending)
        batches += 1
        if progress is not None and batches % PROGRESS_EVERY_BATCHES == 0:
            progress(result, time.monotonic() - started)
    return result


def _print_progress(result: RunResult, elapsed: float) -> None:
    scanned = result.counts["games_scanned"]
    print(
        f"[{elapsed:7.0f}s] last_id={result.last_id} scanned={scanned} "
        f"({scanned / max(elapsed, 1e-9):.0f}/s) planned_rows={result.counts['rows_planned']} "
        f"written={result.counts['written']} changed_under_lock={result.counts['changed_under_lock']}",
        flush=True,
    )


def _aware_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("needs a UTC offset, e.g. 2026-12-11T09:00:00+00:00")
    return parsed


async def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--db", choices=["dev", "benchmark", "prod"], required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--shard", type=parse_shard, default=Shard())
    parser.add_argument("--batch-games", type=int, default=DEFAULT_BATCH_GAMES)
    parser.add_argument("--write-batch-games", type=int, default=DEFAULT_WRITE_BATCH_GAMES)
    parser.add_argument("--start-after-id", type=int, default=0)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument(
        "--old-code-until",
        type=_aware_datetime,
        default=None,
        help="ISO time with offset when the new code went live (prod: the deploy). Lichess "
        "games stamped before it with an ambiguous layout are the old layout.",
    )
    args = parser.parse_args()

    engine = create_async_engine(db_url_for_target(args.db), pool_size=2, max_overflow=0)
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    started_at = datetime.now(timezone.utc)
    try:
        result = await run(
            session_maker,
            dry_run=args.dry_run,
            shard=args.shard,
            batch_games=args.batch_games,
            write_batch_games=args.write_batch_games,
            start_after_id=args.start_after_id,
            old_code_until=args.old_code_until,
            progress=_print_progress,
        )
    finally:
        await engine.dispose()

    tag = f"{args.db}{args.shard.tag}{'-dryrun' if args.dry_run else ''}"
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stamp = started_at.strftime("%Y%m%dT%H%M%SZ")
    report = {
        "db": args.db,
        "dry_run": args.dry_run,
        "old_code_until": args.old_code_until.isoformat() if args.old_code_until else None,
        "shard": f"{args.shard.index}/{args.shard.count}",
        "started_at": started_at.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "last_id": result.last_id,
        "counts": dict(sorted(result.counts.items())),
    }
    (args.out_dir / f"report-{tag}-{stamp}.json").write_text(json.dumps(report, indent=2) + "\n")
    with (args.out_dir / f"d16-lichess-games-{tag}.txt").open("a") as fh:
        fh.writelines(f"{gid}\n" for gid in result.lichess_written)
    # Re-queued games need an entry pass that can claim them (on the benchmark only the
    # selected games): the list lets the operator check that.
    with (args.out_dir / f"requeued-games-{tag}.txt").open("a") as fh:
        fh.writelines(f"{gid}\n" for gid in result.requeued)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(_main())
