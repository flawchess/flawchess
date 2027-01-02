"""Entry-ply (import-time) lane helpers: depth-15 collection/write/classify primitives.

The entry pass evaluates the position at each entry ply P (the middlegame entry and the
first ply of every endgame-class island) and stores that eval on row P-1, the stored
post-move convention every other writer uses (Phase 281, D-02; see
``app/models/game_position.py::eval_row_ply``). Before Phase 281 it stored it on row P.

eval_apply.py holds the shared write path, eval_entry.py holds the entry-ply
primitives, and eval_drain.py holds the drain orchestration (run_eval_drain,
_full_drain_tick, run_full_eval_drain, resweep_holed_games) plus the two
entry-lease functions that open their own internal DB sessions
(_pick_pending_game_ids, _load_pgns_for_games -- kept local per the note in
eval_drain.py, both consumed exclusively by run_eval_drain there).

Consumed by:
    - app/routers/eval_remote.py::entry_submit_eval (the remote-worker
      entry-submit endpoint)
    - app/services/import_service.py (hot-lane Stage 5c covered-game gate via
      _collect_midgame_eval_targets / _collect_endgame_span_eval_targets)
    - app/services/eval_drain.py::run_eval_drain (the entry-ply drain
      coroutine, which imports these back -- see that module's own docstring)

None of the functions in this module open their own AsyncSession -- every
async function here takes `session: AsyncSession` as an explicit parameter
from the caller. This is a deliberate design property (not incidental):
there is no async_session_maker binding in this module, so no test
session-patching fixture
(`monkeypatch.setattr(<module>, "async_session_maker", ...)`) ever needs to
patch one here.
"""

import io
import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

import chess
import chess.pgn
import sentry_sdk
import sqlalchemy as sa
from sqlalchemy import bindparam, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game import Game
from app.models.game_position import GamePosition, eval_row_ply
from app.repositories.game_flaws_repository import bulk_insert_game_flaws, flaw_record_to_row
from app.services.eval_utils import selection_gate_clause
from app.services.flaws_service import classify_game_flaws
from app.services.ply_numbering import BLACK_START_PLY, first_ply
from app.services.zobrist import PlyData

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _EntryPlyEvalTarget:
    """One row scheduled for engine evaluation in the entry-ply eval pass.

    Collected up-front across all games in a drain batch so the per-eval
    asyncio.gather() can fan out to every Stockfish worker in the module-level
    pool. Without batching the gather, a multi-worker pool would still serve
    only one in-flight evaluation at a time.
    """

    game_id: int
    ply: int
    eval_kind: Literal["middlegame_entry", "endgame_span_entry"]
    endgame_class: int | None  # None for middlegame; int for endgame span entry
    board: chess.Board


# A "target spec" describes one entry ply that needs a Stockfish eval. The
# per-game helper builds these from PlyData first (no PGN parsing), then in a
# single mainline walk snapshots board state at each target's ply.
@dataclass(slots=True, frozen=True)
class _TargetSpec:
    ply: int
    eval_kind: Literal["middlegame_entry", "endgame_span_entry"]
    endgame_class: int | None


def _entry_eval_stored(ply: int, by_ply: dict[int, PlyData]) -> bool | None:
    """Whether the eval of the position at entry ply ``ply`` is already stored.

    It lives on row ``ply - 1`` (post-move convention). None for an entry at the start of a
    custom-start game (ply 0, or ply 1 with Black to move): no row can hold it, so it is never
    a target (Phase 281, D-03).
    Before Phase 281 this tested row ``ply`` itself, i.e. the eval of the NEXT position.
    """
    row_ply = eval_row_ply(ply)
    if row_ply is None:
        return None
    if ply == BLACK_START_PLY and row_ply not in by_ply:
        return None  # the first ply of a Black-to-move start
    row = by_ply.get(row_ply)
    return row is not None and (row["eval_cp"] is not None or row["eval_mate"] is not None)


