"""Integration tests for the remote eval worker protocol endpoints.

This module covers /entry-lease, /entry-submit, /atomic-lease, /atomic-submit,
and /flaw-blob-lease, /flaw-blob-submit.

Session patching: monkeypatch app.routers.eval_remote.async_session_maker to route
the router's own sessions to the per-run test DB (eval_drain / eval_queue_service
session makers are already patched by conftest's session-scoped override_get_async_session).
claim_eval_job is monkeypatched directly in the eval_remote router namespace for tests
that need to control which game is leased without relying on the recency-weighted lottery.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from unittest.mock import AsyncMock

import chess
import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.main import app
from app.routers.eval_remote import WORKER_SCHEMA_VERSION_MIN
from app.services.eval_queue_service import ClaimedJob
from tests.services.maia_fakes import assert_maia_lane_state

# ─── URL constants (no magic numbers) ─────────────────────────────────────────

_ENTRY_LEASE_URL = "/api/eval/remote/entry-lease"
_ENTRY_SUBMIT_URL = "/api/eval/remote/entry-submit"

# ─── Test data constants ───────────────────────────────────────────────────────

# A simple 2-move (4 half-move) PGN for lease/submit tests.
# 4 non-terminal plies (0-3) + 1 terminal eval-donor ply (4).
_TWO_MOVE_PGN: str = "1. e4 e5 *"


def _entry_fixture_phase(ply: int) -> int:
    """Phase of the entry-pass fixture rows: opening at ply 0, middlegame from ply 1.

    The middlegame entry is then ply 1, whose eval the entry pass stores on row 0
    (Phase 281). An entry at ply 0 has no row before it and is never a target (D-03).
    """
    return 1 if ply > 0 else 0


# Token used for tests that exercise a correctly-configured server.
_TEST_TOKEN: str = "test-operator-secret-xyz"

# Unique user ID range for this module — avoids FK conflicts with other test modules.
_TEST_USER_ID: int = 99300


# ─── Session-scoped fixtures ──────────────────────────────────────────────────


@pytest_asyncio.fixture(scope="session")
async def eval_worker_session_maker(test_engine) -> async_sessionmaker[AsyncSession]:
    """async_sessionmaker bound to the per-run test engine."""
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest_asyncio.fixture(scope="session", autouse=False)
async def eval_worker_test_user(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
) -> int:
    """Ensure test user _TEST_USER_ID exists in the test DB. Returns user_id."""
    from app.models.user import User

    async with eval_worker_session_maker() as session:
        result = await session.execute(select(User).where(User.id == _TEST_USER_ID))
        if result.unique().scalar_one_or_none() is None:
            session.add(
                User(
                    id=_TEST_USER_ID,
                    email=f"eval-worker-test-{_TEST_USER_ID}@example.com",
                    hashed_password="fakehash",
                    is_active=True,
                    is_superuser=False,
                    is_verified=True,
                )
            )
            await session.commit()
    return _TEST_USER_ID


# ─── DB helpers ───────────────────────────────────────────────────────────────


_EVALS_NOW: datetime = datetime.now(timezone.utc)
"""Default evals_completed_at value — module-load-time now(), matching legacy behavior."""


async def _insert_game(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    pgn: str = _TWO_MOVE_PGN,
    *,
    evals_completed_at: datetime | None = _EVALS_NOW,
    full_evals_completed_at: datetime | None = None,
    lichess_evals_at: datetime | None = None,
    full_eval_attempts: int = 0,
) -> int:
    """Insert a Game row and commit. Returns game_id.

    By default evals_completed_at is set to now() so the game is NOT in the
    entry-ply pending queue (preserves pre-Phase-123 test behavior).
    Pass evals_completed_at=None to insert a pending entry-ply game
    (evals_completed_at IS NULL = unclaimed by the entry-eval drain).
    """
    from app.models.game import Game

    async with session_maker() as session:
        g = Game(
            user_id=user_id,
            platform="chess.com",
            platform_game_id=f"eval-worker-{uuid.uuid4().hex}",
            pgn=pgn,
            result="1-0",
            user_color="white",
            rated=True,
            is_computer_game=False,
            evals_completed_at=evals_completed_at,
            full_evals_completed_at=full_evals_completed_at,
            lichess_evals_at=lichess_evals_at,
            full_eval_attempts=full_eval_attempts,
        )
        session.add(g)
        await session.flush()
        game_id = int(g.id)  # type: ignore[arg-type]
        await session.commit()
    return game_id


async def _insert_game_positions(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    game_id: int,
    rows: list[dict[str, Any]],
) -> None:
    """Insert GamePosition rows for a game and commit.

    Each dict: {"ply": int, "full_hash": int, "eval_cp": int|None, "eval_mate": int|None,
                "phase": int (optional, default 0), "best_move": str|None (optional,
                the row's OWN un-shifted best_move — tier-4b tests)}.

    For entry-ply target collection, at least one row needs phase=1 (midgame) to produce
    a middlegame_entry target. Pass phase=1 in the row dict when needed.
    """
    from app.models.game_position import GamePosition

    async with session_maker() as session:
        for r in rows:
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=r["ply"],
                    full_hash=r["full_hash"],
                    white_hash=0,
                    black_hash=0,
                    move_san=r.get("move_san"),
                    phase=r.get("phase", 0),
                    endgame_class=None,
                    eval_cp=r.get("eval_cp"),
                    eval_mate=r.get("eval_mate"),
                    best_move=r.get("best_move"),
                )
            )
        await session.commit()


async def _get_game_position(
    session_maker: async_sessionmaker[AsyncSession],
    game_id: int,
    ply: int,
) -> dict[str, Any] | None:
    """Fetch a GamePosition row. Returns a dict with eval_cp/eval_mate or None."""
    from app.models.game_position import GamePosition

    async with session_maker() as session:
        result = await session.execute(
            select(GamePosition).where(
                GamePosition.game_id == game_id,
                GamePosition.ply == ply,
            )
        )
        gp = result.scalar_one_or_none()
        if gp is None:
            return None
        return {
            "ply": gp.ply,
            "eval_cp": gp.eval_cp,
            "eval_mate": gp.eval_mate,
            "best_move": gp.best_move,
            "pv": gp.pv,
        }


async def _get_game_full_evals_completed_at(
    session_maker: async_sessionmaker[AsyncSession],
    game_id: int,
) -> datetime | None:
    """Fetch Game.full_evals_completed_at."""
    from app.models.game import Game

    async with session_maker() as session:
        result = await session.execute(
            select(Game.full_evals_completed_at).where(Game.id == game_id)
        )
        return result.scalar_one_or_none()


async def _get_game_evals_completed_at(
    session_maker: async_sessionmaker[AsyncSession],
    game_id: int,
) -> datetime | None:
    """Fetch Game.evals_completed_at (entry-ply completion stamp)."""
    from app.models.game import Game

    async with session_maker() as session:
        result = await session.execute(select(Game.evals_completed_at).where(Game.id == game_id))
        return result.scalar_one_or_none()


async def _get_game_entry_eval_leased_by(
    session_maker: async_sessionmaker[AsyncSession],
    game_id: int,
) -> str | None:
    """Fetch Game.entry_eval_leased_by."""
    from app.models.game import Game

    async with session_maker() as session:
        result = await session.execute(select(Game.entry_eval_leased_by).where(Game.id == game_id))
        return result.scalar_one_or_none()


async def _get_game_best_moves_completed_at(
    session_maker: async_sessionmaker[AsyncSession],
    game_id: int,
) -> datetime | None:
    """Fetch Game.best_moves_completed_at (tier-4b completion stamp)."""
    from app.models.game import Game

    async with session_maker() as session:
        result = await session.execute(
            select(Game.best_moves_completed_at).where(Game.id == game_id)
        )
        return result.scalar_one_or_none()


async def _count_game_best_moves(
    session_maker: async_sessionmaker[AsyncSession],
    game_id: int,
) -> int:
    """Count game_best_moves rows for a game (tier-4b)."""
    from app.models.game_best_move import GameBestMove

    async with session_maker() as session:
        result = await session.execute(
            select(func.count()).select_from(GameBestMove).where(GameBestMove.game_id == game_id)
        )
        return result.scalar_one() or 0


async def _get_best_cp_by_ply(
    session_maker: async_sessionmaker[AsyncSession],
    game_id: int,
) -> dict[int, int | None]:
    """Return {ply: best_cp} for a game's game_best_moves rows."""
    from app.models.game_best_move import GameBestMove

    async with session_maker() as session:
        rows = await session.execute(
            select(GameBestMove.ply, GameBestMove.best_cp).where(GameBestMove.game_id == game_id)
        )
        return {ply: best_cp for ply, best_cp in rows.all()}


async def _delete_games(
    session_maker: async_sessionmaker[AsyncSession],
    game_ids: list[int],
) -> None:
    """Delete games by ID (cascades to game_positions)."""
    from app.models.game import Game

    if not game_ids:
        return
    async with session_maker() as session:
        await session.execute(delete(Game).where(Game.id.in_(game_ids)))
        await session.commit()


# httpx's ASGITransport default client address — what request.client.host, and
# therefore the heartbeat/log `last_ip`, resolves to under _make_client().
_DEFAULT_CLIENT_ADDR: tuple[str, int] = ("127.0.0.1", 123)

# The Path-C cap message prefix, asserted by
# test_atomic_submit_holed_batch_at_cap_stamps_with_log_warning. 260803: this lane
# no longer Sentry-captures the cap path (it fired ~30x/hour for an expected
# outcome — FLAWCHESS-8B noise); the same facts go to logger.warning instead.
_PATH_C_CAP_MESSAGE: str = (
    "atomic-submit: stamping complete after MAX_EVAL_ATTEMPTS with residual holes"
)
_PATH_C_WORKER_ID: str = "w-path-c"

# The per-flaw Maia columns kept after 250 D-11 (the played probability), asserted NULL/non-NULL
# by the Maia hook tests below.
_MAIA_FLAW_COLUMNS: tuple[str, ...] = ("maia_played_prob",)


def _make_client() -> httpx.AsyncClient:
    """Return an httpx AsyncClient using the ASGI transport."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _patch_router_session(
    monkeypatch: pytest.MonkeyPatch,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    """Patch session makers for the eval remote router, eval drain, and eval apply services.

    The router's own sessions (probe, claim, read) use async_session_maker imported
    into the router module. The entry-ply endpoints also call _load_pgns_for_games and
    _collect_eval_targets_from_db which open sessions via eval_drain.async_session_maker,
    so that module binding must also be redirected to the test DB. Several
    shared-write-path primitives (_derive_atomic_sentinel_lines, _build_flaw_multipv2_blobs,
    _build_flaw_blob_lease_positions, apply_full_eval's helpers) moved to eval_apply.py and
    open their OWN internal sessions there, so that module binding must be redirected too.
    """
    import app.routers.eval_remote as eval_remote_module
    import app.services.eval_apply as eval_apply_module
    import app.services.eval_drain as eval_drain_module

    monkeypatch.setattr(eval_remote_module, "async_session_maker", session_maker)
    monkeypatch.setattr(eval_drain_module, "async_session_maker", session_maker)
    monkeypatch.setattr(eval_apply_module, "async_session_maker", session_maker)


# ─── Tier-1 claiming: helpers ─────────────────────────────────────────────────


async def _get_eval_job(
    session_maker: async_sessionmaker[AsyncSession],
    job_id: int,
) -> dict[str, Any] | None:
    """Fetch an eval_jobs row by id. Returns a dict with status/completed_at or None."""
    from app.models.eval_jobs import EvalJob

    async with session_maker() as session:
        result = await session.execute(select(EvalJob).where(EvalJob.id == job_id))
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return {
            "id": row.id,
            "status": row.status,
            "completed_at": row.completed_at,
            "leased_by": row.leased_by,
        }


async def _seed_eval_job(
    session_maker: async_sessionmaker[AsyncSession],
    game_id: int,
    user_id: int,
    *,
    status: str = "leased",
) -> int:
    """Insert an eval_jobs row with the given status. Returns the new job_id."""
    from app.models.eval_jobs import EvalJob, TIER_EXPLICIT

    async with session_maker() as session:
        job = EvalJob(
            tier=TIER_EXPLICIT,
            user_id=user_id,
            game_id=game_id,
            status=status,
        )
        session.add(job)
        await session.flush()
        job_id = int(job.id)  # type: ignore[arg-type]
        await session.commit()
    return job_id


def test_default_idle_sleep_is_one_second() -> None:
    """DEFAULT_IDLE_SLEEP constant must be 1.0.

    Only the empty-queue / 204 path sleeps; the busy path is a tight loop. This
    constant controls idle-pickup latency for every lane.
    """
    import scripts.remote_eval_worker as remote_eval_worker

    assert remote_eval_worker.DEFAULT_IDLE_SLEEP == 1.0, (
        f"DEFAULT_IDLE_SLEEP must be 1.0, got {remote_eval_worker.DEFAULT_IDLE_SLEEP}"
    )


# ─── Lease-claim tests ─────────────────────────────────────────────
# _claim_entry_eval_games SKIP-LOCKED LIFO correctness.
# Tests: partition (disjoint), LIFO ordering, TTL reclaim + future-lease exclusion,
# leased_by population.  All four drive the helper directly (no HTTP needed).


@pytest.mark.asyncio
async def test_lease_partition(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Two sequential claims with different worker IDs return disjoint game ID sets.

    Inserts ENTRY_LEASE_BATCH_SIZE + 5 pending games (evals_completed_at=None) so
    both claims get a non-empty result, then asserts no overlap.  Sequential calls
    suffice because the first claim stamps entry_eval_lease_expiry in the future,
    making those rows invisible to the second claim's predicate — same partition
    guarantee as concurrent SKIP LOCKED.
    """
    from app.services.eval_drain import ENTRY_LEASE_BATCH_SIZE, _claim_entry_eval_games

    n_games = ENTRY_LEASE_BATCH_SIZE + 5
    game_ids: list[int] = []
    for _ in range(n_games):
        gid = await _insert_game(
            eval_worker_session_maker, eval_worker_test_user, evals_completed_at=None
        )
        game_ids.append(gid)

    try:
        async with eval_worker_session_maker() as session:
            first_batch = await _claim_entry_eval_games(
                session, "worker-A", ENTRY_LEASE_BATCH_SIZE, 60
            )
            await session.commit()

        async with eval_worker_session_maker() as session:
            second_batch = await _claim_entry_eval_games(
                session, "worker-B", ENTRY_LEASE_BATCH_SIZE, 60
            )
            await session.commit()

        assert len(first_batch) > 0, "first claim must return at least one game"
        assert len(second_batch) > 0, "second claim must return at least one game"
        overlap = set(first_batch) & set(second_batch)
        assert overlap == set(), (
            f"Claims must be disjoint (SKIP LOCKED partition), but overlap={overlap}"
        )
    finally:
        await _delete_games(eval_worker_session_maker, game_ids)


@pytest.mark.asyncio
async def test_lease_lifo(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """The claim returns the highest IDs first (LIFO: newest import first, ORDER BY id DESC).

    Inserts 5 pending games sequentially (auto-increment IDs are monotonically
    increasing), then claims 3 of them.  The returned IDs must be the 3 largest
    (most recently inserted), confirming ORDER BY id DESC.
    """
    from app.services.eval_drain import _claim_entry_eval_games

    game_ids: list[int] = []
    for _ in range(5):
        gid = await _insert_game(
            eval_worker_session_maker, eval_worker_test_user, evals_completed_at=None
        )
        game_ids.append(gid)

    try:
        async with eval_worker_session_maker() as session:
            claimed = await _claim_entry_eval_games(session, "worker-lifo", 3, 60)
            await session.commit()

        assert len(claimed) == 3, f"Expected 3 claimed games, got {len(claimed)}"
        # The 3 highest IDs from the 5 inserted must be the ones claimed.
        top3 = sorted(game_ids)[-3:]
        assert sorted(claimed) == sorted(top3), (
            f"LIFO claim must return the 3 newest games (ids {top3}), got {sorted(claimed)}"
        )
    finally:
        await _delete_games(eval_worker_session_maker, game_ids)


# Planner settings that leave Postgres a nested loop that rescans the claim's candidate subquery
# per outer row, the plan a small or never-analyzed games table can pick on its own.
_RESCAN_PLAN_SETTINGS: tuple[str, ...] = (
    "enable_hashjoin",
    "enable_mergejoin",
    "enable_hashagg",
    "enable_sort",
    "enable_material",
    "enable_memoize",
)


@pytest.mark.asyncio
async def test_claim_never_exceeds_batch_under_rescanning_plan(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """The claim returns at most batch_size games whatever join plan Postgres picks.

    Regression: the candidate SELECT sat directly in the UPDATE's `id IN (...)`. A nested-loop
    semi join rescans it per outer row, and each rescan skips the rows this same UPDATE already
    changed, so LIMIT applied per rescan and the claim took extra games (test_lease_lifo flaked
    with 4 of 3, depending on table statistics and heap order).
    """
    from app.services.eval_drain import _claim_entry_eval_games

    game_ids: list[int] = []
    for _ in range(8):
        game_ids.append(
            await _insert_game(
                eval_worker_session_maker, eval_worker_test_user, evals_completed_at=None
            )
        )

    try:
        # Rewrite the rows newest first in one transaction, so the heap order the outer scan
        # follows starts with the rows the claim takes first.
        async with eval_worker_session_maker() as session:
            for game_id in reversed(game_ids):
                await session.execute(
                    sa.text("UPDATE games SET pgn = pgn WHERE id = :id"), {"id": game_id}
                )
            await session.commit()

        async with eval_worker_session_maker() as session:
            for setting in _RESCAN_PLAN_SETTINGS:
                await session.execute(sa.text(f"SET LOCAL {setting} = off"))
            claimed = await _claim_entry_eval_games(session, "worker-rescan", 3, 60)
            await session.commit()

        assert sorted(claimed) == sorted(game_ids)[-3:], (
            f"expected exactly the 3 newest games, got {sorted(claimed)} of {sorted(game_ids)}"
        )
    finally:
        await _delete_games(eval_worker_session_maker, game_ids)


@pytest.mark.asyncio
async def test_lease_reclaim(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Past-expiry lease is reclaimable; future-expiry lease is NOT returned.

    1. Insert two pending games.
    2. Manually set game A's lease to the past (expired) and game B's to the future.
    3. Assert only game A is returned by a new claim (TTL reclaim); game B is skipped.
    """
    from app.services.eval_drain import _claim_entry_eval_games

    # Expired lease: entry_eval_lease_expiry 10 minutes in the past.
    game_expired = await _insert_game(
        eval_worker_session_maker, eval_worker_test_user, evals_completed_at=None
    )
    # Active (future) lease: entry_eval_lease_expiry 60 seconds from now.
    game_active = await _insert_game(
        eval_worker_session_maker, eval_worker_test_user, evals_completed_at=None
    )

    try:
        now = datetime.now(timezone.utc)
        async with eval_worker_session_maker() as session:
            await session.execute(
                sa.text("""
                    UPDATE games
                    SET entry_eval_lease_expiry = :past_ts,
                        entry_eval_leased_by = 'old-worker'
                    WHERE id = :gid
                """),
                {"past_ts": now - timedelta(minutes=10), "gid": game_expired},
            )
            await session.execute(
                sa.text("""
                    UPDATE games
                    SET entry_eval_lease_expiry = :future_ts,
                        entry_eval_leased_by = 'active-worker'
                    WHERE id = :gid
                """),
                {"future_ts": now + timedelta(seconds=60), "gid": game_active},
            )
            await session.commit()

        async with eval_worker_session_maker() as session:
            claimed = await _claim_entry_eval_games(session, "reclaimer", 10, 30)
            await session.commit()

        assert game_expired in claimed, f"Expired lease (game {game_expired}) must be reclaimable"
        assert game_active not in claimed, (
            f"Active future lease (game {game_active}) must NOT be reclaimable"
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_expired, game_active])


@pytest.mark.asyncio
async def test_leased_by_set(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """After a claim, the leased games' entry_eval_leased_by equals the worker_id passed."""
    from app.services.eval_drain import _claim_entry_eval_games

    game_id = await _insert_game(
        eval_worker_session_maker, eval_worker_test_user, evals_completed_at=None
    )
    worker_id = "tst-worker"

    try:
        async with eval_worker_session_maker() as session:
            claimed = await _claim_entry_eval_games(session, worker_id, 10, 30)
            await session.commit()

        assert game_id in claimed, f"Game {game_id} must appear in the claimed set"

        async with eval_worker_session_maker() as session:
            from app.models.game import Game

            result = await session.execute(
                select(Game.entry_eval_leased_by).where(Game.id == game_id)
            )
            leased_by = result.scalar_one()

        assert leased_by == worker_id, (
            f"entry_eval_leased_by must equal worker_id '{worker_id}', got {leased_by!r}"
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])


# ─── Entry-lease HTTP endpoint tests ────────────────────────────────
# Tests for POST /eval/remote/entry-lease and /entry-submit.


@pytest.mark.asyncio
async def test_entry_lease_auth_missing_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing operator token → 403 (fail-closed)."""
    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", "")
    async with _make_client() as client:
        response = await client.post(_ENTRY_LEASE_URL)
    assert response.status_code == 403, f"Expected 403, got {response.status_code}: {response.text}"


@pytest.mark.asyncio
async def test_entry_lease_auth_wrong_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wrong operator token → 401."""
    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    async with _make_client() as client:
        response = await client.post(_ENTRY_LEASE_URL, headers={"X-Operator-Token": "wrong-token"})
    assert response.status_code == 401, f"Expected 401, got {response.status_code}: {response.text}"


@pytest.mark.asyncio
async def test_entry_lease_gate_below_threshold(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Backlog exactly THRESHOLD-1 pending games → 204 (backlog gate).

    The existence probe fires at OFFSET = THRESHOLD - 1 (0-indexed). With exactly
    THRESHOLD-1 games, the probe returns no row → 204 (too shallow for remote workers).
    """
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    # Insert exactly THRESHOLD-1 pending games.
    n_games = ENTRY_LEASE_BACKLOG_THRESHOLD - 1
    game_ids: list[int] = []
    for _ in range(n_games):
        gid = await _insert_game(
            eval_worker_session_maker, eval_worker_test_user, evals_completed_at=None
        )
        game_ids.append(gid)

    try:
        async with _make_client() as client:
            response = await client.post(
                _ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN}
            )
        assert response.status_code == 204, (
            f"Expected 204 (backlog below threshold), got {response.status_code}: {response.text}"
        )
    finally:
        await _delete_games(eval_worker_session_maker, game_ids)


@pytest.mark.asyncio
async def test_entry_lease_gate_at_threshold(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Backlog exactly THRESHOLD pending games → 200 (backlog gate boundary).

    The 300th row is at OFFSET 299 (0-indexed). With exactly THRESHOLD games,
    the probe finds a row → gate passes → workers get a batch.
    """
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    # Insert exactly THRESHOLD pending games.
    n_games = ENTRY_LEASE_BACKLOG_THRESHOLD
    game_ids: list[int] = []
    for _ in range(n_games):
        gid = await _insert_game(
            eval_worker_session_maker, eval_worker_test_user, evals_completed_at=None
        )
        game_ids.append(gid)

    try:
        async with _make_client() as client:
            response = await client.post(
                _ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN}
            )
        # 200 = gate passed (batch leased); 204 would mean gate blocked (off-by-one bug).
        assert response.status_code == 200, (
            f"Expected 200 (backlog at threshold), got {response.status_code}: {response.text}"
        )
        body = response.json()
        assert "positions" in body, f"Response must have 'positions' key: {body}"
        # The response may have 0 positions if games have no entry targets (no game_positions).
        # The key assertion is that the gate passed (200), not that positions is non-empty.
    finally:
        await _delete_games(eval_worker_session_maker, game_ids)


@pytest.mark.asyncio
async def test_entry_lease_returns_positions(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """With ≥ threshold pending games (with game_positions), entry-lease returns positions.

    Seeds THRESHOLD pending games + game_positions rows to produce real entry targets.
    Asserts the response has non-empty positions with {game_id, ply, fen} structure.
    """
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    game_ids: list[int] = []

    # Pad to reach threshold first (these get lower IDs, so LIFO skips them in first batch).
    for _ in range(ENTRY_LEASE_BACKLOG_THRESHOLD - 1):
        gid = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
        game_ids.append(gid)

    # Insert our game with game_positions LAST so it gets the highest ID and
    # is picked first by the LIFO (id DESC) claim.
    game_with_positions = await _insert_game(
        eval_worker_session_maker, user_id, evals_completed_at=None
    )
    game_ids.append(game_with_positions)
    # phase=1 (midgame) on ply 0 produces a middlegame_entry target for _collect_target_specs.
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_with_positions,
        [
            {
                "ply": ply,
                "full_hash": 9000 + ply,
                "phase": _entry_fixture_phase(ply),
                "eval_cp": None,
                "eval_mate": None,
            }
            for ply in range(4)
        ],
    )

    try:
        async with _make_client() as client:
            response = await client.post(
                _ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN}
            )
        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}: {response.text}"
        )
        body = response.json()
        assert "positions" in body
        assert "leased_at" in body
        positions = body["positions"]
        assert len(positions) > 0, "positions must be non-empty (game has game_positions rows)"
        for pos in positions:
            assert "game_id" in pos and isinstance(pos["game_id"], int)
            assert "ply" in pos and isinstance(pos["ply"], int) and pos["ply"] >= 0
            assert "fen" in pos and pos["fen"], f"position at ply {pos['ply']} has empty FEN"
            # Entry-ply schema: NO is_terminal field (unlike full-ply LeasePosition)
            assert "is_terminal" not in pos, (
                "Entry-ply positions must not have is_terminal (depth-15, no best_move/pv)"
            )
    finally:
        await _delete_games(eval_worker_session_maker, game_ids)


# ─── Entry-ply lane selection gate ──────
# The fifth lottery lane. Mirrors
# tests/services/test_eval_queue.py::TestBenchmarkSelectionGate's byte-identity +
# narrowing + empty-table pattern, applied to the entry-ply probe
# (_entry_lease_backlog_probe_sql) and canonical claim (_entry_claim_sql).

# Frozen baselines of the ungated builders -- captured from app/routers/eval_remote.py and
# app/services/eval_entry.py via `git show` before the gate was added, never copy-pasted
# from the post-change builder output. Direct `==` comparisons only:
# an empty _selection_gate_clause()-equivalent that renders as a stray space,
# a newline, or a bare truthy conjunct rather than nothing at all must fail
# these, not merely a "looks equivalent" whitespace-normalized check.
# The claim baseline was re-frozen on 2026-11-24, when the candidate SELECT moved into a
# MATERIALIZED CTE (see test_claim_never_exceeds_batch_under_rescanning_plan).
_FROZEN_ENTRY_CLAIM_SQL: str = (
    "\n            WITH candidate AS MATERIALIZED (\n"
    "                SELECT id FROM games\n"
    "                WHERE evals_completed_at IS NULL\n"
    "                  AND (entry_eval_lease_expiry IS NULL OR entry_eval_lease_expiry < now())\n"
    "                ORDER BY id DESC\n"
    "                LIMIT :batch\n"
    "                FOR UPDATE SKIP LOCKED\n"
    "            )\n"
    "            UPDATE games\n"
    "            SET entry_eval_lease_expiry = now() + (:ttl || ' seconds')::interval,\n"
    "                entry_eval_leased_by = :worker_id\n"
    "            WHERE id IN (SELECT id FROM candidate)\n"
    "            RETURNING id\n"
    "        "
)
_FROZEN_ENTRY_LEASE_BACKLOG_PROBE_SQL: str = (
    "\n                SELECT 1 FROM games\n"
    "                WHERE evals_completed_at IS NULL\n"
    "                  AND (entry_eval_lease_expiry IS NULL OR entry_eval_lease_expiry < now())\n"
    "                ORDER BY id DESC\n"
    "                LIMIT 1 OFFSET :offset\n"
    "            "
)


async def _create_benchmark_selection_table(test_engine: object) -> None:
    """Create the benchmark_selection table in the test DB if it doesn't exist yet.

    Mirrors tests/services/test_eval_queue.py::test_benchmark_selection_gate_on_narrows_tier3's
    targeted create_all (benchmark-only tables stay out of the canonical
    Alembic chain, so the test DB never has this table unless a test creates it).
    """
    from typing import cast

    from sqlalchemy import Table
    from sqlalchemy.ext.asyncio import AsyncEngine

    from app.models.benchmark_selection import BenchmarkSelection

    engine = cast(AsyncEngine, test_engine)
    bench_table = cast(Table, BenchmarkSelection.__table__)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync_conn: BenchmarkSelection.metadata.create_all(
                sync_conn, tables=[bench_table], checkfirst=True
            )
        )


class TestEntryLeaseSelectionGate:
    """Selection gating for the entry-ply lane: the fifth lottery
    lane, gated in lock-step at its probe (_entry_lease_backlog_probe_sql) and
    its canonical claim (_entry_claim_sql), shared by /entry-lease and the
    in-process server-pool drain (_pick_pending_game_ids)."""

    async def test_entry_lease_gate_on_narrows_to_selection(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
        test_engine: object,
    ) -> None:
        """Gate on, one benchmark_selection row among otherwise-claimable pending
        games: /entry-lease stamps entry_eval_leased_by on the selected game
        only — the unselected pending game is never leased.

        The real ENTRY_LEASE_BACKLOG_THRESHOLD (300) is itself part of the
        gated predicate once the gate is on (the probe and the claim share
        the identical WHERE) — so the probe's existence check would
        need 300 SELECTED rows to pass at the production threshold. That
        depth requirement is already covered by test_entry_lease_gate_at_threshold
        / test_entry_lease_gate_below_threshold above; this test's job is
        narrowly to prove the SELECTION narrowing, so it patches the threshold
        down to 1 rather than paying for 300 BenchmarkSelection inserts to
        re-prove a boundary this test isn't about.
        """
        import app.routers.eval_remote as eval_remote_module
        from app.models.benchmark_selection import BenchmarkSelection

        await _create_benchmark_selection_table(test_engine)

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_remote_module, "ENTRY_LEASE_BACKLOG_THRESHOLD", 1)

        user_id = eval_worker_test_user
        unselected_game = await _insert_game(
            eval_worker_session_maker, user_id, evals_completed_at=None
        )
        selected_game = await _insert_game(
            eval_worker_session_maker, user_id, evals_completed_at=None
        )
        game_ids = [unselected_game, selected_game]

        async with eval_worker_session_maker() as session:
            session.add(
                BenchmarkSelection(
                    game_id=selected_game,
                    user_id=user_id,
                    tc_tranche="blitz",
                    lichess_arm=False,
                    # Armed: this fixture asserts a SELECTED game IS claimable.
                    # The unarmed case has its own test below.
                    armed=True,
                )
            )
            await session.commit()

        monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", True)

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN}
                )
            assert response.status_code == 200, (
                f"Expected 200 (selected game claimable), got {response.status_code}: "
                f"{response.text}"
            )
            selected_leased_by = await _get_game_entry_eval_leased_by(
                eval_worker_session_maker, selected_game
            )
            unselected_leased_by = await _get_game_entry_eval_leased_by(
                eval_worker_session_maker, unselected_game
            )
            assert selected_leased_by is not None, "the selected game must be leased"
            assert unselected_leased_by is None, "the unselected game must never be leased"
        finally:
            monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", False)
            async with eval_worker_session_maker() as session:
                await session.execute(
                    delete(BenchmarkSelection).where(BenchmarkSelection.game_id == selected_game)
                )
                await session.commit()
            await _delete_games(eval_worker_session_maker, game_ids)

    async def test_entry_lease_backlog_probe_sql_byte_identical_gate_off(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate off, _entry_lease_backlog_probe_sql() is byte-identical (direct
        `==`) to the pre-gate inline literal.

        What breaks this: an empty selection_gate_clause() rendering as a
        trailing space, a stray newline, or a bare truthy conjunct (e.g.
        "AND TRUE") appended to the WHERE clause instead of nothing at all.
        """
        from app.routers.eval_remote import _entry_lease_backlog_probe_sql

        monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", False)
        assert _entry_lease_backlog_probe_sql() == _FROZEN_ENTRY_LEASE_BACKLOG_PROBE_SQL, (
            "the entry-lease backlog probe SQL must stay byte-identical to the "
            "pre-212-07 baseline when the gate is off"
        )

    async def test_entry_claim_sql_byte_identical_gate_off(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate off, _entry_claim_sql() is byte-identical (direct `==`) to the
        pre-gate inline literal.

        What breaks this: an empty selection_gate_clause() rendering as a
        trailing space, a stray newline, or a bare truthy conjunct (e.g.
        "AND TRUE") appended to the candidate subquery's WHERE instead of
        nothing at all.
        """
        from app.services.eval_entry import _entry_claim_sql

        monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", False)
        assert _entry_claim_sql() == _FROZEN_ENTRY_CLAIM_SQL, (
            "the entry-ply claim SQL must stay byte-identical to the "
            "pre-212-07 baseline when the gate is off"
        )

    async def test_entry_probe_and_claim_predicates_stay_in_lockstep(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate on: the selection fragment appears in BOTH builders' output, and
        the shared lease-expiry predicate line is present in both.

        Regression net: a future edit that gates one of the two
        (probe, claim) and not the other would let the probe pass while the
        claim returns nothing, burning a claim transaction per worker cycle
        near the tail of the backlog.
        """
        from app.routers.eval_remote import _entry_lease_backlog_probe_sql
        from app.services.eval_entry import _entry_claim_sql

        monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", True)
        try:
            probe_sql = _entry_lease_backlog_probe_sql()
            claim_sql = _entry_claim_sql()

            selection_fragment = (
                "EXISTS (SELECT 1 FROM benchmark_selection bs"
                " WHERE bs.game_id = games.id AND bs.armed)"
            )
            assert selection_fragment in probe_sql, "probe must carry the selection fragment"
            assert selection_fragment in claim_sql, "claim must carry the selection fragment"

            shared_predicate = (
                "(entry_eval_lease_expiry IS NULL OR entry_eval_lease_expiry < now())"
            )
            assert shared_predicate in probe_sql
            assert shared_predicate in claim_sql
        finally:
            monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", False)

    async def test_entry_lease_gate_on_empty_selection_returns_204(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
        test_engine: object,
    ) -> None:
        """Gate on, benchmark_selection created but empty, pending backlog well
        past ENTRY_LEASE_BACKLOG_THRESHOLD: /entry-lease returns 204 rather than
        an ungated fallthrough to the wider backlog."""
        from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

        await _create_benchmark_selection_table(test_engine)

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_ids: list[int] = []
        for _ in range(ENTRY_LEASE_BACKLOG_THRESHOLD):
            gid = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
            game_ids.append(gid)

        monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", True)
        try:
            async with _make_client() as client:
                response = await client.post(
                    _ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN}
                )
            assert response.status_code == 204, (
                f"Expected 204 (no selected game in a deep-but-empty-selection "
                f"backlog), got {response.status_code}: {response.text}"
            )
            for gid in game_ids:
                leased_by = await _get_game_entry_eval_leased_by(eval_worker_session_maker, gid)
                assert leased_by is None, f"game {gid} must never be leased with an empty selection"
        finally:
            monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", False)
            await _delete_games(eval_worker_session_maker, game_ids)

    async def test_claim_entry_eval_games_gate_on_skips_unselected(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
        test_engine: object,
    ) -> None:
        """Gate on, calling _claim_entry_eval_games directly against a session:
        only the selected game id comes back."""
        from app.models.benchmark_selection import BenchmarkSelection
        from app.services.eval_entry import _claim_entry_eval_games

        await _create_benchmark_selection_table(test_engine)

        user_id = eval_worker_test_user
        unselected_game = await _insert_game(
            eval_worker_session_maker, user_id, evals_completed_at=None
        )
        selected_game = await _insert_game(
            eval_worker_session_maker, user_id, evals_completed_at=None
        )
        game_ids = [unselected_game, selected_game]

        async with eval_worker_session_maker() as session:
            session.add(
                BenchmarkSelection(
                    game_id=selected_game,
                    user_id=user_id,
                    tc_tranche="blitz",
                    lichess_arm=False,
                    # Armed: this fixture asserts a SELECTED game IS claimable.
                    # The unarmed case has its own test below.
                    armed=True,
                )
            )
            await session.commit()

        monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", True)
        try:
            async with eval_worker_session_maker() as session:
                claimed = await _claim_entry_eval_games(session, "test-claim", 50, 20)
                await session.commit()
            assert claimed == [selected_game], (
                f"gate-on direct claim must return only the selected game "
                f"{selected_game}, got {claimed}"
            )
        finally:
            monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", False)
            async with eval_worker_session_maker() as session:
                await session.execute(
                    delete(BenchmarkSelection).where(BenchmarkSelection.game_id == selected_game)
                )
                await session.commit()
            await _delete_games(eval_worker_session_maker, game_ids)

    async def test_pick_pending_game_ids_gate_on_skips_unselected(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
        test_engine: object,
    ) -> None:
        """Gate on, exercising _pick_pending_game_ids (the in-process
        server-pool drain's picker, app/services/eval_drain.py) with the router
        session patched: only selected ids are returned.

        This pins the in-process consumer that is mandatory on the
        benchmark instance — without it, a future refactor giving the
        server-pool drain its own claim would silently reopen the leak on the
        one instance where automatic draining is mandatory.
        """
        from app.models.benchmark_selection import BenchmarkSelection
        from app.services.eval_drain import _pick_pending_game_ids

        await _create_benchmark_selection_table(test_engine)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        unselected_game = await _insert_game(
            eval_worker_session_maker, user_id, evals_completed_at=None
        )
        selected_game = await _insert_game(
            eval_worker_session_maker, user_id, evals_completed_at=None
        )
        game_ids = [unselected_game, selected_game]

        async with eval_worker_session_maker() as session:
            session.add(
                BenchmarkSelection(
                    game_id=selected_game,
                    user_id=user_id,
                    tc_tranche="blitz",
                    lichess_arm=False,
                    # Armed: this fixture asserts a SELECTED game IS claimable.
                    # The unarmed case has its own test below.
                    armed=True,
                )
            )
            await session.commit()

        monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", True)
        try:
            picked = await _pick_pending_game_ids(limit=50)
            assert picked == [selected_game], (
                f"gate-on _pick_pending_game_ids must return only the selected "
                f"game {selected_game}, got {picked}"
            )
        finally:
            monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", False)
            async with eval_worker_session_maker() as session:
                await session.execute(
                    delete(BenchmarkSelection).where(BenchmarkSelection.game_id == selected_game)
                )
                await session.commit()
            await _delete_games(eval_worker_session_maker, game_ids)

    async def test_pick_pending_game_ids_gate_on_skips_UNARMED_selected(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
        test_engine: object,
    ) -> None:
        """A SELECTED but UNARMED game must not be claimable.

        This is the half of the invariant its sibling above does not cover.
        Every other gate test asserts that selected games ARE returned, so
        deleting `AND bs.armed` from BENCHMARK_SELECTION_GATE_SQL_TEMPLATE
        would leave all of them green while silently reopening the window this
        column exists to close: `select` publishes rows to the gate instantly,
        `snapshot` protects them minutes later, and anything claimed in
        between has its original lichess evals overwritten with no recovery
        path (see the `armed` docstring in app/models/benchmark_selection.py).

        Two rows, identical but for `armed`, so the assertion isolates that
        column and nothing else.
        """
        from app.models.benchmark_selection import BenchmarkSelection
        from app.services.eval_drain import _pick_pending_game_ids

        await _create_benchmark_selection_table(test_engine)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        unarmed_game = await _insert_game(
            eval_worker_session_maker, user_id, evals_completed_at=None
        )
        armed_game = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
        game_ids = [unarmed_game, armed_game]

        async with eval_worker_session_maker() as session:
            session.add(
                BenchmarkSelection(
                    game_id=unarmed_game,
                    user_id=user_id,
                    tc_tranche="blitz",
                    lichess_arm=False,
                    armed=False,
                )
            )
            session.add(
                BenchmarkSelection(
                    game_id=armed_game,
                    user_id=user_id,
                    tc_tranche="blitz",
                    lichess_arm=False,
                    armed=True,
                )
            )
            await session.commit()

        monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", True)
        try:
            picked = await _pick_pending_game_ids(limit=50)
            assert picked == [armed_game], (
                f"gate-on must return ONLY the armed game {armed_game}; the unarmed "
                f"game {unarmed_game} is selected but not yet snapshot-protected. Got {picked}"
            )
        finally:
            monkeypatch.setattr(settings, "BENCHMARK_SELECTION_GATE_ENABLED", False)
            async with eval_worker_session_maker() as session:
                await session.execute(
                    delete(BenchmarkSelection).where(BenchmarkSelection.game_id.in_(game_ids))
                )
                await session.commit()
            await _delete_games(eval_worker_session_maker, game_ids)


@pytest.mark.asyncio
async def test_entry_submit_auth_missing_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing operator token → 403."""
    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", "")
    payload = {"sf_version": "Stockfish 18", "evals": []}
    async with _make_client() as client:
        response = await client.post(_ENTRY_SUBMIT_URL, json=payload)
    assert response.status_code == 403, f"Expected 403, got {response.status_code}: {response.text}"


@pytest.mark.asyncio
async def test_entry_submit_sf_version_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """EXPECTED_SF_VERSION set, wrong version in body → 422."""
    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "Stockfish 18")
    payload = {"sf_version": "Stockfish 17", "evals": []}
    async with _make_client() as client:
        response = await client.post(
            _ENTRY_SUBMIT_URL,
            json=payload,
            headers={"X-Operator-Token": _TEST_TOKEN},
        )
    assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.text}"


@pytest.mark.asyncio
async def test_entry_submit_stores_on_previous_row(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Entry-submit stores the eval of entry position P on row P-1 (Phase 281, AC-3).

    The worker submits by position ply (the eval of the FEN the lease shipped for ply P);
    the server stores it on row P-1, the post-move convention of every other writer, and
    leaves row P untouched. Before Phase 281 it stored it on row P.

    For _TWO_MOVE_PGN "1. e4 e5 *" with the fixture phases: ply 1 is the middlegame entry.
    Submit eval_cp=77 at ply=1 → row 0 must store 77, row 1 must stay NULL.
    """
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user

    # Insert padding FIRST (lowest IDs) so the LIFO claim picks our game last.
    # The game with positions is inserted LAST to get the highest ID — LIFO picks it first.
    pad_ids: list[int] = []
    for _ in range(ENTRY_LEASE_BACKLOG_THRESHOLD - 1):
        gid = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
        pad_ids.append(gid)

    # Game with game_positions inserted LAST (highest ID → LIFO picks it in first batch).
    game_id = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [
            {
                "ply": ply,
                "full_hash": 10000 + ply,
                "phase": _entry_fixture_phase(ply),
                "eval_cp": None,
                "eval_mate": None,
            }
            for ply in range(4)
        ],
    )

    # First lease to discover what plies the server assigned.
    async with _make_client() as client:
        lease_resp = await client.post(_ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN})
    assert lease_resp.status_code == 200, (
        f"Expected 200 on entry-lease, got {lease_resp.status_code}: {lease_resp.text}"
    )
    positions = lease_resp.json()["positions"]
    # Find the position for our game.
    our_positions = [p for p in positions if p["game_id"] == game_id]
    assert our_positions, (
        f"Game {game_id} must appear in the leased positions. All positions: {positions}"
    )

    # Submit an eval for the first assigned ply of our game.
    target_ply = our_positions[0]["ply"]
    eval_cp_value = 77
    payload = {
        "sf_version": "Stockfish 18",
        "evals": [
            {"game_id": game_id, "ply": target_ply, "eval_cp": eval_cp_value, "eval_mate": None}
        ],
    }

    try:
        async with _make_client() as client:
            resp = await client.post(
                _ENTRY_SUBMIT_URL,
                json=payload,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 200, (
            f"Expected 200 on entry-submit, got {resp.status_code}: {resp.text}"
        )

        assert target_ply == 1, f"the middlegame entry is ply 1, got {target_ply}"
        stored = await _get_game_position(eval_worker_session_maker, game_id, ply=target_ply - 1)
        entry_row = await _get_game_position(eval_worker_session_maker, game_id, ply=target_ply)
        assert stored is not None and entry_row is not None
        assert stored["eval_cp"] == eval_cp_value, (
            f"the eval of position {target_ply} must be stored on row {target_ply - 1}, "
            f"got {stored['eval_cp']}"
        )
        assert entry_row["eval_cp"] is None, (
            f"the entry row {target_ply} itself must stay empty, got {entry_row['eval_cp']}"
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_id, *pad_ids])


@pytest.mark.asyncio
async def test_entry_submit_stamps_evals_completed_at(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """After entry-submit, evals_completed_at IS NOT NULL for the submitted game.

    The completion stamp is the permanent lease release: once stamped,
    the game exits the queue (evals_completed_at IS NULL predicate no longer matches).
    """
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    # Padding inserted FIRST (lower IDs); game with positions LAST (highest ID → LIFO).
    pad_ids: list[int] = []
    for _ in range(ENTRY_LEASE_BACKLOG_THRESHOLD - 1):
        gid = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
        pad_ids.append(gid)

    game_id = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [
            {
                "ply": ply,
                "full_hash": 11000 + ply,
                "phase": _entry_fixture_phase(ply),
                "eval_cp": None,
                "eval_mate": None,
            }
            for ply in range(4)
        ],
    )

    # Lease to get the assigned plies.
    async with _make_client() as client:
        lease_resp = await client.post(_ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN})
    assert lease_resp.status_code == 200
    our_positions = [p for p in lease_resp.json()["positions"] if p["game_id"] == game_id]

    evals = [
        {"game_id": game_id, "ply": p["ply"], "eval_cp": 50, "eval_mate": None}
        for p in our_positions
    ]
    payload = {"sf_version": "Stockfish 18", "evals": evals}

    try:
        async with _make_client() as client:
            resp = await client.post(
                _ENTRY_SUBMIT_URL,
                json=payload,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        body = resp.json()
        assert game_id in body["game_ids"], f"game_id must be in game_ids: {body}"
        assert body["stamped_count"] >= 1, f"stamped_count must be ≥1: {body}"

        # Key assertion: evals_completed_at is now set.
        completed_at = await _get_game_evals_completed_at(eval_worker_session_maker, game_id)
        assert completed_at is not None, (
            "evals_completed_at must be stamped after entry-submit "
            "(permanent lease release per D-01)"
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_id, *pad_ids])


@pytest.mark.asyncio
async def test_entry_submit_stamps_full_leased_set_including_zero_target_games(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Regression: a leased game that yields ZERO eval targets is still stamped.

    Before the fix, entry-submit stamped evals_completed_at ONLY for games present in
    the worker's submission body. A leased game with no derivable targets (e.g. an
    unreachable target ply, or — as here — a game with no game_positions rows) never
    appeared in body.evals, so it was never stamped and got re-leased every TTL cycle
    forever (re-lease livelock). The fix stamps the FULL set of games leased to this
    worker, mirroring the in-process server pool's "no permanent retry" invariant.

    Setup: BACKLOG_THRESHOLD-1 padding games with NO game_positions (zero targets) plus
    one game WITH positions. The LIFO claim leases a batch spanning padding games. We
    submit ONLY the target game's evals, then assert that a leased zero-target padding
    game also ends up stamped evals_completed_at.
    """
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    # Padding games have NO game_positions → zero eval targets at drain time.
    pad_ids: list[int] = []
    for _ in range(ENTRY_LEASE_BACKLOG_THRESHOLD - 1):
        gid = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
        pad_ids.append(gid)

    # Highest ID → LIFO picks it first; it carries the only real eval targets.
    game_id = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [
            {
                "ply": ply,
                "full_hash": 13000 + ply,
                "phase": _entry_fixture_phase(ply),
                "eval_cp": None,
                "eval_mate": None,
            }
            for ply in range(4)
        ],
    )

    async with _make_client() as client:
        lease_resp = await client.post(_ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN})
    assert lease_resp.status_code == 200, lease_resp.text

    # Find a padding game that was actually leased to this (default) worker but produced
    # no positions in the lease response — that is the zero-target game under test.
    leased_position_game_ids = {p["game_id"] for p in lease_resp.json()["positions"]}
    leased_zero_target_pad_id: int | None = None
    for pid in pad_ids:
        leased_by = await _get_game_entry_eval_leased_by(eval_worker_session_maker, pid)
        if leased_by is not None and pid not in leased_position_game_ids:
            leased_zero_target_pad_id = pid
            break
    assert leased_zero_target_pad_id is not None, (
        "Expected at least one padding game to be leased with zero target positions "
        "(LIFO claims a batch wider than the single game-with-positions)."
    )

    # Submit ONLY the target game's evals — the zero-target padding game is absent.
    our_positions = [p for p in lease_resp.json()["positions"] if p["game_id"] == game_id]
    evals = [
        {"game_id": game_id, "ply": p["ply"], "eval_cp": 42, "eval_mate": None}
        for p in our_positions
    ]
    payload = {"sf_version": "Stockfish 18", "evals": evals}

    try:
        async with _make_client() as client:
            resp = await client.post(
                _ENTRY_SUBMIT_URL,
                json=payload,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

        # Key assertion: the leased zero-target padding game (never submitted) is
        # stamped complete, so it cannot be re-leased — the livelock is broken.
        pad_completed_at = await _get_game_evals_completed_at(
            eval_worker_session_maker, leased_zero_target_pad_id
        )
        assert pad_completed_at is not None, (
            "A zero-target game leased to this worker must be stamped evals_completed_at "
            "on entry-submit even though it never appeared in the submission body "
            "(CR-01: full-leased-set stamping prevents the re-lease livelock)."
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_id, *pad_ids])


