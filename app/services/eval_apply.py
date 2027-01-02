"""Shared write-path orchestration for the full-ply eval pipeline.

Both live write lanes -- the in-process `_full_drain_tick` (eval_drain.py) and the
atomic-submit worker endpoint (`_apply_atomic_submit`, eval_remote.py) -- consume ONE
shared implementation of:

    - the classify preamble (`_classify_with_overlay`),
    - the flaw diff/upsert (`_classify_and_fill_oracle`),
    - the Path A/B/C completion decision (`apply_completion_decision`),
    - the full-ply eval write + flaw-blob assembly primitives these depend on, and
    - `apply_full_eval(...)`, the shared write_session body both lanes call.

Dependency direction: this module is a LEAF. It must NEVER import from
`app.services.eval_drain` or `app.routers.eval_remote` -- both of those import FROM here.

`_build_flaw_blob_lease_positions` (the tier-4 flaw-blob-only lane) lives here too. That
lane is functionally isolated from the live-submit path: it does NOT share write
semantics with it, whichever file the code lives in.
"""

import asyncio
import io
from collections.abc import Awaitable, Callable, Collection, Coroutine, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal, NamedTuple, TypeVar, cast

import chess
import chess.pgn
import sentry_sdk
import sqlalchemy as sa
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models.eval_jobs import EvalJob
from app.models.game import Game
from app.models.game_best_move import GameBestMove
from app.models.game_flaw import GameFlaw
from app.models.game_position import DEDUP_MAX_PLY, GamePosition
from app.models.opening_position_eval import OpeningPositionEval
from app.repositories.game_flaws_repository import (
    FLAW_BLOB_AND_TACTIC_COLUMNS,
    TACTIC_TAG_COLUMNS,
    bulk_insert_game_flaws,
    bulk_update_game_flaw_rows,
    bulk_update_tactic_tags,
    clear_maia_flaws_completed,
    delete_flaw_plies,
    flaw_record_to_row,
)
from app.repositories.worker_heartbeat_repository import upsert_worker_heartbeat
from app.schemas.eval_remote import (
    MAX_SUBMIT_EVALS,
    AtomicBlobNode,
    BestMoveLeasePosition,
    BestMoveSubmitRequest,
    BestMoveSubmitResponse,
    FlawBlobLeasePosition,
    FlawBlobSubmitEval,
)
from app.schemas.normalization import Platform, TimeControlBucket
from app.services import engine as engine_service
from app.services import maia_engine
from app.services.accuracy_acpl import compute_game_accuracy_acpl
from app.services.best_move_candidates import (
    mover_color_for_ply,
    passes_inaccuracy_gate,
    pinned_elo_for_mover,
)
from app.services.flaws_service import (
    FlawRecord,
    GameFlawsResult,
    _classify_tactic_gated,
    _recompute_fen_map,
    classify_game_flaws,
    count_game_severities,
)
from app.services.eval_queue_service import derived_pick_done_at
from app.services.eval_utils import derive_is_lichess_eval_game
from app.core.pv_lines import PvNode, pack_pv_lines
from app.services.maia_engine import score_move
from app.services.normalization import is_correspondence_time_control
from app.services.opening_lookup import find_opening_ply_count
from app.services.ply_numbering import WHITE_START_PLY, first_ply, index_by_ply

# Max drain ticks that may leave a non-terminal hole before
# the game is stamped complete anyway (with one aggregated warning/Sentry event).
# A deterministically-unevaluable ply cannot loop forever. Pool
# outages (all-fail circuit breaker) do NOT consume attempts, so a
# transient outage cannot exhaust the budget and silently drop coverage.
#
# Why 5 and not 3: re-leases are incremental, so a retry re-sends only the
# still-missing plies and an extra attempt costs a handful of positions, not a
# whole game. Prod measured 9,988 games reaching the 3rd attempt, ALL of them
# hole-free afterwards with no 4th attempt behind them: the budget, not the
# engine, was the binding constraint.
MAX_EVAL_ATTEMPTS: int = 5

# Dedup only in the opening region. Aliased from the model constant (single
# source of truth).
_DEDUP_MAX_PLY: int = DEDUP_MAX_PLY

# A cached opening pv shorter than this many plies is treated exactly like a NULL pv.
# Bug-fix note: until the engine fix on main (`_select_final_infos`), about a quarter of
# 1M-node lines were cut to 1-2 plies by a final aspiration-window bound line, and the
# opening cache (opening_position_eval) stored and re-served them to every later game
# (SEED-261112-s4v). A 1-2 ply cached pv is therefore "missing": it does not omit the
# position from a remote lease, it is never transplanted into a game, and a fresh search
# with a strictly longer pv heals it (eval_drain._cached_pv_heals). This is the ONE place
# the rule is defined; pv_ply_count / cached_pv_usable below are its only readers.
# Accepted cost: a genuinely short line (mate in 1-2, or a line ending in a terminal
# position inside the opening) is re-searched each time it appears and never healed,
# deliberately without special-casing.
CACHED_PV_MIN_PLIES: int = 3


def pv_ply_count(pv: str | None) -> int:
    """Number of plies in a space-joined UCI pv string (0 for None or empty)."""
    return len(pv.split()) if pv else 0


def cached_pv_usable(pv: str | None) -> bool:
    """True when a cached pv is long enough to omit/transplant/keep (>= CACHED_PV_MIN_PLIES)."""
    return pv_ply_count(pv) >= CACHED_PV_MIN_PLIES


# Namespace for the per-game write
# advisory-lock key space (see `_game_write_lock_key` below), packed into the
# HIGH 32 bits of a bigint key. Value is the ASCII bytes of "FLAW" read as one
# big-endian uint32 (0x46='F', 0x4C='L', 0x41='A', 0x57='W'). Exists so this key
# space can never collide with another advisory-lock user of this database —
# `tests/conftest.py`'s template-clone serialization already occupies
# `_TEMPLATE_ADVISORY_LOCK_KEY = 7_777_777_777`, which is far below
# `_GAME_WRITE_LOCK_NAMESPACE << 32` (~5.07e18), so the two spaces are provably
# disjoint.
_GAME_WRITE_LOCK_NAMESPACE: int = 0x464C4157
# Low-32-bit mask applied to game_id when packing the key (see
# `_game_write_lock_key`).
_GAME_WRITE_LOCK_MASK: int = 0xFFFFFFFF

# FLAWCHESS-A0: PostgreSQL SQLSTATE for a foreign-key violation. Used by
# `commit_unless_game_deleted` below to narrowly distinguish "the game this
# write referenced was deleted mid-write" from any other integrity error.
_PG_FOREIGN_KEY_VIOLATION_SQLSTATE = "23503"


def _game_write_lock_key(game_id: int) -> int:
    """Pack `game_id` into a single bigint key for `pg_advisory_xact_lock(bigint)`.

    (1) Why the single-argument bigint form rather than the two-argument
    `pg_advisory_xact_lock(int4, int4)` form: `games.id` is BIGINT in the actual
    schema (`alembic/versions/20260311_133123_dcef507678d8_initial_schema.py`
    line 25), so a game id is not guaranteed to fit in int4 — even though
    today's max game id is far below the int4 ceiling.

    (2) PostgreSQL keeps the int8 and two-int4 advisory key spaces separate
    internally (`pg_locks.objsubid` is 1 for the single-bigint form vs 2 for the
    two-int4 form), so packing a namespace into the high bits here deliberately
    mirrors the two-argument form's classid/objid split without sharing its
    key space.

    (3) The `& _GAME_WRITE_LOCK_MASK` means two game ids congruent modulo 2**32
    would share a key — harmless in practice (that is 4.29 billion games apart)
    but stated here so nobody has to re-derive it from the bit math.
    """
    return (_GAME_WRITE_LOCK_NAMESPACE << 32) | (game_id & _GAME_WRITE_LOCK_MASK)


# ---------------------------------------------------------------------------
# Full-ply eval targets: dataclass + helpers
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _FullPlyEvalTarget:
    """One position scheduled for full-ply eval.

    ply: game_positions.ply (0-indexed; 0 = initial position before first move)
    full_hash: for dedup batch-lookup at ply <= _DEDUP_MAX_PLY
    board: board snapshot for the engine call (if not dedup'd)
    eval_cp / eval_mate: the row's CURRENT stored values from the DB. Carried so
        the drain can skip engine calls for plies whose result would be
        discarded by the existing-eval preservation gate anyway, and so the
        write path's belt-and-braces preservation check needs no row re-scan.
    best_move: never populated (always None); best moves travel in engine_result_map /
        dedup_map.
    is_terminal: True for the post-game terminal-position target. Under
        the post-move convention the eval stored at the LAST played move's row is
        the eval of the position AFTER that move (the terminal position), so the
        terminal board is evaluated as the pos_eval[k+1] donor for the last real row
        (lichess-eval games: only when lichess gave that row no eval, see
        `_lichess_gap_eval`). Its row is the final game_positions row, which has no
        move: no eval and no best move are ever written there, only the pv when the
        last move is a flaw (`_write_flaw_pvs`, all games). Never dedup'd.
    """

    game_id: int
    ply: int
    full_hash: int
    board: chess.Board
    eval_cp: int | None
    eval_mate: int | None
    best_move: str | None = None
    is_terminal: bool = False
    ends_game: bool = False
    """True for the single real (non-terminal) row whose move ENDS the game
    (resulting position is_game_over()). Under post-move storage its after-eval is the
    game-over terminal, which is deliberately unevaluable and never gets a donor, so its
    NULL post-move eval is legitimate — never counted as a hole."""

    move_uci: str | None = None
    """The UCI of the move PLAYED from this ply's board, captured
    during the existing PGN walk in _collect_full_ply_targets (no re-parse,
    no fresh query). Compared against the ply's Stockfish best_move to find played==best
    gem candidates. None for the terminal donor (no move is played from it)."""

    move_san: str | None = None
    """The SAN of the move PLAYED from this ply's board, in the same
    dialect openings.tsv uses (via chess.Board.san). Feeds find_opening_ply_count's
    out-of-book test without re-parsing the PGN. None for the terminal donor."""

    stored_best_move: str | None = None
    """The row's CURRENT stored best_move from the DB (game_positions.best_move),
    the lichess-eval analog of eval_cp/eval_mate above. Threaded ONLY by the atomic-submit
    path (which alone passes preserve_existing_evals=True); the local drain leaves it None
    (default) since it re-evaluates the whole game each tick. Used by
    `_is_lichess_best_move_hole` to skip counting an already-resolved lichess ply that a
    re-lease worker transiently re-fails — eval_cp/eval_mate is useless as that signal for
    lichess rows (they always carry a non-NULL %eval from import)."""


def has_unanalyzable_root(pgn_text: str) -> bool:
    """True when `_collect_full_ply_targets` can never yield a target for this PGN (pure).

    Covers the two start-of-game exits of `_collect_full_ply_targets`: no game in the text,
    and a start position that fails `Board.is_valid()` (a chess.com custom-position game
    with, say, 16 white pawns). Such a game is stamped complete with NULL evals on purpose,
    so a reader that treats NULL evals as holes (`resweep_holed_games`) must ask here first.

    Reads the headers only (the start position is fully described by the SetUp/FEN
    headers), so it is cheap enough to run over a batch of stored PGNs. A FEN header that
    does not parse is NOT reported: the drain does not stamp such a game through the
    no-targets path, so its behaviour stays what it was.
    """
    headers = chess.pgn.read_headers(io.StringIO(pgn_text))
    if headers is None:
        return True
    try:
        return not headers.board().is_valid()
    except ValueError:
        return False


def _collect_full_ply_targets(
    game_id: int,
    pgn_text: str,
    game_positions_rows: Sequence[tuple[int, int, int | None, int | None]],
    include_terminal: bool = False,
    stored_best_move_by_ply: dict[int, str | None] | None = None,
) -> list[_FullPlyEvalTarget]:
    """Collect one target per ply, with an optional terminal eval-donor.

    game_positions_rows: (ply, full_hash, eval_cp, eval_mate) loaded from DB.

    stored_best_move_by_ply: optional ply -> current DB best_move map. Only the
    atomic-submit path (preserve_existing_evals=True) passes it, to seed each target's
    `stored_best_move` so the lichess-eval hole-counter can skip an already-resolved ply
    that a re-lease worker transiently re-fails. The drain omits it (default None) — its
    targets keep stored_best_move=None, which is a no-op under preserve_existing_evals=False.

    Per-ply targets snapshot the PRE-PUSH board (the position BEFORE the move at
    that ply), so the engine's eval is the eval OF that position and its best_move
    is the best move FROM it — both position-/decision-keyed. The POST-MOVE storage
    shift (eval stored at row k = eval of the position AFTER move k) is applied
    later, at write time, in `_post_move_eval`.

    include_terminal: when True, append ONE extra terminal target for
    the post-game board (the position after the final push). Under the post-move
    convention the last played move's stored eval is the eval of that terminal
    position, so it must be evaluated. The terminal target has `is_terminal=True`,
    `ply = the game's last ply` (the final game_positions row, which has no move),
    and is never dedup'd. Its eval is written as the last move's post-move eval (for
    lichess-eval games only when lichess gave that move none); its pv is written on the final row by `_write_flaw_pvs` when the last
    move is a flaw, for every game. The full-ply lanes (lease, atomic submit, local drain)
    pass include_terminal=True for lichess `%eval` games too.

    Bug fix (Phase 274, SEED-261205-t3l): those lanes used to pass False for lichess-eval
    games, on the reasoning that their evals are never shifted and need no terminal eval
    donor. The terminal search is also the only source of the refutation line of a
    last-move flaw, so every such flaw got a permanent `[]` line. The tier-4b best-move
    lanes still pass False: they write no pv.

    Returns [] on PGN parse failure or None game.
    """
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except Exception as exc:
        # The PGN was already parsed at import; a raise here is a bug or data
        # corruption, and returning [] silently leaves a permanent eval hole.
        sentry_sdk.set_tag("source", "full_eval")
        sentry_sdk.set_context("full_eval", {"game_id": game_id, "stage": "pgn_parse"})
        sentry_sdk.capture_exception(exc)
        return []
    if game is None:
        return []

    # Build ply -> (full_hash, eval_cp, eval_mate) lookup from DB rows
    ply_meta: dict[int, tuple[int, int | None, int | None]] = {
        ply: (fh, cp, mt) for ply, fh, cp, mt in game_positions_rows
    }

    stored_bm = stored_best_move_by_ply or {}
    board = game.board()
    if not board.is_valid():
        # Bug fix: a chess.com custom-position game
        # can start from a root that no legal game reaches (e.g. 16 white pawns).
        # Stockfish crashes on such boards and returns garbage on the rest, so the
        # game is unanalyzable end to end. Returning [] here is the single choke
        # point for every lane (local drain, tier-4b bestmove, remote lease/submit,
        # opening_cache_repair): with no targets the drain stamps the game complete
        # through the no-holes path and it leaves the eval lottery for good, exactly
        # like a game whose stored PGN fails to parse. Not a Sentry event — the data
        # is what chess.com served, and the games are still importable and viewable.
        return []
    targets: list[_FullPlyEvalTarget] = []
    # A row 0 in a Black-to-move game means rows from before the Phase 293 repair, numbered from
    # 0. Following them keeps each board on its own full_hash: one ply off, the opening cache
    # would store this position's eval under the next position's hash.
    start_ply = WHITE_START_PLY if WHITE_START_PLY in ply_meta else first_ply(board)
    last_ply = start_ply
    for ply, node in enumerate(game.mainline(), start=start_ply):
        last_ply = ply + 1
        meta = ply_meta.get(ply)
        if meta is not None:
            fh, cp, mt = meta
            # Capture the played move's UCI/SAN from the SAME walk
            # (no re-parse, no fresh query). SAN is computed on the
            # pre-push board so it uses openings.tsv's dialect (O-O castling etc.).
            move_san: str | None
            try:
                move_san = board.san(node.move)
            except Exception as exc:
                # Illegal moves never reach the mainline (read_game stops and
                # records them in game.errors), so a SAN failure here is a
                # genuine bug; None only drops the played-move badge.
                sentry_sdk.set_tag("source", "full_eval")
                sentry_sdk.set_context("full_eval", {"game_id": game_id, "ply": ply})
                sentry_sdk.capture_exception(exc)
                move_san = None
            targets.append(
                _FullPlyEvalTarget(
                    game_id=game_id,
                    ply=ply,
                    full_hash=fh,
                    board=board.copy(),
                    eval_cp=cp,
                    eval_mate=mt,
                    stored_best_move=stored_bm.get(ply),
                    move_uci=node.move.uci(),
                    move_san=move_san,
                )
            )
        board.push(node.move)
    # board is now the terminal position. Under post-move storage it is the
    # after-eval donor for the last played move. full_hash is 0 (unused:
    # terminal targets are excluded from dedup and never written by full_hash).
    #
    # Skip a GAME-OVER terminal (checkmate/stalemate/insufficient material): the
    # engine cannot search a finished position (evaluate_nodes_multipv2 would error
    # or return a degenerate result), and a mating/stalemating final move is the
    # best move, never a flaw to assess. Games that ended by resignation/timeout
    # leave a normal (not game-over) final board, so the last move IS assessable
    # (a pre-resignation blunder gets its after-eval).
    has_moves = last_ply > start_ply
    if include_terminal and has_moves and not board.is_game_over():
        targets.append(
            _FullPlyEvalTarget(
                game_id=game_id,
                ply=last_ply,
                full_hash=0,
                board=board.copy(),
                eval_cp=None,
                eval_mate=None,
                is_terminal=True,
            )
        )
    elif include_terminal and has_moves and board.is_game_over():
        # The final board is game-over (checkmate/stalemate/insufficient
        # material), which means the last real move was the game-ending move. Its
        # post-move eval is the unevaluable terminal position — legitimately NULL,
        # not a hole. Mark ends_game=True on the last real target (ply = last_ply - 1)
        # so _apply_full_eval_results skips it in the failed_ply_count counter.
        game_ending_ply = last_ply - 1
        for target in reversed(targets):
            if target.ply == game_ending_ply:
                target.ends_game = True
                break
    return targets


async def _fetch_dedup_evals(
    session: AsyncSession,
    full_hashes: Sequence[int],
) -> dict[int, tuple[int | None, int | None, str | None, str | None]]:
    """Batch-fetch a position's OWN eval + best_move + pv for opening-region hashes.

    Reads the position-keyed opening_position_eval cache rather than self-joining
    game_positions. The cache is a hash-unique relation keyed by full_hash, so the lookup
    is a PK index scan (~1-5 ms) where a DISTINCT-ON self-join took ~8.4 s.
    eval_cp/eval_mate are the eval OF the requested position and best_move is the
    engine's decision FROM it.

    Read-side guards (ply <= DEDUP_MAX_PLY, not is_terminal) live in the caller; this
    function only backs the lookup with the cache.

    Filters to `confirmed IS TRUE` — a candidate row (one
    source so far, not yet agreed by a second independent game) is never transplanted
    into another game. This is the ONLY place the confirmed filter lives:
    eval_remote._fetch_cached_opening_hashes delegates to this function for the
    lease-omit path, so it inherits the filter for free. Do not add a second filter
    there, or the two read paths can drift.

    Returns {full_hash: (eval_cp, eval_mate, best_move, pv)} for CONFIRMED hashes
    present in the cache. pv is the cached PV string FROM the position; it is None for
    a NULL row (written before the pv column existed or not yet backfilled) OR for a pv
    shorter than CACHED_PV_MIN_PLIES (a truncated engine line, see that constant). The
    normalization lives here, the single read choke point for both lanes, so the lease
    omission and the transplant treat a short pv exactly like a missing one.
    """
    if not full_hashes:
        return {}
    result = await session.execute(
        select(
            OpeningPositionEval.full_hash,
            OpeningPositionEval.eval_cp,
            OpeningPositionEval.eval_mate,
            OpeningPositionEval.best_move,
            OpeningPositionEval.pv,
        ).where(
            OpeningPositionEval.full_hash.in_(full_hashes),
            OpeningPositionEval.confirmed.is_(True),
        )
    )
    # Bug-fix: a 1-2 ply cached pv (truncated engine line, see CACHED_PV_MIN_PLIES) reads
    # as None so it is neither lease-omitted nor transplanted; eval/best_move stay valid.
    return {
        row[0]: (row[1], row[2], row[3], row[4] if cached_pv_usable(row[4]) else None)
        for row in result.all()
    }


def _resolve_full_eval(
    target: _FullPlyEvalTarget,
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
) -> tuple[int | None, int | None, str | None, str | None]:
    """Resolve a target's POSITION-keyed eval + decision best_move/pv (pure).

    Returns (eval_cp, eval_mate, best_move, pv_string) where eval_cp/eval_mate are
    the eval OF this target's own position (the engine evaluated the pre-push
    board, or the dedup map supplies the same position-keyed value) and
    best_move/pv are the engine's best move + PV FROM this position. This function
    does NOT apply the post-move storage shift — that is done at write time in
    `_post_move_eval`, so the same +1 lives in exactly one place.

    Priority: dedup hit (opening region only) > engine result >
    (None, None, None, None) hole. pv_string is always None for dedup'd
    positions here — the dedup map's cached pv (element [3]) is intentionally NOT
    surfaced through this function, which only feeds _apply_full_eval_results'
    eval/best_move writes. The cached pv is merged into engine_result_map upstream
    at submit time instead, so flaw-adjacent PV writes still happen elsewhere.
    """
    if not target.is_terminal and target.ply <= _DEDUP_MAX_PLY and target.full_hash in dedup_map:
        eval_cp, eval_mate, best_move, _pv = dedup_map[target.full_hash]
        return eval_cp, eval_mate, best_move, None
    return engine_result_map.get(target.ply, (None, None, None, None))


