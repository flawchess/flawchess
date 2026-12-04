"""Phase 271 (SEED-261202-k8r): submit-side tests for the lease skip fix.

The lease-side tests (AC-1, AC-2) and the entry-eval hole test (AC-3) sit next to the
tests they replaced in tests/test_eval_worker_endpoints.py. This file holds the rest:

- AC-4: a flaw's node 0 fails in a later round. The game stays pending and no `[]` is
  written for that line.
- AC-5: `[]` is still written for a line that truly cannot be walked.
- AC-6: a permanently failing position reaches Path C within the cap, the report carries
  the leftover counts, and tier 4 turns the NULL line into `[]`.
- Termination (named review claim 3): the two cases that would make every round
  charge-free if progress were counted from the stored state alone.
- The three heartbeat counters.
- Duplicate submits: tier-3 picks are not exclusive, and a second worker's submit for a
  game that is already complete is discarded (prod 2026-12-04, canary b).

All games use the six-ply fixture game. `_BLUNDER_SUBMIT_EVALS_142` makes ply 2 a flaw,
so its missed line starts at position 2 and its allowed line at position 3.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Literal, cast

import pytest
import pytest_asyncio
import sqlalchemy as sa
from sqlalchemy import delete, event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models.eval_jobs import TIER_EXPLICIT, EvalJob
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.user import User
from app.models.worker_heartbeat import WorkerHeartbeat
from app.routers import eval_remote
from app.routers.eval_remote import _apply_atomic_submit
from app.schemas.eval_remote import AtomicSubmitResponse
from app.services import eval_apply
from app.services.eval_queue_service import derived_pick_is_done
from app.services.eval_apply import (
    MAX_EVAL_ATTEMPTS,
    _build_flaw_blob_lease_positions,
    _collect_full_ply_targets,
    _derive_atomic_sentinel_lines,
)
from tests.test_eval_worker_endpoints import (
    _BLUNDER_SUBMIT_EVALS_142,
    _SIX_PLY_PGN_142,
    _TEST_TOKEN,
    _atomic_request,
    _delete_games,
    _delete_opening_cache,
    _get_game_full_evals_completed_at,
    _get_game_position,
    _insert_game,
    _insert_game_positions,
    _insert_opening_cache_with_pv,
    _patch_router_session,
)

_TEST_USER_ID: int = 99271
_SIX_PLY_COUNT: int = 6
_FLAW_PLY: int = 2
_MISSED_NODE0_PLY: int = _FLAW_PLY
_ALLOWED_NODE0_PLY: int = _FLAW_PLY + 1
_TERMINAL_PLY: int = _SIX_PLY_COUNT
# A ply that is neither node 0 of the flaw's lines nor the terminal donor.
_UNRELATED_PLY: int = 5
# Upper bound from apply_completion_decision's termination proof.
_MAX_SUBMITS: int = _SIX_PLY_COUNT + MAX_EVAL_ATTEMPTS

EvalDicts = list[dict[str, object]]


@pytest_asyncio.fixture(scope="session")
async def session_maker(test_engine: Any) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest_asyncio.fixture(scope="session")
async def user_id(session_maker: async_sessionmaker[AsyncSession]) -> int:
    async with session_maker() as session:
        existing = await session.execute(select(User).where(User.id == _TEST_USER_ID))
        if existing.unique().scalar_one_or_none() is None:
            session.add(
                User(
                    id=_TEST_USER_ID,
                    email=f"lease-skip-fix-{_TEST_USER_ID}@example.com",
                    hashed_password="fakehash",
                    is_active=True,
                    is_superuser=False,
                    is_verified=True,
                )
            )
            await session.commit()
    return _TEST_USER_ID


@pytest.fixture(autouse=True)
def _router_on_test_db(
    monkeypatch: pytest.MonkeyPatch, session_maker: async_sessionmaker[AsyncSession]
) -> None:
    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    _patch_router_session(monkeypatch, session_maker)


# ─── Helpers ──────────────────────────────────────────────────────────────────


def _evals(
    *, failed: tuple[int, ...] = (), overrides: dict[int, dict[str, object]] | None = None
) -> EvalDicts:
    """The blunder fixture with some positions failed (all-None, as the worker submits a
    position whose search timed out) and some fields overridden."""
    evals: EvalDicts = [dict(e) for e in _BLUNDER_SUBMIT_EVALS_142]
    for e in evals:
        if e["ply"] in failed:
            e.update({"eval_cp": None, "eval_mate": None, "best_move": None, "pv": None})
        e.update((overrides or {}).get(int(str(e["ply"])), {}))
    return evals


async def _new_game(
    session_maker: async_sessionmaker[AsyncSession], user_id: int, base_hash: int
) -> int:
    game_id = await _insert_game(session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        session_maker,
        user_id,
        game_id,
        [
            {"ply": p, "full_hash": base_hash + p, "eval_cp": None, "eval_mate": None}
            for p in range(_SIX_PLY_COUNT)
        ],
    )
    return game_id


async def _submit(game_id: int, evals: EvalDicts, worker_id: str = "w-271") -> AtomicSubmitResponse:
    return await _apply_atomic_submit(
        game_id, _atomic_request(game_id, evals), worker_id=worker_id, last_ip=None
    )


async def _flaw_lines(
    session_maker: async_sessionmaker[AsyncSession], game_id: int, ply: int
) -> tuple[Any, Any] | None:
    """(allowed_pv_lines, missed_pv_lines) of one flaw; None when there is no flaw row.
    A SQL NULL column reads as None, a `[]` sentinel as an empty list."""
    async with session_maker() as session:
        row = (
            await session.execute(
                select(GameFlaw.allowed_pv_lines, GameFlaw.missed_pv_lines).where(
                    GameFlaw.game_id == game_id, GameFlaw.ply == ply
                )
            )
        ).one_or_none()
    return None if row is None else (row[0], row[1])


async def _attempts(session_maker: async_sessionmaker[AsyncSession], game_id: int) -> int:
    async with session_maker() as session:
        return int(
            await session.scalar(select(Game.full_eval_attempts).where(Game.id == game_id)) or 0
        )


async def _cleanup(
    session_maker: async_sessionmaker[AsyncSession], game_id: int, base_hash: int
) -> None:
    await _delete_games(session_maker, [game_id])
    await _delete_opening_cache(session_maker, [base_hash + p for p in range(_SIX_PLY_COUNT)])


async def _submit_until_stamped(
    session_maker: async_sessionmaker[AsyncSession], game_id: int, evals: EvalDicts
) -> int:
    """Submit the same round again and again; return the number of submits it took to
    stamp the game. Fails the test when the termination bound is exceeded."""
    for n_submits in range(1, _MAX_SUBMITS + 2):
        resp = await _submit(game_id, evals)
        if resp.stamp_complete:
            return n_submits
    pytest.fail(f"game not stamped after {_MAX_SUBMITS + 1} submits: the retry loop does not end")


# ─── AC-4: a flaw's node 0 fails in a later round ─────────────────────────────

# Round-1 evals in which position 2 already looks lost, so ply 2 is NOT a flaw yet. With
# the real eval of position 2 in a later round the flaw appears there for the first time.
_NO_FLAW_YET: dict[int, dict[str, object]] = {_MISSED_NODE0_PLY: {"eval_cp": -500}}


@pytest.mark.asyncio
async def test_node0_failing_in_later_round_keeps_game_pending_without_sentinel(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """AC-4. Round 1 resolves every position but finds no flaw at ply 2, so no pv is
    stored there. In round 2 the flaw appears, but the search of position 3 (node 0 of
    its allowed line) fails. Its eval is kept from round 1, so there is no eval hole.
    Before the fix the game stamped complete on Path A and the line became a permanent
    `[]`. Now it stays pending with the line NULL, and round 3 completes it."""
    base = 271_100
    worker_id = "w-271-ac4"
    game_id = await _new_game(session_maker, user_id, base)
    try:
        round1 = await _submit(
            game_id, _evals(failed=(_TERMINAL_PLY,), overrides=_NO_FLAW_YET), worker_id
        )
        assert round1.failed_ply_count == 1 and round1.stamp_complete is False
        assert await _attempts(session_maker, game_id) == 0, "a round with progress is free"
        assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) is None, "no flaw yet"

        round2 = await _submit(game_id, _evals(failed=(_ALLOWED_NODE0_PLY,)), worker_id)
        assert round2.failed_ply_count == 0, "position 3 was searched in round 1: no eval hole"
        assert round2.stamp_complete is False, "a searchable node 0 without a pv blocks the stamp"
        assert await _get_game_full_evals_completed_at(session_maker, game_id) is None
        lines = await _flaw_lines(session_maker, game_id, _FLAW_PLY)
        assert lines is not None, "the flaw at ply 2 must exist"
        assert lines == (None, None), f"lines must stay NULL, not `[]`: {lines}"
        assert await _attempts(session_maker, game_id) == 0, (
            "round 2 resolved the terminal donor for the first time, so it is free"
        )

        round3 = await _submit(game_id, _evals(), worker_id)
        assert round3.failed_ply_count == 0 and round3.stamp_complete is True
        assert await _get_game_full_evals_completed_at(session_maker, game_id) is not None
        allowed_row = await _get_game_position(session_maker, game_id, _ALLOWED_NODE0_PLY)
        assert allowed_row is not None and allowed_row["pv"] is not None, (
            "the node-0 pv of the allowed line must be stored for tier 4"
        )

        # Counters: 3 submits, rounds 2 and 3 are resubmits, each resends the six
        # positions whose rows got a best move in round 1 (rows 0-5).
        async with session_maker() as session:
            heartbeat = await session.get(WorkerHeartbeat, worker_id)
        assert heartbeat is not None
        assert (heartbeat.atomic_submits, heartbeat.atomic_resubmits) == (3, 2)
        assert heartbeat.plies_resent == 12
    finally:
        await _cleanup(session_maker, game_id, base)
        async with session_maker() as session:
            await session.execute(
                delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id)
            )
            await session.commit()


@pytest.mark.asyncio
async def test_node0_failing_with_a_stored_pv_does_not_hold_the_game(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """Review finding 2.3. When the flaw already existed in round 1, its node-0 pvs are
    stored. A later round in which such a position fails loses nothing: the game stamps,
    the lines are left to tier 4, and tier 4 can walk both from the stored pvs. Holding
    the game back here would only burn rounds up to the attempt cap."""
    base = 271_150
    game_id = await _new_game(session_maker, user_id, base)
    try:
        round1 = await _submit(game_id, _evals(failed=(_TERMINAL_PLY,)))
        assert round1.stamp_complete is False
        round2 = await _submit(game_id, _evals(failed=(_ALLOWED_NODE0_PLY,)))
        assert round2.failed_ply_count == 0 and round2.stamp_complete is True
        assert await _attempts(session_maker, game_id) == 0
        assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) == (None, None)
        positions, tier4_sentinels = await _build_flaw_blob_lease_positions(game_id)
        assert tier4_sentinels == set(), "both lines are walkable from the stored pvs"
        assert {p.token.rsplit(":", 1)[0] for p in positions} == {"2:missed", "2:allowed"}
    finally:
        await _cleanup(session_maker, game_id, base)


# ─── AC-5: `[]` for a line that cannot be walked ──────────────────────────────


@pytest.mark.asyncio
async def test_unwalkable_line_gets_its_sentinel_and_the_sibling_line_survives(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """AC-5 and plan finding F-9. The pv of position 3 is present but has no legal first
    move, so the allowed line can never be walked. The game stamps (a retry would not
    help). The sibling missed line is walkable but the worker sent no blob for it: the
    submit must not write `[]` there. The flaw is left to tier 4, which marks only the
    allowed line for the `[]` sentinel and leases the missed line."""
    base = 271_200
    game_id = await _new_game(session_maker, user_id, base)
    try:
        resp = await _submit(game_id, _evals(overrides={_ALLOWED_NODE0_PLY: {"pv": "e2e5"}}))
        assert resp.failed_ply_count == 0 and resp.stamp_complete is True
        assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) == (None, None)
        positions, tier4_sentinels = await _build_flaw_blob_lease_positions(game_id)
        assert tier4_sentinels == {(_FLAW_PLY, "allowed")}
        assert {p.token.rsplit(":", 1)[0] for p in positions} == {"2:missed"}
    finally:
        await _cleanup(session_maker, game_id, base)


@pytest.mark.asyncio
async def test_flaw_with_two_unwalkable_lines_gets_both_sentinels_at_submit(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """AC-5. When neither line can be walked there is nothing for tier 4 to do, and the
    submit writes both `[]` sentinels itself."""
    base = 271_250
    game_id = await _new_game(session_maker, user_id, base)
    try:
        resp = await _submit(
            game_id,
            _evals(
                overrides={_MISSED_NODE0_PLY: {"pv": "e2e5"}, _ALLOWED_NODE0_PLY: {"pv": "e2e5"}}
            ),
        )
        assert resp.failed_ply_count == 0 and resp.stamp_complete is True
        assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) == ([], [])
    finally:
        await _cleanup(session_maker, game_id, base)


@pytest.mark.asyncio
async def test_sentinel_derivation_rules(
    monkeypatch: pytest.MonkeyPatch,
    session_maker: async_sessionmaker[AsyncSession],
) -> None:
    """AC-5 and review claim 4, on `_derive_atomic_sentinel_lines` itself.

    - no start board (the flaw is the last move of a game that ended on the board):
      `[]`, with or without the pv-hole rule;
    - searchable node 0 without a pv: a pv hole under the rule, `[]` without it (the
      unchanged behaviour of lichess-eval and homogenized games)."""
    fools_mate = "1. f3 e5 2. g4 Qh4# *"
    last_ply = 3
    targets = _collect_full_ply_targets(
        game_id=1,
        pgn_text=fools_mate,
        game_positions_rows=[(p, 500 + p, None, None) for p in range(last_ply + 1)],
        include_terminal=True,
    )
    assert not any(t.is_terminal for t in targets), "a game-over final board has no donor"

    async def _fake_classify(*_args: object, **_kwargs: object) -> list[dict[str, int]]:
        return [{"ply": 1}, {"ply": last_ply}]

    monkeypatch.setattr(eval_apply, "_classify_with_overlay", _fake_classify)
    # Position 1 has a walkable pv, positions 2 and 3 have none.
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]] = {
        1: (10, None, "e7e5", "e7e5 g2g4"),
        2: (10, None, "g2g4", None),
        3: (None, -1, "d8h4", None),
    }

    with_rule = await _derive_atomic_sentinel_lines(
        1, targets, engine_result_map, is_plain_engine_game=True
    )
    assert with_rule.pv_hole_lines == {(1, "allowed"), (last_ply, "missed")}
    assert with_rule.sentinel_lines == {(last_ply, "allowed")}, "no start board: `[]`"

    without_rule = await _derive_atomic_sentinel_lines(1, targets, engine_result_map)
    assert without_rule.pv_hole_lines == set() and without_rule.stored_pv_lines == set()
    assert without_rule.sentinel_lines == {
        (1, "allowed"),
        (last_ply, "missed"),
        (last_ply, "allowed"),
    }


@pytest.mark.asyncio
async def test_sentinel_derivation_writes_nothing_to_game_positions(
    session_maker: async_sessionmaker[AsyncSession], user_id: int, test_engine: Any
) -> None:
    """FLAWCHESS-DT (prod, 2026-12-03): the derivation reads the game, it must not write.

    The classify preamble overlays this submit's evals onto the loaded GamePosition rows.
    While those rows were still attached to the read session, the stored-pv query that
    Phase 271 added behind it autoflushed the overlay as one UPDATE per position. The
    read session never commits, so nothing was kept, but the row locks were real: they
    deadlocked against a concurrent write to the same game and the submit answered 500.
    """
    base_hash = 271_900
    game_id = await _new_game(session_maker, user_id, base_hash)
    targets = _collect_full_ply_targets(
        game_id=game_id,
        pgn_text=_SIX_PLY_PGN_142,
        game_positions_rows=[(p, base_hash + p, None, None) for p in range(_SIX_PLY_COUNT)],
        include_terminal=True,
    )
    engine_result_map: dict[int, tuple[int | None, int | None, str | None, str | None]] = {
        int(str(e["ply"])): (
            cast("int | None", e["eval_cp"]),
            cast("int | None", e["eval_mate"]),
            cast("str | None", e["best_move"]),
            cast("str | None", e["pv"]),
        )
        for e in _BLUNDER_SUBMIT_EVALS_142
    }
    writes: list[str] = []

    def _record_writes(
        _conn: object, _cursor: object, statement: str, *_rest: object, **_kw: object
    ) -> None:
        if statement.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE")):
            writes.append(statement)

    event.listen(test_engine.sync_engine, "before_cursor_execute", _record_writes)
    try:
        derivation = await _derive_atomic_sentinel_lines(
            game_id, targets, engine_result_map, is_plain_engine_game=True
        )
    finally:
        event.remove(test_engine.sync_engine, "before_cursor_execute", _record_writes)
        await _cleanup(session_maker, game_id, base_hash)

    assert writes == [], "the read session flushed the eval overlay to the database"
    # The flaw at ply 2 was classified (both node-0 pvs are in the submit, so no line is a
    # hole or a sentinel): the overlay still reaches classify_game_flaws.
    assert derivation.pv_hole_lines == set() and derivation.sentinel_lines == set()


# ─── AC-6: Path C ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_permanently_failing_position_reaches_path_c_within_cap(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """AC-6. One position fails in every round. The first round resolves the others
    (charge-free), every later round is charged, and the game stamps at the cap."""
    base = 271_300
    game_id = await _new_game(session_maker, user_id, base)
    try:
        n_submits = await _submit_until_stamped(
            session_maker, game_id, _evals(failed=(_UNRELATED_PLY,))
        )
        assert n_submits == 1 + MAX_EVAL_ATTEMPTS
        hole_row = await _get_game_position(session_maker, game_id, _UNRELATED_PLY - 1)
        assert hole_row is not None and hole_row["eval_cp"] is None, "the hole stays NULL"
    finally:
        await _cleanup(session_maker, game_id, base)


@pytest.mark.asyncio
async def test_path_c_reports_leftovers_and_tier4_writes_the_sentinel(
    caplog: pytest.LogCaptureFixture,
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
) -> None:
    """AC-6 and plan finding F-6. Round 1 has no flaw at ply 2 (position 2 looks lost
    already) and resolves position 3. From round 2 on position 2 has its real eval, so
    the flaw appears, while position 3 fails in every round: a pv hole that no round
    heals. Row 4 holds an import-time entry eval and position 5 fails too: a hole on a
    row with a stale eval.

    The game reaches Path C, the report line counts both leftovers, the allowed line is
    stamped NULL, and the tier-4 lease builder then finds no node-0 pv and marks it for
    the `[]` sentinel."""
    base = 271_400
    entry_ply = _UNRELATED_PLY - 1
    game_id = await _insert_game(session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        session_maker,
        user_id,
        game_id,
        [
            {"ply": p, "full_hash": base + p, "eval_cp": 45 if p == entry_ply else None}
            for p in range(_SIX_PLY_COUNT)
        ],
    )
    try:
        round1 = await _submit(
            game_id,
            _evals(failed=(_UNRELATED_PLY,), overrides=_NO_FLAW_YET),
        )
        assert round1.stamp_complete is False
        assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) is None, "no flaw yet"

        later_round = _evals(failed=(_ALLOWED_NODE0_PLY, _UNRELATED_PLY))
        with caplog.at_level(logging.WARNING, logger="app.routers.eval_remote"):
            n_submits = await _submit_until_stamped(session_maker, game_id, later_round)
        assert n_submits == MAX_EVAL_ATTEMPTS, "every later round is charged"

        report = [r.getMessage() for r in caplog.records if "MAX_EVAL_ATTEMPTS" in r.getMessage()]
        assert len(report) == 1, report
        assert "hole_count=1 pv_hole_count=1 stale_eval_hole_count=1" in report[0], report[0]

        lines = await _flaw_lines(session_maker, game_id, _FLAW_PLY)
        assert lines == (None, None), f"Path C stamps the lines NULL, not `[]`: {lines}"
        entry_row = await _get_game_position(session_maker, game_id, entry_ply)
        assert entry_row is not None and entry_row["eval_cp"] == 45, "stale entry eval survives"

        _positions, tier4_sentinels = await _build_flaw_blob_lease_positions(game_id)
        assert (_FLAW_PLY, "allowed") in tier4_sentinels, "tier 4 must sentinel the pv-less line"
        assert (_FLAW_PLY, "missed") not in tier4_sentinels, "the missed line is walkable"
    finally:
        await _cleanup(session_maker, game_id, base)


# ─── Termination (review claim 3) ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_cached_opening_without_best_move_cannot_make_rounds_free_forever(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """Plan finding F-1. Position 2 is filled from a cache row that has NO best move, so
    row 2 never gets one. If progress were "rows unresolved before minus holes now", this
    row would be a prior hole in every round and never a hole of the round: with one
    permanently failing position the game would be charge-free forever. It must reach
    Path C like any other game."""
    base = 271_500
    game_id = await _new_game(session_maker, user_id, base)
    await _insert_opening_cache_with_pv(
        session_maker, [(base + _MISSED_NODE0_PLY, 30, None, None, "g1f3 b8c6 f1c4")]
    )
    try:
        # The cached position is not leased, so the worker does not submit it.
        evals = [e for e in _evals(failed=(_UNRELATED_PLY,)) if e["ply"] != _MISSED_NODE0_PLY]
        n_submits = await _submit_until_stamped(session_maker, game_id, evals)
        assert n_submits == 1 + MAX_EVAL_ATTEMPTS
        cached_row = await _get_game_position(session_maker, game_id, _MISSED_NODE0_PLY)
        assert cached_row is not None and cached_row["best_move"] is None
    finally:
        await _cleanup(session_maker, game_id, base)


@pytest.mark.asyncio
async def test_eval_without_best_move_is_written_but_stays_a_hole(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """Proposal P-7. A worker result with an eval and no best move: the eval is written,
    the position still counts as a hole in every round (it leaves no best move behind),
    and the game reaches Path C within the cap instead of looping charge-free."""
    base = 271_600
    game_id = await _new_game(session_maker, user_id, base)
    try:
        evals = _evals(overrides={_UNRELATED_PLY: {"best_move": None, "pv": None}})
        first = await _submit(game_id, evals)
        assert first.failed_ply_count == 1 and first.stamp_complete is False
        written = await _get_game_position(session_maker, game_id, _UNRELATED_PLY - 1)
        assert written is not None
        assert written["eval_cp"] == _BLUNDER_SUBMIT_EVALS_142[_UNRELATED_PLY]["eval_cp"]

        n_more = await _submit_until_stamped(session_maker, game_id, evals)
        assert 1 + n_more == 1 + MAX_EVAL_ATTEMPTS
        async with session_maker() as session:
            bm = await session.scalar(
                sa.text("SELECT best_move FROM game_positions WHERE game_id = :g AND ply = :p"),
                {"g": game_id, "p": _UNRELATED_PLY},
            )
        assert bm is None
    finally:
        await _cleanup(session_maker, game_id, base)


# ─── Review findings 1.1, 1.2, 2.1 ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_failed_start_position_is_a_hole(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """Review finding 1.1. Row k answers for position k + 1, so no row answers for
    position 0. An uncached start position whose search failed used to stamp on Path A
    with row 0's best move NULL for good."""
    base = 271_700
    game_id = await _new_game(session_maker, user_id, base)
    try:
        first = await _submit(game_id, _evals(failed=(0,)))
        assert first.failed_ply_count == 1 and first.stamp_complete is False
        second = await _submit(game_id, _evals())
        assert second.failed_ply_count == 0 and second.stamp_complete is True
        row0 = await _get_game_position(session_maker, game_id, 0)
        assert row0 is not None and row0["best_move"] is not None
    finally:
        await _cleanup(session_maker, game_id, base)