@pytest.mark.asyncio
async def test_entry_submit_excludes_expired_lease(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Entry-submit excludes a leased-but-expired game.

    Two games leased to the SAME worker_id (default X-Worker-Id-less
    "remote-worker" label) — one with a PAST entry_eval_lease_expiry, one with
    a FUTURE expiry. Only the future-expiry game may appear in the response
    game_ids / get evals_completed_at stamped; the past-expiry game must stay
    NULL (reclaimable by a fresh lease later), mirroring test_lease_reclaim's
    raw-SQL fixture style.
    """
    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    game_expired = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
    game_active = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)

    now = datetime.now(timezone.utc)
    async with eval_worker_session_maker() as session:
        await session.execute(
            sa.text("""
                UPDATE games
                SET entry_eval_lease_expiry = :past_ts,
                    entry_eval_leased_by = 'remote-worker'
                WHERE id = :gid
            """),
            {"past_ts": now - timedelta(minutes=10), "gid": game_expired},
        )
        await session.execute(
            sa.text("""
                UPDATE games
                SET entry_eval_lease_expiry = :future_ts,
                    entry_eval_leased_by = 'remote-worker'
                WHERE id = :gid
            """),
            {"future_ts": now + timedelta(seconds=60), "gid": game_active},
        )
        await session.commit()

    payload = {"sf_version": "", "evals": []}

    try:
        async with _make_client() as client:
            resp = await client.post(
                _ENTRY_SUBMIT_URL,
                json=payload,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        body = resp.json()

        assert game_active in body["game_ids"], f"Future-expiry game must be in game_ids: {body}"
        assert game_expired not in body["game_ids"], (
            f"Past-expiry (expired) game must NOT be in game_ids: {body}"
        )

        active_completed_at = await _get_game_evals_completed_at(
            eval_worker_session_maker, game_active
        )
        assert active_completed_at is not None, (
            "Future-expiry game must be stamped evals_completed_at"
        )

        expired_completed_at = await _get_game_evals_completed_at(
            eval_worker_session_maker, game_expired
        )
        assert expired_completed_at is None, (
            "Past-expiry (expired) game must NOT be stamped evals_completed_at "
            "(D-05: entry_eval_lease_expiry > now() excludes it) — it stays "
            "reclaimable by a fresh lease"
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_expired, game_active])


@pytest.mark.asyncio
async def test_entry_submit_idempotent(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Double entry-submit is safe: no error, no duplicate flaws.

    ON CONFLICT DO NOTHING for flaws; re-stamping evals_completed_at is a no-op.
    """
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    # Padding inserted FIRST (lower IDs); game with positions LAST (highest ID → LIFO).
    pad_ids: list[int] = []
    for _ in range(ENTRY_LEASE_BACKLOG_THRESHOLD - 1):
        gid = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
        pad_ids.append(gid)

    game_id = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [
            {
                "ply": ply,
                "full_hash": 12000 + ply,
                "phase": _entry_fixture_phase(ply),
                "eval_cp": None,
                "eval_mate": None,
            }
            for ply in range(4)
        ],
    )

    # Lease to get assigned plies.
    async with _make_client() as client:
        lease_resp = await client.post(_ENTRY_LEASE_URL, headers={"X-Operator-Token": _TEST_TOKEN})
    assert lease_resp.status_code == 200
    our_positions = [p for p in lease_resp.json()["positions"] if p["game_id"] == game_id]

    evals = [
        {"game_id": game_id, "ply": p["ply"], "eval_cp": 42, "eval_mate": None}
        for p in our_positions
    ]
    payload = {"sf_version": "Stockfish 18", "evals": evals}

    try:
        async with _make_client() as client:
            resp1 = await client.post(
                _ENTRY_SUBMIT_URL,
                json=payload,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
            resp2 = await client.post(
                _ENTRY_SUBMIT_URL,
                json=payload,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp1.status_code == 200, (
            f"First submit: expected 200, got {resp1.status_code}: {resp1.text}"
        )
        assert resp2.status_code == 200, (
            f"Second submit: expected 200, got {resp2.status_code}: {resp2.text}"
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_id, *pad_ids])


# ─── X-Worker-Id header tests ──────────────────────────────────────


@pytest.mark.asyncio
async def test_worker_id_header_populates_leased_by_on_entry_lease(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """X-Worker-Id header on /entry-lease populates games.entry_eval_leased_by.

    Sends X-Worker-Id: box1 on the /entry-lease call. After the claim, asserts
    that the leased games carry entry_eval_leased_by='box1'.
    """
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    game_ids: list[int] = []
    for _ in range(ENTRY_LEASE_BACKLOG_THRESHOLD):
        gid = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
        game_ids.append(gid)

    try:
        async with _make_client() as client:
            response = await client.post(
                _ENTRY_LEASE_URL,
                headers={"X-Operator-Token": _TEST_TOKEN, "X-Worker-Id": "box1"},
            )
        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}: {response.text}"
        )

        # The claim stamped entry_eval_leased_by='box1' on the leased games.
        # Read back from DB to verify — games without entry targets still get the lease.
        found_any = False
        for gid in game_ids:
            leased_by = await _get_game_entry_eval_leased_by(eval_worker_session_maker, gid)
            if leased_by is not None:
                assert leased_by == "box1", (
                    f"Game {gid}: entry_eval_leased_by must be 'box1', got {leased_by!r}"
                )
                found_any = True
        assert found_any, "At least one game must have been leased with entry_eval_leased_by='box1'"
    finally:
        await _delete_games(eval_worker_session_maker, game_ids)


