"""Repair the backlog left by the lease skip defect (Phase 271, SEED-261202-k8r).

Until release #536 (2026-12-02) the analysis lease omitted position Q whenever row Q-1
already held an eval. Row Q-1 of an entry ply holds an import-time eval of position Q-1
(no shift), so position Q was never searched: row Q kept a NULL best move and row Q-1 kept
the stale entry eval, which moved the flaw of the entry move onto the next move. A second
loss: pvs dropped on a re-lease left flaw lines as a permanent `[]`.

This operator script repairs engine games analysed since 2026-07-03 (CONTEXT D-04):
    1. search every skipped position (D-11: a row with a played move and no best move) at
       the live 1M-node budget; write the best move and the pv on its row and the eval on
       the row before it (post-move convention, D-08). Opening positions that the confirmed
       opening cache answers are filled from the cache, as the live pipeline does;
    2. re-classify the games whose evals changed, through `_classify_and_fill_oracle`;
    3. give every open flaw line (blob NULL or `[]`, D-12) whose node-0 row has no pv a pv,
       from a search pinned to the stored best move (Phase 252 D-01);
    4. NULL the `[]` lines whose node 0 got a pv, in the same transaction, so tier 4
       rebuilds them.
Retagging (`scripts/retag_flaws.py`) is a separate step after the run.

`--selector residue` (DATA-GAPS #28) repairs the skipped positions that step 1 cannot see.
Phase 252 (D-02) had given every NULL best move on a flaw line's node-0 row the line's
first move, which erased the D-11 marker on skipped positions whose `[]` line started at
ply <= DEDUP_MAX_PLY: row Q got a best move, row Q-1 kept the stale entry eval. The
residue selector picks position Q instead where row Q-1 is a phase or endgame-class
entry, Q <= RESIDUE_MAX_PLY, the move at Q is a flaw and row Q-1's eval is within
RESIDUE_MAX_EVAL_GAP_CP of row Q-2's (a fresh eval would differ unless the move was quiet).
Games completed before the forward fix only. Most selected rows are correct (quiet
moves), so a fresh eval within RESIDUE_MIN_EVAL_CHANGE_CP of the stored one is not written.
Rows holding a mate are not selected. Steps 2 to 4 are unchanged. Its work list,
cursor, repaired-row log and reports are separate files (`-residue` in the name).

Subcommands:
    census   Read-only SQL count over the whole work list: skipped positions, open lines,
             games, split at ply DEDUP_MAX_PLY, plus the P-4, P-5 and row-gap counts.
    repair   The repair. `--dry-run` searches and classifies but writes nothing; `--pilot`
             stops after ceil(1%) of the work list; a run without either continues from
             the cursor. Every run writes a report with each gate next to its threshold.
    check    D-19: `--snapshot` fingerprints a control sample of untouched games, `--verify`
             compares them again and re-searches a sample of repaired rows to prove the
             stored eval sits with the position AFTER the move.

Rules:
    * Guests and lichess-eval games are never selected (D-05); the scope is checked again
      under the write lock.
    * One-way repair, no undo log (D-07). State files under temp/lease-repair/ hold ids,
      plies, cursors and md5 fingerprints, never an eval, a pv or a best move.
    * A game is written only while its rows and flaws still equal what this run read
      (md5 fingerprint, re-read under the per-game advisory lock the submit path takes).
    * Two DB connections (prod keeps max_connections=50): one writes a batch while the
      other reads the next. Stop the worker on this box.
    * `--shard K/N` keeps the games with md5(id) % N == K, so two boxes can run disjoint
      parts; each shard has its own work list and cursor.
    * Runs under Git Bash on Windows: no Unix-only calls in the required path.

Usage:
    uv run python scripts/repair_lease_skips.py census --db prod
    uv run python scripts/repair_lease_skips.py repair --db prod --dry-run --sample 1000
    uv run python scripts/repair_lease_skips.py check --db prod --snapshot
    uv run python scripts/repair_lease_skips.py repair --db prod --pilot --engines 16
    uv run python scripts/repair_lease_skips.py check --db prod --verify
    uv run python scripts/repair_lease_skips.py repair --db prod --shard 0/2
    uv run python scripts/repair_lease_skips.py repair --db benchmark --scope lane --dry-run
    uv run python scripts/repair_lease_skips.py repair --db benchmark --scope lane-bullet
    uv run python scripts/repair_lease_skips.py census --db prod --selector residue
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import random
import signal
import statistics
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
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
from app.models.game import Game  # noqa: E402
from app.models.game_position import DEDUP_MAX_PLY, GamePosition  # noqa: E402
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401
from app.repositories.game_flaws_repository import _SEVERITY_INT  # noqa: E402
from app.services.engine import EnginePool  # noqa: E402
from app.services.eval_apply import (  # noqa: E402
    _classify_and_fill_oracle,
    _fetch_dedup_evals,
    _game_write_lock_key,
    _refresh_blobs_completed,
)
from app.services.flaws_service import classify_game_flaws  # noqa: E402
from scripts.repair_short_lines import (  # noqa: E402
    EXIT_GATE_TRIPPED,
    EXIT_OK,
    GATE_CHECK_EVERY_BATCHES,
    LANE_TRANCHES,
    PILOT_FRACTION,
    SCOPES,
    SEARCH_TIMEOUT_S,
    SECONDS_PER_DAY,
    DbHealth,
    DbTarget,
    GateResult,
    LineSearcher,
    Scope,
    _gate_summary,
    _health_gates,
    _LANE_FILTER_SQL,
    _LOCK_SQL,
    _read_state,
    _report_health_section,
    _sample_connections,
    _tripped,
    _write_state,
    pick_pin,
    replay_boards,
)

# ─── Constants ────────────────────────────────────────────────────────────────

REPO_ROOT: Path = Path(__file__).resolve().parent.parent
STATE_DIR: Path = REPO_ROOT / "temp" / "lease-repair"
REPORT_DIR: Path = REPO_ROOT / "reports" / "lease-repair"

# The defect shipped with release #239 on 2026-07-03 (seed, section "When"). Older engine
# games have NULL best moves only on a few opening-cache rows.
WINDOW_START: datetime = datetime(2026, 7, 3, tzinfo=timezone.utc)
# Release #536 went live then: every later game has position Q searched. The residue
# selector stops its work list here.
FORWARD_FIX_AT: datetime = datetime(2026, 12, 2, 23, 56, tzinfo=timezone.utc)
# Residue selector (DATA-GAPS #28): row Q-1 counts as possibly stale while its eval sits
# within this many cp of row Q-2's. A stale row holds the eval of position Q-1, which row
# Q-2 also describes, so the two agree up to engine noise; a correct row agrees only when
# the move at Q-1 was quiet. On prod 34.5% of the candidate rows matched before the fix,
# 25.2% after it.
RESIDUE_MAX_EVAL_GAP_CP: int = 15
# Phase 252 selector B covered `[]` lines with node 0 at ply <= DEDUP_MAX_PLY; past it the
# prod scan found no residue (2 marginal rows of 80, engine noise).
RESIDUE_MAX_PLY: int = DEDUP_MAX_PLY
# Most selected rows are correct already (the move was quiet). A fresh eval this close to the
# stored one is engine noise: writing it would only re-grade flaws near a threshold (and
# orphan their drill rows). Stale rows differ by the eval swing of the entry move; the prod
# scan counted only swings of 60 cp or more. A mate on either side is always written.
RESIDUE_MIN_EVAL_CHANGE_CP: int = 30

# Games read and searched per batch. Larger batches keep the engine pool busy: the two
# search phases of a batch each end with a short tail where some engines idle.
GAMES_PER_BATCH: int = 400
# Games written per transaction. Each holds the game's advisory lock until the commit.
GAMES_PER_WRITE_TX: int = 25
# Games counted per census query.
CENSUS_GAMES_PER_QUERY: int = 2000
# Default size of the random dry-run sample.
DEFAULT_DRY_RUN_SAMPLE: int = 1000

# D-07 stop conditions. A gate trips when its value is strictly outside the threshold.
# Searches that returned nothing after the in-batch retry.
MAX_FAILED_SEARCH_SHARE: float = 0.02
# Share of repaired middlegame-entry rows that carry a flaw afterwards. The normal rate is
# 14-15% of games (seed); judged only from MIN_ENTRY_SAMPLE repaired entries on.
MIN_ENTRY_FLAW_SHARE: float = 0.10
MAX_ENTRY_FLAW_SHARE: float = 0.20
MIN_ENTRY_SAMPLE: int = 200
# Measured throughput puts the remaining work beyond this many days.
MAX_REPAIR_DAYS: float = 14.0
IMMEDIATE_GATES: frozenset[str] = frozenset(
    {
        "row_count_mismatch",
        "classify_mismatch",
        "failed_batches",
        "connections",
        "commit_latency",
    }
)
# Share of candidate games skipped because they changed between the read and the write
# (or left the scope). A high share means the live system is working on the same games.
MAX_CONCURRENTLY_CHANGED_SHARE: float = 0.05
MIN_CONCURRENT_SAMPLE: int = 400
# One connection writes a batch while the other reads the next one (prod: max_connections=50).
DB_CONNECTIONS: int = 2
# A writer that cannot get its per-game advisory locks in this time fails the batch.
LOCK_TIMEOUT_SQL = sa.text("SET LOCAL lock_timeout = '60s'")
# A tunnel drop in the middle of a write transaction orphans it on prod: sshd on the server
# never notices the dead client, so the backend sits "idle in transaction" holding the
# batch's advisory locks indefinitely, and every relaunch then fails its first write on the
# 60 s lock timeout (2026-12-04 Windows run: DBAPIError on each restart). Postgres ends such
# a session after this long. A healthy write transaction is never idle for more than a
# second or two (its searches all finish before it opens).
IDLE_IN_TRANSACTION_TIMEOUT_MS: int = 120_000
# Characters of the driver's error message printed on a failed batch.
MAX_ERROR_DETAIL_CHARS: int = 200

# D-19 check. Rows re-searched, control games fingerprinted.
CHECK_SAMPLE_ROWS: int = 300
CONTROL_SAMPLE_GAMES: int = 2000
# The stored eval of a repaired row must sit within this median distance of a fresh eval of
# the position after the move (Stockfish is not reproducible run to run).
CHECK_MAX_MEDIAN_CP: float = 25.0
# Evals are compared on a clamped scale so one decided position cannot carry the median.
CHECK_CP_CLAMP: int = 1000
MIDDLEGAME_PHASE: int = 1

LineKind = Literal["missed", "allowed"]
BlobState = Literal["null", "empty", "set"]
Mode = Literal["dryrun", "pilot", "full"]
# skipped: D-11 rows (no best move); residue: DATA-GAPS #28 (see the module docstring).
Selector = Literal["skipped", "residue"]
# (line, blob column, node-0 offset from the flaw ply).
LINE_COLUMNS: tuple[tuple[LineKind, str, int], ...] = (
    ("missed", "missed_pv_lines", 0),
    ("allowed", "allowed_pv_lines", 1),
)
DedupMap = dict[int, tuple[int | None, int | None, str | None, str | None]]

# ─── Records ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class StoredFlaw:
    ply: int
    severity: int
    missed: BlobState
    allowed: BlobState

    def state(self, line: LineKind) -> BlobState:
        return self.missed if line == "missed" else self.allowed


@dataclass
class RowWrite:
    """What the repair writes on one game_positions row. Unset parts keep the stored value."""

    set_eval: bool = False
    eval_cp: int | None = None
    eval_mate: int | None = None
    best_move: str | None = None  # written only where the stored best move is NULL
    pv: str | None = None  # written only where the stored pv is empty


@dataclass
class GameWork:
    """One candidate game: what was read, and the plan that grows through the two phases."""

    game: Game
    positions: list[GamePosition]
    flaws: dict[int, StoredFlaw]
    fingerprint: str
    boards: dict[int, chess.Board] = field(default_factory=dict)
    writes: dict[int, RowWrite] = field(default_factory=dict)
    evals_changed: int = 0  # rows whose planned eval differs from the stored one
    # Predicted flaw set {ply: severity} after the repair; None = unchanged (not classified).
    new_flaws: dict[int, int] | None = None
    # (flaw ply, line) of stored `[]` lines whose node 0 gets a pv in this run.
    lines_to_null: list[tuple[int, LineKind]] = field(default_factory=list)

    @property
    def game_id(self) -> int:
        return int(self.game.id)

    def row(self, ply: int) -> GamePosition | None:
        if 0 <= ply < len(self.positions) and self.positions[ply].ply == ply:
            return self.positions[ply]
        return next((p for p in self.positions if p.ply == ply), None)

    def write(self, ply: int) -> RowWrite:
        return self.writes.setdefault(ply, RowWrite())


@dataclass(frozen=True)
class SearchJob:
    work: GameWork
    ply: int
    board: chess.Board
    pin: chess.Move | None
    kind: Literal["skipped", "node0"]
    write_eval: bool = False
    residue: bool = False  # the eval is written only beyond RESIDUE_MIN_EVAL_CHANGE_CP


@dataclass(frozen=True)
class SearchResult:
    job: SearchJob
    eval_cp: int | None
    eval_mate: int | None
    best_move: str | None
    pv: str | None


@dataclass
class RepairStats:
    """Run counters. Counts only: never a user id, an eval, a pv or a best move."""

    games_done: int = 0
    candidate_games: int = 0
    skipped_positions: int = 0  # D-11 rows selected
    skipped_ply_le_dedup: int = 0
    cache_filled: int = 0  # answered by the confirmed opening cache, no search
    cache_without_best_move: int = 0  # cache hit with no best move and no pv: searched
    residue_within_noise: int = 0  # residue: fresh eval within noise of the stored one, kept
    unreplayable: int = 0  # PGN would not replay to the wanted ply
    searched_skipped: int = 0
    searched_node0: int = 0
    failed_searches: int = 0  # nothing back after the in-batch retry
    eval_rows_written: int = 0
    eval_rows_changed: int = 0  # of those, the eval differs from the stored one
    best_moves_written: int = 0
    pvs_written: int = 0
    node0_needed: int = 0  # open lines whose node 0 has no pv
    node0_from_skipped: int = 0  # ... already covered by a skipped-position search
    node0_from_cache: int = 0
    node0_game_end: int = 0  # legitimately empty (D-12)
    node0_deferred: int = 0  # node 0 is a skipped position whose search failed: next pass
    pin_mismatch: int = 0  # pinned search whose pv does not start with the pin: not written
    games_reclassified: int = 0
    not_classifiable: int = 0  # classify_game_flaws returned no_engine_analysis
    flaws_added: int = 0
    flaws_removed: int = 0
    flaws_severity_changed: int = 0
    drill_rows_orphaned: int = 0  # drill_items rows on a removed flaw
    repaired_entries: int = 0  # repaired evals on a middlegame-entry row
    repaired_entry_flaws: int = 0  # ... that carry a flaw afterwards
    lines_nulled: int = 0  # `[]` lines handed to tier 4
    games_written: int = 0
    concurrently_changed: int = 0  # game changed between read and write: skipped
    row_count_mismatch: int = 0
    classify_mismatch: int = 0  # stored flaw set after the write differs from the prediction
    failed_batches: int = 0

    def counters(self) -> dict[str, int]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @property
    def searched(self) -> int:
        return self.searched_skipped + self.searched_node0


# ─── SQL ──────────────────────────────────────────────────────────────────────

_WORK_LIST_SQL = (
    "SELECT g.id FROM games g JOIN users u ON u.id = g.user_id"
    " WHERE u.is_guest = false AND g.lichess_evals_at IS NULL"
    " AND g.full_evals_completed_at >= CAST(:window_start AS timestamptz)"
    "{window_end}{lane_filter}"
    " ORDER BY g.played_at DESC NULLS LAST, g.id DESC"
)
_WINDOW_END_SQL = " AND g.full_evals_completed_at < CAST(:window_end AS timestamptz)"

# D-05 scope as a SQL fragment over `games g0` / `users u`. It is part of every read and of
# the fingerprint taken under the write lock, not only of the frozen work list: a game that
# left the scope after the freeze (the daily resweep clears the completion stamp of holed
# games) or an id from a stale list file has no fingerprint and is never written.
_SCOPE_SQL = (
    " AND u.is_guest = false AND g0.lichess_evals_at IS NULL"
    f" AND g0.full_evals_completed_at >= TIMESTAMPTZ '{WINDOW_START.isoformat()}'"
)
_GAMES_CTE = (
    "WITH g AS (SELECT g0.id, g0.user_id FROM games g0 JOIN users u ON u.id = g0.user_id"
    " WHERE g0.id = ANY(CAST(:game_ids AS bigint[]))" + _SCOPE_SQL + ")"
)
_GP_JOIN = "JOIN game_positions {a} ON {a}.user_id = {k}.user_id AND {a}.game_id = {k}.{id}"
# An open flaw line whose node-0 row is a played position without a pv.
_OPEN_LINES = (
    " FROM g JOIN game_flaws f ON f.user_id = g.user_id AND f.game_id = g.id"
    " CROSS JOIN LATERAL (VALUES (f.ply, f.missed_pv_lines), (f.ply + 1, f.allowed_pv_lines))"
    "   AS n(node0, blob) " + _GP_JOIN.format(a="gp", k="f", id="game_id") + " AND gp.ply = n.node0"
    " WHERE (n.blob IS NULL OR n.blob = CAST('{}' AS smallint[]))"
    "   AND COALESCE(gp.pv, '') = '' AND gp.move_san IS NOT NULL"
)

# Residue positions (DATA-GAPS #28) as (game_id, ply): position Q = q.ply, whose row Q-1 (e)
# is an entry with an eval close to row Q-2's (p), and whose move is a flaw. The same rule
# as `_residue_plies`, which decides; this only narrows the batch to candidate games.
_RESIDUE_ROWS = (
    " FROM g "
    + _GP_JOIN.format(a="e", k="g", id="id")
    + " JOIN game_positions p ON p.user_id = e.user_id AND p.game_id = e.game_id"
    "   AND p.ply = e.ply - 1"
    " JOIN game_positions q ON q.user_id = e.user_id AND q.game_id = e.game_id"
    "   AND q.ply = e.ply + 1"
    " WHERE (e.phase IS DISTINCT FROM p.phase OR e.endgame_class IS DISTINCT FROM p.endgame_class)"
    "   AND q.move_san IS NOT NULL AND q.ply <= CAST(:max_ply AS integer)"
    "   AND abs(e.eval_cp - p.eval_cp) <= CAST(:max_gap AS integer)"
    "   AND EXISTS (SELECT 1 FROM game_flaws f WHERE f.user_id = q.user_id"
    "     AND f.game_id = q.game_id AND f.ply = q.ply)"
)
_RESIDUE_CANDIDATE_GAMES_SQL = sa.text(_GAMES_CTE + " SELECT DISTINCT g.id" + _RESIDUE_ROWS)
_RESIDUE_CENSUS_SQL = sa.text(
    _GAMES_CTE + ", r AS (SELECT q.game_id, q.ply" + _RESIDUE_ROWS + ")"
    " SELECT (SELECT count(*) FROM g) AS games, (SELECT count(*) FROM r) AS positions,"
    " (SELECT count(DISTINCT game_id) FROM r) AS games_residue"
)
_RESIDUE_CENSUS_LABELS: dict[str, str] = {
    "games": "games in the work list",
    "games_residue": "games with a residue position (DATA-GAPS #28)",
    "positions": "residue positions (searches, less the opening-cache answers)",
}


def _residue_params() -> dict[str, int]:
    """Read at call time, so a test can move the ply limit."""
    return {"max_ply": RESIDUE_MAX_PLY, "max_gap": RESIDUE_MAX_EVAL_GAP_CP}


# Games of a batch that have a skipped position (D-11) or an open line without a pv (D-12).
_CANDIDATE_GAMES_SQL = sa.text(
    _GAMES_CTE
    + " SELECT g.id FROM g "
    + _GP_JOIN.format(a="gp", k="g", id="id")
    + " WHERE gp.best_move IS NULL AND gp.move_san IS NOT NULL"
    " UNION SELECT g.id" + _OPEN_LINES
)

_FLAWS_SQL = sa.text(
    "SELECT f.game_id, f.ply, f.severity,"
    " CASE WHEN f.missed_pv_lines IS NULL THEN 'null'"
    "      WHEN f.missed_pv_lines = CAST('{}' AS smallint[]) THEN 'empty' ELSE 'set' END AS missed,"
    " CASE WHEN f.allowed_pv_lines IS NULL THEN 'null'"
    "      WHEN f.allowed_pv_lines = CAST('{}' AS smallint[]) THEN 'empty' ELSE 'set' END AS allowed"
    " FROM game_flaws f JOIN games g ON g.id = f.game_id AND g.user_id = f.user_id"
    " WHERE f.game_id = ANY(CAST(:game_ids AS bigint[]))"
)

# concat_ws drops NULLs, so (cp 3, no mate) and (no cp, mate 3) would fingerprint alike:
# every nullable field is coalesced to text first.
_ROW_FP = (
    "concat_ws(':', gp.ply, COALESCE(CAST(gp.eval_cp AS text), '-'),"
    " COALESCE(CAST(gp.eval_mate AS text), '-'), COALESCE(gp.best_move, '-')"
)
_BLOB_STATE = "CASE WHEN f.{c} IS NULL THEN 'n' WHEN cardinality(f.{c}) = 0 THEN 'e' ELSE 's' END"
# md5 over everything the plan depends on: every row's eval, best move and pv, and every
# flaw's severity and line states. Re-read under the lock before the write. Only games in
# scope have one (see _SCOPE_SQL).
_FINGERPRINT_SQL = sa.text(
    "SELECT g0.id AS game_id, md5("
    " COALESCE((SELECT string_agg(" + _ROW_FP + ", md5(COALESCE(gp.pv, ''))), ',' ORDER BY gp.ply)"
    "  FROM game_positions gp WHERE gp.user_id = g0.user_id AND gp.game_id = g0.id), '')"
    " || '|' ||"
    " COALESCE((SELECT string_agg(concat_ws(':', f.ply, f.severity, "
    + _BLOB_STATE.format(c="missed_pv_lines")
    + ", "
    + _BLOB_STATE.format(c="allowed_pv_lines")
    + "), ',' ORDER BY f.ply)"
    "  FROM game_flaws f WHERE f.user_id = g0.user_id AND f.game_id = g0.id), '')) AS fp"
    " FROM games g0 JOIN users u ON u.id = g0.user_id"
    " WHERE g0.id = ANY(CAST(:game_ids AS bigint[]))" + _SCOPE_SQL
)

# Control fingerprint (D-19): only what this repair or a re-analysis changes. Tier 4 and
# the Maia backfill touch neither, so an untouched game must keep it.
_CONTROL_FINGERPRINT_SQL = sa.text(
    "SELECT g.id AS game_id, md5("
    " COALESCE((SELECT string_agg(" + _ROW_FP + "), ',' ORDER BY gp.ply)"
    "  FROM game_positions gp WHERE gp.user_id = g.user_id AND gp.game_id = g.id), '')"
    " || '|' ||"
    " COALESCE((SELECT string_agg(concat_ws(':', f.ply, f.severity), ',' ORDER BY f.ply)"
    "  FROM game_flaws f WHERE f.user_id = g.user_id AND f.game_id = g.id), '')) AS fp"
    " FROM games g WHERE g.id = ANY(CAST(:game_ids AS bigint[]))"
)

# Array binds keep the statement at a fixed parameter count. A part is written only where
# its flag says so; best move and pv additionally only where the stored value is empty.
_UPDATE_ROWS_SQL = sa.text(
    "UPDATE game_positions gp SET"
    " eval_cp = CASE WHEN v.set_eval THEN v.eval_cp ELSE gp.eval_cp END,"
    " eval_mate = CASE WHEN v.set_eval THEN v.eval_mate ELSE gp.eval_mate END,"
    " best_move = COALESCE(gp.best_move, v.best_move),"
    " pv = CASE WHEN COALESCE(gp.pv, '') = '' AND v.pv IS NOT NULL THEN v.pv ELSE gp.pv END"
    " FROM unnest("
    "   CAST(:user_ids AS integer[]), CAST(:game_ids AS bigint[]), CAST(:plies AS smallint[]),"
    "   CAST(:set_evals AS boolean[]), CAST(:eval_cps AS smallint[]),"
    "   CAST(:eval_mates AS smallint[]), CAST(:best_moves AS text[]), CAST(:pvs AS text[])"
    " ) AS v(user_id, game_id, ply, set_eval, eval_cp, eval_mate, best_move, pv)"
    " WHERE gp.user_id = v.user_id AND gp.game_id = v.game_id AND gp.ply = v.ply"
    " RETURNING gp.game_id, gp.ply"
)

_STORED_FLAW_SET_SQL = sa.text(
    "SELECT f.ply, f.severity FROM game_flaws f WHERE f.user_id = :user_id AND f.game_id = :game_id"
)

_DRILL_ORPHANS_SQL = sa.text(
    "SELECT count(*) FROM drill_items d JOIN unnest("
    "   CAST(:game_ids AS bigint[]), CAST(:plies AS integer[])) AS k(game_id, ply)"
    " ON d.game_id = k.game_id AND d.ply = k.ply"
)


def _null_line_sql(column: str, offset: int) -> sa.TextClause:
    """NULL one line column for explicit (user, game, flaw ply) keys,
    which puts the line back into the tier-4 lane. The predicate is re-evaluated: still empty,
    and node 0 now has a pv."""
    return sa.text(
        f"UPDATE game_flaws f SET {column} = NULL"
        " FROM unnest(CAST(:user_ids AS integer[]), CAST(:game_ids AS bigint[]),"
        "   CAST(:plies AS integer[])) AS k(user_id, game_id, ply), game_positions gp"
        " WHERE f.user_id = k.user_id AND f.game_id = k.game_id AND f.ply = k.ply"
        f" AND cardinality(f.{column}) = 0"
        " AND gp.user_id = f.user_id AND gp.game_id = f.game_id"
        f" AND gp.ply = f.ply + {offset} AND COALESCE(gp.pv, '') <> ''"
        " RETURNING f.game_id"
    )


# Census: one row of counts per query. `cached` = the confirmed opening cache answers the
# position (the repair fills it without a search); `entry_last` = P-4, the last played row
# is a phase or endgame-class entry; `gap` = the game's rows are not 0..max (review 1.3).
_CENSUS_SQL = sa.text(
    _GAMES_CTE + ", a AS (SELECT gp.game_id, gp.ply,"
    "   (gp.ply <= CAST(:dedup_max_ply AS integer) AND EXISTS (SELECT 1"
    "     FROM opening_position_eval o WHERE o.full_hash = gp.full_hash AND o.confirmed)) AS cached"
    " FROM g "
    + _GP_JOIN.format(a="gp", k="g", id="id")
    + " WHERE gp.best_move IS NULL AND gp.move_san IS NOT NULL),"
    " b AS (SELECT f.game_id, n.node0, n.blob IS NULL AS blob_null,"
    "   EXISTS (SELECT 1 FROM game_positions p WHERE p.user_id = f.user_id"
    "     AND p.game_id = f.game_id AND p.ply = n.node0 - 1 AND p.eval_mate IS NOT NULL) AS mate"
    + _OPEN_LINES
    + "),"
    " last AS (SELECT gp.game_id, max(gp.ply) AS last_ply, count(*) AS n_rows,"
    "   max(gp.ply) FILTER (WHERE gp.move_san IS NOT NULL) AS last_move_ply"
    " FROM g " + _GP_JOIN.format(a="gp", k="g", id="id") + " GROUP BY gp.game_id),"
    " p4 AS (SELECT l.game_id FROM last l JOIN g ON g.id = l.game_id"
    "   JOIN game_positions cur ON cur.user_id = g.user_id AND cur.game_id = g.id"
    "     AND cur.ply = l.last_move_ply"
    "   JOIN game_positions prev ON prev.user_id = g.user_id AND prev.game_id = g.id"
    "     AND prev.ply = l.last_move_ply - 1"
    "   WHERE cur.phase IS DISTINCT FROM prev.phase"
    "      OR cur.endgame_class IS DISTINCT FROM prev.endgame_class)"
    " SELECT"
    " (SELECT count(*) FROM g) AS games,"
    " (SELECT count(*) FROM a) AS skipped,"
    " (SELECT count(*) FROM a WHERE ply <= CAST(:dedup_max_ply AS integer)) AS skipped_le,"
    " (SELECT count(*) FROM a WHERE cached) AS skipped_cached,"
    " (SELECT count(DISTINCT game_id) FROM a) AS games_skipped,"
    " (SELECT count(*) FROM b) AS lines,"
    " (SELECT count(*) FROM b WHERE node0 <= CAST(:dedup_max_ply AS integer)) AS lines_le,"
    " (SELECT count(*) FROM b WHERE blob_null) AS lines_blob_null,"
    " (SELECT count(*) FROM b WHERE mate) AS lines_mate,"
    " (SELECT count(*) FROM (SELECT DISTINCT game_id, node0 FROM b"
    "    EXCEPT SELECT game_id, ply FROM a) x) AS node0_searches,"
    " (SELECT count(*) FROM a JOIN g ON g.id = a.game_id"
    "    JOIN game_positions p1 ON p1.user_id = g.user_id AND p1.game_id = g.id"
    "      AND p1.ply = a.ply - 1"
    "    JOIN game_positions p2 ON p2.user_id = g.user_id AND p2.game_id = g.id"
    "      AND p2.ply = a.ply - 2"
    "    WHERE NOT a.cached AND (p1.eval_cp IS NOT NULL OR p1.eval_mate IS NOT NULL)"
    "      AND p1.phase IS NOT DISTINCT FROM p2.phase"
    "      AND p1.endgame_class IS NOT DISTINCT FROM p2.endgame_class) AS overwrite_non_entry,"
    " (SELECT count(DISTINCT game_id) FROM b) AS games_lines,"
    " (SELECT count(*) FROM (SELECT game_id FROM a UNION SELECT game_id FROM b) x) AS games_any,"
    " (SELECT count(*) FROM p4) AS entry_last,"
    " (SELECT count(*) FROM last WHERE n_rows <> last_ply + 1) AS gap"
)

# ─── Work list, shard, state ──────────────────────────────────────────────────


@dataclass(frozen=True)
class Shard:
    index: int = 0
    count: int = 1

    @property
    def tag(self) -> str:
        return "" if self.count == 1 else f"-shard{self.index}of{self.count}"

    def holds(self, game_id: int) -> bool:
        """md5(id) % count, not a rank window: the membership of a game never depends on
        when or where the list was built (memory: benchmark DB is not static)."""
        if self.count == 1:
            return True
        digest = hashlib.md5(str(game_id).encode()).hexdigest()
        return int(digest, 16) % self.count == self.index


def parse_shard(text: str) -> Shard:
    index, _, count = text.partition("/")
    shard = Shard(int(index), int(count))
    if shard.count < 1 or not 0 <= shard.index < shard.count:
        raise argparse.ArgumentTypeError("--shard K/N needs 0 <= K < N")
    return shard


@dataclass(frozen=True)
class Target:
    db: DbTarget
    scope: Scope
    shard: Shard
    state_dir: Path
    selector: Selector = "skipped"

    @property
    def tag(self) -> str:
        """Names every state file and report. The skipped selector keeps the names of the
        2026-12 run, so its cursor and repaired-row log stay valid."""
        residue = "-residue" if self.selector == "residue" else ""
        return f"{self.db}-{self.scope}{self.shard.tag}{residue}"

    def path(self, kind: str, suffix: str = "json") -> Path:
        return self.state_dir / f"{self.tag}-{kind}.{suffix}"


async def build_work_list(session: AsyncSession, target: Target) -> list[int]:
    """Non-guest engine games completed since WINDOW_START (residue: and before
    FORWARD_FIX_AT), newest first, shard applied."""
    tranches = LANE_TRANCHES.get(target.scope)
    residue = target.selector == "residue"
    sql = sa.text(
        _WORK_LIST_SQL.format(
            window_end=_WINDOW_END_SQL if residue else "",
            lane_filter=_LANE_FILTER_SQL if tranches else "",
        )
    )
    params: dict[str, object] = {"window_start": WINDOW_START}
    if residue:
        params["window_end"] = FORWARD_FIX_AT
    if tranches:
        params["tranches"] = list(tranches)
    result = await session.execute(sql, params)
    return [gid for row in result if target.shard.holds(gid := int(row[0]))]


async def load_or_freeze_work_list(
    session_maker: async_sessionmaker[AsyncSession], target: Target
) -> list[int]:
    """The frozen work list: written at the first run of a (db, scope, shard), reused after.
    To refreeze, delete the list AND its cursor (the cursor names its list and a run stops
    on a mismatch); the selection is by row state, so a rebuilt list simply finds the games
    that still need work."""
    stored = _read_state(target.path("worklist"))
    if stored is not None:
        game_ids = stored["game_ids"]
        assert isinstance(game_ids, list)
        return game_ids
    async with session_maker() as session:
        game_ids = await build_work_list(session, target)
    _write_state(target.path("worklist"), {"game_ids": game_ids})
    return game_ids


class CursorMismatch(Exception):
    """The cursor belongs to another work list (the list was refrozen or edited)."""


def _work_list_digest(work_list: Sequence[int]) -> int:
    """60 bits of the list's md5 (the state files hold ints only)."""
    return int(hashlib.md5(",".join(map(str, work_list)).encode()).hexdigest()[:15], 16)


