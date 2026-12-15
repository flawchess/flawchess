"""Endpoints for the remote eval worker protocol.

POST /eval/remote/entry-lease  — claim a batch of pending
                                 entry-ply (import-time) games. A backlog existence probe
                                 gates this endpoint; returns 204 when backlog < threshold.
POST /eval/remote/entry-submit — apply depth-15 entry-ply evals
                                 via _apply_entry_eval_results (which stores position P's
                                 eval on row P-1, Phase 281).
POST /eval/remote/atomic-lease — versioned lease for the
                                 eval+blob worker pipeline. Claims via claim_eval_job
                                 (tier-1 > tier-3), returns the FEN-per-ply shape
                                 (_build_lease_positions).
POST /eval/remote/atomic-submit — paired with
                                 /atomic-lease. Applies full-ply evals + the worker's own
                                 MultiPV-2 continuation blobs together, in ONE write_session:
                                 evals -> server-authoritative classify_game_flaws (with the
                                 worker's blobs as gate input only, never trusted for flaw
                                 membership) -> blob write -> bounded-retry stamping
                                 (the Path A/B/C bounded-retry invariant)
                                 -> one commit. No ungated window is ever observable for a
                                 game processed here (see _apply_atomic_submit).
POST /eval/remote/flaw-blob-lease + /flaw-blob-submit — isolated tier-4 flaw-blob backfill pair.
POST /eval/remote/bestmove-lease — dedicated, isolated tier-4b
                                 best-move backfill lease. Server-recomputes the candidate-ply
                                 set (out-of-book, played == stored best_move) from already-
                                 stored full-pass data — no engine calls; the worker runs the
                                 N targeted MultiPV=2 runner-up searches.
POST /eval/remote/bestmove-submit — paired with
                                 /bestmove-lease. Writes ONLY game_best_moves rows + stamps
                                 best_moves_completed_at (see _apply_bestmove_submit) —
                                 structurally isolated from apply_full_eval / the flaw write
                                 path.

All endpoints require the X-Operator-Token header (operator auth gate).
403 when the token is not configured on the server (fail-closed); 401 when it does
not match. Token comparison is constant-time (hmac.compare_digest — no timing oracle).

Expected / non-exception status codes (do NOT Sentry-capture):
  403 — token not configured
  401 — wrong token
  204 — empty queue (atomic-lease) or shallow backlog (entry-lease) or over-cap
        fat game (atomic-lease) — lichess-eval games are no longer deferred here
  422 — SF version mismatch (entry-submit / atomic-submit) or foreign/out-of-range
        blob token (flaw-blob-submit / atomic-submit)
  404 — game not found (atomic-submit)

The server owns ALL storage convention: workers are dumb FEN→eval functions.
The atomic-submit endpoint calls _apply_full_eval_results with the worker's ply-keyed
evals; the +1 post-move shift is applied there, not by the worker.
The entry-submit endpoint calls _apply_entry_eval_results, which stores the eval of entry
position P on row P-1 (the same post-move convention, Phase 281); do NOT use
_apply_full_eval_results (its targets and terminal donor are full-game, not entry plies).
"""

import functools
import hmac
import io
import logging
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Annotated, Literal

import chess
import chess.pgn
import sentry_sdk
import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy import select, update
from app.core.config import settings
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models.eval_jobs import TIER_BESTMOVE_BACKFILL, TIER_BLOB_BACKFILL
from app.models.game import Game
from app.models.game_position import DEDUP_MAX_PLY, GamePosition
from app.schemas.eval_remote import (
    MAX_SUBMIT_EVALS,
    AtomicLeaseResponse,
    AtomicSubmitRequest,
    AtomicSubmitResponse,
    BestMoveLeaseResponse,
    BestMoveSubmitRequest,
    BestMoveSubmitResponse,
    EntryLeasePosition,
    EntryLeaseResponse,
    EntrySubmitRequest,
    EntrySubmitResponse,
    FlawBlobLeaseResponse,
    FlawBlobSubmitRequest,
    FlawBlobSubmitResponse,
    LeasePosition,
)
from app.services.forcing_line_gate import PvNode
from app.services.eval_apply import (
    _FullPlyEvalTarget,
    _apply_bestmove_submit,
    _assemble_flaw_blobs_from_submit,
    _build_best_move_candidates,
    _build_bestmove_lease_positions,
    _build_flaw_blob_lease_positions,
    _collect_full_ply_targets,
    _derive_atomic_sentinel_lines,
    _engine_row_statuses,
    _fetch_dedup_evals,
    _parse_token,
    _signal_flaw_completion,
    _stamp_best_moves_completed_directly,
    apply_flaw_blob_results,
    apply_full_eval,
    commit_unless_game_deleted,
    stamp_flaw_blob_sentinels,
)

# Entry-lane collection/write/classify primitives.
from app.services.eval_entry import (
    _EntryPlyEvalTarget,
    _apply_entry_eval_results,
    _claim_entry_eval_games,
    _classify_and_insert_flaws,
    _collect_eval_targets_from_db,
    _mark_evals_completed,
)

# ENTRY_LEASE_* constants and _load_pgns_for_games stay in eval_drain.py: the
# latter opens its own internal session and is deliberately kept alongside its
# only other caller (run_eval_drain) rather than moved to eval_entry.py — see
# eval_drain.py's own comment above _pick_pending_game_ids for the rationale
# (a deliberate residual private import).
from app.services.eval_drain import (
    ENTRY_LEASE_BACKLOG_THRESHOLD,
    ENTRY_LEASE_BATCH_SIZE,
    ENTRY_LEASE_TTL_SECONDS,
    _load_pgns_for_games,
    _upsert_opening_cache,
)
from app.repositories.worker_heartbeat_repository import upsert_worker_heartbeat
from app.services import blob_claim_lease
from app.services.eval_queue_service import (
    _claim_tier4_bestmove,
    _lease_tier4_blob,
    claim_eval_job,
    derived_pick_is_done,
    release_job,
)
from app.services.eval_utils import (
    derive_is_lichess_eval_game,
    derive_raw_lichess_eval_game,
    selection_gate_clause,
)
from app.services.maia_flaw_scoring import score_game_flaws_after_apply

logger = logging.getLogger(__name__)

# Worker identity for the remote eval worker — distinct from WORKER_ID_SERVER_POOL
# ("server-pool") so the eval_jobs.leased_by column is traceable per worker type.
_WORKER_ID_REMOTE: str = "remote-worker"

# Minimum worker_schema_version accepted on the 1M-node lease lanes. Version 3 marks
# workers whose engine wrapper keeps the last EXACT Stockfish info line of a node-limited
# search (SEED-261112-s4v); older builds stored 1-2 ply pvs in about 27% of positions
# because the final aspiration-window bound line overwrote the last complete iteration.
# The gate covers the three 1M-node lanes: /atomic-lease (both scope=explicit and
# scope=idle), /flaw-blob-lease and /bestmove-lease. A worker below the minimum (or one
# that omits the query param entirely, the un-updated-binary default of 1) gets 204
# no-work rather than a hard error, so it idles harmlessly until the fleet is upgraded.
# /entry-lease stays ungated: its depth-15 searches stop on a completed iteration, so old
# builds keep doing useful work there. No submit endpoint gates on the version either: an
# old worker rejected at submit would burn a full game per cycle and crash-loop.
WORKER_SCHEMA_VERSION_MIN: int = 3

router = APIRouter(prefix="/eval/remote", tags=["eval-remote"])


# ---------------------------------------------------------------------------
# Auth dependency
# ---------------------------------------------------------------------------


async def require_operator_token(
    x_operator_token: Annotated[str | None, Header(alias="X-Operator-Token")] = None,
) -> None:
    """Validate the operator token.

    Fail-closed: if no token is configured on the server, return 403 so the
    endpoint is unreachable even without an attacker knowing the token.
    Missing header also returns 403 (the server is not configured — do not
    leak whether the issue is missing configuration or missing client token).
    Uses hmac.compare_digest for constant-time comparison (no timing oracle).
    Token is never logged.
    """
    configured = settings.EVAL_OPERATOR_TOKEN
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator token not configured on server",
        )
    # Missing header OR wrong token → 401. We check for None after the
    # fail-closed config gate so a missing header with no server config
    # returns 403 (server not configured), not 401 (access denied).
    # Compare UTF-8 bytes, not str: hmac.compare_digest raises TypeError on
    # non-ASCII str operands, so a header with any non-ASCII byte would surface
    # as an uncaught 500 (and Sentry-spam) instead of the intended 401. Bytes
    # keep the comparison constant-time over the byte length with no ASCII limit.
    supplied = (x_operator_token or "").encode("utf-8")
    if x_operator_token is None or not hmac.compare_digest(configured.encode("utf-8"), supplied):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid operator token",
        )


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


async def _fetch_cached_opening_hashes(
    session: AsyncSession,
    gp_rows: list[tuple[int, int, int | None, int | None]],
) -> frozenset[int]:
    """The game's opening full_hashes (ply <= DEDUP_MAX_PLY) that
    are server-fillable — present (confirmed) in opening_position_eval WITH a USABLE
    cached pv (`cached_pv_usable`: at least CACHED_PV_MIN_PLIES plies).

    Reuses the same position-keyed cache lookup the local drain and submit dedup use
    (`_fetch_dedup_evals`) so the lease's cache-aware omission and the submit's dedup fill
    agree on exactly which openings are server-fillable. `_fetch_dedup_evals` already
    normalizes an unusable pv (NULL or shorter than CACHED_PV_MIN_PLIES) to None, so
    gating on pv IS NOT NULL here IS gating on `cached_pv_usable`: a row without a
    usable pv can fill the eval at submit but NOT the pv, so the worker must still
    evaluate that opening fresh — omitting it here would leave a flaw at that ply
    permanently []-sentineled (no PV to walk). The worker's fresh pv then heals the cache
    row (`_partition_cache_writes`), so omission coverage ramps back up naturally.
    Returns an empty set for a game with no opening rows.
    """
    opening_hashes = [fh for (ply, fh, _cp, _mate) in gp_rows if ply <= DEDUP_MAX_PLY]
    if not opening_hashes:
        return frozenset()
    cached = await _fetch_dedup_evals(session, opening_hashes)
    return frozenset(fh for fh, (_cp, _mate, _bm, pv) in cached.items() if pv is not None)