@pytest.mark.asyncio
async def test_worker_id_absent_falls_back_to_remote_worker_on_entry_lease(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Absent X-Worker-Id header → entry_eval_leased_by = 'remote-worker' (fallback)."""
    from app.services.eval_drain import ENTRY_LEASE_BACKLOG_THRESHOLD

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    game_ids: list[int] = []
    for _ in range(ENTRY_LEASE_BACKLOG_THRESHOLD):
        gid = await _insert_game(eval_worker_session_maker, user_id, evals_completed_at=None)
        game_ids.append(gid)

    try:
        async with _make_client() as client:
            response = await client.post(
                _ENTRY_LEASE_URL,
                headers={"X-Operator-Token": _TEST_TOKEN},
                # No X-Worker-Id header.
            )
        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}: {response.text}"
        )
        found_any = False
        for gid in game_ids:
            leased_by = await _get_game_entry_eval_leased_by(eval_worker_session_maker, gid)
            if leased_by is not None:
                assert leased_by == "remote-worker", (
                    f"Game {gid}: absent X-Worker-Id must fall back to 'remote-worker', "
                    f"got {leased_by!r}"
                )
                found_any = True
        assert found_any, (
            "At least one game must have been leased with entry_eval_leased_by='remote-worker'"
        )
    finally:
        await _delete_games(eval_worker_session_maker, game_ids)


# ─── SubmitEval second-best fields + blob tests ─────────────

# 6-ply game for blob tests (same structure as drain test _SIX_PLY_PGN).
_SIX_PLY_PGN_142: str = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 *"

# Blunder eval sequence for _SIX_PLY_PGN_142 (position plies 0-6).
# Post-move storage shift via _post_move_eval(pos_eval, row_ply) = pos_eval[row_ply + 1]:
#   row 0 = pos_eval[1] = 20, row 1 = pos_eval[2] = 30,
#   row 2 = pos_eval[3] = -500  ← blunder (white win-prob 53%→7% at ply 2),
#   row 3 = pos_eval[4] = -480, row 4 = pos_eval[5] = 60, row 5 = pos_eval[6] = 30.
# ply=0 eval is positional (no matching row; not stored).
_BLUNDER_SUBMIT_EVALS_142: list[dict[str, object]] = [
    {"ply": 0, "eval_cp": 0, "eval_mate": None, "best_move": "e2e4", "pv": "e2e4 e7e5"},
    {"ply": 1, "eval_cp": 20, "eval_mate": None, "best_move": "e2e4", "pv": "e7e5 g1f3"},
    {"ply": 2, "eval_cp": 30, "eval_mate": None, "best_move": "g1f3", "pv": "g1f3 b8c6"},
    {"ply": 3, "eval_cp": -500, "eval_mate": None, "best_move": "b8c6", "pv": "b8c6 f1c4"},
    {"ply": 4, "eval_cp": -480, "eval_mate": None, "best_move": "f1c4", "pv": "f1c4 f8c5"},
    {"ply": 5, "eval_cp": 60, "eval_mate": None, "best_move": "f8c5", "pv": "f8c5 c2c3"},
    {"ply": 6, "eval_cp": 30, "eval_mate": None, "best_move": None, "pv": "c2c3 g8f6"},  # terminal
]
_TERMINAL_PLY_142: int = 6


def _with_failed_terminal_search(evals: list[dict[str, object]]) -> list[dict[str, object]]:
    """The same round with the search of the terminal position failed, as the worker
    submits a timed-out position: all four fields None.

    For two-round tests: the first round must leave a hole, so the game stays pending and
    the second submit is a real retry. A second tier-3 submit for a game that is already
    complete is a duplicate and is discarded (eval_remote._discard_duplicate_submit).
    """
    failed: dict[str, object] = {"eval_cp": None, "eval_mate": None, "best_move": None, "pv": None}
    return [{**e, **failed} if e["ply"] == _TERMINAL_PLY_142 else dict(e) for e in evals]


# ─── FlawBlob lease/submit schema tests ───────────────────

_FLAW_BLOB_LEASE_URL = "/api/eval/remote/flaw-blob-lease"
# Always the current minimum, so a future gate bump needs no test edits.
_CURRENT_WORKER_PARAMS: dict[str, int] = {"worker_schema_version": WORKER_SCHEMA_VERSION_MIN}


def test_flaw_blob_schema_lease_position() -> None:
    """FlawBlobLeasePosition holds token + fen."""
    from app.schemas.eval_remote import FlawBlobLeasePosition

    pos = FlawBlobLeasePosition(
        token="10:missed:0", fen="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    )
    assert pos.token == "10:missed:0"
    assert "rnbqkbnr" in pos.fen


def test_flaw_blob_schema_lease_response() -> None:
    """FlawBlobLeaseResponse holds game_id, positions, leased_at."""
    from datetime import datetime, timezone

    from app.schemas.eval_remote import FlawBlobLeasePosition, FlawBlobLeaseResponse

    now = datetime.now(timezone.utc)
    pos = FlawBlobLeasePosition(token="4:allowed:1", fen="8/8/8/8/8/8/8/8 w - - 0 1")
    resp = FlawBlobLeaseResponse(game_id=42, positions=[pos], leased_at=now)
    assert resp.game_id == 42
    assert len(resp.positions) == 1
    assert resp.leased_at == now


def test_flaw_blob_schema_submit_eval_fields() -> None:
    """FlawBlobSubmitEval holds all required fields; second_uci=None allowed."""
    from app.schemas.eval_remote import FlawBlobSubmitEval

    ev = FlawBlobSubmitEval(
        token="10:missed:0",
        best_cp=100,
        best_mate=None,
        second_cp=25,
        second_mate=None,
        second_uci="d2d4",
    )
    assert ev.token == "10:missed:0"
    assert ev.best_cp == 100
    assert ev.second_uci == "d2d4"

    # second_uci=None is valid on the wire (single-legal-move sentinel)
    ev_null_uci = FlawBlobSubmitEval(
        token="10:allowed:2",
        best_cp=None,
        best_mate=None,
        second_cp=None,
        second_mate=None,
        second_uci=None,
    )
    assert ev_null_uci.second_uci is None


def test_flaw_blob_schema_submit_request_max_length() -> None:
    """FlawBlobSubmitRequest.evals rejects >MAX_SUBMIT_EVALS entries (DoS guard)."""
    from app.schemas.eval_remote import MAX_SUBMIT_EVALS, FlawBlobSubmitEval, FlawBlobSubmitRequest

    import pytest

    ok_evals = [
        FlawBlobSubmitEval(
            token=f"0:missed:{k}",
            best_cp=0,
            best_mate=None,
            second_cp=None,
            second_mate=None,
            second_uci=None,
        )
        for k in range(MAX_SUBMIT_EVALS)
    ]
    req = FlawBlobSubmitRequest(game_id=1, sf_version="Stockfish 18", evals=ok_evals)
    assert len(req.evals) == MAX_SUBMIT_EVALS

    too_many = ok_evals + [
        FlawBlobSubmitEval(
            token="0:missed:1024",
            best_cp=0,
            best_mate=None,
            second_cp=None,
            second_mate=None,
            second_uci=None,
        )
    ]
    with pytest.raises(Exception):
        FlawBlobSubmitRequest(game_id=1, sf_version="Stockfish 18", evals=too_many)


def test_flaw_blob_schema_submit_response() -> None:
    """FlawBlobSubmitResponse holds game_id + blobs_written."""
    from app.schemas.eval_remote import FlawBlobSubmitResponse

    resp = FlawBlobSubmitResponse(game_id=7, blobs_written=3)
    assert resp.game_id == 7
    assert resp.blobs_written == 3


# ─── Protocol v2 schema tests ───────────────────


def test_lease_position_move_uci_defaults_none() -> None:
    """LeasePosition validates without move_uci (v1-compatible payload shape);
    move_uci defaults to None when omitted."""
    from app.schemas.eval_remote import LeasePosition

    pos = LeasePosition(
        ply=0, fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", is_terminal=False
    )
    assert pos.move_uci is None

    pos_with_move = LeasePosition(
        ply=0,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        is_terminal=False,
        move_uci="e2e4",
    )
    assert pos_with_move.move_uci == "e2e4"


def test_atomic_second_best_eval_rejects_out_of_range_ply() -> None:
    """AtomicSecondBestEval rejects a ply beyond MAX_PLY (per-field Pydantic bound,
    mirrors AtomicSubmitEval's own ply bound)."""
    import pytest
    from pydantic import ValidationError

    from app.schemas.eval_remote import MAX_PLY, AtomicSecondBestEval

    ev = AtomicSecondBestEval(ply=MAX_PLY, second_cp=10, second_mate=None, second_uci="e2e4")
    assert ev.ply == MAX_PLY

    with pytest.raises(ValidationError):
        AtomicSecondBestEval(ply=MAX_PLY + 1, second_cp=10, second_mate=None, second_uci="e2e4")


def test_atomic_submit_request_second_best_defaults_empty() -> None:
    """AtomicSubmitRequest validates with second_best omitted (v1 worker payload
    shape) and defaults to an empty list."""
    from app.schemas.eval_remote import AtomicSubmitRequest

    req = AtomicSubmitRequest(
        game_id=1,
        sf_version="Stockfish 18",
        worker_schema_version=1,
        evals=[],
        blob_nodes=[],
    )
    assert req.second_best == []


# ─── POST /eval/remote/flaw-blob-lease endpoint tests ────

# PGN for flaw-blob-lease endpoint tests: 6-half-move game.
# Flaw at ply=2 (e5 position). Missed PV walks from ply=2, allowed from ply=3.
_FLAW_LEASE_PGN: str = "1. e4 e5 2. Nf3 Nc6 3. Bc4 *"
# Walkable PVs for the positions at ply 2 and ply 3:
_WALKABLE_PV_PLY2: str = "g1f3 b8c6"  # 2 moves → 3 nodes (k=0,1,2) for missed
_WALKABLE_PV_PLY3: str = "b8c6"  # 1 move → 2 nodes (k=0,1) for allowed


async def _insert_flaw_for_lease_test(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    game_id: int,
    ply: int = 2,
) -> None:
    """Insert a GameFlaw row with allowed_pv_lines = SQL NULL (not set) for blob-lease tests."""
    from app.models.game_flaw import GameFlaw

    async with session_maker() as session:
        flaw = GameFlaw(
            user_id=user_id,
            game_id=game_id,
            ply=ply,
            severity=2,
            phase=0,
            is_miss=False,
            is_lucky=False,
            is_reversed=False,
            is_squandered=False,
            fen="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR",
        )
        # Do NOT set allowed_pv_lines → SQL NULL (asyncpg JSONB caution)
        session.add(flaw)
        await session.commit()


async def _insert_game_position_pv(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    game_id: int,
    ply: int,
    pv: str | None,
) -> None:
    """Insert a GamePosition row with the given PV string and commit."""
    from app.models.game_position import GamePosition

    async with session_maker() as session:
        gp = GamePosition(
            user_id=user_id,
            game_id=game_id,
            ply=ply,
            full_hash=hash((game_id, ply)) & 0x7FFFFFFFFFFFFFFF,
            white_hash=0,
            black_hash=0,
            pv=pv,
        )
        session.add(gp)
        await session.commit()


class TestFlawBlobLeaseEndpoint:
    """POST /eval/remote/flaw-blob-lease endpoint.

    Tests:
    - blob_lease_empty_queue_returns_204: no tier-4 pick → 204
    - blob_lease_requires_operator_token: missing/wrong token → 403/401
    - blob_lease_returns_positions: walkable game → FlawBlobLeaseResponse with tokens
    - blob_lease_token_parses_correctly: tokens parse to (flaw_ply, line, node_k)
    - blob_lease_all_sentinel_game_no_loop: all-sentinel game → 204 (sentinels written, no loop)
    - blob_lease_over_cap_sentinels_all_null_blob_flaws: >MAX_SUBMIT_EVALS lease positions →
      204 (not 500), every NULL-blob flaw ply sentineled, existing tactic tags unchanged
    """

    @pytest.mark.asyncio
    async def test_blob_lease_requires_operator_token(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Missing operator token → 403 (fail-closed); wrong token → 401."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", "")
        async with _make_client() as client:
            resp = await client.post(_FLAW_BLOB_LEASE_URL)
        assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        async with _make_client() as client:
            resp = await client.post(
                _FLAW_BLOB_LEASE_URL, headers={"X-Operator-Token": "bad-token"}
            )
        assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"

    @pytest.mark.asyncio
    async def test_blob_lease_empty_queue_returns_204(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        """No tier-4 pick available → 204 (empty backfill queue)."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        # Patch _lease_tier4_blob to return None (empty queue)
        monkeypatch.setattr(eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=None))

        async with _make_client() as client:
            resp = await client.post(
                _FLAW_BLOB_LEASE_URL,
                params=_CURRENT_WORKER_PARAMS,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 204, f"Expected 204, got {resp.status_code}: {resp.text}"

    @pytest.mark.asyncio
    async def test_blob_lease_returns_positions(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Walkable game → FlawBlobLeaseResponse with game_id, positions, leased_at."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        # Insert walkable PV strings at ply 2 (missed start) and ply 3 (allowed start)
        await _insert_game_position_pv(
            eval_worker_session_maker, user_id, game_id, 2, _WALKABLE_PV_PLY2
        )
        await _insert_game_position_pv(
            eval_worker_session_maker, user_id, game_id, 3, _WALKABLE_PV_PLY3
        )

        # Patch _lease_tier4_blob to return this specific game
        monkeypatch.setattr(
            eval_remote_module,
            "_lease_tier4_blob",
            AsyncMock(return_value=(game_id, user_id)),
        )

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            body = resp.json()
            assert body["game_id"] == game_id, (
                f"Expected game_id={game_id}, got {body.get('game_id')}"
            )
            assert "leased_at" in body, "Response must include leased_at"
            positions = body["positions"]
            assert len(positions) > 0, "Expected non-empty positions list"
            # Each position must have token and fen
            for pos in positions:
                assert "token" in pos, f"Position missing token: {pos}"
                assert "fen" in pos, f"Position missing fen: {pos}"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_lease_token_parses_correctly(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Tokens parse back to expected (flaw_ply, line, node_k) components."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        await _insert_game_position_pv(
            eval_worker_session_maker, user_id, game_id, 2, _WALKABLE_PV_PLY2
        )
        await _insert_game_position_pv(
            eval_worker_session_maker, user_id, game_id, 3, _WALKABLE_PV_PLY3
        )

        monkeypatch.setattr(
            eval_remote_module,
            "_lease_tier4_blob",
            AsyncMock(return_value=(game_id, user_id)),
        )

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            positions = resp.json()["positions"]

            # Verify token format: "{flaw_ply}:{line}:{node_k}"
            for pos in positions:
                parts = pos["token"].split(":")
                assert len(parts) == 3, f"Token must have 3 ':'-separated parts: {pos['token']!r}"
                flaw_ply_str, line, node_k_str = parts
                assert flaw_ply_str.isdigit(), f"flaw_ply must be int: {pos['token']!r}"
                assert line in ("missed", "allowed"), (
                    f"line must be missed/allowed: {pos['token']!r}"
                )
                assert node_k_str.isdigit(), f"node_k must be int: {pos['token']!r}"
                assert int(flaw_ply_str) == 2, f"flaw_ply must be 2 for this test: {pos['token']!r}"

            # Only even (solver) node_k are leased — defender nodes skipped.
            # Missed line: 2-move PV → walk nodes 0,1,2 → even tokens k=0,2.
            missed_ks = sorted(
                int(p["token"].split(":")[2]) for p in positions if ":missed:" in p["token"]
            )
            assert missed_ks == [0, 2], f"Expected missed k=[0,2] (even only), got {missed_ks}"
            # Allowed line: 1-move PV → walk nodes 0,1 → even token k=0.
            allowed_ks = sorted(
                int(p["token"].split(":")[2]) for p in positions if ":allowed:" in p["token"]
            )
            assert allowed_ks == [0], f"Expected allowed k=[0] (even only), got {allowed_ks}"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_lease_all_sentinel_game_no_loop(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """All-sentinel game: endpoint writes [] sentinels, returns 204 (forward progress)."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        from app.models.game_flaw import GameFlaw

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        # Insert flaw but NO game_positions with pv → NULL pv at both plies → all-sentinel
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        # No game_positions rows → board_at_ply will be empty → sentinel for both lines

        monkeypatch.setattr(
            eval_remote_module,
            "_lease_tier4_blob",
            AsyncMock(return_value=(game_id, user_id)),
        )

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            # All-sentinel game → 204 (forward progress, no empty lease returned)
            assert resp.status_code == 204, (
                f"Expected 204 for all-sentinel game, got {resp.status_code}: {resp.text}"
            )

            # Verify sentinels were written: allowed_pv_lines must be [] (not SQL NULL)
            # so the game no longer matches the tier-4 predicate
            async with eval_worker_session_maker() as verify:
                flaw_rows = (
                    await verify.execute(
                        sa.select(
                            GameFlaw.ply,
                            GameFlaw.allowed_pv_lines,
                            GameFlaw.missed_pv_lines,
                        ).where(GameFlaw.game_id == game_id)
                    )
                ).all()

            assert len(flaw_rows) == 1, f"Expected 1 flaw row, got {len(flaw_rows)}"
            _flaw_ply, allowed, missed = flaw_rows[0]
            # After sentinel write, blobs are [] (not NULL) — game leaves the predicate
            assert allowed is not None, (
                "allowed_pv_lines must be non-NULL (sentinel []) after all-sentinel lease"
            )
            assert missed is not None, (
                "missed_pv_lines must be non-NULL (sentinel []) after all-sentinel lease"
            )
            assert allowed == [], f"allowed_pv_lines must be sentinel [], got {allowed!r}"
            assert missed == [], f"missed_pv_lines must be sentinel [], got {missed!r}"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_lease_over_cap_sentinels_all_null_blob_flaws(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """>MAX_SUBMIT_EVALS lease positions → 204 (not 500).

        Fat games used to raise a Pydantic ValidationError when FlawBlobLeaseResponse
        (positions max_length=MAX_SUBMIT_EVALS) was constructed with an oversized list,
        surfacing as a 500 and looping forever in the tier-4 lottery. The over-cap branch
        must sentinel EVERY NULL-blob flaw ply of the game (not just the un-walkable
        sentinel_lines the mocked builder happens to report) and leave existing tactic
        tags untouched — sentinel-ing must not run the gated retag.

        Real seeding of >1024 walkable positions is impractical (would require a PGN with
        hundreds of flaws and long PVs), so _build_flaw_blob_lease_positions is monkeypatched
        to return an oversized lease_positions list. The NULL-blob flaw plies it sentinels
        are queried live from real GameFlaw rows, so the write path itself is exercised
        end-to-end against the real DB.
        """
        import app.routers.eval_remote as eval_remote_module
        from app.models.game_flaw import GameFlaw
        from app.schemas.eval_remote import MAX_SUBMIT_EVALS, FlawBlobLeasePosition

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        # Two NULL-blob flaws with pre-existing tactic tags — the over-cap sentinel write
        # must leave these tags exactly as they were (no gated retag runs).
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=4)
        async with eval_worker_session_maker() as tag_session:
            await tag_session.execute(
                sa.update(GameFlaw)
                .where(GameFlaw.game_id == game_id, GameFlaw.ply == 2)
                .values(allowed_tactic_motif=5, missed_tactic_motif=None)
            )
            await tag_session.execute(
                sa.update(GameFlaw)
                .where(GameFlaw.game_id == game_id, GameFlaw.ply == 4)
                .values(allowed_tactic_motif=None, missed_tactic_motif=9)
            )
            await tag_session.commit()

        monkeypatch.setattr(
            eval_remote_module,
            "_lease_tier4_blob",
            AsyncMock(return_value=(game_id, user_id)),
        )
        # Oversized lease: > MAX_SUBMIT_EVALS walkable positions, no sentinel_lines.
        oversized_positions = [
            FlawBlobLeasePosition(token=f"2:missed:{k}", fen="8/8/8/8/8/8/8/8 w - - 0 1")
            for k in range(MAX_SUBMIT_EVALS + 1)
        ]
        monkeypatch.setattr(
            eval_remote_module,
            "_build_flaw_blob_lease_positions",
            AsyncMock(return_value=(oversized_positions, set())),
        )

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 204, (
                f"Expected 204 for over-cap game, got {resp.status_code}: {resp.text}"
            )

            async with eval_worker_session_maker() as verify:
                flaw_rows = (
                    await verify.execute(
                        sa.select(
                            GameFlaw.ply,
                            GameFlaw.allowed_pv_lines,
                            GameFlaw.missed_pv_lines,
                            GameFlaw.allowed_tactic_motif,
                            GameFlaw.missed_tactic_motif,
                        ).where(GameFlaw.game_id == game_id)
                    )
                ).all()

            assert len(flaw_rows) == 2, f"Expected 2 flaw rows, got {len(flaw_rows)}"
            by_ply = {row.ply: row for row in flaw_rows}

            # Zero NULL-blob flaws remain — both plies sentineled in one pass.
            for ply, row in by_ply.items():
                assert row.allowed_pv_lines == [], (
                    f"ply {ply}: allowed_pv_lines must be sentinel [], got {row.allowed_pv_lines!r}"
                )
                assert row.missed_pv_lines == [], (
                    f"ply {ply}: missed_pv_lines must be sentinel [], got {row.missed_pv_lines!r}"
                )

            # Tactic tags unchanged — the sentinel write does not run the gated retag.
            assert by_ply[2].allowed_tactic_motif == 5, (
                "ply 2 allowed_tactic_motif must be unchanged"
            )
            assert by_ply[2].missed_tactic_motif is None, (
                "ply 2 missed_tactic_motif must be unchanged"
            )
            assert by_ply[4].allowed_tactic_motif is None, (
                "ply 4 allowed_tactic_motif must be unchanged"
            )
            assert by_ply[4].missed_tactic_motif == 9, "ply 4 missed_tactic_motif must be unchanged"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


# ─── POST /eval/remote/atomic-lease ──

_ATOMIC_LEASE_URL = "/api/eval/remote/atomic-lease"
_ATOMIC_SUBMIT_URL = "/api/eval/remote/atomic-submit"


class TestAtomicLeaseEndpoint:
    """Tests for the /atomic-lease endpoint.

    - test_atomic_lease_requires_operator_token: empty server token → 403.
    - test_atomic_lease_wrong_operator_token: configured token, wrong header → 401.
    - test_atomic_lease_no_pending_games: no eligible game → 204.
    - test_atomic_lease_returns_positions: eligible game → 200, well-formed
      AtomicLeaseResponse (FEN-per-ply positions, exactly one is_terminal=True).
    - test_atomic_lease_over_cap_releases_job_and_returns_204: >MAX_SUBMIT_EVALS
      lease positions → 204, not 500 (over-cap sentinel pattern);
      a held tier-1/2 job is released back to 'pending' instead of staying leased.
    - test_atomic_lease_lichess_eval_game_returns_full_positions: is_lichess_eval_game=True
      claim → 200 with is_lichess_eval_game=True and every ply leased, not the
      near-empty lease the redundancy filter would otherwise produce.
    """

    @pytest.mark.asyncio
    async def test_atomic_lease_requires_operator_token(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Empty server EVAL_OPERATOR_TOKEN → 403 (fail-closed)."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", "")
        async with _make_client() as client:
            response = await client.post(_ATOMIC_LEASE_URL)
        assert response.status_code == 403, (
            f"Expected 403, got {response.status_code}: {response.text}"
        )

    @pytest.mark.asyncio
    async def test_atomic_lease_wrong_operator_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Configured token but wrong header value → 401."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        async with _make_client() as client:
            response = await client.post(
                _ATOMIC_LEASE_URL, headers={"X-Operator-Token": "wrong-secret"}
            )
        assert response.status_code == 401, (
            f"Expected 401, got {response.status_code}: {response.text}"
        )

    @pytest.mark.asyncio
    async def test_atomic_lease_no_pending_games(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        """No eligible game in the queue → 204 (empty response)."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        import app.routers.eval_remote as eval_remote_module

        claim_mock = AsyncMock(return_value=None)
        monkeypatch.setattr(eval_remote_module, "claim_eval_job", claim_mock)

        async with _make_client() as client:
            response = await client.post(
                _ATOMIC_LEASE_URL,
                params=_CURRENT_WORKER_PARAMS,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert response.status_code == 204, (
            f"Expected 204, got {response.status_code}: {response.text}"
        )
        claim_mock.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_atomic_lease_returns_positions(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Eligible game → 200 with a well-formed AtomicLeaseResponse.

        Mirrors test_lease_returns_positions: seeds a 4-half-move game, claims it as
        a tier-3 pick, asserts the same FEN-per-ply shape (positions non-empty,
        exactly one is_terminal=True, every position has a non-empty FEN).
        """
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": ply, "full_hash": 51000 + ply, "eval_cp": None, "eval_mate": None}
                for ply in range(4)
            ],
        )

        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(
            eval_remote_module,
            "claim_eval_job",
            AsyncMock(
                return_value=ClaimedJob(
                    game_id=game_id,
                    user_id=user_id,
                    tier=3,
                    is_lichess_eval_game=False,
                    job_id=None,
                )
            ),
        )

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ATOMIC_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )

            assert response.status_code == 200, (
                f"Expected 200, got {response.status_code}: {response.text}"
            )
            body = response.json()
            assert body["game_id"] == game_id
            assert body["user_id"] == user_id
            assert body["is_lichess_eval_game"] is False
            assert body["job_id"] is None

            positions = body["positions"]
            assert len(positions) > 0, "positions must be non-empty"

            terminal_positions = [p for p in positions if p["is_terminal"]]
            assert len(terminal_positions) == 1, (
                f"Expected exactly 1 is_terminal=True position, got {len(terminal_positions)}: "
                f"{terminal_positions}"
            )
            for pos in positions:
                assert pos["fen"], f"position at ply {pos['ply']} has empty FEN"
                assert "ply" in pos and isinstance(pos["ply"], int)
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_lease_over_cap_releases_job_and_returns_204(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """>MAX_SUBMIT_EVALS lease positions → 204, not 500 (over-cap sentinel).

        A real chess game essentially never reaches MAX_SUBMIT_EVALS (1024) plies,
        so _build_lease_positions is monkeypatched to return an oversized list
        (mirroring how the flaw-blob-lease over-cap test simulates a fat
        game). The held tier-1 job must be released back to 'pending' rather than
        left stuck 'leased' — asserted via a spied release_job.
        """
        from app.schemas.eval_remote import MAX_SUBMIT_EVALS, LeasePosition

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        import app.routers.eval_remote as eval_remote_module

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id)
        held_job_id = 424242

        monkeypatch.setattr(
            eval_remote_module,
            "claim_eval_job",
            AsyncMock(
                return_value=ClaimedJob(
                    game_id=game_id,
                    user_id=user_id,
                    tier=1,
                    is_lichess_eval_game=False,
                    job_id=held_job_id,
                )
            ),
        )
        release_job_mock = AsyncMock(return_value=None)
        monkeypatch.setattr(eval_remote_module, "release_job", release_job_mock)

        oversized_positions = [
            LeasePosition(ply=ply, fen="8/8/8/8/8/8/8/8 w - - 0 1", is_terminal=False)
            for ply in range(MAX_SUBMIT_EVALS + 1)
        ]
        monkeypatch.setattr(
            eval_remote_module,
            "_build_lease_positions",
            lambda *args, **kwargs: oversized_positions,
        )

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ATOMIC_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert response.status_code == 204, (
                f"Expected 204 for over-cap game, got {response.status_code}: {response.text}"
            )
            release_job_mock.assert_awaited_once_with(held_job_id)
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_lease_lichess_eval_game_returns_full_positions(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Lichess-eval games are not deferred at /atomic-lease; they lease and
        submit like any other game.

        Every game_positions row already carries a %eval (the defining lichess-eval
        shape). Asserts the lease is NOT collapsed to near-nothing by the
        incremental-redundancy filter, which would otherwise treat every already-
        eval'd row as "a worker already resolved this" — a premise that does not
        hold for lichess-eval games, whose %evals came from import, never an
        engine call (`_build_lease_positions`'s docstring).
        """
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker, user_id, pgn="1. e4 e5 2. Nf3 Nc6 *"
        )
        # Every row already carries a %eval — the lichess-eval shape (import-supplied,
        # never engine-derived).
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": ply, "full_hash": 52000 + ply, "eval_cp": 20 + ply, "eval_mate": None}
                for ply in range(4)
            ],
        )

        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(
            eval_remote_module,
            "claim_eval_job",
            AsyncMock(
                return_value=ClaimedJob(
                    game_id=game_id,
                    user_id=user_id,
                    tier=1,
                    is_lichess_eval_game=True,
                    job_id=None,
                )
            ),
        )

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ATOMIC_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )

            assert response.status_code == 200, (
                f"lichess-eval game must lease like any other game, got "
                f"{response.status_code}: {response.text}"
            )
            body = response.json()
            assert body["is_lichess_eval_game"] is True

            positions = body["positions"]
            # All 4 real plies leased, none redundancy-omitted, PLUS the terminal
            # (Phase 274, SEED-261205-t3l): it supplies the refutation line of a
            # last-move flaw. Its eval is never written for a lichess-eval game.
            non_terminal_plies = {p["ply"] for p in positions if not p["is_terminal"]}
            terminal_positions = [p for p in positions if p["is_terminal"]]
            assert non_terminal_plies == {0, 1, 2, 3}, (
                "Expected all 4 plies leased (no SEED-076 redundancy omission for "
                f"lichess-eval games), got {positions}"
            )
            assert [p["ply"] for p in terminal_positions] == [4], (
                "a lichess-eval game's lease must include the terminal position "
                f"(Phase 274), got {positions}"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_lease_homogenized_lichess_eval_game_returns_full_positions(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """tier3-branch-b-one-ply-stamp regression: BENCHMARK_HOMOGENIZE_EVAL_SOURCE
        forces claim_eval_job's is_lichess_eval_game to False for a lichess-eval
        game (derive_is_lichess_eval_game's documented override) while the game's
        game_positions rows still carry import-populated %evals — the exact shape
        of the sibling test above, but with the flag forced False the way
        claim_eval_job actually reports it under homogenization.

        Before the fix, `_build_lease_positions`'s redundancy-filter bypass read only
        `is_lichess_eval_game` (False here), so `_lease_position_redundant`
        treated every already-%eval'd row as "a worker already resolved this" and
        collapsed the lease to a single position — reproducing the measured
        defect (avg 1.0 best_move cells regardless of game length) at the unit
        level, with no live fleet needed. The fix threads
        derive_raw_lichess_eval_game (homogenization-INVARIANT) through as a
        second bypass signal.
        """
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "BENCHMARK_HOMOGENIZE_EVAL_SOURCE", True)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn="1. e4 e5 2. Nf3 Nc6 *",
            lichess_evals_at=datetime.now(timezone.utc),
        )
        # Every row already carries a %eval — the lichess-eval shape (import-supplied,
        # never engine-derived), identical seed data to the sibling test above.
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": ply, "full_hash": 52100 + ply, "eval_cp": 20 + ply, "eval_mate": None}
                for ply in range(4)
            ],
        )

        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(
            eval_remote_module,
            "claim_eval_job",
            AsyncMock(
                return_value=ClaimedJob(
                    game_id=game_id,
                    user_id=user_id,
                    tier=1,
                    # This is the crux of the reproduction: claim_eval_job actually
                    # reports False here under homogenization (derive_is_lichess_eval_game),
                    # even though the game IS a lichess-eval game at the DB level.
                    is_lichess_eval_game=False,
                    job_id=None,
                )
            ),
        )

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ATOMIC_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )

            assert response.status_code == 200, (
                f"homogenized lichess-eval game must lease like any other game, "
                f"got {response.status_code}: {response.text}"
            )
            body = response.json()
            assert body["is_lichess_eval_game"] is False

            positions = body["positions"]
            # All 4 real plies leased (no redundancy omission) PLUS the
            # terminal eval-donor (include_terminal=not is_lichess_eval_game=True
            # under homogenization — mirrors an engine game's shape, unlike the
            # non-homogenized sibling test above which omits the terminal donor).
            non_terminal_plies = {p["ply"] for p in positions if not p["is_terminal"]}
            terminal_positions = [p for p in positions if p["is_terminal"]]
            assert non_terminal_plies == {0, 1, 2, 3}, (
                "Expected all 4 plies leased (no SEED-076 redundancy omission for a "
                f"homogenized lichess-eval game), got {positions}"
            )
            assert len(terminal_positions) == 1
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_lease_v1_worker_204(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A v1 worker (worker_schema_version=1, or the
        param omitted entirely) gets 204 no-work on the WHOLE atomic lane — for
        BOTH scope=explicit and scope=idle — even with an eligible game present
        and claim_eval_job mocked to succeed. The gate fires BEFORE any claim
        attempt, asserted via claim_eval_job never being awaited.
        """
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": ply, "full_hash": 53000 + ply, "eval_cp": None, "eval_mate": None}
                for ply in range(2)
            ],
        )

        import app.routers.eval_remote as eval_remote_module

        try:
            for scope in ("explicit", "idle"):
                for params in (
                    {"scope": scope, "worker_schema_version": 1},
                    # Today's previous fleet (v2) is gated off the 1M-node lane too.
                    {"scope": scope, "worker_schema_version": WORKER_SCHEMA_VERSION_MIN - 1},
                    {"scope": scope},  # param omitted entirely — un-updated binary
                ):
                    claim_mock = AsyncMock(
                        return_value=ClaimedJob(
                            game_id=game_id,
                            user_id=user_id,
                            tier=3,
                            is_lichess_eval_game=False,
                            job_id=None,
                        )
                    )
                    monkeypatch.setattr(eval_remote_module, "claim_eval_job", claim_mock)

                    async with _make_client() as client:
                        response = await client.post(
                            _ATOMIC_LEASE_URL,
                            params=params,
                            headers={"X-Operator-Token": _TEST_TOKEN},
                        )
                    assert response.status_code == 204, (
                        f"Expected 204 for v1 worker (params={params}), got "
                        f"{response.status_code}: {response.text}"
                    )
                    claim_mock.assert_not_awaited()
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_lease_v2_worker_carries_move_uci(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A v2 lease of a game with a played mainline returns
        positions whose move_uci equals the played UCI at each non-terminal ply
        (None for the terminal donor)."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker, user_id, pgn="1. e4 e5 2. Nf3 Nc6 *"
        )
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": ply, "full_hash": 54000 + ply, "eval_cp": None, "eval_mate": None}
                for ply in range(4)
            ],
        )

        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(
            eval_remote_module,
            "claim_eval_job",
            AsyncMock(
                return_value=ClaimedJob(
                    game_id=game_id,
                    user_id=user_id,
                    tier=3,
                    is_lichess_eval_game=False,
                    job_id=None,
                )
            ),
        )

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ATOMIC_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert response.status_code == 200, (
                f"Expected 200, got {response.status_code}: {response.text}"
            )
            positions = response.json()["positions"]
            expected_uci_by_ply = {0: "e2e4", 1: "e7e5", 2: "g1f3", 3: "b8c6"}
            move_uci_by_ply = {p["ply"]: p["move_uci"] for p in positions if not p["is_terminal"]}
            assert move_uci_by_ply == expected_uci_by_ply, (
                f"Expected {expected_uci_by_ply}, got {move_uci_by_ply}"
            )
            terminal = [p for p in positions if p["is_terminal"]]
            assert len(terminal) == 1
            assert terminal[0]["move_uci"] is None, "the terminal eval-donor has no played move"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