def _load_cursor(target: Target, work_list: Sequence[int]) -> int:
    """The index after the last committed batch. The cursor names its work list (review
    F5): after a refreeze the old index would silently skip the first games of the new
    list, so a mismatch stops the run; delete the cursor together with the list."""
    stored = _read_state(target.path("cursor"))
    if stored is None:
        return 0
    if stored.get("work_list") != _work_list_digest(work_list):
        raise CursorMismatch(
            f"{target.path('cursor')} belongs to another work list; delete it to start over"
        )
    index = stored["index"]
    assert isinstance(index, int)
    return index


def _append_repaired_rows(target: Target, rows: Sequence[tuple[int, int]]) -> None:
    """Append (game id, ply) of every row whose eval this run wrote: the D-19 sample frame.
    Ids and plies only."""
    if not rows:
        return
    path = target.path("repaired-rows", "txt")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.writelines(f"{game_id} {ply}\n" for game_id, ply in rows)


# ─── Read ─────────────────────────────────────────────────────────────────────


def _candidate_query(
    selector: Selector, game_ids: Sequence[int]
) -> tuple[sa.TextClause, dict[str, object]]:
    """The statement and binds that pick the candidate games of `game_ids`."""
    if selector == "residue":
        return _RESIDUE_CANDIDATE_GAMES_SQL, {"game_ids": list(game_ids), **_residue_params()}
    return _CANDIDATE_GAMES_SQL, {"game_ids": list(game_ids)}


