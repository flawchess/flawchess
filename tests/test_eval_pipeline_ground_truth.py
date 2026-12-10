"""Ground-truth test of the eval pipeline (Phase 271, D-17 / AC-7).

A fake engine answers every position with an eval, a best move and a pv that are a
deterministic function of the FEN. The test then runs the REAL pipeline over the orderings
that matter (the import-time entry pass before, after and between full rounds; one, two
and three full rounds; failed positions in any round):

- entry pass: `_collect_eval_targets_from_db` -> `_apply_entry_eval_results` ->
  `_classify_and_insert_flaws` -> `_mark_evals_completed` (what /entry-submit runs);
- full round: the real /atomic-lease endpoint, the real worker cycle
  (`remote_eval_worker._eval_atomic_game`, with its retry pass, blob walk and second-best
  pass) on a fake engine pool, and the real `_apply_atomic_submit`.

At the end it compares the stored rows with the fake engine's answers, row by row. It
checks the RESULT, not the mechanics: a position that was skipped, shifted by one ply or
left with a stale eval fails it whatever the cause.

The expected ply convention lives in ONE place, `_expected_eval_position`. Since Phase 281
(SEED-261202-e4n) it is the same for both passes: row k holds the eval of position k+1, and
the entry pass writes the eval of entry position P on row P-1. The entry pass answers with
its own fake value (`_fake_entry_eval_cp`, standing in for its shallower search), so the
test can tell an entry value the full pass replaced from one it kept.

No real Stockfish, Maia absent. Every game is deleted in a `finally` (the eval lottery is
global), together with the opening-cache rows its submits wrote.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from typing import Any, Literal

import chess
import chess.pgn
import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.routers.eval_remote as eval_remote_module
import scripts.remote_eval_worker as worker_module
from app.core.config import settings
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import DEDUP_MAX_PLY, GamePosition
from app.models.user import User
from app.models.worker_heartbeat import WorkerHeartbeat
from app.routers.eval_remote import WORKER_SCHEMA_VERSION_MIN, _apply_atomic_submit
from app.schemas.eval_remote import AtomicSubmitRequest, AtomicSubmitResponse
from app.services import maia_engine
from app.services.eval_apply import MAX_EVAL_ATTEMPTS
from app.services.eval_entry import (
    _apply_entry_eval_results,
    _classify_and_insert_flaws,
    _collect_eval_targets_from_db,
    _mark_evals_completed,
)
from app.services.eval_queue_service import TIER_IDLE_BACKLOG, ClaimedJob
from tests.test_eval_worker_endpoints import (
    _TEST_TOKEN,
    _delete_games,
    _delete_opening_cache,
    _insert_game,
    _make_client,
    _patch_router_session,
)

_TEST_USER_ID: int = 99272
_WORKER_ID: str = "w-271-truth"
_ATOMIC_LEASE_URL: str = "/api/eval/remote/atomic-lease"

# Ruy Lopez, Breyer: 30 plies, no capture, the final board is not game-over, so the game
# has a terminal eval-donor at ply 30.
_PGN: str = (
    "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O "
    "9. h3 Nb8 10. d4 Nbd7 11. Nbd2 Bb7 12. Bc2 Re8 13. Nf1 Bf8 14. Ng3 g6 15. a4 c5 *"
)
_PLY_COUNT: int = 30
_TERMINAL_PLY: int = _PLY_COUNT

# Phase layout of the stored rows. It decides where the entry pass writes: the first
# middlegame ply and the first ply of each endgame-class span. The middlegame entry sits
# inside the opening-cache region (ply <= DEDUP_MAX_PLY), the span entries after it.
_MIDDLEGAME_ENTRY_PLY: int = 12
_ENDGAME_SPANS: tuple[tuple[int, int, int], ...] = ((22, 25, 3), (26, 29, 5))  # first, last, class
_ENTRY_PLIES: tuple[int, ...] = (_MIDDLEGAME_ENTRY_PLY, 22, 26)
_ENTRY_POSITIONS: frozenset[int] = frozenset(_ENTRY_PLIES)
_ENTRY_NEXT_PLIES: frozenset[int] = frozenset(p + 1 for p in _ENTRY_PLIES)
# The rows the entry pass writes: the eval of entry position P lives on row P-1 (Phase 281).
_ENTRY_EVAL_ROWS: frozenset[int] = frozenset(p - 1 for p in _ENTRY_PLIES)
# A flaw at ply p needs an eval swing between positions p and p+1, and its lines start at
# positions p and p+1. With positions entry-1 .. entry+2 calm, no flaw line starts at an
# entry position or entry+1, so a failed search of either can only be caught by the hole
# test itself.
_CALM_POSITIONS: frozenset[int] = frozenset(p + d for p in _ENTRY_PLIES for d in (-1, 0, 1, 2))
assert _MIDDLEGAME_ENTRY_PLY + 1 <= DEDUP_MAX_PLY < _ENDGAME_SPANS[0][0]

_PHASE_OPENING, _PHASE_MIDDLEGAME, _PHASE_ENDGAME = 0, 1, 2

# The fake engine's evals: a calm baseline with a few large outliers, so the game has
# flaws (around the outliers) AND stretches without any. Both matter: a flaw next to a
# failed position trips the pv-hole rule, which would hide a broken resolved signal, so
# the positions around each entry ply must be calm (`_CALM_POSITIONS`, checked by
# test_fake_engine_layout). The salt was picked so that this holds for `_PGN`.
_FAKE_ENGINE_SALT: str = "phase271-7"
_FAKE_BASELINE_CP: int = 20
_FAKE_NOISE_CP: int = 10
_FAKE_OUTLIER_CP: int = 280
_FAKE_OUTLIER_ONE_IN: int = 6
_MIN_OUTLIERS: int = 3
# Upper bound from apply_completion_decision's termination proof.
_MAX_FULL_ROUNDS: int = _PLY_COUNT + MAX_EVAL_ATTEMPTS

# The entry pass's fake answer differs from the full pass's for the same position, as a
# depth-15 search differs from the full pass's 1M nodes. A kept entry value then fails the
# truth check after a full pass.
_FAKE_ENTRY_OFFSET_CP: int = 7


# ─── The fake engine: every answer is a function of the FEN alone ─────────────


def _seed(fen: str) -> int:
    digest = hashlib.sha1(f"{_FAKE_ENGINE_SALT}|{fen}".encode()).digest()  # noqa: S324
    return int.from_bytes(digest[:4], "big")


def _is_outlier(fen: str) -> bool:
    return _seed(fen) % _FAKE_OUTLIER_ONE_IN == 0


def _fake_eval_cp(fen: str) -> int:
    seed = _seed(fen)
    if _is_outlier(fen):
        return _FAKE_OUTLIER_CP if (seed // _FAKE_OUTLIER_ONE_IN) % 2 else -_FAKE_OUTLIER_CP
    return _FAKE_BASELINE_CP + seed % (2 * _FAKE_NOISE_CP + 1) - _FAKE_NOISE_CP


def _pick_move(board: chess.Board, salt: int = 0) -> chess.Move:
    legal = sorted(board.legal_moves, key=lambda m: m.uci())
    return legal[(_seed(board.fen()) + salt) % len(legal)]


def _fake_pv(board: chess.Board) -> list[chess.Move]:
    """Best move plus one reply: legal, two plies, so line walks behave as in prod."""
    best = _pick_move(board)
    after = board.copy()
    after.push(best)
    return [best] if after.is_game_over() else [best, _pick_move(after)]


def _fake_best_move(board: chess.Board) -> str:
    return _fake_pv(board)[0].uci()


def _fake_pv_string(board: chess.Board) -> str:
    return " ".join(m.uci() for m in _fake_pv(board))


class _FakePool:
    """Stands in for the worker's EnginePool. `failing_fens` time out on every call,
    including the worker's retry pass."""

    def __init__(self, failing_fens: frozenset[str]) -> None:
        self._failing_fens = failing_fens

    async def evaluate_nodes_with_pv(
        self, board: chess.Board, timeout_s: float | None = None
    ) -> tuple[int | None, int | None, str | None, str | None]:
        if board.fen() in self._failing_fens:
            return None, None, None, None
        return _fake_eval_cp(board.fen()), None, _fake_best_move(board), _fake_pv_string(board)

    async def evaluate_nodes_multipv2(
        self, board: chess.Board, timeout_s: float | None = None
    ) -> tuple[int | None, int | None, str | None, str | None, int | None, int | None, str | None]:
        if board.fen() in self._failing_fens:
            return None, None, None, None, None, None, None
        best_cp = _fake_eval_cp(board.fen())
        second = _pick_move(board, salt=1)
        return (
            best_cp,
            None,
            _fake_best_move(board),
            _fake_pv_string(board),
            best_cp - 1,
            None,
            second.uci(),
        )