def _post_move_eval(
    pos_eval: dict[int, tuple[int | None, int | None]],
    ply: int,
) -> tuple[int | None, int | None]:
    """Post-move storage shift — the SINGLE site of the +1.

    Under the post-move convention the eval stored at row `ply` is the eval of
    the position AFTER the move at `ply`, i.e. the eval of the NEXT position
    (`ply + 1`). `pos_eval` is the position-keyed eval map (eval OF each ply's
    position, including the terminal ply that follows the last move). For the
    last real row, `ply + 1` is the terminal position. A missing next-ply eval
    (engine hole at ply+1, or no terminal donor) yields a (None, None) NULL hole.
    """
    return pos_eval.get(ply + 1, (None, None))


async def _batch_update_best_move_rows(
    session: AsyncSession,
    game_id: int,
    bm_rows: list[tuple[int, str]],
) -> None:
    """Emit ONE batched UPDATE for best_move-only rows (FLAWCHESS-6B).

    Used by _apply_full_eval_results for:
    - lichess-eval game plies (best_move only; evals preserved untouched)
    - engine-game plies that have a best_move but a NULL post-move eval (hole rows
      where best_move is still available — written independently of eval)

    Uses CAST() instead of :: cast syntax: asyncpg's named-param rewrite ($N)
    occurs before the server parses the SQL, so `::` adjacent to a $N placeholder
    raises a syntax error. CAST() is the portable equivalent.

    Guard: empty input is a no-op (no zero-row VALUES UPDATE is emitted).
    Sequential execute on caller-owned session — no asyncio.gather (CLAUDE.md).
    """
    if not bm_rows:
        return
    params: dict[str, int | str] = {"game_id": game_id}
    values_parts: list[str] = []
    for i, (ply, bm) in enumerate(bm_rows):
        params[f"ply_{i}"] = ply
        params[f"bm_{i}"] = bm
        values_parts.append(f"(CAST(:ply_{i} AS smallint), CAST(:bm_{i} AS varchar))")
    values_sql = ", ".join(values_parts)
    sql = sa.text(
        f"UPDATE game_positions"  # noqa: S608 — no user input; params are bound
        f" SET best_move = v.best_move"
        f" FROM (VALUES {values_sql}) AS v(ply, best_move)"
        f" WHERE game_positions.game_id = :game_id"
        f" AND game_positions.ply = v.ply"
    )
    await session.execute(sql, params)


async def _batch_update_pv_rows(
    session: AsyncSession,
    game_id: int,
    pv_rows: list[tuple[int, str]],
) -> None:
    """Emit ONE batched UPDATE writing pv (principal variation) for the given plies.

    Used by `_write_flaw_pvs`; keyed by (game_id, ply). pv is unbounded Text
    (PostgreSQL won't reject it at the column level).

    Does NOT catch exceptions — callers decide fault tolerance. The drain wraps the
    call in its own try/except so a PV write failure never aborts the flaw rows +
    oracle counts already written in the same transaction.

    Uses CAST() rather than :: cast syntax for asyncpg compatibility (same reason
    as _batch_update_best_move_rows). Guard: empty input is a no-op (no zero-row
    VALUES UPDATE). Sequential execute on caller-owned session — no asyncio.gather
    (CLAUDE.md).
    """
    if not pv_rows:
        return
    params: dict[str, int | str] = {"game_id": game_id}
    values_parts: list[str] = []
    for i, (ply, pv) in enumerate(pv_rows):
        params[f"ply_{i}"] = ply
        params[f"pv_{i}"] = pv
        values_parts.append(f"(CAST(:ply_{i} AS smallint), CAST(:pv_{i} AS text))")
    values_sql = ", ".join(values_parts)
    sql = sa.text(
        f"UPDATE game_positions"  # noqa: S608 — no user input; params are bound
        f" SET pv = v.pv"
        f" FROM (VALUES {values_sql}) AS v(ply, pv)"
        f" WHERE game_positions.game_id = :game_id"
        f" AND game_positions.ply = v.ply"
    )
    await session.execute(sql, params)


async def _batch_update_eval_rows(
    session: AsyncSession,
    game_id: int,
    eval_rows: list[tuple[int, int | None, int | None, str | None]],
) -> None:
    """Emit ONE batched UPDATE for eval-bearing engine rows (FLAWCHESS-6B).

    Each row carries (ply, eval_cp, eval_mate, best_move). eval_cp/eval_mate are
    always non-NULL (at least one is set) and overwrite unconditionally. best_move
    may be NULL: it is sourced from THIS ply's resolution while the eval is the
    post-move eval of ply+1 (a different resolution), so an eval-bearing row can
    legitimately carry best_move=None. We must NOT clobber a previously-written
    best_move in that case (re-submit / retry path), so best_move is written via
    COALESCE(v.best_move, existing): only overwritten when present.

    Uses CAST() instead of :: cast syntax for asyncpg compatibility (same reason
    as _batch_update_best_move_rows).

    Guard: empty input is a no-op (no zero-row VALUES UPDATE is emitted).
    Sequential execute on caller-owned session — no asyncio.gather (CLAUDE.md).
    """
    if not eval_rows:
        return
    params: dict[str, int | str | None] = {"game_id": game_id}
    values_parts: list[str] = []
    for i, (ply, eval_cp, eval_mate, bm) in enumerate(eval_rows):
        params[f"ply_{i}"] = ply
        params[f"ecp_{i}"] = eval_cp
        params[f"emt_{i}"] = eval_mate
        params[f"bm_{i}"] = bm
        values_parts.append(
            f"(CAST(:ply_{i} AS smallint),"
            f" CAST(:ecp_{i} AS smallint),"
            f" CAST(:emt_{i} AS smallint),"
            f" CAST(:bm_{i} AS varchar))"
        )
    values_sql = ", ".join(values_parts)
    sql = sa.text(
        f"UPDATE game_positions"  # noqa: S608 — no user input; params are bound
        f" SET eval_cp = v.eval_cp, eval_mate = v.eval_mate,"
        f" best_move = COALESCE(v.best_move, game_positions.best_move)"
        f" FROM (VALUES {values_sql}) AS v(ply, eval_cp, eval_mate, best_move)"
        f" WHERE game_positions.game_id = :game_id"
        f" AND game_positions.ply = v.ply"
    )
    await session.execute(sql, params)


EngineRowStatus = Literal["legit_null", "first_resolved", "resolved", "kept", "hole"]
"""How one engine-game row stands after a submit, see `_classify_engine_row`."""


def _is_dedup_hit(
    target: _FullPlyEvalTarget,
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
) -> bool:
    """True when `_resolve_full_eval` fills this target from the opening cache."""
    return not target.is_terminal and target.ply <= _DEDUP_MAX_PLY and target.full_hash in dedup_map


def _classify_engine_row(
    target: _FullPlyEvalTarget,
    next_target: _FullPlyEvalTarget | None,
    next_eval: tuple[int | None, int | None],
    next_best_move: str | None,
    next_is_dedup_hit: bool,
) -> EngineRowStatus:
    """Classify row k of a plain engine game on the atomic-submit path (pure, no I/O).

    Row k stores the eval of position k+1 (post-move), so the question is always about
    position k+1: `next_target` is its target (None when it has neither a row nor a
    terminal donor), `next_eval` / `next_best_move` are what THIS submit resolved for it,
    and `next_is_dedup_hit` says the opening cache filled it.

    Bug fix (SEED-261202-k8r, Phase 271): the old test (`_is_engine_hole`) read "row k
    already has an eval" as "position k+1 was searched in an earlier round". That is
    false for an import-time entry eval, which is the eval of position k itself (no
    shift) and is written without any search of k+1. A failed search of entry+1 was
    therefore no hole, the game stamped complete, the stale entry eval stayed and the
    best move at entry+1 stayed NULL. The resolved signal is now the position's OWN best
    move: one search yields the eval and the best move together, and the entry pass
    never writes a best move.

    Statuses:
    - "legit_null": the move ends the game, there is no position k+1 to evaluate.
    - "first_resolved": a worker resolved position k+1 for the first time. This is the
      ONLY status that counts as progress (charge-free round). It always leaves a
      permanent trace (a best move at row k+1, written with COALESCE and never cleared;
      for the last row an eval at row k, never set back to NULL), so each row can reach
      it at most once. That bound is what makes the retry loop terminate.
    - "resolved": resolved in this submit, but not for the first time by a worker (a
      repeat search, or an opening-cache fill).
    - "kept": not resolved in this submit, but searched in an earlier round. The stored
      eval is kept, no hole.
    - "hole": not resolved in this submit and never searched. Counted.

    Non-last rows: a worker result resolves position k+1 only when it carries an eval AND
    a best move. An eval without a best move is still written by the caller, but the
    position stays a hole and is retried: it leaves no best move behind, so counting it as
    resolved would count the same row as progress in every round. A cache fill resolves
    the position whatever its cached best move is (some cache rows have none), and never
    counts as progress for the same reason.

    Last row (position k+1 is the terminal donor, or absent): the terminal position has
    no row and so no best move. The signal stays eval-based, as before the fix. An entry
    eval on the last row plus a failed terminal search therefore stays undetected
    (accepted, Phase 271 P-4).
    """
    if target.ends_game:
        return "legit_null"
    has_eval_now = next_eval[0] is not None or next_eval[1] is not None
    has_stored_eval = target.eval_cp is not None or target.eval_mate is not None

    if next_target is None or next_target.is_terminal:
        if has_eval_now:
            return "resolved" if has_stored_eval else "first_resolved"
        return "kept" if has_stored_eval else "hole"

    searched_before = next_target.stored_best_move is not None
    if has_eval_now and next_is_dedup_hit:
        return "resolved"
    if has_eval_now and next_best_move is not None:
        return "resolved" if searched_before else "first_resolved"
    return "kept" if (has_stored_eval and searched_before) else "hole"


START_POSITION_STATUS_KEY: int = -1
"""Key of the start position's entry in `_engine_row_statuses`. Row k answers for position
k + 1, so position 0 has no row that answers for it; it gets this pseudo-row."""


def _classify_start_position(
    start_target: _FullPlyEvalTarget,
    best_move_now: str | None,
    is_dedup_hit: bool,
) -> EngineRowStatus:
    """Was position 0 searched? (pure). Same statuses as `_classify_engine_row`.

    The eval of position 0 is stored nowhere, so the only trace of its search is the best
    move in row 0. Without this check a failed search of an uncached start position (a
    custom start position, a cold cache) was never a hole and row 0 kept a NULL best move
    for good (Phase 271 review finding)."""
    if is_dedup_hit:
        return "resolved"
    searched_before = start_target.stored_best_move is not None
    if best_move_now is not None:
        return "resolved" if searched_before else "first_resolved"
    return "kept" if searched_before else "hole"


def _engine_row_statuses(
    targets: Sequence[_FullPlyEvalTarget],
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
) -> dict[int, EngineRowStatus]:
    """`_classify_engine_row` for every non-terminal row of one submit, plus the start
    position under START_POSITION_STATUS_KEY (pure).

    The single source for the hole count (`_apply_full_eval_results`), the progress count
    (`_count_prior_holes`) and the Path C report, so the three cannot drift apart.
    """
    target_by_ply = {t.ply: t for t in targets}
    statuses: dict[int, EngineRowStatus] = {}
    start_target = target_by_ply.get(0)
    if start_target is not None and not start_target.is_terminal:
        statuses[START_POSITION_STATUS_KEY] = _classify_start_position(
            start_target,
            _resolve_full_eval(start_target, dedup_map, engine_result_map)[2],
            _is_dedup_hit(start_target, dedup_map),
        )
    for target in targets:
        if target.is_terminal:
            continue
        next_target = target_by_ply.get(target.ply + 1)
        if next_target is None:
            next_eval: tuple[int | None, int | None] = (None, None)
            next_best_move: str | None = None
        else:
            cp, mate, next_best_move, _pv = _resolve_full_eval(
                next_target, dedup_map, engine_result_map
            )
            next_eval = (cp, mate)
        statuses[target.ply] = _classify_engine_row(
            target,
            next_target,
            next_eval,
            next_best_move,
            next_target is not None and _is_dedup_hit(next_target, dedup_map),
        )
    return statuses


def _is_lichess_best_move_hole(target: _FullPlyEvalTarget, preserve_existing_evals: bool) -> bool:
    """Decide whether a NULL best_move on a lichess-eval ply is a genuine hole.

    The lichess-eval analog of the engine-game hole test (`_classify_engine_row`). A lichess-eval game always re-leases
    its FULL position set (the redundancy filter is bypassed for these games in
    `_build_lease_positions`), so a NULL best_move normally means the worker genuinely
    FAILED this ply — a real hole that must hold the game back for a bounded Path-B retry.

    The ONE exception: under a
    re-lease (preserve_existing_evals=True) a ply whose best_move was already
    written in a prior attempt can still be re-leased and transiently re-fail on the SAME
    ply that already has a good value stored. That is not a fresh failure, so it must not
    be counted — otherwise a game with complete best-move coverage burns an unneeded retry
    cycle. `target.stored_best_move` (not eval_cp/eval_mate — lichess rows always carry a
    non-NULL %eval from import) is the correct "already resolved" signal here.

    Returns True (a genuine hole, counted toward failed_ply_count) otherwise.
    """
    if preserve_existing_evals and target.stored_best_move is not None:
        return False
    return True


def _lichess_gap_eval(
    target: _FullPlyEvalTarget,
    pos_eval: dict[int, tuple[int | None, int | None]],
) -> tuple[int | None, int | None]:
    """Our post-move eval for a lichess-eval row that lichess left without one (pure).

    Returns (None, None) when the row already has an eval: a stored eval is never replaced.

    Bug fix (DATA-GAPS #31, SEED-261210-t2h): a lichess analysis can stop before the game
    does. It ends after 200 plies, and some short games lack `%eval` on their last moves.
    The pass searched those positions and dropped the evals, so the rows stayed empty for
    good. With less than EVAL_COVERAGE_MIN covered, `classify_game_flaws` rejected the game
    and it had no flaw rows next to lichess's own mistake and blunder counts; above that,
    the rest of the game was silently never classified.

    A row that stays empty is a hole (counted by the caller), except the row of a
    game-ending move: there is no position after it to search, as in engine games."""
    if target.eval_cp is not None or target.eval_mate is not None:
        return None, None
    return _post_move_eval(pos_eval, target.ply)


def _is_lichess_terminal_hole(
    target: _FullPlyEvalTarget,
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
) -> bool:
    """True when the terminal target of a lichess-eval game came back without a pv.

    Phase 274 (SEED-261205-t3l, CONTEXT D-2): the terminal of a lichess-eval game is
    searched for its pv (the refutation line of a last-move flaw); its eval is used only
    when lichess gave the last move none (`_lichess_gap_eval`). A missing pv is a hole so the game is retried instead of stamped with a line
    tier 4 can only turn into `[]`. Counted whether or not the last move is a flaw: the
    hole count runs before the classification."""
    return target.is_terminal and not engine_result_map.get(target.ply, (None, None, None, None))[3]


def _count_prior_holes(
    targets: Sequence[_FullPlyEvalTarget],
    is_lichess_eval_game: bool,
    stored_eval_predates_engine: bool = False,
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]] | None = None,
    engine_result_map: (
        dict[int, tuple[int | None, int | None, str | None, str | None]] | None
    ) = None,
) -> int:
    """Count the plies that were unresolved BEFORE this write, for the progress test.

    `apply_completion_decision` treats a round as charge-free when the returned count is
    larger than the round's `failed_ply_count`. Pure, no I/O, no session.

    lichess-eval games (is_lichess_eval_game=True) OR stored_eval_predates_engine=True
    (tier3-branch-b-one-ply-stamp fix — derive_raw_lichess_eval_game, homogenization-
    invariant: True for a homogenized lichess-arm game even though is_lichess_eval_game
    reads False for it): a target counts as a prior hole when its `stored_best_move`
    is None (mirrors `_is_lichess_best_move_hole`'s resolved-ply signal) — eval_cp is
    NOT a trustworthy "already resolved" signal for either population, since it is
    populated at IMPORT time, not by an engine call. Read from the target's PRE-WRITE
    snapshot. Unchanged by Phase 271.

    Plain engine games: holes of this round plus the rows a worker resolved for the
    first time in it (`_engine_row_statuses`).

    Bug fix (Phase 271, found while moving the resolved signal to the best move): the
    count used to be taken from the stored state alone, as the mirror image of the hole
    test. With the best move as the signal that is not safe: a cached opening whose cache
    row has no best move, or a worker result with an eval and no best move, would be a
    prior hole in EVERY round without ever being a hole of the round. `failed < prior`
    would then hold forever and a game with one permanently failing position would never
    be charged an attempt and never reach Path C. Counting "first resolved by a worker"
    directly makes the difference exactly the rows that left a permanent trace.
    """
    if is_lichess_eval_game or stored_eval_predates_engine:
        return sum(1 for t in targets if not t.is_terminal and t.stored_best_move is None)
    statuses = _engine_row_statuses(targets, dedup_map or {}, engine_result_map or {})
    return sum(1 for status in statuses.values() if status in ("hole", "first_resolved"))


async def _apply_full_eval_results(
    session: AsyncSession,
    targets: Sequence[_FullPlyEvalTarget],
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    is_lichess_eval_game: bool,
    preserve_existing_evals: bool = False,
    stored_eval_predates_engine: bool = False,
) -> int:
    """Write POST-MOVE evals + best_move to GamePosition rows.

    preserve_existing_evals: the atomic-submit path passes True. A position that fails in
    this round but was searched in an earlier one is then not a hole and its stored eval
    is kept (`_classify_engine_row`, status "kept"). Since Phase 271 the lease is full in
    every round, so a position absent from the submit has FAILED in this round; it was
    not left out on purpose. The local drain leaves this False (it re-evaluates the whole
    game each tick and counts every NULL after-eval), so its behavior is unchanged.

    stored_eval_predates_engine (tier3-branch-b-one-ply-stamp fix — see
    derive_raw_lichess_eval_game): a homogenized lichess-arm game's import-populated eval_cp
    (present even though is_lichess_eval_game reads False for it under
    BENCHMARK_HOMOGENIZE_EVAL_SOURCE) is never mistaken for "already resolved by a
    prior engine round." Defaults to False — zero blast radius for real engine games,
    which never have import-sourced data.

    Writes are batched into one UPDATE per row group (avoids N+1). UPDATEs run
    sequentially against the caller-owned session (CLAUDE.md hard rule: AsyncSession
    is not safe under asyncio.gather); the caller commits.

    Convention: a row stores the eval of the position AFTER its move
    (post-move), matching lichess `%eval` and the flaw classifier. We resolve a
    position-keyed eval for every target (incl. the terminal eval-donor), then
    write row k's eval from `pos_eval[k + 1]` via `_post_move_eval` — the single
    +1 shift site. best_move stays decision-ply-keyed (best move FROM row k's
    position), so it is NOT shifted.

    is_lichess_eval_game gate (lichess_evals_at IS NOT NULL):
    - is_lichess_eval_game=True: lichess %evals are already post-move and
      authoritative — NEVER shifted or overwritten. best_move (engine-supplied;
      lichess lacks it) is written for every non-terminal ply the full MultiPV-2
      pass covers, and a row lichess left WITHOUT an eval gets our post-move eval
      (`_lichess_gap_eval`). A ply the engine genuinely failed on
      counts as a hole (see the is_lichess_eval_game branch below) instead of
      being silently left NULL forever. So does a terminal target without a pv
      (`_is_lichess_terminal_hole`, Phase 274).
    - is_lichess_eval_game=False: engine games get the full post-move eval written.

    Returns the number of failed (NULL-hole) plies — engine games AND lichess-eval
    games (a NULL best_move on an engine-covered ply). Sentry reporting is the caller's responsibility — ONE aggregated event
    per game, never per ply.
    """
    # Position-keyed resolve for every target (incl. the terminal eval-donor),
    # then the post-move +1 shift at write time.
    pos_eval: dict[int, tuple[int | None, int | None]] = {}
    best_move_by_ply: dict[int, str | None] = {}
    for target in targets:
        eval_cp, eval_mate, best_move, _pv_string = _resolve_full_eval(
            target, dedup_map, engine_result_map
        )
        # _pv_string intentionally discarded here: pv is written only at flaw plies N and
        # N+1, by _write_flaw_pvs.
        pos_eval[target.ply] = (eval_cp, eval_mate)
        if not target.is_terminal:
            best_move_by_ply[target.ply] = best_move

    # Collect write-rows in one pass; emit batched UPDATEs after the loop.
    # Two groups:
    #   bm_only_rows  — lichess plies (best_move-only) + engine hole-rows w/ best_move
    #   eval_rows     — engine plies with a resolved eval (eval_cp/eval_mate + best_move)
    # failed_ply_count is accumulated in the same pass (pure Python; no DB I/O here).
    game_id = next((t.game_id for t in targets if not t.is_terminal), 0)
    bm_only_rows: list[tuple[int, str]] = []
    eval_rows: list[tuple[int, int | None, int | None, str | None]] = []
    failed_ply_count = 0
    # Lichess-eval games: the positions whose search failed. A set, because one failed search
    # can show twice: no best move at its own row and no eval for an empty row before it.
    # The second sign is needed: a position with a best move from an earlier round is not a
    # best-move hole when it fails now, but the row before it may still lack its eval.
    lichess_failed_positions: set[int] = set()

    # Plain engine game on the atomic-submit path: the hole decision comes from
    # `_classify_engine_row` (best move as the resolved signal, Phase 271). The drain
    # (preserve_existing_evals=False) and homogenized lichess-arm games
    # (stored_eval_predates_engine=True) keep the plain rule: every NULL after-eval that
    # is not the game-ending move is a hole.
    row_statuses: dict[int, EngineRowStatus] | None = (
        _engine_row_statuses(targets, dedup_map, engine_result_map)
        if preserve_existing_evals and not stored_eval_predates_engine and not is_lichess_eval_game
        else None
    )
    if row_statuses is not None and row_statuses.get(START_POSITION_STATUS_KEY) == "hole":
        failed_ply_count += 1

    for target in targets:
        if target.is_terminal:
            # Its eval already lives in pos_eval as the last real row's after-eval
            # (lichess-eval games: used only when lichess gave that row none, Phase 274).
            # Nothing is written on the final row here; the pv goes through
            # _write_flaw_pvs.
            if is_lichess_eval_game and _is_lichess_terminal_hole(target, engine_result_map):
                lichess_failed_positions.add(target.ply)
            continue

        ply = target.ply
        best_move = best_move_by_ply.get(ply)

        if is_lichess_eval_game:
            # Preserve lichess %evals (post-move, authoritative); write best_move, and
            # an eval only where lichess supplied none.
            #
            # Hole-counting parity: under the full
            # MultiPV-2 pass every non-terminal ply of a lichess-eval game is
            # ALWAYS engine-evaluated (dedup_map is always empty for these games), so a
            # NULL best_move here means the engine genuinely FAILED on this ply, not
            # "filtered out and never attempted." Count it as a hole so
            # apply_completion_decision holds the game back for a bounded retry (Path
            # B/C), exactly like an engine-game hole — otherwise a single
            # genuine Stockfish failure would self-terminate the game out of the
            # best-move-coverage lottery with a permanent NULL best_move and no
            # retry, on the SAME tick that stamps full_pv_completed_at.
            #
            # The hole decision is gated through `_is_lichess_best_move_hole` so an
            # already-resolved ply that a re-lease worker transiently re-fails under
            # preserve_existing_evals is not miscounted as a fresh hole.
            gap_cp, gap_mate = _lichess_gap_eval(target, pos_eval)
            if best_move is not None:
                bm_only_rows.append((ply, best_move))
            if gap_cp is not None or gap_mate is not None:
                eval_rows.append((ply, gap_cp, gap_mate, best_move))
            elif target.eval_cp is None and target.eval_mate is None and not target.ends_game:
                lichess_failed_positions.add(ply + 1)
            if best_move is None and _is_lichess_best_move_hole(target, preserve_existing_evals):
                lichess_failed_positions.add(ply)
            continue

        # Engine game: store the POST-MOVE eval (eval of the position AFTER this
        # move = pos_eval[ply + 1]); best_move stays decision-ply-keyed. best_move is
        # written whenever available, INDEPENDENT of the eval — an engine hole at the
        # after-position (ply + 1) must not drop this row's own best_move.
        eval_cp, eval_mate = _post_move_eval(pos_eval, ply)
        has_eval = eval_cp is not None or eval_mate is not None

        # The hole count is independent of the write below: a worker eval without a best
        # move is written AND counted as a hole (see `_classify_engine_row`).
        if row_statuses is not None:
            is_hole = row_statuses[ply] == "hole"
        else:
            is_hole = not has_eval and not target.ends_game
        if is_hole:
            failed_ply_count += 1

        if has_eval:
            # Eval resolved: include best_move in the eval group (may be None — writing
            # NULL over NULL is safe; both values come from the same target pass so no
            # in-flight best_move is discarded).
            eval_rows.append((ply, eval_cp, eval_mate, best_move))
        elif best_move is not None:
            # No after-eval this round (hole, kept, or the game-ending move): the stored
            # eval is left alone, the row's own best move is still written.
            bm_only_rows.append((ply, best_move))

    # Emit batched UPDATEs — O(1) round-trips per game.
    # Empty lists are guarded inside each helper (no zero-row VALUES statement).
    await _batch_update_best_move_rows(session, game_id, bm_only_rows)
    await _batch_update_eval_rows(session, game_id, eval_rows)

    return failed_ply_count + len(lichess_failed_positions)