async def _read_batch(
    session_maker: async_sessionmaker[AsyncSession],
    game_ids: Sequence[int],
    health: DbHealth,
    selector: Selector = "skipped",
) -> tuple[list[GameWork], DedupMap]:
    """One read session: candidate games with their rows, flaws and fingerprint, plus the
    confirmed opening-cache answers for their opening positions. Closed before searching."""
    async with session_maker() as session:
        if health.enabled:
            health.record_connections(await _sample_connections(session))
        found = await session.execute(*_candidate_query(selector, game_ids))
        candidates = sorted(int(r[0]) for r in found)
        if not candidates:
            return [], {}
        params = {"game_ids": candidates}
        games = (await session.scalars(sa.select(Game).where(Game.id.in_(candidates)))).all()
        positions: dict[int, list[GamePosition]] = {gid: [] for gid in candidates}
        rows = await session.scalars(
            sa.select(GamePosition)
            .where(GamePosition.game_id.in_(candidates))
            .order_by(GamePosition.game_id, GamePosition.ply)
        )
        owner = {int(g.id): int(g.user_id) for g in games}
        for row in rows:
            if owner.get(int(row.game_id)) == int(row.user_id):
                positions[int(row.game_id)].append(row)
        flaws: dict[int, dict[int, StoredFlaw]] = {gid: {} for gid in candidates}
        for r in await session.execute(_FLAWS_SQL, params):
            flaws[int(r.game_id)][int(r.ply)] = StoredFlaw(
                int(r.ply), int(r.severity), r.missed, r.allowed
            )
        prints = {
            int(r.game_id): str(r.fp) for r in await session.execute(_FINGERPRINT_SQL, params)
        }
        hashes = sorted(
            {
                int(p.full_hash)
                for rows_ in positions.values()
                for p in rows_
                if p.ply <= DEDUP_MAX_PLY
            }
        )
        dedup = await _fetch_dedup_evals(session, hashes)
        # Detach: the plan mutates these objects in memory and must never flush them.
        session.expunge_all()
    works = [
        GameWork(g, positions[int(g.id)], flaws[int(g.id)], prints[int(g.id)])
        for g in sorted(games, key=lambda g: int(g.id))
        if int(g.id) in prints
    ]
    return works, dedup