def _lease_position_redundant(
    target: _FullPlyEvalTarget,
    cached_hashes: frozenset[int],
) -> bool:
    """True when the worker need not evaluate this lease position.

    The ONLY omission reason is the opening cache: an opening position
    (ply <= DEDUP_MAX_PLY) whose full_hash is already in `opening_position_eval` with a
    usable cached pv (`cached_pv_usable`, see `_fetch_cached_opening_hashes`). The submit
    dedup_map fills its eval, best move and pv server-side. (Never applies to the terminal
    donor: its full_hash is 0 and is never cached.)

    Bug fix (SEED-261202-k8r, Phase 271): this function also used to omit position Q when
    row Q-1 already carried an eval ("incremental lease"). A stored eval does not prove
    that position Q was searched:
    - the import-time entry pass wrote the eval of position P into row P (before Phase 281;
      it writes row P-1 now), so the first lease skipped position P+1 after every
      middlegame and endgame-span entry.
      It was never searched, its best move stayed NULL and the flaw on the entry move was
      booked on the next move;
    - on a re-lease, the positions resolved in an earlier round were left out, so the
      final round had no pv for them and a flaw first classified in that round got a
      permanent `[]` line.
    Every non-cached position is therefore leased in every round. The paired submit-side
    rule is `_classify_engine_row` (eval_apply.py): a position absent from a submit has
    failed in that round, it was never "omitted on purpose".

    The terminal eval-donor is NEVER redundant: it supplies the last played move's
    after-eval and must survive the filter.
    """
    if target.is_terminal:
        return False
    return target.ply <= DEDUP_MAX_PLY and target.full_hash in cached_hashes


def _merge_dedup_pv_into_engine_map(
    targets: Sequence[_FullPlyEvalTarget],
    dedup_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]],
) -> None:
    """Merge a cached opening position's eval + usable pv into engine_result_map.

    The cache-aware lease omits opening positions already in opening_position_eval, so
    the worker never sends an eval/pv for them — the submit dedup_map fills the eval, but
    engine_result_map (and thus _classify_and_fill_oracle's pv write / sentinel derivation)
    never saw the cached pv. This is the crux fix: for each non-terminal target in the
    opening region whose full_hash is in dedup_map AND whose ply the worker did NOT
    evaluate fresh, insert the cached 4-tuple (cp, mate, best_move, pv) into
    engine_result_map. The pv element is already None for an unusable cached pv
    (`cached_pv_usable`, normalized in `_fetch_dedup_evals`), so a short cached line is
    never transplanted while its eval/best_move still merge (the sentinel derivation
    rebuilds evals from engine_result_map, so the tuple must not be skipped). Never overrides a ply the worker resolved itself. Mutates
    engine_result_map in place; a no-op tuple for a dedup miss is never inserted.

    MUST run before `_classify_and_fill_oracle` (so classify writes the merged pv) and,
    on the atomic path, before `_derive_atomic_sentinel_lines` (so it walks the real pv
    instead of []-sentineling the flaw).
    """
    for target in targets:
        if target.is_terminal or target.ply > DEDUP_MAX_PLY:
            continue
        if target.ply in engine_result_map:
            continue
        cached = dedup_map.get(target.full_hash)
        if cached is not None:
            engine_result_map[target.ply] = cached


def _build_lease_positions(
    game_id: int,
    pgn_text: str,
    gp_rows: list[tuple[int, int, int | None, int | None]],
    cached_hashes: frozenset[int] = frozenset(),
    is_lichess_eval_game: bool = False,
    stored_eval_predates_engine: bool = False,
) -> list[LeasePosition] | None:
    """Collect per-ply FEN positions from a game's PGN for the lease response.

    Replays the PGN once to build a ply->board.fen() map, then merges with the
    target list from _collect_full_ply_targets (include_terminal=True for every game,
    mirroring the submit side: an engine game needs the terminal as the last move's
    after-eval donor, and every game needs its pv as the refutation line of a last-move
    flaw; Phase 274, SEED-261205-t3l).

    Cache-aware lease: for ENGINE games, cached openings (in `opening_position_eval` with a
    usable pv) are omitted so a weak/slow worker never re-grinds them (the exact repeated
    opening timeout that permanently stamped user 218's games). Every other position is
    leased in every round, see `_lease_position_redundant` for why the former "row already
    has an eval" omission was removed (SEED-261202-k8r). The terminal donor is always kept,
    and if the filter empties the lease (a board-over game whose every position is cached)
    we fall back to the full list so a claimed game is never starved of the submit that
    triggers the server-side dedup fill.

    The cache filter is skipped for lichess-eval games (every position is always leased):
    they never draw from the opening cache (dedup_map is empty for them at submit), so an
    omitted opening would have nothing to fill it. `stored_eval_predates_engine`
    (derive_raw_lichess_eval_game, deliberately homogenization-INVARIANT) keeps the same
    full lease for a homogenized lichess-eval game, whose `is_lichess_eval_game` reads
    False under BENCHMARK_HOMOGENIZE_EVAL_SOURCE (unchanged behaviour, kept as it was).

    Returns None on PGN parse failure (caller should return 204 — treat as no game).
    Returns a list of LeasePosition (may include an is_terminal=True entry).

    Each non-terminal LeasePosition carries `move_uci` — the
    played move's UCI at that ply, sourced directly from `_FullPlyEvalTarget.move_uci`
    (already captured during `_collect_full_ply_targets`'s own PGN walk —
    no re-parse). None for the terminal donor (no move is played from it).
    """
    targets = _collect_full_ply_targets(
        game_id=game_id,
        pgn_text=pgn_text,
        game_positions_rows=gp_rows,
        # Bug fix (Phase 274, SEED-261205-t3l): lichess-eval games used to lease no
        # terminal, so a flaw on their last move never got a refutation line (permanent
        # `[]`). The terminal is leased for its pv; the submit writes its eval only when
        # lichess gave the last move none (eval_apply._lichess_gap_eval).
        include_terminal=True,
    )
    if not targets:
        return None

    # Replay PGN to build ply -> FEN map (board.fen() = full FEN with turn/castling/ep).
    # Pre-push board at ply N is the position BEFORE the move at ply N — the correct
    # eval target position. The terminal position is the board AFTER the last push.
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except Exception as exc:
        # Stored PGN, already parsed at import: a raise is a bug, and None
        # silently skips the lease for this game on every remote pickup.
        sentry_sdk.set_tag("source", "remote_eval_worker")
        sentry_sdk.set_context("remote_eval", {"game_id": game_id, "stage": "pgn_parse"})
        sentry_sdk.capture_exception(exc)
        return None
    if game is None:
        return None

    fen_by_ply: dict[int, str] = {}
    board = game.board()
    for ply, node in enumerate(game.mainline()):
        fen_by_ply[ply] = board.fen()  # pre-push board = position at ply
        board.push(node.move)
    # Terminal position: the board after the last push.
    terminal_ply = len(fen_by_ply)
    fen_by_ply[terminal_ply] = board.fen()

    all_positions: list[LeasePosition] = []
    filtered_positions: list[LeasePosition] = []
    for t in targets:
        fen = fen_by_ply.get(t.ply)
        if fen is None:
            continue
        pos = LeasePosition(ply=t.ply, fen=fen, is_terminal=t.is_terminal, move_uci=t.move_uci)
        all_positions.append(pos)
        # The redundancy check never applies to lichess-eval games (see docstring) — every
        # position is always leased for them. OR in stored_eval_predates_engine (the
        # homogenization-invariant signal) so a homogenized lichess-eval game keeps this
        # bypass even though is_lichess_eval_game reads False for it.
        if (
            is_lichess_eval_game
            or stored_eval_predates_engine
            or not _lease_position_redundant(t, cached_hashes)
        ):
            filtered_positions.append(pos)

    # Safety net: never return an empty lease for a claimed game — the submit
    # (which triggers the server-side dedup fill + the Path A/B/C completion decision)
    # only runs if the worker has something to evaluate. Fall back to the full list.
    positions = filtered_positions if filtered_positions else all_positions
    return positions if positions else None


# ---------------------------------------------------------------------------
# Worker-id advisory dependency
# ---------------------------------------------------------------------------


async def worker_id_label(
    x_worker_id: Annotated[str | None, Header(alias="X-Worker-Id")] = None,
) -> str:
    """Extract the advisory worker identity from X-Worker-Id header.

    Used for both eval_jobs.leased_by (full-ply) and games.entry_eval_leased_by.
    Advisory ONLY — never used for authz or ownership.
    Absent header (old workers) → fall back to _WORKER_ID_REMOTE ("remote-worker").
    """
    label = x_worker_id or _WORKER_ID_REMOTE
    # games.entry_eval_leased_by is VARCHAR(16). An X-Worker-Id
    # header longer than 16 chars would overflow the column on entry-lease, raising a
    # PostgreSQL StringDataRightTruncation → unhandled 500 (the worker's own < 10-char
    # validation is not authoritative server-side). Truncate here so a long header can
    # never surface as a 500. The full-ply path's eval_jobs.leased_by is VARCHAR(100),
    # so truncating to 16 is safe for both write sites.
    return label[:16]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/atomic-lease", response_model=None)