def entry_specs(plies_list: Sequence[PlyData]) -> list[_TargetSpec]:
    """Pure: every entry ply of a game, stored or not, ply 0 included.

    At most one middlegame entry (MIN(ply) where phase == 1). Endgame spans are split
    into contiguous-ply islands per class; each island contributes its first ply. The
    single definition of "entry ply": the entry pass filters it by presence
    (`_collect_target_specs`) and the Phase 281 row-move script
    (`scripts/move_entry_eval_rows.py`) reads its layout from it.
    """
    specs: list[_TargetSpec] = []
    midgame_entries = [pd for pd in plies_list if pd["phase"] == 1]
    if midgame_entries:
        mid_pd = min(midgame_entries, key=lambda p: p["ply"])
        specs.append(
            _TargetSpec(ply=mid_pd["ply"], eval_kind="middlegame_entry", endgame_class=None)
        )

    class_plies: dict[int, list[PlyData]] = defaultdict(list)
    for pd in plies_list:
        ec = pd["endgame_class"]
        if ec is not None:
            class_plies[ec].append(pd)
    for ec, pds in class_plies.items():
        for island in _split_into_contiguous_islands(pds):
            specs.append(
                _TargetSpec(ply=island[0]["ply"], eval_kind="endgame_span_entry", endgame_class=ec)
            )
    return specs


def _collect_target_specs(plies_list: Sequence[PlyData]) -> list[_TargetSpec]:
    """Pure: the entry plies (`entry_specs`) whose eval still needs computing.

    ``ply`` is the entry position's ply; its eval is stored on row ply-1. Skips entries
    whose eval is already stored there (lichess %eval, or an earlier entry pass) and
    ply-0 entries (nothing can hold them, D-03).
    """
    by_ply = {pd["ply"]: pd for pd in plies_list}
    return [s for s in entry_specs(plies_list) if _entry_eval_stored(s.ply, by_ply) is False]


def _snapshot_boards(pgn_text: str, target_plies: set[int]) -> dict[int, chess.Board]:
    """Parse PGN once and return board snapshots keyed by ply (pre-push).

    Plies not reached before the mainline ends are silently omitted — no
    Sentry (short games are expected). A PGN that *raises* on parse is
    captured (stored PGN, already parsed at import, so a raise is a bug) and
    returns an empty dict.
    """
    if not target_plies:
        return {}
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except Exception as exc:
        sentry_sdk.set_tag("source", "eval_entry")
        sentry_sdk.set_context("eval_entry", {"stage": "pgn_parse"})
        sentry_sdk.capture_exception(exc)
        return {}
    if game is None:
        return {}

    board = game.board()
    snapshots: dict[int, chess.Board] = {}
    remaining = set(target_plies)
    for ply, node in enumerate(game.mainline(), start=first_ply(board)):
        if ply in remaining:
            snapshots[ply] = board.copy()
            remaining.discard(ply)
            if not remaining:
                break
        board.push(node.move)
    return snapshots


def _collect_eval_targets_per_game(
    g_id: int,
    pgn_text: str,
    plies_list: Sequence[PlyData],
) -> list[_EntryPlyEvalTarget]:
    """Per-game single-walk target builder.

    One PGN parse and one mainline walk per game, however many targets it has:

      1. Derive every target ply up front from PlyData alone (no parsing).
      2. If no targets, return [] WITHOUT touching the PGN — the covered-game
         gate goes through zero parses.
      3. Otherwise parse the PGN once and walk the mainline once, snapshotting
         `board.copy()` at each target ply (early-break when all targets are
         filled).
      4. Assemble _EntryPlyEvalTarget rows: midgame entry first, then endgame targets
         in ply-ascending order.

    Targets whose ply was unreachable (game ended early) are silently dropped
    — no Sentry (short games are expected).
    """
    specs = _collect_target_specs(plies_list)
    if not specs:
        return []

    snapshots = _snapshot_boards(pgn_text, {s.ply for s in specs})
    if not snapshots:
        return []

    midgame_targets: list[_EntryPlyEvalTarget] = []
    endgame_targets: list[_EntryPlyEvalTarget] = []
    for spec in specs:
        board = snapshots.get(spec.ply)
        if board is None:
            # Mainline ended before this target ply — silently skip (no Sentry).
            continue
        target = _EntryPlyEvalTarget(
            game_id=g_id,
            ply=spec.ply,
            eval_kind=spec.eval_kind,
            endgame_class=spec.endgame_class,
            board=board,
        )
        if spec.eval_kind == "middlegame_entry":
            midgame_targets.append(target)
        else:
            endgame_targets.append(target)

    endgame_targets.sort(key=lambda t: t.ply)
    return midgame_targets + endgame_targets