# ─── Plan, phase 1: skipped positions ─────────────────────────────────────────


def _legal_uci(board: chess.Board, uci: str | None) -> str | None:
    move = pick_pin(board, uci)
    return move.uci() if move is not None else None


def _cache_answer(
    row: GamePosition, board: chess.Board, dedup: DedupMap
) -> tuple[int | None, int | None, str | None, str | None] | None:
    """The confirmed opening cache's answer for this position, or None when it has none.

    Mirrors `_resolve_full_eval`: opening region only, keyed by the position's hash. A
    cache row without a best move still names one through its pv (Phase 271 P-5)."""
    if row.ply > DEDUP_MAX_PLY or int(row.full_hash) not in dedup:
        return None
    eval_cp, eval_mate, best_move, pv = dedup[int(row.full_hash)]
    best = _legal_uci(board, best_move) or _legal_uci(board, pv.split()[0] if pv else None)
    if pv and best != pv.split()[0]:
        pv = None  # a pv that does not start with the best move is not written
    return eval_cp, eval_mate, best, pv


def _set_eval(work: GameWork, ply: int, eval_cp: int | None, eval_mate: int | None) -> bool:
    """Plan the eval of row `ply` (the eval of position ply + 1). Returns True when it
    differs from the stored one. A (None, None) answer never overwrites anything."""
    row = work.row(ply)
    if row is None or (eval_cp is None and eval_mate is None):
        return False
    write = work.write(ply)
    write.set_eval, write.eval_cp, write.eval_mate = True, eval_cp, eval_mate
    changed = (row.eval_cp, row.eval_mate) != (eval_cp, eval_mate)
    row.eval_cp, row.eval_mate = eval_cp, eval_mate
    return changed


def _set_line(work: GameWork, ply: int, best_move: str | None, pv: str | None) -> None:
    """Plan the best move and pv of row `ply`; each only where the stored value is empty."""
    row = work.row(ply)
    if row is None:
        return
    write = work.write(ply)
    if row.best_move is None and best_move is not None:
        write.best_move = row.best_move = best_move
    # A pv that does not start with the row's best move (a kept stored one, review of #28)
    # would give tier 4 a line that contradicts it: not written.
    if not row.pv and pv and pv.split()[0] == row.best_move:
        write.pv = row.pv = pv


def _beyond_noise(row: GamePosition, eval_cp: int | None, eval_mate: int | None) -> bool:
    """Residue: is the fresh eval far enough from the stored one to be written?"""
    if eval_mate is not None or row.eval_mate is not None or row.eval_cp is None:
        return (row.eval_cp, row.eval_mate) != (eval_cp, eval_mate)
    return eval_cp is not None and abs(eval_cp - row.eval_cp) >= RESIDUE_MIN_EVAL_CHANGE_CP


def _plan_eval(
    work: GameWork,
    ply: int,
    eval_cp: int | None,
    eval_mate: int | None,
    residue: bool,
    stats: RepairStats,
) -> None:
    """Plan the eval of row `ply`; the residue selector keeps a stored eval within noise."""
    row = work.row(ply)
    if residue and row is not None and not _beyond_noise(row, eval_cp, eval_mate):
        stats.residue_within_noise += 1
        return
    work.evals_changed += _set_eval(work, ply, eval_cp, eval_mate)


def _residue_plies(work: GameWork) -> set[int]:
    """DATA-GAPS #28 positions Q of one game (rule in the module docstring; the SQL
    `_RESIDUE_ROWS` mirrors it to find the candidate games)."""
    wanted: set[int] = set()
    for q in work.flaws:
        row_q, entry, before = work.row(q), work.row(q - 1), work.row(q - 2)
        if row_q is None or entry is None or before is None or row_q.move_san is None:
            continue
        if q > RESIDUE_MAX_PLY or entry.eval_cp is None or before.eval_cp is None:
            continue
        is_entry = (entry.phase, entry.endgame_class) != (before.phase, before.endgame_class)
        if is_entry and abs(entry.eval_cp - before.eval_cp) <= RESIDUE_MAX_EVAL_GAP_CP:
            wanted.add(q)
    return wanted


def plan_skipped(
    work: GameWork, dedup: DedupMap, stats: RepairStats, selector: Selector = "skipped"
) -> list[SearchJob]:
    """Phase 1 for one game: cache answers are applied, the rest become search jobs."""
    residue = selector == "residue"
    if residue:
        wanted = _residue_plies(work)
    else:
        wanted = {p.ply for p in work.positions if p.best_move is None and p.move_san is not None}
    stats.skipped_positions += len(wanted)
    stats.skipped_ply_le_dedup += sum(1 for ply in wanted if ply <= DEDUP_MAX_PLY)
    # Boards for every row: phase 2 needs the node-0 boards of flaws not known yet.
    work.boards = replay_boards(str(work.game.pgn), {p.ply for p in work.positions})
    jobs: list[SearchJob] = []
    for ply in sorted(wanted):
        row, board = work.row(ply), work.boards.get(ply)
        if row is None or board is None or board.is_game_over():
            stats.unreplayable += 1
            continue
        cached = _cache_answer(row, board, dedup)
        if cached is None:
            jobs.append(
                SearchJob(work, ply, board, None, "skipped", write_eval=True, residue=residue)
            )
            continue
        eval_cp, eval_mate, best, pv = cached
        _plan_eval(work, ply - 1, eval_cp, eval_mate, residue, stats)
        if best is None:
            stats.cache_without_best_move += 1
            jobs.append(SearchJob(work, ply, board, None, "skipped", write_eval=False))
        else:
            stats.cache_filled += 1
            _set_line(work, ply, best, pv)
    return jobs