async def _mark_full_evals_completed(session: AsyncSession, game_id: int) -> None:
    """Mark one game as fully analyzed.

    Called only when no non-terminal holes remain (failed_ply_count == 0) OR when
    full_eval_attempts reaches MAX_EVAL_ATTEMPTS (cap path). A
    deterministically-unevaluable ply cannot loop forever — the cap
    stamps anyway after MAX_EVAL_ATTEMPTS ticks. One UPDATE per game (single tick).
    """
    now_ts = datetime.now(timezone.utc)
    games_table = Game.__table__
    stmt = (
        update(games_table)  # ty: ignore[invalid-argument-type]
        .where(games_table.c.id == game_id)
        .values(full_evals_completed_at=now_ts)
    )
    await session.execute(stmt)


async def _mark_full_pv_completed(session: AsyncSession, game_id: int) -> None:
    """Mark one game's best_move/PV as written (the second completion dimension).

    Mirrors _mark_full_evals_completed. Set after best_move is written for all
    plies and flaw PVs are written at flaw-adjacent positions.
    """
    now_ts = datetime.now(timezone.utc)
    games_table = Game.__table__
    stmt = (
        update(games_table)  # ty: ignore[invalid-argument-type]
        .where(games_table.c.id == game_id)
        .values(full_pv_completed_at=now_ts)
    )
    await session.execute(stmt)


async def _mark_best_moves_completed(session: AsyncSession, game_id: int) -> None:
    """Mark one game's best-move pass as attempted.

    Mirrors _mark_full_pv_completed exactly. Called from apply_completion_decision
    on Path A/C ONLY when maia_available is True (the guardrail) — a Maia-absent
    backend must never stamp this, or the game would be permanently excluded from
    the tier-4b backfill lottery with zero best-move rows.
    """
    now_ts = datetime.now(timezone.utc)
    games_table = Game.__table__
    stmt = (
        update(games_table)  # ty: ignore[invalid-argument-type]
        .where(games_table.c.id == game_id)
        .values(best_moves_completed_at=now_ts)
    )
    await session.execute(stmt)


async def apply_completion_decision(
    write_session: AsyncSession,
    *,
    game_id: int,
    job_id: int | None,
    failed_ply_count: int,
    current_attempts: int,
    source: Literal["full_eval_drain", "remote_eval_worker"],
    on_attempt_cap_reached: Callable[[int, int, int, str], None],
    maia_available: bool = False,
    prior_failed_ply_count: int | None = None,
    pv_hole_count: int = 0,
) -> bool:
    """Apply the shared Path A/B'/B/C completion decision + guarded eval_jobs stamp.

    Both live write lanes (_full_drain_tick / _apply_atomic_submit, via apply_full_eval
    below) branch on the identical bounded-retry invariant — this function is
    that shared decision, called inside the caller's own write_session (all
    writes commit atomically with the evals/flaws already written this tick).

    Decision tree:
      A.  failed_ply_count == 0 AND pv_hole_count == 0 -> no holes: stamp both
          completion markers, plus
          best_moves_completed_at IFF maia_available (guardrail — see
          maia_available below). full_eval_attempts unchanged.
      B'. made_progress -> the persistent DB hole count strictly
          DECREASED this round. Leave pending, do NOT write full_eval_attempts at
          all (no UPDATE on the games row), and do NOT reach Path C. A submit that
          is making progress must never be charged nor capped.
      B.  failed_ply_count > 0 AND NOT made_progress AND current_attempts + 1 <
          MAX_EVAL_ATTEMPTS -> under cap: do NOT stamp either marker. Increment
          full_eval_attempts so the game is re-picked next tick with a fresh look
          at the same budget.
      C.  failed_ply_count > 0 AND NOT made_progress AND current_attempts + 1 >=
          MAX_EVAL_ATTEMPTS -> attempt cap reached: stamp anyway (no-infinite-loop
          invariant), including best_moves_completed_at IFF maia_available, and
          invoke the caller-supplied on_attempt_cap_reached callback exactly
          once. This is the EXPECTED terminal state of the bounded-retry drain,
          not an error.

    Why the charge is per-ROUND, not per-SUBMIT: prod logs
    showed one game submitted by two different workers seconds apart — a
    slow worker overran LEASE_TTL_SECONDS = 120, a second worker re-claimed the
    same lease, and BOTH submitted, spending two attempts in a
    single round even though the second submit only re-confirmed work the first
    had already done. `made_progress` (`prior_failed_ply_count is not None and
    failed_ply_count < prior_failed_ply_count`) removes exactly that waste: a
    submit that reduces the game's persistent hole count is never charged.

    Termination proof: `failed_ply_count < prior_failed_ply_count` holds only when
    this round left a permanent trace in the DB. For a plain engine game the difference
    is the number of rows a worker resolved for the first time (`_count_prior_holes`,
    `_classify_engine_row` status "first_resolved"): each writes a best move that is
    never cleared, so a row can contribute at most once. For lichess-eval games it is
    the number of rows that gained a best move. Either way at most `ply_count`
    charge-free (B') rounds can occur; every other round with holes charges an attempt
    (B/C), so the game reaches Path C after at most `ply_count + MAX_EVAL_ATTEMPTS`
    submits. The retry loop still terminates.

    pv_hole_count (Phase 271, SEED-261202-k8r): the number of flaw lines whose node-0
    position is searchable but has no pv in this submit (`_derive_atomic_sentinel_lines`).
    Such a line used to be written as a permanent `[]`. It now blocks the stamp like an
    eval hole, so the game is retried and the next full lease brings the pv. A pv hole is
    NOT a persistent DB state, so it is deliberately kept OUT of the progress test: a
    round with pv holes is charge-free only when it also resolved a position for the
    first time, otherwise it is charged. At Path C the game is stamped with those lines
    still NULL; tier 4 then finds no node-0 pv and writes the `[]` sentinel itself.

    prior_failed_ply_count contract: None means "unknown, charge as before" — any
    caller that does not thread it through (the drain lane: its
    failed_ply_count is not a comparable snapshot — see apply_full_eval's
    comment on prior_failed_ply_count) keeps today's per-submit-charge behavior with zero blast radius.

    maia_available (THE guardrail): whether the process-
    wide Maia session was loaded (maia_engine.is_maia_available()) at the time
    apply_full_eval built best_move_rows. best_moves_completed_at is stamped on
    Path A/C ONLY when this is True — a Maia-absent backend must NEVER stamp it,
    or the game would be permanently excluded from the tier-4b backfill lottery
    with zero best-move rows (_build_best_move_candidates returns [] for BOTH
    "Maia ran, zero candidates" and "Maia absent" — row count alone cannot
    distinguish them). The stamp is source-agnostic (fires regardless of
    is_lichess_eval_game) — the lichess exclusion lives ONLY in the tier-4b
    lottery predicate, never here, mirroring full_pv_completed_at's own
    unconditional stamping. Defaults to False so any caller that does not thread
    this through explicitly gets the SAFE behavior (never stamps).

    Path-C reporting is deliberately NOT unified: eval_drain.py's in-process tick
    uses logger.warning (FLAWCHESS-5V — an earlier per-tick Sentry call burned the
    error quota reporting this expected, non-bug outcome); eval_remote.py's atomic
    submit uses sentry_sdk.capture_message. on_attempt_cap_reached is the
    caller-injected callback so each lane keeps its own mechanism; source is
    threaded through to the callback (e.g. for a Sentry tag) rather than used to
    branch reporting behavior here.

    eval_jobs stamp: only when stamp_complete AND job_id is not None (tier-3
    derived claims have no job row). The `WHERE status = 'leased'` guard makes a
    late/expired-lease submit (lease already re-claimed or already completed) a
    safe no-op — it can never complete an unrelated job.

    Returns:
        stamp_complete — True when both completion markers were stamped this
        call (Path A or C); False when the game is left pending (Path B).
    """
    new_attempts = current_attempts + 1
    games_table = Game.__table__
    made_progress = prior_failed_ply_count is not None and failed_ply_count < prior_failed_ply_count

    if failed_ply_count == 0 and pv_hole_count == 0:
        # Path A: no eval holes and no pv holes — stamp both markers complete.
        await _mark_full_evals_completed(write_session, game_id)
        await _mark_full_pv_completed(write_session, game_id)
        if maia_available:
            await _mark_best_moves_completed(write_session, game_id)
        stamp_complete = True
    elif made_progress:
        # Path B': holes remain but the persistent DB hole
        # count strictly decreased this round — charge-free. No UPDATE on the
        # games row at all (full_eval_attempts untouched), and Path C can never
        # fire on a progress-making submit.
        stamp_complete = False
    elif new_attempts < MAX_EVAL_ATTEMPTS:
        # Path B: holes remain, no progress, under cap — increment attempts,
        # leave pending. Do NOT stamp full_evals_completed_at or
        # full_pv_completed_at.
        await write_session.execute(
            update(games_table)  # ty: ignore[invalid-argument-type]
            .where(games_table.c.id == game_id)
            .values(full_eval_attempts=new_attempts)
        )
        stamp_complete = False
    else:
        # Path C: holes remain AND cap reached — stamp anyway (no-loop
        # invariant). Reporting is caller-injected — see docstring above.
        await _mark_full_evals_completed(write_session, game_id)
        await _mark_full_pv_completed(write_session, game_id)
        if maia_available:
            await _mark_best_moves_completed(write_session, game_id)
        on_attempt_cap_reached(game_id, failed_ply_count, new_attempts, source)
        stamp_complete = True

    # Report the leased job as complete only when stamp_complete (Path
    # A/C). Path B (holes remain) is deliberately NOT stamped — the eval_jobs row
    # stays 'leased' until the sweep requeues it after the TTL. The WHERE
    # status='leased' guard makes a late/expired-lease submit a
    # no-op — it never corrupts an unrelated job. Tier-3 derived claims have no
    # job row (job_id is None), so this block is skipped and the game is
    # naturally re-derived next tick.
    if stamp_complete and job_id is not None:
        jobs_table = EvalJob.__table__
        now_ts = datetime.now(timezone.utc)
        await write_session.execute(
            update(jobs_table)  # ty: ignore[invalid-argument-type]
            .where(
                jobs_table.c.id == job_id,
                # The job id is echoed by the worker. Matching the game too means a
                # wrong id can never complete another game's job.
                jobs_table.c.game_id == game_id,
                jobs_table.c.status == "leased",
            )
            .values(status="completed", completed_at=now_ts)
        )

    return stamp_complete


async def _classify_and_fill_oracle(
    session: AsyncSession,
    game_id: int,
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    flaw_pv_blobs: dict[int, tuple[list[PvNode], list[PvNode]]] | None = None,
    blobs_pending: bool = False,
) -> bool:
    """Classify game_flaws and fill oracle count columns for one engine-analyzed game.

    Runs inside the caller's write session (same transaction as _apply_full_eval_results)
    so flaw rows, oracle counts, and flaw PVs commit atomically with the evals.

    Steps:
    1. Load game + ordered positions from the write session.
    2. classify_game_flaws — emits FlawRecord for M+B across both players.
    3. Per-ply 4-way diff/upsert against the existing game_flaws rows (not
       delete-then-insert) — see "Diff/upsert" below.
    4. count_game_severities × 2 (white then black) to get inaccuracy counts.
    5. UPDATE games oracle columns (white/black inaccuracies/mistakes/blunders).
    6. For each FlawRecord at ply N, write game_positions.pv at ply N (ideal
       continuation) and N+1 (refutation from the post-flaw board).
    7. Clear games.maia_flaws_completed_at (right after the diff/upsert, D-09) so the
       Maia backfill re-scores a game whose flaw set or best move may have moved.

    Diff/upsert:
    the full/oracle pass is still authoritative and still fully REPLACES the
    non-blob columns of any entry-pass row (see the "entry-pass replaced" scenario
    in tests/services/test_flaw_upsert_equivalence.py), but blob/tactic-tag
    preservation is a NATIVE property of the write. `freshly_blobbed` — plies this
    pass produced a REAL PV-line blob for (allowed or missed non-empty in
    flaw_pv_blobs) — is the fresh-vs-preserve discriminator, computed here from
    the flaw_pv_blobs parameter directly. Partitioned into 4 buckets against `existing_plies` (SELECT ply
    FROM game_flaws WHERE game_id/user_id, read before mutating):
      1. DELETE `existing_plies - desired_plies` (no longer a flaw) — a clean
         per-ply `DELETE ... WHERE ply IN (...)`, never a bulk-update-by-PK (that
         asserts exactly one row matched and raises StaleDataError on a 0-row
         match — FLAWCHESS-8D).
      2. INSERT `desired_plies - existing_plies` (brand new flaws) via the
         unchanged flaw_record_to_row + bulk_insert_game_flaws — nothing to
         preserve for a ply that never existed before.
      3/4. UPDATE `desired_plies & existing_plies`, split by freshly_blobbed:
         freshly-blobbed rows get the full row (fresh tactic-tag columns too);
         not-freshly-blobbed rows get the row with FLAW_BLOB_AND_TACTIC_COLUMNS keys
         EXCLUDED from the dict entirely — SQLAlchemy's ORM bulk-update-by-PK
         only SETs columns present in each row dict, so the 8 tactic-tag columns
         are simply never mentioned in the SQL SET clause (preservation-by-
         omission). The 2 PV-line columns are handled the same way, inside the
         blob write below.
    The PV-line write (allowed_pv_lines/missed_pv_lines) runs INSIDE this
    function immediately after the row partition, via _batch_update_flaw_pv_lines,
    filtered to exclude "preserve" plies (existing, not freshly blobbed) — such a
    ply's blob columns are therefore never written a `[]` sentinel over a real blob.
    The PV-line blob write is part of this function (self-contained write).

    Args:
        session: Write session (same transaction as _apply_full_eval_results).
        game_id: The game being classified.
        engine_result_map: {ply -> (eval_cp, eval_mate, best_move, pv_string)} from
            the engine pass — PVs are not yet in game_positions at classify time.
        flaw_pv_blobs: Optional {flaw_ply -> (allowed_blob, missed_blob)} MultiPV-2
            blobs built in memory by _build_flaw_multipv2_blobs.
            MUST be passed from the call site — blobs are NOT yet in the DB when
            classify runs (classify precedes the blob write below).
            When None (old games without blobs, or nothing assembled this pass),
            the gate is skipped for all flaws and freshly_blobbed is empty (every
            existing ply's blob/tactic columns are preserved-by-omission).
        blobs_pending: forwarded unchanged to
            classify_game_flaws. Defaults to False (local drain / discovery
            behavior). The remote call site — the /atomic-submit handler in
            app/routers/eval_remote.py — passes True so cp-based flaws whose
            PV-line blob is deferred to the tier-4 pass are suppressed to NULL
            instead of persisted raw/ungated.

    Returns:
        True when the game's Maia stamp (games.maia_flaws_completed_at) was cleared by
        this call, False when the game was not found, was not analyzed
        (GameNotAnalyzed) or carried no stamp. Operator scripts use it to count the
        games that need `scripts/backfill_maia_flaws.py` (D-11).

    Errors in the flaw delete/insert/update statements and the oracle-count UPDATE
    are intentionally NOT caught here — they must propagate to the caller so the
    write-session transaction is aborted and the completion markers
    (_mark_full_evals_completed / _mark_full_pv_completed) are NOT committed.
    Only the per-flaw PV writes (both game_positions.pv below and the
    game_flaws blob write above) are individually fault-tolerant (a single bad PV
    row must not abort the whole game).

    At the drain-tick level, _full_drain_tick wraps the entire write phase in its own
    exception boundary so one bad game never aborts the drain.
    """
    loaded = await _load_game_and_positions(session, game_id)
    if loaded is None:
        return False
    game, positions = loaded

    flaw_result, freshly_blobbed = await _classify_flaw_rows(
        game, positions, engine_result_map, flaw_pv_blobs, blobs_pending
    )
    if "reason" in flaw_result:
        # GameNotAnalyzed: insufficient eval coverage — skip.
        return False
    flaw_list = flaw_result  # list[FlawRecord]

    # existing_plies / already_blobbed_plies MUST be read here, in the orchestrator,
    # BEFORE _diff_upsert_flaw_rows runs its DELETE — this is the read-before-delete
    # ordering the split must preserve.
    # Passed as arguments so the ordering survives the function boundary rather than
    # being re-derived (and potentially re-read post-delete) inside the helper.
    existing_plies = set(
        (
            await session.scalars(
                select(GameFlaw.ply).where(
                    GameFlaw.game_id == game.id,
                    GameFlaw.user_id == game.user_id,
                )
            )
        ).all()
    )
    # Only a ply that ALREADY carries a real blob (allowed_pv_lines IS NOT NULL) has
    # anything worth preserving (see the diff/upsert docstring section above).
    already_blobbed_plies = set(
        (
            await session.scalars(
                select(GameFlaw.ply).where(
                    GameFlaw.game_id == game.id,
                    GameFlaw.user_id == game.user_id,
                    GameFlaw.allowed_pv_lines.isnot(None),
                )
            )
        ).all()
    )

    await _diff_upsert_flaw_rows(
        session,
        game,
        flaw_list,
        existing_plies,
        already_blobbed_plies,
        freshly_blobbed,
        flaw_pv_blobs,
    )

    # D-09: a reclassify can change the flaw set or the Stockfish best move, so the
    # Maia stamp is cleared here, the one choke point for every reclassifier (drain,
    # atomic submit, backfill_flaws --oracle-gap, opening_cache_repair rederive).
    # Surviving flaw rows keep their eight Maia values BY OMISSION: flaw_record_to_row
    # never emits Maia keys, so neither update bucket's SET clause names them; new
    # plies insert with the Maia columns NULL. A Maia-loaded apply re-stamps after its
    # commit via app/services/maia_flaw_scoring.py (D-08), so the two compose.
    maia_unstamped = await clear_maia_flaws_completed(session, game.id)

    oracle_counts_written = await refresh_game_flaw_counts_and_accuracy(session, game, positions)
    if not oracle_counts_written:
        # Shouldn't happen (same coverage gate as classify_game_flaws), but be defensive.
        return maia_unstamped

    # Stage 5: flaw PV write, dedup by ply, one batched UPDATE.
    # Extracted to _write_flaw_pvs — see its docstring for the full ply-N/ply-N+1
    # rationale and the fault-tolerance reasoning for the try/except boundary.
    await _write_flaw_pvs(session, game_id, flaw_list, engine_result_map)

    # Unconditional, end-of-function refresh of the games-side blob
    # completion stamp. Deliberately NOT hooked onto the `if flaw_pv_blobs:`
    # branch inside _diff_upsert_flaw_rows (its _batch_update_flaw_pv_lines call)
    # -- a submit carrying zero blobs (the local-drain `blobs_pending=True` path)
    # can insert NULL-blob plies (via _diff_upsert_flaw_rows above) without ever
    # entering that branch, which would leave a reclassified game wrongly stamped
    # complete. This is also the clear-direction site for tier-3 branch (b):
    # it picks lichess-eval games whose full_evals_completed_at is already
    # stamped, and the diff/upsert reclassification above can insert a fresh
    # NULL-blob ply on a game that already carries a blobs_completed_at stamp
    # from an earlier tier-4 pass.
    await _refresh_blobs_completed(session, game_id)
    return maia_unstamped