class TestAtomicSubmitEndpoint:
    """Tests for the /atomic-submit endpoint.

    - test_atomic_submit_gates_tactic_tag_and_stamps_both_markers: a real forcing
      blob submitted for the server-classified flaw -> the GATED tag is persisted
      AND both completion markers are stamped, atomically, in one call.
    - test_atomic_submit_lichess_eval_game_produces_best_move_candidate_row:
      a lichess-eval game's atomic-submit — no
      second-best in the payload (remote worker is MultiPV-1) — produces a
      GameBestMove row for its out-of-book played==best ply via the
      targeted backend fallback, while the stored lichess %evals stay untouched.
    - test_atomic_submit_missing_blob_writes_null_tag: a walkable flaw with zero
      submitted blob_nodes -> the tag is suppressed to NULL (Part A net), completion
      is still stamped (blobs_pending=True — see the deviation documented in
      _apply_atomic_submit's docstring).
    - test_atomic_submit_drops_blob_for_non_flaw_ply: a blob token for an in-range
      ply the server does not classify as a flaw -> silently dropped, no error.
    - test_atomic_submit_foreign_token_rejected: a token whose flaw_ply falls
      outside the game's ply range -> 422, nothing persisted.
    - test_atomic_submit_over_cap_payload_rejected_by_schema: an evals list beyond
      MAX_SUBMIT_EVALS -> Pydantic 422 before the handler runs, so no write is ever
      attempted (the over-cap game itself is already sentineled at /atomic-lease;
      this covers the submit side's own structural cap as defense-in-depth).
    - test_atomic_submit_holed_batch_under_cap_leaves_pending (Path B): a
      NULL-hole engine-game ply on the first attempt must NOT stamp either
      completion marker, must increment full_eval_attempts, and must NOT signal
      flaw completion.
    - test_atomic_submit_holed_batch_at_cap_stamps_with_sentry_warning (Path C):
      the same hole, but full_eval_attempts is already at
      MAX_EVAL_ATTEMPTS - 1 -> stamps anyway, emits one aggregated Sentry warning,
      and DOES signal flaw completion.
    - test_atomic_submit_with_job_id_stamps_eval_jobs / _late_job_id_is_noop /
      _without_job_id_does_not_touch_eval_jobs: job_id -> eval_jobs completion-stamping
      coverage on the atomic lane.
    """

    @pytest.mark.asyncio
    async def test_atomic_submit_gates_tactic_tag_and_stamps_both_markers(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Real forcing blob for the server-classified flaw -> GATED tag + both
        completion markers stamped atomically in one /atomic-submit call.

        Mirrors test_submit_suppresses_cp_flaw_tag_then_blob_submit_self_heals's
        setup (_SIX_PLY_PGN_142 / _BLUNDER_SUBMIT_EVALS_142, blunder at ply 2,
        pre_flaw_eval_cp = positions[1].eval_cp = 30). _detect_tactic_for_flaw is
        monkeypatched to a fixed HANGING_PIECE motif on "allowed" (deterministic,
        independent of real PV pattern matching, mirrors
        tests/scripts/test_retag_flaws.py::TestPreFlawEvalParity._patch_detector).
        _assemble_flaw_blobs_from_submit is monkeypatched to return a hand-built
        forcing blob so the REAL forcing-line gate genuinely runs and passes —
        proving the gate fires within this single call, not just that some tag
        exists.
        """
        import app.routers.eval_remote as eval_remote_module
        import app.services.flaws_service as flaws_service_module
        from app.models.game import Game
        from app.models.game_flaw import GameFlaw
        from app.services.forcing_line_gate import PvNode
        from app.services.tactic_detector import TACTIC_CONFIDENCE_HIGH, TacticMotifInt

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        def _fake_detect(
            n: int,
            fen_map: dict[int, str],
            positions: list[Any],
            pv_by_ply: Any = None,
            orientation: str = "allowed",
        ) -> tuple[int | None, int | None, int | None, int | None]:
            if orientation == "allowed":
                return (int(TacticMotifInt.HANGING_PIECE), 2, TACTIC_CONFIDENCE_HIGH, 0)
            return (None, None, None, None)

        monkeypatch.setattr(flaws_service_module, "_detect_tactic_for_flaw", _fake_detect)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51100 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        forcing_allowed_blob: list[PvNode] = [
            {"b": -800, "bm": None, "s": 0, "sm": None, "su": "b8c6"},
            {"b": 300, "bm": None, "s": 250, "sm": None, "su": "f1c4"},
            {"b": -800, "bm": None, "s": 0, "sm": None, "su": "f8c5"},
        ]

        def _fake_assemble(
            game_id_arg: int, submit_evals: object, sentinel_lines: object
        ) -> dict[int, tuple[list[PvNode], list[PvNode]]]:
            # Both lines blobbed, as a worker does: since Phase 271 a line that comes out
            # empty without being a sentinel sends the whole flaw to tier 4.
            return {2: (forcing_allowed_blob, forcing_allowed_blob)}

        monkeypatch.setattr(eval_remote_module, "_assemble_flaw_blobs_from_submit", _fake_assemble)

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": list(_BLUNDER_SUBMIT_EVALS_142),
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

            async with eval_worker_session_maker() as verify:
                flaw_row = (
                    await verify.execute(
                        select(
                            GameFlaw.ply,
                            GameFlaw.allowed_tactic_motif,
                            GameFlaw.missed_tactic_motif,
                        ).where(GameFlaw.game_id == game_id)
                    )
                ).one()
                flaw_ply, allowed_motif, missed_motif = flaw_row
                assert flaw_ply == 2, f"Flaw must be at ply 2, got {flaw_ply}"
                assert allowed_motif == int(TacticMotifInt.HANGING_PIECE), (
                    "Real forcing blob must pass the gate and persist the GATED tag "
                    "in the same atomic-submit call"
                )
                assert missed_motif is None

                game_row = (
                    await verify.execute(
                        select(Game.full_evals_completed_at, Game.full_pv_completed_at).where(
                            Game.id == game_id
                        )
                    )
                ).one()
                full_evals_at, full_pv_at = game_row
                assert full_evals_at is not None, (
                    "full_evals_completed_at must be stamped atomically with the gated tag"
                )
                assert full_pv_at is not None, (
                    "full_pv_completed_at must be stamped atomically with the gated tag"
                )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_lichess_eval_game_produces_best_move_candidate_row(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A lichess-eval game's /atomic-submit produces a
        GameBestMove row for its out-of-book played==best ply via the
        targeted backend fallback (the worker's own pass is MultiPV-1, so
        second_best_map is None — `_build_best_move_candidates` docstring), while
        the stored lichess %evals stay byte-identical (never shifted/overwritten).

        Game: 1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Na5 (8 plies) — book depth 7
        (find_opening_ply_count), so ply 7 (Na5, c6a5) is the first out-of-book
        ply. Every submitted eval carries a best_move matching the played move so
        no ply is left holed; only ply 7's fallback second-best creates a wide
        enough margin to pass the inaccuracy gate.
        """
        import app.services.eval_apply as eval_apply_module
        from app.models.game import Game
        from app.models.game_best_move import GameBestMove

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
        # ply 7 (Na5) is BLACK to move — cp is White-POV throughout, so a wide
        # margin FOR BLACK needs best_cp very negative and the fallback's
        # second_cp comparatively positive (worse for black).
        fallback_spy = AsyncMock(return_value=(None, None, None, None, 300, None, "b7b5"))
        monkeypatch.setattr(
            eval_apply_module.engine_service, "evaluate_nodes_multipv2", fallback_spy
        )

        italian_pgn = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Na5 *"
        played_uci = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3", "c6a5"]
        now = datetime.now(timezone.utc)
        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=italian_pgn,
            lichess_evals_at=now,
        )
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 53000 + p, "eval_cp": 15 + p, "eval_mate": None}
                for p in range(8)
            ],
        )
        # Ply 7 is White to move (mover_color_for_ply(7 - 1)=... even ply=white);
        # _build_best_move_candidates needs a rating to pin the Maia ELO.
        async with eval_worker_session_maker() as rating_session:
            await rating_session.execute(
                sa.update(Game)
                .where(Game.id == game_id)
                .values(white_rating=1500, black_rating=1500, time_control_bucket="blitz")
            )
            await rating_session.commit()

        # Every ply carries a best_move matching the played move (no holes); ply 7
        # is the out-of-book played==best candidate, scored via the targeted
        # fallback (no second_cp/mate submitted — remote lane is MultiPV-1).
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": [
                {
                    "ply": p,
                    "eval_cp": -300 if p == 7 else None,
                    "eval_mate": None,
                    "best_move": played_uci[p],
                    "pv": None,
                }
                for p in range(8)
            ],
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            assert fallback_spy.await_count == 1, (
                "the Pitfall-1 targeted fallback must fire once for ply 7 "
                "(no second-best in the worker's MultiPV-1 submission)"
            )

            async with eval_worker_session_maker() as verify:
                best_move_row = (
                    await verify.execute(
                        select(GameBestMove).where(
                            GameBestMove.game_id == game_id, GameBestMove.ply == 7
                        )
                    )
                ).scalar_one_or_none()
                assert best_move_row is not None, (
                    "ply 7 (Na5, out-of-book played==best) must produce a "
                    "GameBestMove row via the remote-lane Pitfall-1 fallback"
                )
                assert best_move_row.maia_prob == pytest.approx(0.1, abs=1e-6)

                for ply in range(8):
                    gp = await _get_game_position(eval_worker_session_maker, game_id, ply)
                    assert gp is not None
                    assert gp["eval_cp"] == 15 + ply, (
                        f"lichess %eval at ply {ply} must be preserved unchanged "
                        "(SEED-109 item 4), never shifted/overwritten"
                    )
                    assert gp["best_move"] == played_uci[ply], (
                        f"best_move at ply {ply} must be written from the worker's submission"
                    )

                game_row = (
                    await verify.execute(select(Game.lichess_evals_at).where(Game.id == game_id))
                ).one()
                assert game_row[0] is not None, (
                    "games.lichess_evals_at provenance must stay set (SEED-109 item 4)"
                )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_missing_blob_writes_null_tag(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A walkable flaw with zero submitted blob_nodes -> tag suppressed to NULL
        (Part A net), completion still stamped (must_have: "a flaw the server found
        but the worker did not blob writes NULL ... and is left for tier-4 backfill").

        Both PV lines of the ply-2 flaw are made walkable via _WALKABLE_PV_PLY2 /
        _WALKABLE_PV_PLY3 (reused from the flaw-blob-lease fixtures — the opening
        moves of _SIX_PLY_PGN_142 and _FLAW_LEASE_PGN are identical through ply 3,
        so the same PV strings walk the same boards) so the flaw_ply key ends up
        entirely absent from the assembled blob_map (neither submitted nor
        sentineled) — the specific condition that triggers the blobs_pending=True
        suppression net rather than a structural sentinel.
        """
        import app.services.flaws_service as flaws_service_module
        from app.models.game import Game
        from app.models.game_flaw import GameFlaw
        from app.services.tactic_detector import TACTIC_CONFIDENCE_HIGH, TacticMotifInt

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        def _fake_detect(
            n: int,
            fen_map: dict[int, str],
            positions: list[Any],
            pv_by_ply: Any = None,
            orientation: str = "allowed",
        ) -> tuple[int | None, int | None, int | None, int | None]:
            if orientation == "allowed":
                return (int(TacticMotifInt.HANGING_PIECE), 2, TACTIC_CONFIDENCE_HIGH, 0)
            return (None, None, None, None)

        monkeypatch.setattr(flaws_service_module, "_detect_tactic_for_flaw", _fake_detect)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51200 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        walkable_evals: list[dict[str, object]] = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
        walkable_evals[2]["pv"] = _WALKABLE_PV_PLY2  # flaw's "missed" line (node0 = ply 2)
        walkable_evals[3]["pv"] = _WALKABLE_PV_PLY3  # flaw's "allowed" line (node0 = ply 3)

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": walkable_evals,
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

            async with eval_worker_session_maker() as verify:
                flaw_row = (
                    await verify.execute(
                        select(
                            GameFlaw.ply,
                            GameFlaw.allowed_tactic_motif,
                            GameFlaw.allowed_pv_lines,
                        ).where(GameFlaw.game_id == game_id)
                    )
                ).one()
                flaw_ply, allowed_motif, allowed_pv_lines = flaw_row
                assert flaw_ply == 2, f"Flaw must be at ply 2, got {flaw_ply}"
                assert allowed_motif is None, (
                    "A server-found flaw the worker did not blob must be suppressed "
                    "to NULL, never raw/ungated (Part A net)"
                )
                assert allowed_pv_lines is None, (
                    "PV-line columns must stay NULL so the flaw is left for tier-4 backfill"
                )

                game_row = (
                    await verify.execute(
                        select(Game.full_evals_completed_at, Game.full_pv_completed_at).where(
                            Game.id == game_id
                        )
                    )
                ).one()
                full_evals_at, full_pv_at = game_row
                assert full_evals_at is not None, "completion must still be stamped"
                assert full_pv_at is not None, "completion must still be stamped"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_holed_batch_under_cap_leaves_pending(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Path B: a NULL-hole engine-game ply on the first
        attempt must NOT stamp either completion marker and must NOT signal flaw
        completion — keeps the bounded-retry invariant
        instead of unconditionally stamping complete with a gap.

        The hole is engineered by nulling the terminal eval (ply=6) of
        _BLUNDER_SUBMIT_EVALS_142: row 5 = pos_eval[6] = None on a non-terminal
        row (the game is not over) -> failed_ply_count == 1.

        All 6 game_positions rows start NULL (6 prior holes) and this
        submit fills 5 of them (rows 0-4), leaving 1 residual — a progress-making
        submit, so it is charge-free (Path B'): full_eval_attempts stays 0.
        """
        import app.routers.eval_remote as eval_remote_module
        from app.models.game import Game

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        signal_calls: list[int] = []
        monkeypatch.setattr(eval_remote_module, "_signal_flaw_completion", signal_calls.append)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_SIX_PLY_PGN_142,
            full_eval_attempts=0,  # explicitly under cap
        )
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51500 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        holed_evals: list[dict[str, object]] = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
        holed_evals[6]["eval_cp"] = None  # terminal eval hole -> row 5 (pos_eval[6]) NULL
        holed_evals[6]["eval_mate"] = None

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": holed_evals,
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            body = resp.json()
            assert body["failed_ply_count"] == 1, f"One hole expected: {body}"
            assert body["stamp_complete"] is False, (
                f"Path B (under cap) must not report complete: {body}"
            )

            async with eval_worker_session_maker() as verify:
                game_row = (
                    await verify.execute(
                        select(
                            Game.full_evals_completed_at,
                            Game.full_pv_completed_at,
                            Game.full_eval_attempts,
                        ).where(Game.id == game_id)
                    )
                ).one()
                full_evals_at, full_pv_at, attempts = game_row
                assert full_evals_at is None, (
                    "Path B must NOT stamp full_evals_completed_at with a residual hole"
                )
                assert full_pv_at is None, (
                    "Path B must NOT stamp full_pv_completed_at with a residual hole"
                )
                assert attempts == 0, (
                    f"SEED-139: this submit fills 5 of 6 holes (progress) so it must be "
                    f"charge-free (Path B'), full_eval_attempts must stay 0, got {attempts}"
                )

            assert signal_calls == [], (
                "IN-01: a Path-B (not-yet-complete) submit must NOT signal flaw "
                f"completion, got {signal_calls}"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_holed_batch_at_cap_stamps_with_log_warning(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Path C: the same hole as the Path B test, but
        full_eval_attempts is already at MAX_EVAL_ATTEMPTS - 1 -> the NEXT attempt
        reaches the cap, stamps anyway (no-loop invariant), emits exactly
        one aggregated logger.warning carrying game_id/hole_count/attempts/worker_id,
        and DOES signal flaw completion (stamp_complete=True).

        Also a regression guard that this cap path stays OUT of Sentry — it
        fired ~30x/hour in production for an expected outcome (FLAWCHESS-8B), so the
        capture_message spy must stay empty.

        Rows 0-4 are pre-seeded with the post-move eval this submit would
        write (row p = pos_eval[p + 1] = _BLUNDER_SUBMIT_EVALS_142[p + 1]), leaving
        row 5 NULL to match the nulled terminal eval below. Prior holes = 1
        (row 5), residual = 1 -> a genuine no-progress round, so Path C must still
        fire even though the submit "did nothing" (a naive per-submit charge would
        have fired here too, but a naive progress check that only compared 0-vs-1
        residual holes would wrongly treat this as charge-free).
        """
        import app.routers.eval_remote as eval_remote_module
        from app.models.game import Game
        from app.services.eval_drain import MAX_EVAL_ATTEMPTS

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        signal_calls: list[int] = []
        monkeypatch.setattr(eval_remote_module, "_signal_flaw_completion", signal_calls.append)

        capture_message_calls: list[str] = []
        monkeypatch.setattr(
            eval_remote_module.sentry_sdk,
            "capture_message",
            lambda msg, **kw: capture_message_calls.append(msg),
        )

        user_id = eval_worker_test_user
        assert MAX_EVAL_ATTEMPTS > 1, "test requires MAX_EVAL_ATTEMPTS > 1 for the cap path"
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_SIX_PLY_PGN_142,
            full_eval_attempts=MAX_EVAL_ATTEMPTS - 1,  # ONE more attempt reaches the cap
        )
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {
                    "ply": p,
                    "full_hash": 51600 + p,
                    "eval_cp": _BLUNDER_SUBMIT_EVALS_142[p + 1]["eval_cp"] if p < 5 else None,
                    "eval_mate": _BLUNDER_SUBMIT_EVALS_142[p + 1]["eval_mate"] if p < 5 else None,
                    # Phase 271: the row's own best move marks its position as searched
                    # in an earlier round; an eval alone no longer does.
                    "best_move": _BLUNDER_SUBMIT_EVALS_142[p]["best_move"],
                }
                for p in range(6)
            ],
        )

        holed_evals: list[dict[str, object]] = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
        holed_evals[6]["eval_cp"] = None  # same persistent hole as the Path B test
        holed_evals[6]["eval_mate"] = None

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": holed_evals,
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            with caplog.at_level(logging.WARNING, logger="app.routers.eval_remote"):
                async with _make_client() as client:
                    resp = await client.post(
                        _ATOMIC_SUBMIT_URL,
                        json=payload,
                        headers={
                            "X-Operator-Token": _TEST_TOKEN,
                            "X-Worker-Id": _PATH_C_WORKER_ID,
                        },
                    )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            body = resp.json()
            assert body["failed_ply_count"] == 1, f"One hole expected: {body}"
            assert body["stamp_complete"] is True, (
                f"Path C (cap reached) must report complete despite the hole: {body}"
            )

            async with eval_worker_session_maker() as verify:
                game_row = (
                    await verify.execute(
                        select(Game.full_evals_completed_at, Game.full_pv_completed_at).where(
                            Game.id == game_id
                        )
                    )
                ).one()
                full_evals_at, full_pv_at = game_row
                assert full_evals_at is not None, (
                    "Path C must stamp full_evals_completed_at despite the residual hole"
                )
                assert full_pv_at is not None, (
                    "Path C must stamp full_pv_completed_at despite the residual hole"
                )

            # 260803 NOISE GUARD: this expected cap-path outcome must NOT reach
            # Sentry — it fired ~30x/hour in production (FLAWCHESS-8B, 5550 events)
            # with zero actionable signal, the same mistake FLAWCHESS-5V taught in
            # the drain lane. logger.warning stays a breadcrumb, never an event.
            assert capture_message_calls == [], (
                "the Path-C cap must not Sentry-capture (FLAWCHESS-8B noise), "
                f"got {capture_message_calls}"
            )

            cap_logs = [
                r.getMessage()
                for r in caplog.records
                if r.name == "app.routers.eval_remote" and "MAX_EVAL_ATTEMPTS" in r.getMessage()
            ]
            assert len(cap_logs) == 1, (
                f"Exactly one cap log warning expected, got {len(cap_logs)}: {cap_logs}"
            )
            cap_log = cap_logs[0]
            assert cap_log.startswith(_PATH_C_CAP_MESSAGE), (
                f"unexpected cap log message: {cap_log!r}"
            )
            # The diagnostic payload that used to live in the Sentry `eval` context.
            # worker_id names only the LAST attempter (see the reporter's docstring);
            # the real attribution mechanism is worker_heartbeats.holes_submitted /
            # plies_leased.
            assert f"game_id={game_id}" in cap_log, cap_log
            assert "hole_count=1" in cap_log, cap_log
            assert f"attempts={MAX_EVAL_ATTEMPTS}" in cap_log, cap_log
            assert f"worker_id={_PATH_C_WORKER_ID}" in cap_log, cap_log
            assert f"last_ip={_DEFAULT_CLIENT_ADDR[0]}" in cap_log, cap_log

            assert signal_calls == [user_id], (
                f"Path C (stamp_complete=True) must signal flaw completion, got {signal_calls}"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_no_progress_under_cap_charges_attempt(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Path B (no progress): a submit whose residual hole
        count EQUALS the prior hole count (the game was already at this state) must
        still charge an attempt and leave the game pending — the charge-free carve-
        out (Path B') is strictly for a submit that REDUCES the hole count.

        Rows 0-4 are pre-seeded with the post-move eval this submit re-confirms
        (row p = pos_eval[p + 1]), row 5 stays NULL. Prior holes = 1, residual = 1
        -> no progress.
        """
        import app.routers.eval_remote as eval_remote_module
        from app.models.game import Game

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        signal_calls: list[int] = []
        monkeypatch.setattr(eval_remote_module, "_signal_flaw_completion", signal_calls.append)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_SIX_PLY_PGN_142,
            full_eval_attempts=0,  # under cap
        )
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {
                    "ply": p,
                    "full_hash": 51700 + p,
                    "eval_cp": _BLUNDER_SUBMIT_EVALS_142[p + 1]["eval_cp"] if p < 5 else None,
                    "eval_mate": _BLUNDER_SUBMIT_EVALS_142[p + 1]["eval_mate"] if p < 5 else None,
                    # Phase 271: the row's own best move marks its position as searched
                    # in an earlier round; an eval alone no longer does.
                    "best_move": _BLUNDER_SUBMIT_EVALS_142[p]["best_move"],
                }
                for p in range(6)
            ],
        )

        holed_evals: list[dict[str, object]] = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
        holed_evals[6]["eval_cp"] = None
        holed_evals[6]["eval_mate"] = None

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": holed_evals,
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            body = resp.json()
            assert body["failed_ply_count"] == 1, f"One residual hole expected: {body}"
            assert body["stamp_complete"] is False, f"No-progress submit under cap: {body}"

            async with eval_worker_session_maker() as verify:
                game_row = (
                    await verify.execute(
                        select(
                            Game.full_evals_completed_at,
                            Game.full_pv_completed_at,
                            Game.full_eval_attempts,
                        ).where(Game.id == game_id)
                    )
                ).one()
                full_evals_at, full_pv_at, attempts = game_row
                assert full_evals_at is None, "no-progress submit must not stamp complete"
                assert full_pv_at is None, "no-progress submit must not stamp complete"
                assert attempts == 1, f"no-progress submit must charge an attempt, got {attempts}"

            assert signal_calls == [], (
                f"a pending (not-yet-complete) submit must NOT signal flaw completion, "
                f"got {signal_calls}"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_two_submit_sequence_still_terminates(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Termination proof, exercised end-to-end on ONE game: submit
        1 fills 5 of 6 holes (charge-free, Path B', attempts stays 0), then submit 2
        re-submits the IDENTICAL residual hole (no progress, Path B, attempts -> 1).
        Proves the charge-free carve-out does not defeat the bounded-retry budget —
        the game is still reachable at Path C on a later no-progress submit.
        """
        from app.models.game import Game

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_SIX_PLY_PGN_142,
            full_eval_attempts=0,
        )
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51800 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        holed_evals: list[dict[str, object]] = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
        holed_evals[6]["eval_cp"] = None
        holed_evals[6]["eval_mate"] = None
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": holed_evals,
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                # Submit 1: all 6 rows start NULL, this fills 5 of 6 -> charge-free.
                resp1 = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp1.status_code == 200, f"Expected 200, got {resp1.status_code}"
            assert resp1.json()["failed_ply_count"] == 1

            async with eval_worker_session_maker() as verify:
                attempts_after_1 = (
                    await verify.execute(select(Game.full_eval_attempts).where(Game.id == game_id))
                ).scalar_one()
            assert attempts_after_1 == 0, (
                f"submit 1 fills 5/6 holes and must be charge-free, got {attempts_after_1}"
            )

            async with _make_client() as client:
                # Submit 2: the SAME residual hole re-submitted -> no progress.
                resp2 = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp2.status_code == 200, f"Expected 200, got {resp2.status_code}"
            assert resp2.json()["failed_ply_count"] == 1

            async with eval_worker_session_maker() as verify:
                attempts_after_2 = (
                    await verify.execute(select(Game.full_eval_attempts).where(Game.id == game_id))
                ).scalar_one()
            assert attempts_after_2 == 1, (
                f"submit 2 re-submits the identical residual hole (no progress) and "
                f"must charge an attempt, got {attempts_after_2}"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_progress_at_cap_does_not_reach_path_c(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A progress-making submit at
        full_eval_attempts=MAX_EVAL_ATTEMPTS - 1 must NOT stamp complete and must
        NOT increment full_eval_attempts — Path C must not fire on a submit that
        reduced the hole count, even one attempt away from the cap.
        """
        import app.routers.eval_remote as eval_remote_module
        from app.models.game import Game
        from app.services.eval_drain import MAX_EVAL_ATTEMPTS

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        signal_calls: list[int] = []
        monkeypatch.setattr(eval_remote_module, "_signal_flaw_completion", signal_calls.append)

        capture_message_calls: list[str] = []
        monkeypatch.setattr(
            eval_remote_module.sentry_sdk,
            "capture_message",
            lambda msg, **kw: capture_message_calls.append(msg),
        )

        user_id = eval_worker_test_user
        assert MAX_EVAL_ATTEMPTS > 1, "test requires MAX_EVAL_ATTEMPTS > 1 for the cap path"
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_SIX_PLY_PGN_142,
            full_eval_attempts=MAX_EVAL_ATTEMPTS - 1,  # one more no-progress attempt caps
        )
        # All 6 rows NULL -> this submit is progress-making (fills 5 of 6).
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51900 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        holed_evals: list[dict[str, object]] = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
        holed_evals[6]["eval_cp"] = None
        holed_evals[6]["eval_mate"] = None

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": holed_evals,
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            body = resp.json()
            assert body["failed_ply_count"] == 1, f"One residual hole expected: {body}"
            assert body["stamp_complete"] is False, (
                f"a progress-making submit must NOT reach Path C, even at the cap: {body}"
            )

            async with eval_worker_session_maker() as verify:
                game_row = (
                    await verify.execute(
                        select(
                            Game.full_evals_completed_at,
                            Game.full_pv_completed_at,
                            Game.full_eval_attempts,
                        ).where(Game.id == game_id)
                    )
                ).one()
                full_evals_at, full_pv_at, attempts = game_row
                assert full_evals_at is None, "progress at the cap must not stamp complete"
                assert full_pv_at is None, "progress at the cap must not stamp complete"
                assert attempts == MAX_EVAL_ATTEMPTS - 1, (
                    f"a progress-making submit must not increment full_eval_attempts, "
                    f"got {attempts}"
                )

            assert signal_calls == [], (
                f"a pending submit must NOT signal flaw completion, got {signal_calls}"
            )
            assert capture_message_calls == [], (
                f"a pending submit must NOT Sentry-capture, got {capture_message_calls}"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_drops_blob_for_non_flaw_ply(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A blob_nodes token for an in-range ply the server does not classify as a
        flaw -> silently dropped (no matching game_flaws row to update), no error —
        the worker's local hint-classify is expected to sometimes diverge from the
        server's authoritative classify.
        """
        from app.models.game_flaw import GameFlaw

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51300 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": list(_BLUNDER_SUBMIT_EVALS_142),
            "blob_nodes": [
                {
                    # ply 0 is a real ply of this game but not the ply-2 flaw.
                    "token": "0:missed:0",
                    "best_cp": 10,
                    "best_mate": None,
                    "second_cp": None,
                    "second_mate": None,
                    "second_uci": None,
                }
            ],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, (
                f"Non-flaw-ply token must be dropped, not rejected: "
                f"got {resp.status_code} {resp.text}"
            )

            async with eval_worker_session_maker() as verify:
                flaw_plies = (
                    (await verify.execute(select(GameFlaw.ply).where(GameFlaw.game_id == game_id)))
                    .scalars()
                    .all()
                )
                assert list(flaw_plies) == [2], (
                    f"Only the real ply-2 flaw must exist; got {list(flaw_plies)}"
                )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_foreign_token_rejected(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A token whose flaw_ply falls outside the game's ply range -> 422, nothing
        persisted (tamper guard, mirrors _apply_flaw_blob_submit's foreign-token
        precedent, whose own test uses an equally out-of-range flaw_ply=99).
        """
        from app.models.game import Game
        from app.models.game_flaw import GameFlaw

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51400 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": list(_BLUNDER_SUBMIT_EVALS_142),
            "blob_nodes": [
                {
                    # flaw_ply=99 is far beyond this 6-ply game — structurally foreign.
                    "token": "99:missed:0",
                    "best_cp": 50,
                    "best_mate": None,
                    "second_cp": None,
                    "second_mate": None,
                    "second_uci": None,
                }
            ],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 422, (
                f"Foreign token must be rejected with 422 (T-147-02). "
                f"Got {resp.status_code}: {resp.text}"
            )

            async with eval_worker_session_maker() as verify:
                flaw_count = (
                    await verify.execute(
                        select(sa.func.count())
                        .select_from(GameFlaw)
                        .where(GameFlaw.game_id == game_id)
                    )
                ).scalar_one()
                assert flaw_count == 0, "Rejection must happen before any write"

                full_evals_at = (
                    await verify.execute(
                        select(Game.full_evals_completed_at).where(Game.id == game_id)
                    )
                ).scalar_one()
                assert full_evals_at is None, "No partial write on a rejected submit"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_second_best_out_of_range_422(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A second_best entry whose ply falls outside the
        game's ply range (0 <= ply < game_length) -> 422, no game_best_moves rows
        written (mirrors test_atomic_submit_foreign_token_rejected's blob-node
        precedent, using an equally out-of-range ply == game_length)."""
        from app.models.game import Game
        from app.models.game_best_move import GameBestMove

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51500 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 2,
            "evals": list(_BLUNDER_SUBMIT_EVALS_142),
            "blob_nodes": [],
            "second_best": [
                {
                    # ply == game_length (6) is one past this 6-ply game's last real
                    # ply — structurally out of range.
                    "ply": 6,
                    "second_cp": -50,
                    "second_mate": None,
                    "second_uci": "d2d4",
                }
            ],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 422, (
                f"Out-of-range second_best ply must be rejected with 422 (T-177-01). "
                f"Got {resp.status_code}: {resp.text}"
            )

            async with eval_worker_session_maker() as verify:
                best_move_count = (
                    await verify.execute(
                        select(sa.func.count())
                        .select_from(GameBestMove)
                        .where(GameBestMove.game_id == game_id)
                    )
                ).scalar_one()
                assert best_move_count == 0, "Rejection must happen before any write"

                full_evals_at = (
                    await verify.execute(
                        select(Game.full_evals_completed_at).where(Game.id == game_id)
                    )
                ).scalar_one()
                assert full_evals_at is None, "No partial write on a rejected submit"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_over_cap_payload_rejected_by_schema(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """An evals list beyond MAX_SUBMIT_EVALS is rejected by Pydantic validation
        before the handler runs, so an over-cap payload can never reach a partial
        write. The primary defense is /atomic-lease's own over-cap sentinel
        (an over-cap game is never even issued a lease); this covers
        /atomic-submit's own structural cap as defense-in-depth for a worker that
        posts directly without going through /atomic-lease.
        """
        from app.models.game import Game
        from app.schemas.eval_remote import MAX_SUBMIT_EVALS

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)

        oversized_evals = [
            {"ply": p, "eval_cp": 0, "eval_mate": None, "best_move": None, "pv": None}
            for p in range(MAX_SUBMIT_EVALS + 1)
        ]
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": oversized_evals,
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 422, (
                f"Over-cap evals list must be rejected by schema validation, "
                f"got {resp.status_code}: {resp.text}"
            )

            async with eval_worker_session_maker() as verify:
                full_evals_at = (
                    await verify.execute(
                        select(Game.full_evals_completed_at).where(Game.id == game_id)
                    )
                ).scalar_one()
                assert full_evals_at is None, "No write must occur for a schema-rejected payload"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_with_job_id_stamps_eval_jobs(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A real leased job_id on /atomic-submit stamps eval_jobs.status='completed'
        with completed_at set.

        _apply_atomic_submit's eval_jobs stamp is guarded by WHERE status='leased'.
        """
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": ply, "full_hash": 52000 + ply, "eval_cp": None, "eval_mate": None}
                for ply in range(4)
            ],
        )

        # Seed an eval_jobs row with status='leased' to simulate a claimed tier-1 job.
        job_id = await _seed_eval_job(eval_worker_session_maker, game_id, user_id, status="leased")

        evals = [
            {"ply": p, "eval_cp": 10 + p, "eval_mate": None, "best_move": "a2a3", "pv": None}
            for p in range(5)
        ]
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": evals,
            "blob_nodes": [],
            "job_id": job_id,
        }

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert response.status_code == 200, (
                f"Expected 200, got {response.status_code}: {response.text}"
            )
            body = response.json()
            assert body["stamp_complete"] is True, f"stamp_complete should be True: {body}"

            job_row = await _get_eval_job(eval_worker_session_maker, job_id)
            assert job_row is not None, f"eval_jobs row {job_id} must exist"
            assert job_row["status"] == "completed", (
                f"eval_jobs status should be 'completed', got {job_row['status']!r}"
            )
            assert job_row["completed_at"] is not None, (
                "eval_jobs.completed_at must be set after stamping"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_late_job_id_is_noop(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A late/stale job_id (already completed or re-leased) is a no-op, not a
        corruption.

        Seeds an eval_jobs row with status='completed' (simulates a race where the
        lease expired and another worker already completed the job). The
        WHERE status='leased' guard must make the stamp UPDATE a no-op.
        """
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": ply, "full_hash": 52100 + ply, "eval_cp": None, "eval_mate": None}
                for ply in range(4)
            ],
        )

        # Seed an eval_jobs row with status='completed' — not 'leased'.
        job_id = await _seed_eval_job(
            eval_worker_session_maker, game_id, user_id, status="completed"
        )

        evals = [
            {"ply": p, "eval_cp": 10 + p, "eval_mate": None, "best_move": "a2a3", "pv": None}
            for p in range(5)
        ]
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": evals,
            "blob_nodes": [],
            "job_id": job_id,
        }

        job_before = await _get_eval_job(eval_worker_session_maker, job_id)
        assert job_before is not None
        assert job_before["status"] == "completed"

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert response.status_code == 200, (
                f"Expected 200, got {response.status_code}: {response.text}"
            )

            job_after = await _get_eval_job(eval_worker_session_maker, job_id)
            assert job_after is not None
            assert job_after["status"] == "completed", (
                f"Status must remain 'completed' after a late submit; got {job_after['status']!r}"
            )
            assert job_after["completed_at"] == job_before["completed_at"], (
                "completed_at must be unchanged after a late submit no-op"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_without_job_id_does_not_touch_eval_jobs(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """job_id=None (tier-3 pick) never touches eval_jobs.

        Seeds a separate eval_jobs row (status='leased') unrelated to the game being
        submitted, then submits with job_id=None. Verifies the seeded row is
        unchanged.
        """
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user

        # Game that will be submitted.
        game_id = await _insert_game(eval_worker_session_maker, user_id)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": ply, "full_hash": 52200 + ply, "eval_cp": None, "eval_mate": None}
                for ply in range(4)
            ],
        )

        # A second game/job to verify eval_jobs is not touched.
        sentinel_game_id = await _insert_game(eval_worker_session_maker, user_id)
        sentinel_job_id = await _seed_eval_job(
            eval_worker_session_maker, sentinel_game_id, user_id, status="leased"
        )

        evals = [
            {"ply": p, "eval_cp": 10 + p, "eval_mate": None, "best_move": "a2a3", "pv": None}
            for p in range(5)
        ]
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": evals,
            "blob_nodes": [],
            "job_id": None,
        }

        try:
            async with _make_client() as client:
                response = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert response.status_code == 200, (
                f"Expected 200, got {response.status_code}: {response.text}"
            )

            sentinel_row = await _get_eval_job(eval_worker_session_maker, sentinel_job_id)
            assert sentinel_row is not None
            assert sentinel_row["status"] == "leased", (
                f"Sentinel eval_jobs status must remain 'leased' after tier-3 submit "
                f"(job_id=None); got {sentinel_row['status']!r}"
            )
            assert sentinel_row["completed_at"] is None, (
                "Sentinel eval_jobs.completed_at must stay NULL after tier-3 submit"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id, sentinel_game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_game_deleted_mid_submit_returns_404(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """FLAWCHESS-A0: a game deleted between the read phase and the write
        session commit (the widest window is the CPU-heavy
        _build_best_move_candidates call, which runs before the write session
        opens) maps to 404 "Game not found" instead of an unhandled
        IntegrityError on game_best_moves_game_id_fkey. Nothing is written:
        the games row stays gone, zero game_best_moves rows, zero game_flaws
        rows.

        Reverting commit_unless_game_deleted's wiring in
        app/routers/eval_remote.py reproduces the real prod IntegrityError
        here (apply_full_eval's _upsert_best_move_rows tries to insert the
        fake builder's row against the now-deleted game_id).
        """
        import app.routers.eval_remote as eval_remote_module
        from app.models.game import Game
        from app.models.game_flaw import GameFlaw

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": 51400 + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )

        async def _fake_build_best_move_candidates(
            game_id_arg: int,
            targets: Any,
            engine_result_map: Any,
            second_best_map: Any,
            source: str = "worker-submit-fallback",
        ) -> list[dict[str, Any]]:
            # Simulate the owner deleting the game while this CPU-heavy step
            # (which runs BEFORE the write session opens) is in flight.
            await _delete_games(eval_worker_session_maker, [game_id_arg])
            return [
                {
                    "game_id": game_id_arg,
                    "ply": 2,
                    "maia_prob": 0.42,
                    "best_cp": 30,
                    "best_mate": None,
                    "second_cp": -100,
                    "second_mate": None,
                }
            ]

        monkeypatch.setattr(
            eval_remote_module, "_build_best_move_candidates", _fake_build_best_move_candidates
        )

        try:
            payload = {
                "game_id": game_id,
                "sf_version": "Stockfish 18",
                "worker_schema_version": 1,
                "evals": list(_BLUNDER_SUBMIT_EVALS_142),
                "blob_nodes": [],
                "job_id": None,
            }

            async with _make_client() as client:
                resp = await client.post(
                    _ATOMIC_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )

            assert resp.status_code == 404, f"Expected 404, got {resp.status_code}: {resp.text}"
            assert resp.json()["detail"] == "Game not found"

            async with eval_worker_session_maker() as verify:
                game_row = (
                    await verify.execute(select(Game.id).where(Game.id == game_id))
                ).scalar_one_or_none()
                assert game_row is None, "games row must stay deleted"

                flaw_count = (
                    await verify.execute(
                        select(func.count())
                        .select_from(GameFlaw)
                        .where(GameFlaw.game_id == game_id)
                    )
                ).scalar_one()
                assert flaw_count == 0

            assert await _count_game_best_moves(eval_worker_session_maker, game_id) == 0
        finally:
            # Idempotent — the game is already gone by the time we get here.
            await _delete_games(eval_worker_session_maker, [game_id])

    # ── Phase 247 (D-08/D-13): Maia flaw scoring after /atomic-submit ──────────────

    async def _submit_blunder_game_for_maia(
        self,
        session_maker: async_sessionmaker[AsyncSession],
        user_id: int,
        hash_base: int,
    ) -> tuple[int, httpx.Response]:
        """Seed the 6-ply blunder game with rating metadata and POST its /atomic-submit.

        Returns (game_id, response). Caller owns cleanup of game_id. The ratings and
        time-control bucket are what the Maia scorer needs to pin the Elo (no_rating
        otherwise leaves every flaw all-NULL).
        """
        from app.models.game import Game

        game_id = await _insert_game(session_maker, user_id, pgn=_SIX_PLY_PGN_142)
        await _insert_game_positions(
            session_maker,
            user_id,
            game_id,
            [
                {"ply": p, "full_hash": hash_base + p, "eval_cp": None, "eval_mate": None}
                for p in range(6)
            ],
        )
        async with session_maker() as rating_session:
            await rating_session.execute(
                sa.update(Game)
                .where(Game.id == game_id)
                .values(white_rating=1500, black_rating=1500, time_control_bucket="blitz")
            )
            await rating_session.commit()
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": 1,
            "evals": list(_BLUNDER_SUBMIT_EVALS_142),
            "blob_nodes": [],
            "job_id": None,
        }
        async with _make_client() as client:
            resp = await client.post(
                _ATOMIC_SUBMIT_URL, json=payload, headers={"X-Operator-Token": _TEST_TOKEN}
            )
        return game_id, resp

    async def _read_maia_state(
        self, session_maker: async_sessionmaker[AsyncSession], game_id: int
    ) -> tuple[list[Any], datetime | None]:
        """Return (game_flaws rows, games.maia_flaws_completed_at) for the game."""
        from app.models.game import Game
        from app.models.game_flaw import GameFlaw

        async with session_maker() as verify:
            flaws = list(
                (await verify.execute(select(GameFlaw).where(GameFlaw.game_id == game_id)))
                .scalars()
                .all()
            )
            stamp = (
                await verify.execute(select(Game.maia_flaws_completed_at).where(Game.id == game_id))
            ).scalar_one()
        return flaws, stamp

    @pytest.mark.asyncio
    async def test_atomic_submit_maia_flaw_scores_and_stamps(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Tracer (D-08/D-13): a Maia-loaded /atomic-submit scores every game_flaws row
        of the game after the apply commit and stamps games.maia_flaws_completed_at;
        the response body is the usual one."""
        import app.services.eval_apply as eval_apply_module
        from app.services import maia_engine, maia_flaw_scoring
        from tests.services.maia_fakes import fake_full_policy

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(maia_engine, "_session", object())
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.15)
        monkeypatch.setattr(maia_flaw_scoring, "full_policy", fake_full_policy)

        game_id, resp = await self._submit_blunder_game_for_maia(
            eval_worker_session_maker, eval_worker_test_user, 61100
        )
        try:
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            body = resp.json()
            assert body["game_id"] == game_id
            assert body["flaws_written"] >= 1

            flaws, stamp = await self._read_maia_state(eval_worker_session_maker, game_id)
            assert flaws, "the blunder eval sequence must classify at least one flaw"
            for flaw in flaws:
                assert flaw.maia_played_prob is not None
            assert stamp is not None, "a completed Maia pass must stamp the game"
            # Phase 250 (D-07): the same pass writes the facepalm values and both facepalm stamps.
            scored = await assert_maia_lane_state(eval_worker_session_maker, game_id)
            assert scored >= 1, "the seed holds a user-side blunder (white ply 2)"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_maia_flaw_absent_leaves_unstamped(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """D-05: with no Maia session the submit still returns 200 but writes no Maia
        column and leaves the stamp NULL."""
        import app.services.eval_apply as eval_apply_module
        from app.services import maia_engine, maia_flaw_scoring
        from tests.services.maia_fakes import fake_full_policy

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(maia_engine, "_session", None)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: None)
        monkeypatch.setattr(maia_flaw_scoring, "full_policy", fake_full_policy)

        game_id, resp = await self._submit_blunder_game_for_maia(
            eval_worker_session_maker, eval_worker_test_user, 61200
        )
        try:
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            flaws, stamp = await self._read_maia_state(eval_worker_session_maker, game_id)
            assert flaws
            for flaw in flaws:
                for col in _MAIA_FLAW_COLUMNS:
                    assert getattr(flaw, col) is None, col
            assert stamp is None, "a Maia-absent submit must never stamp"
            await assert_maia_lane_state(eval_worker_session_maker, game_id, expect_stamped=False)
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_atomic_submit_maia_flaw_scorer_error_still_200(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A Maia fault inside the post-commit scorer never turns the submit into a 5xx:
        evals and flaws stay committed and the game stays unstamped."""
        import app.services.eval_apply as eval_apply_module
        from app.services import maia_engine, maia_flaw_scoring

        def _boom(fen: str, elo: float) -> dict[str, float]:
            raise RuntimeError("simulated Maia inference failure")

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(maia_engine, "_session", object())
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.15)
        monkeypatch.setattr(maia_flaw_scoring, "full_policy", _boom)

        game_id, resp = await self._submit_blunder_game_for_maia(
            eval_worker_session_maker, eval_worker_test_user, 61300
        )
        try:
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            flaws, stamp = await self._read_maia_state(eval_worker_session_maker, game_id)
            assert flaws, "the flaw rows must stay committed despite the scorer error"
            for flaw in flaws:
                for col in _MAIA_FLAW_COLUMNS:
                    assert getattr(flaw, col) is None, col
            assert stamp is None, "a failed scorer pass must not stamp"
            gp = await _get_game_position(eval_worker_session_maker, game_id, 1)
            assert gp is not None and gp["eval_cp"] is not None, "evals must stay committed"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


# ─── Blob assembly from worker results ───


class TestBlobAssemblyHelper:
    """Unit tests for _assemble_flaw_blobs_from_submit (pure CPU helper).

    Tests:
    - test_blob_assembly_full_sequence_assembles_pvnodes: k=0..N sequence with
      second_uci=None→"" conversion.
    - test_blob_assembly_sentinel_line_returns_empty: (flaw_ply, line) in sentinel_lines → [].
    - test_blob_assembly_missing_node0_returns_empty: no k=0 result → [].
    - test_blob_assembly_missed_allowed_stay_distinct: "10:missed:2" and "10:allowed:2"
      stay distinct (all three token components are used as index key).
    """

    def test_blob_assembly_full_sequence_assembles_pvnodes(self) -> None:
        """Even-k sequence assembles a full-index PvNode list with odd placeholders;
        second_uci=None maps to su=''."""
        from app.schemas.eval_remote import FlawBlobSubmitEval
        from app.services.eval_drain import _assemble_flaw_blobs_from_submit

        evals = [
            FlawBlobSubmitEval(
                token="10:missed:0",
                best_cp=150,
                best_mate=None,
                second_cp=50,
                second_mate=None,
                second_uci=None,  # None on the wire → su="" in PvNode
            ),
            FlawBlobSubmitEval(
                token="10:missed:2",
                best_cp=100,
                best_mate=None,
                second_cp=20,
                second_mate=None,
                second_uci="d2d4",
            ),
        ]
        blob_map = _assemble_flaw_blobs_from_submit(42, evals, sentinel_lines=set())

        assert 10 in blob_map, "flaw_ply=10 must appear in blob_map"
        allowed_blob, missed_blob = blob_map[10]
        # missed: even nodes k=0, k=2 submitted → 3-element list with an odd placeholder
        # at index 1 (slim blob keeps the gate's solver-node indices aligned).
        assert len(missed_blob) == 3, f"Expected 3 missed nodes, got {len(missed_blob)}"
        assert missed_blob[0]["b"] == 150
        assert missed_blob[0]["su"] == "", "None second_uci must map to '' (Pitfall 3)"
        assert missed_blob[1] == {"b": None, "bm": None, "s": None, "sm": None, "su": ""}, (
            "Odd index must be the all-None defender placeholder (SEED-079)"
        )
        assert missed_blob[2]["b"] == 100
        assert missed_blob[2]["su"] == "d2d4"
        # allowed: no tokens submitted → no node-0 → []
        assert allowed_blob == [], "No allowed tokens submitted → blob should be []"

    def test_blob_assembly_sentinel_line_returns_empty(self) -> None:
        """Line in sentinel_lines gets [] regardless of submitted evals."""
        from app.schemas.eval_remote import FlawBlobSubmitEval
        from app.services.eval_drain import _assemble_flaw_blobs_from_submit

        evals = [
            FlawBlobSubmitEval(
                token="10:allowed:0",
                best_cp=100,
                best_mate=None,
                second_cp=None,
                second_mate=None,
                second_uci=None,
            ),
        ]
        sentinel_lines: set[tuple[int, str]] = {(10, "missed")}  # missed is un-fillable
        blob_map = _assemble_flaw_blobs_from_submit(42, evals, sentinel_lines)

        assert 10 in blob_map
        allowed_blob, missed_blob = blob_map[10]
        assert missed_blob == [], "Sentinel line must produce [] (D-06)"
        assert len(allowed_blob) == 1, "Non-sentinel allowed line must have real blob"

    def test_blob_assembly_missing_node0_returns_empty(self) -> None:
        """Line missing node-0 result gets [] (can't start the PvNode sequence)."""
        from app.schemas.eval_remote import FlawBlobSubmitEval
        from app.services.eval_drain import _assemble_flaw_blobs_from_submit

        # Submit k=1 but not k=0 — no start node → can't assemble
        evals = [
            FlawBlobSubmitEval(
                token="5:missed:1",
                best_cp=100,
                best_mate=None,
                second_cp=None,
                second_mate=None,
                second_uci=None,
            ),
        ]
        blob_map = _assemble_flaw_blobs_from_submit(42, evals, sentinel_lines=set())

        assert 5 in blob_map
        _allowed, missed_blob = blob_map[5]
        assert missed_blob == [], "Missing node-0 → no blob sequence can be built → []"

    def test_blob_assembly_missed_allowed_stay_distinct(self) -> None:
        """Tokens '10:missed:0' and '10:allowed:0' are distinct keys (all 3 components)."""
        from app.schemas.eval_remote import FlawBlobSubmitEval
        from app.services.eval_drain import _assemble_flaw_blobs_from_submit

        evals = [
            FlawBlobSubmitEval(
                token="10:missed:0",
                best_cp=50,
                best_mate=None,
                second_cp=10,
                second_mate=None,
                second_uci="e2e4",  # missed line marker
            ),
            FlawBlobSubmitEval(
                token="10:allowed:0",
                best_cp=200,
                best_mate=None,
                second_cp=80,
                second_mate=None,
                second_uci="d2d4",  # allowed line marker
            ),
        ]
        blob_map = _assemble_flaw_blobs_from_submit(42, evals, sentinel_lines=set())

        assert 10 in blob_map
        allowed_blob, missed_blob = blob_map[10]
        # missed and allowed must NOT overwrite each other
        assert len(missed_blob) == 1
        assert missed_blob[0]["b"] == 50
        assert missed_blob[0]["su"] == "e2e4"
        assert len(allowed_blob) == 1
        assert allowed_blob[0]["b"] == 200
        assert allowed_blob[0]["su"] == "d2d4"


# ─── /flaw-blob-submit endpoint tests ────

_FLAW_BLOB_SUBMIT_URL = "/api/eval/remote/flaw-blob-submit"


class TestFlawBlobSubmitEndpoint:
    """POST /eval/remote/flaw-blob-submit endpoint.

    Tests:
    - test_blob_submit_requires_operator_token: missing/wrong token → 403/401.
    - test_blob_submit_game_not_found: unknown game_id → 404.
    - test_blob_submit_roundtrip_writes_blobs: lease→submit writes blobs + tactic tags.
    - test_blob_submit_sentinel_line_gets_empty_blob: NULL-PV allowed line gets [],
      submitted missed line gets real blob (mixed-game sentinel).
    - test_blob_submit_foreign_token_rejected: token not from lease → 422.
    - test_blob_submit_idempotent: second submit of same game → 200, blobs_written=0
      (no NULL-blob flaws remain → no-op).
    """

    @pytest.mark.asyncio
    async def test_blob_submit_requires_operator_token(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Missing operator token → 403 (fail-closed); wrong token → 401."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", "")
        async with _make_client() as client:
            resp = await client.post(
                _FLAW_BLOB_SUBMIT_URL,
                json={"game_id": 1, "sf_version": "Stockfish 18", "evals": []},
            )
        assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        async with _make_client() as client:
            resp = await client.post(
                _FLAW_BLOB_SUBMIT_URL,
                json={"game_id": 1, "sf_version": "Stockfish 18", "evals": []},
                headers={"X-Operator-Token": "bad-token"},
            )
        assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"

    @pytest.mark.asyncio
    async def test_blob_submit_game_not_found(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        """Unknown game_id → 404."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        async with _make_client() as client:
            resp = await client.post(
                _FLAW_BLOB_SUBMIT_URL,
                json={"game_id": 999999999, "sf_version": "Stockfish 18", "evals": []},
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 404, f"Expected 404, got {resp.status_code}: {resp.text}"

    @pytest.mark.asyncio
    async def test_blob_submit_roundtrip_writes_blobs(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Lease→submit roundtrip writes non-NULL blobs and updates tactic tag columns."""
        import app.routers.eval_remote as eval_remote_module
        from app.models.game_flaw import GameFlaw

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        # Insert PV strings + basic positions for positions list
        for ply, pv in [(0, None), (1, None), (2, _WALKABLE_PV_PLY2), (3, _WALKABLE_PV_PLY3)]:
            await _insert_game_position_pv(eval_worker_session_maker, user_id, game_id, ply, pv)

        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )

        try:
            # Step 1: lease
            async with _make_client() as client:
                lease_resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert lease_resp.status_code == 200, f"Lease failed: {lease_resp.text}"
            lease_positions = lease_resp.json()["positions"]
            assert len(lease_positions) > 0, "Expected non-empty lease positions"

            # Step 2: submit worker evals (one per leased token)
            submit_evals = [
                {
                    "token": pos["token"],
                    "best_cp": 80,
                    "best_mate": None,
                    "second_cp": None,
                    "second_mate": None,
                    "second_uci": None,
                }
                for pos in lease_positions
            ]
            async with _make_client() as client:
                submit_resp = await client.post(
                    _FLAW_BLOB_SUBMIT_URL,
                    json={"game_id": game_id, "sf_version": "Stockfish 18", "evals": submit_evals},
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert submit_resp.status_code == 200, (
                f"Submit failed: {submit_resp.status_code} {submit_resp.text}"
            )
            body = submit_resp.json()
            assert body["game_id"] == game_id
            assert body["blobs_written"] >= 1, "At least one blob must be written"

            # Step 3: verify blobs are non-NULL in DB
            async with eval_worker_session_maker() as verify:
                flaw_rows = (
                    await verify.execute(
                        sa.select(
                            GameFlaw.ply,
                            GameFlaw.allowed_pv_lines,
                            GameFlaw.missed_pv_lines,
                        ).where(GameFlaw.game_id == game_id)
                    )
                ).all()

            assert len(flaw_rows) == 1, f"Expected 1 flaw row, got {len(flaw_rows)}"
            _ply, allowed, missed = flaw_rows[0]
            assert allowed is not None, "allowed_pv_lines must be non-NULL after submit (D-01)"
            assert missed is not None, "missed_pv_lines must be non-NULL after submit (D-01)"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    # ── Phase 247 (D-14): re-score after a late blob submit fills maia_second ──────

    async def _seed_stamped_blob_game_for_maia(
        self,
        monkeypatch: pytest.MonkeyPatch,
        session_maker: async_sessionmaker[AsyncSession],
        user_id: int,
        *,
        best_move: str,
    ) -> int:
        """Seed a tier-4 blob game whose flaw is Maia-scored and stamped, with
        missed_pv_lines still NULL (the D-14 starting state).

        The flaw at ply 2 sits on the position after 1. e4 e5 (white to move, played
        g1f3). game_positions.best_move at ply 2 is set to `best_move`. The initial
        scoring pass runs through the real shared scorer (targets=None, PGN replay) with
        the fake policy and a sentinel Maia session. Caller owns cleanup of the game.
        """
        import app.routers.eval_remote as eval_remote_module
        from app.models.game import Game
        from app.models.game_flaw import GameFlaw
        from app.models.game_position import GamePosition
        from app.services import maia_engine, maia_flaw_scoring
        from tests.services.maia_fakes import fake_full_policy

        monkeypatch.setattr(maia_engine, "_session", object())
        monkeypatch.setattr(maia_flaw_scoring, "full_policy", fake_full_policy)

        game_id = await _insert_game(
            session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(session_maker, user_id, game_id, ply=2)
        for ply, pv in [(0, None), (1, None), (2, _WALKABLE_PV_PLY2), (3, _WALKABLE_PV_PLY3)]:
            await _insert_game_position_pv(session_maker, user_id, game_id, ply, pv)

        # The helper's placeholder flaw FEN is the position after 1. e4; the scorer's
        # fen_mismatch guard needs the real pre-move placement at ply 2 (after 1. e4 e5).
        pre_flaw_board = chess.Board()
        pre_flaw_board.push_san("e4")
        pre_flaw_board.push_san("e5")
        async with session_maker() as session:
            await session.execute(
                sa.update(Game)
                .where(Game.id == game_id)
                .values(white_rating=1500, black_rating=1500, time_control_bucket="blitz")
            )
            await session.execute(
                sa.update(GameFlaw)
                .where(GameFlaw.game_id == game_id)
                .values(fen=pre_flaw_board.board_fen())
            )
            await session.execute(
                sa.update(GamePosition)
                .where(GamePosition.game_id == game_id, GamePosition.ply == 2)
                .values(best_move=best_move)
            )
            await session.commit()

        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )
        stamped = await maia_flaw_scoring.score_game_flaws_after_apply(
            session_maker, game_id, targets=None, source="backfill"
        )
        assert stamped, "the pre-seed scoring pass must stamp the game"
        return game_id

    async def _lease_blob_evals(
        self, *, missed_node0_second_uci: str | None
    ) -> list[dict[str, object]]:
        """Lease the game's blob positions and build one worker eval per token.

        Only the missed node-0 token carries `missed_node0_second_uci`; the worker
        payload controls the su that ends up in missed_pv_lines[0].
        """
        async with _make_client() as client:
            lease_resp = await client.post(
                _FLAW_BLOB_LEASE_URL,
                params=_CURRENT_WORKER_PARAMS,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert lease_resp.status_code == 200, f"Lease failed: {lease_resp.status_code}"
        return [
            {
                "token": pos["token"],
                "best_cp": 80,
                "best_mate": None,
                "second_cp": None,
                "second_mate": None,
                "second_uci": missed_node0_second_uci if pos["token"] == "2:missed:0" else None,
            }
            for pos in lease_resp.json()["positions"]
        ]

    async def _submit_blob_evals(
        self, game_id: int, evals: list[dict[str, object]]
    ) -> httpx.Response:
        async with _make_client() as client:
            return await client.post(
                _FLAW_BLOB_SUBMIT_URL,
                json={"game_id": game_id, "sf_version": "Stockfish 18", "evals": evals},
                headers={"X-Operator-Token": _TEST_TOKEN},
            )

    async def _lease_and_submit_blobs(
        self, game_id: int, *, missed_node0_second_uci: str | None
    ) -> httpx.Response:
        evals = await self._lease_blob_evals(missed_node0_second_uci=missed_node0_second_uci)
        return await self._submit_blob_evals(game_id, evals)

    async def _read_flaw_maia_values(
        self, session_maker: async_sessionmaker[AsyncSession], game_id: int
    ) -> tuple[dict[str, Any], datetime | None]:
        """Return (the ply-2 flaw's Maia values, games.maia_flaws_completed_at)."""
        from app.models.game import Game
        from app.models.game_flaw import GameFlaw

        async with session_maker() as verify:
            flaw = (
                await verify.execute(
                    select(GameFlaw).where(GameFlaw.game_id == game_id, GameFlaw.ply == 2)
                )
            ).scalar_one()
            stamp = (
                await verify.execute(select(Game.maia_flaws_completed_at).where(Game.id == game_id))
            ).scalar_one()
        return {col: getattr(flaw, col) for col in _MAIA_FLAW_COLUMNS}, stamp

    @pytest.mark.asyncio
    async def test_blob_submit_maia_flaw_rescore_keeps_values_and_stamps(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """D-14 (250 D-11): a late blob submit re-scores the already-stamped game. The played
        probability is deterministic, so it is unchanged, and the game keeps all its stamps and
        its facepalm values (the re-score still goes through the shared hook)."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        game_id = await self._seed_stamped_blob_game_for_maia(
            monkeypatch, eval_worker_session_maker, eval_worker_test_user, best_move="d2d4"
        )
        try:
            before, stamp_before = await self._read_flaw_maia_values(
                eval_worker_session_maker, game_id
            )
            assert before["maia_played_prob"] is not None
            assert stamp_before is not None
            # The seed's user-side blunder (white ply 2) has a legal reply, so it carries a spread.
            assert await assert_maia_lane_state(eval_worker_session_maker, game_id) == 1

            resp = await self._lease_and_submit_blobs(game_id, missed_node0_second_uci="b1c3")
            assert resp.status_code == 200, f"Submit failed: {resp.status_code} {resp.text}"
            assert resp.json()["blobs_written"] >= 1

            after, stamp_after = await self._read_flaw_maia_values(
                eval_worker_session_maker, game_id
            )
            assert after == before
            assert stamp_after is not None, "the game must stay stamped after the re-score"
            assert await assert_maia_lane_state(eval_worker_session_maker, game_id) == 1
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_submit_maia_flaw_idempotent_no_rescore(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """D-14 boundary: the repeated identical submit hits the idempotent early return
        (blobs_written=0), never calls the scorer, and leaves the values unchanged."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        game_id = await self._seed_stamped_blob_game_for_maia(
            monkeypatch, eval_worker_session_maker, eval_worker_test_user, best_move="d2d4"
        )

        real_scorer = eval_remote_module.score_game_flaws_after_apply
        calls: list[str] = []

        async def _spy(*args: Any, **kwargs: Any) -> bool:
            calls.append(kwargs["source"])
            return await real_scorer(*args, **kwargs)

        monkeypatch.setattr(eval_remote_module, "score_game_flaws_after_apply", _spy)
        try:
            evals = await self._lease_blob_evals(missed_node0_second_uci="b1c3")
            resp1 = await self._submit_blob_evals(game_id, evals)
            assert resp1.status_code == 200
            assert resp1.json()["blobs_written"] >= 1
            assert calls == ["flaw_blob_submit"], "the first submit must re-score exactly once"
            values_after_first, stamp_after_first = await self._read_flaw_maia_values(
                eval_worker_session_maker, game_id
            )

            resp2 = await self._submit_blob_evals(game_id, evals)
            assert resp2.status_code == 200
            assert resp2.json()["blobs_written"] == 0
            assert calls == ["flaw_blob_submit"], "the idempotent no-op must not call the scorer"
            values_after_second, stamp_after_second = await self._read_flaw_maia_values(
                eval_worker_session_maker, game_id
            )
            assert values_after_second == values_after_first
            assert stamp_after_second == stamp_after_first
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_submit_maia_flaw_absent_noop(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """D-05: with no Maia session the blob submit succeeds unchanged and leaves every
        Maia column (and the stamp) exactly as it was."""
        from app.services import maia_engine

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        game_id = await self._seed_stamped_blob_game_for_maia(
            monkeypatch, eval_worker_session_maker, eval_worker_test_user, best_move="d2d4"
        )
        try:
            before = await self._read_flaw_maia_values(eval_worker_session_maker, game_id)
            monkeypatch.setattr(maia_engine, "_session", None)

            resp = await self._lease_and_submit_blobs(game_id, missed_node0_second_uci="b1c3")
            assert resp.status_code == 200
            assert resp.json()["blobs_written"] >= 1

            after = await self._read_flaw_maia_values(eval_worker_session_maker, game_id)
            assert after == before
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_submit_sentinel_line_gets_empty_blob(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Mixed game: allowed line with NULL PV gets sentinel [], missed (walkable) gets real blob."""
        import app.routers.eval_remote as eval_remote_module
        from app.models.game_flaw import GameFlaw

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        # missed line (ply=2): walkable PV → leased to worker
        # allowed line (ply=3): no PV row inserted → NULL pv → 1-node walk → sentinel
        for ply, pv in [(0, None), (1, None), (2, _WALKABLE_PV_PLY2)]:
            await _insert_game_position_pv(eval_worker_session_maker, user_id, game_id, ply, pv)
        # ply=3 NOT inserted → pv_at_ply.get(3) is None → sentinel for allowed line

        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )

        try:
            # Lease: should return only missed tokens (allowed is sentinel)
            async with _make_client() as client:
                lease_resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert lease_resp.status_code == 200, f"Lease failed: {lease_resp.text}"
            lease_positions = lease_resp.json()["positions"]
            # All tokens should be for missed line only
            for pos in lease_positions:
                assert ":missed:" in pos["token"], (
                    f"Allowed line has NULL PV → sentinel; no allowed tokens should be leased. "
                    f"Got: {pos['token']!r}"
                )

            # Submit missed-line evals
            submit_evals = [
                {
                    "token": pos["token"],
                    "best_cp": 60,
                    "best_mate": None,
                    "second_cp": None,
                    "second_mate": None,
                    "second_uci": None,
                }
                for pos in lease_positions
            ]
            async with _make_client() as client:
                submit_resp = await client.post(
                    _FLAW_BLOB_SUBMIT_URL,
                    json={"game_id": game_id, "sf_version": "Stockfish 18", "evals": submit_evals},
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert submit_resp.status_code == 200, (
                f"Submit failed: {submit_resp.status_code} {submit_resp.text}"
            )

            # Verify: allowed_pv_lines=[] (sentinel), missed_pv_lines=<real blob>
            async with eval_worker_session_maker() as verify:
                flaw_rows = (
                    await verify.execute(
                        sa.select(
                            GameFlaw.ply,
                            GameFlaw.allowed_pv_lines,
                            GameFlaw.missed_pv_lines,
                        ).where(GameFlaw.game_id == game_id)
                    )
                ).all()

            assert len(flaw_rows) == 1
            _ply, allowed, missed = flaw_rows[0]
            assert allowed == [], (
                "Sentinel allowed line (NULL PV) must get [] blob — D-06 sentinel write"
            )
            assert missed is not None and missed != [], (
                "Walkable missed line must get real PvNode blob"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_submit_foreign_token_rejected(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Token not in the current lease set → 422."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        for ply, pv in [(0, None), (1, None), (2, _WALKABLE_PV_PLY2), (3, _WALKABLE_PV_PLY3)]:
            await _insert_game_position_pv(eval_worker_session_maker, user_id, game_id, ply, pv)

        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _FLAW_BLOB_SUBMIT_URL,
                    json={
                        "game_id": game_id,
                        "sf_version": "Stockfish 18",
                        "evals": [
                            {
                                # Foreign token: flaw_ply=99 doesn't exist in this game
                                "token": "99:missed:0",
                                "best_cp": 50,
                                "best_mate": None,
                                "second_cp": None,
                                "second_mate": None,
                                "second_uci": None,
                            }
                        ],
                    },
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 422, (
                f"Foreign token must be rejected with 422 (T-145-09). Got {resp.status_code}: {resp.text}"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_submit_idempotent(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Double-submit is idempotent: second submit of same game → 200, blobs_written=0."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        for ply, pv in [(0, None), (1, None), (2, _WALKABLE_PV_PLY2), (3, _WALKABLE_PV_PLY3)]:
            await _insert_game_position_pv(eval_worker_session_maker, user_id, game_id, ply, pv)

        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )

        try:
            # Lease tokens
            async with _make_client() as client:
                lease_resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert lease_resp.status_code == 200
            lease_positions = lease_resp.json()["positions"]

            submit_evals = [
                {
                    "token": pos["token"],
                    "best_cp": 70,
                    "best_mate": None,
                    "second_cp": None,
                    "second_mate": None,
                    "second_uci": None,
                }
                for pos in lease_positions
            ]
            submit_payload = {
                "game_id": game_id,
                "sf_version": "Stockfish 18",
                "evals": submit_evals,
            }

            # First submit
            async with _make_client() as client:
                resp1 = await client.post(
                    _FLAW_BLOB_SUBMIT_URL,
                    json=submit_payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp1.status_code == 200, (
                f"First submit failed: {resp1.status_code} {resp1.text}"
            )
            assert resp1.json()["blobs_written"] >= 1, "First submit must write blobs"

            # Second submit (same payload) — idempotent no-op
            async with _make_client() as client:
                resp2 = await client.post(
                    _FLAW_BLOB_SUBMIT_URL,
                    json=submit_payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp2.status_code == 200, (
                f"Second (idempotent) submit must return 200, got {resp2.status_code}: {resp2.text}"
            )
            assert resp2.json()["blobs_written"] == 0, (
                "Second submit is a no-op — no NULL-blob flaws remain → blobs_written=0 (D-03)"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_blob_submit_no_resurrect(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A concurrent rederive DELETE landing
        between the submit's read and write phases must not resurrect the
        removed flaw or 500 -- the advisory lock's in-lock re-read filters
        BOTH write payloads (blob_map, tactic updates) down to plies still
        present."""
        import app.routers.eval_remote as eval_remote_module
        from app.models.game_flaw import GameFlaw
        from app.schemas.eval_remote import FlawBlobLeasePosition

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=4)
        # ply=4 needs its own GamePosition row too: the CPU-phase tactic gate
        # runs for every ply in null_flaw_plies (captured BEFORE the
        # concurrent delete below), including ply=4, and indexes
        # positions[flaw_ply] unconditionally.
        for ply, pv in [
            (0, None),
            (1, None),
            (2, _WALKABLE_PV_PLY2),
            (3, _WALKABLE_PV_PLY3),
            (4, None),
        ]:
            await _insert_game_position_pv(eval_worker_session_maker, user_id, game_id, ply, pv)

        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )

        try:
            # Lease while BOTH flaws (ply=2, ply=4) still exist.
            async with _make_client() as client:
                lease_resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert lease_resp.status_code == 200, f"Lease failed: {lease_resp.text}"
            lease_positions = lease_resp.json()["positions"]
            ply2_tokens = [pos for pos in lease_positions if pos["token"].startswith("2:")]
            assert ply2_tokens, "Expected at least one ply=2 token"

            # Simulate rederive deleting the ply=4 flaw DURING the submit's
            # read->write window: monkeypatch the submit's own re-derive call
            # (_build_flaw_blob_lease_positions, invoked AFTER the submit's
            # read session closes and BEFORE its write session opens) to
            # delete the row as a side effect, then delegate to the real
            # implementation (which now correctly sees only ply=2).
            # The submit core now lives in eval_apply (apply_flaw_blob_results), so its
            # re-derive call resolves through eval_apply's module binding, not the router's.
            import app.services.eval_apply as eval_apply_module

            real_build = eval_apply_module._build_flaw_blob_lease_positions

            async def _build_and_concurrently_delete(
                gid: int,
            ) -> tuple[list[FlawBlobLeasePosition], set[tuple[int, str]]]:
                async with eval_worker_session_maker() as del_session:
                    await del_session.execute(
                        sa.delete(GameFlaw).where(GameFlaw.game_id == gid, GameFlaw.ply == 4)
                    )
                    await del_session.commit()
                return await real_build(gid)

            monkeypatch.setattr(
                eval_apply_module,
                "_build_flaw_blob_lease_positions",
                _build_and_concurrently_delete,
            )

            # Submit only the SURVIVING ply=2 tokens -- the server's own
            # null_flaw_plies snapshot (captured in the read phase, BEFORE
            # the concurrent delete above runs) is what must not resurrect
            # ply=4, independent of what the worker submits.
            submit_evals = [
                {
                    "token": pos["token"],
                    "best_cp": 60,
                    "best_mate": None,
                    "second_cp": None,
                    "second_mate": None,
                    "second_uci": None,
                }
                for pos in ply2_tokens
            ]
            async with _make_client() as client:
                submit_resp = await client.post(
                    _FLAW_BLOB_SUBMIT_URL,
                    json={
                        "game_id": game_id,
                        "sf_version": "Stockfish 18",
                        "evals": submit_evals,
                    },
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert submit_resp.status_code == 200, (
                f"Submit must not 500 on a concurrently-deleted flaw ply "
                f"(FLAWCHESS-8D): {submit_resp.status_code} {submit_resp.text}"
            )

            async with eval_worker_session_maker() as verify:
                flaw_rows = (
                    await verify.execute(
                        sa.select(GameFlaw.ply, GameFlaw.allowed_pv_lines).where(
                            GameFlaw.game_id == game_id
                        )
                    )
                ).all()
            by_ply = {row.ply: row.allowed_pv_lines for row in flaw_rows}
            assert 4 not in by_ply, "deleted ply=4 flaw must stay gone -- not resurrected"
            assert 2 in by_ply and by_ply[2] is not None, (
                "surviving ply=2 flaw must still get its blob written"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


# ─── Cache-aware incremental lease + blob-preserving classify ────────
#
# Root cause (FLAWCHESS-8B): a weak remote worker times out on high-branching
# opening positions, submits partial evals; the atomic path passed dedup_map={}
# and re-leased the whole game, so fillable cached-opening holes reached the
# Path-C cap and were permanently stamped complete. These tests cover the fix:
#   - _build_lease_positions omits cached + already-eval'd positions (never the
#     terminal donor; falls back to the full list rather than an empty lease).
#   - the submit paths fill cached openings server-side (dedup_map) before the
#     hole count, and preserve_existing_evals keeps already-eval'd plies out of it.
#   - _apply_atomic_submit snapshots + restores flaw blobs/tags so a sparse retry
#     never wipes an already-blobbed midgame flaw.

_SEED076_PGN: str = _SIX_PLY_PGN_142  # 6 plies (0-5) + terminal donor (ply 6)


def _atomic_request(
    game_id: int,
    eval_dicts: list[dict[str, object]],
) -> Any:
    """Build an AtomicSubmitRequest from _BLUNDER-style eval dicts (no blob_nodes)."""
    from app.schemas.eval_remote import AtomicSubmitEval, AtomicSubmitRequest

    return AtomicSubmitRequest(
        game_id=game_id,
        sf_version="Stockfish 18",
        worker_schema_version=1,
        evals=[
            AtomicSubmitEval(
                ply=int(cast(int, e["ply"])),
                eval_cp=cast("int | None", e["eval_cp"]),
                eval_mate=cast("int | None", e["eval_mate"]),
                best_move=cast("str | None", e["best_move"]),
                pv=cast("str | None", e["pv"]),
            )
            for e in eval_dicts
        ],
        blob_nodes=[],
    )


async def _insert_opening_cache(
    session_maker: async_sessionmaker[AsyncSession],
    rows: list[tuple[int, int | None, int | None, str | None]],
    *,
    confirmed: bool = True,
) -> None:
    """Insert opening_position_eval rows: (full_hash, eval_cp, eval_mate, best_move).

    Defaults confirmed=True (n_sources=2) -- every
    pre-existing caller of this helper assumes the row is immediately usable
    for transplant/lease-omission, i.e. an already-established two-source cache
    entry. Pass confirmed=False to seed a still-unconfirmed candidate (the
    confirmed_only tests)."""
    from app.models.opening_position_eval import OpeningPositionEval

    async with session_maker() as session:
        for full_hash, cp, mate, bm in rows:
            session.add(
                OpeningPositionEval(
                    full_hash=full_hash,
                    eval_cp=cp,
                    eval_mate=mate,
                    best_move=bm,
                    confirmed=confirmed,
                    n_sources=2 if confirmed else 1,
                )
            )
        await session.commit()


async def _insert_opening_cache_with_pv(
    session_maker: async_sessionmaker[AsyncSession],
    rows: list[tuple[int, int | None, int | None, str | None, str | None]],
    *,
    confirmed: bool = True,
) -> None:
    """Insert opening_position_eval rows incl. pv: (full_hash, eval_cp, eval_mate,
    best_move, pv). Pv-bearing variant of _insert_opening_cache
    for tests exercising the pv-gated lease omission / merge mechanism.

    Defaults confirmed=True -- see _insert_opening_cache's
    docstring for why."""
    from app.models.opening_position_eval import OpeningPositionEval

    async with session_maker() as session:
        for full_hash, cp, mate, bm, pv in rows:
            session.add(
                OpeningPositionEval(
                    full_hash=full_hash,
                    eval_cp=cp,
                    eval_mate=mate,
                    best_move=bm,
                    pv=pv,
                    confirmed=confirmed,
                    n_sources=2 if confirmed else 1,
                )
            )
        await session.commit()


async def _delete_opening_cache(
    session_maker: async_sessionmaker[AsyncSession],
    full_hashes: list[int],
) -> None:
    from app.models.opening_position_eval import OpeningPositionEval

    if not full_hashes:
        return
    async with session_maker() as session:
        await session.execute(
            delete(OpeningPositionEval).where(OpeningPositionEval.full_hash.in_(full_hashes))
        )
        await session.commit()


def test_build_lease_positions_entry_eval_does_not_omit_next_position() -> None:
    """AC-1 (Phase 271, SEED-261202-k8r): an import-time entry eval in row P must not
    remove position P+1 from the FIRST lease.

    The entry pass writes the eval of position P into row P (no shift). The old
    incremental filter read it as "position P+1 already resolved", so P+1 was never
    searched and its best move stayed NULL."""
    from app.routers.eval_remote import _build_lease_positions

    entry_ply = 3
    gp_rows: list[tuple[int, int, int | None, int | None]] = [
        (p, 100 + p, 40 if p == entry_ply else None, None) for p in range(6)
    ]
    positions = _build_lease_positions(1, _SEED076_PGN, gp_rows)
    assert positions is not None
    plies = [p.ply for p in positions]
    assert entry_ply + 1 in plies, "entry+1 must be in the first lease"
    assert plies == list(range(7)), "the first lease holds every position and the terminal"


def test_build_lease_positions_release_is_full_except_cached_openings() -> None:
    """AC-2 (Phase 271): a re-lease after a partial round holds every non-cached
    position, including the ones an earlier round already resolved. Cached openings stay
    omitted.

    The old filter left out every position whose previous row had an eval, so the final
    round carried no pv for them and a flaw first classified then got a permanent `[]`."""
    from app.routers.eval_remote import _build_lease_positions

    # Rows 0-3 filled by an earlier round, rows 4-5 still holes.
    gp_rows: list[tuple[int, int, int | None, int | None]] = [
        (p, 100 + p, 10 + p if p <= 3 else None, None) for p in range(6)
    ]
    cached = frozenset({102})  # position 2 is a cached opening
    positions = _build_lease_positions(1, _SEED076_PGN, gp_rows, cached)
    assert positions is not None
    plies = [p.ply for p in positions]
    assert plies == [0, 1, 3, 4, 5, 6], "only the cached opening may be omitted"
    assert positions[-1].is_terminal, "terminal donor must always be kept"


def test_build_lease_positions_cache_aware_omits_cached_opening() -> None:
    """An opening position whose full_hash is in the cache is omitted (the
    submit dedup_map fills it server-side)."""
    from app.routers.eval_remote import _build_lease_positions

    gp_rows = [(p, 100 + p, None, None) for p in range(6)]
    # h3 = 103 is cached → position 3 omitted.
    positions = _build_lease_positions(1, _SEED076_PGN, gp_rows, frozenset({103}))
    assert positions is not None
    plies = {p.ply for p in positions}
    assert 3 not in plies, "cached opening position 3 must be omitted"
    assert any(p.is_terminal for p in positions), "terminal donor must always be kept"


def test_build_lease_positions_terminal_kept_when_all_rows_filled() -> None:
    """Even with every real row already eval'd, the terminal donor survives
    the incremental filter."""
    from app.routers.eval_remote import _build_lease_positions

    gp_rows: list[tuple[int, int, int | None, int | None]] = [
        (p, 100 + p, 10 + p, None) for p in range(6)
    ]  # all filled
    positions = _build_lease_positions(1, _SEED076_PGN, gp_rows)
    assert positions is not None
    assert any(p.is_terminal for p in positions), "terminal donor must survive"


def test_build_lease_positions_empty_filter_falls_back_to_full_list() -> None:
    """Safety net: a board-over game with every position redundant must not
    yield an empty lease (which would starve the game of the dedup-triggering submit)."""
    from app.routers.eval_remote import _build_lease_positions

    # Fool's mate → game-over final board → NO terminal donor; last row ends_game.
    fools_mate = "1. f3 e5 2. g4 Qh4# *"
    gp_rows: list[tuple[int, int, int | None, int | None]] = [
        (p, 200 + p, 10 + p, None) for p in range(4)
    ]  # all filled
    cached = frozenset({200, 201, 202, 203})  # + all cached
    positions = _build_lease_positions(1, fools_mate, gp_rows, cached)
    assert positions is not None
    assert len(positions) == 4, "must fall back to the full position list, not an empty lease"


@pytest.mark.asyncio
async def test_atomic_submit_fills_cached_opening_hole_server_side(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A partial submit missing a cached opening ply is filled
    server-side from opening_position_eval — no worker round-trip — and the game
    reaches Path A (no permanent hole)."""
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76000
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SEED076_PGN)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )
    # Cache position 1's hash with eval 20 (== blunder pos_eval[1]); worker omits ply 1.
    await _insert_opening_cache(eval_worker_session_maker, [(base + 1, 20, None, "e2e4")])
    partial = [e for e in _BLUNDER_SUBMIT_EVALS_142 if e["ply"] != 1]

    try:
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, partial), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 0, (
            f"cached opening must be filled server-side (no hole), got {resp.failed_ply_count}"
        )
        row0 = await _get_game_position(eval_worker_session_maker, game_id, 0)
        assert row0 is not None and row0["eval_cp"] == 20, (
            f"row 0 (= pos_eval[1]) must be filled from cache, got {row0}"
        )
        stamped = await _get_game_full_evals_completed_at(eval_worker_session_maker, game_id)
        assert stamped is not None, "Path A must stamp full_evals_completed_at"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, [base + 1])


@pytest.mark.asyncio
async def test_atomic_submit_uncached_hole_bounded_by_path_c(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A genuinely-uncached residual hole stays bounded by Path C —
    stamped complete after MAX_EVAL_ATTEMPTS, never re-leased forever.

    Rows 1-5 are pre-seeded with the post-move eval this submit would
    write (row p = pos_eval[p + 1] = _BLUNDER_SUBMIT_EVALS_142[p + 1]), leaving
    row 0 NULL to match the omitted ply=1 submit entry below. Prior holes = 1
    (row 0), residual = 1 -> a genuine no-progress round, so Path C still fires.
    """
    from app.routers.eval_remote import _apply_atomic_submit
    from app.services.eval_drain import MAX_EVAL_ATTEMPTS

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76100
    game_id = await _insert_game(
        eval_worker_session_maker,
        user_id,
        pgn=_SEED076_PGN,
        full_eval_attempts=MAX_EVAL_ATTEMPTS - 1,  # this submit is the last attempt
    )
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [
            {
                "ply": p,
                "full_hash": base + p,
                "eval_cp": _BLUNDER_SUBMIT_EVALS_142[p + 1]["eval_cp"] if p >= 1 else None,
                "eval_mate": _BLUNDER_SUBMIT_EVALS_142[p + 1]["eval_mate"] if p >= 1 else None,
                # Phase 271: the row's own best move marks its position as searched in an
                # earlier round; an eval alone no longer does.
                "best_move": _BLUNDER_SUBMIT_EVALS_142[p]["best_move"],
            }
            for p in range(6)
        ],
    )
    # No cache entry → position 1 is a genuine hole; worker omits it.
    partial = [e for e in _BLUNDER_SUBMIT_EVALS_142 if e["ply"] != 1]

    try:
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, partial), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 1, f"row 0 must be an uncached hole, got {resp}"
        stamped = await _get_game_full_evals_completed_at(eval_worker_session_maker, game_id)
        assert stamped is not None, "Path C must stamp complete at the cap (no infinite re-lease)"
        row0 = await _get_game_position(eval_worker_session_maker, game_id, 0)
        assert row0 is not None and row0["eval_cp"] is None, "residual hole stays NULL (accepted)"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])


@pytest.mark.asyncio
async def test_atomic_submit_failed_position_searched_before_is_not_a_hole(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A position that fails in this round but was searched in an earlier one (its own
    row has a best move, the row before it has the eval) is NOT a hole: the stored eval
    is kept and the game reaches Path A."""
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76200
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SEED076_PGN)
    rows: list[dict[str, Any]] = [
        {"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)
    ]
    # An earlier round resolved position 5: eval in row 4, best move in row 5.
    rows[4] = {"ply": 4, "full_hash": base + 4, "eval_cp": 45, "eval_mate": None}
    rows[5] = {**rows[5], "best_move": "f8c5"}
    await _insert_game_positions(eval_worker_session_maker, user_id, game_id, rows)
    # Position 5 fails this round (not flaw-adjacent: the flaw is at ply 2).
    partial = [e for e in _BLUNDER_SUBMIT_EVALS_142 if e["ply"] != 5]

    try:
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, partial), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 0, (
            f"a position searched in an earlier round must not be a hole, got {resp}"
        )
        stamped = await _get_game_full_evals_completed_at(eval_worker_session_maker, game_id)
        assert stamped is not None, "the game must reach Path A"
        row4 = await _get_game_position(eval_worker_session_maker, game_id, 4)
        assert row4 is not None and row4["eval_cp"] == 45, "existing eval must not be overwritten"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, [base + p for p in range(6)])


@pytest.mark.asyncio
async def test_atomic_submit_entry_eval_does_not_hide_failed_next_position(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """AC-3 (Phase 271, SEED-261202-k8r): row P holds an import-time entry eval and the
    search of position P+1 failed. That is a hole and the game is NOT stamped.

    Before the fix the stored eval in row P read as "position P+1 was resolved by an
    earlier round": no hole, Path A, the stale no-shift eval stayed and the best move at
    P+1 stayed NULL for good."""
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76250
    entry_ply = 4
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SEED076_PGN)
    rows: list[dict[str, Any]] = [
        {"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)
    ]
    rows[entry_ply] = {"ply": entry_ply, "full_hash": base + entry_ply, "eval_cp": 45}
    await _insert_game_positions(eval_worker_session_maker, user_id, game_id, rows)
    # The search of entry+1 fails: the worker submits it as an all-None result.
    failed = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
    for e in failed:
        if e["ply"] == entry_ply + 1:
            e.update({"eval_cp": None, "eval_mate": None, "best_move": None, "pv": None})

    try:
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, failed), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 1, f"the unsearched entry+1 must be a hole, got {resp}"
        assert resp.stamp_complete is False
        stamped = await _get_game_full_evals_completed_at(eval_worker_session_maker, game_id)
        assert stamped is None, "a game with an unsearched position must stay pending"

        # The next round searches it: the stale entry eval is replaced, the game completes.
        resp2 = await _apply_atomic_submit(
            game_id,
            _atomic_request(game_id, list(_BLUNDER_SUBMIT_EVALS_142)),
            worker_id="test-worker",
            last_ip=None,
        )
        assert resp2.failed_ply_count == 0 and resp2.stamp_complete is True
        entry_row = await _get_game_position(eval_worker_session_maker, game_id, entry_ply)
        assert entry_row is not None
        assert entry_row["eval_cp"] == _BLUNDER_SUBMIT_EVALS_142[entry_ply + 1]["eval_cp"], (
            "row P must hold the eval of position P+1, not the entry eval"
        )
        next_row = await _get_game_position(eval_worker_session_maker, game_id, entry_ply + 1)
        assert next_row is not None and next_row["best_move"] is not None
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, [base + p for p in range(6)])


@pytest.mark.asyncio
async def test_atomic_retry_preserves_existing_flaw_blobs_and_tags(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A sparse atomic retry (no fresh blob for an already-done flaw) must NOT
    wipe its allowed/missed PV-line blobs + tactic tags via classify's delete-then-insert."""
    from app.models.game_flaw import GameFlaw
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76300
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SEED076_PGN)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )

    preserved_allowed = [{"b": 10, "bm": None, "s": 5, "sm": None, "su": "e2e4"}]
    preserved_missed = [{"b": 20, "bm": None, "s": 8, "sm": None, "su": "d2d4"}]
    try:
        # Attempt 1: evals with one hole (the terminal position), no blobs → flaw row
        # created at ply 2 (blobs NULL), game left pending so attempt 2 is a real retry.
        first = await _apply_atomic_submit(
            game_id,
            _atomic_request(game_id, _with_failed_terminal_search(_BLUNDER_SUBMIT_EVALS_142)),
            worker_id="test-worker",
            last_ip=None,
        )
        assert first.stamp_complete is False, "attempt 1 must leave the game pending"
        # Simulate attempt 1 having blobbed + tagged the flaw (as an atomic worker would).
        async with eval_worker_session_maker() as s:
            await s.execute(
                sa.update(GameFlaw)
                .where(GameFlaw.game_id == game_id, GameFlaw.ply == 2)
                .values(
                    allowed_pv_lines=preserved_allowed,
                    missed_pv_lines=preserved_missed,
                    allowed_tactic_motif=7,
                    allowed_tactic_confidence=80,
                )
            )
            await s.commit()

        # Attempt 2: full evals again, NO blobs → classify delete-then-insert would wipe
        # the flaw's blobs/tags; the snapshot+restore must preserve them.
        retry = await _apply_atomic_submit(
            game_id,
            _atomic_request(game_id, list(_BLUNDER_SUBMIT_EVALS_142)),
            worker_id="test-worker",
            last_ip=None,
        )
        assert retry.duplicate is False and retry.stamp_complete is True

        async with eval_worker_session_maker() as verify:
            row = (
                await verify.execute(
                    select(
                        GameFlaw.allowed_pv_lines,
                        GameFlaw.missed_pv_lines,
                        GameFlaw.allowed_tactic_motif,
                    ).where(GameFlaw.game_id == game_id, GameFlaw.ply == 2)
                )
            ).one_or_none()
        assert row is not None, "flaw at ply 2 must still exist after the retry"
        allowed, missed, motif = row
        assert allowed == preserved_allowed, f"allowed_pv_lines must be preserved, got {allowed}"
        assert missed == preserved_missed, f"missed_pv_lines must be preserved, got {missed}"
        assert motif == 7, f"allowed_tactic_motif must be preserved, got {motif}"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])


# Flat (non-blunder) eval set: no win-prob drop anywhere, so classify finds no flaw.
_FLAT_SUBMIT_EVALS_142: list[dict[str, object]] = [
    {"ply": 0, "eval_cp": 0, "eval_mate": None, "best_move": None, "pv": None},
    {"ply": 1, "eval_cp": 20, "eval_mate": None, "best_move": "e2e4", "pv": None},
    {"ply": 2, "eval_cp": 30, "eval_mate": None, "best_move": "g1f3", "pv": None},
    {"ply": 3, "eval_cp": 25, "eval_mate": None, "best_move": "b8c6", "pv": None},
    {"ply": 4, "eval_cp": 28, "eval_mate": None, "best_move": "f1c4", "pv": None},
    {"ply": 5, "eval_cp": 22, "eval_mate": None, "best_move": "f8c5", "pv": None},
    {"ply": 6, "eval_cp": 20, "eval_mate": None, "best_move": None, "pv": None},  # terminal
]


@pytest.mark.asyncio
async def test_atomic_retry_snapshotted_ply_no_longer_flaw_does_not_raise(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """FLAWCHESS-8D regression: a snapshotted (previously-blobbed) flaw ply that the retry's
    reclassify no longer flags as a flaw must NOT raise StaleDataError.

    The restore uses the ORM bulk-update-by-PK path, which asserts exactly 1 row matched
    per parameter set. When attempt 2's evals flip ply 2 out of flaw status, classify's
    delete-then-insert leaves no row at ply 2, so restoring the attempt-1 snapshot there
    matched 0 rows and crashed (500 on /atomic-submit). The fix filters the snapshot to
    plies that survived classify.
    """
    from app.models.game_flaw import GameFlaw
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76350
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SEED076_PGN)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )

    preserved_allowed = [{"b": 10, "bm": None, "s": 5, "sm": None, "su": "e2e4"}]
    try:
        # Attempt 1: blunder evals → flaw row created + blobbed at ply 2 (snapshot source).
        # The search of the terminal position (ply 6) failed, so the game stays pending
        # and attempt 2 is a real retry. (A second tier-3 submit for a game that is
        # already complete is a duplicate and is discarded.)
        first = await _apply_atomic_submit(
            game_id,
            _atomic_request(game_id, _with_failed_terminal_search(_BLUNDER_SUBMIT_EVALS_142)),
            worker_id="test-worker",
            last_ip=None,
        )
        assert first.stamp_complete is False, "attempt 1 must leave the game pending"
        async with eval_worker_session_maker() as s:
            updated = await s.execute(
                sa.update(GameFlaw)
                .where(GameFlaw.game_id == game_id, GameFlaw.ply == 2)
                .values(allowed_pv_lines=preserved_allowed)
            )
            await s.commit()
        assert cast(Any, updated).rowcount == 1, "attempt 1 must have created the ply-2 flaw"

        # Attempt 1's submit now ALSO seeds the opening cache
        # for this game's own opening plies. _resolve_full_eval's dedup-hit-wins
        # priority (pre-existing, unchanged here) would otherwise resurrect attempt
        # 1's blunder-era eval for the SAME position on attempt 2's dedup_map fetch,
        # masking this test's actual concern (StaleDataError in blob restore) behind
        # an unrelated cache-vs-fresh-resubmit interaction. Clear it so attempt 2's
        # FLAT evals genuinely take effect, isolating this regression test from the
        # cache-write behavior the submit's cache write adds.
        await _delete_opening_cache(eval_worker_session_maker, [base + p for p in range(6)])

        # Attempt 2: FLAT evals → reclassify drops the ply-2 flaw. Pre-fix this raised
        # StaleDataError inside _restore_preserved_flaw_blobs; post-fix it is a clean no-op.
        resp = await _apply_atomic_submit(
            game_id,
            _atomic_request(game_id, list(_FLAT_SUBMIT_EVALS_142)),
            worker_id="test-worker",
            last_ip=None,
        )
        assert resp.stamp_complete is True, "flat retry has no holes → Path A stamps complete"

        async with eval_worker_session_maker() as verify:
            still_flaw = (
                await verify.execute(
                    select(GameFlaw.ply).where(GameFlaw.game_id == game_id, GameFlaw.ply == 2)
                )
            ).one_or_none()
        assert still_flaw is None, "ply 2 must no longer be a flaw after the flat retry"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, [base + p for p in range(6)])


# ─── Cache the pv alongside the eval ─────────────
#
# opening_position_eval carries a nullable pv column, which
# _fetch_dedup_evals/_upsert_opening_cache pass through. These tests cover
# the submit-side merge + pv-gated lease omission:
#   - _fetch_cached_opening_hashes only omits a cached opening when its cache row
#     has a real pv (a pv-less row must still be leased to the worker).
#   - _merge_dedup_pv_into_engine_map lets a cache-omitted opening flaw ply get a
#     real walkable PV (game_positions.pv + a non-sentineled game_flaws blob line)
#     instead of the permanent [] sentinel.
#   - _upsert_opening_cache's self-heal backfills pv onto a pv-less row without
#     touching eval_cp/eval_mate/best_move, and never clobbers an existing pv.


@pytest.mark.asyncio
async def test_fetch_cached_opening_hashes_gates_on_pv_presence(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
) -> None:
    """A cache row WITH a usable pv (3+ plies) is omittable from the lease; a cache row
    WITHOUT a usable pv is NOT (the worker must still evaluate it fresh to get a pv)."""
    from app.routers.eval_remote import _fetch_cached_opening_hashes

    _patch_router_session(monkeypatch, eval_worker_session_maker)

    base = 76400
    hash_with_pv = base
    hash_without_pv = base + 1
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker, [(hash_with_pv, 30, None, "g1f3", "g1f3 b8c6 f1c4")]
    )
    await _insert_opening_cache(eval_worker_session_maker, [(hash_without_pv, 10, None, "d2d4")])

    gp_rows: list[tuple[int, int, int | None, int | None]] = [
        (2, hash_with_pv, None, None),
        (4, hash_without_pv, None, None),
    ]
    try:
        async with eval_worker_session_maker() as session:
            cached = await _fetch_cached_opening_hashes(session, gp_rows)
        assert hash_with_pv in cached, "pv-bearing cache row must be omittable from the lease"
        assert hash_without_pv not in cached, (
            "pv-less cache row must NOT be omitted — the worker still needs to evaluate it"
        )
    finally:
        await _delete_opening_cache(eval_worker_session_maker, [hash_with_pv, hash_without_pv])


@pytest.mark.asyncio
async def test_fetch_cached_opening_hashes_confirmed_only(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
) -> None:
    """A CANDIDATE cache row (confirmed=false,
    even with a real pv) must NOT be omitted from the lease — its ply still
    carries an engine target until a second, independent source confirms it.
    `_fetch_cached_opening_hashes` delegates to `_fetch_dedup_evals`, so this
    covers the lease-omit path's inherited confirmed filter (no second filter
    lives in the router)."""
    from app.routers.eval_remote import _fetch_cached_opening_hashes

    _patch_router_session(monkeypatch, eval_worker_session_maker)

    base = 76450
    candidate_hash = base
    confirmed_hash = base + 1
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker,
        [(candidate_hash, 30, None, "g1f3", "g1f3 b8c6")],
        confirmed=False,
    )
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker,
        [(confirmed_hash, 10, None, "d2d4", "d2d4 d7d5 g1f3")],
        confirmed=True,
    )

    gp_rows: list[tuple[int, int, int | None, int | None]] = [
        (2, candidate_hash, None, None),
        (4, confirmed_hash, None, None),
    ]
    try:
        async with eval_worker_session_maker() as session:
            cached = await _fetch_cached_opening_hashes(session, gp_rows)
        assert candidate_hash not in cached, (
            "an unconfirmed candidate must NOT be omitted from the lease — its ply "
            "must still carry an engine target (transplant is confirmed-only)"
        )
        assert confirmed_hash in cached, "a confirmed row (with pv) is still omittable"
    finally:
        await _delete_opening_cache(eval_worker_session_maker, [candidate_hash, confirmed_hash])