def apply_skipped_result(result: SearchResult, stats: RepairStats) -> None:
    """One search yields the eval of position Q, its best move and its pv. All three are
    needed: a result without a best move leaves the row selectable for a later run."""
    job = result.job
    has_eval = result.eval_cp is not None or result.eval_mate is not None
    best = _legal_uci(job.board, result.best_move)
    if best is None or not has_eval:
        stats.failed_searches += 1
        return
    if job.write_eval:
        _plan_eval(job.work, job.ply - 1, result.eval_cp, result.eval_mate, job.residue, stats)
    _set_line(job.work, job.ply, best, result.pv)


# ─── Plan, phase 2: classify and node-0 lines ─────────────────────────────────


def classify(work: GameWork, stats: RepairStats) -> None:
    """Predict the flaw set from the planned evals (in memory, the stored rows untouched)."""
    if not work.evals_changed:
        return
    result = classify_game_flaws(work.game, work.positions, blobs_pending=True)
    if not isinstance(result, list):
        stats.not_classifiable += 1
        return
    # game_flaws stores mistakes and blunders only (inaccuracies are never rows).
    work.new_flaws = {
        int(f["ply"]): _SEVERITY_INT[f["severity"]]
        for f in result
        if f["severity"] in _SEVERITY_INT
    }
    old = work.flaws
    stats.flaws_added += len(work.new_flaws.keys() - old.keys())
    stats.flaws_removed += len(old.keys() - work.new_flaws.keys())
    stats.flaws_severity_changed += sum(
        1 for ply, sev in work.new_flaws.items() if ply in old and old[ply].severity != sev
    )


def count_entry(work: GameWork, stats: RepairStats) -> None:
    """D-07 gate input: a repaired eval on the middlegame-entry row, and whether that
    move is a flaw afterwards."""
    entry = next((p.ply for p in work.positions if p.phase == MIDDLEGAME_PHASE), None)
    if entry is None or entry not in work.writes or not work.writes[entry].set_eval:
        return
    stats.repaired_entries += 1
    flaws = work.new_flaws if work.new_flaws is not None else work.flaws
    if entry in flaws:
        stats.repaired_entry_flaws += 1


def _open_lines(work: GameWork) -> list[tuple[int, LineKind, int, BlobState]]:
    """(flaw ply, line, node-0 ply, stored state) of every open line of the predicted flaw
    set. A new flaw has no row yet: both its lines are open (NULL)."""
    plies = work.new_flaws.keys() if work.new_flaws is not None else work.flaws.keys()
    lines: list[tuple[int, LineKind, int, BlobState]] = []
    for ply in sorted(plies):
        stored = work.flaws.get(ply)
        for line, _column, offset in LINE_COLUMNS:
            state: BlobState = stored.state(line) if stored is not None else "null"
            if state != "set":
                lines.append((ply, line, ply + offset, state))
    return lines


def _node0_searchable(work: GameWork, node0: int) -> chess.Board | None:
    """The node-0 board when the line can exist (D-12): a played position that does not
    end the game. A position scored as a mate is searched like any other: the live code
    has no mate rule (it writes `[]` only for a missing board or a pv that walks fewer
    than 2 nodes), and tier 4 decides that again once the pv is there (review F3)."""
    row, board = work.row(node0), work.boards.get(node0)
    if row is None or board is None or row.move_san is None:
        return None
    return None if board.is_game_over() else board


def plan_node0(work: GameWork, dedup: DedupMap, stats: RepairStats) -> list[SearchJob]:
    """Phase 2 for one game: every open line whose node-0 row has no pv gets one, from the
    phase-1 search, the opening cache or a search pinned to the stored best move."""
    jobs: dict[int, SearchJob] = {}
    for flaw_ply, line, node0, state in _open_lines(work):
        row = work.row(node0)
        if row is None:
            continue
        had_pv_before = node0 not in work.writes or work.writes[node0].pv is None
        if row.pv and had_pv_before:
            continue  # the stored pv is there: nothing to repair
        stats.node0_needed += 1
        if row.pv:
            stats.node0_from_skipped += 1
        else:
            board = _node0_searchable(work, node0)
            if board is None:
                stats.node0_game_end += 1
                continue
            if row.best_move is None:
                # Review F1: node 0 is a skipped position whose phase-1 search failed. A
                # node-0 search would write its best move and pv without the eval on the
                # row before, and D-11 (rows without a best move) could never find the
                # stale eval again. Leave the row whole for a later pass.
                stats.node0_deferred += 1
                continue
            cached = _cache_answer(row, board, dedup)
            pin = pick_pin(board, row.best_move)
            if cached is not None and cached[3] and (pin is None or cached[2] == pin.uci()):
                stats.node0_from_cache += 1
                _set_line(work, node0, cached[2], cached[3])
            else:
                jobs.setdefault(node0, SearchJob(work, node0, board, pin, "node0"))
        if state == "empty":
            work.lines_to_null.append((flaw_ply, line))
    return list(jobs.values())


def apply_node0_result(result: SearchResult, stats: RepairStats) -> None:
    job = result.job
    if not result.pv:
        stats.failed_searches += 1
        return
    first = result.pv.split()[0]
    if job.pin is not None and first != job.pin.uci():
        stats.pin_mismatch += 1  # the engine dropped the pin and searched freely
        return
    _set_line(job.work, job.ply, _legal_uci(job.board, first), result.pv)


def drop_unfilled_lines(work: GameWork) -> None:
    """Keep only the `[]` lines whose node 0 has a pv now (a failed search leaves it out)."""
    kept = []
    for flaw_ply, line in work.lines_to_null:
        offset = 0 if line == "missed" else 1
        row = work.row(flaw_ply + offset)
        if row is not None and row.pv:
            kept.append((flaw_ply, line))
    work.lines_to_null = kept


# ─── Search ───────────────────────────────────────────────────────────────────


async def _search_one(searcher: LineSearcher, job: SearchJob, timeout_s: float) -> SearchResult:
    cp, mate, best, pv = await searcher.evaluate_nodes_with_pv(
        job.board, timeout_s=timeout_s, root_moves=[job.pin] if job.pin is not None else None
    )
    return SearchResult(job, cp, mate, best, pv)


async def search_jobs(
    searcher: LineSearcher, jobs: Sequence[SearchJob], timeout_s: float
) -> list[SearchResult]:
    """One gather over the engine pool (no DB session is open), then one retry of the
    jobs that came back empty (a timeout on a loaded box is not a failure yet)."""
    results = list(await asyncio.gather(*(_search_one(searcher, j, timeout_s) for j in jobs)))
    empty = [i for i, r in enumerate(results) if not r.pv]
    retried = await asyncio.gather(*(_search_one(searcher, jobs[i], timeout_s) for i in empty))
    for i, result in zip(empty, retried):
        results[i] = result
    return results


# ─── Write ────────────────────────────────────────────────────────────────────


def _row_params(works: Sequence[GameWork]) -> dict[str, list[object]]:
    params: dict[str, list[object]] = {
        key: []
        for key in (
            "user_ids", "game_ids", "plies", "set_evals", "eval_cps", "eval_mates",
            "best_moves", "pvs",
        )
    }  # fmt: skip
    for work in works:
        for ply, write in sorted(work.writes.items()):
            params["user_ids"].append(int(work.game.user_id))
            params["game_ids"].append(work.game_id)
            params["plies"].append(ply)
            params["set_evals"].append(write.set_eval)
            params["eval_cps"].append(write.eval_cp)
            params["eval_mates"].append(write.eval_mate)
            params["best_moves"].append(write.best_move)
            params["pvs"].append(write.pv)
    return params


class RowCountMismatch(Exception):
    """The UPDATE touched a different number of rows than planned: roll back and stop."""


class ClassifyMismatch(Exception):
    """The stored flaw set after the write differs from the prediction: roll back and stop."""


async def _reclassify(session: AsyncSession, work: GameWork, stats: RepairStats) -> None:
    """Step 2: the live reclassifier (blob-preserving diff/upsert), then proof that the
    stored flaw set is the one the plan predicted and built its lines on."""
    assert work.new_flaws is not None
    await _classify_and_fill_oracle(
        session, work.game_id, {}, flaw_pv_blobs=None, blobs_pending=True
    )
    stored = await session.execute(
        _STORED_FLAW_SET_SQL, {"user_id": int(work.game.user_id), "game_id": work.game_id}
    )
    if {int(r.ply): int(r.severity) for r in stored} != work.new_flaws:
        stats.classify_mismatch += 1
        raise ClassifyMismatch
    stats.games_reclassified += 1


async def _null_lines(session: AsyncSession, works: Sequence[GameWork], stats: RepairStats) -> None:
    """Step 4 (always, in the same transaction): a `[]` line shows nothing today, so handing it to tier 4
    in the same transaction loses nothing and leaves no window with a pv next to a `[]`."""
    for line, column, offset in LINE_COLUMNS:
        keys = [(w, ply) for w in works for ply, kind in w.lines_to_null if kind == line]
        if not keys:
            continue
        done = await session.execute(
            _null_line_sql(column, offset),
            {
                "user_ids": [int(w.game.user_id) for w, _ in keys],
                "game_ids": [w.game_id for w, _ in keys],
                "plies": [ply for _, ply in keys],
            },
        )
        stats.lines_nulled += len(done.all())
    for work in works:
        if work.lines_to_null:
            await _refresh_blobs_completed(session, work.game_id)


def _count_writes(works: Sequence[GameWork], stats: RepairStats) -> list[tuple[int, int]]:
    eval_rows: list[tuple[int, int]] = []
    for work in works:
        for ply, write in work.writes.items():
            if write.set_eval:
                eval_rows.append((work.game_id, ply))
            stats.best_moves_written += write.best_move is not None
            stats.pvs_written += write.pv is not None
    stats.eval_rows_written += len(eval_rows)
    return eval_rows