async def _load_game_and_positions(
    session: AsyncSession, game_id: int
) -> tuple[Game, list[GamePosition]] | None:
    """Stage 1 of `_classify_and_fill_oracle`: load the game row and its ordered positions.

    Returns None when the game does not exist (mirrors the orchestrator's original
    `if game is None: return` guard) so positions are never queried for a missing game.
    """
    game_result = await session.execute(select(Game).where(Game.id == game_id))
    game = game_result.scalar_one_or_none()
    if game is None:
        return None

    positions_result = await session.execute(
        select(GamePosition)
        .where(
            GamePosition.game_id == game.id,
            GamePosition.user_id == game.user_id,
        )
        .order_by(GamePosition.ply)
    )
    positions = list(positions_result.scalars().all())
    return game, positions


async def _classify_flaw_rows(
    game: Game,
    positions: list[GamePosition],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    flaw_pv_blobs: dict[int, tuple[list[PvNode], list[PvNode]]] | None,
    blobs_pending: bool,
) -> tuple[GameFlawsResult, set[int]]:
    """Stage 2 of `_classify_and_fill_oracle`: classify_game_flaws + freshly_blobbed.

    Returns the raw `GameFlawsResult` (list[FlawRecord] or a GameNotAnalyzed "reason"
    dict) unchanged so the orchestrator keeps its own "reason" in flaw_result guard,
    plus the freshly_blobbed ply set used by the diff/upsert stage.
    """
    # Live tactic tagging: the freshly-computed PVs in
    # engine_result_map are NOT yet written to game_positions at this point (the
    # batched PV UPDATE below runs after classify). _detect_tactic_for_flaw reads
    # the PV at flaw_ply+1, so without this override every live classify would see
    # pv=NULL and tag tactic_motif=NULL until a later backfill_flaws.py run. Pass
    # the in-memory PVs (ply -> pv_string) so the drain tags tactics on the fly.
    pv_by_ply: dict[int, str] = {
        ply: entry[3] for ply, entry in engine_result_map.items() if entry[3] is not None
    }

    # Pass in-memory blobs to route classify through _classify_tactic_gated.
    # Blobs are NOT yet in the DB here (classify precedes the blob write below).
    flaw_result = classify_game_flaws(
        game,
        positions,
        pv_by_ply=pv_by_ply,
        flaw_pv_blobs=flaw_pv_blobs,
        blobs_pending=blobs_pending,
    )
    if "reason" in flaw_result:
        return flaw_result, set()

    # freshly_blobbed — plies this pass produced a REAL (non-empty) blob
    # for on at least one line — is the fresh-vs-preserve discriminator. A ply
    # present in flaw_pv_blobs with BOTH lines empty (the "un-walkable this
    # pass" sentinel) is NOT freshly blobbed: if it already had a real blob from a
    # prior pass, that blob must survive, not be overwritten by the sentinel.
    freshly_blobbed: set[int] = (
        {ply for ply, (allowed, missed) in flaw_pv_blobs.items() if allowed or missed}
        if flaw_pv_blobs
        else set()
    )
    return flaw_result, freshly_blobbed


async def _diff_upsert_flaw_rows(
    session: AsyncSession,
    game: Game,
    flaw_list: Sequence[FlawRecord],
    existing_plies: set[int],
    already_blobbed_plies: set[int],
    freshly_blobbed: set[int],
    flaw_pv_blobs: dict[int, tuple[list[PvNode], list[PvNode]]] | None,
) -> None:
    """Stage 3 of `_classify_and_fill_oracle`: the 4-way diff/upsert against
    `existing_plies` -- DELETE / INSERT / UPDATE-fresh /
    UPDATE-preserve-by-omission, plus the PV-line blob write. See the diff/upsert
    docstring on `_classify_and_fill_oracle` for the full column-preservation
    rationale. `existing_plies` and `already_blobbed_plies` are received as
    arguments -- the orchestrator reads them BEFORE calling this function, and this
    function's own DELETE below must never re-derive them post-delete.
    """
    rows_by_ply: dict[int, dict[str, Any]] = {
        flaw["ply"]: flaw_record_to_row(user_id=game.user_id, game_id=game.id, flaw=flaw)
        for flaw in flaw_list
    }
    desired_plies = set(rows_by_ply)
    # A ply preserves its blob + tactic-tag columns only if it already had a
    # real blob AND this pass did not freshly re-blob it.
    preserve_plies = already_blobbed_plies - freshly_blobbed

    # 1. Delete plies no longer classified as flaws — clean per-ply DELETE, never a
    # bulk-update-by-PK (FLAWCHESS-8D: a 0-row-matched bulk update raises
    # StaleDataError, not the silent no-op an earlier docstring assumed).
    # Bug fix: DB errors here MUST propagate — see docstring above.
    await delete_flaw_plies(
        session,
        game_id=game.id,
        user_id=game.user_id,
        plies=existing_plies - desired_plies,
    )

    # 2. Insert newly-classified plies (nothing to preserve — they never existed).
    # Bug fix: DB errors here MUST propagate — a failure at this point
    # means no flaw rows were inserted; catching it would let the caller commit
    # the completion markers and permanently mark the game done with no flaws.
    new_plies = desired_plies - existing_plies
    await bulk_insert_game_flaws(session, [rows_by_ply[ply] for ply in new_plies])

    # 3/4. Update plies that survive as flaws across both passes, split by
    # preserve_plies: preserved rows get FLAW_BLOB_AND_TACTIC_COLUMNS keys excluded entirely
    # from the dict so those 8 tactic-tag columns are never mentioned in the SQL
    # SET clause (preservation-by-omission); every other update-ply
    # (freshly blobbed, or never had a real blob to protect) gets the full row.
    update_plies = desired_plies & existing_plies
    fresh_rows = [rows_by_ply[ply] for ply in update_plies if ply not in preserve_plies]
    preserve_rows = [
        {k: v for k, v in rows_by_ply[ply].items() if k not in FLAW_BLOB_AND_TACTIC_COLUMNS}
        for ply in update_plies
        if ply in preserve_plies
    ]
    await bulk_update_game_flaw_rows(session, fresh_rows)
    await bulk_update_game_flaw_rows(session, preserve_rows)

    # PV-line blob write (allowed_pv_lines/missed_pv_lines): part of this function
    # (self-contained write). Filtered to exclude preserve_plies so an
    # already-blobbed ply this pass did not re-blob never gets a `[]`
    # sentinel written over its real blob.
    if flaw_pv_blobs:
        blobs_to_write = {
            ply: blob for ply, blob in flaw_pv_blobs.items() if ply not in preserve_plies
        }
        await _batch_update_flaw_pv_lines(session, game.id, blobs_to_write)


async def refresh_game_flaw_counts_and_accuracy(
    session: AsyncSession, game: Game, positions: list[GamePosition]
) -> bool:
    """Stage 4 of `_classify_and_fill_oracle`: the two `count_game_severities` calls
    and the single `UPDATE games` oracle-column write.

    Returns False (skipping the UPDATE) when either color's counts carry a "reason" key.

    Takes `game` only (no separate `game_id` param): the
    caller always loads `game` via `select(Game).where(Game.id == game_id)`, so
    a second parameter carrying the same value could silently desync from
    `game.id` on a future edit. `game.id` is used directly in the `WHERE` clause.
    """
    # Oracle count columns: count_game_severities reads only game.user_color.
    # Call twice with a swapped-color view (no DB I/O in count_game_severities —
    # it's pure Python over already-loaded positions).
    counts_white = count_game_severities(
        _GameColorView(game, "white"),  # ty: ignore[invalid-argument-type]  # reads only user_color
        positions,
    )
    counts_black = count_game_severities(
        _GameColorView(game, "black"),  # ty: ignore[invalid-argument-type]  # reads only user_color
        positions,
    )

    # Use "reason" key as the TypedDict discriminator (isinstance on TypedDict raises TypeError).
    if "reason" in counts_white or "reason" in counts_black:
        # Shouldn't happen (same coverage gate as classify_game_flaws), but be defensive.
        return False

    # Lichess-compatible accuracy/ACPL. Reuses
    # the SAME already-loaded `positions` list — zero extra query — and calls the
    # single shared compute path that the backfill script also uses.
    # The compute's own Complete-Sequence Gate is authoritative: it returns None on
    # an interior eval hole (or a 0-move game) regardless of this pass's completion
    # stamp, so a holed game correctly leaves all four columns NULL while the
    # oracle-count UPDATE below still executes unconditionally.
    accuracy_acpl_result = compute_game_accuracy_acpl(
        positions, custom_start=game.initial_fen is not None
    )

    games_table = Game.__table__
    # Bug fix: DB errors here MUST propagate — if the oracle-count UPDATE
    # fails the game must be retried, not silently marked complete with NULL counts.
    await session.execute(
        update(games_table)  # ty: ignore[invalid-argument-type]
        .where(games_table.c.id == game.id)
        .values(
            white_inaccuracies=counts_white["inaccuracy"],
            white_mistakes=counts_white["mistake"],
            white_blunders=counts_white["blunder"],
            black_inaccuracies=counts_black["inaccuracy"],
            black_mistakes=counts_black["mistake"],
            black_blunders=counts_black["blunder"],
            white_accuracy=(
                accuracy_acpl_result.white_accuracy if accuracy_acpl_result is not None else None
            ),
            black_accuracy=(
                accuracy_acpl_result.black_accuracy if accuracy_acpl_result is not None else None
            ),
            white_acpl=(
                accuracy_acpl_result.white_acpl if accuracy_acpl_result is not None else None
            ),
            black_acpl=(
                accuracy_acpl_result.black_acpl if accuracy_acpl_result is not None else None
            ),
        )
    )
    return True


async def _write_flaw_pvs(
    session: AsyncSession,
    game_id: int,
    flaw_list: Sequence[FlawRecord],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
) -> None:
    """Stage 5 of `_classify_and_fill_oracle`: flaw PV write, dedup by ply, one batched
    UPDATE.

    For each FlawRecord at ply N, write pv at BOTH ply N and ply N+1:
      - ply N    = the ideal-continuation line from the pre-blunder decision board
                   (latent until a frontend surface renders it).
      - ply N+1  = the refutation line from the post-blunder board (the
                   tactic-motif input).
    Each pv_string comes from engine_result_map at its OWN ply. Lichess-eval games run
    the full MultiPV-2 pass, so ply N is engine-evaluated like every other ply; for
    chess.com every ply already ran. Opening dedup-transplanted plies are absent
    from engine_result_map → pv stays NULL there (acceptable). Deduped
    by ply: consecutive flaws can make one flaw's ply N collide with another's N+1.

    Collect surviving (ply, pv_string) pairs, then ONE batched UPDATE
    via _batch_update_pv_rows.

    Fault tolerance rationale: batching trades per-row isolation for one round-trip —
    acceptable because pv is unbounded Text (PostgreSQL won't reject it at the column
    level), so the realistic failure mode is a DB connection error that would have
    invalidated the whole session anyway, not a single bad row. The surviving rows
    commit atomically with the flaw rows and oracle counts written by the caller.
    If the batched execute fails, flaw rows + oracle counts are NOT
    rolled back — this function runs inside the caller's
    write_session transaction; asyncpg-level errors invalidate the whole session
    regardless.
    """
    flaw_pv_by_ply: dict[int, str] = {}
    for flaw in flaw_list:
        flaw_ply_val: int = flaw["ply"]
        for cand_ply in (flaw_ply_val, flaw_ply_val + 1):
            if cand_ply in flaw_pv_by_ply:
                continue
            engine_entry = engine_result_map.get(cand_ply)
            if engine_entry is None:
                continue
            _cp, _mt, _bm, pv_string = engine_entry
            if pv_string is None:
                continue
            flaw_pv_by_ply[cand_ply] = pv_string

    if flaw_pv_by_ply:
        try:
            await _batch_update_pv_rows(session, game_id, list(flaw_pv_by_ply.items()))
        except Exception as exc:
            # PV write failure must not abort flaw rows + oracle
            # counts already written by the caller. Capture for visibility without
            # embedding variables in the message string (CLAUDE.md Sentry grouping rule).
            sentry_sdk.set_context(
                "classify_oracle",
                {"game_id": game_id},
            )
            sentry_sdk.set_tag("source", "full_eval_drain")
            sentry_sdk.capture_exception(exc)


async def _classify_with_overlay(
    game_id: int,
    session: AsyncSession,
    *,
    overlay: bool,
    pos_eval: dict[int, tuple[int | None, int | None]] | None = None,
) -> list[FlawRecord] | None:
    """Shared classify preamble — load Game + ordered GamePosition rows, optionally
    overlay in-memory post-move evals, then classify_game_flaws (used by 3 call sites,
    all overlay=True).

    overlay=True (`_missing_flaw_pv_targets`, `_build_flaw_multipv2_blobs`,
    `_derive_atomic_sentinel_lines`): runs the `_post_move_eval` mutation loop,
    OVERWRITING pos.eval_cp/pos.eval_mate for every position from the caller's
    `pos_eval` map (required — `pos_eval` must be passed). Correct here because at
    this pipeline stage the DB genuinely has NULL evals for these engine-game
    positions (the batched eval write hasn't run yet), so overlaying is a required
    fill, not a destructive overwrite.

    overlay=False: skips the mutation loop entirely and classifies directly on
    whatever is already stored in game_positions. This branch has no current
    caller — kept as a documented, tested mode for a future direct-classify
    caller. Don't use overlay=True for an is_lichess_eval_game game: the
    mutation loop would build `pos_eval` from an empty/pre-gather
    engine_result_map and overwrite every lichess %eval with None, so
    classify_game_flaws would see an all-NULL game and return GameNotAnalyzed for
    every lichess game (observed once as "0% flaw-PV coverage for analyzed lichess
    games").

    The overlaid rows are detached from `session` first, so the overlay can never be
    flushed to the database (FLAWCHESS-DT, see the comment at the loop).

    Uses the caller's own `session` (managed by the caller — either a short-lived
    session opened just for this load, or an already-open session the caller is
    reusing) rather than opening one internally, since call sites differ in
    session lifecycle (the 3 overlay=True sites each open+close their own).

    Returns None when the game is missing or classify reports insufficient eval
    coverage ("reason" in result — GameNotAnalyzed); otherwise the flaw list.
    """
    game = await session.scalar(select(Game).where(Game.id == game_id))
    if game is None:
        return None
    positions_result = await session.execute(
        select(GamePosition)
        .where(GamePosition.game_id == game_id, GamePosition.user_id == game.user_id)
        .order_by(GamePosition.ply)
    )
    positions = list(positions_result.scalars().all())

    if overlay:
        for pos in positions:
            # Bug fix (FLAWCHESS-DT, prod 2026-12-03): the overlay is an in-memory
            # scratch copy for classify_game_flaws, never a write. While the rows stayed
            # attached, any later query on the same session autoflushed them as one
            # UPDATE per position (the stored-pv query in _derive_atomic_sentinel_lines
            # did, since Phase 271). The caller's read session never commits, so nothing
            # was kept, but the row locks deadlocked against a concurrent write to the
            # same game and the submit answered 500. Detached rows cannot be flushed.
            session.expunge(pos)
            cp, mate = _post_move_eval(pos_eval or {}, pos.ply)
            pos.eval_cp = cp
            pos.eval_mate = mate

    flaw_result = classify_game_flaws(game, positions)
    if "reason" in flaw_result:
        return None
    return flaw_result


def _reconstruct_pos_eval(
    targets: Sequence[_FullPlyEvalTarget],
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
) -> dict[int, tuple[int | None, int | None]]:
    """Position-keyed eval map (eval OF each ply's position) assembled in-memory from
    the just-completed gather + the dedup transplants.

    Mirrors what _apply_full_eval_results will write, but with no DB round-trip, so the
    drain can pre-classify an engine game's flaws BEFORE the write session. Opening
    plies are mutually exclusive across the two maps by construction (engine_targets in
    _full_drain_tick excludes any opening ply with a dedup hit), so source precedence
    never matters here.
    """
    pos_eval: dict[int, tuple[int | None, int | None]] = {}
    for t in targets:
        engine_entry = engine_result_map.get(t.ply)
        if engine_entry is not None:
            pos_eval[t.ply] = (engine_entry[0], engine_entry[1])
        elif not t.is_terminal and t.ply <= _DEDUP_MAX_PLY and t.full_hash in dedup_map:
            cp, mate, _bm, _pv = dedup_map[t.full_hash]
            pos_eval[t.ply] = (cp, mate)
    return pos_eval


def _walk_pv_boards(
    start_board: chess.Board,
    pv_string: str | None,
    cap: int,
) -> list[chess.Board]:
    """Return boards at each PV node (server-side walk).

    Yields independent board copies: node 0 = copy of start_board, node k = position
    after k PV moves. Stops when a move is illegal, a UCI is malformed, or cap nodes
    are reached (cap limits nodes 1..N, so the list has at most cap+1 entries).
    """
    boards: list[chess.Board] = [start_board.copy()]
    if not pv_string:
        return boards
    for move_uci in pv_string.split()[:cap]:
        try:
            move = chess.Move.from_uci(move_uci)
            if not boards[-1].is_legal(move):
                break
            next_board = boards[-1].copy()
            next_board.push(move)
            boards.append(next_board)
        except ValueError, AssertionError:
            break
    return boards


def _placeholder_defender_node() -> PvNode:
    """The slim-blob odd-index (defender) placeholder node.

    The forcing-line gate reads only solver nodes (even indices), so defender
    continuation nodes are no longer engine-evaluated. To keep the gate's index-parity
    convention intact (even = solver, odd = defender), every skipped odd index is
    filled with this all-None PvNode so the stored list keeps its original indices
    and length. su must be str, never None.
    """
    return PvNode(b=None, bm=None, s=None, sm=None, su="")


def _build_line_blobs(
    flaw_ply: int,
    line: str,
    walk: list[chess.Board],
    pos_eval: dict[int, tuple[int | None, int | None]],
    second_best_map: dict[int, tuple[int | None, int | None, str | None]],
    node_eval: dict[
        tuple[int, str, int],
        tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None],
    ],
) -> list[PvNode]:
    """Assemble PvNode list for one line (allowed or missed) of a flaw.

    Node 0 evals come from pos_eval + second_best_map (no engine call needed).
    Only EVEN continuation nodes (2, 4, ...) come from node_eval
    (batch-gathered in _build_flaw_multipv2_blobs — odd defender boards are never
    engine-evaluated); each skipped odd index is filled with the all-None placeholder
    so the gate's index-parity convention (even = solver) stays intact. A missing even
    node_eval entry is a gap (stop), so the blob always ends on a real even node.
    su='' is the no-second-move sentinel (never None in PvNode).
    """
    if not walk:
        return []
    nodes: list[PvNode] = []
    node0_ply = flaw_ply if line == "missed" else flaw_ply + 1
    best_cp, best_mate = pos_eval.get(node0_ply, (None, None))
    second = second_best_map.get(node0_ply)
    scp, smt, su_raw = second if second else (None, None, "")
    su: str = su_raw if su_raw is not None else ""
    nodes.append(PvNode(b=best_cp, bm=best_mate, s=scp, sm=smt, su=su))
    for k in range(2, len(walk), 2):
        res = node_eval.get((flaw_ply, line, k))
        if res is None:
            break
        nodes.append(_placeholder_defender_node())  # The skipped odd index k-1.
        # su must be str: engine failure yields (None,)*7 → res[6]=None → "".
        su_k: str = res[6] if res[6] is not None else ""
        nodes.append(PvNode(b=res[0], bm=res[1], s=res[4], sm=res[5], su=su_k))
    return nodes