@pytest.mark.asyncio
async def test_atomic_submit_merges_cached_pv_into_flaw_line_not_sentineled(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A cached opening ply omitted from a partial atomic
    submit still gets its pv merged into engine_result_map — game_positions.pv at the
    flaw-adjacent ply matches the cached pv, the flaw's PV lines are NOT []-sentineled
    (left NULL / still fillable), and _build_flaw_blob_lease_positions walks a real,
    non-empty lease for it instead of a sentinel.

    Uses _SIX_PLY_PGN_142 / _BLUNDER_SUBMIT_EVALS_142 (blunder at ply 2, flaw_ply=2):
    missed line starts at ply 2 (the flaw's own board), allowed line at ply 3.
    """
    from app.models.game_flaw import GameFlaw
    from app.routers.eval_remote import _apply_atomic_submit
    from app.services.eval_drain import _build_flaw_blob_lease_positions

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76500
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )
    # Cache ply 2's position (the flaw's own board, "missed" line node 0) WITH a real,
    # walkable pv — matching what _fetch_cached_opening_hashes would have made the
    # lease omit. The worker's partial submit below omits ply 2 accordingly.
    cached_pv = "g1f3 b8c6 f1c4"
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker, [(base + 2, 30, None, "g1f3", cached_pv)]
    )
    # Ply 3 ("allowed" line node 0) is NOT cache-omitted — the worker evaluates and
    # submits it directly, including a real pv so the allowed line is walkable too
    # (isolating the fix under test to the missed line's cache-merged pv).
    allowed_pv = "b8c6 f1c4"
    partial = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142 if e["ply"] != 2]
    for e in partial:
        if e["ply"] == 3:
            e["pv"] = allowed_pv

    try:
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, partial), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 0, (
            f"cached opening must fill the hole (eval + pv), got {resp.failed_ply_count}"
        )

        row2 = await _get_game_position(eval_worker_session_maker, game_id, 2)
        assert row2 is not None and row2["pv"] == cached_pv, (
            f"game_positions.pv at the flaw-adjacent cached ply must equal the cached "
            f"pv, got {row2}"
        )

        async with eval_worker_session_maker() as verify:
            flaw_row = (
                await verify.execute(
                    select(GameFlaw.allowed_pv_lines, GameFlaw.missed_pv_lines).where(
                        GameFlaw.game_id == game_id, GameFlaw.ply == 2
                    )
                )
            ).one_or_none()
        assert flaw_row is not None, "flaw at ply 2 must exist"
        allowed_lines, missed_lines = flaw_row
        assert allowed_lines != [], "allowed_pv_lines must NOT be []-sentineled"
        assert missed_lines != [], "missed_pv_lines must NOT be []-sentineled"

        # _build_flaw_blob_lease_positions must find a real, walkable lease for the
        # flaw (not a sentinel) — proving the merged pv reached game_positions.pv
        # for BOTH lines and is walkable.
        positions, sentinel_lines = await _build_flaw_blob_lease_positions(game_id)
        assert (2, "missed") not in sentinel_lines, "missed line must not be sentineled"
        assert (2, "allowed") not in sentinel_lines, "allowed line must not be sentineled"
        assert len(positions) > 0, "a real, non-empty lease must be built for the flaw"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, [base + 2])


@pytest.mark.asyncio
async def test_lease_short_cached_pv_not_omitted(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
) -> None:
    """A CONFIRMED cache row whose pv is 1-2 plies is not omitted from the lease (the
    worker searches it again); a confirmed 3-ply row still is. An UNCONFIRMED 2-ply row
    (the benchmark-cache shape) stays leased exactly as before: the confirmed filter is
    unchanged."""
    from app.routers.eval_remote import _fetch_cached_opening_hashes

    _patch_router_session(monkeypatch, eval_worker_session_maker)

    base = 77100
    h_3ply, h_2ply, h_1ply, h_unconfirmed = base, base + 1, base + 2, base + 3
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker,
        [
            (h_3ply, 30, None, "g1f3", "g1f3 b8c6 f1c4"),
            (h_2ply, 31, None, "g1f3", "g1f3 b8c6"),
            (h_1ply, 32, None, "g1f3", "g1f3"),
        ],
        confirmed=True,
    )
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker,
        [(h_unconfirmed, 33, None, "g1f3", "g1f3 b8c6")],
        confirmed=False,
    )
    gp_rows: list[tuple[int, int, int | None, int | None]] = [
        (2, h_3ply, None, None),
        (4, h_2ply, None, None),
        (6, h_1ply, None, None),
        (8, h_unconfirmed, None, None),
    ]
    try:
        async with eval_worker_session_maker() as session:
            cached = await _fetch_cached_opening_hashes(session, gp_rows)
        assert h_3ply in cached, "a confirmed 3-ply pv is usable and still omittable"
        assert h_2ply not in cached, "a confirmed 2-ply pv is not usable: must be leased"
        assert h_1ply not in cached, "a confirmed 1-ply pv is not usable: must be leased"
        assert h_unconfirmed not in cached, "an unconfirmed row stays leased (unchanged)"
    finally:
        await _delete_opening_cache(
            eval_worker_session_maker, [h_3ply, h_2ply, h_1ply, h_unconfirmed]
        )


@pytest.mark.asyncio
async def test_atomic_submit_short_cached_pv_not_transplanted(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """Mirror of test_atomic_submit_merges_cached_pv_into_flaw_line_not_sentineled with a
    SHORT (2-ply) confirmed cached pv at ply 2 and the worker omitting ply 2: the hole is
    still filled from the cache (eval + best_move, failed_ply_count 0) but the short line
    is never written into game_positions.pv (identical to a NULL cached pv)."""
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 77200
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker, [(base + 2, 30, None, "g1f3", "g1f3 b8c6")]
    )
    partial = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142 if e["ply"] != 2]
    for e in partial:
        if e["ply"] == 3:
            e["pv"] = "b8c6 f1c4"

    try:
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, partial), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 0, "the cached eval must still fill the hole"
        row2 = await _get_game_position(eval_worker_session_maker, game_id, 2)
        assert row2 is not None and row2["pv"] is None, (
            f"a short cached pv must not be transplanted into game_positions.pv, got {row2}"
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, [base + p for p in range(6)])


@pytest.mark.asyncio
async def test_atomic_submit_short_cached_pv_heals_cache_row(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A worker that evaluates an opening ply whose CONFIRMED cache row holds a short
    (2-ply) pv delivers its longer pv to the cache: the row's pv is healed while its
    eval_cp/best_move stay immutable. A confirmed row with a usable 3-ply pv that the
    worker also evaluates stays byte-identical."""
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 77300
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )
    short_hash, usable_hash = base + 2, base + 4
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker,
        [
            (short_hash, 30, None, "g1f3", "g1f3 b8c6"),
            (usable_hash, 12, None, "f1c4", "f1c4 f8c5 d2d3"),
        ],
    )
    worker_pv = "g1f3 b8c6 f1c4 f8c5"
    evals = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
    for e in evals:
        if e["ply"] == 2:
            e["pv"] = worker_pv
            e["eval_cp"] = 777
            e["best_move"] = "b1c3"
        if e["ply"] == 4:
            e["pv"] = "f1c4 f8c5 d2d3 g8f6 b1c3"
    hashes = [base + p for p in range(6)]
    try:
        before_usable = await _fetch_cache_rows(eval_worker_session_maker, [usable_hash])
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, evals), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 0
        rows = await _fetch_cache_rows(eval_worker_session_maker, [short_hash, usable_hash])
        assert rows[short_hash] == (30, None, "g1f3", worker_pv), (
            f"short confirmed row: pv healed, eval/best_move immutable, got {rows[short_hash]}"
        )
        assert rows[usable_hash] == before_usable[usable_hash], "a usable pv is never touched"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, hashes)