async def write_games(
    session_maker: async_sessionmaker[AsyncSession],
    works: Sequence[GameWork],
    stats: RepairStats,
    health: DbHealth,
) -> list[tuple[int, int]]:
    """One write transaction for a few games. Returns the (game id, ply) eval rows written.

    Per-game advisory locks in ascending id order (the key the submit path takes), then the
    fingerprint is read again: a game that changed since the read is skipped whole."""
    async with session_maker() as session:
        ids = sorted(w.game_id for w in works)
        await session.execute(LOCK_TIMEOUT_SQL)
        for game_id in ids:
            await session.execute(_LOCK_SQL, {"lock_key": _game_write_lock_key(game_id)})
        now = {
            int(r.game_id): str(r.fp)
            for r in await session.execute(_FINGERPRINT_SQL, {"game_ids": ids})
        }
        fresh = [w for w in works if now.get(w.game_id) == w.fingerprint]
        stats.concurrently_changed += len(works) - len(fresh)
        params = _row_params(fresh)
        if params["plies"]:
            written = (await session.execute(_UPDATE_ROWS_SQL, params)).all()
            if len(written) != len(params["plies"]):
                stats.row_count_mismatch += 1
                raise RowCountMismatch
        for work in fresh:
            if work.new_flaws is not None:
                await _reclassify(session, work, stats)
        await _null_lines(session, fresh, stats)
        committing = time.monotonic()
        await session.commit()
        health.record_commit(time.monotonic() - committing)
    stats.games_written += len(fresh)
    return _count_writes(fresh, stats)


# ─── Batch ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RunOptions:
    target: Target
    dry_run: bool
    pilot: bool
    limit_games: int | None
    sample: int | None
    throttle_ms: int
    search_timeout_s: float


async def _count_orphans(
    session_maker: async_sessionmaker[AsyncSession], works: Sequence[GameWork], stats: RepairStats
) -> None:
    removed = [
        (w.game_id, ply)
        for w in works
        if w.new_flaws is not None
        for ply in w.flaws.keys() - w.new_flaws.keys()
    ]
    if not removed:
        return
    async with session_maker() as session:
        count = await session.execute(
            _DRILL_ORPHANS_SQL,
            {"game_ids": [g for g, _ in removed], "plies": [p for _, p in removed]},
        )
        stats.drill_rows_orphaned += int(count.scalar_one())


@dataclass
class PreparedBatch:
    """A batch after its read, searches and plan: everything but the write."""

    game_ids: Sequence[int]
    todo: list[GameWork]
    read_s: float  # database reads (candidates, rows, flaws, cache, drill rows)
    search_s: float  # both engine passes


async def prepare_batch(
    session_maker: async_sessionmaker[AsyncSession],
    searcher: LineSearcher,
    game_ids: Sequence[int],
    stats: RepairStats,
    health: DbHealth,
    options: RunOptions,
) -> PreparedBatch:
    """Read, search and plan one batch. Writes nothing."""
    started = time.monotonic()
    selector = options.target.selector
    works, dedup = await _read_batch(session_maker, game_ids, health, selector)
    read_s = time.monotonic() - started
    stats.candidate_games += len(works)
    jobs = [job for work in works for job in plan_skipped(work, dedup, stats, selector)]
    searching = time.monotonic()
    for result in await search_jobs(searcher, jobs, options.search_timeout_s):
        apply_skipped_result(result, stats)
    stats.searched_skipped += len(jobs)
    for work in works:
        classify(work, stats)
        count_entry(work, stats)
    jobs = [job for work in works for job in plan_node0(work, dedup, stats)]
    for result in await search_jobs(searcher, jobs, options.search_timeout_s):
        apply_node0_result(result, stats)
    stats.searched_node0 += len(jobs)
    for work in works:
        drop_unfilled_lines(work)
    stats.eval_rows_changed += sum(w.evals_changed for w in works)
    search_s = time.monotonic() - searching
    reading = time.monotonic()
    await _count_orphans(session_maker, works, stats)
    read_s += time.monotonic() - reading
    return PreparedBatch(game_ids, [w for w in works if w.writes], read_s, search_s)


async def write_batch(
    session_maker: async_sessionmaker[AsyncSession],
    batch: PreparedBatch,
    stats: RepairStats,
    health: DbHealth,
    options: RunOptions,
) -> float:
    """Write one prepared batch (a dry run only counts). Returns the seconds it took."""
    started = time.monotonic()
    if options.dry_run:
        _count_writes(batch.todo, stats)
        stats.lines_nulled += sum(len(w.lines_to_null) for w in batch.todo)
    else:
        for start in range(0, len(batch.todo), GAMES_PER_WRITE_TX):
            rows = await write_games(
                session_maker, batch.todo[start : start + GAMES_PER_WRITE_TX], stats, health
            )
            _append_repaired_rows(options.target, rows)
    stats.games_done += len(batch.game_ids)
    return time.monotonic() - started


# ─── Gates and report ─────────────────────────────────────────────────────────


def _projected_days(stats: RepairStats, remaining_games: int, elapsed_s: float) -> float:
    if stats.games_done == 0 or elapsed_s <= 0:
        return 0.0
    return remaining_games * elapsed_s / stats.games_done / SECONDS_PER_DAY


def evaluate_gates(
    stats: RepairStats,
    *,
    remaining_games: int,
    elapsed_s: float,
    health: DbHealth | None,
    selector: Selector = "skipped",
) -> list[GateResult]:
    """Every D-07 gate with its value next to its threshold. The entry flaw share is
    calibrated on all games (14-15%); the residue selector picks entry rows ahead of a
    flaw, most of them quiet moves, so its share has no such norm and is only reported."""
    failed = stats.failed_searches / stats.searched if stats.searched else 0.0
    days = _projected_days(stats, remaining_games, elapsed_s)
    gates = [
        GateResult(
            "failed_search_share", failed, MAX_FAILED_SEARCH_SHARE, failed > MAX_FAILED_SEARCH_SHARE
        ),
        GateResult("projected_days", days, MAX_REPAIR_DAYS, days > MAX_REPAIR_DAYS),
        GateResult("row_count_mismatch", stats.row_count_mismatch, 0, stats.row_count_mismatch > 0),
        GateResult("classify_mismatch", stats.classify_mismatch, 0, stats.classify_mismatch > 0),
        GateResult("failed_batches", stats.failed_batches, 0, stats.failed_batches > 0),
    ]
    if selector == "skipped" and stats.repaired_entries >= MIN_ENTRY_SAMPLE:
        share = stats.repaired_entry_flaws / stats.repaired_entries
        gates.append(
            GateResult(
                "entry_flaw_share_min", share, MIN_ENTRY_FLAW_SHARE, share < MIN_ENTRY_FLAW_SHARE
            )
        )
        gates.append(
            GateResult(
                "entry_flaw_share_max", share, MAX_ENTRY_FLAW_SHARE, share > MAX_ENTRY_FLAW_SHARE
            )
        )
    if stats.candidate_games >= MIN_CONCURRENT_SAMPLE:
        changed = stats.concurrently_changed / stats.candidate_games
        gates.append(
            GateResult(
                "concurrently_changed_share",
                changed,
                MAX_CONCURRENTLY_CHANGED_SHARE,
                changed > MAX_CONCURRENTLY_CHANGED_SHARE,
            )
        )
    return gates + _health_gates(health)


def _gate_table(gates: Sequence[GateResult]) -> list[str]:
    return [
        "| gate | value | threshold | verdict |",
        "|---|---|---|---|",
        *(
            f"| {g.name} | {g.value:g} | {g.threshold:g} | {'STOP' if g.tripped else 'PASS'} |"
            for g in gates
        ),
    ]


def write_report(
    kind: str, target: Target, header: Sequence[str], body: Sequence[str], report_dir: Path
) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%MZ")
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"{kind}-{target.tag}-{stamp}.md"
    lines = [f"# Lease skip repair, {kind}: {target.db} / {target.scope}{target.shard.tag}", ""]
    path.write_text("\n".join([*lines, *header, "", *body]) + "\n")
    return path


def _repair_report_body(
    stats: RepairStats,
    gates: Sequence[GateResult],
    health: DbHealth | None,
    remaining_games: int,
    elapsed_s: float,
) -> list[str]:
    elapsed = max(elapsed_s, 1e-9)
    done = max(stats.games_done, 1)
    entry = (
        f"{stats.repaired_entry_flaws / stats.repaired_entries:.4f}"
        if stats.repaired_entries
        else "n/a"
    )
    return [
        "## Counters",
        "",
        *(f"- {name}: {value}" for name, value in stats.counters().items()),
        "",
        "## Rates",
        "",
        f"- searches per game of the work list: {stats.searched / done:.3f}",
        f"- candidate games per game of the work list: {stats.candidate_games / done:.3f}",
        f"- flaw share on repaired middlegame-entry rows: {entry}",
        f"- searches per second: {stats.searched / elapsed:.2f}",
        f"- games per second: {stats.games_done / elapsed:.2f}",
        f"- remaining games: {remaining_games},"
        f" projected days: {_projected_days(stats, remaining_games, elapsed_s):.2f}",
        "",
        *_report_health_section(health),
        "",
        "## Gates",
        "",
        *_gate_table(gates),
        "",
        f"## Verdict: {'STOP' if _tripped(gates) else 'PASS'}",
    ]


# ─── Run loop ─────────────────────────────────────────────────────────────────

_stop_requested: bool = False


def _install_signal_handlers() -> None:
    """Cooperative stop: checked between batches, so Ctrl-C or a kill finishes the current
    batch and leaves the cursor at a committed position."""
    global _stop_requested
    _stop_requested = False

    def _request_stop(signum: int, _frame: object) -> None:
        global _stop_requested
        print(f"repair_lease_skips: signal {signum}, stopping after this batch.", flush=True)
        _stop_requested = True

    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)


def _run_slice(options: RunOptions, work_list: Sequence[int]) -> tuple[Sequence[int], int, int]:
    """(list to walk, start index, end index). A dry-run sample is a seeded random draw
    from the whole list and never moves the cursor."""
    if options.dry_run and options.sample is not None:
        size = min(options.sample, len(work_list))
        return random.Random(len(work_list)).sample(list(work_list), size), 0, size
    index = 0 if options.dry_run else _load_cursor(options.target, work_list)
    end = len(work_list)
    if options.pilot:
        end = min(end, math.ceil(PILOT_FRACTION * len(work_list)))
    if options.limit_games is not None:
        end = min(end, index + options.limit_games)
    return work_list, index, end


def _report_failed_batch(exc: Exception, options: RunOptions, game_ids: Sequence[int]) -> None:
    sentry_sdk.set_tag("source", "lease_repair")
    sentry_sdk.set_context(
        "lease_repair",
        {"db": options.target.db, "first_game_id": game_ids[0], "games": len(game_ids)},
    )
    sentry_sdk.capture_exception(exc)
    # The class name alone ("DBAPIError") hid whether it was a lock timeout or a dropped
    # connection; the console line now carries the driver's first message line too.
    lines = str(getattr(exc, "orig", None) or exc).splitlines() or [""]
    detail = lines[0][:MAX_ERROR_DETAIL_CHARS]
    print(
        f"repair_lease_skips: batch failed ({type(exc).__name__}: {detail}); stopping.",
        flush=True,
    )