@pytest.mark.asyncio
async def test_best_move_without_eval_does_not_mark_a_position_as_searched(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """Review finding 1.2. A result with a best move and no eval is not a search result.
    Taken as sent, round 1 stored the best move, and round 2 then read "stored eval plus
    stored best move" as searched and stamped with the stale entry eval in the row
    before. It is treated as a failed search: a hole in every round, no best move stored."""
    base = 271_800
    entry_ply = _UNRELATED_PLY - 1
    game_id = await _insert_game(session_maker, user_id, pgn=_SIX_PLY_PGN_142)
    await _insert_game_positions(
        session_maker,
        user_id,
        game_id,
        [
            {"ply": p, "full_hash": base + p, "eval_cp": 45 if p == entry_ply else None}
            for p in range(_SIX_PLY_COUNT)
        ],
    )
    try:
        evals = _evals(overrides={_UNRELATED_PLY: {"eval_cp": None, "eval_mate": None}})
        for _round in range(2):
            resp = await _submit(game_id, evals)
            assert resp.failed_ply_count == 1 and resp.stamp_complete is False
        row = await _get_game_position(session_maker, game_id, _UNRELATED_PLY)
        assert row is not None and row["best_move"] is None
    finally:
        await _cleanup(session_maker, game_id, base)


@pytest.mark.asyncio
@pytest.mark.parametrize("cached_pv", [None, "b8c6 f1c4"])
async def test_failed_cached_opening_with_unusable_pv_holds_the_game(
    cached_pv: str | None,
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
) -> None:
    """Review finding 2.1. Position 3 is a confirmed cache row whose pv is unusable (NULL
    or shorter than the minimum), so it is leased. The worker fails it. The write fills
    its eval from the cache, which creates the flaw at ply 2; the line pre-classification
    used to look at the worker's result alone, saw no eval, found no flaw and reported no
    pv hole. The game stamped with the allowed line NULL and no node-0 pv, and tier 4
    then wrote the permanent `[]`. Both now classify on the same evals."""
    base = 271_900 + (0 if cached_pv is None else 10)
    game_id = await _new_game(session_maker, user_id, base)
    await _insert_opening_cache_with_pv(
        session_maker, [(base + _ALLOWED_NODE0_PLY, -500, None, "b8c6", cached_pv)]
    )
    try:
        resp = await _submit(game_id, _evals(failed=(_ALLOWED_NODE0_PLY,)))
        assert resp.failed_ply_count == 0, "the cache fills the eval"
        assert resp.stamp_complete is False, "the allowed line has no pv yet"
        assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) == (None, None)

        done = await _submit(game_id, _evals())
        assert done.stamp_complete is True
        row = await _get_game_position(session_maker, game_id, _ALLOWED_NODE0_PLY)
        assert row is not None and row["pv"] is not None
    finally:
        await _cleanup(session_maker, game_id, base)