async def atomic_lease_eval_game(
    _auth: Annotated[None, Depends(require_operator_token)],
    worker_id: Annotated[str, Depends(worker_id_label)],
    scope: Annotated[Literal["explicit", "idle"] | None, Query()] = None,
    # Default 1 covers an un-updated worker binary that omits the param entirely — it must
    # 204 exactly like an explicit worker_schema_version=1 would.
    worker_schema_version: Annotated[int, Query()] = 1,
) -> Response | AtomicLeaseResponse:
    """Claim the next eval game for the atomic (versioned) eval+blob worker pipeline.

    The only lease endpoint for the eval+blob worker pipeline. Selects games via
    claim_eval_job (tier-1 > tier-3, SKIP LOCKED, stale-lease sweep) and returns the
    FEN-per-ply lease shape _build_lease_positions produces (a narrow hint: no PGN,
    no Game metadata in the payload).

    The upgraded worker classifies the leased positions locally purely as a HINT
    (which plies look like flaws), builds its own MultiPV-2 continuation blobs for
    those plies, and submits full-ply evals + blob nodes together via the paired
    /atomic-submit endpoint. The server re-runs classify_game_flaws
    authoritatively there — it never trusts the worker's local hint-classify.

    Returns 204 when no eligible game is in the queue, or when the game's lease
    payload would exceed MAX_SUBMIT_EVALS positions (over-cap sentinel — reuses
    the "never construct an oversized response, 204 instead of
    500" pattern). A real chess game essentially never reaches MAX_SUBMIT_EVALS
    (1024) plies, so this is defense-in-depth, not an expected path; the claimed
    job (if any) is released back to 'pending' rather than stuck 'leased' for the
    full TTL.

    lichess-eval games lease and submit like any other game, with `is_lichess_eval_game`
    threaded through so `_apply_atomic_submit` preserves their stored %evals and writes
    best_move only (see `_build_lease_positions`'s docstring for why the redundancy filter
    is bypassed for them).

    Gated on `worker_schema_version` for BOTH scope="explicit" and scope="idle" — a v1
    worker (or one that omits the param) gets 204 no-work on the WHOLE atomic lane before
    any claim is attempted, not just the tier-4b fall-through. This forces a clean fleet
    upgrade instead of allowing indefinite mixed-version server-side fallback load on the
    fresh lanes.
    """
    # Version gate FIRST, before any claim (applies to both scopes uniformly).
    if worker_schema_version < WORKER_SCHEMA_VERSION_MIN:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # claim_eval_job owns its sessions — no caller session context needed.
    claim = await claim_eval_job(worker_id=worker_id, scope=scope)

    if claim is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # Bug fix guard (SEED-261112-s4v, D-15, D-03, D-05): a scope-omitted claim falls through to
    # tier-4 / tier-4b. That bundled fall-through exists only for the in-process drain's
    # blob-only and candidate-only ticks. Serving it here would full-ply re-lease an already
    # analyzed (possibly line-repaired) game and fully re-evaluate it through /atomic-submit,
    # rewriting eval_cp and the flaw set. Both tiers are table-less lottery picks (no eval_jobs
    # row), so there is nothing to release. No shipped worker omits scope; this closes the
    # path for any client of any version.
    if claim.tier in (TIER_BLOB_BACKFILL, TIER_BESTMOVE_BACKFILL):
        # The bundled tier-4 pick leased the game to this worker; free it at once so
        # the blob lane can draw it (SEED-261119-c7l). A no-op for tier-4b.
        blob_claim_lease.release_lease(claim.game_id, worker_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    game_id = claim.game_id
    user_id = claim.user_id
    is_lichess_eval_game = claim.is_lichess_eval_game

    # Load PGN + game_positions in a second short read session.
    async with async_session_maker() as read_session:
        game_result = await read_session.execute(
            sa.select(Game.pgn, Game.user_id, Game.lichess_evals_at).where(Game.id == game_id)
        )
        row = game_result.one_or_none()
        if row is None:
            return Response(status_code=status.HTTP_204_NO_CONTENT)

        pgn_text: str = row.pgn
        # The homogenization-invariant signal for _build_lease_positions's
        # redundancy-filter bypass — see derive_raw_lichess_eval_game's docstring
        # for why is_lichess_eval_game alone is not enough here.
        stored_eval_predates_engine = derive_raw_lichess_eval_game(row.lichess_evals_at)

        gp_result = await read_session.execute(
            select(
                GamePosition.ply,
                GamePosition.full_hash,
                GamePosition.eval_cp,
                GamePosition.eval_mate,
            ).where(
                GamePosition.game_id == game_id,
                GamePosition.user_id == row.user_id,
            )
        )
        gp_rows: list[tuple[int, int, int | None, int | None]] = [
            (r.ply, r.full_hash, r.eval_cp, r.eval_mate) for r in gp_result.all()
        ]
        # Opening full_hashes already in opening_position_eval — the
        # cache-aware lease omits these so a weak worker never re-grinds them.
        cached_hashes = await _fetch_cached_opening_hashes(read_session, gp_rows)
    # read_session closed

    positions = _build_lease_positions(
        game_id,
        pgn_text,
        gp_rows,
        cached_hashes,
        is_lichess_eval_game=is_lichess_eval_game,
        stored_eval_predates_engine=stored_eval_predates_engine,
    )
    if positions is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # Over-cap sentinel pattern: never construct an oversized
    # lease response. Release the job (if any) so it does not stay stuck
    # 'leased' for the full TTL instead of going back to 'pending' immediately.
    if len(positions) > MAX_SUBMIT_EVALS:
        if claim.job_id is not None:
            await release_job(claim.job_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return AtomicLeaseResponse(
        game_id=game_id,
        user_id=user_id,
        is_lichess_eval_game=is_lichess_eval_game,
        positions=positions,
        leased_at=datetime.now(timezone.utc),
        job_id=claim.job_id,
    )


def _entry_lease_backlog_probe_sql() -> str:
    """Return the backlog existence probe SELECT, gated when the flag is on.

    Extracted from entry_lease_eval_games so tests/test_eval_worker_endpoints.py can
    byte-identity-pin it directly and so BENCHMARK_SELECTION_GATE_ENABLED can narrow the
    probe to only-selected games -- otherwise a benchmark backend's /entry-lease would keep
    inviting remote workers onto the wider (unselected) backlog forever. Gate-off output is
    byte-identical to the original inline literal.

    Lock-step: this predicate MUST stay identical to _entry_claim_sql's
    (app/services/eval_entry.py) candidate predicate, so a probe that passes
    still implies a claimable row exists. If you change one, change both.

    Note for the reader: on the benchmark instance (gate on) this probe is
    expected to return 204 forever once no currently-selected game has a NULL
    evals_completed_at -- that is the intended terminal state (the tranche's
    deliverable comes from full evals/PV/blobs/best-moves, none of which the
    entry-ply lane produces), not a regression. See docs/benchmark-lane-runbook.md
    §8 for the corresponding troubleshooting entry.
    """
    gate = selection_gate_clause("games")
    return f"""
                SELECT 1 FROM games
                WHERE evals_completed_at IS NULL
                  AND (entry_eval_lease_expiry IS NULL OR entry_eval_lease_expiry < now()){(" " + gate) if gate else ""}
                ORDER BY id DESC
                LIMIT 1 OFFSET :offset
            """


@router.post("/entry-lease", response_model=None)
async def entry_lease_eval_games(
    _auth: Annotated[None, Depends(require_operator_token)],
    worker_id: Annotated[str, Depends(worker_id_label)],
) -> Response | EntryLeaseResponse:
    """Claim a batch of pending entry-ply (import-time) games and return their FENs.

    The backlog existence probe runs FIRST (remote-lease-only; the server pool
    always drains regardless of backlog depth). If backlog < ENTRY_LEASE_BACKLOG_THRESHOLD
    → 204 (worker falls to scope=idle). OFFSET = THRESHOLD-1 (0-indexed).

    The server derives {game_id, ply, fen}[] via _collect_eval_targets_from_db +
    target.board.fen() so the worker stays a dumb depth-15 FEN→eval node.

    Claim commits before returning — the lease is durable before the worker begins
    evaluation. Entry-submit stamps evals_completed_at (permanent lease release).
    """
    # ── Backlog existence probe FIRST ────────────────────────────────────────
    # OFFSET = THRESHOLD - 1 (the 300th row is at offset 299, 0-indexed).
    # Bind as :param — never f-string (project Security rule).
    async with async_session_maker() as probe_session:
        # The probe predicate MUST match _claim_entry_eval_games'
        # claim predicate (NULL or expired lease). Counting leased rows here would let
        # the probe pass while the claim returns [] (all available rows leased by other
        # workers), wasting a claim transaction per cycle near the tail. Keeping the two
        # predicates in lock-step prevents that drift. Both predicates also carry the
        # benchmark selection gate, applied identically in _entry_lease_backlog_probe_sql /
        # _entry_claim_sql.
        probe = await probe_session.execute(
            sa.text(_entry_lease_backlog_probe_sql()),
            {"offset": ENTRY_LEASE_BACKLOG_THRESHOLD - 1},
        )
        backlog_deep_enough = probe.scalar_one_or_none() is not None
    # probe_session closed

    if not backlog_deep_enough:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ── Claim a batch of pending games ────────────────────────────────────────
    async with async_session_maker() as claim_session:
        game_ids = await _claim_entry_eval_games(
            claim_session, worker_id, ENTRY_LEASE_BATCH_SIZE, ENTRY_LEASE_TTL_SECONDS
        )
        await claim_session.commit()
    # claim_session committed — lease is durable before FEN derivation

    if not game_ids:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ── Derive {game_id, ply, fen}[] server-side ─────────────────────────────
    # Worker never parses PGN; server ships FENs from the canonical derivation path.
    game_pgn_rows = await _load_pgns_for_games(game_ids)
    pgn_map = {gid: pgn for gid, pgn in game_pgn_rows}

    async with async_session_maker() as read_session:
        eval_targets = await _collect_eval_targets_from_db(read_session, game_ids, pgn_map)
    # read_session closed

    positions: list[EntryLeasePosition] = [
        EntryLeasePosition(
            game_id=t.game_id,
            ply=t.ply,
            fen=t.board.fen(),  # pre-push board snapshot at the target ply
        )
        for t in eval_targets
    ]

    return EntryLeaseResponse(
        positions=positions,
        leased_at=datetime.now(timezone.utc),
    )


@router.post("/entry-submit", response_model=EntrySubmitResponse)
async def entry_submit_eval(
    body: EntrySubmitRequest,
    request: Request,
    _auth: Annotated[None, Depends(require_operator_token)],
    worker_id: Annotated[str, Depends(worker_id_label)],
) -> EntrySubmitResponse:
    """Apply depth-15 entry-ply evals via _apply_entry_eval_results.

    Workers submit by position ply (the eval of the FEN the lease shipped for ply P); the
    server stores it on row P-1, the post-move convention (Phase 281, D-02), so no worker
    release was needed for the shift. Do NOT route through _apply_full_eval_results: its
    targets and terminal donor are full-game, not entry plies.

    The server re-derives _EntryPlyEvalTarget objects from each game_id so ply/endgame_class
    stay server-controlled. The worker payload can only set eval_cp/eval_mate
    for the plies the server originally chose. Idempotent (ON CONFLICT DO NOTHING for
    flaws, re-stamp is harmless).
    """
    # SF-version gate FIRST, same as the other submit endpoints — check before DB access.
    if settings.EXPECTED_SF_VERSION and body.sf_version != settings.EXPECTED_SF_VERSION:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Stockfish version mismatch",
        )

    # Group submitted evals by game_id for per-game re-derivation.
    evals_by_game: dict[int, dict[int, tuple[int | None, int | None]]] = {}
    for e in body.evals:
        evals_by_game.setdefault(e.game_id, {})[e.ply] = (e.eval_cp, e.eval_mate)

    # Stamp the FULL set of games leased to THIS worker that are
    # still pending — NOT just the games that came back with evals. A leased game can
    # yield zero eval targets at drain time (e.g. an unreachable target ply silently
    # dropped by _snapshot_boards), so it never appears in body.evals. If we only
    # stamped submitted games, those zero-target games would stay pending, get
    # re-leased every TTL cycle, and livelock forever. The in-process server pool
    # avoids this by stamping every claimed game regardless of target count; this
    # mirrors that invariant. Lease ownership (entry_eval_leased_by ==
    # worker_id) is the same advisory worker identity the worker sent on /entry-lease.
    async with async_session_maker() as guard_session:
        leased_game_ids: list[int] = list(
            (
                await guard_session.execute(
                    select(Game.id).where(
                        Game.entry_eval_leased_by == worker_id,
                        Game.evals_completed_at.is_(None),
                        # Exclude a leased-but-expired game.
                        # Without this, a stale/re-leased game (e.g. re-leased under
                        # the same fixed --worker-id by a different worker instance,
                        # or a late resubmit after TTL reclaim) would still match on
                        # worker_id alone and get stamped complete with a late/wrong
                        # submission. sa.func.now() is server-side (avoids app/DB
                        # clock skew), matching the established pattern elsewhere
                        # (app/users.py, app/routers/auth.py).
                        Game.entry_eval_lease_expiry > sa.func.now(),
                    )
                )
            )
            .scalars()
            .all()
        )
    # guard_session closed
    leased_set = set(leased_game_ids)

    # Only classify/apply evals for games this worker actually
    # holds a live lease on. A buggy or out-of-sync worker could submit a stale or
    # wrong game_id; without this filter the server would re-derive, classify, and
    # stamp an unrelated game. The operator is trusted (not an authz hole), but the
    # submit body does not prove a game was ever leased, so we ignore non-leased ids.
    game_ids_submitted = [gid for gid in evals_by_game if gid in leased_set]

    if not leased_game_ids:
        return EntrySubmitResponse(game_ids=[], stamped_count=0)

    # ── Re-derive _EvalTargets server-side (server controls ply/endgame_class) ──
    # Only for the games whose evals we will actually apply (lease-owned + submitted).
    eval_targets: list[_EntryPlyEvalTarget] = []
    eval_results: list[tuple[int | None, int | None]] = []
    if game_ids_submitted:
        game_pgn_rows = await _load_pgns_for_games(game_ids_submitted)
        pgn_map = {gid: pgn for gid, pgn in game_pgn_rows}

        async with async_session_maker() as read_session:
            eval_targets = await _collect_eval_targets_from_db(
                read_session, game_ids_submitted, pgn_map
            )
        # read_session closed

        # Zip the worker's submitted evals onto the re-derived targets by (game_id, ply).
        # Targets without a matching submitted eval get (None, None) → skipped in
        # _apply_entry_eval_results.
        for t in eval_targets:
            game_evals = evals_by_game.get(t.game_id, {})
            eval_results.append(game_evals.get(t.ply, (None, None)))

    # ── Write phase (ONE session): apply → classify → stamp ──────────────────
    stamped_count = 0
    try:
        async with async_session_maker() as write_session:
            # _apply_entry_eval_results stores the eval of entry position P on row P-1
            # (post-move, Phase 281). Targets carry the position's ply, never the row: the
            # shift happens there only. Do NOT use _apply_full_eval_results here.
            if eval_targets:
                await _apply_entry_eval_results(write_session, eval_targets, eval_results)

            # Classify game_flaws AFTER _apply_entry_eval_results (eval_cp must be visible)
            # and BEFORE _mark_evals_completed (atomicity guard). Only games we applied
            # evals for need (re-)classification.
            if game_ids_submitted:
                await _classify_and_insert_flaws(write_session, game_ids_submitted)

            # Stamp evals_completed_at = now() for the FULL leased set (permanent
            # lease release) — including zero-target games that never appeared
            # in body.evals. The queue predicate (evals_completed_at IS NULL) stops
            # matching immediately, breaking the re-lease livelock.
            await _mark_evals_completed(write_session, leased_game_ids)
            stamped_count = len(leased_game_ids)

            # Passive telemetry only — no gate, submits only.
            await upsert_worker_heartbeat(
                write_session,
                worker_id=worker_id,
                last_ip=request.client.host if request.client else None,
                sf_version=body.sf_version,
                worker_schema_version=None,  # entry-submit never sends this
                n_evals=len(body.evals),
            )
            await write_session.commit()
    except Exception as exc:
        # Capture non-trivial exceptions (Sentry rule: never embed variables in message).
        # Report the actual lease owner, not a static "entry-submit" literal.
        sentry_sdk.set_context(
            "entry_submit",
            {"game_ids": leased_game_ids, "worker_id": worker_id},
        )
        sentry_sdk.set_tag("source", "remote_eval_worker")
        sentry_sdk.capture_exception(exc)
        # Best-effort release the leases so the games are reclaimable
        # immediately, rather than stalling for the full TTL. The full-ply path releases
        # explicitly via release_job for the same reason; mirror that "release now, don't
        # wait for TTL" design here. Done in its own session so the failed write_session
        # rollback does not swallow the release.
        try:
            async with async_session_maker() as rel_session:
                await rel_session.execute(
                    update(Game.__table__)  # ty: ignore[invalid-argument-type]
                    .where(Game.__table__.c.id.in_(leased_game_ids))
                    .values(entry_eval_lease_expiry=None, entry_eval_leased_by=None)
                )
                await rel_session.commit()
        except Exception as rel_exc:
            sentry_sdk.capture_exception(rel_exc)
        raise

    return EntrySubmitResponse(
        game_ids=leased_game_ids,
        stamped_count=stamped_count,
    )


# ─── Flaw-blob-only lease endpoint ───────────────────────────────────


@router.post("/flaw-blob-lease", response_model=None)
async def flaw_blob_lease(
    _auth: Annotated[None, Depends(require_operator_token)],
    worker_id: Annotated[str, Depends(worker_id_label)],
    # Default 1 covers an un-updated worker binary that omits the param entirely — it must
    # 204 exactly like an explicit worker_schema_version=1 would.
    worker_schema_version: Annotated[int, Query()] = 1,
) -> Response | FlawBlobLeaseResponse:
    """Claim one tier-4-selected game's flaw-blob FENs for MultiPV=2 evaluation.

    Dedicated flaw-blob backfill endpoint, isolated from the atomic-submit write
    path (apply_full_eval).

    Flow:
    0. worker_schema_version below WORKER_SCHEMA_VERSION_MIN (or omitted) — 204
       before any claim (old workers store truncated engine lines).
    1. Call _lease_tier4_blob — random pick of one analyzed non-guest game with
       at least one NULL blob line (allowed_pv_lines or missed_pv_lines IS NULL),
       leased to this worker so no other claimer draws it until the submit or the
       lease expiry (SEED-261119-c7l). Returns 204 when the backfill queue is empty
       or every pending game is leased.
    2. Build lease via _build_flaw_blob_lease_positions — walks each flaw's NULL PV
       lines (a flaw may have only one) from stored game_positions.pv. Walkable lines
       (>= 2 PV nodes) become FlawBlobLeasePosition entries with token="{flaw_ply}:{line}:{node_k}". Lines
       with NULL pv or < 2-node walks are sentinels.
    3. All-sentinel games (zero walkable lines): write [] sentinel for all flaw plies
       via _batch_fill_null_flaw_pv_lines (non-NULL lines are never clobbered, D-03)
       and return 204. Sentinels clear the NULL-line predicate so the game is never
       re-picked (a forward-progress guarantee — the lottery cannot loop on un-fillable games).
    4. Mixed or fully-walkable games: return FlawBlobLeaseResponse. The worker will
       evaluate the leased FENs at MultiPV=2 and submit via /flaw-blob-submit.
       Sentinel lines in mixed games are written at submit time (by the submit handler).

    Token format: "{flaw_ply}:{line}:{node_k}" — opaque to worker. The worker
    echoes the token unchanged on submit; the server parses it to reassemble PvNode blobs.
    """
    # Version gate FIRST, before any claim.
    if worker_schema_version < WORKER_SCHEMA_VERSION_MIN:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ── Tier-4 pick: open own session, close after pick ───────────────────────
    async with async_session_maker() as session:
        blob_pick = await _lease_tier4_blob(session, worker_id)
    # session closed

    if blob_pick is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    game_id, _user_id = blob_pick

    # ── Build lease positions from stored PVs (no engine calls, no gather) ────
    lease_positions, sentinel_lines = await _build_flaw_blob_lease_positions(game_id)

    # All-sentinel: no walkable lines → write [] sentinels and return 204.
    # This clears the NULL-line predicate so the game is never re-picked.
    #
    # stamp_flaw_blob_sentinels runs UNCONDITIONALLY (the sentinel write is empty when
    # sentinel_lines is) so _refresh_blobs_completed always runs here.
    # This single block covers BOTH the sentinel branch and the forward-progress
    # backstop for the "no walkable lines, no sentinels" case, which used to
    # return 204 writing nothing at all. With a stamp column, a missed stamp (two
    # concurrent blob writers, neither's probe seeing the other's uncommitted
    # rows) would otherwise make the lottery re-pick the game forever (the
    # infinite-repick failure mode). Stamping here makes a missed stamp
    # self-healing (one wasted pick, then stamped) and is what covers analyzed
    # games that never run through _classify_and_fill_oracle at all.
    if not lease_positions:
        # Both allowed and missed NULL lines of a sentinel flaw get [] because the worker
        # won't fill them. Fill-NULL-only (D-03): a kept non-NULL line is never clobbered.
        # An empty set still refreshes the stamp (forward-progress backstop).
        await stamp_flaw_blob_sentinels(game_id, {flaw_ply for flaw_ply, _line in sentinel_lines})
        # No positions handed out, so no lease is needed (the stamp ends the game's
        # tier-4 eligibility anyway).
        blob_claim_lease.release_lease(game_id, worker_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # Over-cap sentinel. Fat games (> MAX_SUBMIT_EVALS walkable flaw-blob
    # positions, e.g. games with many flaws and long PVs) used to raise a Pydantic
    # ValidationError when FlawBlobLeaseResponse.positions (max_length=MAX_SUBMIT_EVALS)
    # was constructed with an oversized list, surfacing as a 500. The tier-4 lottery then
    # re-picked the same game forever because it never wrote a blob and never cleared the
    # NULL-line predicate. Fix: sentinel EVERY NULL blob line of the
    # game (not just the un-walkable sentinel_lines) in one pass, mirroring the all-sentinel
    # branch above, and return 204 instead of ever building the oversized response. This
    # does not touch MAX_SUBMIT_EVALS (shared DoS guard) or the submit
    # path — over-cap games never reach /flaw-blob-submit because no lease is returned.
    # D-03: plies=None resolves to every ply with a NULL line, and the fill-NULL-only write
    # leaves a flaw's non-NULL line (and its tags) untouched.
    elif len(lease_positions) > MAX_SUBMIT_EVALS:
        await stamp_flaw_blob_sentinels(game_id, None)
        blob_claim_lease.release_lease(game_id, worker_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return FlawBlobLeaseResponse(
        game_id=game_id,
        positions=lease_positions,
        leased_at=datetime.now(timezone.utc),
    )


# ─── Flaw-blob submit helper + endpoint ──────────────────────


async def _apply_flaw_blob_submit(
    game_id: int,
    body: FlawBlobSubmitRequest,
    worker_id: str,
    last_ip: str | None,
) -> FlawBlobSubmitResponse:
    """Apply a flaw-blob submit: thin HTTP wrapper over eval_apply.apply_flaw_blob_results.

    The apply logic (per-line fill-NULL-only blob write, per-line gated retag, stamp
    refresh) lives in eval_apply so the server-pool drain tick shares the exact core
    (D-12). This wrapper maps the outcome to HTTP (game_missing -> 404, foreign_token ->
    422), upserts the worker heartbeat inside the same transaction (passive telemetry, no
    gate) and runs the Maia re-score after the commit.
    """

    async def _heartbeat(write_session: AsyncSession) -> None:
        await upsert_worker_heartbeat(
            write_session,
            worker_id=worker_id,
            last_ip=last_ip,
            sf_version=body.sf_version,
            worker_schema_version=None,  # flaw-blob-submit never sends this
            n_evals=len(body.evals),
        )

    try:
        outcome = await apply_flaw_blob_results(game_id, body.evals, in_tx_hook=_heartbeat)
    finally:
        # Release only after the apply committed: an earlier release would let another
        # claimer draw the game before its stamp lands. On an exception the game is
        # claimable again at once, as it was before the lease existed.
        lease_held = blob_claim_lease.release_lease(game_id, worker_id)
    if outcome.status == "nothing_pending":
        # SEED-261119-c7l: this engine work is discarded. It returns before the heartbeat
        # hook, so worker_heartbeats does not count it; the log line is the only trace.
        blob_claim_lease.record_discarded_submit(
            game_id, source="flaw_blob_submit", owner=worker_id, lease_held=lease_held
        )
    if outcome.status == "game_missing":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Game not found",
        )
    if outcome.status == "foreign_token":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unknown or foreign token: {outcome.foreign_token!r}",
        )

    # Phase 247 (D-14): this submit fills missed_pv_lines late, so the second-best Maia
    # pair can only be scored now. blobs_written > 0 only when the in-lock survivor-filtered
    # map was non-empty, so an empty write never re-scores. targets=None: the scorer
    # rebuilds exact boards from games.pgn (D-06). Never raises.
    if outcome.blobs_written > 0:
        await score_game_flaws_after_apply(
            async_session_maker, game_id, targets=None, source="flaw_blob_submit"
        )

    return FlawBlobSubmitResponse(game_id=game_id, blobs_written=outcome.blobs_written)


@router.post("/flaw-blob-submit", response_model=FlawBlobSubmitResponse)
async def flaw_blob_submit(
    body: FlawBlobSubmitRequest,
    request: Request,
    _auth: Annotated[None, Depends(require_operator_token)],
    worker_id: Annotated[str, Depends(worker_id_label)],
) -> FlawBlobSubmitResponse:
    """Apply worker MultiPV=2 results: write PvNode blobs and run per-game gated retag.

    Dedicated submit endpoint for the flaw-blob backfill. Does NOT call
    apply_full_eval or _classify_and_fill_oracle — isolation from the live eval
    ingest path is enforced by the dedicated schema and separate handler logic.

    Flow (see _apply_flaw_blob_submit for details):
    1. Validates every token against the server-issued lease (foreign-token guard).
    2. Assembles PvNode blobs from worker results; writes sentinel [] for NULL-PV lines.
    3. Runs _classify_tactic_gated per flaw using the in-memory blob_map (no extra DB round-trip).
    4. Updates only the 8 tactic columns via bulk_update_tactic_tags (rolling rollout).
    5. Returns FlawBlobSubmitResponse(game_id, blobs_written) where blobs_written counts flaw
       rows updated (real blobs + sentinels []).

    A re-submit after all blobs are written is write-idempotent: returns blobs_written=0.

    Expected status codes (do NOT Sentry-capture):
      404 — game not found
      422 — SF version mismatch or foreign/unknown token
    """
    # SF-version gate (same as the other submit endpoints).
    if settings.EXPECTED_SF_VERSION and body.sf_version != settings.EXPECTED_SF_VERSION:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Stockfish version mismatch",
        )
    return await _apply_flaw_blob_submit(
        body.game_id,
        body,
        worker_id=worker_id,
        last_ip=request.client.host if request.client else None,
    )