async def _build_flaw_multipv2_blobs(
    game_id: int,
    targets: Sequence[_FullPlyEvalTarget],
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    second_best_map: dict[int, tuple[int | None, int | None, str | None]],
) -> dict[int, tuple[list[PvNode], list[PvNode]]]:
    """Build PvNode blobs for the allowed/missed lines of each flaw.

    Loads game + positions (own read session, closed before gather), overlays in-memory
    evals (same pattern as the `_classify_with_overlay` preamble), classifies flaws,
    walks each flaw's PV using _walk_pv_boards, then evaluates the even (solver)
    continuation nodes 2, 4, ... across all flaws and both lines in ONE asyncio.gather. MUST be called with NO session open (CLAUDE.md
    hard rule). Returns {} on DB miss or no flaws.

    Return type: dict[flaw_ply -> (allowed_blobs, missed_blobs)].
    Node 0 of missed = position at flaw_ply; node 0 of allowed = position at flaw_ply + 1.
    """
    # overlay=True (same pattern as the entry-lane PV-gap fill) so classify_game_flaws
    # sees the newly-computed evals, not the NULLs still in the DB at this point.
    pos_eval = _reconstruct_pos_eval(targets, dedup_map, engine_result_map)
    targets_by_ply = {t.ply: t for t in targets}

    async with async_session_maker() as session:
        flaw_result = await _classify_with_overlay(
            game_id, session, overlay=True, pos_eval=pos_eval
        )
    if flaw_result is None:
        return {}

    cap = engine_service.PV_CAP_PLIES

    # Collect boards for continuation nodes (k >= 1) across all flaws and both lines.
    # Batching into one gather avoids repeated session opens (CLAUDE.md).
    gather_boards: list[chess.Board] = []
    gather_keys: list[tuple[int, str, int]] = []  # (flaw_ply, "allowed"|"missed", node_k)
    walks: dict[tuple[int, str], list[chess.Board]] = {}

    for flaw in flaw_result:
        flaw_ply: int = flaw["ply"]
        if flaw_ply not in targets_by_ply:
            continue

        # Only EVEN continuation indices (2, 4, ...) are gathered — the gate
        # reads only solver (even) nodes, so defender (odd) continuation evals
        # are dead weight. Node 0 is not gathered (comes from pos_eval).
        # Missed line: PV walk from the flaw position (board at flaw_ply).
        board_missed = targets_by_ply[flaw_ply].board.copy()
        pv_missed = engine_result_map.get(flaw_ply, (None, None, None, None))[3]
        missed_walk = _walk_pv_boards(board_missed, pv_missed, cap)
        walks[(flaw_ply, "missed")] = missed_walk
        for k in range(2, len(missed_walk), 2):
            gather_boards.append(missed_walk[k])
            gather_keys.append((flaw_ply, "missed", k))

        # Allowed line: PV walk from the position after the flaw move (board at flaw_ply + 1).
        allowed_start = flaw_ply + 1
        if allowed_start not in targets_by_ply:
            walks[(flaw_ply, "allowed")] = []
            continue
        board_allowed = targets_by_ply[allowed_start].board.copy()
        pv_allowed = engine_result_map.get(allowed_start, (None, None, None, None))[3]
        allowed_walk = _walk_pv_boards(board_allowed, pv_allowed, cap)
        walks[(flaw_ply, "allowed")] = allowed_walk
        for k in range(2, len(allowed_walk), 2):
            gather_boards.append(allowed_walk[k])
            gather_keys.append((flaw_ply, "allowed", k))

    # Evaluate all continuation boards in one gather (NO session open — CLAUDE.md hard rule).
    continuation_results: Sequence[
        tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None]
    ]
    if gather_boards:
        continuation_results = await asyncio.gather(
            *(engine_service.evaluate_nodes_multipv2(b) for b in gather_boards)
        )
    else:
        continuation_results = []

    node_eval: dict[
        tuple[int, str, int],
        tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None],
    ] = {}
    for key, res in zip(gather_keys, continuation_results, strict=True):
        node_eval[key] = res

    # Assemble PvNode blobs for each flaw.
    blobs: dict[int, tuple[list[PvNode], list[PvNode]]] = {}
    for flaw in flaw_result:
        flaw_ply = flaw["ply"]
        allowed = _build_line_blobs(
            flaw_ply,
            "allowed",
            walks.get((flaw_ply, "allowed"), []),
            pos_eval,
            second_best_map,
            node_eval,
        )
        missed = _build_line_blobs(
            flaw_ply,
            "missed",
            walks.get((flaw_ply, "missed"), []),
            pos_eval,
            second_best_map,
            node_eval,
        )
        if allowed or missed:
            blobs[flaw_ply] = (allowed, missed)
    return blobs


def _fall_back_to_stored_evals(
    pos_eval: dict[int, tuple[int | None, int | None]],
    targets: Sequence[_FullPlyEvalTarget],
) -> None:
    """Fill position evals this submit did not resolve from the stored row evals.

    Row k stores the eval of position k+1, and `_apply_full_eval_results` leaves a stored
    eval alone when the submit has none for it. Mutates `pos_eval` in place so a
    classification on it sees the game as the write will leave it.
    """
    for target in targets:
        if target.is_terminal or (target.eval_cp is None and target.eval_mate is None):
            continue
        if pos_eval.get(target.ply + 1, (None, None)) == (None, None):
            pos_eval[target.ply + 1] = (target.eval_cp, target.eval_mate)


class AtomicLineDerivation(NamedTuple):
    """Result of `_derive_atomic_sentinel_lines`.

    sentinel_lines: (flaw_ply, line) pairs that can never be walked; they get `[]`.
    pv_hole_lines: (flaw_ply, line) pairs whose node-0 position is searchable but has no
        pv in this submit; they stay NULL and hold the game back (Phase 271).
    """

    sentinel_lines: set[tuple[int, str]]
    pv_hole_lines: set[tuple[int, str]]
    stored_pv_lines: set[tuple[int, str]]
    """Lines without a pv in this submit whose node-0 row already holds a walkable pv from
    an earlier round. Not written by this submit (they stay NULL or keep what is stored)
    and not a hole: tier 4 can walk them from the stored pv."""


async def _derive_atomic_sentinel_lines(
    game_id: int,
    targets: Sequence[_FullPlyEvalTarget],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    *,
    is_plain_engine_game: bool = False,
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]] | None = None,
) -> AtomicLineDerivation:
    """Re-derive un-walkable (flaw_ply, line) pairs for one
    atomic-submit game, entirely from the worker's OWN submitted evals/PVs.

    Mirrors _build_flaw_multipv2_blobs's classify+walk preamble (overlay in-memory
    evals, classify_game_flaws, walk each flaw's PV via _walk_pv_boards) but makes NO
    engine calls and stops before any continuation-node gather — the atomic-submit
    worker already supplies the MultiPV-2 continuation nodes via body.blob_nodes, so
    the caller (_apply_atomic_submit) assembles those directly via
    _assemble_flaw_blobs_from_submit. This function only classifies (server-
    authoritative: never trusts the worker's local hint-classify) and
    determines which (flaw_ply, line) pairs are structurally un-walkable (< 2-node
    PV walk or missing start board — `[]` sentinel semantics), independent of which
    blob_nodes tokens the worker happened to submit.

    A flaw_ply with a walkable line the worker did NOT submit any token for is
    deliberately left OUT of the returned set (not sentineled) — the caller's
    _assemble_flaw_blobs_from_submit then omits that flaw entirely from blob_map,
    letting classify_game_flaws' blobs_pending=True suppression net it to NULL
    (the "flaw the server found but the worker did not blob" case) rather than
    incorrectly treating it as a structural `[]` sentinel.

    is_plain_engine_game (Phase 271, SEED-261202-k8r; lichess-eval and homogenized games
    pass False and keep the old behaviour) switches on two bug fixes.

    1. The classification sees the evals the write will leave. `dedup_map` is applied with
       the write's own priority (`_resolve_full_eval`: a cache hit beats the worker's
       result), so a cached opening the worker also submitted, and failed, is classified
       on its cached eval here as it is there. And stored evals are part of the
       classification. The overlay used to take every row's
       eval from this submit alone. A position that failed in this round but was
       searched in an earlier one then looked un-analysed here, the flaw next to it was
       not found, and its lines were never examined, while the write below (which keeps
       the stored eval) did create the flaw. The eval map now falls back to the row's
       stored eval wherever this submit has none, exactly as the write does.

    2. A missing pv is a hole, not a sentinel. A line whose node-0 position had NO pv in
       this submit used to be sentineled like an un-walkable one. Under the full lease every non-cached position
    is searched in every round, so a missing pv means the search of that position failed
       in THIS round (it may have succeeded in an earlier one, whose pv was discarded
       unless the ply was already flaw-adjacent then). Writing `[]` made the loss
       permanent, since tier 4 treats `[]` as done. Such a line now goes into
       `pv_hole_lines` instead: it is not written, and the caller holds the game back for
       another round. `[]` is kept for what truly cannot be walked: no start board, a
       game-over node-0 position, or a pv that is present but has no legal first move.
       One exception keeps the retries down: when the node-0 row already holds a
       walkable pv from an earlier round, nothing is lost, tier 4 walks the line from
       that pv. The line goes into `stored_pv_lines` (not written, not a hole).

    Opens and closes its own read session (positions with in-memory eval overlay,
    same pattern as _build_flaw_multipv2_blobs); makes no asyncio.gather calls at
    all (CLAUDE.md hard rule: AsyncSession is not safe for concurrent use — trivially
    satisfied here since there is no gather to begin with).
    """
    # overlay=True (same pattern as _build_flaw_multipv2_blobs).
    targets_by_ply = {t.ply: t for t in targets}
    stored_pv_by_ply: dict[int, str | None] = {}
    if is_plain_engine_game:
        pos_eval = {}
        for target in targets:
            cp, mate, _bm, _pv = _resolve_full_eval(target, dedup_map or {}, engine_result_map)
            pos_eval[target.ply] = (cp, mate)
        _fall_back_to_stored_evals(pos_eval, targets)
    else:
        pos_eval = _reconstruct_pos_eval(targets, {}, engine_result_map)

    async with async_session_maker() as session:
        flaw_result = await _classify_with_overlay(
            game_id, session, overlay=True, pos_eval=pos_eval
        )
        if is_plain_engine_game and flaw_result:
            pv_rows = await session.execute(
                sa.select(GamePosition.ply, GamePosition.pv).where(
                    GamePosition.game_id == game_id, GamePosition.pv.is_not(None)
                )
            )
            stored_pv_by_ply = {row.ply: row.pv for row in pv_rows.all()}
    if flaw_result is None:
        return AtomicLineDerivation(set(), set(), set())

    cap = engine_service.PV_CAP_PLIES
    sentinel_lines: set[tuple[int, str]] = set()
    pv_hole_lines: set[tuple[int, str]] = set()
    stored_pv_lines: set[tuple[int, str]] = set()

    for flaw in flaw_result:
        flaw_ply: int = flaw["ply"]
        for line, node0_ply in [("missed", flaw_ply), ("allowed", flaw_ply + 1)]:
            start_target = targets_by_ply.get(node0_ply)
            if start_target is None:
                sentinel_lines.add((flaw_ply, line))
                continue
            pv = engine_result_map.get(node0_ply, (None, None, None, None))[3]
            if is_plain_engine_game and not pv:
                stored_walk = _walk_pv_boards(
                    start_target.board, stored_pv_by_ply.get(node0_ply), cap
                )
                if len(stored_walk) >= 2:
                    stored_pv_lines.add((flaw_ply, line))
                else:
                    pv_hole_lines.add((flaw_ply, line))
                continue
            walk = _walk_pv_boards(start_target.board, pv, cap)
            if len(walk) < 2:
                sentinel_lines.add((flaw_ply, line))

    return AtomicLineDerivation(sentinel_lines, pv_hole_lines, stored_pv_lines)


FlawBlobLine = Literal["allowed", "missed"]

# (line, node0 offset from the flaw ply): the missed line starts at the flaw ply, the allowed
# line one ply later. Order matters: the lease emits missed tokens before allowed ones.
_FLAW_BLOB_LINE_NODE0_OFFSETS: tuple[tuple[FlawBlobLine, int], ...] = (
    ("missed", 0),
    ("allowed", 1),
)


async def _null_blob_lines_by_ply(
    session: AsyncSession, game_id: int
) -> dict[int, frozenset[FlawBlobLine]]:
    """Return {flaw_ply: lines whose blob column is SQL NULL} for one game.

    The single per-line NULL definition of the tier-4 lane (lease, sentinel branches and
    submit all read it). Only flaws with at least one NULL line appear. An empty line (`{}`)
    is not picked up: it means that no line can be built.
    """
    result = await session.execute(
        sa.select(
            GameFlaw.ply,
            GameFlaw.allowed_pv_lines.is_(None),
            GameFlaw.missed_pv_lines.is_(None),
        ).where(
            GameFlaw.game_id == game_id,
            sa.or_(GameFlaw.allowed_pv_lines.is_(None), GameFlaw.missed_pv_lines.is_(None)),
        )
    )
    null_lines: dict[int, frozenset[FlawBlobLine]] = {}
    for ply, allowed_is_null, missed_is_null in result.all():
        lines: set[FlawBlobLine] = set()
        if allowed_is_null:
            lines.add("allowed")
        if missed_is_null:
            lines.add("missed")
        null_lines[ply] = frozenset(lines)
    return null_lines


def _flaw_pv_values_clause(
    blob_map: dict[int, tuple[list[PvNode], list[PvNode]]],
) -> tuple[str, dict[str, Any]]:
    """Build the `(VALUES ...)` SQL and bind params shared by the two blob writers.

    CAST(:param AS smallint[]) syntax for asyncpg compatibility (not :: cast). Every value is
    a packed line (`pack_pv_lines`), never None (it would put the line back into the tier-4 lane).
    """
    params: dict[str, Any] = {}
    values_parts: list[str] = []
    for i, (ply, (allowed_blobs, missed_blobs)) in enumerate(blob_map.items()):
        params[f"ply_{i}"] = ply
        params[f"allowed_{i}"] = pack_pv_lines(allowed_blobs)
        params[f"missed_{i}"] = pack_pv_lines(missed_blobs)
        values_parts.append(
            f"(CAST(:ply_{i} AS smallint), CAST(:allowed_{i} AS smallint[]),"
            f" CAST(:missed_{i} AS smallint[]))"
        )
    return ", ".join(values_parts), params


async def _batch_update_flaw_pv_lines(
    session: AsyncSession,
    game_id: int,
    blob_map: dict[int, tuple[list[PvNode], list[PvNode]]],
) -> None:
    """Write allowed_pv_lines + missed_pv_lines for each flaw ply, OVERWRITING both.

    One batched UPDATE mirroring _batch_update_pv_rows: CAST(:param AS smallint[]) syntax for
    asyncpg compatibility (not :: cast). Does NOT catch exceptions — caller decides fault
    tolerance. Guard: empty blob_map is a no-op.

    Overwrite semantics are required by _diff_upsert_flaw_rows (a re-classified flaw gets
    fresh blobs). The tier-4 backfill lane must NOT use this writer: it goes through
    _batch_fill_null_flaw_pv_lines so a non-NULL line is never clobbered (D-03).
    """
    if not blob_map:
        return
    values_sql, value_params = _flaw_pv_values_clause(blob_map)
    params: dict[str, Any] = {"game_id": game_id, **value_params}
    sql = sa.text(
        f"UPDATE game_flaws"  # noqa: S608 — no user input; params are bound
        f" SET allowed_pv_lines = v.allowed_pv_lines,"
        f"     missed_pv_lines = v.missed_pv_lines"
        f" FROM (VALUES {values_sql}) AS v(ply, allowed_pv_lines, missed_pv_lines)"
        f" WHERE game_flaws.game_id = :game_id"
        f" AND game_flaws.ply = v.ply"
    )
    await session.execute(sql, params)


async def _batch_fill_null_flaw_pv_lines(
    session: AsyncSession,
    game_id: int,
    blob_map: dict[int, tuple[list[PvNode], list[PvNode]]],
) -> None:
    """Fill-NULL-only variant of _batch_update_flaw_pv_lines for the tier-4 lane (D-03).

    `SET col = COALESCE(game_flaws.col, v.col)` per column: a non-NULL blob (a kept line of
    a flaw whose other line was re-walked) is never overwritten, and a SQL NULL line gets
    the new value. Callers may therefore pass a both-line map or `([], [])` sentinels
    and the untouched line stays byte-identical. Callers always pass lists, never None.
    Does NOT catch exceptions; empty blob_map is a no-op.
    """
    if not blob_map:
        return
    values_sql, value_params = _flaw_pv_values_clause(blob_map)
    params: dict[str, Any] = {"game_id": game_id, **value_params}
    sql = sa.text(
        f"UPDATE game_flaws"  # noqa: S608 — no user input; params are bound
        f" SET allowed_pv_lines = COALESCE(game_flaws.allowed_pv_lines, v.allowed_pv_lines),"
        f"     missed_pv_lines = COALESCE(game_flaws.missed_pv_lines, v.missed_pv_lines)"
        f" FROM (VALUES {values_sql}) AS v(ply, allowed_pv_lines, missed_pv_lines)"
        f" WHERE game_flaws.game_id = :game_id"
        f" AND game_flaws.ply = v.ply"
    )
    await session.execute(sql, params)


async def _refresh_blobs_completed(session: AsyncSession, game_id: int) -> None:
    """Maintain `games.blobs_completed_at` BIDIRECTIONALLY.

    Probes for any flaw of the game with a NULL blob line (either column; a per-game
    lookup on the game_id index, not index-only) and stamps the games-side column
    accordingly: `now()` when no NULL line remains, NULL when one does.

    Load-bearing rule: the invariant runs in BOTH directions. A stamp-only-if-empty
    design would silently drop a reclassified game out of the tier-4 blob-backfill
    population forever — tier-3 branch (b) picks lichess-eval games whose
    full_evals_completed_at is already stamped, and _classify_and_fill_oracle's
    diff/upsert reclassification can insert a fresh NULL-blob ply on a game
    that already carries a blobs_completed_at stamp from an earlier tier-4 pass.
    Without the clear direction that game would never be re-picked.

    Does NOT commit — the caller owns the transaction (mirrors
    _batch_update_flaw_pv_lines, not _stamp_best_moves_completed_directly).
    """
    # SEED-261112-s4v D-03: the short-line repair NULLs a single line of a flaw. The probe
    # used to look at allowed_pv_lines only, so a missed-only NULL would have been stamped
    # complete and never re-walked; either NULL line keeps the game pending.
    probe = await session.execute(
        sa.text(
            "SELECT 1 FROM game_flaws WHERE game_id = :game_id"
            " AND (allowed_pv_lines IS NULL OR missed_pv_lines IS NULL) LIMIT 1"
        ),
        {"game_id": game_id},
    )
    has_null_blob_flaw = probe.first() is not None
    stamp_value = None if has_null_blob_flaw else datetime.now(timezone.utc)
    await session.execute(
        sa.text("UPDATE games SET blobs_completed_at = :value WHERE id = :game_id"),
        {"value": stamp_value, "game_id": game_id},
    )


def _replay_board_at_ply(pgn_text: str, game_id: int) -> dict[int, chess.Board] | None:
    """Replay a stored PGN to {ply: board before that ply's move}, plus the final board at
    the game's last ply; None on parse failure.

    A raise here is a bug (stored PGN parsed cleanly at import), so it is captured to
    Sentry the same way _collect_full_ply_targets does; the caller returns an empty lease,
    which silently skips the whole tier-4 blob otherwise.
    """
    try:
        pgn_game = chess.pgn.read_game(io.StringIO(pgn_text))
    except Exception as exc:
        sentry_sdk.set_tag("source", "full_eval_drain")
        sentry_sdk.set_context("flaw_blob", {"game_id": game_id, "stage": "pgn_parse"})
        sentry_sdk.capture_exception(exc)
        return None
    if pgn_game is None:
        return None

    board_at_ply: dict[int, chess.Board] = {}
    board = pgn_game.board()
    ply = first_ply(board)
    for node in pgn_game.mainline():
        board_at_ply[ply] = board.copy()
        board.push(node.move)
        ply += 1
    # Bug fix (Phase 274 review): the final position (the last ply) was missing,
    # so the allowed line of a last-move flaw had no start board and tier 4 stored it as a
    # permanent `[]` even when the final row held the refutation pv (engine and lichess-eval
    # games alike). A game-over final board has no pv and still becomes a sentinel below.
    board_at_ply[ply] = board.copy()
    return board_at_ply


async def _build_flaw_blob_lease_positions(
    game_id: int,
) -> tuple[list[FlawBlobLeasePosition], set[tuple[int, str]]]:
    """Build lease positions for one game's NULL blob lines.

    Opens a READ session, loads the game PGN, each flaw's NULL lines (_null_blob_lines_by_ply:
    a flaw may have only its allowed or only its missed line NULL after a short-line
    repair, D-03), and game_positions PV strings at the node-0 plies of those lines only.
    Closes the session, then replays the PGN to a per-ply board map and, for each NULL
    line ("missed" starts at flaw_ply, "allowed" at flaw_ply+1), calls _walk_pv_boards
    with the stored game_positions.pv string.

    Returns (lease_positions, sentinel_lines):
    - lease_positions: FlawBlobLeasePosition list. Token = "{flaw_ply}:{line}:{node_k}".
      fen = board.fen() for each EVEN (solver) node k in a walkable PV (walk length
      >= 2). Odd (defender) nodes are never leased: the gate only reads
      solver nodes, so defender continuation evals are dead weight. Only NULL lines are
      leased, so the submit's token validation rejects a token for a kept line.
    - sentinel_lines: set of (flaw_ply, line) for NULL lines with NULL pv, missing start
      board, or < 2-node walks (un-fillable; caller writes [] sentinel for these).

    Engine and lichess %eval games are handled identically: no is_lichess
    branch in the PV walk — game_positions.pv is populated for both at flaw plies.

    No asyncio.gather, no engine calls — all CPU work (PGN replay, PV walk) happens after
    the session closes. CLAUDE.md hard rule: AsyncSession is not safe for concurrent use.
    """
    # ── Read phase: load game, NULL lines, and per-ply PV strings ─────────────
    async with async_session_maker() as session:
        game = await session.scalar(select(Game).where(Game.id == game_id))
        if game is None:
            return [], set()

        pgn_text: str = game.pgn

        # Only flaws that still need blobs (predicate consistency with tier-4 lottery).
        null_lines = await _null_blob_lines_by_ply(session, game_id)
        if not null_lines:
            return [], set()

        # PV walk uses boards at the node-0 ply of each NULL line only.
        target_plies: set[int] = {
            flaw_ply + offset
            for flaw_ply, lines in null_lines.items()
            for line, offset in _FLAW_BLOB_LINE_NODE0_OFFSETS
            if line in lines
        }

        pv_result = await session.execute(
            sa.select(GamePosition.ply, GamePosition.pv).where(
                GamePosition.game_id == game_id,
                GamePosition.user_id == game.user_id,
                GamePosition.ply.in_(target_plies),
            )
        )
        pv_at_ply: dict[int, str | None] = {row.ply: row.pv for row in pv_result.all()}
    # read_session closed — no sessions open during CPU work below

    # ── CPU phase: replay PGN to build per-ply board map ──────────────────────
    board_at_ply = _replay_board_at_ply(pgn_text, game_id)
    if board_at_ply is None:
        return [], set()

    cap = engine_service.PV_CAP_PLIES
    lease_positions: list[FlawBlobLeasePosition] = []
    sentinel_lines: set[tuple[int, str]] = set()

    for flaw_ply in sorted(null_lines):
        for line, offset in _FLAW_BLOB_LINE_NODE0_OFFSETS:
            if line not in null_lines[flaw_ply]:
                continue
            start_board = board_at_ply.get(flaw_ply + offset)
            if start_board is None:
                # Board beyond the game end or PGN parse gap → un-fillable sentinel.
                sentinel_lines.add((flaw_ply, line))
                continue
            walk = _walk_pv_boards(start_board, pv_at_ply.get(flaw_ply + offset), cap)
            if len(walk) < 2:
                # NULL pv → 1-node walk (just start_board); gate discards 1-node blobs.
                sentinel_lines.add((flaw_ply, line))
                continue
            # Only solver (even) nodes are gate-read, so defender (odd)
            # nodes are never leased — halves the tier-4 continuation-eval compute. The
            # assembler fills skipped odd indices with all-None placeholders at submit.
            for k in range(0, len(walk), 2):
                token = f"{flaw_ply}:{line}:{k}"
                lease_positions.append(FlawBlobLeasePosition(token=token, fen=walk[k].fen()))

    return lease_positions, sentinel_lines


