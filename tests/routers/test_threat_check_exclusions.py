"""Threat questions that are not asked, against the database (Phase 285, SEED-261220-s7t).

AC-6 (no permanent rejection by the exclusions), AC-7 (the policy is stored), AC-8 (Maia absent)
and AC-12 (no inference inside a transaction). The rules themselves are in
`tests/services/test_threat_check_asking.py`, the builder in `test_threat_check_windows.py` and
the regrade in `test_threat_check_regrade.py`.
"""

from __future__ import annotations

import argparse
import importlib.util
import inspect as inspect_source
import random
from pathlib import Path
from typing import Any

import chess
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import undefer

from app.models.threat_check import (
    QuestionVerdict,
    ThreatCheckAnchorRejection,
    ThreatCheckQuestion,
    ThreatCheckSession,
    ThreatCheckWindow,
)
from app.repositories import threat_check_repository as repo
from app.services import threat_check_prep as prep
from app.services import threat_check_regrade as regrade_service
from app.services.threat_check_asking import (
    Asking,
    MaiaAsker,
    MaiaPolicy,
    key_probability,
    policy_from_json,
)
from app.services.threat_check_regrade import regrade_window
from app.services.threat_check_rules import (
    MIN_QUESTION_PLY,
    THREAT_KEY_MIN_MAIA_PROB,
    THREAT_RULES_VERSION,
)
from app.services.threat_check_windows import SlotPlan
from app.services.threat_search import GradedQuestion
from scripts.threat_check import fill_pool, regrade_windows
from tests.threat_check_api import Ctx, StubGrader, count, no_refill, pool_windows
from tests.threat_check_seed import SEED_UCIS, set_refutation_pv
from tests.threat_check_stubs import AskAll, AskExcept, FixedPolicy

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("scheduled")]

_ANCHOR = 30
_REFUTATION = SEED_UCIS[_ANCHOR + 1]
# The one question of a window that `pool_windows` seeds.
_POOL_WINDOW_PLY = 20


def _maker(ctx: Ctx) -> Any:
    return async_sessionmaker(ctx.test_engine, expire_on_commit=False)


async def _own_candidate(ctx: Ctx, user_id: int, anchor: int = _ANCHOR) -> int:
    """A game of the trainer with a blunder at `anchor` that the game's reply punishes."""
    game_id = await ctx.game(user_id, blunder_ply=anchor)
    await set_refutation_pv(
        ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=SEED_UCIS[anchor + 1]
    )
    return game_id


def _own_slot(monkeypatch: pytest.MonkeyPatch, grader: StubGrader, asker: Any) -> None:
    """One own window is wanted, built by `grader` and `asker`; the pool gives nothing."""
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "new_asker", lambda: asker)
    monkeypatch.setattr(prep, "new_rng", lambda: random.Random(1))
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "refill_pool", no_refill)


async def _rejection(ctx: Ctx, game_id: int, ply: int) -> ThreatCheckAnchorRejection | None:
    async with _maker(ctx)() as session:
        return await session.get(ThreatCheckAnchorRejection, (game_id, ply))


async def _candidates(ctx: Ctx, user_id: int) -> set[tuple[int, int]]:
    async with _maker(ctx)() as session:
        rows = await repo.own_anchor_candidates(session, user_id=user_id, limit=50)
    return {(row.game_id, row.ply) for row in rows}