# ─── Atomic eval+blob submit helper + endpoint ───────────────────────────


def _report_path_c_attempt_cap_reached(
    game_id: int,
    failed_ply_count: int,
    new_attempts: int,
    source: str,
    *,
    worker_id: str,
    last_ip: str | None,
    pv_hole_count: int = 0,
    stale_eval_hole_count: int = 0,
) -> None:
    """Attempt-cap reporting for the atomic-submit lane.

    pv_hole_count / stale_eval_hole_count (Phase 271): the two leftovers a Path C stamp
    can carry. pv_hole_count is the number of flaw lines stamped without a node-0 pv
    (tier 4 turns them into `[]`); stale_eval_hole_count is the number of holes whose
    row still holds a stored eval that no search of the next position ever replaced
    (an import-time entry eval). This line is a breadcrumb only; the lasting counts are
    the canary queries in bin/health_check.sh.

    Deliberately logger.warning, not a Sentry event: this lane used
    sentry_sdk.capture_message, which fired ~30x/hour in production (FLAWCHESS-8B,
    5550 events) for an expected, already-understood cap-path outcome — pure quota
    noise with no actionable signal, exactly the FLAWCHESS-5V mistake the drain
    lane's _log_path_c_attempt_cap_reached already avoids. Sentry's logging
    integration keeps WARNING as a breadcrumb only, so this never creates an event.

    worker_id/last_ip: eval_jobs.leased_by is NULL for this whole
    population (tier-3 idle-lottery claims), so a holed game cannot otherwise be
    traced to a machine. CAVEAT for future readers: this names only the LAST of the
    up-to-MAX_EVAL_ATTEMPTS attempters — each attempt can come from a different
    worker — so do NOT over-trust it for attribution. The per-worker
    holes_submitted/plies_leased counters on worker_heartbeats are the real
    attribution mechanism; this is a convenience breadcrumb. worker_id remains
    self-reported/advisory and is never an authz input — telemetry only.
    """
    _ = source  # accepted for signature parity with the drain lane's callback
    logger.warning(
        "atomic-submit: stamping complete after MAX_EVAL_ATTEMPTS with residual holes "
        "(game_id=%s hole_count=%s pv_hole_count=%s stale_eval_hole_count=%s attempts=%s "
        "worker_id=%s last_ip=%s)",
        game_id,
        failed_ply_count,
        pv_hole_count,
        stale_eval_hole_count,
        new_attempts,
        worker_id,
        last_ip,
    )