@pytest.mark.asyncio
async def test_upsert_opening_cache_backfills_pv_without_overwriting_eval_or_existing_pv(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
) -> None:
    """_upsert_opening_cache's self-heal backfills pv onto
    a pv-less existing row without touching eval_cp/eval_mate/best_move, and leaves an
    existing USABLE pv (3+ plies) untouched, even when the incoming pv is longer."""
    import chess

    from app.models.opening_position_eval import OpeningPositionEval
    from app.services.eval_drain import _FullPlyEvalTarget, _upsert_opening_cache

    board = chess.Board()
    base = 76600
    hash_pv_less = base
    hash_pv_bearing = base + 1

    # Row A: pre-existing pv-less cache row — must self-heal pv only.
    await _insert_opening_cache(eval_worker_session_maker, [(hash_pv_less, 42, None, "e2e4")])
    # Row B: pre-existing cache row that ALREADY has a real pv — must not be clobbered.
    await _insert_opening_cache_with_pv(
        eval_worker_session_maker, [(hash_pv_bearing, 10, None, "d2d4", "d2d4 d7d5 g1f3")]
    )

    t_a = _FullPlyEvalTarget(
        game_id=1, ply=2, full_hash=hash_pv_less, board=board, eval_cp=None, eval_mate=None
    )
    t_b = _FullPlyEvalTarget(
        game_id=1, ply=4, full_hash=hash_pv_bearing, board=board, eval_cp=None, eval_mate=None
    )
    # Different eval/best_move/pv than what's cached — proves first-write-wins on
    # eval/best_move (row A) and on pv once already set (row B), with row A's pv
    # backfilled from this fresh engine result.
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]] = {
        2: (99, None, "a2a4", "a2a4 a7a5"),
        4: (55, None, "c2c4", "c2c4 c7c5 b1c3 b8c6"),
    }

    try:
        async with eval_worker_session_maker() as session:
            # source_game_id=1 differs from both rows' pre-existing (unset/NULL)
            # source, but both are pre-seeded confirmed=True -- a confirmed row is
            # immutable except the pv self-heal under test here, regardless of the
            # incoming game's source.
            await _upsert_opening_cache(session, [t_a, t_b], engine_result_map, 1)
            await session.commit()

        async with eval_worker_session_maker() as session:
            rows = (
                await session.execute(
                    select(
                        OpeningPositionEval.full_hash,
                        OpeningPositionEval.eval_cp,
                        OpeningPositionEval.eval_mate,
                        OpeningPositionEval.best_move,
                        OpeningPositionEval.pv,
                    ).where(OpeningPositionEval.full_hash.in_([hash_pv_less, hash_pv_bearing]))
                )
            ).all()
        by_hash = {r[0]: (r[1], r[2], r[3], r[4]) for r in rows}

        assert by_hash[hash_pv_less] == (42, None, "e2e4", "a2a4 a7a5"), (
            f"row A must keep its original eval/best_move and self-heal pv only: "
            f"{by_hash[hash_pv_less]}"
        )
        assert by_hash[hash_pv_bearing] == (10, None, "d2d4", "d2d4 d7d5 g1f3"), (
            f"row B's existing pv must NOT be overwritten: {by_hash[hash_pv_bearing]}"
        )
    finally:
        await _delete_opening_cache(eval_worker_session_maker, [hash_pv_less, hash_pv_bearing])


# ─── Remote-worker submit writes the opening cache ─
#
# The atomic-submit lane now populates opening_position_eval through the SAME
# shared _upsert_opening_cache the drain tick uses (one function, two call
# sites), via a `cache_targets` list built from a pre-merge snapshot of the
# plies the worker itself evaluated (`worker_evaluated_plies`). These tests
# cover: a submit writes the cache, a second game's lease shrinks as a result,
# a dedup-sourced ply never round-trips back into the cache, and a lichess-eval
# game writes no cache row at all.


async def _fetch_cache_rows(
    session_maker: async_sessionmaker[AsyncSession],
    full_hashes: list[int],
) -> dict[int, tuple[int | None, int | None, str | None, str | None]]:
    """Return {full_hash: (eval_cp, eval_mate, best_move, pv)} for the given hashes."""
    from app.models.opening_position_eval import OpeningPositionEval

    async with session_maker() as session:
        rows = (
            await session.execute(
                select(
                    OpeningPositionEval.full_hash,
                    OpeningPositionEval.eval_cp,
                    OpeningPositionEval.eval_mate,
                    OpeningPositionEval.best_move,
                    OpeningPositionEval.pv,
                ).where(OpeningPositionEval.full_hash.in_(full_hashes))
            )
        ).all()
    return {r[0]: (r[1], r[2], r[3], r[4]) for r in rows}


@pytest.mark.asyncio
async def test_submit_writes_cache(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """An accepted atomic submit for a game with non-terminal opening
    plies leaves one opening_position_eval row per distinct opening hash the
    worker evaluated, written through _upsert_opening_cache (the tick's own
    write function)."""
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76700
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )
    hashes = [base + p for p in range(6)]

    try:
        resp = await _apply_atomic_submit(
            game_id,
            _atomic_request(game_id, list(_BLUNDER_SUBMIT_EVALS_142)),
            worker_id="test-worker",
            last_ip=None,
        )
        assert resp.failed_ply_count == 0

        cached = await _fetch_cache_rows(eval_worker_session_maker, hashes)
        assert set(cached) == set(hashes), (
            f"every non-terminal opening ply's hash must be cached, got {set(cached)}"
        )
        # ply 2's submitted eval: eval_cp=30, best_move="g1f3" (row hash base+2).
        assert cached[base + 2][0] == 30
        assert cached[base + 2][2] == "g1f3"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, hashes)


@pytest.mark.asyncio
async def test_lease_shrinks_after_submit(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A second game whose game_positions reach a hash the first
    submit cached (with a pv) gets it back from _fetch_cached_opening_hashes,
    so _lease_position_redundant drops that position from its lease.

    A single submit's write is a CANDIDATE (one source),
    invisible to the lease-omit path until a second, independent source agrees.
    This test's point is the submit-writes-the-cache mechanism,
    not the confirmation scheme (covered by test_fetch_cached_opening_hashes_
    confirmed_only), so it explicitly confirms the resulting row before
    asserting the lease-omission behavior."""
    import chess

    from app.routers.eval_remote import (
        _apply_atomic_submit,
        _fetch_cached_opening_hashes,
        _lease_position_redundant,
    )
    from app.services.eval_apply import _FullPlyEvalTarget

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76800
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )
    # Ply 2's submitted eval carries a real pv so the resulting cache row is
    # omittable from a later lease (_fetch_cached_opening_hashes gates on pv).
    with_pv = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
    for e in with_pv:
        if e["ply"] == 2:
            e["pv"] = "g1f3 b8c6 f1c4"
    hashes = [base + p for p in range(6)]

    try:
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, with_pv), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 0

        # The submit's own write is only a candidate.
        # Confirm it explicitly so the lease-omission assertion below still
        # exercises the mechanism this test is actually about.
        async with eval_worker_session_maker() as session:
            await session.execute(
                sa.text(
                    "UPDATE opening_position_eval SET confirmed = true, n_sources = 2"
                    " WHERE full_hash = :fh"
                ),
                {"fh": base + 2},
            )
            await session.commit()

        # A second game whose game_positions reach the same hash at some other ply.
        second_gp_rows: list[tuple[int, int, int | None, int | None]] = [(3, base + 2, None, None)]
        board = chess.Board()
        async with eval_worker_session_maker() as session:
            cached_hashes = await _fetch_cached_opening_hashes(session, second_gp_rows)
        assert base + 2 in cached_hashes, (
            "a pv-bearing cache row from the first submit must be omittable from a "
            "second game's lease"
        )

        target = _FullPlyEvalTarget(
            game_id=99, ply=3, full_hash=base + 2, board=board, eval_cp=None, eval_mate=None
        )
        assert _lease_position_redundant(target, cached_hashes) is True, (
            "the cached, pv-bearing opening position must be dropped from the lease"
        )
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, hashes)


@pytest.mark.asyncio
async def test_submit_no_self_write(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A ply the worker did NOT evaluate — whose value the
    dedup merge injected into engine_result_map — must not round-trip back into
    the cache. Seed a cache row, submit a game whose opening ply is a dedup hit
    (omitted by the worker), and assert the cache row is byte-identical and no
    other row appeared."""
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 76900
    game_id = await _insert_game(eval_worker_session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": None, "eval_mate": None} for p in range(6)],
    )
    # Seed the cache for ply 1's hash (== _BLUNDER_SUBMIT_EVALS_142's own eval, so a
    # cache write of the same values would be indistinguishable from a self-write
    # unless the pre-merge snapshot is doing the excluding).
    await _insert_opening_cache(eval_worker_session_maker, [(base + 1, 20, None, "e2e4")])
    hashes = [base + p for p in range(6)]
    # Worker omits ply 1 entirely — its value only reaches engine_result_map via
    # the dedup merge, never via the worker's own submission.
    partial = [e for e in _BLUNDER_SUBMIT_EVALS_142 if e["ply"] != 1]

    try:
        before = await _fetch_cache_rows(eval_worker_session_maker, [base + 1])

        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, partial), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 0, "cached opening must fill the hole server-side"

        after = await _fetch_cache_rows(eval_worker_session_maker, [base + 1])
        assert after == before, (
            f"the dedup-sourced ply's cache row must be byte-identical, before={before}, "
            f"after={after}"
        )
        # The other five plies WERE freshly evaluated by the worker and must still be
        # cached — proving the exclusion is scoped to the dedup-sourced ply only.
        other_hashes = [base + p for p in range(6) if p != 1]
        cached_others = await _fetch_cache_rows(eval_worker_session_maker, other_hashes)
        assert set(cached_others) == set(other_hashes)
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, hashes)


@pytest.mark.asyncio
async def test_submit_lichess_game_no_cache_write(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """A submit for a lichess-eval game writes no opening cache row,
    matching the provenance rule already enforced for the backfill/tick lanes."""
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, eval_worker_session_maker)

    user_id = eval_worker_test_user
    base = 77000
    game_id = await _insert_game(
        eval_worker_session_maker,
        user_id,
        pgn=_SIX_PLY_PGN_142,
        lichess_evals_at=datetime.now(timezone.utc),
    )
    await _insert_game_positions(
        eval_worker_session_maker,
        user_id,
        game_id,
        [{"ply": p, "full_hash": base + p, "eval_cp": 15 + p, "eval_mate": None} for p in range(6)],
    )
    hashes = [base + p for p in range(6)]
    # Evals for the real plies, best_move matching the played moves, plus the terminal
    # (ply 6) with a pv: since Phase 274 a lichess-eval game's terminal is leased for its
    # pv, and a terminal without one is a hole. No ply is left holed.
    played_uci = ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5"]
    partial: list[dict[str, object]] = [
        {"ply": p, "eval_cp": 15 + p, "eval_mate": None, "best_move": played_uci[p], "pv": None}
        for p in range(6)
    ]
    partial.append(
        {"ply": 6, "eval_cp": 21, "eval_mate": None, "best_move": "e1g1", "pv": "e1g1 g8f6"}
    )

    try:
        resp = await _apply_atomic_submit(
            game_id, _atomic_request(game_id, partial), worker_id="test-worker", last_ip=None
        )
        assert resp.failed_ply_count == 0

        cached = await _fetch_cache_rows(eval_worker_session_maker, hashes)
        assert cached == {}, f"a lichess-eval game must write NO opening cache rows, got {cached}"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
        await _delete_opening_cache(eval_worker_session_maker, hashes)


# ─── Tier-4b bestmove-lease/submit endpoint tests ──────

_BESTMOVE_LEASE_URL = "/api/eval/remote/bestmove-lease"
_BESTMOVE_SUBMIT_URL = "/api/eval/remote/bestmove-submit"

# "1. a4 a5 2. h4 h5" -- find_opening_ply_count(['a4','a5','h4']) == 2 (verified
# against the real openings.tsv data): plies 0-1 are book, plies 2-3 are out-of-book.
# UCIs: a4=a2a4, a5=a7a5, h4=h2h4, h5=h7h5.
_BESTMOVE_PGN: str = "1. a4 a5 2. h4 h5 *"