# ─── The expected convention, in one place ────────────────────────────────────


def _expected_eval_position(ply: int) -> int:
    """The position whose eval row `ply` must hold: the position AFTER the move (ply + 1;
    for the last row the terminal position).

    One convention for every writer since Phase 281. Before it, a row written by the
    import-time entry pass (and not yet by a full pass) held its OWN position's eval."""
    return ply + 1


def _fake_entry_eval_cp(fen: str) -> int:
    return _fake_eval_cp(fen) + _FAKE_ENTRY_OFFSET_CP


@dataclass(frozen=True)
class _Truth:
    """The fake engine's answers for every position of the game (0.._TERMINAL_PLY)."""

    fens: tuple[str, ...]
    boards: tuple[chess.Board, ...]

    def eval_cp(self, position: int) -> int:
        return _fake_eval_cp(self.fens[position])

    def best_move(self, position: int) -> str:
        return _fake_best_move(self.boards[position])

    def pv(self, position: int) -> str:
        return _fake_pv_string(self.boards[position])


def _build_truth() -> _Truth:
    game = chess.pgn.read_game(io.StringIO(_PGN))
    assert game is not None
    board = game.board()
    boards = [board.copy()]
    for move in game.mainline_moves():
        board.push(move)
        boards.append(board.copy())
    assert len(boards) == _PLY_COUNT + 1 and not boards[-1].is_game_over()
    return _Truth(fens=tuple(b.fen() for b in boards), boards=tuple(boards))