def flaw_blob_lease_part(
    positions: list[FlawBlobLeasePosition],
) -> list[FlawBlobLeasePosition]:
    """The positions to hand out now: all of them, or the first flaws that fit one request.

    Bug fix (2026-12-16, game 2781214): a game with more than MAX_SUBMIT_EVALS positions had
    `[]` written into every line, so none of its flaws ever got a line or a tactic tag. It is
    now leased in parts. The cut falls between flaws, never inside one; the flaws left out
    stay NULL, so the game stays pending and a later draw leases the next part.
    """
    if len(positions) <= MAX_SUBMIT_EVALS:
        return positions
    # Positions are in flaw order, so everything before this flaw is complete and fits.
    first_flaw_left_out = _parse_token(positions[MAX_SUBMIT_EVALS].token)[0]
    return [p for p in positions if _parse_token(p.token)[0] < first_flaw_left_out]


def _flaws_held_for_next_part(
    lease_positions: Sequence[FlawBlobLeasePosition], evals: Sequence[FlawBlobSubmitEval]
) -> set[int]:
    """Flaws of a game leased in parts (`flaw_blob_lease_part`) that this submit leaves out.

    Nothing may be written for them: a sentinel for one line would put `[]` into the
    other, walkable line as well. Empty for a game that fits one request.
    """
    if len(lease_positions) <= MAX_SUBMIT_EVALS:
        return set()
    submitted = {_parse_token(e.token)[0] for e in evals}
    return {_parse_token(p.token)[0] for p in lease_positions} - submitted


def _parse_token(token: str) -> tuple[int, str, int]:
    """Parse a "{flaw_ply}:{line}:{node_k}" reassembly token.

    Args:
        token: The opaque server-issued token echoed by the worker on submit.

    Returns:
        (flaw_ply, line, node_k) where line ∈ {"missed", "allowed"}.

    Raises:
        ValueError: On malformed token (wrong number of parts, non-integer
            flaw_ply/node_k, or line not in {"missed", "allowed"}).
    """
    parts = token.split(":", 2)
    if len(parts) != 3:
        raise ValueError(f"Token must have 3 colon-separated parts: {token!r}")
    flaw_ply_str, line, node_k_str = parts
    if line not in ("missed", "allowed"):
        raise ValueError(f"Token line must be 'missed' or 'allowed': {token!r}")
    return int(flaw_ply_str), line, int(node_k_str)


def _assemble_one_line_blob(
    flaw_ply: int,
    line: str,
    node_results: dict[tuple[int, str, int], FlawBlobSubmitEval | AtomicBlobNode],
    sentinel_lines: set[tuple[int, str]],
) -> list[PvNode]:
    """Assemble one PvNode list for a flaw line from indexed worker results.

    Sentinel lines (from _build_flaw_blob_lease_positions) and lines missing
    a node-0 result both return []. Only EVEN (solver) node_k
    are leased/evaluated, so the walk steps k = 0, 2, 4, ... and inserts an all-None
    placeholder PvNode for each skipped odd (defender) index, keeping the gate's
    index-parity convention intact. A missing EVEN node is a gap (stop); the result
    therefore always ends on a real even solver node — never a trailing placeholder —
    preserving _strip_trailing_only_moves' "last solver node is real" assumption.

    Odd-k entries in node_results (old fat-lease/atomic workers still submitting
    defender nodes) are intentionally never read — server-authoritative discard.
    su='' maps from None second_uci.
    """
    if (flaw_ply, line) in sentinel_lines:
        return []
    node0 = node_results.get((flaw_ply, line, 0))
    if node0 is None:
        return []
    nodes: list[PvNode] = []
    k = 0
    while True:
        res = node_results.get((flaw_ply, line, k))
        if res is None:
            break  # Missing EVEN node = gap; missing odd nodes are placeholders below.
        if k > 0:
            nodes.append(_placeholder_defender_node())  # The skipped odd index k-1.
        su: str = res.second_uci if res.second_uci is not None else ""
        nodes.append(
            PvNode(b=res.best_cp, bm=res.best_mate, s=res.second_cp, sm=res.second_mate, su=su)
        )
        k += 2
    return nodes


def _assemble_flaw_blobs_from_submit(
    game_id: int,
    submit_evals: Sequence[FlawBlobSubmitEval | AtomicBlobNode],
    sentinel_lines: set[tuple[int, str]],
) -> dict[int, tuple[list[PvNode], list[PvNode]]]:
    """Assemble PvNode blobs from worker MultiPV=2 results (tier-4 submit path AND the
    atomic-submit path).

    Pure CPU helper — no engine calls, no DB sessions. Parses tokens, groups by
    (flaw_ply, line, node_k), and builds list[PvNode] per line. Lines in
    sentinel_lines and lines missing a node-0 result both get [].

    All (flaw_ply, line) pairs found across submitted evals and sentinel_lines
    appear in the returned blob_map. The caller writes [] for sentinels via
    _batch_update_flaw_pv_lines (the sentinel write clears the IS NULL predicate).
    A flaw_ply with NEITHER a submitted token NOR a sentinel_lines entry for EITHER
    line is intentionally left OUT of the returned blob_map entirely: the caller's
    classify_game_flaws sees flaw_pv_blobs.get(flaw_ply) is
    None for that flaw and, with blobs_pending=True, suppresses its tag to NULL
    instead of persisting it raw/ungated.

    Token format: "{flaw_ply}:{line}:{node_k}". All three components
    are used as the index key so "10:missed:2" and "10:allowed:2" remain distinct.
    su='' maps from None second_uci on the wire.

    Args:
        game_id: Owning game (informational — not used in the pure CPU path).
        submit_evals: Worker evaluation results, each carrying an echoed token.
            FlawBlobSubmitEval (tier-4) and AtomicBlobNode (atomic-submit) share
            the identical field set (token/best_cp/best_mate/second_cp/second_mate/
            second_uci) so either submit shape can be assembled here unchanged.
        sentinel_lines: Set of (flaw_ply, line) pairs identified as un-fillable
            by the lease builder (NULL PV or < 2-node walk). These get [] blobs.

    Returns:
        blob_map: {flaw_ply → (allowed_pv_lines_value, missed_pv_lines_value)}
        where each value is a list[PvNode] (possibly [] for sentinels).
    """
    # Index worker results by (flaw_ply, line, node_k) — all three components.
    node_results: dict[tuple[int, str, int], FlawBlobSubmitEval | AtomicBlobNode] = {}
    for e in submit_evals:
        try:
            key = _parse_token(e.token)
        except ValueError, IndexError:
            # Malformed token: skip silently; endpoint validates tokens upstream.
            continue
        node_results[key] = e

    # Collect all unique flaw plies from submitted evals + sentinel_lines.
    flaw_plies_from_evals: set[int] = {fp for fp, _ln, _k in node_results}
    flaw_plies_from_sentinels: set[int] = {fp for fp, _ln in sentinel_lines}
    all_flaw_plies = flaw_plies_from_evals | flaw_plies_from_sentinels

    blob_map: dict[int, tuple[list[PvNode], list[PvNode]]] = {}
    for flaw_ply in all_flaw_plies:
        allowed_blob = _assemble_one_line_blob(flaw_ply, "allowed", node_results, sentinel_lines)
        missed_blob = _assemble_one_line_blob(flaw_ply, "missed", node_results, sentinel_lines)
        blob_map[flaw_ply] = (allowed_blob, missed_blob)

    return blob_map


@dataclass(frozen=True)
class FlawBlobApplyOutcome:
    """Result of apply_flaw_blob_results; the caller maps `status` to its transport.

    The router turns game_missing into 404 and foreign_token into 422; the server-pool
    drain tick (D-12) ignores the HTTP shape and reads blobs_written only.
    """

    status: Literal["applied", "nothing_pending", "game_missing", "foreign_token"]
    blobs_written: int
    foreign_token: str | None = None


def _flaw_line_tag_columns(
    line: FlawBlobLine,
    flaw_ply: int,
    fen_map: dict[int, str],
    positions: list[GamePosition],
    blob: list[PvNode] | None,
    pre_flaw_eval_cp: int | None,
) -> dict[str, int | None]:
    """Re-derive one line's four tactic columns via the live gated classifier."""
    motif, piece, confidence, depth = _classify_tactic_gated(
        flaw_ply, fen_map, positions, line, blob, pre_flaw_eval_cp
    )
    return {
        f"{line}_tactic_motif": motif,
        f"{line}_tactic_piece": piece,
        f"{line}_tactic_confidence": confidence,
        f"{line}_tactic_depth": depth,
    }


def _build_flaw_blob_tag_updates(
    game: Game,
    null_lines: dict[int, frozenset[FlawBlobLine]],
    blob_map: dict[int, tuple[list[PvNode], list[PvNode]]],
    positions: list[GamePosition],
    fen_map: dict[int, str],
) -> list[dict[str, Any]]:
    """Per-flaw tag updates for the NULL lines only (D-03).

    A flaw with only its missed line re-walked gets only the four missed_tactic_* keys;
    the allowed_tactic_* columns keep their stored values (bulk_update_tactic_tags SETs
    exactly the keys it is given). The caller groups the result by key set before the
    executemany so no batch mixes column sets.
    """
    positions = index_by_ply(positions)
    updates: list[dict[str, Any]] = []
    for flaw_ply, lines in null_lines.items():
        blob_pair = blob_map.get(flaw_ply)
        blobs_by_line: dict[FlawBlobLine, list[PvNode] | None] = {
            "allowed": blob_pair[0] if blob_pair is not None else None,
            "missed": blob_pair[1] if blob_pair is not None else None,
        }
        pre_flaw_eval_cp: int | None = (
            positions[flaw_ply - 1].eval_cp
            if flaw_ply >= 1 and flaw_ply - 1 < len(positions)
            else None
        )
        update_row: dict[str, Any] = {
            "user_id": game.user_id,
            "game_id": game.id,
            "ply": flaw_ply,
        }
        for line in sorted(lines):
            update_row.update(
                _flaw_line_tag_columns(
                    line,
                    flaw_ply,
                    fen_map,
                    positions,
                    blobs_by_line[line],
                    pre_flaw_eval_cp,
                )
            )
        updates.append(update_row)
    return updates


async def _write_flaw_blob_tag_updates(
    session: AsyncSession, updates: list[dict[str, Any]]
) -> None:
    """bulk_update_tactic_tags once per distinct column set (no mixed-key executemany)."""
    groups: dict[frozenset[str], list[dict[str, Any]]] = {}
    for update_row in updates:
        tag_keys = frozenset(k for k in update_row if k in TACTIC_TAG_COLUMNS)
        groups.setdefault(tag_keys, []).append(update_row)
    for group in groups.values():
        await bulk_update_tactic_tags(session, group)


async def stamp_flaw_blob_sentinels(game_id: int, plies: Collection[int]) -> None:
    """Write `[]` sentinels into the NULL blob lines of `plies` and refresh the game stamp.

    Used when a game has nothing to lease (`plies` = the flaw plies of the un-fillable
    lines). The write is fill-NULL-only
    (D-03: a kept non-NULL line is never clobbered by the sentinel), serialised against
    the submit path by the per-game advisory lock, and always ends in
    _refresh_blobs_completed. An empty `plies` collection writes nothing and only refreshes
    the stamp: the forward-progress backstop that stops the tier-4 lottery re-picking a
    game forever after a missed stamp.
    """
    async with async_session_maker() as session:
        await session.execute(
            sa.text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _game_write_lock_key(game_id)},
        )
        sentinel_blob_map: dict[int, tuple[list[PvNode], list[PvNode]]] = {
            ply: ([], []) for ply in plies
        }
        await _batch_fill_null_flaw_pv_lines(session, game_id, sentinel_blob_map)
        await _refresh_blobs_completed(session, game_id)
        await session.commit()