def _collect_midgame_eval_targets(
    game_eval_data: Sequence[tuple[int, str, list[PlyData]]],
) -> list[_EntryPlyEvalTarget]:
    """Middlegame entry eval — MIN(ply) where phase == 1.

    A thin filter over the single-walk per-game helper.
    The hot-lane Stage 5c covered-game gate in import_service.py still imports
    and calls this with single-game tuples; the signature is preserved. When
    both collectors are called back-to-back on the same `game_eval_data`, each
    invocation does its own single mainline walk per game — the production
    entry-ply path in `_collect_eval_targets_from_db` therefore calls
    `_collect_eval_targets_per_game` directly to avoid the double walk.

    Skips plies where lichess %eval already populated the row.
    At most one middlegame entry per game.
    """
    targets: list[_EntryPlyEvalTarget] = []
    for g_id, pgn_text, plies_list in game_eval_data:
        all_targets = _collect_eval_targets_per_game(g_id, pgn_text, plies_list)
        targets.extend(t for t in all_targets if t.eval_kind == "middlegame_entry")
    return targets


def _collect_endgame_span_eval_targets(
    game_eval_data: Sequence[tuple[int, str, list[PlyData]]],
) -> list[_EntryPlyEvalTarget]:
    """Per-class endgame span entry collection.

    A thin filter over the single-walk per-game helper.
    Same signature-preservation note as `_collect_midgame_eval_targets`.
    Each contiguous run of the same endgame_class within a game is its own
    span; a class=1 → class=2 → class=1 sequence yields two class=1 entry
    evals, not one. Skips plies where lichess %eval already populated the
    row.
    """
    targets: list[_EntryPlyEvalTarget] = []
    for g_id, pgn_text, plies_list in game_eval_data:
        all_targets = _collect_eval_targets_per_game(g_id, pgn_text, plies_list)
        targets.extend(t for t in all_targets if t.eval_kind == "endgame_span_entry")
    return targets


def _split_into_contiguous_islands(pds: Sequence[PlyData]) -> list[list[PlyData]]:
    """Split per-class plies into contiguous runs ("islands").

    A new island starts whenever the ply gap to the previous entry is > 1
    — i.e. the class was interrupted by a non-class ply. plies_list is
    already in ply order, so pds is too; sort defensively.
    """
    pds_sorted = sorted(pds, key=lambda p: p["ply"])
    islands: list[list[PlyData]] = []
    current: list[PlyData] = []
    for pd in pds_sorted:
        if current and pd["ply"] != current[-1]["ply"] + 1:
            islands.append(current)
            current = []
        current.append(pd)
    if current:
        islands.append(current)
    return islands


async def _batch_update_entry_eval_rows(
    session: AsyncSession,
    rows: list[tuple[int, int, int | None, int | None]],
) -> None:
    """Emit ONE batched UPDATE for entry-ply eval rows.

    Each row carries (game_id, row_ply, eval_cp, eval_mate), where row_ply is the row that
    stores the eval (entry ply - 1, see ``_apply_entry_eval_results``). Mirrors the
    full-ply batched-write helpers (_batch_update_eval_rows) but for the entry-ply
    lane, which differs in three ways:
    - rows span MULTIPLE games in a drain batch, so game_id lives in the VALUES tuple
      (not a single :game_id param) and the WHERE matches on v.game_id;
    - only eval_cp/eval_mate are written (no best_move);
    - only a row with no eval is written. A full pass that reached the game between
      target collection and this write stored its own (deeper) eval of the same position
      on that row, with a best move; the entry value must not replace it.

    Phase 281: there is no endgame_class predicate any more. It matched the entry row
    itself; the written row is the one before it, which belongs to another class or to
    no endgame at all.

    Uses CAST() instead of :: cast syntax: asyncpg rewrites named params to $N before
    the server parses the SQL, so `::` adjacent to a $N placeholder is a syntax error.
    CAST() is the portable equivalent.

    Guard: empty input is a no-op (no zero-row VALUES UPDATE is emitted).
    Sequential execute on caller-owned session — no asyncio.gather (CLAUDE.md).
    """
    if not rows:
        return
    params: dict[str, int | None] = {}
    values_parts: list[str] = []
    for i, (game_id, row_ply, eval_cp, eval_mate) in enumerate(rows):
        params[f"gid_{i}"] = game_id
        params[f"ply_{i}"] = row_ply
        params[f"ecp_{i}"] = eval_cp
        params[f"emt_{i}"] = eval_mate
        values_parts.append(
            f"(CAST(:gid_{i} AS integer),"
            f" CAST(:ply_{i} AS smallint),"
            f" CAST(:ecp_{i} AS smallint),"
            f" CAST(:emt_{i} AS smallint))"
        )
    values_sql = ", ".join(values_parts)
    sql = sa.text(
        f"UPDATE game_positions"  # noqa: S608 — no user input; params are bound
        f" SET eval_cp = v.eval_cp, eval_mate = v.eval_mate"
        f" FROM (VALUES {values_sql}) AS v(game_id, ply, eval_cp, eval_mate)"
        f" WHERE game_positions.game_id = v.game_id"
        f" AND game_positions.ply = v.ply"
        f" AND game_positions.eval_cp IS NULL AND game_positions.eval_mate IS NULL"
    )
    await session.execute(sql, params)