_TRUTH: _Truth = _build_truth()


# ─── Fixtures and pipeline steps ──────────────────────────────────────────────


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
                    email=f"pipeline-truth-{_TEST_USER_ID}@example.com",
                    hashed_password="fakehash",
                    is_active=True,
                    is_superuser=False,
                    is_verified=True,
                )
            )
            await session.commit()
    return _TEST_USER_ID


def _row_phase(ply: int) -> tuple[int, int | None]:
    for first, last, endgame_class in _ENDGAME_SPANS:
        if first <= ply <= last:
            return _PHASE_ENDGAME, endgame_class
    return (_PHASE_MIDDLEGAME if ply >= _MIDDLEGAME_ENTRY_PLY else _PHASE_OPENING), None


async def _insert_pipeline_game(
    session_maker: async_sessionmaker[AsyncSession], user_id: int, hash_base: int
) -> int:
    game_id = await _insert_game(session_maker, user_id, pgn=_PGN, evals_completed_at=None)
    async with session_maker() as session:
        for ply in range(_PLY_COUNT):
            phase, endgame_class = _row_phase(ply)
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    full_hash=hash_base + ply,
                    white_hash=0,
                    black_hash=0,
                    phase=phase,
                    endgame_class=endgame_class,
                )
            )
        # As at import: one more row for the final position (no move, no eval, no best
        # move). It is not a target of any pass; a flaw on the last move stores the
        # node-0 pv of its allowed line here.
        session.add(
            GamePosition(
                user_id=user_id,
                game_id=game_id,
                ply=_PLY_COUNT,
                full_hash=hash_base + _PLY_COUNT,
                white_hash=0,
                black_hash=0,
                phase=_PHASE_ENDGAME,
                endgame_class=_ENDGAME_SPANS[-1][2],
            )
        )
        await session.commit()
    return game_id