async def apply_flaw_blob_results(
    game_id: int,
    evals: Sequence[FlawBlobSubmitEval],
    *,
    in_tx_hook: Callable[[AsyncSession], Awaitable[None]] | None = None,
) -> FlawBlobApplyOutcome:
    """Apply tier-4 flaw-blob results for one game: the shared core of /flaw-blob-submit
    and the server-pool blob-only drain tick (D-12).

    Isolated from the atomic-submit write path (apply_full_eval): does not call
    _classify_and_fill_oracle, does not stamp full_evals_completed_at, never writes
    game_best_moves, eval_cp or eval_mate (D-06). Only NULL blob lines are written
    (fill-NULL-only) and only those lines' four tactic columns are re-derived (D-03). No
    engine calls, no asyncio.gather. Raises no HTTPException: statuses are returned.

    Flow:
    1. Read phase: load Game + all GamePosition rows + the per-line NULL set.
    2. Idempotency gate: no NULL line left -> stamp refresh, status nothing_pending.
    3. Re-derive the per-line lease and reject any token outside it (foreign_token): a
       token for a kept (non-NULL) line was never leased. For a game leased in parts the
       flaws without a token are left alone (`_flaws_held_for_next_part`).
    4. CPU phase: assemble blob_map, build fen_map, classify per NULL line.
    5. Write phase under the per-game advisory lock: survivor re-read, fill-NULL-only blob
       write, per-column-set tag write, stamp refresh, `in_tx_hook`, commit.

    `in_tx_hook(write_session)` runs inside the write transaction right before the commit
    (the router uses it for the worker heartbeat upsert). The Maia re-score stays with the
    callers: maia_flaw_scoring imports this module.
    """
    # ── Read phase ────────────────────────────────────────────────────────────
    async with async_session_maker() as read_session:
        game = await read_session.scalar(select(Game).where(Game.id == game_id))
        if game is None:
            return FlawBlobApplyOutcome(status="game_missing", blobs_written=0)

        positions_result = await read_session.execute(
            select(GamePosition)
            .where(GamePosition.game_id == game_id, GamePosition.user_id == game.user_id)
            .order_by(GamePosition.ply)
        )
        positions = list(positions_result.scalars().all())
        null_lines = await _null_blob_lines_by_ply(read_session, game_id)
    # read_session closed

    # ── Idempotency gate: all blobs already written → no-op double-submit ──
    # Backstop: no session is open here (read_session is closed) — open a
    # short one to run the stamp refresh. Same forward-progress rationale as the
    # /flaw-blob-lease backstop: this is a nothing-to-do path that must not
    # let a previously-missed stamp go uncorrected forever.
    if not null_lines:
        async with async_session_maker() as write_session:
            await _refresh_blobs_completed(write_session, game_id)
            await write_session.commit()
        return FlawBlobApplyOutcome(status="nothing_pending", blobs_written=0)

    # ── Re-derive lease for token validation and sentinel detection ───────────
    # _build_flaw_blob_lease_positions opens its own sessions (after our read_session
    # was closed) so the CLAUDE.md no-concurrent-session rule is satisfied.
    lease_positions, sentinel_lines = await _build_flaw_blob_lease_positions(game_id)
    valid_tokens: set[str] = {pos.token for pos in lease_positions}

    # Security: reject tokens not issued in the current lease. Workers only receive tokens
    # for walkable PV nodes of NULL lines; sentinel-line tokens and tokens for a kept
    # (non-NULL) line were never emitted and must never be accepted (T-252-04).
    for e in evals:
        if e.token not in valid_tokens:
            return FlawBlobApplyOutcome(
                status="foreign_token", blobs_written=0, foreign_token=e.token
            )

    held = _flaws_held_for_next_part(lease_positions, evals)
    sentinel_lines = {(ply, line) for ply, line in sentinel_lines if ply not in held}
    null_lines = {ply: lines for ply, lines in null_lines.items() if ply not in held}

    # ── CPU phase: assemble blobs + classify ─────────────────────────────────
    blob_map = _assemble_flaw_blobs_from_submit(game_id, evals, sentinel_lines)
    fen_map = _recompute_fen_map(game.pgn)

    # Per-game gated retag — only the tactic columns of the NULL lines; no severity/phase
    # reclassification.
    updates = _build_flaw_blob_tag_updates(game, null_lines, blob_map, positions, fen_map)

    # ── Write phase: blobs + tactic tags in one transaction ──────────────────
    async with async_session_maker() as write_session:
        # Bug fix (Sentry FLAWCHESS-8D): `null_lines` above was computed in
        # a read session that CLOSED before this write session opened. If
        # scripts/opening_cache_repair.py's `rederive` stage deletes one of
        # those plies in the window between that read and this write, `updates`
        # (built from null_lines, independent of which tokens the worker
        # submitted) still carries an entry for the now-vanished ply, and
        # bulk_update_tactic_tags's ORM bulk-update-by-PK asserts exactly one
        # row matched per parameter set — raising StaleDataError on that ply
        # and turning this 200 into a 500 that loses every blob in the batch.
        # The advisory lock alone does not close the window (the stale read
        # already happened); the in-lock re-read below, filtering BOTH write
        # payloads down to plies still present, is the load-bearing half.
        await write_session.execute(
            sa.text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _game_write_lock_key(game_id)},
        )
        surviving_plies: set[int] = set(
            (
                await write_session.execute(
                    sa.select(GameFlaw.ply).where(
                        GameFlaw.game_id == game_id,
                        GameFlaw.user_id == game.user_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        blob_map = {ply: blob for ply, blob in blob_map.items() if ply in surviving_plies}
        updates = [u for u in updates if u["ply"] in surviving_plies]

        await _batch_fill_null_flaw_pv_lines(write_session, game_id, blob_map)
        await _write_flaw_blob_tag_updates(write_session, updates)
        await _refresh_blobs_completed(write_session, game_id)
        if in_tx_hook is not None:
            await in_tx_hook(write_session)
        await write_session.commit()

    return FlawBlobApplyOutcome(status="applied", blobs_written=len(blob_map))


# Minimal duck-typed view so count_game_severities can be called with a
# synthetic user_color without mutating the ORM Game object.
class _GameColorView:
    """Provides the user_color attribute for count_game_severities.

    count_game_severities reads only game.user_color; this thin wrapper avoids
    mutating the ORM object and avoids deepcopy overhead. Named with a leading
    underscore — internal to eval_apply, not exported.
    """

    def __init__(self, game: Game, user_color: str) -> None:
        self._game = game
        self.user_color = user_color

    def __getattr__(self, name: str) -> object:
        return getattr(self._game, name)


# Module-level set for per-user flaw completion signals. A lightweight
# append-only set; nothing reads it yet.
_recently_flaw_completed_users: set[int] = set()


def _signal_flaw_completion(user_id: int) -> None:
    """Mark a user as having newly-completed flaw analysis.

    No-op beyond a set insert.
    The set is intentionally not bounded — at 8.4k games/day and ~few hundred
    users, it stays small in practice.
    """
    _recently_flaw_completed_users.add(user_id)


# ---------------------------------------------------------------------------
# best-move candidate rows (Gem/Great detection)
# ---------------------------------------------------------------------------


def _contiguous_san_prefix(targets: Sequence[_FullPlyEvalTarget]) -> list[str]:
    """The game's COMPLETE SAN move order, for find_opening_ply_count.

    Reconstructed from the DEEPEST non-terminal target's `board.move_stack` — a
    chess.Board snapshot carries its own full push history regardless of which
    OTHER targets happen to be present in `targets` — plus that target's own
    `move_san` (the move about to be played FROM that position, i.e. its ply's
    own contribution to the prefix). Every target in a single game's `targets`
    shares the same linear move history by construction (`_collect_full_ply_targets`
    walks the PGN exactly once), so reconstructing the prefix from the single
    deepest target is sufficient — no need to walk every target.

    Book moves are always a prefix from ply 0, and find_opening_ply_count stops at
    the first non-book move, so only this prefix matters.

    Don't rebuild the prefix from per-target move_san: a sparse `targets` without
    ply 0 would silently collapse book depth to 0 and misclassify a genuinely
    in-book ply as out-of-book. This implementation never depends on ply 0 being
    present in `targets` — only on the deepest target's own board carrying real
    history, true for every real call site (both `_full_drain_tick` and
    `_apply_atomic_submit` build boards via one continuous PGN/game walk). Both
    production lanes pass full, ply-0-anchored targets anyway, so this is
    defense-in-depth for a sparse or future caller.

    Returns [] when `targets` has no non-terminal entries.
    """
    non_terminal = [t for t in targets if not t.is_terminal]
    if not non_terminal:
        return []
    deepest = max(non_terminal, key=lambda t: t.ply)
    # "From position" games (lichess standard variant with a custom initial FEN —
    # user-facing imports don't filter these) carry a move_stack that is legal only
    # from their own root, not the standard start. Replaying it from chess.Board()
    # raised AssertionError in san() (FLAWCHESS-8W). Such games have no standard
    # opening theory, so book_plies is 0 by definition — return an empty prefix.
    # Mirrors the custom-FEN-survivor handling in opening_insights_service.py.
    if deepest.board.root().fen() != chess.STARTING_FEN:
        return []
    replay_board = chess.Board()
    sans: list[str] = []
    for move in deepest.board.move_stack:
        sans.append(replay_board.san(move))
        replay_board.push(move)
    if deepest.move_san is not None:
        sans.append(deepest.move_san)
    return sans


async def _build_best_move_candidates(
    game_id: int,
    targets: Sequence[_FullPlyEvalTarget],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    second_best_map: dict[int, tuple[int | None, int | None, str | None]] | None,
    source: str = "drain-local",
) -> list[dict[str, Any]]:
    """Build game_best_moves candidate rows for the game, off any session.

    For each out-of-book ply where the played move == Stockfish's best move AND the
    move beats the runner-up by >= INACCURACY_DROP in expected score, score
    the played move with backend Maia-3 at the mover's pinned+clamped ELO
    and emit a candidate row (raw continuous storage — the Gem/Great tier is decided
    at query time).

    Session discipline (CLAUDE.md hard rule, mirrors _build_flaw_multipv2_blobs):
      - candidate identification is pure in-memory (targets + engine_result_map),
      - the targeted evaluate_nodes_multipv2 fallback runs in ONE
        asyncio.gather with NO session open,
      - the game's rating metadata is read in a short session that is CLOSED before
        any Maia inference,
      - the returned rows are UPSERTed later by apply_full_eval in its own late write
        session, so they land in the SAME commit as the rest of the eval.

    A ply missing from second_best_map (None/empty map, or a ply the map
    simply doesn't cover) gets a bounded, backend-owned evaluate_nodes_multipv2(board)
    fallback — NOT a worker-protocol change (the extra Stockfish `go` runs on the
    backend's own SCHED_IDLE pool). This is the RARE case for
    the remote-worker lane (v2 workers submit their own second-best data via
    `second_best`, threaded through by the caller); it stays the COMMON case for a
    tier-4b/local-drain caller that hasn't computed second-best itself.

    source: a caller-supplied label (e.g. "drain-local",
    "worker-submit-fallback") tagged on the Sentry event emitted when the fallback
    branch fires, so a worker-submit-path fallback (the regression signal,
    expected ~zero) is queryable independent of the expected drain-local
    fallback noise. Defaults to "drain-local" for the existing local-drain/tier-4b
    call sites, which do not (yet) pass this explicitly.

    Returns [] (no rows, no crash) when Maia is disabled (score_move returns None
    because onnxruntime is absent), the game is gone, or anything unexpected fails —
    a lean/misconfigured backend must never abort eval-apply over gem detection.
    """
    if not targets:
        return []
    second_best_map = second_best_map or {}
    try:
        book_plies = _book_ply_count(targets)

        candidate_targets = _identify_candidate_targets(targets, engine_result_map, book_plies)
        if not candidate_targets:
            return []

        fallback_by_ply = await _fetch_multipv2_fallback(
            game_id, candidate_targets, second_best_map, source
        )

        rating_metadata = await _fetch_rating_metadata(game_id)
        if rating_metadata is None:
            return []
        white_rating, black_rating, platform, tc_bucket, is_correspondence = rating_metadata

        # Run in a worker thread: the Maia score_move calls inside
        # take ~150 ms each (6-13 per game) and would freeze the API event loop
        # for 1-2 s per submitted game if run synchronously. The helper is
        # pure (no session), onnxruntime releases the GIL, and InferenceSession.run
        # is safe to call concurrently from several threads.
        return await asyncio.to_thread(
            _assemble_candidate_rows,
            game_id,
            candidate_targets,
            engine_result_map,
            second_best_map,
            fallback_by_ply,
            white_rating,
            black_rating,
            platform,
            tc_bucket,
            is_correspondence,
        )
    except Exception:
        # Gem detection is a secondary concern: it must never abort the primary eval
        # write. Report and yield no rows (the eval + flaws still commit).
        sentry_sdk.set_context("best_move_candidates", {"game_id": game_id})
        sentry_sdk.capture_exception()
        return []


def _book_ply_count(targets: Sequence[_FullPlyEvalTarget]) -> int:
    """Stage 1 of `_build_best_move_candidates`: count the in-book plies (pure,
    in-memory, no re-parse). Plies at or after this count are out of book.
    """
    return find_opening_ply_count(_contiguous_san_prefix(targets))


def _identify_candidate_targets(
    targets: Sequence[_FullPlyEvalTarget],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    book_plies: int,
) -> list[_FullPlyEvalTarget]:
    """Stage 2 of `_build_best_move_candidates`: identify candidates — out-of-book
    plies where the played move == Stockfish's best move.
    """
    candidate_targets: list[_FullPlyEvalTarget] = []
    for t in targets:
        if t.is_terminal or t.move_uci is None or t.ply < book_plies:
            continue
        entry = engine_result_map.get(t.ply)
        if entry is None:
            continue
        best_uci = entry[2]
        if best_uci is None or best_uci != t.move_uci:
            continue
        candidate_targets.append(t)
    return candidate_targets


async def _fetch_multipv2_fallback(
    game_id: int,
    candidate_targets: Sequence[_FullPlyEvalTarget],
    second_best_map: dict[int, tuple[int | None, int | None, str | None]],
    source: str,
) -> dict[
    int, tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None]
]:
    """Stage 3 of `_build_best_move_candidates`: fallback — plies lacking a
    runner-up get a targeted MultiPV-2 Stockfish call. ONE gather, NO session open
    (CLAUDE.md hard rule).
    """
    fallback_targets = [t for t in candidate_targets if t.ply not in second_best_map]
    fallback_by_ply: dict[
        int,
        tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None],
    ] = {}
    if fallback_targets:
        # Tag by source so a worker-submit-path fallback
        # (the regression signal, expected ~zero post-shift) is queryable
        # independent of the expected drain-local fallback noise. Variables go
        # in set_context, never the message string (CLAUDE.md Sentry rules).
        sentry_sdk.set_tag("source", source)
        sentry_sdk.set_context(
            "best_move_candidates_fallback",
            {"game_id": game_id, "fallback_ply_count": len(fallback_targets)},
        )
        results = await asyncio.gather(
            *(engine_service.evaluate_nodes_multipv2(t.board) for t in fallback_targets)
        )
        for t, res in zip(fallback_targets, results, strict=True):
            fallback_by_ply[t.ply] = res
    return fallback_by_ply


async def _fetch_rating_metadata(
    game_id: int,
) -> tuple[int | None, int | None, Platform, "TimeControlBucket | None", bool] | None:
    """Stage 4 of `_build_best_move_candidates`: rating metadata — short read session,
    CLOSED before any Maia inference (session-discipline hard rule, see
    `_build_best_move_candidates`'s docstring).
    """
    async with async_session_maker() as read_session:
        game_row = (
            await read_session.execute(
                select(
                    Game.white_rating,
                    Game.black_rating,
                    Game.platform,
                    Game.time_control_bucket,
                    Game.time_control_str,
                ).where(Game.id == game_id)
            )
        ).one_or_none()
    if game_row is None:
        return None
    white_rating, black_rating, platform_raw, tc_bucket_raw, tc_str = game_row
    is_correspondence = is_correspondence_time_control(tc_str)
    platform = cast(Platform, platform_raw)
    tc_bucket = cast("TimeControlBucket | None", tc_bucket_raw)
    return white_rating, black_rating, platform, tc_bucket, is_correspondence


def _assemble_candidate_rows(
    game_id: int,
    candidate_targets: Sequence[_FullPlyEvalTarget],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    second_best_map: dict[int, tuple[int | None, int | None, str | None]],
    fallback_by_ply: dict[
        int,
        tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None],
    ],
    white_rating: int | None,
    black_rating: int | None,
    platform: Platform,
    tc_bucket: "TimeControlBucket | None",
    is_correspondence: bool,
) -> list[dict[str, Any]]:
    """Stage 5 of `_build_best_move_candidates`: gate + Maia inference + row
    assembly — NO session open.
    """
    rows: list[dict[str, Any]] = []
    for t in candidate_targets:
        played_uci = t.move_uci
        if played_uci is None:  # unreachable (filtered above); narrows for ty
            continue
        best_cp, best_mate, _best_uci, _pv = engine_result_map[t.ply]
        second = second_best_map.get(t.ply)
        if second is not None:
            second_cp, second_mate = second[0], second[1]
        else:
            fb = fallback_by_ply.get(t.ply)
            if fb is None:
                continue
            second_cp, second_mate = fb[4], fb[5]

        mover = mover_color_for_ply(t.ply)
        if not passes_inaccuracy_gate(best_cp, best_mate, second_cp, second_mate, mover):
            continue

        raw_rating = white_rating if mover == "white" else black_rating
        if raw_rating is None:
            # No rating for the mover — can't pin the Maia ELO; skip gracefully.
            continue
        elo = pinned_elo_for_mover(
            raw_rating=raw_rating,
            platform=platform,
            time_control_bucket=tc_bucket,
            is_correspondence=is_correspondence,
        )
        prob = score_move(t.board.fen(), elo, played_uci)
        if prob is None:
            # Maia disabled (no onnxruntime) or move not in the policy — no candidate.
            continue
        rows.append(
            {
                "game_id": game_id,
                "ply": t.ply,
                "maia_prob": float(prob),
                "best_cp": best_cp,
                "best_mate": best_mate,
                "second_cp": second_cp,
                "second_mate": second_mate,
            }
        )
    return rows


async def _upsert_best_move_rows(session: AsyncSession, rows: Sequence[dict[str, Any]]) -> None:
    """Idempotently UPSERT candidate rows on the (game_id, ply) natural key.

    Re-analysis can revisit a game, so ON CONFLICT DO UPDATE refreshes the stored
    continuous values rather than raising a duplicate-PK error. Does NOT commit — the
    caller's write_session owns the commit, so rows land in the same transaction as
    the rest of apply_full_eval.
    """
    if not rows:
        return
    stmt = pg_insert(GameBestMove).values(list(rows))
    stmt = stmt.on_conflict_do_update(
        index_elements=["game_id", "ply"],
        set_={
            "maia_prob": stmt.excluded.maia_prob,
            "best_cp": stmt.excluded.best_cp,
            "best_mate": stmt.excluded.best_mate,
            "second_cp": stmt.excluded.second_cp,
            "second_mate": stmt.excluded.second_mate,
        },
    )
    await session.execute(stmt)


# ---------------------------------------------------------------------------
# Tier-4b dedicated lease/submit (worker-side MultiPV-2)
# ---------------------------------------------------------------------------


def _eval_of_position_map(
    gp_rows: Sequence[tuple[int, int | None, int | None]],
) -> dict[int, tuple[int | None, int | None]]:
    """Invert `_post_move_eval`'s +1 forward post-move shift.

    `_post_move_eval` reads row `ply`'s STORED (eval_cp, eval_mate) as the eval of
    position `ply + 1` (the position AFTER the move played at `ply`). A tier-4b
    game has no fresh position-keyed engine pass to build `engine_result_map` from
    (unlike every other call site, which builds it from `_resolve_full_eval` over a
    FRESH search) — it only has this already-shifted stored data, so this function
    builds the position-keyed INVERSE: `eval_of_position[ply]` = the eval OF
    position `ply`, sourced from row `ply - 1`'s stored value.

    `eval_of_position[0]` is never populated (no row -1 exists) — callers MUST
    read via `.get(ply, (None, None))`, never index directly, so ply=0 resolves
    to "no eval available" rather than a KeyError.

    gp_rows: (ply, eval_cp, eval_mate) exactly as stored in game_positions
    (post-move shifted, unmodified — this function does the un-shifting).
    """
    return {ply + 1: (eval_cp, eval_mate) for ply, eval_cp, eval_mate in gp_rows}


async def _build_bestmove_lease_positions(game_id: int) -> list[BestMoveLeasePosition]:
    """Reconstruct one tier-4b game's candidate-ply FENs from
    already-stored full-pass data — no engine calls here (the worker runs the N
    targeted runner-up searches).

    A tier-4b game already has a complete MultiPV=1 full-ply pass
    (`full_pv_completed_at IS NOT NULL`, the `_claim_tier4_bestmove` predicate) but
    no best-move backfill row yet (`best_moves_completed_at IS NULL`). The
    candidate-ply set mirrors `_build_best_move_candidates`'s steps 1-2 loop SHAPE
    (`_contiguous_san_prefix` + `find_opening_ply_count`
    + the played==best test), reconstructed from `game_positions.best_move`
    (decision-keyed, un-shifted — row `ply`'s OWN best_move) instead of a fresh
    engine_result_map.

    Does NOT apply the inaccuracy MARGIN gate (`passes_inaccuracy_gate` needs a
    runner-up eval, which does not exist until the worker computes it at
    `/bestmove-submit` time) — only the availability half of that gate's None
    guard: a ply whose `eval_of_position` (the inverse-shift reconstruction)
    is entirely missing can never pass the margin gate regardless of what second
    the worker later computes, so it is excluded here too, before ever leasing a
    FEN for it (an efficiency filter, not a correctness requirement — the margin
    gate itself is re-applied authoritatively at submit time via
    `_build_best_move_candidates`, a stateless recompute).

    Returns [] (no candidates, no crash) for a missing game, an unparseable PGN,
    or a game with no stored positions.
    """
    async with async_session_maker() as session:
        game = await session.scalar(select(Game).where(Game.id == game_id))
        if game is None:
            return []
        pgn_text: str = game.pgn
        gp_result = await session.execute(
            select(
                GamePosition.ply,
                GamePosition.best_move,
                GamePosition.eval_cp,
                GamePosition.eval_mate,
            ).where(
                GamePosition.game_id == game_id,
                GamePosition.user_id == game.user_id,
            )
        )
        gp_rows = gp_result.all()
    # session closed — no CPU work needs a session open

    if not gp_rows:
        return []

    stored_best_move_by_ply: dict[int, str | None] = {r.ply: r.best_move for r in gp_rows}
    eval_of_position = _eval_of_position_map([(r.ply, r.eval_cp, r.eval_mate) for r in gp_rows])

    # _collect_full_ply_targets needs (ply, full_hash, eval_cp, eval_mate) rows —
    # full_hash is unused here (no dedup at play in this lane), passed as 0.
    gp_full_rows: list[tuple[int, int, int | None, int | None]] = [
        (r.ply, 0, r.eval_cp, r.eval_mate) for r in gp_rows
    ]
    targets = _collect_full_ply_targets(
        game_id=game_id,
        pgn_text=pgn_text,
        game_positions_rows=gp_full_rows,
        include_terminal=False,
        stored_best_move_by_ply=stored_best_move_by_ply,
    )
    if not targets:
        return []

    book_plies = find_opening_ply_count(_contiguous_san_prefix(targets))

    positions: list[BestMoveLeasePosition] = []
    for t in targets:
        if t.is_terminal or t.move_uci is None or t.ply < book_plies:
            continue
        stored_best = t.stored_best_move
        if stored_best is None or stored_best != t.move_uci:
            continue
        best_cp, best_mate = eval_of_position.get(t.ply, (None, None))
        if best_cp is None and best_mate is None:
            # None guard: no usable eval at this position (includes
            # ply=0, which has no row -1) — can never pass the margin gate later.
            continue
        positions.append(BestMoveLeasePosition(ply=t.ply, fen=t.board.fen()))
    return positions


async def _stamp_best_moves_completed_directly(game_id: int) -> None:
    """Stamp `best_moves_completed_at` directly, bypassing the
    full `apply_completion_decision` Path A/C machinery (tier-4b touches
    nothing else).

    Used at LEASE time for a zero-candidate or over-`MAX_SUBMIT_EVALS` pick so the
    `_claim_tier4_bestmove` ES lottery never re-draws the same un-fillable game
    forever (mirrors `/flaw-blob-lease`'s all-sentinel forward-progress write).
    Safe regardless of Maia availability (the maia_available guardrail concern):
    there are zero (or un-leasable) candidates either way, so Maia would never be
    invoked for this game regardless of whether it is loaded.

    Opens its own short session, commits, closes — a minimal one-column write,
    never batched with any other table's write (structural isolation).
    """
    async with async_session_maker() as session:
        await _mark_best_moves_completed(session, game_id)
        await session.commit()


async def _apply_bestmove_submit(
    game_id: int,
    body: BestMoveSubmitRequest,
    worker_id: str,
    last_ip: str | None,
) -> BestMoveSubmitResponse:
    """Apply a tier-4b submit: recompute candidates server-side, score with Maia,
    write ONLY `game_best_moves` rows + stamp `best_moves_completed_at`.

    Structurally isolated from `_apply_atomic_submit` / `apply_full_eval`:
    no shared write-session code, no `_classify_and_fill_oracle`, `game_flaws` is
    never read or written here.

    Flow:
    1. Read phase (short session, closed before CPU work): Game (pgn, user_id) +
       GamePosition rows (ply, best_move, eval_cp, eval_mate). 404 if the game
       is gone.
    2. Rebuild `targets` + the inverse-shift `engine_result_map` —
       the SAME `_eval_of_position_map` + `_collect_full_ply_targets` primitives
       `_build_bestmove_lease_positions` uses (lease and submit reconstruct
       from the identical source of truth, so they structurally agree).
    3. Tamper guard: a submitted ply that is no move of the game is
       422'd before any write. An in-range ply that is NOT a real candidate is
       intentionally NOT rejected here — `_build_best_move_candidates`
       independently recomputes the candidate-ply set from `targets` +
       `engine_result_map` (never from `second_best_map`'s keys), so a foreign
       ply's submitted second-best is simply never read at the map lookup.
    4. Delegates to `_build_best_move_candidates` (reused verbatim — the margin
       gate + pinned-ELO Maia scoring are NOT re-derived here) with the worker's
       submitted evals as `second_best_map`.
    5. Write phase: ONE session UPSERTs `game_best_moves` rows + stamps
       `best_moves_completed_at`, then commits. Nothing else.
    """
    async with async_session_maker() as read_session:
        game = await read_session.scalar(select(Game).where(Game.id == game_id))
        if game is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Game not found",
            )
        pgn_text: str = game.pgn
        # Needed for the best_cp source decision below.
        # Routed through the single derivation point so
        # BENCHMARK_HOMOGENIZE_EVAL_SOURCE can force this False everywhere.
        is_lichess_eval_game = derive_is_lichess_eval_game(game.lichess_evals_at)
        gp_result = await read_session.execute(
            select(
                GamePosition.ply,
                GamePosition.best_move,
                GamePosition.eval_cp,
                GamePosition.eval_mate,
            ).where(
                GamePosition.game_id == game_id,
                GamePosition.user_id == game.user_id,
            )
        )
        gp_rows = gp_result.all()
    # read_session closed — no sessions open during CPU work below

    stored_best_move_by_ply: dict[int, str | None] = {r.ply: r.best_move for r in gp_rows}
    eval_of_position = _eval_of_position_map([(r.ply, r.eval_cp, r.eval_mate) for r in gp_rows])

    gp_full_rows: list[tuple[int, int, int | None, int | None]] = [
        (r.ply, 0, r.eval_cp, r.eval_mate) for r in gp_rows
    ]
    targets = _collect_full_ply_targets(
        game_id=game_id,
        pgn_text=pgn_text,
        game_positions_rows=gp_full_rows,
        include_terminal=False,
        stored_best_move_by_ply=stored_best_move_by_ply,
    )
    move_plies = {t.ply for t in targets}

    # Position-keyed surrogate for a fresh engine pass: best_cp/mate
    # come from the inverse-shift reconstruction; best_uci is the row's OWN
    # (un-shifted) stored best_move; pv is unavailable (never used by the
    # candidate/gate logic below).
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]] = {
        t.ply: (
            *eval_of_position.get(t.ply, (None, None)),
            stored_best_move_by_ply.get(t.ply),
            None,
        )
        for t in targets
    }

    # best_cp source parity for LICHESS games. The base map above
    # takes best_cp/best_mate from eval_of_position = stored game_positions.eval_cp,
    # which for a lichess-eval game holds LICHESS %eval, not our Stockfish. Left
    # as-is, the query-time gem/great divergence guard (library_service.py) compares
    # that lichess best_cp against post_move_cp (also lichess) — it never fires and
    # over-badges gems. Engine games are unaffected (their stored eval IS our
    # Stockfish), so ONLY lichess games are rewritten here.
    #   - New workers submit their fresh best_cp/best_mate → use them.
    #   - Old workers (from before best_cp was added) omit them → re-search the affected candidate
    #     plies here. This is a transient, backward-compatible fallback that stops
    #     firing once every worker submits best_cp. NO session is open (read_session
    #     closed above), so the gather obeys the CLAUDE.md rule.
    if is_lichess_eval_game:
        targets_by_ply = {t.ply: t for t in targets}
        stale_targets: list[_FullPlyEvalTarget] = []
        for e in body.evals:
            if e.ply not in targets_by_ply:
                continue
            if e.best_cp is not None or e.best_mate is not None:
                engine_result_map[e.ply] = (
                    e.best_cp,
                    e.best_mate,
                    stored_best_move_by_ply.get(e.ply),
                    None,
                )
            else:
                stale_targets.append(targets_by_ply[e.ply])
        if stale_targets:
            fresh_results = await asyncio.gather(
                *(engine_service.evaluate_nodes_multipv2(t.board) for t in stale_targets)
            )
            for t, res in zip(stale_targets, fresh_results, strict=True):
                engine_result_map[t.ply] = (
                    res[0],
                    res[1],
                    stored_best_move_by_ply.get(t.ply),
                    None,
                )

    # Structural in-range tamper guard, before any write.
    for e in body.evals:
        if e.ply not in move_plies:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Unknown or foreign ply",
            )

    # The server never trusts WHICH plies the worker chose to send —
    # `_build_best_move_candidates` below independently recomputes candidacy from
    # `targets`/`engine_result_map`, so a foreign-but-in-range ply's submitted
    # second-best is simply never read.
    second_best_map: dict[int, tuple[int | None, int | None, str | None]] = {
        e.ply: (e.second_cp, e.second_mate, e.second_uci) for e in body.evals
    }

    best_move_rows = await _build_best_move_candidates(
        game_id, targets, engine_result_map, second_best_map, source="tier4b-backfill"
    )

    # BUG FIX: this wire endpoint bypasses
    # apply_completion_decision entirely (it has its own write session), so it
    # must apply the maia_available guardrail itself, as
    # _tier4b_minimal_drain_tick (app/services/eval_drain.py) does.
    # best_moves_completed_at must be stamped ONLY when a Maia session was
    # actually loaded — never inferred from best_move_rows being empty/non-empty,
    # since _build_best_move_candidates returns [] for BOTH "Maia ran, zero
    # candidates" and "Maia absent" (row count alone can't distinguish them). A
    # Maia-absent backend must never stamp, or the game is permanently excluded
    # from the tier-4b lottery (best_moves_completed_at IS NULL) with zero rows
    # and no resweep/backfill path.
    maia_available = maia_engine.is_maia_available()

    async with async_session_maker() as write_session:
        await _upsert_best_move_rows(write_session, best_move_rows)
        if maia_available:
            await _mark_best_moves_completed(write_session, game_id)
        await upsert_worker_heartbeat(
            write_session,
            worker_id=worker_id,
            last_ip=last_ip,
            sf_version=body.sf_version,
            worker_schema_version=None,  # bestmove-submit never sends this
            n_evals=len(body.evals),
        )
        await write_session.commit()

    return BestMoveSubmitResponse(game_id=game_id, rows_written=len(best_move_rows))