def _drop_unwritable_flaws(
    flaw_pv_blobs: dict[int, tuple[list[PvNode], list[PvNode]]],
    sentinel_lines: set[tuple[int, str]],
    unwritable_lines: set[tuple[int, str]],
    *,
    is_plain_engine_game: bool,
) -> None:
    """Remove from the blob map every flaw this submit must not write (Phase 271).

    `_assemble_flaw_blobs_from_submit` fills a line without a node-0 result with `[]`. For
    a line that is not a real sentinel that would be the permanent loss this phase
    removes, so the whole flaw is left out: a new flaw then gets NULL lines
    (blobs_pending=True) and an existing one keeps what an earlier round stored.

    `unwritable_lines` are the pv-hole lines (the game stays pending, the next round
    rewrites them) and the lines that wait for tier 4 on a stored pv. For a plain engine
    game the same applies to any line that came out empty without being a sentinel (the
    worker's hint did not blob it while its sibling is one): left to tier 4, only the
    line that cannot be walked gets `[]`. Mutates `flaw_pv_blobs` in place.
    """
    unwritable_flaw_plies = {flaw_ply for flaw_ply, _line in unwritable_lines}
    if is_plain_engine_game:
        unwritable_flaw_plies |= {
            flaw_ply
            for flaw_ply, (allowed_blob, missed_blob) in flaw_pv_blobs.items()
            if (not allowed_blob and (flaw_ply, "allowed") not in sentinel_lines)
            or (not missed_blob and (flaw_ply, "missed") not in sentinel_lines)
        }
    for flaw_ply in unwritable_flaw_plies:
        flaw_pv_blobs.pop(flaw_ply, None)