async def _process(
    options: RunOptions,
    session_maker: async_sessionmaker[AsyncSession],
    searcher: LineSearcher,
    work_list: Sequence[int],
    stats: RepairStats,
    health: DbHealth,
) -> tuple[int, int]:
    """Batch loop. Returns (games left after this run, cursor after the last commit).

    Pipelined: while batch N is written (round trips to the database, no CPU), batch N+1
    is read and searched (CPU, a second connection). The order of everything that counts
    is unchanged: a batch is written whole before the cursor moves past it and before its
    gates are judged, and batch N+1 is written only after batch N passed them. Batches
    hold disjoint games, and each write still takes the per-game lock and re-reads the
    fingerprint. A prepared batch that is never written (stop, tripped gate, failed
    write) is simply prepared again on the next run."""
    walk, index, end = _run_slice(options, work_list)
    digest = _work_list_digest(work_list)
    started = time.monotonic()
    batches = 0
    next_start = index
    writing: asyncio.Task[float] | None = None
    written: PreparedBatch | None = None
    stop = False
    while not stop:
        prepared: PreparedBatch | None = None
        prepare_error: Exception | None = None
        if next_start < end and not _stop_requested:
            game_ids = walk[next_start : min(next_start + GAMES_PER_BATCH, end)]
            try:
                prepared = await prepare_batch(
                    session_maker, searcher, game_ids, stats, health, options
                )
            except Exception as exc:
                prepare_error = exc
                failed_ids = game_ids
        if writing is not None and written is not None:
            try:
                write_s = await writing
            except Exception as exc:
                stats.failed_batches += 1
                _report_failed_batch(exc, options, written.game_ids)
                break
            index += len(written.game_ids)
            batches += 1
            if not options.dry_run:
                _write_state(options.target.path("cursor"), {"index": index, "work_list": digest})
            elapsed = time.monotonic() - started
            print(
                f"  {index}/{end} games, {stats.searched} searches,"
                f" {stats.searched / max(elapsed, 1e-9):.1f}/s, {stats.games_written} written"
                f" (read {written.read_s:.0f} s, search {written.search_s:.0f} s,"
                f" write {write_s:.0f} s)",
                flush=True,
            )
            gates = evaluate_gates(
                stats,
                remaining_games=len(work_list) - index,
                elapsed_s=elapsed,
                health=None if options.dry_run else health,
                selector=options.target.selector,
            )
            checkpoint = batches % GATE_CHECK_EVERY_BATCHES == 0
            stop = not options.dry_run and _tripped(gates, None if checkpoint else IMMEDIATE_GATES)
            writing = written = None
        if prepare_error is not None:
            stats.failed_batches += 1
            _report_failed_batch(prepare_error, options, failed_ids)
            break
        if prepared is None or stop:
            break
        next_start += len(prepared.game_ids)
        written = prepared
        writing = asyncio.create_task(write_batch(session_maker, prepared, stats, health, options))
        if not options.dry_run and options.throttle_ms:
            await asyncio.sleep(options.throttle_ms / 1000)
    return len(work_list) - (0 if options.sample is not None else index), index


def _mode(options: RunOptions) -> Mode:
    return "dryrun" if options.dry_run else ("pilot" if options.pilot else "full")


def _open_engine(
    db: DbTarget,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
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


async def run_repair(
    *,
    db: DbTarget,
    scope: Scope = "all",
    shard: Shard = Shard(),
    dry_run: bool = False,
    pilot: bool = False,
    limit_games: int | None = None,
    sample: int | None = None,
    engines: int | None = None,
    throttle_ms: int = 0,
    search_timeout_s: float = SEARCH_TIMEOUT_S,
    session_maker: async_sessionmaker[AsyncSession] | None = None,
    pool: LineSearcher | None = None,
    report_dir: Path | None = None,
    state_dir: Path | None = None,
    stats_out: RepairStats | None = None,
    selector: Selector = "skipped",
) -> int:
    """Run the repair over the frozen work list. Returns EXIT_OK, or EXIT_GATE_TRIPPED when
    a gate tripped or a batch failed."""
    if scope in LANE_TRANCHES and db != "benchmark":
        raise ValueError(f"--scope {scope} is only valid with --db benchmark")
    if settings.SENTRY_DSN:
        sentry_sdk.init(dsn=settings.SENTRY_DSN, environment=settings.ENVIRONMENT)
    target = Target(db, scope, shard, state_dir if state_dir is not None else STATE_DIR, selector)
    options = RunOptions(target, dry_run, pilot, limit_games, sample, throttle_ms, search_timeout_s)
    owned_engine = None
    if session_maker is None:
        owned_engine, session_maker = _open_engine(db)
    owned_pool: EnginePool | None = None
    searcher = pool
    if searcher is None:
        owned_pool = EnginePool(engines or os.cpu_count() or 1)
        await owned_pool.start()
        searcher = owned_pool
    stats = stats_out if stats_out is not None else RepairStats()
    health = DbHealth(enabled=owned_engine is not None and not dry_run)
    started_at = datetime.now(timezone.utc)
    started = time.monotonic()
    try:
        work_list = await load_or_freeze_work_list(session_maker, target)
        cursor_before = _load_cursor(target, work_list)
        remaining, cursor_after = await _process(
            options, session_maker, searcher, work_list, stats, health
        )
    finally:
        if owned_pool is not None:
            await owned_pool.stop()
        if owned_engine is not None:
            await owned_engine.dispose()
    elapsed = time.monotonic() - started
    gates = evaluate_gates(
        stats, remaining_games=remaining, elapsed_s=elapsed, health=health, selector=selector
    )
    header = [
        f"- mode: {_mode(options)}" + (f", random sample of {sample}" if sample else ""),
        f"- selector: {selector}",
        f"- engines: {'injected' if pool is not None else engines or os.cpu_count() or 1}",
        f"- started: {started_at.isoformat(timespec='seconds')}, elapsed {elapsed:.0f} s",
        f"- work list size: {len(work_list)}",
        f"- cursor before: {cursor_before}, after: {cursor_after if not dry_run else cursor_before}",
    ]
    body = _repair_report_body(stats, gates, health, remaining, elapsed)
    path = write_report(
        f"repair-{_mode(options)}", target, header, body,
        report_dir if report_dir is not None else REPORT_DIR,
    )  # fmt: skip
    print(f"report: {path}", flush=True)
    print(_gate_summary(gates), flush=True)
    return EXIT_GATE_TRIPPED if _tripped(gates) else EXIT_OK


# ─── Census ───────────────────────────────────────────────────────────────────

_CENSUS_LABELS: dict[str, str] = {
    "games": "games in the work list",
    "games_any": "games with anything to repair",
    "games_skipped": "games with a skipped position (D-11)",
    "skipped": "skipped positions (rows with a move and no best move)",
    "skipped_le": f"... at ply <= {DEDUP_MAX_PLY}",
    "skipped_cached": "... answered by the confirmed opening cache, no search (includes P-5)",
    "games_lines": "games with an open line whose node 0 has no pv (D-12)",
    "lines": "open flaw lines (`[]` or NULL) whose node 0 has no pv",
    "lines_le": f"... with node 0 at ply <= {DEDUP_MAX_PLY}",
    "lines_blob_null": "... of those, blob NULL (tier 4 pending)",
    "lines_mate": "... of those, node 0 scored as a mate (searched like the others)",
    "node0_searches": "node-0 searches beyond the skipped positions (distinct rows)",
    "overwrite_non_entry": (
        "skipped positions, not cached, whose row before holds an eval and is not a phase"
        " or endgame-class entry (review F4: a possibly correct eval is replaced)"
    ),
    "entry_last": "P-4: games whose last played row is a phase or endgame-class entry",
    "gap": "games whose rows are not 0..max ply (review 1.3)",
}


async def run_census(
    *,
    db: DbTarget,
    scope: Scope = "all",
    shard: Shard = Shard(),
    limit_games: int | None = None,
    session_maker: async_sessionmaker[AsyncSession] | None = None,
    report_dir: Path | None = None,
    state_dir: Path | None = None,
    selector: Selector = "skipped",
) -> dict[str, int]:
    """Read-only count over the work list (stored flaws only: the lines of flaws that the
    re-classification adds are estimated by the dry-run sample)."""
    target = Target(db, scope, shard, state_dir if state_dir is not None else STATE_DIR, selector)
    residue = selector == "residue"
    sql = _RESIDUE_CENSUS_SQL if residue else _CENSUS_SQL
    labels = _RESIDUE_CENSUS_LABELS if residue else _CENSUS_LABELS
    params: dict[str, int] = _residue_params() if residue else {"dedup_max_ply": DEDUP_MAX_PLY}
    owned_engine = None
    if session_maker is None:
        owned_engine, session_maker = _open_engine(db)
    totals = dict.fromkeys(labels, 0)
    started = time.monotonic()
    try:
        work_list = await load_or_freeze_work_list(session_maker, target)
        todo = work_list[:limit_games] if limit_games is not None else work_list
        for start in range(0, len(todo), CENSUS_GAMES_PER_QUERY):
            if _stop_requested:
                break
            chunk = todo[start : start + CENSUS_GAMES_PER_QUERY]
            async with session_maker() as session:
                row = (await session.execute(sql, {"game_ids": list(chunk), **params})).one()
            for key in totals:
                totals[key] += int(getattr(row, key))
            if (start // CENSUS_GAMES_PER_QUERY) % 20 == 0:
                print(f"  census {start + len(chunk)}/{len(todo)}", flush=True)
    finally:
        if owned_engine is not None:
            await owned_engine.dispose()
    window_end = f" until {FORWARD_FIX_AT:%Y-%m-%d %H:%M}" if residue else ""
    header = [
        f"- selector: {selector}",
        f"- work list size: {len(work_list)}, counted: {totals['games']}",
        f"- window: games completed since {WINDOW_START:%Y-%m-%d}{window_end} UTC, guests and lichess-eval games excluded",
        f"- elapsed: {time.monotonic() - started:.0f} s",
    ]
    body = ["## Counts", "", *(f"- {label}: {totals[key]}" for key, label in labels.items())]
    if not residue:
        searches = totals["skipped"] - totals["skipped_cached"] + totals["node0_searches"]
        body += ["", f"- searches for the stored state (skipped not cached + node 0): {searches}"]
    path = write_report("census", target, header, body, report_dir or REPORT_DIR)
    print(f"report: {path}", flush=True)
    return totals


# ─── D-19 check ───────────────────────────────────────────────────────────────


def _clamp_white_cp(eval_cp: int | None, eval_mate: int | None) -> int | None:
    """One comparable number per eval: cp clamped, a mate as the clamp with its sign."""
    if eval_mate is not None:
        return CHECK_CP_CLAMP if eval_mate > 0 else -CHECK_CP_CLAMP
    if eval_cp is None:
        return None
    return max(-CHECK_CP_CLAMP, min(CHECK_CP_CLAMP, eval_cp))


def _read_repaired_rows(target: Target) -> list[tuple[int, int]]:
    path = target.path("repaired-rows", "txt")
    if not path.exists():
        return []
    pairs = (line.split() for line in path.read_text().splitlines() if line.strip())
    return [(int(game_id), int(ply)) for game_id, ply in pairs]


async def _control_fingerprints(
    session_maker: async_sessionmaker[AsyncSession], game_ids: Sequence[int]
) -> dict[str, str]:
    prints: dict[str, str] = {}
    for start in range(0, len(game_ids), CENSUS_GAMES_PER_QUERY):
        chunk = list(game_ids[start : start + CENSUS_GAMES_PER_QUERY])
        async with session_maker() as session:
            for r in await session.execute(_CONTROL_FINGERPRINT_SQL, {"game_ids": chunk}):
                prints[str(int(r.game_id))] = str(r.fp)
    return prints


async def snapshot_control(
    session_maker: async_sessionmaker[AsyncSession], target: Target, work_list: Sequence[int]
) -> int:
    """Fingerprint a random sample of games the repair will NOT select. md5 strings only."""
    rng = random.Random(len(work_list))
    pool_ids = rng.sample(list(work_list), min(len(work_list), 4 * CONTROL_SAMPLE_GAMES))
    untouched: list[int] = []
    for start in range(0, len(pool_ids), CENSUS_GAMES_PER_QUERY):
        chunk = pool_ids[start : start + CENSUS_GAMES_PER_QUERY]
        async with session_maker() as session:
            found = await session.execute(*_candidate_query(target.selector, chunk))
            selected = {int(r[0]) for r in found}
        untouched.extend(g for g in chunk if g not in selected)
    control = untouched[:CONTROL_SAMPLE_GAMES]
    prints = await _control_fingerprints(session_maker, control)
    path = target.path("control")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prints))
    return len(prints)