async def _entry_pass(session_maker: async_sessionmaker[AsyncSession], game_id: int) -> set[int]:
    """The import-time entry pass, as /entry-submit applies it. Returns its target plies
    (the entry positions it evaluated)."""
    async with session_maker() as session:
        targets = await _collect_eval_targets_from_db(session, [game_id], {game_id: _PGN})
    results: list[tuple[int | None, int | None]] = [
        (_fake_entry_eval_cp(t.board.fen()), None) for t in targets
    ]
    async with session_maker() as session:
        await _apply_entry_eval_results(session, targets, results)
        await _classify_and_insert_flaws(session, [game_id])
        await _mark_evals_completed(session, [game_id])
        await session.commit()
    return {t.ply for t in targets}


async def _full_round(
    monkeypatch: pytest.MonkeyPatch,
    game_id: int,
    user_id: int,
    failing_plies: frozenset[int],
) -> AtomicSubmitResponse:
    """One full round: real lease endpoint, real worker cycle on the fake pool, real
    submit. What the lease contains is deliberately not asserted here (AC-1 and AC-2 do
    that): this test judges the stored result only."""

    async def _claim(**_kwargs: object) -> ClaimedJob:
        return ClaimedJob(
            game_id=game_id,
            user_id=user_id,
            tier=TIER_IDLE_BACKLOG,
            is_lichess_eval_game=False,
            job_id=None,
        )

    monkeypatch.setattr(eval_remote_module, "claim_eval_job", _claim)
    async with _make_client() as client:
        lease = await client.post(
            _ATOMIC_LEASE_URL,
            params={"scope": "idle", "worker_schema_version": WORKER_SCHEMA_VERSION_MIN},
            headers={"X-Operator-Token": _TEST_TOKEN, "X-Worker-Id": _WORKER_ID},
        )
    assert lease.status_code == 200, lease.text
    positions: list[dict[str, object]] = lease.json()["positions"]

    pool = _FakePool(frozenset(str(p["fen"]) for p in positions if p["ply"] in failing_plies))
    evals, blob_nodes, second_best = await worker_module._eval_atomic_game(
        pool,  # ty: ignore[invalid-argument-type]  # duck-typed fake EnginePool
        positions,
    )
    body = AtomicSubmitRequest.model_validate(
        {
            "game_id": game_id,
            "sf_version": "Stockfish 18",
            "worker_schema_version": WORKER_SCHEMA_VERSION_MIN,
            "evals": evals,
            "blob_nodes": blob_nodes,
            "second_best": second_best,
        }
    )
    return await _apply_atomic_submit(game_id, body, worker_id=_WORKER_ID, last_ip=None)