# ---------------------------------------------------------------------------
# AC-6: an anchor that only the exclusions turn down is no permanent rejection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("reason", ["engine_only", "maia_cut"])
async def test_an_excluded_anchor_is_recorded_with_the_rules_version(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch, reason: Any
) -> None:
    user_id, _ = await ctx.user("tc-excl-anchor")
    game_id = await _own_candidate(ctx, user_id)
    grader = StubGrader({_ANCHOR: _REFUTATION})
    _own_slot(monkeypatch, grader, AskExcept({_ANCHOR: reason}))
    await prep.prepare_next_session(user_id)
    assert grader.searches == 1
    own = ThreatCheckWindow.prepared_for_user_id == user_id
    assert await count(ctx.test_engine, ThreatCheckWindow, own) == 0
    row = await _rejection(ctx, game_id, _ANCHOR)
    assert row is not None and row.rules_version == THREAT_RULES_VERSION
    # While these rules are current it is not searched again ...
    assert (game_id, _ANCHOR) not in await _candidates(ctx, user_id)
    await prep.prepare_next_session(user_id)
    assert grader.searches == 1
    # ... and a round that changes the rules gets it back as a candidate.
    monkeypatch.setattr(repo, "THREAT_RULES_VERSION", THREAT_RULES_VERSION + 1)
    assert (game_id, _ANCHOR) in await _candidates(ctx, user_id)