# ─── Duplicate submits for a tier-3 game that is already complete ─────────────


async def _heartbeat(
    session_maker: async_sessionmaker[AsyncSession], worker_id: str
) -> WorkerHeartbeat | None:
    async with session_maker() as session:
        return await session.get(WorkerHeartbeat, worker_id)


async def _delete_heartbeats(
    session_maker: async_sessionmaker[AsyncSession], worker_ids: list[str]
) -> None:
    async with session_maker() as session:
        await session.execute(
            delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id.in_(worker_ids))
        )
        await session.commit()


async def _assert_first_submit_untouched(
    session_maker: async_sessionmaker[AsyncSession], game_id: int, stamped_at: Any
) -> None:
    """The state a complete `_NO_FLAW_YET` submit leaves, after a discarded duplicate."""
    assert await _get_game_full_evals_completed_at(session_maker, game_id) == stamped_at, (
        "the completion time must stay that of the first submit"
    )
    assert await _attempts(session_maker, game_id) == 0, "a duplicate must not be charged"
    assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) is None, (
        "the duplicate's evals must not create a flaw on the completed game"
    )
    # Row k holds the eval of position k + 1: the first submit's eval of position 2.
    row = await _get_game_position(session_maker, game_id, _MISSED_NODE0_PLY - 1)
    assert row is not None and row["eval_cp"] == _NO_FLAW_YET[_MISSED_NODE0_PLY]["eval_cp"], (
        "the first worker's evals must not be overwritten"
    )
    _positions, tier4_sentinels = await _build_flaw_blob_lease_positions(game_id)
    assert tier4_sentinels == set(), "nothing may be left for tier 4 to turn into `[]`"