async def _load_rows(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> dict[int, GamePosition]:
    async with session_maker() as session:
        rows = (
            (await session.execute(select(GamePosition).where(GamePosition.game_id == game_id)))
            .scalars()
            .all()
        )
    return {row.ply: row for row in rows}


async def _assert_entry_only_truth(
    session_maker: async_sessionmaker[AsyncSession], game_id: int, targets: set[int]
) -> None:
    """After the entry pass alone: the row before each entry position holds the entry
    pass's eval of that position, every other row (the entry rows included) is still
    empty, and no row has a best move."""
    rows = await _load_rows(session_maker, game_id)
    assert targets == _ENTRY_POSITIONS
    for ply, row in rows.items():
        if ply == _PLY_COUNT:
            continue
        expected = (
            _fake_entry_eval_cp(_TRUTH.fens[_expected_eval_position(ply)])
            if ply in _ENTRY_EVAL_ROWS
            else None
        )
        assert row.eval_cp == expected, f"entry pass, row {ply}: {row.eval_cp} != {expected}"
        assert row.best_move is None, f"the entry pass must not write a best move (row {ply})"


async def _assert_full_pass_truth(
    session_maker: async_sessionmaker[AsyncSession], game_id: int
) -> None:
    """After the game is stamped complete: every row holds the fake engine's answer for
    the position it describes, every flaw line is walkable or still fillable."""
    rows = await _load_rows(session_maker, game_id)
    assert sorted(rows) == list(range(_PLY_COUNT + 1))
    final_row = rows[_PLY_COUNT]
    assert final_row.eval_cp is None and final_row.best_move is None, (
        "the final row is not a target"
    )
    for ply in range(_PLY_COUNT):
        row = rows[ply]
        # The full pass's answer, never the entry pass's (_FAKE_ENTRY_OFFSET_CP): the full
        # pass replaces the entry value on row P-1 with its own eval of position P.
        expected_eval = _TRUTH.eval_cp(_expected_eval_position(ply))
        assert row.eval_cp == expected_eval and row.eval_mate is None, (
            f"row {ply}: stored eval {row.eval_cp} is not the eval of position "
            f"{_expected_eval_position(ply)} ({expected_eval})"
        )
        assert row.best_move == _TRUTH.best_move(ply), (
            f"row {ply}: stored best move {row.best_move} is not the best move of position "
            f"{ply} ({_TRUTH.best_move(ply)})"
        )

    async with session_maker() as session:
        flaws = (
            await session.execute(
                select(GameFlaw.ply, GameFlaw.allowed_pv_lines, GameFlaw.missed_pv_lines).where(
                    GameFlaw.game_id == game_id
                )
            )
        ).all()
    assert flaws, "the fake evals must produce flaws, or the line checks below test nothing"
    assert not (
        {ply for ply, _a, _m in flaws} & {p + d for p in _ENTRY_PLIES for d in (-1, 0, 1)}
    ), "premise: no flaw line may start at an entry or entry+1 position"
    for flaw_ply, allowed, missed in flaws:
        for line_name, line, node0 in (
            ("missed", missed, flaw_ply),
            ("allowed", allowed, flaw_ply + 1),
        ):
            # Every node-0 position of this game is searchable and the fake pv is always
            # walkable, so `[]` (cannot be walked, never revisited) is always wrong here.
            # NULL is fine: tier 4 fills it from the stored node-0 pv checked below.
            assert line != [], f"flaw {flaw_ply}: {line_name} line is a `[]` sentinel"
            if node0 <= _PLY_COUNT:
                assert rows[node0].pv == _TRUTH.pv(node0), (
                    f"flaw {flaw_ply}: node-0 pv of the {line_name} line (row {node0}) is "
                    f"{rows[node0].pv}, expected {_TRUTH.pv(node0)}"
                )


# ─── Orderings ────────────────────────────────────────────────────────────────

Step = Literal["entry"] | frozenset[int]
"""One pipeline step: the entry pass, or a full round in which these positions fail."""

_ALL_POSITIONS: frozenset[int] = frozenset(range(_PLY_COUNT + 1))
_ODD_POSITIONS: frozenset[int] = frozenset(p for p in _ALL_POSITIONS if p % 2 == 1)
_NO_FAILURE: frozenset[int] = frozenset()

_ORDERINGS: dict[str, tuple[Step, ...]] = {
    # The common case: import-time entry pass, then one clean full round.
    "entry_then_full": ("entry", _NO_FAILURE),
    # The full pass first; a late entry pass must not touch the post-move evals.
    "full_then_entry": (_NO_FAILURE, "entry"),
    # The search of every entry position fails in round 1, then succeeds. Row P-1 then
    # still holds the entry pass's eval of P and position P has no best move: a hole the
    # full pass must re-search, not a resolved row (Phase 281).
    "entry_then_entry_fails": ("entry", _ENTRY_POSITIONS, _NO_FAILURE),
    # The search of every entry+1 position fails in round 1, then succeeds.
    "entry_then_entry_next_fails": ("entry", _ENTRY_NEXT_PLIES, _NO_FAILURE),
    # The entry pass runs between two rounds, onto rows round 1 left as holes.
    "entry_between_rounds": (_ENTRY_NEXT_PLIES, "entry", _NO_FAILURE),
    "entry_between_rounds_entry_failed": (_ENTRY_POSITIONS, "entry", _NO_FAILURE),
    # Two rounds with complementary failures: round 2 resolves what round 1 missed and
    # fails everything round 1 resolved, so no single round carries every pv.
    "complementary_failures": ("entry", _ODD_POSITIONS, _ALL_POSITIONS - _ODD_POSITIONS),
    # Round 2 stamps the game although three positions fail in it: they were searched in
    # round 1 and no flaw line starts there. Their rows are compared with the truth as
    # round 1 left them ("kept"), with no clean round in between.
    "kept_rows_in_the_stamping_round": ("entry", frozenset({_TERMINAL_PLY}), _ENTRY_NEXT_PLIES),
    "kept_entry_rows_in_the_stamping_round": (
        "entry",
        frozenset({_TERMINAL_PLY}),
        _ENTRY_POSITIONS,
    ),
    # Only the terminal donor fails in round 1; round 2 fails every other position.
    "terminal_then_rest": (
        "entry",
        frozenset({_TERMINAL_PLY}),
        _ALL_POSITIONS - {_TERMINAL_PLY},
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("ordering", sorted(_ORDERINGS))
async def test_pipeline_stores_the_engine_answer_for_every_position(
    ordering: str,
    monkeypatch: pytest.MonkeyPatch,
    session_maker: async_sessionmaker[AsyncSession],
    user_id: int,
) -> None:
    monkeypatch.setattr(settings, "EVAL_OPERATOR_TOKEN", _TEST_TOKEN)
    monkeypatch.setattr(settings, "BENCHMARK_HOMOGENIZE_EVAL_SOURCE", False)
    monkeypatch.setattr(maia_engine, "is_maia_available", lambda: False)
    _patch_router_session(monkeypatch, session_maker)

    # Fresh full_hashes per ordering: no other test can read the cache rows these
    # submits write, and they are deleted below.
    hash_base = 271_700_000 + 1000 * sorted(_ORDERINGS).index(ordering)
    game_id = await _insert_pipeline_game(session_maker, user_id, hash_base)
    try:
        stamped = False
        full_rounds = 0
        for index, step in enumerate(_ORDERINGS[ordering]):
            if step == "entry":
                written = await _entry_pass(session_maker, game_id)
                if index == 0:
                    await _assert_entry_only_truth(session_maker, game_id, written)
                continue
            if stamped:
                # A complete game is never leased again, so a later round cannot heal
                # what a wrong stamp left behind. The truth check below must see it.
                continue
            response = await _full_round(monkeypatch, game_id, user_id, step)
            full_rounds += 1
            # Whether a round with failures may stamp is not judged here: it may, when
            # nothing is lost by it. The comparison with the truth below decides.
            stamped = response.stamp_complete

        if ordering.startswith("kept_"):
            assert stamped, "premise: the last listed round must stamp with kept rows"
        while not stamped:
            assert full_rounds < _MAX_FULL_ROUNDS, "the retry loop does not end"
            response = await _full_round(monkeypatch, game_id, user_id, _NO_FAILURE)
            full_rounds += 1
            stamped = response.stamp_complete

        await _assert_full_pass_truth(session_maker, game_id)
        async with session_maker() as session:
            game = await session.get(Game, game_id)
        assert game is not None and game.full_evals_completed_at is not None
    finally:
        await _delete_games(session_maker, [game_id])
        await _delete_opening_cache(session_maker, [hash_base + p for p in range(_PLY_COUNT)])
        async with session_maker() as session:
            await session.execute(
                delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == _WORKER_ID)
            )
            await session.commit()


def test_fake_engine_layout() -> None:
    """Guard on the test's own premises (see `_FAKE_ENGINE_SALT`): adjacent positions
    never share an eval, so a one-ply shift cannot pass by coincidence; the game has
    outliers, so it has flaws; and the positions around the entry plies are calm."""
    evals = [_TRUTH.eval_cp(p) for p in range(_PLY_COUNT + 1)]
    assert all(a != b for a, b in zip(evals, evals[1:])), "adjacent positions share an eval"
    outliers = {p for p in range(_PLY_COUNT + 1) if _is_outlier(_TRUTH.fens[p])}
    assert len(outliers) >= _MIN_OUTLIERS, outliers
    assert not (outliers & _CALM_POSITIONS), sorted(outliers & _CALM_POSITIONS)
    assert all(len(_TRUTH.pv(p).split()) == 2 for p in range(_PLY_COUNT + 1))