async def verify_control(
    session_maker: async_sessionmaker[AsyncSession], target: Target
) -> tuple[int, int] | None:
    """(control games, games whose fingerprint changed or vanished), None without a snapshot."""
    path = target.path("control")
    if not path.exists():
        return None
    before: dict[str, str] = json.loads(path.read_text())
    after = await _control_fingerprints(session_maker, [int(g) for g in before])
    return len(before), sum(1 for game_id, fp in before.items() if after.get(game_id) != fp)


_CHECK_ROWS_SQL = sa.text(
    "SELECT g.id, g.pgn, gp.ply, gp.eval_cp, gp.eval_mate FROM games g"
    " JOIN unnest(CAST(:game_ids AS bigint[]), CAST(:plies AS integer[])) AS k(game_id, ply)"
    "   ON k.game_id = g.id"
    " JOIN game_positions gp ON gp.user_id = g.user_id AND gp.game_id = g.id AND gp.ply = k.ply"
)


async def check_repaired_rows(
    session_maker: async_sessionmaker[AsyncSession],
    searcher: LineSearcher,
    rows: Sequence[tuple[int, int]],
    timeout_s: float,
) -> tuple[int, float, float]:
    """Re-search positions P and P+1 of sampled repaired rows P. Returns (rows compared,
    median |stored - fresh(P+1)|, median |stored - fresh(P)|) on the clamped cp scale."""
    async with session_maker() as session:
        found = (
            await session.execute(
                _CHECK_ROWS_SQL, {"game_ids": [g for g, _ in rows], "plies": [p for _, p in rows]}
            )
        ).all()
    after_diffs: list[float] = []
    own_diffs: list[float] = []

    async def one(pgn: str, ply: int, stored: int) -> None:
        boards = replay_boards(pgn, {ply, ply + 1})
        if ply not in boards or ply + 1 not in boards or boards[ply + 1].is_game_over():
            return
        own, after = await asyncio.gather(
            searcher.evaluate_nodes_with_pv(boards[ply], timeout_s=timeout_s),
            searcher.evaluate_nodes_with_pv(boards[ply + 1], timeout_s=timeout_s),
        )
        fresh_own, fresh_after = (
            _clamp_white_cp(own[0], own[1]),
            _clamp_white_cp(after[0], after[1]),
        )
        if fresh_own is None or fresh_after is None:
            return
        own_diffs.append(abs(stored - fresh_own))
        after_diffs.append(abs(stored - fresh_after))

    tasks = []
    for r in found:
        stored = _clamp_white_cp(r.eval_cp, r.eval_mate)
        if stored is not None:
            tasks.append(one(str(r.pgn), int(r.ply), stored))
    await asyncio.gather(*tasks)
    if not after_diffs:
        return 0, 0.0, 0.0
    return len(after_diffs), statistics.median(after_diffs), statistics.median(own_diffs)


async def run_check(
    *,
    db: DbTarget,
    scope: Scope = "all",
    shard: Shard = Shard(),
    snapshot: bool = False,
    engines: int | None = None,
    sample_rows: int = CHECK_SAMPLE_ROWS,
    search_timeout_s: float = SEARCH_TIMEOUT_S,
    session_maker: async_sessionmaker[AsyncSession] | None = None,
    pool: LineSearcher | None = None,
    report_dir: Path | None = None,
    state_dir: Path | None = None,
    selector: Selector = "skipped",
) -> int:
    """D-19. `snapshot` stores the control fingerprints (before a run); otherwise verify
    them and re-search a sample of repaired rows. Exit 3 when a check fails."""
    target = Target(db, scope, shard, state_dir if state_dir is not None else STATE_DIR, selector)
    owned_engine = None
    if session_maker is None:
        owned_engine, session_maker = _open_engine(db)
    owned_pool: EnginePool | None = None
    try:
        if snapshot:
            work_list = await load_or_freeze_work_list(session_maker, target)
            count = await snapshot_control(session_maker, target, work_list)
            print(f"control snapshot: {count} games -> {target.path('control')}", flush=True)
            return EXIT_OK
        searcher = pool
        if searcher is None:
            owned_pool = EnginePool(engines or os.cpu_count() or 1)
            await owned_pool.start()
            searcher = owned_pool
        repaired = _read_repaired_rows(target)
        rows = random.Random(len(repaired)).sample(repaired, min(sample_rows, len(repaired)))
        compared, after_med, own_med = await check_repaired_rows(
            session_maker, searcher, rows, search_timeout_s
        )
        control = await verify_control(session_maker, target)
    finally:
        if owned_pool is not None:
            await owned_pool.stop()
        if owned_engine is not None:
            await owned_engine.dispose()
    changed = control[1] if control is not None else 0
    gates = [
        GateResult(
            "median_cp_to_position_after",
            after_med,
            CHECK_MAX_MEDIAN_CP,
            after_med > CHECK_MAX_MEDIAN_CP,
        ),
        # The stored eval must sit with P+1, so its distance to P may not be the smaller one.
        GateResult(
            "after_minus_own_median", after_med - own_med, 0, compared > 0 and after_med > own_med
        ),
        GateResult("rows_compared_min", compared, 1, compared < 1),
        GateResult("control_games_changed", changed, 0, changed > 0),
        GateResult("control_snapshot_missing", int(control is None), 0, control is None),
    ]
    header = [
        f"- repaired rows logged: {len(repaired)}, sampled: {len(rows)}, compared: {compared}",
        f"- median |stored - fresh eval of the position after the move|: {after_med:g} cp",
        f"- median |stored - fresh eval of the row's own position|: {own_med:g} cp",
        f"- control games: {control[0] if control is not None else 'no snapshot'}, changed: {changed}",
    ]
    body = [
        "## Gates",
        "",
        *_gate_table(gates),
        "",
        f"## Verdict: {'STOP' if _tripped(gates) else 'PASS'}",
    ]
    path = write_report("check", target, header, body, report_dir or REPORT_DIR)
    print(f"report: {path}", flush=True)
    print(_gate_summary(gates), flush=True)
    return EXIT_GATE_TRIPPED if _tripped(gates) else EXIT_OK


# ─── CLI ──────────────────────────────────────────────────────────────────────


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--db", choices=["dev", "benchmark", "prod"], required=True)
        p.add_argument("--scope", choices=SCOPES, default="all")
        p.add_argument("--shard", type=parse_shard, default=Shard(), metavar="K/N")
        p.add_argument(
            "--selector",
            choices=["skipped", "residue"],
            default="skipped",
            help="residue: the DATA-GAPS #28 positions (module docstring)",
        )

    census = sub.add_parser("census", help="read-only counts over the work list")
    common(census)
    census.add_argument("--limit-games", type=int)

    repair = sub.add_parser("repair", help="search, write, re-classify, hand lines to tier 4")
    common(repair)
    repair.add_argument("--dry-run", action="store_true", help="search and classify, write nothing")
    repair.add_argument("--pilot", action="store_true", help="stop after 1%% of the work list")
    repair.add_argument("--resume", action="store_true", help="continue from the cursor (default)")
    repair.add_argument("--limit-games", type=int)
    repair.add_argument("--sample", type=int, help="dry run only: random sample of this size")
    repair.add_argument("--engines", type=int)
    repair.add_argument("--throttle-ms", type=int, default=0)
    repair.add_argument("--search-timeout-s", type=float, default=SEARCH_TIMEOUT_S)

    check = sub.add_parser("check", help="D-19 fresh-engine check with a control group")
    common(check)
    mode = check.add_mutually_exclusive_group(required=True)
    mode.add_argument("--snapshot", action="store_true")
    mode.add_argument("--verify", action="store_true")
    check.add_argument("--engines", type=int)
    check.add_argument("--sample-rows", type=int, default=CHECK_SAMPLE_ROWS)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    _install_signal_handlers()
    shared = {"db": args.db, "scope": args.scope, "shard": args.shard, "selector": args.selector}
    if args.command == "census":
        asyncio.run(run_census(**shared, limit_games=args.limit_games))
        return EXIT_OK
    if args.command == "check":
        return asyncio.run(
            run_check(
                **shared, snapshot=args.snapshot, engines=args.engines, sample_rows=args.sample_rows
            )
        )
    if args.sample is not None and not args.dry_run:
        raise SystemExit("--sample is only valid with --dry-run")
    sample = args.sample
    if args.dry_run and sample is None and args.limit_games is None and not args.pilot:
        sample = DEFAULT_DRY_RUN_SAMPLE
    return asyncio.run(
        run_repair(
            **shared,
            dry_run=args.dry_run,
            pilot=args.pilot,
            limit_games=args.limit_games,
            sample=sample,
            engines=args.engines,
            throttle_ms=args.throttle_ms,
            search_timeout_s=args.search_timeout_s,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