# ---------------------------------------------------------------------------
# apply_full_eval — the shared write_session body
# ---------------------------------------------------------------------------


async def _game_row_exists(session: AsyncSession, game_id: int) -> bool:
    """Plain existence check for `games.id`, no FOR UPDATE / FOR KEY SHARE.

    Deliberately non-locking — see `commit_unless_game_deleted`'s docstring
    for why a row lock is rejected here.
    """
    result = await session.execute(select(Game.id).where(Game.id == game_id))
    return result.scalar_one_or_none() is not None


_T = TypeVar("_T")


async def commit_unless_game_deleted(
    write_session: AsyncSession,
    game_id: int,
    write: Callable[[], Awaitable[_T]],
) -> _T | None:
    """Run `write()` and commit `write_session`, mapping a mid-write game
    deletion to `None` instead of letting the FK violation propagate
    (FLAWCHESS-A0).

    What broke: a game deleted by its owner — typically via
    `delete_all_games_for_user` or account deletion — between an eval lane's
    read phase and its write-session commit made the next FK-checked insert
    (`game_best_moves_game_id_fkey`) fail, and `/api/eval/remote/atomic-submit`
    (and the drain lane's full and tier-4b paths, which share this helper)
    500'd with an unhandled `IntegrityError`.

    Why no row lock: a `SELECT ... FOR KEY SHARE` on the `games` row was
    considered and rejected. `delete_all_games_for_user`
    (app/repositories/game_repository.py) deletes `game_positions` FIRST and
    `games` SECOND (children then parent). A write session holding a
    `games` row lock while later touching child rows the deleter already
    holds — while the deleter waits on the `games` row lock we hold — is a
    deadlock cycle that PostgreSQL resolves by aborting one side (possibly
    the user's own delete). It would also insert a lock acquisition ahead of
    `apply_full_eval`'s `pg_advisory_xact_lock` call, which must stay the
    FIRST lock taken on every path into that function. So this
    helper uses a non-locking existence pre-check plus a narrow in-transaction
    FK-violation catch instead — a pre-check alone cannot close the race (the
    deletion can land in the window between the pre-check and the commit),
    hence the catch is required, not optional.

    Why the catch is narrow: only a `write()` failure whose translated
    `IntegrityError` carries SQLSTATE 23503 (foreign_key_violation) AND a
    fresh post-rollback re-check confirms the `games` row is actually gone is
    treated as "game deleted, discard silently". Any other `IntegrityError`
    (wrong SQLSTATE, or 23503 against a row that still exists — a genuine
    data-integrity bug) is re-raised so it still reaches the caller's normal
    error handling / Sentry capture.

    `write` must never itself return `None` — `None` is this helper's
    "game was deleted" signal, so a callable that legitimately returns
    `None` on success cannot be distinguished from a discard. Callers own
    all logging; this helper never logs and never Sentry-captures — a
    discarded write is an expected outcome, not an error.

    Returns `write()`'s result on success, or `None` when the game was
    deleted (either found missing at the pre-check, or found missing after
    an in-transaction FK violation).
    """
    if not await _game_row_exists(write_session, game_id):
        return None

    try:
        result = await write()
        await write_session.commit()
    except IntegrityError as exc:
        await write_session.rollback()
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate == _PG_FOREIGN_KEY_VIOLATION_SQLSTATE and not await _game_row_exists(
            write_session, game_id
        ):
            return None
        raise

    return result


DUPLICATE_SUBMIT: Literal["duplicate"] = "duplicate"
"""Returned by `apply_full_eval` instead of its outcome tuple when it wrote nothing: the
game is already done and this result repeats finished work (`_repeats_finished_work`).

What broke: the late result of a duplicate analysis was written over the completed game.
Another worker's evals differ slightly, so a flaw could appear that the first analysis
did not show. If the duplicate's own search of that flaw's node-0 position had failed,
there was no pv for the line anywhere. `apply_completion_decision` then took Path B
(charge an attempt, leave pending), but the game was already stamped: it stayed complete
with the line NULL, and tier 4 turned it into a permanent `[]`. Discarding the duplicate
also stops it from mixing two analyses' evals and from moving full_evals_completed_at to
the time of the last duplicate.

The same holds for an explicit job when the game was completed AFTER the job was
created: a tier-3 worker drew the game while the job was pending or leased (the lottery
does not skip games with an active job) and finished first. The job asked for an
analysis and got one. Its own result is discarded and the job is completed, so it is
not swept back to pending and analysed again. A job created after the game was
completed is treated as a requested re-analysis and is applied.

Known limit (SEED-261204-d7q): "created after the game was completed" is also what a
stale Analyze click on an already analysed game looks like, and that result is applied
on top as before. Closing it needs a decision on what re-analysis means."""


_ACTIVE_EVAL_JOB_STATUSES: tuple[str, ...] = ("pending", "leased")


async def _repeats_finished_work(
    write_session: AsyncSession, game_id: int, job_id: int | None
) -> bool:
    """Re-read, inside the write transaction, whether this result is for a game whose
    analysis was already delivered. See DUPLICATE_SUBMIT.

    Call it after the per-game write lock is held: under READ COMMITTED these SELECTs
    then see what a writer that held the lock before has committed. A missing game row
    reads as "not finished"; the write that follows fails the way a deleted game does.

    - Game not done: never a duplicate.
    - No job id (tier-3 pick), game done: a duplicate.
    - Job id, game done: a duplicate unless the job is active and was created after the
      game was completed (a requested re-analysis). A job that is no longer active, or
      has no row, has nothing left to deliver.
    """
    game_row = (
        await write_session.execute(
            select(
                Game.lichess_evals_at, Game.full_evals_completed_at, Game.full_pv_completed_at
            ).where(Game.id == game_id)
        )
    ).one_or_none()
    if game_row is None:
        return False
    done_at = derived_pick_done_at(
        game_row.lichess_evals_at, game_row.full_evals_completed_at, game_row.full_pv_completed_at
    )
    if done_at is None:
        return False
    if job_id is None:
        return True
    job_row = (
        await write_session.execute(
            # game_id too: the job id is echoed by the worker and is not trusted to
            # belong to this game.
            select(EvalJob.status, EvalJob.created_at).where(
                EvalJob.id == job_id, EvalJob.game_id == game_id
            )
        )
    ).one_or_none()
    if job_row is None or job_row.status not in _ACTIVE_EVAL_JOB_STATUSES:
        return True
    return done_at >= job_row.created_at


async def _complete_job_delivered_by_other_work(
    write_session: AsyncSession, game_id: int, job_id: int
) -> None:
    """Complete an active job whose game another analysis finished after the job was
    created. Left active, it would be swept back to pending after the lease TTL, leased
    again, and the whole game analysed once more only to be discarded."""
    jobs_table = EvalJob.__table__
    await write_session.execute(
        update(jobs_table)  # ty: ignore[invalid-argument-type]
        .where(
            jobs_table.c.id == job_id,
            jobs_table.c.game_id == game_id,
            jobs_table.c.status.in_(_ACTIVE_EVAL_JOB_STATUSES),
        )
        .values(status="completed", completed_at=datetime.now(timezone.utc))
    )


async def apply_full_eval(
    write_session: AsyncSession,
    *,
    game_id: int,
    job_id: int | None,
    targets: Sequence[_FullPlyEvalTarget],
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    is_lichess_eval_game: bool,
    flaw_pv_blobs: dict[int, tuple[list[PvNode], list[PvNode]]] | None,
    current_attempts: int,
    source: Literal["full_eval_drain", "remote_eval_worker"],
    on_attempt_cap_reached: Callable[[int, int, int, str], None],
    preserve_existing_evals: bool = False,
    stored_eval_predates_engine: bool = False,
    blobs_pending: bool = False,
    update_opening_cache: bool = False,
    upsert_opening_cache_fn: (
        Callable[
            [
                AsyncSession,
                list[_FullPlyEvalTarget],
                dict[int, tuple[int | None, int | None, str | None, str | None]],
                int,
            ],
            Coroutine[Any, Any, None],
        ]
        | None
    ) = None,
    engine_targets_for_cache: Sequence[_FullPlyEvalTarget] | None = None,
    count_flaws_written: bool = False,
    record_heartbeat: bool = False,
    heartbeat_worker_id: str | None = None,
    heartbeat_last_ip: str | None = None,
    heartbeat_sf_version: str | None = None,
    heartbeat_worker_schema_version: int | None = None,
    heartbeat_n_evals: int = 0,
    heartbeat_is_resubmit: bool = False,
    heartbeat_n_plies_resent: int = 0,
    best_move_rows: Sequence[dict[str, Any]] | None = None,
    pv_hole_count: int = 0,
) -> tuple[int, bool, int] | Literal["duplicate"]:
    """Apply one game's full-ply evals -> authoritative classify (+ blobs) -> both
    completion markers, inside the CALLER's write_session (one commit).

    This is the shared write-session body for BOTH `_full_drain_tick` (eval_drain.py)
    and the router's `_apply_atomic_submit` (eval_remote.py): they call this ONE
    function for the shared write phase, instead of each inlining its own copy of
    "evals -> classify -> oracle -> completion -> heartbeat".

    Does NOT open or commit the session — the caller owns session lifecycle (mirrors
    apply_completion_decision's existing convention) so per-module test monkeypatches
    of `async_session_maker` route to the correct session (eval_drain.py's own
    async_session_maker for the drain tick, eval_remote.py's own async_session_maker
    for the router).

    Per-game write lock (FLAWCHESS-9F / FLAWCHESS-8G, 2026-08-23): on
    2026-08-23 08:02:04/05 three concurrent atomic-submits for the SAME game_id
    (2361356) landed at once and produced one PostgreSQL deadlock cycle across two
    Sentry issues. `_apply_full_eval_results` emits two separate
    `UPDATE game_positions ... FROM (VALUES ...)` statements —
    `_batch_update_best_move_rows` then `_batch_update_eval_rows` — whose ply sets
    partially overlap; row-lock acquisition order across two separate statements is
    planner-dependent, so one transaction can hold ply 9 and want ply 55 while
    another holds 55 and wants 9. The same window's `_classify_and_fill_oracle`
    per-ply flaw diff/upsert (delete/insert/update against `game_flaws`, see its own
    docstring) is a correctness hazard under the same same-game race, not merely a
    deadlock one — which is why the lock below wraps this whole function body
    rather than just the two UPDATEs.

    The lock is taken here, at the very top of `apply_full_eval`, and not in the
    router (`_apply_atomic_submit`), because BOTH live write lanes — the router and
    `_full_drain_tick` (eval_drain.py) — funnel through this one shared function; a
    router-only lock would leave the drain lane racing. It
    is `pg_advisory_xact_lock` (transaction-scoped), not `pg_advisory_lock`
    (session-scoped), because `apply_full_eval` never owns or commits the
    write_session — an xact-scoped lock releases automatically at the caller's
    COMMIT or ROLLBACK with no explicit unlock call and no leak path, which also
    keeps it safe under the fail-closed contract (an exception here
    propagates and aborts the caller's transaction, releasing the lock with it).
    The one behavioral consequence worth knowing: submits for the SAME game now
    serialize instead of racing, while different games are completely unaffected;
    no new deadlock cycle is introduced because the lock is always the FIRST
    statement on every path into this function, with the identical key derivation
    (`_game_write_lock_key`) every time.

    Sequencing: _apply_full_eval_results -> _classify_and_fill_oracle -> optional
    best-move row upsert -> optional flaws_written count -> optional opening-cache
    upsert -> apply_completion_decision -> optional worker-heartbeat upsert. All
    inside the same write_session; none of these calls are wrapped in try/except here
    (fail-closed contract — errors must propagate to abort the caller's transaction).

    update_opening_cache / upsert_opening_cache_fn: `_full_drain_tick`
    passes update_opening_cache=True with `_upsert_opening_cache` (eval_drain.py,
    NOT moved here — it stays full-lane-only) as upsert_opening_cache_fn, preserving
    its current behavior. `_apply_atomic_submit` leaves update_opening_cache=False
    (its current behavior — the opening cache is NOT populated from atomic-submit
    workers). This is a deliberate, explicit parameter (not silently unified).

    record_heartbeat / heartbeat_*: `_full_drain_tick` does not call
    upsert_worker_heartbeat today (leaves record_heartbeat=False); the router's
    atomic-submit wrapper passes record_heartbeat=True with its worker_id/last_ip/
    sf_version/worker_schema_version/n_evals (telemetry — a sibling call to
    apply_completion_decision, not folded into it).

    count_flaws_written: the atomic-submit wrapper needs flaws_written for its
    response payload (a cheap indexed COUNT); the drain tick has no such need and
    defaults this off to avoid adding an unnecessary query to its per-tick cost.

    pv_hole_count (Phase 271): flaw lines left NULL because their node-0 position had no
    pv in this submit; passed straight to `apply_completion_decision`, see there. Only
    `_apply_atomic_submit` passes a non-zero value.

    stored_eval_predates_engine (tier3-branch-b-one-ply-stamp fix): threaded to both
    `_apply_full_eval_results` and `_count_prior_holes` below. Only `_apply_atomic_submit` (the only caller
    that ever passes preserve_existing_evals=True) needs to pass a real value; the
    drain tick's default (False) is inert because it never sets preserve_existing_evals.

    Returns:
        (failed_ply_count, stamp_complete, flaws_written) — flaws_written is 0
        when count_flaws_written is False. Or DUPLICATE_SUBMIT when no game data was
        written because the game's analysis was already delivered.
    """
    # Serialize same-game writers for the
    # whole write session before any row work runs — see the docstring paragraph
    # above for the deadlock/correctness rationale.
    await write_session.execute(
        sa.text("SELECT pg_advisory_xact_lock(:lock_key)"),
        {"lock_key": _game_write_lock_key(game_id)},
    )

    # Bug fix (prod, 2026-12-04, health-check canary b, game 3445188): tier-3 picks are a
    # lottery without a lease row, so a second remote worker or the in-process drain can
    # analyse a game that another one completes first. Its late result was applied on top
    # of the finished game. See DUPLICATE_SUBMIT. Checked here, under the lock, so two
    # writers that overlap are caught too: the second one sees the first one's commit.
    if await _repeats_finished_work(write_session, game_id, job_id):
        if job_id is not None:
            await _complete_job_delivered_by_other_work(write_session, game_id, job_id)
        return DUPLICATE_SUBMIT

    failed_ply_count = await _apply_full_eval_results(
        write_session,
        targets,
        dedup_map,
        engine_result_map,
        is_lichess_eval_game,
        preserve_existing_evals=preserve_existing_evals,
        stored_eval_predates_engine=stored_eval_predates_engine,
    )

    await _classify_and_fill_oracle(
        write_session,
        game_id,
        engine_result_map,
        flaw_pv_blobs,
        blobs_pending=blobs_pending,
    )

    # Persist best-move candidate rows (built off-session by
    # _build_best_move_candidates) in THIS write_session so they commit atomically
    # with the eval + flaws. Both lanes funnel through here.
    if best_move_rows:
        await _upsert_best_move_rows(write_session, best_move_rows)

    # Independent Maia-availability signal for the
    # completion-marker guardrail below — NEVER inferred from best_move_rows
    # being empty (_build_best_move_candidates returns []
    # for both "Maia ran, zero candidates" and "Maia absent").
    maia_available = maia_engine.is_maia_available()

    flaws_written = 0
    if count_flaws_written:
        flaws_written = (
            await write_session.scalar(
                sa.select(sa.func.count()).select_from(GameFlaw).where(GameFlaw.game_id == game_id)
            )
        ) or 0

    if update_opening_cache:
        # update_opening_cache=True implies both upsert_opening_cache_fn and
        # engine_targets_for_cache must be supplied. Fail loudly on a future caller
        # mistake instead of silently no-op'ing the opening-cache write.
        assert upsert_opening_cache_fn is not None, (
            "update_opening_cache=True requires upsert_opening_cache_fn"
        )
        assert engine_targets_for_cache is not None, (
            "update_opening_cache=True requires engine_targets_for_cache"
        )
        # Fill the opening-eval cache with freshly-computed
        # misses. Runs inside the same write txn — cache write + eval write commit
        # atomically. Skipped for lichess-eval games (no engine_targets generated).
        #
        # game_id is threaded through as source_game_id —
        # the self-promotion guard needs to know which game this batch's
        # results came from, so a re-drained or resubmitted game never confirms
        # its own earlier write.
        await upsert_opening_cache_fn(
            write_session, list(engine_targets_for_cache), engine_result_map, game_id
        )

    # The no-progress carve-out is threaded ONLY for the atomic
    # lane (preserve_existing_evals=True). The drain lane's failed_ply_count is
    # NOT a comparable snapshot: under preserve_existing_evals=False the write
    # does not NULL out a row's surviving stored eval, so failed_ply_count
    # over-counts relative to the DB, and the drain never threads
    # stored_best_move, so on a lichess-eval game its prior count would be
    # EVERY non-terminal ply — post < prior would hold on every tick and the
    # loop would never charge an attempt (breaking the no-infinite-loop invariant). Passing None
    # keeps the drain's existing per-submit charge with zero blast radius.
    prior_failed_ply_count = (
        _count_prior_holes(
            targets,
            is_lichess_eval_game,
            stored_eval_predates_engine,
            dedup_map,
            engine_result_map,
        )
        if preserve_existing_evals
        else None
    )

    # Shared Path A/B'/B/C completion decision + guarded eval_jobs stamp.
    stamp_complete = await apply_completion_decision(
        write_session,
        game_id=game_id,
        job_id=job_id,
        failed_ply_count=failed_ply_count,
        current_attempts=current_attempts,
        source=source,
        on_attempt_cap_reached=on_attempt_cap_reached,
        maia_available=maia_available,
        prior_failed_ply_count=prior_failed_ply_count,
        pv_hole_count=pv_hole_count,
    )

    if record_heartbeat:
        # Passive telemetry only — no gate, submits only.
        #
        # n_holes/n_plies_leased give a per-worker hole
        # RATE, the only mechanism that can answer "is it one slow worker?" — the
        # holed population is tier-3 idle-lottery derived, so eval_jobs.leased_by is
        # NULL for all of it. Deliberately counted on EVERY attempt (Path A/B/C
        # alike), not just the Path-C cap path: per-attempt telemetry makes a slow
        # worker visible before it burns all MAX_EVAL_ATTEMPTS. Only the atomic lane
        # sets record_heartbeat=True, so the rate's denominator stays lane-pure.
        await upsert_worker_heartbeat(
            write_session,
            worker_id=heartbeat_worker_id or "",
            last_ip=heartbeat_last_ip,
            sf_version=heartbeat_sf_version,
            worker_schema_version=heartbeat_worker_schema_version,
            n_evals=heartbeat_n_evals,
            n_holes=failed_ply_count,
            n_plies_leased=heartbeat_n_evals,
            n_atomic_submits=1,
            n_atomic_resubmits=1 if heartbeat_is_resubmit else 0,
            n_plies_resent=heartbeat_n_plies_resent,
        )

    # _signal_flaw_completion is deliberately NOT called here: both pre-move call
    # sites invoke it only AFTER their own session-owning `async with` block commits
    # (never fire the completion signal for a partially-
    # committed game). Since this function does not own/commit the session, the
    # caller calls _signal_flaw_completion(user_id) itself, gated on stamp_complete,
    # after its own commit succeeds.
    return failed_ply_count, stamp_complete, flaws_written