async def _apply_entry_eval_results(
    session: AsyncSession,
    eval_targets: Sequence[_EntryPlyEvalTarget],
    eval_results: Sequence[tuple[int | None, int | None]],
) -> tuple[int, int]:
    """Apply engine eval results to GamePosition rows via one batched UPDATE.

    The eval of entry position P goes on row P-1 (post-move convention, Phase 281).
    Writes through a single batched
    UPDATE … FROM (VALUES …) round-trip (as the full-ply lane does; FLAWCHESS-6B).
    One Python pass classifies rows (counting + Sentry on the
    (None, None) skips, collecting write-rows); _batch_update_entry_eval_rows then
    emits the single UPDATE. The batched UPDATE runs sequentially against the
    shared, caller-owned session (CLAUDE.md hard rule: AsyncSession is not safe
    under asyncio.gather) and lands in its transaction.

    When engine returns (None, None), the row is skipped (eval_cp/eval_mate
    stays NULL permanently). The game is still marked
    evals_completed_at = NOW() by _mark_evals_completed so it is never
    re-picked (no permanent retry loop).

    Returns (eval_calls_made, eval_calls_failed).
    """
    eval_calls_made = 0
    eval_calls_failed = 0
    write_rows: list[tuple[int, int, int | None, int | None]] = []
    for target, (eval_cp, eval_mate) in zip(eval_targets, eval_results, strict=True):
        eval_calls_made += 1
        if eval_cp is None and eval_mate is None:
            # Engine error / timeout — skip row, continue drain. One position's engine
            # returning nothing is expected operational churn (the row stays NULL; the
            # game is still marked complete), not a bug. Log locally instead of a Sentry
            # event: capturing every failed position floods Sentry and burns the error
            # quota (FLAWCHESS-5A) for zero actionable signal.
            eval_calls_failed += 1
            logger.warning(
                "eval_drain: engine returned None tuple (game_id=%s ply=%s eval_kind=%s "
                "endgame_class=%s)",
                target.game_id,
                target.ply,
                target.eval_kind,
                target.endgame_class,
            )
            continue

        # Phase 281 (DATA-GAPS #29): the eval of the entry position P is stored on row
        # P-1, the post-move convention of every other writer. This wrote row P before,
        # so entry readers judged the user one move after the phase began. Targets never
        # include ply 0 (_collect_target_specs), so row_ply is never None here.
        row_ply = eval_row_ply(target.ply)
        if row_ply is None:
            continue
        write_rows.append((target.game_id, row_ply, eval_cp, eval_mate))

    await _batch_update_entry_eval_rows(session, write_rows)
    return eval_calls_made, eval_calls_failed


# ---------------------------------------------------------------------------
# Entry-ply lane helpers: claim / mark / collect / classify
# ---------------------------------------------------------------------------