class TestBestMoveLeaseEndpoint:
    """POST /eval/remote/bestmove-lease.

    Tests:
    - bestmove_lease_requires_operator_token: missing/wrong token -> 403/401
    - bestmove_lease_disabled_returns_204: BEST_MOVE_BACKFILL_ENABLED=False -> 204,
      no DB round-trip (settings gate checked BEFORE any claim)
    - bestmove_lease_empty_queue_returns_204: no tier-4b pick -> 204
    - bestmove_lease_candidate_plies: server-recomputed candidate set matches the
      out-of-book/played==best/usable-eval reconstruction
    - bestmove_lease_zero_candidates_stamps_completed: a picked game with zero
      candidates stamps best_moves_completed_at directly (forward progress)
    """

    @pytest.mark.asyncio
    async def test_bestmove_lease_requires_operator_token(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", "")
        async with _make_client() as client:
            resp = await client.post(_BESTMOVE_LEASE_URL)
        assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.text}"

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        async with _make_client() as client:
            resp = await client.post(_BESTMOVE_LEASE_URL, headers={"X-Operator-Token": "bad-token"})
        assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"

    @pytest.mark.asyncio
    async def test_bestmove_lease_disabled_returns_204(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        """BEST_MOVE_BACKFILL_ENABLED=False -> 204 before any DB round-trip
        (single switch)."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "BEST_MOVE_BACKFILL_ENABLED", False)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        spy = AsyncMock(return_value=None)
        monkeypatch.setattr(eval_remote_module, "_claim_tier4_bestmove", spy)

        async with _make_client() as client:
            resp = await client.post(
                _BESTMOVE_LEASE_URL,
                params=_CURRENT_WORKER_PARAMS,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 204, f"Expected 204, got {resp.status_code}: {resp.text}"
        assert spy.await_count == 0, "_claim_tier4_bestmove must not be called when disabled"

    @pytest.mark.asyncio
    async def test_bestmove_lease_empty_queue_returns_204(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "BEST_MOVE_BACKFILL_ENABLED", True)
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(
            eval_remote_module, "_claim_tier4_bestmove", AsyncMock(return_value=None)
        )

        async with _make_client() as client:
            resp = await client.post(
                _BESTMOVE_LEASE_URL,
                params=_CURRENT_WORKER_PARAMS,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 204, f"Expected 204, got {resp.status_code}: {resp.text}"

    @pytest.mark.asyncio
    async def test_bestmove_lease_candidate_plies(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A tier-4b-eligible game with an out-of-book played==best ply leases 200
        with exactly the server-recomputed candidate set (ply+fen only)."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "BEST_MOVE_BACKFILL_ENABLED", True)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_BESTMOVE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            game_id,
            [
                {"ply": 0, "full_hash": 1, "best_move": "a2a4", "eval_cp": 1},
                {"ply": 1, "full_hash": 2, "best_move": "h2h4", "eval_cp": 2},
                {"ply": 2, "full_hash": 3, "best_move": "h2h4", "eval_cp": 3},
                # ply 3: played h7h5, stored best differs -> not a candidate.
                {"ply": 3, "full_hash": 4, "best_move": "a7a6", "eval_cp": 4},
            ],
        )
        monkeypatch.setattr(
            eval_remote_module,
            "_claim_tier4_bestmove",
            AsyncMock(return_value=(game_id, user_id)),
        )

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            body = resp.json()
            assert body["game_id"] == game_id
            assert "leased_at" in body
            positions = body["positions"]
            assert [p["ply"] for p in positions] == [2], (
                f"Expected exactly candidate ply 2, got {positions}"
            )
            assert "move_uci" not in positions[0], "lease positions must carry no move_uci field"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_bestmove_lease_zero_candidates_stamps_completed(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A picked game with zero candidate plies (no GamePosition rows at all)
        stamps best_moves_completed_at directly and returns 204 (forward
        progress -- the ES lottery must never re-draw it)."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "BEST_MOVE_BACKFILL_ENABLED", True)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_BESTMOVE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        # No GamePosition rows inserted -> zero candidates.
        monkeypatch.setattr(
            eval_remote_module,
            "_claim_tier4_bestmove",
            AsyncMock(return_value=(game_id, user_id)),
        )

        try:
            assert (
                await _get_game_best_moves_completed_at(eval_worker_session_maker, game_id) is None
            )

            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 204, f"Expected 204, got {resp.status_code}: {resp.text}"

            stamped = await _get_game_best_moves_completed_at(eval_worker_session_maker, game_id)
            assert stamped is not None, (
                "best_moves_completed_at must be stamped directly on a zero-candidate pick"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


async def _seed_bestmove_submit_game(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    *,
    lichess: bool = False,
) -> int:
    """Insert a tier-4b-eligible game (_BESTMOVE_PGN) with GamePosition rows wired
    so ply 2 (h4, white) is the out-of-book played==best candidate: eval_of_position(2)
    (row 1's stored eval) is a wide +300 so a submitted second_cp=-100 clears
    INACCURACY_DROP. Ratings are seeded so _build_best_move_candidates can pin the
    Maia ELO. With lichess=True the stored eval_cp represents a LICHESS %eval
    (lichess_evals_at set) — the case where best_cp must NOT come from the stored row.
    Returns game_id."""
    from app.models.game import Game

    now = datetime.now(timezone.utc)
    game_id = await _insert_game(
        session_maker,
        user_id,
        pgn=_BESTMOVE_PGN,
        full_evals_completed_at=now,
        lichess_evals_at=now if lichess else None,
    )
    await _insert_game_positions(
        session_maker,
        user_id,
        game_id,
        [
            {"ply": 0, "full_hash": 61500, "best_move": "a2a4", "eval_cp": 1},
            {"ply": 1, "full_hash": 61501, "best_move": "h2h4", "eval_cp": 300},
            {"ply": 2, "full_hash": 61502, "best_move": "h2h4", "eval_cp": 3},
            # ply 3: played h7h5, stored best differs -> never a candidate.
            {"ply": 3, "full_hash": 61503, "best_move": "a7a6", "eval_cp": 4},
        ],
    )
    async with session_maker() as rating_session:
        await rating_session.execute(
            sa.update(Game)
            .where(Game.id == game_id)
            .values(white_rating=1500, black_rating=1500, time_control_bucket="blitz")
        )
        await rating_session.commit()
    return game_id


class TestBestMoveSubmitEndpoint:
    """POST /eval/remote/bestmove-submit.

    Tests:
    - bestmove_submit_sf_version_mismatch: version gate -> 422
    - bestmove_submit_game_not_found: -> 404
    - bestmove_submit_minimal_write_no_reclassify: writes ONLY game_best_moves +
      stamps best_moves_completed_at; apply_full_eval/_classify_and_fill_oracle
      are never called (structural isolation)
    - bestmove_submit_out_of_range_ply_422: a submitted ply outside [0, game_length)
      -> 422, no write
    - bestmove_submit_foreign_ply_dropped: an in-range, non-candidate ply's
      second-best is silently dropped -> no row for that ply, still 200
    - bestmove_submit_existing_flaws_unchanged: game_flaws rows are byte-identical
      before/after
    """

    @pytest.mark.asyncio
    async def test_bestmove_submit_sf_version_mismatch(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "Stockfish 18")
        payload = {
            "game_id": 1,
            "sf_version": "Stockfish 17",
            "evals": [],
        }
        async with _make_client() as client:
            resp = await client.post(
                _BESTMOVE_SUBMIT_URL,
                json=payload,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 422, f"Expected 422, got {resp.status_code}: {resp.text}"

    @pytest.mark.asyncio
    async def test_bestmove_submit_game_not_found(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        payload = {
            "game_id": -1,
            "sf_version": "Stockfish 18",
            "evals": [],
        }
        async with _make_client() as client:
            resp = await client.post(
                _BESTMOVE_SUBMIT_URL,
                json=payload,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 404, f"Expected 404, got {resp.status_code}: {resp.text}"

    @pytest.mark.asyncio
    async def test_bestmove_submit_minimal_write_no_reclassify(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A submit writes a game_best_moves row + stamps best_moves_completed_at,
        and does NOT call apply_full_eval / _classify_and_fill_oracle."""
        import app.services.eval_apply as eval_apply_module
        from app.services import maia_engine

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
        # The stamp is gated on maia_engine.is_maia_available(),
        # so this positive-path test must mark Maia present (sentinel session object),
        # mirroring test_full_drain_tick_tier4b_minimal_path in test_full_eval_drain.py.
        monkeypatch.setattr(maia_engine, "_session", object())

        apply_full_eval_spy = AsyncMock(side_effect=AssertionError("must not be called"))
        classify_spy = AsyncMock(side_effect=AssertionError("must not be called"))
        monkeypatch.setattr(eval_apply_module, "apply_full_eval", apply_full_eval_spy)
        monkeypatch.setattr(eval_apply_module, "_classify_and_fill_oracle", classify_spy)

        user_id = eval_worker_test_user
        game_id = await _seed_bestmove_submit_game(eval_worker_session_maker, user_id)

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "evals": [
                {"ply": 2, "second_cp": -100, "second_mate": None, "second_uci": "a2a3"},
            ],
        }

        try:
            assert await _count_game_best_moves(eval_worker_session_maker, game_id) == 0
            assert (
                await _get_game_best_moves_completed_at(eval_worker_session_maker, game_id) is None
            )

            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            body = resp.json()
            assert body["game_id"] == game_id
            assert body["rows_written"] == 1, f"Expected exactly 1 row written, got {body}"

            assert apply_full_eval_spy.await_count == 0, "apply_full_eval must never be called"
            assert classify_spy.await_count == 0, "_classify_and_fill_oracle must never be called"

            assert await _count_game_best_moves(eval_worker_session_maker, game_id) == 1
            stamped = await _get_game_best_moves_completed_at(eval_worker_session_maker, game_id)
            assert stamped is not None, "best_moves_completed_at must be stamped on submit"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_bestmove_submit_lichess_uses_worker_best_cp(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """New worker: for a LICHESS game the stored
        eval_cp is lichess %eval, so the worker's submitted fresh best_cp must be
        used for the game_best_moves row (NOT the stored 300)."""
        import app.services.eval_apply as eval_apply_module
        from app.services import maia_engine

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
        monkeypatch.setattr(maia_engine, "_session", object())
        # A submitted best_cp means NO re-search — assert the engine is never called.
        no_search = AsyncMock(return_value=(None, None, None, None, None, None, None))
        monkeypatch.setattr(eval_apply_module.engine_service, "evaluate_nodes_multipv2", no_search)

        user_id = eval_worker_test_user
        game_id = await _seed_bestmove_submit_game(eval_worker_session_maker, user_id, lichess=True)
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "evals": [
                {
                    "ply": 2,
                    "second_cp": -100,
                    "second_mate": None,
                    "second_uci": "a2a3",
                    "best_cp": 250,  # fresh Stockfish best from the worker (Option B)
                    "best_mate": None,
                },
            ],
        }
        try:
            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_SUBMIT_URL, json=payload, headers={"X-Operator-Token": _TEST_TOKEN}
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            best_cp_by_ply = await _get_best_cp_by_ply(eval_worker_session_maker, game_id)
            assert best_cp_by_ply.get(2) == 250, (
                f"lichess game must store the worker-submitted best_cp 250, not the stored "
                f"lichess eval 300; got {best_cp_by_ply}"
            )
            assert no_search.await_count == 0, "No re-search when the worker submits best_cp"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_bestmove_submit_lichess_old_worker_researches_best_cp(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Old worker (transition fallback): a worker
        omits best_cp, so for a LICHESS game the server re-searches the candidate ply
        and stores the FRESH Stockfish best_cp (275), never the stored lichess eval (300)."""
        import app.services.eval_apply as eval_apply_module
        from app.services import maia_engine

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
        monkeypatch.setattr(maia_engine, "_session", object())
        # Fresh re-search returns best_cp=275 (res[0]); the runner-up here is unused
        # (second comes from the submitted -100).
        research = AsyncMock(return_value=(275, None, "h2h4", "h2h4", -999, None, "a2a3"))
        monkeypatch.setattr(eval_apply_module.engine_service, "evaluate_nodes_multipv2", research)

        user_id = eval_worker_test_user
        game_id = await _seed_bestmove_submit_game(eval_worker_session_maker, user_id, lichess=True)
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "evals": [
                # Old-worker payload: no best_cp/best_mate keys.
                {"ply": 2, "second_cp": -100, "second_mate": None, "second_uci": "a2a3"},
            ],
        }
        try:
            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_SUBMIT_URL, json=payload, headers={"X-Operator-Token": _TEST_TOKEN}
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            best_cp_by_ply = await _get_best_cp_by_ply(eval_worker_session_maker, game_id)
            assert best_cp_by_ply.get(2) == 275, (
                f"lichess game from an old worker must re-search best_cp (275), not use the "
                f"stored lichess eval (300); got {best_cp_by_ply}"
            )
            assert research.await_count == 1, (
                "The stale lichess ply must be re-searched exactly once"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_bestmove_submit_engine_ignores_worker_best_cp(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """An ENGINE game's stored eval already IS our Stockfish, so
        it keeps the stored best_cp (300) and ignores any submitted best_cp — byte-identical
        to the old worker's behavior (the is_lichess_eval_game guard)."""
        import app.services.eval_apply as eval_apply_module
        from app.services import maia_engine

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
        monkeypatch.setattr(maia_engine, "_session", object())
        no_search = AsyncMock(return_value=(None, None, None, None, None, None, None))
        monkeypatch.setattr(eval_apply_module.engine_service, "evaluate_nodes_multipv2", no_search)

        user_id = eval_worker_test_user
        game_id = await _seed_bestmove_submit_game(
            eval_worker_session_maker, user_id, lichess=False
        )
        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "evals": [
                # Even a new worker's submitted best_cp is ignored for engine games.
                {
                    "ply": 2,
                    "second_cp": -100,
                    "second_mate": None,
                    "second_uci": "a2a3",
                    "best_cp": 999,
                    "best_mate": None,
                },
            ],
        }
        try:
            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_SUBMIT_URL, json=payload, headers={"X-Operator-Token": _TEST_TOKEN}
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            best_cp_by_ply = await _get_best_cp_by_ply(eval_worker_session_maker, game_id)
            assert best_cp_by_ply.get(2) == 300, (
                f"engine game must keep the stored best_cp 300 and ignore the submitted 999; "
                f"got {best_cp_by_ply}"
            )
            assert no_search.await_count == 0, "Engine games must never re-search"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_bestmove_submit_maia_absent_never_stamps(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """GUARDRAIL: with maia_engine._session forced to
        None, best_moves_completed_at MUST stay NULL after a submit even
        though score_move is mocked to SUCCEED (rows_written would be
        non-zero if row-count alone gated the stamp) -- proving the stamp is
        independently gated by maia_engine.is_maia_available(), never
        inferred from row count (mirrors the drain-path guardrail,
        test_maia_absent_never_stamps_best_moves_completed_at in
        tests/services/test_full_eval_drain.py). Before the fix,
        _apply_bestmove_submit stamped unconditionally, permanently
        excluding a Maia-absent backend's submits from the tier-4b lottery
        (best_moves_completed_at IS NULL predicate) with zero rows written."""
        import app.services.eval_apply as eval_apply_module
        from app.services import maia_engine

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
        # THE GUARDRAIL SETUP: Maia session forced ABSENT, but score_move is
        # mocked to SUCCEED anyway. If the stamp were (incorrectly) gated by
        # rows_written being non-zero rather than is_maia_available(), this
        # test would wrongly observe the stamp fire.
        monkeypatch.setattr(maia_engine, "_session", None)

        user_id = eval_worker_test_user
        game_id = await _seed_bestmove_submit_game(eval_worker_session_maker, user_id)

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "evals": [
                {"ply": 2, "second_cp": -100, "second_mate": None, "second_uci": "a2a3"},
            ],
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

            stamped = await _get_game_best_moves_completed_at(eval_worker_session_maker, game_id)
            assert stamped is None, (
                "GUARDRAIL VIOLATION: best_moves_completed_at must stay NULL when "
                "maia_engine._session is None (Maia-absent backend), even though "
                "score_move was mocked to succeed. Stamping here would "
                "permanently lock this game out of the tier-4b lottery on a "
                "Maia-absent backend (D-01 correctness requirement)."
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_bestmove_submit_out_of_range_ply_422(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """A submitted ply outside [0, game_length) is rejected 422 before any
        write."""
        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _seed_bestmove_submit_game(eval_worker_session_maker, user_id)

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "evals": [
                # game_length == 4 (plies 0-3) -> ply 4 is one past the end.
                {"ply": 4, "second_cp": -100, "second_mate": None, "second_uci": "a2a3"},
            ],
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 422, f"Expected 422, got {resp.status_code}: {resp.text}"
            assert await _count_game_best_moves(eval_worker_session_maker, game_id) == 0, (
                "Rejection must happen before any write"
            )
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_bestmove_submit_foreign_ply_dropped(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """An in-range ply that is NOT a real candidate (ply 3: played != stored
        best) is silently dropped -- no row for it, and the request still
        succeeds (mirrors the second_best guard precedent)."""
        import app.services.eval_apply as eval_apply_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
        # Ply 2 IS a real candidate with no submitted runner-up, so
        # _build_best_move_candidates fires its targeted fallback for it. With a
        # warm global Stockfish pool (earlier tests in a serial full-suite run) the
        # real engine call succeeded and legitimately wrote a ply-2 row, flipping
        # rows_written to 1 — an order-dependent failure. Stub the fallback to
        # return no runner-up so this test isolates the foreign-ply invariant only.
        fallback_stub = AsyncMock(return_value=(None, None, None, None, None, None, None))
        monkeypatch.setattr(
            eval_apply_module.engine_service, "evaluate_nodes_multipv2", fallback_stub
        )

        user_id = eval_worker_test_user
        game_id = await _seed_bestmove_submit_game(eval_worker_session_maker, user_id)

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "evals": [
                # ply 3 is in-range but never a candidate (played != stored best).
                {"ply": 3, "second_cp": -100, "second_mate": None, "second_uci": "a2a3"},
            ],
        }

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
            assert resp.json()["rows_written"] == 0, (
                "A foreign (non-candidate) ply must produce no row"
            )
            assert await _count_game_best_moves(eval_worker_session_maker, game_id) == 0
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_bestmove_submit_existing_flaws_unchanged(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """Existing game_flaws rows are byte-identical before/after a bestmove
        submit -- game_flaws is never read or written here."""
        import app.services.eval_apply as eval_apply_module
        from app.models.game_flaw import GameFlaw

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)

        user_id = eval_worker_test_user
        game_id = await _seed_bestmove_submit_game(eval_worker_session_maker, user_id)
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)

        async def _snapshot_flaws() -> list[tuple[object, ...]]:
            async with eval_worker_session_maker() as session:
                result = await session.execute(
                    select(
                        GameFlaw.game_id,
                        GameFlaw.ply,
                        GameFlaw.severity,
                        GameFlaw.phase,
                        GameFlaw.is_miss,
                        GameFlaw.is_lucky,
                        GameFlaw.is_reversed,
                        GameFlaw.is_squandered,
                        GameFlaw.allowed_pv_lines,
                        GameFlaw.missed_pv_lines,
                    )
                    .where(GameFlaw.game_id == game_id)
                    .order_by(GameFlaw.ply)
                )
                return [tuple(row) for row in result.all()]

        payload = {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "evals": [
                {"ply": 2, "second_cp": -100, "second_mate": None, "second_uci": "a2a3"},
            ],
        }

        try:
            before = await _snapshot_flaws()
            assert len(before) == 1, "fixture must seed exactly one flaw row"

            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_SUBMIT_URL,
                    json=payload,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

            after = await _snapshot_flaws()
            assert after == before, "game_flaws rows must be byte-identical after a bestmove submit"
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


class TestTier4LeaseVersionGate:
    """SEED-261112-s4v: /flaw-blob-lease and /bestmove-lease gate on worker_schema_version.

    The claim functions are replaced by spies, so no DB rows are needed: an old worker
    must get 204 with the spy never awaited; the minimum version reaches the claim.
    """

    _OLD_VERSION_PARAMS: tuple[dict[str, int], ...] = (
        {},  # omitted entirely: un-updated binary
        {"worker_schema_version": 1},
        {"worker_schema_version": WORKER_SCHEMA_VERSION_MIN - 1},
    )

    @pytest.mark.asyncio
    async def test_flaw_blob_lease_old_worker_204_before_claim(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        spy = AsyncMock(return_value=None)
        monkeypatch.setattr(eval_remote_module, "_lease_tier4_blob", spy)

        for params in self._OLD_VERSION_PARAMS:
            async with _make_client() as client:
                resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=params,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 204, f"params={params}: {resp.status_code} {resp.text}"
        assert spy.await_count == 0, "old workers must be gated before _lease_tier4_blob"

    @pytest.mark.asyncio
    async def test_flaw_blob_lease_current_worker_reaches_claim(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        spy = AsyncMock(return_value=None)
        monkeypatch.setattr(eval_remote_module, "_lease_tier4_blob", spy)

        async with _make_client() as client:
            resp = await client.post(
                _FLAW_BLOB_LEASE_URL,
                params=_CURRENT_WORKER_PARAMS,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 204, f"{resp.status_code} {resp.text}"
        assert spy.await_count == 1

    @pytest.mark.asyncio
    async def test_bestmove_lease_old_worker_204_before_claim(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "BEST_MOVE_BACKFILL_ENABLED", True)
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        spy = AsyncMock(return_value=None)
        monkeypatch.setattr(eval_remote_module, "_claim_tier4_bestmove", spy)

        for params in self._OLD_VERSION_PARAMS:
            async with _make_client() as client:
                resp = await client.post(
                    _BESTMOVE_LEASE_URL,
                    params=params,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 204, f"params={params}: {resp.status_code} {resp.text}"
        assert spy.await_count == 0, "old workers must be gated before _claim_tier4_bestmove"

    @pytest.mark.asyncio
    async def test_bestmove_lease_current_worker_reaches_claim(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
    ) -> None:
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "BEST_MOVE_BACKFILL_ENABLED", True)
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        spy = AsyncMock(return_value=None)
        monkeypatch.setattr(eval_remote_module, "_claim_tier4_bestmove", spy)

        async with _make_client() as client:
            resp = await client.post(
                _BESTMOVE_LEASE_URL,
                params=_CURRENT_WORKER_PARAMS,
                headers={"X-Operator-Token": _TEST_TOKEN},
            )
        assert resp.status_code == 204, f"{resp.status_code} {resp.text}"
        assert spy.await_count == 1


# ─── SEED-261112-s4v D-03: tier-4 lane with a single NULL blob line ────────────

# New user-id range for the per-line tests (never 992xx / 993xx).
_TEST_USER_ID_252: int = 252_200

# A five-ply game whose positions at the flaw ply (2) and the next ply (3) carry long (4-ply)
# stored pvs, so both the missed (3 solver nodes) and the allowed (2 solver nodes) walks lease
# several tokens.
_PER_LINE_PGN: str = "1. e4 e5 2. Nf3 Nc6 3. Bc4 *"
_PER_LINE_FLAW_PLY: int = 2
_PER_LINE_PV_BY_PLY: dict[int, str | None] = {
    0: None,
    1: None,
    2: "g1f3 b8c6 f1c4 g8f6",
    3: "b8c6 f1c4 g8f6 d2d3",
    4: None,
}
# A stored (kept) blob and its tags, used to prove the untouched line stays byte-identical.
_KEPT_BLOB: list[dict[str, Any]] = [
    {"b": 42, "bm": None, "s": 7, "sm": None, "su": "d7d5"},
    {"b": 0, "bm": None, "s": None, "sm": None, "su": ""},
    {"b": -13, "bm": None, "s": -90, "sm": None, "su": "a7a6"},
]
_KEPT_TAGS: dict[str, int] = {"motif": 5, "piece": 3, "confidence": 70, "depth": 1}
# A stale tag on the line being re-walked: it must be re-derived (the classifier finds no
# tactic in this quiet position, so the value ends up NULL).
_STALE_TAG_MOTIF: int = 9


@pytest_asyncio.fixture(scope="session")
async def per_line_test_user(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
) -> int:
    """Ensure the per-line test user exists in the per-run test DB. Returns user_id."""
    from app.models.user import User

    async with eval_worker_session_maker() as session:
        existing = await session.execute(select(User).where(User.id == _TEST_USER_ID_252))
        if existing.unique().scalar_one_or_none() is None:
            session.add(
                User(
                    id=_TEST_USER_ID_252,
                    email=f"eval-worker-test-{_TEST_USER_ID_252}@example.com",
                    hashed_password="fakehash",
                    is_active=True,
                    is_superuser=False,
                    is_verified=True,
                )
            )
            await session.commit()
    return _TEST_USER_ID_252


async def _seed_per_line_game(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    *,
    null_lines: frozenset[str],
    pv_by_ply: dict[int, str | None] | None = None,
    second_flaw_ply: int | None = None,
) -> int:
    """Seed a tier-4 game with one flaw (ply 2) whose `null_lines` blob columns are SQL NULL.

    `pv_by_ply` overrides the stored pvs; `second_flaw_ply` adds a bare flaw (both lines NULL).

    Lines not in `null_lines` get _KEPT_BLOB and carry _KEPT_TAGS in their four tactic
    columns; NULL lines carry a stale motif so a re-derivation is observable. The game has
    full_evals_completed_at set and blobs_completed_at NULL (a pending tier-4 game).
    """
    from app.models.game_flaw import GameFlaw
    from app.models.game_position import GamePosition

    game_id = await _insert_game(
        session_maker,
        user_id,
        pgn=_PER_LINE_PGN,
        full_evals_completed_at=datetime.now(timezone.utc),
    )
    async with session_maker() as session:
        for ply, pv in (pv_by_ply or _PER_LINE_PV_BY_PLY).items():
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    full_hash=hash((game_id, ply)) & 0x7FFFFFFFFFFFFFFF,
                    white_hash=0,
                    black_hash=0,
                    eval_cp=0,
                    pv=pv,
                )
            )
        flaw = GameFlaw(
            user_id=user_id,
            game_id=game_id,
            ply=_PER_LINE_FLAW_PLY,
            severity=2,
            phase=0,
            is_miss=False,
            is_lucky=False,
            is_reversed=False,
            is_squandered=False,
            fen="rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR",
        )
        for line in ("allowed", "missed"):
            if line in null_lines:
                # Do NOT set the blob column: it stays SQL NULL (asyncpg JSONB caution,
                # an explicit None would write JSON null). The stale tag must be re-derived.
                setattr(flaw, f"{line}_tactic_motif", _STALE_TAG_MOTIF)
            else:
                setattr(flaw, f"{line}_pv_lines", _KEPT_BLOB)
                for suffix, value in _KEPT_TAGS.items():
                    setattr(flaw, f"{line}_tactic_{suffix}", value)
        session.add(flaw)
        if second_flaw_ply is not None:
            session.add(
                GameFlaw(
                    user_id=user_id,
                    game_id=game_id,
                    ply=second_flaw_ply,
                    severity=2,
                    phase=0,
                    is_miss=False,
                    is_lucky=False,
                    is_reversed=False,
                    is_squandered=False,
                    fen="rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR",
                )
            )
        await session.commit()
    return game_id


async def _fetch_per_line_flaw(
    session_maker: async_sessionmaker[AsyncSession], game_id: int, ply: int = _PER_LINE_FLAW_PLY
) -> dict[str, Any]:
    """Read the seeded flaw's blob (as text, for byte comparison) and tag columns."""
    async with session_maker() as session:
        row = (
            (
                await session.execute(
                    sa.text(
                        "SELECT allowed_pv_lines::text AS allowed_text,"
                        " missed_pv_lines::text AS missed_text,"
                        " allowed_pv_lines IS NULL AS allowed_is_null,"
                        " missed_pv_lines IS NULL AS missed_is_null,"
                        " allowed_tactic_motif, allowed_tactic_piece,"
                        " allowed_tactic_confidence, allowed_tactic_depth,"
                        " missed_tactic_motif, missed_tactic_piece,"
                        " missed_tactic_confidence, missed_tactic_depth"
                        " FROM game_flaws WHERE game_id = :g AND ply = :p"
                    ),
                    {"g": game_id, "p": ply},
                )
            )
            .mappings()
            .one()
        )
    return dict(row)


async def _fetch_blobs_completed_at(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> datetime | None:
    async with session_maker() as session:
        return await session.scalar(
            sa.text("SELECT blobs_completed_at FROM games WHERE id = :g"), {"g": game_id}
        )


async def _fetch_position_evals(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> list[tuple[int, int | None, int | None]]:
    """(ply, eval_cp, eval_mate) of every position row, to prove they are left alone."""
    async with session_maker() as session:
        rows = await session.execute(
            sa.text(
                "SELECT ply, eval_cp, eval_mate FROM game_positions WHERE game_id = :g ORDER BY ply"
            ),
            {"g": game_id},
        )
        return [(r.ply, r.eval_cp, r.eval_mate) for r in rows]


def _constant_submit_evals(lease_positions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One worker eval per leased token (constant best_cp, no second move)."""
    return [
        {
            "token": pos["token"],
            "best_cp": 80,
            "best_mate": None,
            "second_cp": None,
            "second_mate": None,
            "second_uci": None,
        }
        for pos in lease_positions
    ]


class TestFlawBlobSingleNullLine:
    """Tier-4 lane for a flaw with only ONE NULL blob line (D-03)."""

    @pytest.mark.asyncio
    async def test_missed_only_null_line_end_to_end(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        per_line_test_user: int,
    ) -> None:
        """Lease -> submit with only missed NULL: only missed is leased, written and retagged."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        user_id = per_line_test_user
        game_id = await _seed_per_line_game(
            eval_worker_session_maker, user_id, null_lines=frozenset({"missed"})
        )
        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )
        try:
            before = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            assert before["missed_is_null"] and not before["allowed_is_null"]
            evals_before = await _fetch_position_evals(eval_worker_session_maker, game_id)

            async with _make_client() as client:
                lease_resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert lease_resp.status_code == 200, lease_resp.text
            positions = lease_resp.json()["positions"]
            assert len(positions) >= 2, "a 4-ply missed pv leases several solver nodes"
            prefix = f"{_PER_LINE_FLAW_PLY}:missed:"
            assert all(p["token"].startswith(prefix) for p in positions), positions

            async with _make_client() as client:
                submit_resp = await client.post(
                    _FLAW_BLOB_SUBMIT_URL,
                    json={
                        "game_id": game_id,
                        "sf_version": "Stockfish 18",
                        "evals": _constant_submit_evals(positions),
                    },
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert submit_resp.status_code == 200, submit_resp.text
            assert submit_resp.json()["blobs_written"] == 1

            after = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            # The re-walked line is now a real, non-empty blob.
            assert not after["missed_is_null"]
            assert after["missed_text"] not in (None, "[]")
            # The kept line is byte-identical (jsonb text equality) and its tags unchanged.
            assert after["allowed_text"] == before["allowed_text"]
            for suffix in _KEPT_TAGS:
                assert after[f"allowed_tactic_{suffix}"] == _KEPT_TAGS[suffix]
            # The re-walked line's stale tag was re-derived (quiet position -> no tactic).
            assert after["missed_tactic_motif"] != _STALE_TAG_MOTIF
            # Both lines filled: the game leaves the tier-4 backlog.
            assert await _fetch_blobs_completed_at(eval_worker_session_maker, game_id) is not None
            # D-06: the tier-4 per-line path never touches evals or best-move rows.
            assert await _fetch_position_evals(eval_worker_session_maker, game_id) == evals_before
            assert await _count_game_best_moves(eval_worker_session_maker, game_id) == 0
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    # ── helpers shared by the behaviour tests ────────────────────────────────

    async def _lease(self, client: httpx.AsyncClient) -> httpx.Response:
        return await client.post(
            _FLAW_BLOB_LEASE_URL,
            params=_CURRENT_WORKER_PARAMS,
            headers={"X-Operator-Token": _TEST_TOKEN},
        )

    async def _submit(
        self, client: httpx.AsyncClient, game_id: int, evals: list[dict[str, Any]]
    ) -> httpx.Response:
        return await client.post(
            _FLAW_BLOB_SUBMIT_URL,
            json={"game_id": game_id, "sf_version": "Stockfish 18", "evals": evals},
            headers={"X-Operator-Token": _TEST_TOKEN},
        )

    def _wire(
        self,
        monkeypatch: pytest.MonkeyPatch,
        session_maker: async_sessionmaker[AsyncSession],
        game_id: int,
        user_id: int,
    ) -> None:
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, session_maker)
        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )

    # ── sentinel branches ────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_all_sentinel_missed_only_keeps_allowed_line(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        per_line_test_user: int,
    ) -> None:
        """A missed-only NULL line whose node-0 pv is NULL -> 204, missed [], allowed intact."""
        no_pv = {**_PER_LINE_PV_BY_PLY, _PER_LINE_FLAW_PLY: None}
        game_id = await _seed_per_line_game(
            eval_worker_session_maker,
            per_line_test_user,
            null_lines=frozenset({"missed"}),
            pv_by_ply=no_pv,
        )
        self._wire(monkeypatch, eval_worker_session_maker, game_id, per_line_test_user)
        try:
            before = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            async with _make_client() as client:
                resp = await self._lease(client)
            assert resp.status_code == 204, resp.text
            after = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            assert after["missed_text"] == "[]"
            assert after["allowed_text"] == before["allowed_text"]
            for suffix in _KEPT_TAGS:
                assert after[f"allowed_tactic_{suffix}"] == _KEPT_TAGS[suffix]
            assert await _fetch_blobs_completed_at(eval_worker_session_maker, game_id) is not None
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_over_cap_sentinels_only_null_lines(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        per_line_test_user: int,
    ) -> None:
        """>MAX_SUBMIT_EVALS lease -> 204; every NULL line is sentineled, a kept line is not."""
        import app.routers.eval_remote as eval_remote_module
        from app.schemas.eval_remote import MAX_SUBMIT_EVALS, FlawBlobLeasePosition

        second_ply = 4
        game_id = await _seed_per_line_game(
            eval_worker_session_maker,
            per_line_test_user,
            null_lines=frozenset({"missed"}),
            second_flaw_ply=second_ply,
        )
        self._wire(monkeypatch, eval_worker_session_maker, game_id, per_line_test_user)
        oversized = [
            FlawBlobLeasePosition(
                token=f"{_PER_LINE_FLAW_PLY}:missed:{k}", fen="8/8/8/8/8/8/8/8 w - - 0 1"
            )
            for k in range(MAX_SUBMIT_EVALS + 1)
        ]
        monkeypatch.setattr(
            eval_remote_module,
            "_build_flaw_blob_lease_positions",
            AsyncMock(return_value=(oversized, set())),
        )
        try:
            before = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            async with _make_client() as client:
                resp = await self._lease(client)
            assert resp.status_code == 204, resp.text

            after = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            # Missed-only flaw: its NULL line is sentineled, its kept allowed line is not.
            assert after["missed_text"] == "[]"
            assert after["allowed_text"] == before["allowed_text"]
            for suffix in _KEPT_TAGS:
                assert after[f"allowed_tactic_{suffix}"] == _KEPT_TAGS[suffix]
            # Both-NULL flaw: both lines sentineled.
            other = await _fetch_per_line_flaw(eval_worker_session_maker, game_id, second_ply)
            assert other["allowed_text"] == "[]" and other["missed_text"] == "[]"
            assert await _fetch_blobs_completed_at(eval_worker_session_maker, game_id) is not None
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    # ── allowed-only, foreign line, both-NULL, idempotency ───────────────────

    @pytest.mark.asyncio
    async def test_allowed_only_null_line_end_to_end(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        per_line_test_user: int,
    ) -> None:
        """Mirror case: only allowed is NULL -> only allowed leased, written and retagged."""
        game_id = await _seed_per_line_game(
            eval_worker_session_maker, per_line_test_user, null_lines=frozenset({"allowed"})
        )
        self._wire(monkeypatch, eval_worker_session_maker, game_id, per_line_test_user)
        try:
            before = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            async with _make_client() as client:
                lease_resp = await self._lease(client)
                assert lease_resp.status_code == 200, lease_resp.text
                positions = lease_resp.json()["positions"]
                assert positions
                prefix = f"{_PER_LINE_FLAW_PLY}:allowed:"
                assert all(p["token"].startswith(prefix) for p in positions), positions
                submit_resp = await self._submit(client, game_id, _constant_submit_evals(positions))
            assert submit_resp.status_code == 200, submit_resp.text

            after = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            assert not after["allowed_is_null"] and after["allowed_text"] != "[]"
            assert after["missed_text"] == before["missed_text"]
            for suffix in _KEPT_TAGS:
                assert after[f"missed_tactic_{suffix}"] == _KEPT_TAGS[suffix]
            assert after["allowed_tactic_motif"] != _STALE_TAG_MOTIF
            assert await _fetch_blobs_completed_at(eval_worker_session_maker, game_id) is not None
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_token_for_kept_line_rejected_422(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        per_line_test_user: int,
    ) -> None:
        """A token for the allowed line of a missed-only flaw is outside the lease: 422, no write."""
        game_id = await _seed_per_line_game(
            eval_worker_session_maker, per_line_test_user, null_lines=frozenset({"missed"})
        )
        self._wire(monkeypatch, eval_worker_session_maker, game_id, per_line_test_user)
        try:
            before = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            foreign = _constant_submit_evals(
                [{"token": f"{_PER_LINE_FLAW_PLY}:allowed:0", "fen": ""}]
            )
            async with _make_client() as client:
                resp = await self._submit(client, game_id, foreign)
            assert resp.status_code == 422, resp.text
            after = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            assert after == before, "a rejected submit must not write anything"
            assert after["missed_is_null"]
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_both_null_flaw_behaves_as_before(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        per_line_test_user: int,
    ) -> None:
        """Both lines NULL: both leased and written, both lines' tags re-derived."""
        game_id = await _seed_per_line_game(
            eval_worker_session_maker,
            per_line_test_user,
            null_lines=frozenset({"allowed", "missed"}),
        )
        self._wire(monkeypatch, eval_worker_session_maker, game_id, per_line_test_user)
        try:
            async with _make_client() as client:
                lease_resp = await self._lease(client)
                assert lease_resp.status_code == 200, lease_resp.text
                positions = lease_resp.json()["positions"]
                lines = {p["token"].split(":")[1] for p in positions}
                assert lines == {"allowed", "missed"}
                submit_resp = await self._submit(client, game_id, _constant_submit_evals(positions))
            assert submit_resp.status_code == 200, submit_resp.text
            after = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
            for line in ("allowed", "missed"):
                assert not after[f"{line}_is_null"] and after[f"{line}_text"] != "[]"
                assert after[f"{line}_tactic_motif"] != _STALE_TAG_MOTIF
            assert await _fetch_blobs_completed_at(eval_worker_session_maker, game_id) is not None
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_second_identical_submit_is_a_noop(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        per_line_test_user: int,
    ) -> None:
        """Re-submitting after a successful submit returns blobs_written 0 and writes nothing."""
        game_id = await _seed_per_line_game(
            eval_worker_session_maker, per_line_test_user, null_lines=frozenset({"missed"})
        )
        self._wire(monkeypatch, eval_worker_session_maker, game_id, per_line_test_user)
        try:
            async with _make_client() as client:
                lease_resp = await self._lease(client)
                evals = _constant_submit_evals(lease_resp.json()["positions"])
                first = await self._submit(client, game_id, evals)
                assert first.status_code == 200 and first.json()["blobs_written"] == 1
                snapshot = await _fetch_per_line_flaw(eval_worker_session_maker, game_id)
                second = await self._submit(client, game_id, evals)
            assert second.status_code == 200, second.text
            assert second.json()["blobs_written"] == 0
            assert await _fetch_per_line_flaw(eval_worker_session_maker, game_id) == snapshot
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


# ─── SEED-261112-s4v D-15: a mixed worker fleet can never reach a re-walk game ─────

# New user-id range for the mixed-fleet tests.
_TEST_USER_ID_252_FLEET: int = 252_350

# A repaired (long) stored pv at the flaw ply: 12 legal plies from the position after 1.e4 e5.
_REWALK_REPAIRED_PV: str = "g1f3 b8c6 f1c4 g8f6 d2d3 f8c5 e1g1 d7d6 c2c3 e8g8 b1d2 c8e6"
_STALE_WORKER_PARAM_SETS: list[dict[str, int]] = [
    {"worker_schema_version": 2},
    {},  # param omitted: the un-updated-binary default of 1
]


@pytest_asyncio.fixture(scope="session")
async def mixed_fleet_test_user(
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
) -> int:
    """Ensure the mixed-fleet test user exists in the per-run test DB. Returns user_id."""
    from app.models.user import User

    async with eval_worker_session_maker() as session:
        existing = await session.execute(select(User).where(User.id == _TEST_USER_ID_252_FLEET))
        if existing.unique().scalar_one_or_none() is None:
            session.add(
                User(
                    id=_TEST_USER_ID_252_FLEET,
                    email=f"eval-worker-test-{_TEST_USER_ID_252_FLEET}@example.com",
                    hashed_password="fakehash",
                    is_active=True,
                    is_superuser=False,
                    is_verified=True,
                )
            )
            await session.commit()
    return _TEST_USER_ID_252_FLEET


async def _seed_fed_rewalk_game(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> int:
    """A fed re-walk game: analyzed, entry-complete, missed line SQL NULL, repaired 12-ply pv.

    full_evals_completed_at and evals_completed_at are set, blobs_completed_at and
    best_moves_completed_at are NULL, so tier 4 AND tier 4b would both match it.
    """
    return await _seed_per_line_game(
        session_maker,
        user_id,
        null_lines=frozenset({"missed"}),
        pv_by_ply={**_PER_LINE_PV_BY_PLY, _PER_LINE_FLAW_PLY: _REWALK_REPAIRED_PV},
    )


async def _snapshot_rewalk_game(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> dict[str, Any]:
    """Every column a wrongly served re-walk lease could change (pv, blobs, evals, stamps)."""
    async with session_maker() as session:
        positions = (
            await session.execute(
                sa.text(
                    "SELECT ply, eval_cp, eval_mate, pv, best_move FROM game_positions"
                    " WHERE game_id = :g ORDER BY ply"
                ),
                {"g": game_id},
            )
        ).all()
        stamps = (
            (
                await session.execute(
                    sa.text(
                        "SELECT evals_completed_at, full_evals_completed_at, blobs_completed_at,"
                        " best_moves_completed_at, entry_eval_lease_expiry"
                        " FROM games WHERE id = :g"
                    ),
                    {"g": game_id},
                )
            )
            .mappings()
            .one()
        )
    return {
        "positions": [tuple(r) for r in positions],
        "flaw": await _fetch_per_line_flaw(session_maker, game_id),
        "stamps": dict(stamps),
    }


class TestMixedFleetRewalkSafety:
    """D-15: version-2 workers and scope-less atomic leases can never reach a re-walk game."""

    @pytest.mark.asyncio
    async def test_version2_workers_get_204_on_every_gated_lane(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        mixed_fleet_test_user: int,
    ) -> None:
        """v2 and param-omitted calls 204 on /atomic-lease (3 scopes), /flaw-blob-lease and
        /bestmove-lease, and never reach a claim; the fed game is byte-identical afterwards."""
        import app.routers.eval_remote as eval_remote_module
        from app.models.eval_jobs import TIER_EXPLICIT

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        monkeypatch.setattr(settings, "BEST_MOVE_BACKFILL_ENABLED", True)
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        user_id = mixed_fleet_test_user
        game_id = await _seed_fed_rewalk_game(eval_worker_session_maker, user_id)
        # If the gate leaked, each claim would hand out the fed game: a tier-1 claim would
        # lease it for a full re-evaluation, the tier-4/4b picks for a re-walk.
        atomic_claim = AsyncMock(
            return_value=ClaimedJob(
                game_id=game_id,
                user_id=user_id,
                tier=TIER_EXPLICIT,
                is_lichess_eval_game=False,
                job_id=None,
            )
        )
        blob_claim = AsyncMock(return_value=(game_id, user_id))
        bestmove_claim = AsyncMock(return_value=(game_id, user_id))
        monkeypatch.setattr(eval_remote_module, "claim_eval_job", atomic_claim)
        monkeypatch.setattr(eval_remote_module, "_lease_tier4_blob", blob_claim)
        monkeypatch.setattr(eval_remote_module, "_claim_tier4_bestmove", bestmove_claim)
        try:
            before = await _snapshot_rewalk_game(eval_worker_session_maker, game_id)
            leaks: list[tuple[str, dict[str, int], dict[str, str]]] = []
            async with _make_client() as client:
                for version_params in _STALE_WORKER_PARAM_SETS:
                    for scope_params in ({"scope": "explicit"}, {"scope": "idle"}, {}):
                        resp = await client.post(
                            _ATOMIC_LEASE_URL,
                            params={**version_params, **scope_params},
                            headers={"X-Operator-Token": _TEST_TOKEN},
                        )
                        if resp.status_code != 204:
                            leaks.append(("atomic-lease", version_params, scope_params))
                    for url in (_FLAW_BLOB_LEASE_URL, _BESTMOVE_LEASE_URL):
                        resp = await client.post(
                            url, params=version_params, headers={"X-Operator-Token": _TEST_TOKEN}
                        )
                        if resp.status_code != 204:
                            leaks.append((url, version_params, {}))
            assert not leaks, f"version-2 worker reached a lease lane: {leaks}"
            atomic_claim.assert_not_awaited()
            blob_claim.assert_not_awaited()
            bestmove_claim.assert_not_awaited()
            assert await _snapshot_rewalk_game(eval_worker_session_maker, game_id) == before
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_entry_lane_never_claims_a_fed_game(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        mixed_fleet_test_user: int,
    ) -> None:
        """The only lane a v2 worker still claims selects evals_completed_at IS NULL games only."""
        from app.services.eval_entry import _claim_entry_eval_games

        _patch_router_session(monkeypatch, eval_worker_session_maker)
        game_id = await _seed_fed_rewalk_game(eval_worker_session_maker, mixed_fleet_test_user)
        # A pending entry game proves the claim itself works, so "fed game absent" is meaningful.
        pending_id = await _insert_game(
            eval_worker_session_maker, mixed_fleet_test_user, evals_completed_at=None
        )
        try:
            before = await _snapshot_rewalk_game(eval_worker_session_maker, game_id)
            async with eval_worker_session_maker() as session:
                claimed = await _claim_entry_eval_games(session, "v2-worker", 50, 600)
                await session.rollback()  # discard the lease stamp
            assert pending_id in claimed
            assert game_id not in claimed
            assert await _snapshot_rewalk_game(eval_worker_session_maker, game_id) == before
        finally:
            await _delete_games(eval_worker_session_maker, [game_id, pending_id])

    @pytest.mark.asyncio
    async def test_atomic_lease_never_serves_tier4_or_tier4b_claims(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        mixed_fleet_test_user: int,
    ) -> None:
        """A v3 scope-omitted /atomic-lease handed a tier-4/4b claim 204s; tier 1 still leases."""
        import app.routers.eval_remote as eval_remote_module
        from app.models.eval_jobs import (
            TIER_BESTMOVE_BACKFILL,
            TIER_BLOB_BACKFILL,
            TIER_EXPLICIT,
        )

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        user_id = mixed_fleet_test_user
        fed_id = await _seed_fed_rewalk_game(eval_worker_session_maker, user_id)
        control_id = await _insert_game(eval_worker_session_maker, user_id)
        await _insert_game_positions(
            eval_worker_session_maker,
            user_id,
            control_id,
            [
                {"ply": ply, "full_hash": 52000 + ply, "eval_cp": None, "eval_mate": None}
                for ply in range(4)
            ],
        )

        def _claim(game_id: int, tier: int) -> AsyncMock:
            return AsyncMock(
                return_value=ClaimedJob(
                    game_id=game_id,
                    user_id=user_id,
                    tier=tier,
                    is_lichess_eval_game=False,
                    job_id=None,
                )
            )

        try:
            before = await _snapshot_rewalk_game(eval_worker_session_maker, fed_id)
            async with _make_client() as client:
                for tier in (TIER_BLOB_BACKFILL, TIER_BESTMOVE_BACKFILL):
                    monkeypatch.setattr(eval_remote_module, "claim_eval_job", _claim(fed_id, tier))
                    resp = await client.post(
                        _ATOMIC_LEASE_URL,
                        params=_CURRENT_WORKER_PARAMS,  # scope omitted: the bundled path
                        headers={"X-Operator-Token": _TEST_TOKEN},
                    )
                    assert resp.status_code == 204, (tier, resp.text)

                # Control: an ordinary tier-1 claim still leases the full game (200).
                monkeypatch.setattr(
                    eval_remote_module, "claim_eval_job", _claim(control_id, TIER_EXPLICIT)
                )
                resp = await client.post(
                    _ATOMIC_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
                assert resp.status_code == 200, resp.text
                assert resp.json()["game_id"] == control_id
            assert await _snapshot_rewalk_game(eval_worker_session_maker, fed_id) == before
        finally:
            await _delete_games(eval_worker_session_maker, [fed_id, control_id])

    @pytest.mark.asyncio
    async def test_v3_flaw_blob_lease_serves_only_the_null_line(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        mixed_fleet_test_user: int,
    ) -> None:
        """Positive control: a version-3 /flaw-blob-lease leases the fed game, missed tokens only,
        and leasing alone writes nothing."""
        import app.routers.eval_remote as eval_remote_module

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)
        user_id = mixed_fleet_test_user
        game_id = await _seed_fed_rewalk_game(eval_worker_session_maker, user_id)
        monkeypatch.setattr(
            eval_remote_module, "_lease_tier4_blob", AsyncMock(return_value=(game_id, user_id))
        )
        try:
            before = await _snapshot_rewalk_game(eval_worker_session_maker, game_id)
            async with _make_client() as client:
                resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN},
                )
            assert resp.status_code == 200, resp.text
            tokens = [p["token"] for p in resp.json()["positions"]]
            assert tokens
            assert all(t.startswith(f"{_PER_LINE_FLAW_PLY}:missed:") for t in tokens), tokens
            assert await _snapshot_rewalk_game(eval_worker_session_maker, game_id) == before
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


class TestFlawBlobClaimLease:
    """SEED-261119-c7l: /flaw-blob-lease leases the drawn game to the worker.

    Uses the REAL tier-4 lottery (no pick monkeypatch), so the endpoint, the lease
    and the SQL exclusion are exercised together.
    """

    @pytest.mark.asyncio
    async def test_second_worker_gets_no_work_and_duplicate_submit_is_counted(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        import logging

        from app.services import blob_claim_lease

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        monkeypatch.setattr(settings, "EXPECTED_SF_VERSION", "")
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)
        for ply, pv in [(0, None), (1, None), (2, _WALKABLE_PV_PLY2), (3, _WALKABLE_PV_PLY3)]:
            await _insert_game_position_pv(eval_worker_session_maker, user_id, game_id, ply, pv)

        def _headers(worker: str) -> dict[str, str]:
            return {"X-Operator-Token": _TEST_TOKEN, "X-Worker-Id": worker}

        try:
            async with _make_client() as client:
                lease_a = await client.post(
                    _FLAW_BLOB_LEASE_URL, params=_CURRENT_WORKER_PARAMS, headers=_headers("wa")
                )
                lease_b = await client.post(
                    _FLAW_BLOB_LEASE_URL, params=_CURRENT_WORKER_PARAMS, headers=_headers("wb")
                )
            assert lease_a.status_code == 200, lease_a.text
            assert lease_a.json()["game_id"] == game_id
            assert lease_b.status_code == 204, (
                f"second worker drew the leased game {game_id}: {lease_b.status_code} "
                f"{lease_b.text}"
            )

            submit_payload = {
                "game_id": game_id,
                "sf_version": "Stockfish 18",
                "evals": [
                    {
                        "token": pos["token"],
                        "best_cp": 70,
                        "best_mate": None,
                        "second_cp": None,
                        "second_mate": None,
                        "second_uci": None,
                    }
                    for pos in lease_a.json()["positions"]
                ],
            }
            async with _make_client() as client:
                submit_a = await client.post(
                    _FLAW_BLOB_SUBMIT_URL, json=submit_payload, headers=_headers("wa")
                )
            assert submit_a.status_code == 200 and submit_a.json()["blobs_written"] >= 1
            assert not blob_claim_lease.holds_lease(game_id, "wa"), "submit must release"
            assert blob_claim_lease.discarded_submit_count() == 0

            # A late duplicate (e.g. a pre-lease draw, or a lease lost on restart) is
            # still accepted as a no-op, but now leaves a trace.
            with caplog.at_level(logging.WARNING, logger="app.services.blob_claim_lease"):
                async with _make_client() as client:
                    submit_b = await client.post(
                        _FLAW_BLOB_SUBMIT_URL, json=submit_payload, headers=_headers("wb")
                    )
            assert submit_b.status_code == 200 and submit_b.json()["blobs_written"] == 0
            assert blob_claim_lease.discarded_submit_count() == 1
            assert any(
                "discarded submit" in r.getMessage() and "lease_held=False" in r.getMessage()
                for r in caplog.records
            ), [r.getMessage() for r in caplog.records]
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])

    @pytest.mark.asyncio
    async def test_all_sentinel_branch_holds_no_lease(
        self,
        monkeypatch: pytest.MonkeyPatch,
        eval_worker_session_maker: async_sessionmaker[AsyncSession],
        eval_worker_test_user: int,
    ) -> None:
        """The all-sentinel branch stamps the game and returns 204 without keeping a lease."""
        from app.services import blob_claim_lease

        monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
        _patch_router_session(monkeypatch, eval_worker_session_maker)

        user_id = eval_worker_test_user
        game_id = await _insert_game(
            eval_worker_session_maker,
            user_id,
            pgn=_FLAW_LEASE_PGN,
            full_evals_completed_at=datetime.now(timezone.utc),
        )
        await _insert_flaw_for_lease_test(eval_worker_session_maker, user_id, game_id, ply=2)

        try:
            async with _make_client() as client:
                resp = await client.post(
                    _FLAW_BLOB_LEASE_URL,
                    params=_CURRENT_WORKER_PARAMS,
                    headers={"X-Operator-Token": _TEST_TOKEN, "X-Worker-Id": "wa"},
                )
            assert resp.status_code == 204
            assert blob_claim_lease.active_leased_game_ids() == []
        finally:
            await _delete_games(eval_worker_session_maker, [game_id])


# ─── Phase 274: terminal line of lichess-eval games (SEED-261205-t3l) ─────────

# Black's last move 3...Nf6?? allows 4. Qxf7#; the game ends there (resignation), so the
# final board is not game-over and the refutation line starts at the final row (ply 6).
_LAST_MOVE_BLUNDER_PGN: str = "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 1-0"
_LAST_MOVE_BLUNDER_SANS: tuple[str, ...] = ("e4", "e5", "Qh5", "Nc6", "Bc4", "Nf6")
_LAST_MOVE_BLUNDER_UCIS: tuple[str, ...] = ("e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6")
# Lichess %evals (post-move, white POV) of rows 0-5; row 5 is mate in 1 for white.
_LAST_MOVE_BLUNDER_LICHESS: tuple[tuple[int | None, int | None], ...] = (
    (30, None),
    (30, None),
    (20, None),
    (30, None),
    (30, None),
    (None, 1),
)
_TERMINAL_PV: str = "h5f7"
# Fool's mate: the final board is checkmate, so there is no terminal to search.
_GAME_OVER_PGN: str = "1. f3 e5 2. g4 Qh4# 0-1"


async def _insert_last_move_blunder_game(
    session_maker: async_sessionmaker[AsyncSession], user_id: int, base_hash: int
) -> int:
    """A lichess-eval game whose last move is a blunder, with the final row (ply 6)."""
    game_id = await _insert_game(
        session_maker,
        user_id,
        pgn=_LAST_MOVE_BLUNDER_PGN,
        lichess_evals_at=datetime.now(timezone.utc),
    )
    rows: list[dict[str, Any]] = [
        {
            "ply": ply,
            "full_hash": base_hash + ply,
            "eval_cp": cp,
            "eval_mate": mate,
            "move_san": _LAST_MOVE_BLUNDER_SANS[ply],
        }
        for ply, (cp, mate) in enumerate(_LAST_MOVE_BLUNDER_LICHESS)
    ]
    rows.append({"ply": 6, "full_hash": base_hash + 6, "eval_cp": None, "eval_mate": None})
    await _insert_game_positions(session_maker, user_id, game_id, rows)
    return game_id


def _last_move_blunder_submit(game_id: int, *, with_terminal: bool) -> Any:
    """Worker evals for the real plies (no eval, as a lichess-eval worker result needs
    none; best move = played move, so no ply is a hole) and optionally the terminal."""
    evals: list[dict[str, object]] = [
        {"ply": ply, "eval_cp": None, "eval_mate": None, "best_move": uci, "pv": None}
        for ply, uci in enumerate(_LAST_MOVE_BLUNDER_UCIS)
    ]
    if with_terminal:
        evals.append(
            {"ply": 6, "eval_cp": None, "eval_mate": 1, "best_move": "h5f7", "pv": _TERMINAL_PV}
        )
    return _atomic_request(game_id, evals)


async def _flaw_lines(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> dict[int, Any]:
    from sqlalchemy.orm import undefer

    from app.models.game_flaw import GameFlaw

    async with session_maker() as session:
        flaws = (
            await session.execute(
                select(GameFlaw)
                .options(undefer(GameFlaw.allowed_pv_lines))
                .where(GameFlaw.game_id == game_id)
            )
        ).scalars()
        return {int(f.ply): f.allowed_pv_lines for f in flaws}


async def _run_tier4_on_allowed_line(game_id: int, *, flaw_ply: int) -> list[Any] | None:
    """Lease and submit the game's NULL blob lines through tier 4 with a fake engine
    (mate in 1 at every node) and return the stored allowed line of `flaw_ply`."""
    from app.schemas.eval_remote import FlawBlobSubmitEval
    from app.services.eval_apply import _build_flaw_blob_lease_positions, apply_flaw_blob_results

    lease, sentinels = await _build_flaw_blob_lease_positions(game_id)
    assert (flaw_ply, "allowed") not in sentinels, f"allowed line sentineled: {sentinels}"
    assert f"{flaw_ply}:allowed:0" in {p.token for p in lease}
    outcome = await apply_flaw_blob_results(
        game_id,
        [
            FlawBlobSubmitEval(
                token=p.token, best_cp=None, best_mate=1, second_cp=0, second_mate=None,
                second_uci=None,
            )
            for p in lease
        ],
    )  # fmt: skip
    assert outcome.status == "applied"
    return (await _flaw_lines_by_session(game_id))[flaw_ply]


async def _get_full_eval_attempts(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> int:
    from app.models.game import Game

    async with session_maker() as session:
        return int(
            await session.scalar(select(Game.full_eval_attempts).where(Game.id == game_id)) or 0
        )


async def _flaw_lines_by_session(game_id: int) -> dict[int, Any]:
    import app.services.eval_apply as eval_apply_module

    return await _flaw_lines(eval_apply_module.async_session_maker, game_id)


def test_lease_positions_include_terminal_for_lichess_eval_game() -> None:
    """AC-1: the lease of a lichess-eval game carries the terminal position."""
    from app.routers.eval_remote import _build_lease_positions

    gp_rows = [
        (ply, 1000 + ply, cp, mate) for ply, (cp, mate) in enumerate(_LAST_MOVE_BLUNDER_LICHESS)
    ]
    positions = _build_lease_positions(
        1, _LAST_MOVE_BLUNDER_PGN, gp_rows, is_lichess_eval_game=True
    )
    assert positions is not None
    terminal = [p for p in positions if p.is_terminal]
    assert [p.ply for p in terminal] == [6]
    board = chess.Board(terminal[0].fen)
    assert board.turn == chess.WHITE and not board.is_game_over()
    assert {p.ply for p in positions if not p.is_terminal} == set(range(6))


def test_lease_positions_no_terminal_when_game_over() -> None:
    """AC-2: a final board that is checkmate gets no terminal target."""
    from app.routers.eval_remote import _build_lease_positions

    gp_rows: list[tuple[int, int, int | None, int | None]] = [
        (ply, 2000 + ply, 0, None) for ply in range(4)
    ]
    positions = _build_lease_positions(1, _GAME_OVER_PGN, gp_rows, is_lichess_eval_game=True)
    assert positions is not None
    assert [p.ply for p in positions] == [0, 1, 2, 3]
    assert not any(p.is_terminal for p in positions)


@pytest.mark.asyncio
async def test_submit_lichess_game_writes_final_row_pv_for_last_move_flaw(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """AC-3 (Phase 274): the terminal's pv lands on the final row as the refutation line of
    the last-move flaw. The final row keeps a NULL eval and best move, every lichess eval
    stays, and the flaw's allowed line is left NULL for tier 4 (never `[]`)."""
    import app.services.eval_apply as eval_apply_module
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
    _patch_router_session(monkeypatch, eval_worker_session_maker)
    from app.routers.eval_remote import _build_lease_positions

    game_id = await _insert_last_move_blunder_game(
        eval_worker_session_maker, eval_worker_test_user, 78000
    )
    gp_rows = [
        (ply, 78000 + ply, cp, mate) for ply, (cp, mate) in enumerate(_LAST_MOVE_BLUNDER_LICHESS)
    ]
    # Round trip: the worker answers exactly the positions the lease hands it.
    positions = _build_lease_positions(
        game_id, _LAST_MOVE_BLUNDER_PGN, gp_rows, is_lichess_eval_game=True
    )
    assert positions is not None
    leased_terminal = any(p.is_terminal for p in positions)
    try:
        resp = await _apply_atomic_submit(
            game_id,
            _last_move_blunder_submit(game_id, with_terminal=leased_terminal),
            worker_id="test-worker",
            last_ip=None,
        )
        assert resp.failed_ply_count == 0
        assert resp.stamp_complete is True

        final_row = await _get_game_position(eval_worker_session_maker, game_id, 6)
        assert final_row is not None
        assert final_row["pv"] == _TERMINAL_PV
        assert final_row["eval_cp"] is None and final_row["eval_mate"] is None
        assert final_row["best_move"] is None
        for ply, (cp, mate) in enumerate(_LAST_MOVE_BLUNDER_LICHESS):
            row = await _get_game_position(eval_worker_session_maker, game_id, ply)
            assert row is not None
            assert (row["eval_cp"], row["eval_mate"]) == (cp, mate), f"ply {ply}"

        lines = await _flaw_lines(eval_worker_session_maker, game_id)
        assert 5 in lines, f"the last move must be classified as a flaw, got {lines}"
        assert lines[5] is None, "the allowed line waits for tier 4, it is not `[]`"

        # Tier 4 walks the line from the final row (Phase 274 review finding 1: its board
        # map lacked the final position, so this line became `[]` despite the pv).
        allowed = await _run_tier4_on_allowed_line(game_id, flaw_ply=5)
        assert allowed, "tier 4 must build the allowed line from the final-row pv"
        assert allowed[0]["bm"] == 1
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])


@pytest.mark.asyncio
async def test_submit_fills_only_the_rows_lichess_left_without_an_eval(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """DATA-GAPS #31: lichess stopped after ply 3. Rows 4 and 5 get our POST-MOVE eval (the
    eval of position 5 and of the terminal), rows 0-3 keep lichess's, and the game is
    classified: before the fix it had 4 of 6 rows covered and no flaw rows at all.

    Round 1 fails on position 5: row 4 stays empty and the game is held back. Round 2
    fills it and does not touch row 5, which round 1 filled."""
    import app.services.eval_apply as eval_apply_module
    from app.models.game import Game
    from app.models.game_position import GamePosition
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
    _patch_router_session(monkeypatch, eval_worker_session_maker)
    game_id = await _insert_last_move_blunder_game(
        eval_worker_session_maker, eval_worker_test_user, 78500
    )
    async with eval_worker_session_maker() as session:
        await session.execute(
            sa.update(GamePosition)
            .where(GamePosition.game_id == game_id, GamePosition.ply >= 4)
            .values(eval_cp=None, eval_mate=None)
        )
        await session.commit()

    def _submit(*, position_5_ok: bool, terminal_mate: int) -> Any:
        # The eval of position p is 100 + p, far from lichess's, so a wrong shift or an
        # overwritten lichess row shows.
        evals: list[dict[str, object]] = [
            {"ply": p, "eval_cp": 100 + p, "eval_mate": None, "best_move": uci, "pv": uci}
            for p, uci in enumerate(_LAST_MOVE_BLUNDER_UCIS)
        ]
        if not position_5_ok:
            evals[5] = {"ply": 5, "eval_cp": None, "eval_mate": None, "best_move": None, "pv": None}
        evals.append(
            {
                "ply": 6,
                "eval_cp": None,
                "eval_mate": terminal_mate,
                "best_move": "h5f7",
                "pv": _TERMINAL_PV,
            }
        )
        return _atomic_request(game_id, evals)

    async def _stored() -> list[tuple[int | None, int | None]]:
        rows = [
            await _get_game_position(eval_worker_session_maker, game_id, ply) for ply in range(7)
        ]
        return [(r["eval_cp"], r["eval_mate"]) for r in rows if r is not None]

    lichess_part = list(_LAST_MOVE_BLUNDER_LICHESS[:4])
    try:
        first = await _apply_atomic_submit(
            game_id,
            _submit(position_5_ok=False, terminal_mate=1),
            worker_id="test-worker",
            last_ip=None,
        )
        assert (first.failed_ply_count, first.stamp_complete) == (1, False)
        assert await _stored() == [*lichess_part, (None, None), (None, 1), (None, None)]

        # Games analysed before the fix have best moves next to empty rows. A failed search
        # at position 5 is then no best-move hole, but row 4 still lacks its eval: the game
        # must not be stamped complete (review finding, 2026-12-15).
        async with eval_worker_session_maker() as session:
            await session.execute(
                sa.update(GamePosition)
                .where(GamePosition.game_id == game_id, GamePosition.ply == 5)
                .values(best_move="g8f6")
            )
            await session.commit()
        repeat = await _apply_atomic_submit(
            game_id,
            _submit(position_5_ok=False, terminal_mate=1),
            worker_id="test-worker",
            last_ip=None,
        )
        assert (repeat.failed_ply_count, repeat.stamp_complete) == (1, False)

        second = await _apply_atomic_submit(
            game_id,
            _submit(position_5_ok=True, terminal_mate=3),
            worker_id="test-worker",
            last_ip=None,
        )
        assert (second.failed_ply_count, second.stamp_complete) == (0, True)
        assert await _stored() == [*lichess_part, (105, None), (None, 1), (None, None)]

        assert 5 in await _flaw_lines(eval_worker_session_maker, game_id)
        async with eval_worker_session_maker() as session:
            black_blunders = await session.scalar(
                select(Game.black_blunders).where(Game.id == game_id)
            )
        assert black_blunders == 1, "the count columns come from the classified rows"
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])


@pytest.mark.asyncio
async def test_submit_lichess_game_without_terminal_result_is_a_hole(
    monkeypatch: pytest.MonkeyPatch,
    eval_worker_session_maker: async_sessionmaker[AsyncSession],
    eval_worker_test_user: int,
) -> None:
    """AC-4 (Phase 274, D-2): a lichess-eval submit whose terminal came back without a pv
    counts one hole and leaves the game pending. The first round is charge-free (its best
    moves are first-time progress); a second round failing only on the terminal is charged
    an attempt, which keeps the retries bounded. The retry with the terminal completes the
    game and writes the final-row pv."""
    import app.services.eval_apply as eval_apply_module
    from app.routers.eval_remote import _apply_atomic_submit

    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(eval_apply_module, "score_move", lambda fen, elo, uci: 0.1)
    _patch_router_session(monkeypatch, eval_worker_session_maker)
    game_id = await _insert_last_move_blunder_game(
        eval_worker_session_maker, eval_worker_test_user, 79000
    )
    try:
        first = await _apply_atomic_submit(
            game_id,
            _last_move_blunder_submit(game_id, with_terminal=False),
            worker_id="test-worker",
            last_ip=None,
        )
        assert first.failed_ply_count == 1
        assert first.stamp_complete is False
        assert await _get_game_full_evals_completed_at(eval_worker_session_maker, game_id) is None
        final_row = await _get_game_position(eval_worker_session_maker, game_id, 6)
        assert final_row is not None and final_row["pv"] is None
        assert await _get_full_eval_attempts(eval_worker_session_maker, game_id) == 0

        again = await _apply_atomic_submit(
            game_id,
            _last_move_blunder_submit(game_id, with_terminal=False),
            worker_id="test-worker",
            last_ip=None,
        )
        assert (again.failed_ply_count, again.stamp_complete) == (1, False)
        assert await _get_full_eval_attempts(eval_worker_session_maker, game_id) == 1, (
            "a round whose only failure is the terminal is charged an attempt"
        )

        second = await _apply_atomic_submit(
            game_id,
            _last_move_blunder_submit(game_id, with_terminal=True),
            worker_id="test-worker",
            last_ip=None,
        )
        assert second.failed_ply_count == 0
        assert second.stamp_complete is True
        final_row = await _get_game_position(eval_worker_session_maker, game_id, 6)
        assert final_row is not None and final_row["pv"] == _TERMINAL_PV
    finally:
        await _delete_games(eval_worker_session_maker, [game_id])