async def test_a_lead_left_too_short_by_an_exclusion_is_recorded_the_same_way(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two askable positions before the anchor; the one right before it holds a threat that is
    # not asked. The anchor itself is fine, and a later cut may ask that lead question.
    user_id, _ = await ctx.user("tc-excl-lead")
    anchor = MIN_QUESTION_PLY + 4
    game_id = await _own_candidate(ctx, user_id, anchor)
    grader = StubGrader({anchor: SEED_UCIS[anchor + 1], anchor - 2: "a7a6"})
    _own_slot(monkeypatch, grader, AskExcept({anchor - 2: "maia_cut"}))
    await prep.prepare_next_session(user_id)
    assert grader.searches == 3
    row = await _rejection(ctx, game_id, anchor)
    assert row is not None and row.rules_version == THREAT_RULES_VERSION


async def test_a_rejection_by_verdict_stays_for_good(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await ctx.user("tc-excl-verdict")
    game_id = await _own_candidate(ctx, user_id)
    # No threat at the anchor: the grader's verdict turns it down, no exclusion is reached.
    asker = AskExcept({_ANCHOR: "maia_cut"})
    _own_slot(monkeypatch, StubGrader({}), asker)
    await prep.prepare_next_session(user_id)
    row = await _rejection(ctx, game_id, _ANCHOR)
    assert row is not None and row.rules_version is None
    assert asker.decisions == 0
    monkeypatch.setattr(repo, "THREAT_RULES_VERSION", THREAT_RULES_VERSION + 1)
    assert (game_id, _ANCHOR) not in await _candidates(ctx, user_id)


async def test_an_exclusion_never_weakens_a_rejection_by_verdict(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await ctx.user("tc-excl-upsert")
    game_id = await ctx.game(user_id, blunder_ply=_ANCHOR)

    async def reject(ply: int, *, by_exclusion: bool) -> int | None:
        async with _maker(ctx)() as session, session.begin():
            await repo.reject_anchor(session, game_id=game_id, ply=ply, by_exclusion=by_exclusion)
        row = await _rejection(ctx, game_id, ply)
        assert row is not None
        return row.rules_version

    # By verdict first: a later exclusion leaves it permanent.
    assert await reject(_ANCHOR, by_exclusion=False) is None
    assert await reject(_ANCHOR, by_exclusion=True) is None
    # By an exclusion first: a verdict makes it permanent.
    assert await reject(_ANCHOR + 2, by_exclusion=True) == THREAT_RULES_VERSION
    assert await reject(_ANCHOR + 2, by_exclusion=True) == THREAT_RULES_VERSION
    assert await reject(_ANCHOR + 2, by_exclusion=False) is None
    # An exclusion of an older round is replaced by the one of the current round.
    assert await reject(_ANCHOR + 4, by_exclusion=True) == THREAT_RULES_VERSION
    monkeypatch.setattr(repo, "THREAT_RULES_VERSION", THREAT_RULES_VERSION + 1)
    assert await reject(_ANCHOR + 4, by_exclusion=True) == THREAT_RULES_VERSION + 1
    assert await reject(_ANCHOR, by_exclusion=True) is None


async def test_the_fill_script_stores_exclusions_apart_from_rejections(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-excl-fill")
    elo, cell = 2450, (2400, 2500)
    game_ids = []
    for _ in range(2):
        game_id = await ctx.game(stranger_id, blunder_ply=_ANCHOR, rating=elo)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=_ANCHOR + 1, pv=_REFUTATION)
        game_ids.append(game_id)
    (report,) = await fill_pool.fill(
        session_maker=_maker(ctx),
        new_grader=lambda: StubGrader({_ANCHOR: _REFUTATION}),
        new_asker=lambda: AskExcept({_ANCHOR: "engine_only"}),
        execute=True,
        cells=[cell],
        target=1,
        workers=2,
        percents=(100.0,),
        rng=random.Random(1),
        log=lambda _line: None,
    )
    assert (report.built, report.rejected, report.excluded) == (0, 0, 2)
    assert "excluded" in fill_pool.summary([report], execute=True)
    versioned = (
        ThreatCheckAnchorRejection.game_id.in_(game_ids),
        ThreatCheckAnchorRejection.rules_version == THREAT_RULES_VERSION,
    )
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, *versioned) == 2


# ---------------------------------------------------------------------------
# AC-7: the policy is stored with every threat question
# ---------------------------------------------------------------------------


async def test_a_stored_window_carries_the_policy_of_its_threat_questions(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await ctx.user("tc-excl-policy")
    await _own_candidate(ctx, user_id)
    probs = {_REFUTATION: 0.31234, "h7h6": 0.68766}
    asker = MaiaAsker(policy=FixedPolicy(probs), is_available=lambda: True)
    _own_slot(monkeypatch, StubGrader({_ANCHOR: _REFUTATION}), asker)
    await prep.prepare_next_session(user_id)
    async with _maker(ctx)() as session:
        window = (
            await session.execute(
                select(ThreatCheckWindow).where(ThreatCheckWindow.prepared_for_user_id == user_id)
            )
        ).scalar_one()
        questions = (
            (
                await session.execute(
                    select(ThreatCheckQuestion)
                    .options(undefer(ThreatCheckQuestion.maia_policy))
                    .where(ThreatCheckQuestion.window_id == window.id)
                    .order_by(ThreatCheckQuestion.idx)
                )
            )
            .scalars()
            .all()
        )
    assert window.rules_version == THREAT_RULES_VERSION
    assert [q.verdict for q in questions][-1] == int(QuestionVerdict.THREAT)
    for question in questions:
        policy = policy_from_json(question.maia_policy)
        if question.verdict != int(QuestionVerdict.THREAT):
            # SQL NULL, not a JSON null: "no policy" is selected with IS NULL.
            assert question.maia_policy is None
            continue
        assert policy == MaiaPolicy(
            float(window.responder_elo), {_REFUTATION: 0.3123, "h7h6": 0.6877}
        )
        assert key_probability(policy.probs, question.key_ucis.split()) >= THREAT_KEY_MIN_MAIA_PROB
    stored_null = (
        ThreatCheckQuestion.window_id == window.id,
        ThreatCheckQuestion.maia_policy.is_(None),
    )
    assert await count(ctx.test_engine, ThreatCheckQuestion, *stored_null) == len(questions) - 1
    # One inference: the anchor's. The lead questions hold no threat.
    assert asker.inferences == 1


async def test_the_serving_queries_do_not_load_the_policy(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-excl-deferred")
    (window_id,) = await pool_windows(ctx, owner_id, 1)
    async with _maker(ctx)() as session:
        (question,) = await repo.questions_for(session, window_id=window_id)
        assert "maia_policy" in sa_unloaded(question)


def sa_unloaded(row: Any) -> set[str]:
    return set(inspect(row).unloaded)


# ---------------------------------------------------------------------------
# AC-8: Maia absent
# ---------------------------------------------------------------------------


def _absent_maia() -> MaiaAsker:
    return MaiaAsker(policy=FixedPolicy(None), is_available=lambda: False)


async def test_without_maia_a_preparation_builds_nothing_and_says_so_once(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await ctx.user("tc-excl-nomaia")
    stranger_id, _ = await ctx.user("tc-excl-nomaia-pool")
    game_id = await _own_candidate(ctx, user_id)
    (pool_window,) = await pool_windows(ctx, stranger_id, 1)
    grader = StubGrader({_ANCHOR: _REFUTATION})
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "new_asker", _absent_maia)
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "_maia_absence_reported", False)
    messages: list[str] = []
    monkeypatch.setattr(prep.sentry_sdk, "capture_message", messages.append)

    # The real pool refill runs too: it must not sample or search either.
    await prep.prepare_next_session(user_id)
    assert grader.searches == 0
    own = ThreatCheckWindow.prepared_for_user_id == user_id
    assert await count(ctx.test_engine, ThreatCheckWindow, own) == 0
    assert await _rejection(ctx, game_id, _ANCHOR) is None
    # The session is still composed, from the stock that exists.
    prepared = (ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "prepared")
    assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 1
    assert await count(ctx.test_engine, ThreatCheckWindow, ThreatCheckWindow.id == pool_window) == 1

    await prep._build_own_windows(user_id=user_id, count=1, stats=prep.PrepStats())
    assert grader.searches == 0
    # Reported once per process, whatever the number of preparations.
    assert messages == ["threat check: no Maia session, no sequences are prepared"]


async def test_without_maia_the_shared_build_spends_no_search(ctx: Ctx) -> None:
    # `build_anchored` is what the app and the fill script share: the check sits there too.
    user_id, _ = await ctx.user("tc-excl-nomaia-build")
    game_id = await _own_candidate(ctx, user_id)
    async with _maker(ctx)() as session:
        rows = await repo.own_anchor_candidates(session, user_id=user_id, limit=10)
    assert [(row.game_id, row.ply) for row in rows] == [(game_id, _ANCHOR)]
    grader = StubGrader({_ANCHOR: _REFUTATION})
    out = prep.Built()
    await prep.build_anchored(
        rows,
        count=1,
        prepared_for=user_id,
        grader=grader,
        asker=_absent_maia(),
        rng=random.Random(1),
        out=out,
    )
    assert (grader.searches, out.windows, out.rejections, out.exclusions) == (0, [], [], [])


async def test_an_inference_without_an_answer_rejects_nothing(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Maia is there but gives no answer for this position: like a failed search (D-36), the
    # candidate stays for a later run.
    user_id, _ = await ctx.user("tc-excl-noanswer")
    game_ids = [await _own_candidate(ctx, user_id) for _ in range(3)]
    grader = StubGrader({_ANCHOR: _REFUTATION})
    _own_slot(monkeypatch, grader, AskExcept({_ANCHOR: "no_maia"}))
    await prep.prepare_next_session(user_id)
    # Review fix (Phase 285): and the build stops there. Every further candidate would cost a
    # search and build nothing (three candidates, one search).
    assert grader.searches == 1
    for game_id in game_ids:
        assert await _rejection(ctx, game_id, _ANCHOR) is None
        assert (game_id, _ANCHOR) in await _candidates(ctx, user_id)


async def _one_threat(
    board: chess.Board, es_before: float | None, search: object, *, executor: object = None
) -> GradedQuestion | None:
    """The regrade's grading of the one question of a `pool_windows` window: the game's own
    reply as the key, so the anchor stands and the asker is reached. The regrade's board starts
    at the window's snapshot, so its move count is not the game ply."""
    ply = len(board.move_stack)
    return await StubGrader({ply: SEED_UCIS[_POOL_WINDOW_PLY + 1]}).grade(board, es_before)


class _AnswersOnce:
    """A Maia that answers its first inference and raises on every later one."""

    def __init__(self, probs: dict[str, float]) -> None:
        self.probs = probs
        self.calls = 0

    async def __call__(self, fen: str, elo: float) -> dict[str, float] | None:
        self.calls += 1
        if self.calls > 1:
            raise RuntimeError("the ONNX run failed")
        return self.probs


async def test_a_maia_that_starts_to_raise_keeps_what_the_run_has_built(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Review fix (Phase 285): the exception left the build and the window built before it was
    # never stored. Three candidates, two windows wanted: the first builds, the second meets
    # the failure, the third is not searched.
    user_id, _ = await ctx.user("tc-excl-raises")
    for _ in range(3):
        await _own_candidate(ctx, user_id)
    grader = StubGrader({_ANCHOR: _REFUTATION})
    policy = _AnswersOnce({_REFUTATION: 0.9})
    asker = MaiaAsker(policy=policy, is_available=lambda: True)
    _own_slot(monkeypatch, grader, asker)
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")] * 2)
    # Two candidates per batch, so the third one would be a second batch.
    monkeypatch.setattr(prep, "_CANDIDATES_PER_BATCH", 2)
    monkeypatch.setattr(prep.sentry_sdk, "capture_exception", lambda exc: None)
    await prep.prepare_next_session(user_id)
    own = ThreatCheckWindow.prepared_for_user_id == user_id
    assert await count(ctx.test_engine, ThreatCheckWindow, own) == 1
    prepared = (ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "prepared")
    assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 1
    # One failing inference: no further candidate and no further batch reached Maia.
    assert (policy.calls, asker.failures, asker.unanswered) == (2, 1, 1)
    rejected = ThreatCheckAnchorRejection.game_id.in_(ctx.game_ids)
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, rejected) == 0


async def _raises(fen: str, elo: float) -> dict[str, float] | None:
    raise RuntimeError("the ONNX run failed")


async def test_a_raising_maia_ends_the_fill_as_a_failure(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Second review (Phase 285): read as "no answer", it gave the cell up as "supply exhausted"
    # (exit 2) after MAX_BARREN_ROUNDS rounds of searches, with no word about Maia.
    monkeypatch.setattr(prep.sentry_sdk, "capture_exception", lambda exc: None)
    stranger_id, _ = await ctx.user("tc-excl-fill-raises")
    for _ in range(3):
        game_id = await ctx.game(stranger_id, blunder_ply=_ANCHOR, rating=2450)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=_ANCHOR + 1, pv=_REFUTATION)
    stop = fill_pool._Stop()
    lines: list[str] = []
    (report,) = await fill_pool.fill(
        session_maker=_maker(ctx),
        new_grader=lambda: StubGrader({_ANCHOR: _REFUTATION}),
        new_asker=lambda: MaiaAsker(policy=_raises, is_available=lambda: True),
        execute=True,
        cells=[(2400, 2500)],
        target=2,
        workers=1,
        percents=(100.0,),
        rng=random.Random(1),
        stop=stop,
        log=lines.append,
    )
    assert stop.maia_failed == "RuntimeError: the ONNX run failed"
    assert (report.rounds, report.built, report.rejected, report.excluded) == (1, 0, 0, 0)
    assert not report.gave_up and report.searches == 1
    assert any("a Maia inference raised: RuntimeError" in line for line in lines)
    code = fill_pool.exit_code_for([report], execute=True, stop=stop)
    assert code == fill_pool.EXIT_FAILED != fill_pool.EXIT_CELL_SHORT


async def test_a_raising_maia_ends_the_regrade_as_a_failure(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Dry run and executing run: the windows are undecided, and the exit code says why.
    monkeypatch.setattr(regrade_service, "grade_question", _one_threat)
    captured: list[BaseException] = []
    monkeypatch.setattr(prep.sentry_sdk, "capture_exception", captured.append)
    owner_id, _ = await ctx.user("tc-excl-regrade-raises")
    (window_id,) = await pool_windows(ctx, owner_id, 1)
    asker = MaiaAsker(policy=_raises, is_available=lambda: True)
    result = await regrade_window(_maker(ctx), window_id, search=None, write=False, asker=asker)
    assert result.outcome == "undecided" and asker.failures == 1 and len(captured) == 1
    tally = regrade_windows.Tally()
    tally.add(result)
    code = regrade_windows.exit_code_for
    for execute in (False, True):
        assert code(tally, execute=execute, maia_failures=asker.failures) == (
            regrade_windows.EXIT_ERROR
        )
    assert code(tally, execute=False) == regrade_windows.EXIT_OK


async def test_the_downgrade_takes_the_exclusions_with_the_column(ctx: Ctx) -> None:
    # Review fix (Phase 285): the downgrade dropped `rules_version` and kept the rows, so
    # every exclusion became a rejection for good under the older code.
    path = next(Path(fill_pool.PROJECT_ROOT, "alembic", "versions").glob("*_e8b0c2d4f6a1_*.py"))
    spec = importlib.util.spec_from_file_location("migration_285", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    source = inspect_source.getsource(migration.downgrade)
    assert source.index("DELETE_EXCLUSIONS") < source.index("rules_version")
    user_id, _ = await ctx.user("tc-excl-downgrade")
    game_id = await ctx.game(user_id, blunder_ply=_ANCHOR)
    async with _maker(ctx)() as session, session.begin():
        await repo.reject_anchor(session, game_id=game_id, ply=_ANCHOR, by_exclusion=False)
        await repo.reject_anchor(session, game_id=game_id, ply=_ANCHOR + 2, by_exclusion=True)
    mine = ThreatCheckAnchorRejection.game_id == game_id
    async with _maker(ctx)() as session:
        # Rolled back: other tests' exclusions (parallel workers have their own database, a
        # serial run shares none in flight) are not this test's to delete.
        await session.execute(text(migration.DELETE_EXCLUSIONS))
        left = (
            await session.execute(
                select(
                    ThreatCheckAnchorRejection.ply, ThreatCheckAnchorRejection.rules_version
                ).where(mine)
            )
        ).all()
        await session.rollback()
    assert [(ply, version) for ply, version in left] == [(_ANCHOR, None)]


def _must_not_connect(*args: object, **kwargs: object) -> None:
    raise AssertionError("the run opened a database connection")


async def _no_maia() -> bool:
    return False


@pytest.mark.parametrize("argv", [["--db", "dev", "--execute"]])
async def test_the_fill_script_refuses_to_run_without_maia(
    monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> None:
    monkeypatch.setattr(fill_pool, "maia_started", _no_maia)
    monkeypatch.setattr(fill_pool, "create_async_engine", _must_not_connect)
    lines: list[str] = []
    args: argparse.Namespace = fill_pool.parse_args(argv)
    log: Any = lines.append  # the scripts' `_Log` is a class; a list's append stands in
    assert await fill_pool._run(args, log) == fill_pool.EXIT_REFUSED
    assert lines == [fill_pool.MAIA_MISSING]


@pytest.mark.parametrize("argv", [["--db", "dev"], ["--db", "dev", "--execute"]])
async def test_the_regrade_script_refuses_to_run_without_maia(
    monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> None:
    # A dry run too: without Maia it could not say which windows stand.
    monkeypatch.setattr(regrade_windows, "maia_started", _no_maia)
    monkeypatch.setattr(regrade_windows, "create_async_engine", _must_not_connect)
    lines: list[str] = []
    args = regrade_windows.parse_args(argv)
    log: Any = lines.append  # the scripts' `_Log` is a class; a list's append stands in
    assert await regrade_windows._run(args, log) == regrade_windows.EXIT_REFUSED
    assert lines == [fill_pool.MAIA_MISSING]


# ---------------------------------------------------------------------------
# AC-12: no inference inside a transaction
# ---------------------------------------------------------------------------


class _WatchingAsker(AskAll):
    """Looks at the connection pool while it "asks Maia": a connection checked out there would be
    a transaction (or an idle session) held open over an inference."""

    def __init__(self, engine: Any) -> None:
        super().__init__()
        self.engine = engine
        self.checked_out: list[int] = []

    async def decide(
        self,
        board: chess.Board,
        graded: GradedQuestion,
        responder_elo: int | None,
        stored: MaiaPolicy | None = None,
    ) -> Asking:
        self.checked_out.append(self.engine.pool.checkedout())
        return await super().decide(board, graded, responder_elo, stored)


async def test_the_preparation_asks_maia_with_no_connection_held(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await ctx.user("tc-excl-tx")
    await _own_candidate(ctx, user_id)
    asker = _WatchingAsker(ctx.test_engine)
    _own_slot(monkeypatch, StubGrader({_ANCHOR: _REFUTATION}), asker)
    await prep.prepare_next_session(user_id)
    own = ThreatCheckWindow.prepared_for_user_id == user_id
    assert await count(ctx.test_engine, ThreatCheckWindow, own) == 1
    assert asker.checked_out and set(asker.checked_out) == {0}


async def test_the_regrade_asks_maia_with_no_connection_held(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner_id, _ = await ctx.user("tc-excl-tx-regrade")
    (window_id,) = await pool_windows(ctx, owner_id, 1)

    monkeypatch.setattr(regrade_service, "grade_question", _one_threat)
    asker = _WatchingAsker(ctx.test_engine)
    await regrade_window(_maker(ctx), window_id, search=None, write=False, asker=asker)
    assert asker.checked_out and set(asker.checked_out) == {0}


# ---------------------------------------------------------------------------
# The operator scripts refuse a database that is behind this checkout's migrations
# ---------------------------------------------------------------------------


async def test_a_database_behind_the_checkouts_migrations_is_refused(ctx: Ctx) -> None:
    # Found by a dry regrade against prod before the deploy: every window raised an error on
    # the missing column and the run ended with exit 0.
    head, known = fill_pool.checkout_migrations()
    assert head is not None and head in known
    # The test database is at the head.
    assert await fill_pool.schema_behind(_maker(ctx)) is None
    # A checkout one migration further: the database is behind it.
    behind = await fill_pool.schema_behind(_maker(ctx), lambda: ("f" * 12, known | {"f" * 12}))
    assert behind is not None and head in behind and "Nothing was written" in behind
    # A checkout that does not know the database's revision is older than the app: not this
    # check's business (`newer_rules_in_db` refuses when the rules are newer too).
    assert (
        await fill_pool.schema_behind(_maker(ctx), lambda: ("a" * 12, frozenset({"a" * 12})))
        is None
    )


class _NoRevision:
    """A session maker of a database whose `alembic_version` is empty."""

    def __call__(self) -> _NoRevision:
        return self

    async def __aenter__(self) -> _NoRevision:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def execute(self, statement: object) -> _NoRevision:
        return self

    def scalar_one_or_none(self) -> None:
        return None


async def test_a_database_without_a_migration_revision_is_refused() -> None:
    maker: Any = _NoRevision()
    assert await fill_pool.schema_behind(maker) is not None


@pytest.mark.parametrize("script", [fill_pool, regrade_windows])
async def test_both_scripts_check_the_migrations_before_they_read(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch, script: Any
) -> None:
    async def started() -> bool:
        return True

    async def behind(session_maker: object) -> str:
        return "the database is at migration x"

    async def must_not_read(*args: object, **kwargs: object) -> None:
        raise AssertionError("the run read the database past the migration check")

    monkeypatch.setattr(script, "maia_started", started)
    monkeypatch.setattr(script, "schema_behind", behind)
    monkeypatch.setattr(script, "newer_rules_in_db", must_not_read)
    monkeypatch.setattr(
        script,
        "db_url_for_target",
        lambda target: str(ctx.test_engine.url.render_as_string(hide_password=False)),
    )
    lines: list[str] = []
    args = script.parse_args(["--db", "dev"])
    assert await script._run(args, lines.append) == fill_pool.EXIT_REFUSED
    assert lines[-1] == "the database is at migration x"