def _resubmit_telemetry(
    targets: Sequence[_FullPlyEvalTarget],
    worker_evaluated_plies: frozenset[int],
    *,
    game_already_complete: bool,
) -> tuple[bool, int]:
    """(is_resubmit, plies_resent) for the Phase 271 heartbeat counters (pure).

    A resubmit is a submit for a game that already has a stored best move and is not
    complete yet: a second or later round. (A duplicate submit for an already completed
    game, possible because tier-3 picks are not exclusive, is not a retry round.)
    plies_resent counts the submitted positions that were already resolved before the
    round, which is what the full re-lease costs over the old incremental one.
    """
    rows = [t for t in targets if not t.is_terminal]
    is_resubmit = not game_already_complete and any(t.stored_best_move is not None for t in rows)
    if not is_resubmit:
        return False, 0
    resent = sum(
        1 for t in rows if t.ply in worker_evaluated_plies and t.stored_best_move is not None
    )
    return True, resent


async def _discard_duplicate_submit(
    game_id: int,
    body: AtomicSubmitRequest,
    *,
    worker_id: str,
    last_ip: str | None,
) -> AtomicSubmitResponse:
    """Answer a submit that repeats finished work for a game, writing no game data.

    The reason is at `eval_apply.DUPLICATE_SUBMIT`. Only the heartbeat is written, with
    the values an applied duplicate would have had (a submit, not a resubmit, no holes),
    so last_seen and the throughput rates still see the worker.
    """
    async with async_session_maker() as session:
        await upsert_worker_heartbeat(
            session,
            worker_id=worker_id,
            last_ip=last_ip,
            sf_version=body.sf_version,
            worker_schema_version=body.worker_schema_version,
            n_evals=len(body.evals),
            n_plies_leased=len(body.evals),
            n_atomic_submits=1,
        )
        await session.commit()
    logger.info(
        "atomic-submit: game already complete, duplicate discarded (game_id=%s worker_id=%s)",
        game_id,
        worker_id,
    )
    return AtomicSubmitResponse(
        game_id=game_id,
        flaws_written=0,
        blobs_written=0,
        failed_ply_count=0,
        stamp_complete=False,
        duplicate=True,
    )