@pytest.mark.asyncio
async def test_duplicate_submit_for_a_completed_game_is_discarded(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """Prod 2026-12-04, canary b, game 3445188. Worker A completes the game; with its
    evals ply 2 is no flaw, so no pv is stored there. Worker B had leased the same game
    (tier-3 picks are not exclusive) and submits later. With B's evals ply 2 IS a flaw,
    and B's search of position 3, node 0 of the allowed line, failed. Applied on top of
    the completed game this created the flaw with no pv for that line: Path B charged an
    attempt, the game stayed stamped, and tier 4 wrote the permanent `[]`. The duplicate
    is now discarded and only B's heartbeat is written."""
    base = 272_000
    workers = ["w-271-dup-a", "w-271-dup-b"]
    game_id = await _new_game(session_maker, user_id, base)
    try:
        first = await _submit(game_id, _evals(overrides=_NO_FLAW_YET), workers[0])
        assert first.stamp_complete is True and first.duplicate is False
        stamped_at = await _get_game_full_evals_completed_at(session_maker, game_id)
        assert stamped_at is not None

        dup = await _submit(game_id, _evals(failed=(_ALLOWED_NODE0_PLY,)), workers[1])
        assert dup.duplicate is True and dup.stamp_complete is False
        assert (dup.flaws_written, dup.blobs_written, dup.failed_ply_count) == (0, 0, 0)
        await _assert_first_submit_untouched(session_maker, game_id, stamped_at)

        heartbeat = await _heartbeat(session_maker, workers[1])
        assert heartbeat is not None, "the fleet check reads last_seen: keep the heartbeat"
        assert (heartbeat.atomic_submits, heartbeat.atomic_resubmits) == (1, 0)
        assert heartbeat.evals_submitted == len(_BLUNDER_SUBMIT_EVALS_142)
        assert heartbeat.holes_submitted == 0 and heartbeat.plies_resent == 0
    finally:
        await _cleanup(session_maker, game_id, base)
        await _delete_heartbeats(session_maker, workers)


@pytest.mark.asyncio
async def test_duplicate_submit_overlapping_the_first_is_discarded_under_the_lock(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two submits for the same game overlap: B's read phase still sees the game
    pending, then A commits and stamps it, then B reaches its write session. The check
    at the read phase cannot see this; the one under the per-game write lock does."""
    base = 272_100
    workers = ["w-271-race-a", "w-271-race-b"]
    game_id = await _new_game(session_maker, user_id, base)
    original = eval_remote._build_best_move_candidates
    first_results: list[AtomicSubmitResponse] = []

    async def _first_worker_commits_in_between(*args: Any, **kwargs: Any) -> Any:
        # Runs between B's read phase and B's write session. The inner submit calls this
        # hook too, hence the guard.
        if not first_results:
            first_results.append(
                AtomicSubmitResponse(
                    game_id=game_id,
                    flaws_written=0,
                    blobs_written=0,
                    failed_ply_count=0,
                    stamp_complete=False,
                )
            )
            first_results[0] = await _submit(game_id, _evals(overrides=_NO_FLAW_YET), workers[0])
        return await original(*args, **kwargs)

    monkeypatch.setattr(
        eval_remote, "_build_best_move_candidates", _first_worker_commits_in_between
    )
    try:
        dup = await _submit(game_id, _evals(failed=(_ALLOWED_NODE0_PLY,)), workers[1])
        assert first_results and first_results[0].stamp_complete is True, (
            "worker A must have completed the game inside B's submit"
        )
        assert first_results[0].duplicate is False
        stamped_at = await _get_game_full_evals_completed_at(session_maker, game_id)
        assert stamped_at is not None
        assert dup.duplicate is True and dup.stamp_complete is False
        await _assert_first_submit_untouched(session_maker, game_id, stamped_at)
        assert await _heartbeat(session_maker, workers[1]) is not None
    finally:
        await _cleanup(session_maker, game_id, base)
        await _delete_heartbeats(session_maker, workers)


async def _insert_job(
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
    game_id: int,
    status: Literal["pending", "leased", "completed"] = "leased",
) -> int:
    """A tier-1 job for the game, created now. Deleted with the game (cascade)."""
    async with session_maker() as session:
        job = EvalJob(tier=TIER_EXPLICIT, user_id=user_id, game_id=game_id, status=status)
        session.add(job)
        await session.commit()
        return job.id


async def _job_status(session_maker: async_sessionmaker[AsyncSession], job_id: int) -> str | None:
    async with session_maker() as session:
        return await session.scalar(select(EvalJob.status).where(EvalJob.id == job_id))


async def _submit_for_job(game_id: int, evals: EvalDicts, job_id: int) -> AtomicSubmitResponse:
    request = _atomic_request(game_id, evals).model_copy(update={"job_id": job_id})
    return await _apply_atomic_submit(game_id, request, worker_id="w-271", last_ip=None)


@pytest.mark.asyncio
@pytest.mark.parametrize("job_status", ["leased", "pending"])
async def test_job_created_after_the_game_was_completed_is_still_applied(
    job_status: Literal["leased", "pending"],
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
) -> None:
    """A job created for a game that is already analysed is a requested re-analysis, not
    a repeat of finished work. Its result is applied. A pending job is active too: its
    lease ran past the TTL and was swept while the worker was still searching."""
    base = 272_200 + (0 if job_status == "leased" else 50)
    game_id = await _new_game(session_maker, user_id, base)
    try:
        first = await _submit(game_id, _evals(overrides=_NO_FLAW_YET))
        assert first.stamp_complete is True
        assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) is None

        job_id = await _insert_job(session_maker, user_id, game_id, job_status)
        again = await _submit_for_job(game_id, _evals(), job_id)
        assert again.duplicate is False and again.stamp_complete is True
        assert await _flaw_lines(session_maker, game_id, _FLAW_PLY) is not None, (
            "the re-analysis must be applied: its evals make ply 2 a flaw"
        )
        # Path A completes a leased job only; a swept one stays pending (as before).
        expected = "completed" if job_status == "leased" else "pending"
        assert await _job_status(session_maker, job_id) == expected
    finally:
        await _cleanup(session_maker, game_id, base)


@pytest.mark.asyncio
async def test_finished_job_created_after_the_game_was_completed_is_discarded(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """The status decides, not only the creation time: a job that is already completed
    has nothing left to deliver, also when it was created after the game was done."""
    base = 272_500
    game_id = await _new_game(session_maker, user_id, base)
    try:
        first = await _submit(game_id, _evals(overrides=_NO_FLAW_YET))
        assert first.stamp_complete is True
        stamped_at = await _get_game_full_evals_completed_at(session_maker, game_id)

        job_id = await _insert_job(session_maker, user_id, game_id, "completed")
        late = await _submit_for_job(game_id, _evals(failed=(_ALLOWED_NODE0_PLY,)), job_id)
        assert late.duplicate is True
        await _assert_first_submit_untouched(session_maker, game_id, stamped_at)
    finally:
        await _cleanup(session_maker, game_id, base)


@pytest.mark.asyncio
async def test_job_id_of_another_game_is_never_completed_by_a_stamp(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """The job id is echoed by the worker. A result that stamps its game complete must
    not complete the leased job of a different game it happens to name."""
    base = 272_600
    other_base = 272_650
    game_id = await _new_game(session_maker, user_id, base)
    other_game_id = await _new_game(session_maker, user_id, other_base)
    other_games_job_id = await _insert_job(session_maker, user_id, other_game_id)
    try:
        resp = await _submit_for_job(game_id, _evals(), other_games_job_id)
        assert resp.stamp_complete is True and resp.duplicate is False
        assert await _job_status(session_maker, other_games_job_id) == "leased"
    finally:
        await _cleanup(session_maker, game_id, base)
        await _cleanup(session_maker, other_game_id, other_base)


@pytest.mark.asyncio
async def test_job_whose_game_a_tier3_worker_completed_first_is_discarded(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """The lottery does not skip a game with an active job. A tier-3 worker draws the
    game while the job is leased and completes it first. The job's own result then
    repeats finished work: applied on top, it could do the same damage as a tier-3
    duplicate. It is discarded, and the job is completed so that it is not swept back to
    pending and the game analysed a third time."""
    base = 272_300
    game_id = await _new_game(session_maker, user_id, base)
    try:
        job_id = await _insert_job(session_maker, user_id, game_id)
        first = await _submit(game_id, _evals(overrides=_NO_FLAW_YET), "w-271-tier3")
        assert first.stamp_complete is True and first.duplicate is False
        stamped_at = await _get_game_full_evals_completed_at(session_maker, game_id)
        assert await _job_status(session_maker, job_id) == "leased", (
            "a tier-3 submit does not know the job"
        )

        late = await _submit_for_job(game_id, _evals(failed=(_ALLOWED_NODE0_PLY,)), job_id)
        assert late.duplicate is True and late.stamp_complete is False
        await _assert_first_submit_untouched(session_maker, game_id, stamped_at)
        assert await _job_status(session_maker, job_id) == "completed"
    finally:
        await _cleanup(session_maker, game_id, base)
        await _delete_heartbeats(session_maker, ["w-271-tier3"])


@pytest.mark.asyncio
async def test_late_submit_for_a_job_that_is_no_longer_active_is_discarded(
    session_maker: async_sessionmaker[AsyncSession], user_id: int
) -> None:
    """A lease that ran past its TTL is given to a second worker, and both submit. The
    first result completes the game and the job; the second one finds the job finished
    and is discarded. So is a result that names a job id without a row, or the active
    job of another game: that job must stay untouched."""
    base = 272_400
    other_base = 272_450
    unknown_job_id = 2_147_000_271
    game_id = await _new_game(session_maker, user_id, base)
    other_game_id = await _new_game(session_maker, user_id, other_base)
    other_games_job_id = await _insert_job(session_maker, user_id, other_game_id)
    try:
        job_id = await _insert_job(session_maker, user_id, game_id)
        first = await _submit_for_job(game_id, _evals(overrides=_NO_FLAW_YET), job_id)
        assert first.stamp_complete is True and first.duplicate is False
        assert await _job_status(session_maker, job_id) == "completed"
        stamped_at = await _get_game_full_evals_completed_at(session_maker, game_id)

        for late_job_id in (job_id, unknown_job_id, other_games_job_id):
            late = await _submit_for_job(game_id, _evals(failed=(_ALLOWED_NODE0_PLY,)), late_job_id)
            assert late.duplicate is True, f"job {late_job_id} has nothing left to deliver"
            await _assert_first_submit_untouched(session_maker, game_id, stamped_at)
        assert await _job_status(session_maker, other_games_job_id) == "leased", (
            "a job id that belongs to another game must not be completed"
        )
    finally:
        await _cleanup(session_maker, game_id, base)
        await _cleanup(session_maker, other_game_id, other_base)


_STAMP = datetime(2026, 12, 4, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("lichess_evals_at", "full_evals_completed_at", "full_pv_completed_at", "expected"),
    [
        # Engine game (tier-3 branch a): pending while full_evals_completed_at IS NULL.
        (None, None, None, False),
        (None, None, _STAMP, False),
        (None, _STAMP, None, True),
        (None, _STAMP, _STAMP, True),
        # Lichess-eval game (branch b): pending while full_pv_completed_at IS NULL.
        (_STAMP, None, None, False),
        (_STAMP, _STAMP, None, False),
        (_STAMP, None, _STAMP, True),
        (_STAMP, _STAMP, _STAMP, True),
    ],
)
def test_derived_pick_is_done_mirrors_the_tier3_predicate(
    lichess_evals_at: datetime | None,
    full_evals_completed_at: datetime | None,
    full_pv_completed_at: datetime | None,
    expected: bool,
) -> None:
    assert (
        derived_pick_is_done(lichess_evals_at, full_evals_completed_at, full_pv_completed_at)
        is expected
    )