def _entry_claim_sql() -> str:
    """Return the entry-ply canonical claim UPDATE statement, gated when the flag is on.

    Kept separate from _claim_entry_eval_games
    so the byte-identity and narrowing proofs in tests/test_eval_worker_endpoints.py
    can import and assert on this statement directly, mirroring the tier-3/tier-4
    byte-identity technique in tests/services/test_eval_queue.py. Gate-off output
    is the plain claim literal -- no alias, no reformatting,
    only the {gate} suffix ever changes.

    The gate is applied inside the candidate CTE's WHERE (the lease-expiry
    disjunction line), narrowing which rows are ELIGIBLE TO BE CLAIMED -- never on
    the outer UPDATE target -- matching every other lottery/claim site's pattern
    of gating the candidate predicate, not the write target.

    Lock-step: this predicate MUST stay identical to
    _entry_lease_backlog_probe_sql's (app/routers/eval_remote.py) so a probe that
    passes still implies a claimable row exists. If you change one, change both.
    """
    gate = selection_gate_clause("games")
    # Bug fix (2026-11-24): the candidate SELECT used to sit directly in `id IN (...)`. A nested-loop
    # semi join rescans it per outer row, and each rescan skips the rows this same UPDATE already
    # changed, so LIMIT held per rescan and one claim could take more than :batch games. The
    # MATERIALIZED CTE runs the locking SELECT exactly once, whatever join plan Postgres picks.
    return f"""
            WITH candidate AS MATERIALIZED (
                SELECT id FROM games
                WHERE evals_completed_at IS NULL
                  AND (entry_eval_lease_expiry IS NULL OR entry_eval_lease_expiry < now()){(" " + gate) if gate else ""}
                ORDER BY id DESC
                LIMIT :batch
                FOR UPDATE SKIP LOCKED
            )
            UPDATE games
            SET entry_eval_lease_expiry = now() + (:ttl || ' seconds')::interval,
                entry_eval_leased_by = :worker_id
            WHERE id IN (SELECT id FROM candidate)
            RETURNING id
        """


async def _claim_entry_eval_games(
    session: AsyncSession, worker_id: str, batch_size: int, ttl_seconds: int
) -> list[int]:
    """Atomically claim up to batch_size pending entry-ply games (LIFO id DESC) and
    stamp their lease. Returns the list of claimed game IDs.

    Shared by _pick_pending_game_ids (server pool) and /entry-lease (remote
    workers). This is the ONE canonical claim — do not write a second copy.
    Also the one edit that gates both of
    those consumers against benchmark_selection when the gate is on.

    Shape: WITH candidate AS MATERIALIZED (SELECT … FOR UPDATE SKIP LOCKED) UPDATE … RETURNING.
    Mirrors _claim_queued_job (eval_queue_service.py) in both bound-param discipline
    (every value bound as :param, never f-string-interpolated — project Security rule)
    and TTL idiom (:ttl || ' seconds')::interval / str(ttl_seconds).

    Lease ends naturally: _mark_evals_completed stamps evals_completed_at = now() which
    removes the game from the predicate permanently. A crashed claimer's batch is
    reclaimed when entry_eval_lease_expiry < now() (TTL reclaim).
    """
    result = await session.execute(
        sa.text(_entry_claim_sql()),
        {"ttl": str(ttl_seconds), "worker_id": worker_id, "batch": batch_size},
    )
    return [row[0] for row in result.all()]


async def _mark_evals_completed(session: AsyncSession, game_ids: Sequence[int]) -> None:
    """Mark all picked games as eval-complete in one executemany UPDATE.

    Uses Game.__table__ + bindparam discipline (same as Stage 5 executemany in
    import_service.py) to emit invariant SQL (no unique-SQL cache growth).

    Idempotent: calling twice simply re-stamps evals_completed_at with a newer
    timestamp. All `game_ids` are marked regardless of whether they had any
    eval targets — engine (None, None) counts as "evaluated".
    """
    now_ts = datetime.now(timezone.utc)
    # ty: __table__ is typed as FromClause on declarative base, but is a Table at runtime.
    games_table = Game.__table__
    stmt = (
        update(games_table)  # ty: ignore[invalid-argument-type]
        .where(games_table.c.id == bindparam("b_id"))
        .values(evals_completed_at=now_ts)
    )
    await session.execute(stmt, [{"b_id": gid} for gid in game_ids])