async def _apply_atomic_submit(
    game_id: int,
    body: AtomicSubmitRequest,
    worker_id: str,
    last_ip: str | None,
) -> AtomicSubmitResponse:
    """Apply an atomic eval+blob submit: evals -> authoritative classify (with the
    worker's blobs) -> blob write -> both completion markers, ONE write_session
    (the _full_drain_tick Step 4 template).

    Closes the ungated-tag window a separate evals-then-blobs submit would leave
    open: the worker submits full-ply evals AND its own MultiPV-2 continuation
    blobs for the plies its LOCAL hint-classify flagged as flaws, together, in one
    request. The server NEVER trusts that hint (spoofing/tampering
    boundary) — it re-runs classify_game_flaws on its OWN game_positions and
    independently re-derives which (flaw_ply, line) pairs are structurally
    un-walkable (sentinel semantics) purely from the worker's submitted
    evals/PVs, via _derive_atomic_sentinel_lines — never from which tokens the
    worker happened to send.

    Read phase (short session, closed before CPU work): load Game + GamePosition
    rows, mirroring the atomic lane's read phase.

    Token tamper guard (mirrors _apply_flaw_blob_submit's):
    every submitted blob_nodes token must parse and reference a flaw_ply within
    this game's actual ply range; anything else is rejected with 422 BEFORE any
    write happens. A token for an in-range ply the server does NOT classify as a
    flaw is intentionally NOT rejected here — the worker's local hint-classify is
    expected to sometimes diverge from the server's authoritative classify (that
    divergence is the whole reason the server re-classifies at all), so such a
    token is silently dropped later at the SQL join inside _classify_and_fill_oracle's
    blob write (no game_flaws row exists at that ply to update).

    Write phase (ONE session, mirrors _full_drain_tick Step 4's atomic-write
    ordering): delegates to eval_apply.
    apply_full_eval (evals -> classify_game_flaws (with the
    worker-supplied blob_map) -> write blobs -> apply_completion_decision, the
    same Path A/B/C bounded-retry invariant _full_drain_tick uses) -> ONE
    commit (no partial/ungated state is ever observable). Path A (no
    holes) and Path C (holes, MAX_EVAL_ATTEMPTS reached) stamp both completion
    markers; Path B (holes, under cap) increments full_eval_attempts and leaves
    the game pending for retry instead.

    blobs_pending=True is passed to _classify_and_fill_oracle here (a deliberate
    choice): tracing _classify_tactic_gated shows blobs_pending
    ONLY affects the case where flaw_pv_blobs.get(flaw_ply) is None (the flaw_ply
    key is entirely absent — i.e. the server found a flaw the worker did not blob
    at all). It has ZERO effect on a flaw with a real submitted blob (gate runs via
    apply_forcing_line_filter unconditionally) and ZERO effect on the
    []-sentinel / mate-adjacent FINAL cases (both gate on `pv_blob` being present,
    not on blobs_pending). blobs_pending=True is therefore required — and safe — so
    that a flaw the server found but the worker did not blob writes NULL and is left
    for tier-4 backfill, which is otherwise unreachable with blobs_pending=False.
    """
    # ── Read phase — short session, close before CPU work ────────────────────
    async with async_session_maker() as read_session:
        game_result = await read_session.execute(select(Game).where(Game.id == game_id))
        game = game_result.unique().scalar_one_or_none()
        if game is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Game not found",
            )

        pgn_text: str = game.pgn
        # Routed through the single derivation point so BENCHMARK_HOMOGENIZE_EVAL_SOURCE can
        # force this False everywhere.
        is_lichess_eval_game: bool = derive_is_lichess_eval_game(game.lichess_evals_at)
        # The homogenization-invariant signal apply_full_eval's hole-counting needs to avoid
        # trusting a homogenized lichess-eval game's import-populated eval_cp as "already
        # resolved by a prior engine round" — see derive_raw_lichess_eval_game's docstring.
        stored_eval_predates_engine: bool = derive_raw_lichess_eval_game(game.lichess_evals_at)
        owner_id: int = game.user_id
        # Read the current retry count so the write phase can branch on
        # the same Path A/B/C bounded-retry invariant apply_full_eval uses.
        current_attempts: int = game.full_eval_attempts
        # Phase 271 counters: a duplicate submit for an already completed game (tier-3
        # picks are not exclusive) is not a retry round and must not count as one.
        game_already_complete: bool = game.full_evals_completed_at is not None
        # A tier-3 derived pick carries no job id. When its game is already done, this
        # submit is a duplicate from a second worker (see eval_apply.DUPLICATE_SUBMIT).
        is_duplicate_at_read: bool = body.job_id is None and derived_pick_is_done(
            game.lichess_evals_at, game.full_evals_completed_at, game.full_pv_completed_at
        )

        gp_result = await read_session.execute(
            select(
                GamePosition.ply,
                GamePosition.full_hash,
                GamePosition.eval_cp,
                GamePosition.eval_mate,
                GamePosition.best_move,
            ).where(
                GamePosition.game_id == game_id,
                GamePosition.user_id == game.user_id,
            )
        )
        gp_all = gp_result.all()
        gp_rows: list[tuple[int, int, int | None, int | None]] = [
            (row.ply, row.full_hash, row.eval_cp, row.eval_mate) for row in gp_all
        ]
        # Current DB best_move per ply, so the lichess-eval hole-counter can skip
        # an already-resolved ply that this re-lease's worker transiently re-fails
        # (preserve_existing_evals=True below). No-op for engine games / first attempts.
        stored_best_move_by_ply: dict[int, str | None] = {row.ply: row.best_move for row in gp_all}
    # read_session closed — no sessions open during CPU work below

    # The common duplicate is caught here, before the classification and the Maia work
    # below. apply_full_eval repeats the check under the write lock for two submits that
    # overlap; this early exit only saves work.
    if is_duplicate_at_read:
        return await _discard_duplicate_submit(game_id, body, worker_id=worker_id, last_ip=last_ip)

    targets = _collect_full_ply_targets(
        game_id=game_id,
        pgn_text=pgn_text,
        game_positions_rows=gp_rows,
        # Phase 274: the terminal of a lichess-eval game supplies the pv of the final row
        # (the line after a last-move flaw) and nothing else; see _build_lease_positions.
        include_terminal=True,
        stored_best_move_by_ply=stored_best_move_by_ply,
    )
    game_length = sum(1 for t in targets if not t.is_terminal)

    # Worker supplies one (eval_cp, eval_mate, best_move, pv) tuple per ply, keyed
    # by position ply (the worker is a dumb FEN->eval function; the server owns all
    # storage convention).
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]] = {
        e.ply: (e.eval_cp, e.eval_mate, e.best_move, e.pv) for e in body.evals
    }
    # Phase 271: for a plain engine game the resolved signal of a position is its best
    # move (see eval_apply._classify_engine_row). A result with a best move but no eval is
    # not a search result (the engine yields both from one info line); taken as sent, its
    # best move would mark the position as searched while the row before it keeps a stale
    # eval. It is treated as the failed search it is.
    is_plain_engine_game = not is_lichess_eval_game and not stored_eval_predates_engine
    if is_plain_engine_game:
        engine_result_map = {
            ply: (None, None, None, None) if cp is None and mate is None else (cp, mate, bm, pv)
            for ply, (cp, mate, bm, pv) in engine_result_map.items()
        }

    # Snapshot the plies the worker itself evaluated BEFORE the dedup-pv
    # merge below mutates engine_result_map with CACHED tuples for opening plies the
    # worker did NOT evaluate. This snapshot is the load-bearing filter for the cache
    # write built later (cache_targets) — feeding a dedup-transplanted ply to the
    # shared upsert would write the cache's own value back into itself and
    # self-promote the cache row.
    worker_evaluated_plies: frozenset[int] = frozenset(engine_result_map)

    # Fetch the opening-cache dedup_map in its own short read
    # session and merge cached pv into engine_result_map BEFORE
    # _derive_atomic_sentinel_lines below — the sentinel derivation must see the
    # merged pv so a flaw at a cache-omitted opening ply gets a real PV walk
    # instead of a permanent [] sentinel. Only confirmed cache rows are read and a
    # confirmed row's eval is never overwritten, so reading here (ahead of the write
    # session) is staleness-safe. Reused as-is inside the write session for
    # _apply_full_eval_results below (not re-fetched).
    async with async_session_maker() as dedup_session:
        dedup_map = (
            {}
            if is_lichess_eval_game
            else await _fetch_dedup_evals(
                dedup_session,
                [t.full_hash for t in targets if t.ply <= DEDUP_MAX_PLY and not t.is_terminal],
            )
        )
    _merge_dedup_pv_into_engine_map(targets, dedup_map, engine_result_map)

    # ── Token tamper guard: structural in-game-range check ─────────
    # A token whose flaw_ply falls outside this game's actual ply range is
    # unconditionally foreign — reject before any write (mirrors the
    # _apply_flaw_blob_submit precedent, whose own test uses an
    # out-of-range flaw_ply=99 for exactly this reason).
    for node in body.blob_nodes:
        try:
            node_flaw_ply, _line, _k = _parse_token(node.token)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Malformed token: {node.token!r}",
            ) from exc
        if not (0 <= node_flaw_ply < game_length):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unknown or foreign token: {node.token!r}",
            )

    # Same structural in-range check for worker-submitted second-best plies — reject BEFORE
    # any write. A ply the server does not classify as a candidate (in-range but not a real
    # played==best candidate) is intentionally NOT rejected here — the map lookup below
    # simply never reads it, mirroring how a foreign-but-in-range blob token is dropped at
    # the classify SQL join rather than 422'd.
    for second_best_entry in body.second_best:
        if not (0 <= second_best_entry.ply < game_length):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Unknown or foreign second_best ply",
            )

    # ── Re-derive un-walkable (flaw_ply, line) pairs server-side ────────
    # Entirely from the server's own authoritative classify + the worker's
    # submitted evals/PVs — independent of which tokens the worker submitted.
    #
    # Phase 271: for a plain engine game a searchable node-0 position without a pv in
    # this submit is a pv hole, not a sentinel (see _derive_atomic_sentinel_lines).
    # Lichess-eval and homogenized games keep the old rule, their handling is unchanged.
    sentinel_lines, pv_hole_lines, stored_pv_lines = await _derive_atomic_sentinel_lines(
        game_id,
        targets,
        engine_result_map,
        is_plain_engine_game=is_plain_engine_game,
        dedup_map=dedup_map,
    )

    # Reassemble the worker's token-keyed blob_nodes into a {flaw_ply -> (allowed,
    # missed)} PvNode map. A flaw_ply with no submitted tokens and no sentinel entry
    # for either line is left out entirely — the classify call below (blobs_pending
    # =True) suppresses that flaw's tag to NULL rather than persisting it raw.
    flaw_pv_blobs = _assemble_flaw_blobs_from_submit(game_id, body.blob_nodes, sentinel_lines)
    _drop_unwritable_flaws(
        flaw_pv_blobs,
        sentinel_lines,
        pv_hole_lines | stored_pv_lines,
        is_plain_engine_game=is_plain_engine_game,
    )

    # Phase 271 telemetry and Path C report inputs (pure, from the pre-write snapshot).
    is_resubmit, plies_resent = _resubmit_telemetry(
        targets, worker_evaluated_plies, game_already_complete=game_already_complete
    )
    row_statuses = (
        _engine_row_statuses(targets, dedup_map, engine_result_map) if is_plain_engine_game else {}
    )
    stale_eval_hole_count = sum(
        1
        for t in targets
        if row_statuses.get(t.ply) == "hole" and (t.eval_cp is not None or t.eval_mate is not None)
    )

    # ── Best-move candidate rows ───────
    # A v2 worker runs its own targeted MultiPV-2 re-search for every played==best
    # ply after its MultiPV-1 pass and submits the results as body.second_best —
    # threaded into second_best_map here so the builder's fallback only
    # fires for genuine gaps (a v1 worker sending an empty list, or a candidate
    # ply the worker's local hint-classify missed). The builder runs its gather +
    # Maia inference with NO session open and reads rating metadata in a short
    # session it closes itself; the rows are UPSERTed inside apply_full_eval's
    # write session (same commit). source="worker-submit-fallback" tags
    # any residual fallback so it is distinguishable from expected drain-local
    # fallback noise — steady-state expectation is near-zero here.
    second_best_map = {e.ply: (e.second_cp, e.second_mate, e.second_uci) for e in body.second_best}
    best_move_rows = await _build_best_move_candidates(
        game_id, targets, engine_result_map, second_best_map, source="worker-submit-fallback"
    )

    # Build the opening-cache write targets BEFORE the write session
    # opens, reproducing the tick's own `engine_targets` semantics ("targets the
    # engine actually evaluated, dedup hits excluded") without duplicating
    # `_upsert_opening_cache`'s filter/collapse logic (one shared function, two call
    # sites — eval_drain.py's `_full_drain_tick` is the other). A lichess-eval game
    # writes no cache rows, matching the provenance rule enforced elsewhere for that
    # source (dedup_map is already {} for it above).
    #
    # Bug-fix: the exclusion used to cover EVERY dedup hit, so a worker's fresh pv for a
    # confirmed row never reached `_upsert_opening_cache` and short / NULL cached pvs
    # were never repaired in this lane. dedup_map's pv element is already None when the
    # cached pv is not usable (`cached_pv_usable`, normalized in `_fetch_dedup_evals`),
    # so only dedup hits WITH a usable pv are excluded now. A confirmed row reaching the
    # cache write can only take the pv-heal bucket (never promote or replace), so its
    # eval and best_move stay immutable. Confirmed NULL-pv rows heal here too, as the
    # partition docstring always claimed. Plies filled only by the dedup merge are still
    # excluded via worker_evaluated_plies, so they never round-trip into the cache.
    cache_targets: list[_FullPlyEvalTarget] = (
        []
        if is_lichess_eval_game
        else [
            t
            for t in targets
            if not t.is_terminal
            and t.ply <= DEDUP_MAX_PLY
            and t.ply in worker_evaluated_plies
            and (t.full_hash not in dedup_map or dedup_map[t.full_hash][3] is None)
        ]
    )

    # ── Write phase — ONE late session, all UPDATEs + commit atomic ──
    # The shared write-session body (evals -> classify/oracle/
    # diff-upsert -> Path A/B/C completion decision -> heartbeat) is
    # eval_apply.apply_full_eval, also called by _full_drain_tick (eval_drain.py).
    # This function owns session lifecycle (keeps this module's own
    # async_session_maker test monkeypatches routing correctly). The atomic-submit
    # lane populates the opening cache through the same shared _upsert_opening_cache
    # the drain tick uses — see cache_targets above (built from a pre-merge
    # snapshot of the plies the worker itself evaluated).
    async with async_session_maker() as write_session:
        # dedup_map (fetched above, pre-write-session so the pv merge can run
        # before sentinel derivation) so cached opening plies the weak worker timed out on — and the cache-aware lease
        # omitted — are filled server-side BEFORE failed_ply_count is computed, and
        # preserve_existing_evals keeps a position that failed in this round but was
        # searched in an earlier one out of the hole count. Together they stop a fillable opening hole from
        # reaching the attempt cap and permanently stamping the game incomplete (FLAWCHESS-8B).
        #
        # blobs_pending=True (a deliberate choice): tracing _classify_tactic_gated shows
        # blobs_pending ONLY affects the case where flaw_pv_blobs.get(flaw_ply) is None (the
        # server found a flaw the worker did not blob at all). Required — and safe — so that
        # a flaw the server found but the worker did not blob writes NULL and is left for
        # tier-4 backfill.
        #
        # FLAWCHESS-A0: routed through commit_unless_game_deleted (eval_apply.py) so a
        # game deleted by its owner between the read phase above and this write session's
        # commit maps to a 404 instead of an unhandled FK IntegrityError on
        # game_best_moves_game_id_fkey — see the helper's docstring for the full race and
        # why no row lock is taken.
        async def _write() -> tuple[int, bool, int] | Literal["duplicate"]:
            # Returns DUPLICATE_SUBMIT when the game's analysis was delivered by another
            # submit, also one committed since the read phase (checked there under the
            # write lock).
            return await apply_full_eval(
                write_session,
                game_id=game_id,
                job_id=body.job_id,
                targets=targets,
                dedup_map=dedup_map,
                engine_result_map=engine_result_map,
                is_lichess_eval_game=is_lichess_eval_game,
                stored_eval_predates_engine=stored_eval_predates_engine,
                flaw_pv_blobs=flaw_pv_blobs if flaw_pv_blobs else None,
                current_attempts=current_attempts,
                source="remote_eval_worker",
                # Bind this lane's worker identity onto the shared callback
                # rather than widening apply_completion_decision's
                # `on_attempt_cap_reached` signature — the drain lane has no worker
                # identity to supply (and must keep its logger.warning, FLAWCHESS-5V).
                on_attempt_cap_reached=functools.partial(
                    _report_path_c_attempt_cap_reached,
                    worker_id=worker_id,
                    last_ip=last_ip,
                    pv_hole_count=len(pv_hole_lines),
                    stale_eval_hole_count=stale_eval_hole_count,
                ),
                preserve_existing_evals=True,
                blobs_pending=True,
                count_flaws_written=True,
                record_heartbeat=True,
                heartbeat_worker_id=worker_id,
                heartbeat_last_ip=last_ip,
                heartbeat_sf_version=body.sf_version,
                heartbeat_worker_schema_version=body.worker_schema_version,
                heartbeat_n_evals=len(body.evals),
                heartbeat_is_resubmit=is_resubmit,
                heartbeat_n_plies_resent=plies_resent,
                best_move_rows=best_move_rows,
                pv_hole_count=len(pv_hole_lines),
                update_opening_cache=bool(cache_targets),
                upsert_opening_cache_fn=_upsert_opening_cache,
                engine_targets_for_cache=cache_targets,
            )

        outcome = await commit_unless_game_deleted(write_session, game_id, _write)

    if outcome is None:
        logger.info(
            "atomic-submit: game deleted before write, discarding (game_id=%s worker_id=%s)",
            game_id,
            worker_id,
        )
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
    if isinstance(outcome, str):
        return await _discard_duplicate_submit(game_id, body, worker_id=worker_id, last_ip=last_ip)

    failed_ply_count, stamp_complete, flaws_written = outcome

    # Phase 247 (D-08/D-13): score the game's flaws with Maia AFTER the apply committed
    # (Path B submits included). The scorer swallows and reports its own failures, so
    # the submit response never depends on Maia; the bool result is intentionally unused.
    await score_game_flaws_after_apply(
        async_session_maker, game_id, targets=targets, source="remote_eval_worker"
    )

    # Signal after commit so the hook never fires for a partially-committed game.
    # Gate on stamp_complete — a Path-B late submit must not prematurely
    # notify user-facing caches/UI that a game's analysis is complete.
    if stamp_complete:
        _signal_flaw_completion(owner_id)

    return AtomicSubmitResponse(
        game_id=game_id,
        flaws_written=flaws_written or 0,
        blobs_written=len(flaw_pv_blobs),
        failed_ply_count=failed_ply_count,
        stamp_complete=stamp_complete,
    )


@router.post("/atomic-submit", response_model=AtomicSubmitResponse)
async def atomic_submit_eval(
    body: AtomicSubmitRequest,
    request: Request,
    _auth: Annotated[None, Depends(require_operator_token)],
    worker_id: Annotated[str, Depends(worker_id_label)],
) -> AtomicSubmitResponse:
    """Apply one game's full-ply evals + MultiPV-2 blobs atomically.

    Paired with /atomic-lease. /flaw-blob-submit serves the separate tier-4
    blob-backfill lane. Unlike /flaw-blob-submit (which only retags existing
    NULL-blob flaw rows), this endpoint applies evals, classifies flaws, and writes
    gated tactic tags + PV-line blobs + both completion markers in ONE transaction —
    no ungated window is ever observable for a game processed here (see
    _apply_atomic_submit for the full write-ordering rationale).

    worker_schema_version is accepted but not gated on: the server
    re-classifies authoritatively regardless of which schema version produced the
    worker's evals/blobs, so a stale worker cannot corrupt correctness — only
    (transiently) miss the gate for plies it didn't blob, which the NULL-suppression
    net + a future tier-4 pass resolves.

    Expected status codes (do NOT Sentry-capture):
      404 — game not found, or deleted mid-submit (FLAWCHESS-A0: between the
            read phase and the write-session commit — see
            commit_unless_game_deleted's docstring in eval_apply.py)
      422 — SF version mismatch or foreign/out-of-range blob token
    """
    # SF-version gate (same as the other submit endpoints).
    if settings.EXPECTED_SF_VERSION and body.sf_version != settings.EXPECTED_SF_VERSION:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Stockfish version mismatch",
        )
    return await _apply_atomic_submit(
        game_id=body.game_id,
        body=body,
        worker_id=worker_id,
        last_ip=request.client.host if request.client else None,
    )


# ─── Tier-4b dedicated lease + submit endpoints ──────────────────────


@router.post("/bestmove-lease", response_model=None)
async def bestmove_lease(
    _auth: Annotated[None, Depends(require_operator_token)],
    # Default 1 covers an un-updated worker binary that omits the param entirely — it must
    # 204 exactly like an explicit worker_schema_version=1 would.
    worker_schema_version: Annotated[int, Query()] = 1,
) -> Response | BestMoveLeaseResponse:
    """Claim one tier-4b-selected game's server-recomputed candidate-ply FENs for
    worker-side MultiPV=2 runner-up search.

    Dedicated, isolated tier-4b lease endpoint, mirroring /flaw-blob-lease's
    isolation from the live-submit path. Does NOT go through claim_eval_job (that
    bundled path is drain-only) — calls _claim_tier4_bestmove
    directly, same as /flaw-blob-lease calls _claim_tier4_blob directly.

    Flow:
    0. worker_schema_version below WORKER_SCHEMA_VERSION_MIN (or omitted) — 204
       before anything else (old workers store truncated engine lines).
    1. BEST_MOVE_BACKFILL_ENABLED gate (single switch) — 204 before any
       DB round-trip when off.
    2. _claim_tier4_bestmove — 204 when the tier-4b queue is empty.
    3. _build_bestmove_lease_positions — the server-recomputed candidate-ply set
       (out-of-book, played == stored best_move; no engine calls).
    4. Empty OR over MAX_SUBMIT_EVALS candidates: stamp best_moves_completed_at
       directly (forward-progress guarantee) and return 204, so the ES
       lottery never re-draws an un-fillable game forever.
    5. Otherwise return BestMoveLeaseResponse with the candidate FENs (no move_uci
       on the wire — the server already validated candidacy).
    """
    # Version gate FIRST, before the feature flag and any claim.
    if worker_schema_version < WORKER_SCHEMA_VERSION_MIN:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    if not settings.BEST_MOVE_BACKFILL_ENABLED:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    async with async_session_maker() as session:
        bestmove_pick = await _claim_tier4_bestmove(session)
    # session closed

    if bestmove_pick is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    game_id, _user_id = bestmove_pick

    positions = await _build_bestmove_lease_positions(game_id)

    # Zero candidates OR over-cap both stamp best_moves_completed_at directly so this game
    # is never re-drawn.
    if not positions or len(positions) > MAX_SUBMIT_EVALS:
        await _stamp_best_moves_completed_directly(game_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return BestMoveLeaseResponse(
        game_id=game_id,
        positions=positions,
        leased_at=datetime.now(timezone.utc),
    )


@router.post("/bestmove-submit", response_model=BestMoveSubmitResponse)
async def bestmove_submit(
    body: BestMoveSubmitRequest,
    request: Request,
    _auth: Annotated[None, Depends(require_operator_token)],
    worker_id: Annotated[str, Depends(worker_id_label)],
) -> BestMoveSubmitResponse:
    """Apply worker-computed MultiPV=2 runner-up evals: write game_best_moves rows
    + stamp best_moves_completed_at.

    Dedicated, isolated submit endpoint for the tier-4b best-move backfill. Does NOT call
    apply_full_eval or _classify_and_fill_oracle — structurally isolated from the live
    eval/flaw write path; see _apply_bestmove_submit for the full write-ordering rationale.

    Expected status codes (do NOT Sentry-capture):
      404 — game not found
      422 — SF version mismatch or out-of-range submitted ply
    """
    # SF-version gate (same as the other submit endpoints).
    if settings.EXPECTED_SF_VERSION and body.sf_version != settings.EXPECTED_SF_VERSION:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Stockfish version mismatch",
        )
    return await _apply_bestmove_submit(
        game_id=body.game_id,
        body=body,
        worker_id=worker_id,
        last_ip=request.client.host if request.client else None,
    )