async def _collect_eval_targets_from_db(
    session: AsyncSession,
    game_ids: Sequence[int],
    pgn_map: dict[int, str],
) -> list[_EntryPlyEvalTarget]:
    """Load GamePosition metadata for game_ids and derive eval targets.

    Loads (game_id, ply, phase, endgame_class, eval_cp, eval_mate) from
    GamePosition rows, then calls the single-walk per-game target builder.

    This is the entry-ply drain path: it avoids re-running process_game_pgn
    and uses the stored phase/endgame_class from the DB.

    Calls `_collect_eval_targets_per_game` directly (one
    PGN parse + one mainline walk per game) instead of routing through the
    two public wrappers (which would walk the mainline twice).
    """
    result = await session.execute(
        select(
            GamePosition.game_id,
            GamePosition.ply,
            GamePosition.phase,
            GamePosition.endgame_class,
            GamePosition.eval_cp,
            GamePosition.eval_mate,
        ).where(GamePosition.game_id.in_(game_ids))
    )
    rows = result.all()

    # Build game_eval_data: list of (game_id, pgn_text, plies_list)
    game_plies: dict[int, list[PlyData]] = defaultdict(list)
    for row in rows:
        gid, ply, phase, endgame_class, eval_cp, eval_mate = row
        if gid not in pgn_map:
            continue
        ply_data: PlyData = {
            "ply": ply,
            "phase": phase if phase is not None else 0,
            "endgame_class": endgame_class,
            "eval_cp": eval_cp,
            "eval_mate": eval_mate,
            # Fields not needed by eval target collection — provide defaults
            "white_hash": 0,
            "black_hash": 0,
            "full_hash": 0,
            "move_san": None,
            "clock_seconds": None,
            "piece_count": 0,
            "backrank_sparse": False,
            "mixedness": 0,
        }
        game_plies[gid].append(ply_data)

    targets: list[_EntryPlyEvalTarget] = []
    for gid, plies in game_plies.items():
        if gid not in pgn_map:
            continue
        targets.extend(_collect_eval_targets_per_game(gid, pgn_map[gid], plies))
    return targets


async def _classify_and_insert_flaws(
    session: AsyncSession,
    game_ids: Sequence[int],
) -> None:
    """Classify game_flaws for a batch of just-evaluated games and bulk-insert.

    Called in the entry-ply write session AFTER _apply_entry_eval_results and BEFORE
    _mark_evals_completed — so eval_cp is committed before classification reads
    it, and flaw rows commit atomically with the eval results.

    SEQUENTIAL loop — AsyncSession is not safe for concurrent use from multiple
    coroutines (CLAUDE.md hard rule). Batches are at most _DRAIN_BATCH_SIZE (10)
    games from the in-process drain or ENTRY_LEASE_BATCH_SIZE (50) from the remote
    entry-submit path (both in eval_drain.py), a few M+B flaw rows each — well within
    the memory envelope. No asyncio.gather on this session.

    Skips GameNotAnalyzed games silently (chess.com / low eval coverage).
    Per-game classify errors are Sentry-captured and the loop continues (one bad
    game must not abort the whole drain batch).

    Reuses classify_game_flaws (the single classification kernel) and
    flaw_record_to_row (the single FlawRecord→row mapping) so the materialized
    table never drifts from the live kernel.
    """
    games_result = await session.execute(select(Game).where(Game.id.in_(game_ids)))
    games = games_result.scalars().all()

    # N+1 fix (FLAWCHESS-6G): load ALL positions for the batch in ONE query instead of
    # one SELECT per game inside the loop (Sentry flagged the per-game query as N+1 on
    # /api/eval/remote/entry-submit). Group by game_id in Python. The composite FK
    # (game_id, user_id) -> games(id, user_id) guarantees a position's user_id matches
    # its owning game, so filtering on game_id alone preserves the user-scope
    # guard. ORDER BY game_id, ply keeps each game's positions in ply-ASC order, which
    # classify_game_flaws requires.
    positions_by_game: dict[int, list[GamePosition]] = defaultdict(list)
    if games:
        positions_result = await session.execute(
            select(GamePosition)
            .where(GamePosition.game_id.in_([game.id for game in games]))
            .order_by(GamePosition.game_id, GamePosition.ply)
        )
        for pos in positions_result.scalars().all():
            positions_by_game[pos.game_id].append(pos)

    for game in games:
        try:
            positions = positions_by_game.get(game.id, [])

            result = classify_game_flaws(game, positions)
            if "reason" in result:
                # GameNotAnalyzed = chess.com / insufficient eval coverage — no rows.
                # TypedDict is a plain dict at runtime; discriminate on "reason" key.
                continue

            rows = [
                flaw_record_to_row(
                    user_id=game.user_id,
                    game_id=game.id,
                    flaw=flaw,
                )
                for flaw in result
            ]
            await bulk_insert_game_flaws(session, rows)

        except Exception as exc:
            # Per-game errors must not abort the whole drain batch.
            # Never embed variables in the message (CLAUDE.md Sentry rule).
            sentry_sdk.set_context(
                "game_flaws",
                {"game_id": game.id, "user_id": game.user_id},
            )
            sentry_sdk.capture_exception(exc)
            continue
