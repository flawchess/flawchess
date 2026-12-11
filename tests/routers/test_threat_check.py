"""Threat Check API: sessions, answers, grading, solution and preparation (Phase 273).

AC-6 one session ahead, AC-7 origin mix and pool, AC-8 grading and scoring, AC-9 the key stays on
the server, AC-10 beta only. Windows are seeded directly from the Blunder Check seed game, so no
engine runs; preparation runs with a stub grader. Background scheduling is replaced by a recorder.
"""

from __future__ import annotations

import asyncio
import datetime
import random
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import chess
import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.dev_clock import dev_now_utc
from app.main import app
from app.models.game_flaw import GameFlaw
from app.models.threat_check import (
    ThreatCheckAnchorRejection,
    ThreatCheckSession,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
)
from app.repositories import threat_check_repository as repo
from app.services import threat_check_prep as prep
from app.services.tactic_detector import TacticMotifInt
from app.services.threat_check_rules import (
    ANSWER_GRACE_MS,
    MOVE_ANIMATION_MS,
    NO_THREAT_POINTS,
    SMALLER_THREAT_POINTS,
    QUESTION_SECONDS,
    THREAT_CHECK_SESSION_WINDOWS,
    THREAT_POINTS,
    UNCLEAR_POINTS,
)
from app.services.threat_check_windows import SlotPlan
from app.services import threat_check_service, threat_overlay, threat_search
from app.services.engine import PvLine
from app.services.threat_grader import GradedLine, LineKind, ThreatVerdict
from app.services.threat_search import GradedQuestion
from tests.blunder_check_seed import (
    SeedBlunder,
    delete_games,
    flat_evals,
    register_user,
    seed_judged_game,
    with_user_blunder,
)
from tests.threat_check_seed import (
    SEED_UCIS,
    SeedQuestion,
    delete_threat_check_rows,
    insert_windows,
    new_window,
    null_moves,
    set_refutation_pv,
)

_T0 = datetime.datetime(2026, 12, 4, 12, 0, tzinfo=datetime.timezone.utc)
_BASE = "/api/threat-check/sessions"
_SEED_ROWS = 61
_BLUNDER_DROP_CP = 600
# Keys that would leak the answer key before an answer (AC-9).
_KEY_FIELDS = {"verdict", "key_ucis", "lines", "accepted", "moves", "arrow_line"}


class _Clock:
    def __init__(self) -> None:
        self.now = _T0

    def advance(self, seconds: float) -> None:
        self.now += datetime.timedelta(seconds=seconds)


@pytest.fixture
def clock() -> Iterator[_Clock]:
    c = _Clock()
    app.dependency_overrides[dev_now_utc] = lambda: c.now
    yield c
    app.dependency_overrides.pop(dev_now_utc, None)


@dataclass
class _Scheduled:
    preparations: list[int] = field(default_factory=list)
    refills: list[int] = field(default_factory=list)


@pytest.fixture(autouse=True)
def scheduled(monkeypatch: pytest.MonkeyPatch) -> _Scheduled:
    """No background task runs in these tests; the calls are recorded instead."""
    rec = _Scheduled()
    monkeypatch.setattr(prep, "schedule_preparation", rec.preparations.append)
    monkeypatch.setattr(prep, "schedule_pool_refill", lambda uid, level: rec.refills.append(uid))
    return rec


@dataclass
class _Ctx:
    test_engine: Any
    user_ids: list[int] = field(default_factory=list)
    game_ids: list[int] = field(default_factory=list)

    async def user(self, prefix: str, *, beta: bool = True, guest: bool = False) -> tuple[int, str]:
        user_id, token = await register_user(
            prefix, beta=beta, guest=guest, test_engine=self.test_engine
        )
        self.user_ids.append(user_id)
        return user_id, token

    async def game(
        self, owner_id: int, *, blunder_ply: int | None = None, rating: int = 1500
    ) -> int:
        evals = flat_evals(_SEED_ROWS, 0)
        blunders: list[SeedBlunder] = []
        if blunder_ply is not None:
            evals = with_user_blunder(evals, blunder_ply, _BLUNDER_DROP_CP)
            blunders = [SeedBlunder(ply=blunder_ply)]
        game_id = await seed_judged_game(
            self.test_engine,
            user_id=owner_id,
            evals_cp=evals,
            blunders=blunders,
            white_rating=rating,
            black_rating=rating,
        )
        self.game_ids.append(game_id)
        return game_id


@pytest_asyncio.fixture
async def ctx(test_engine) -> AsyncIterator[_Ctx]:
    c = _Ctx(test_engine=test_engine)
    try:
        yield c
    finally:
        await delete_threat_check_rows(test_engine, user_ids=c.user_ids, game_ids=c.game_ids)
        await delete_games(test_engine, c.game_ids)


def _client(token: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _open_session(
    ctx: _Ctx,
    user_id: int,
    specs: Sequence[tuple[Sequence[int], Sequence[SeedQuestion]]],
    *,
    is_own: bool = True,
    blunder_ply: int | None = None,
) -> int:
    """One window per spec (question plies, questions) in an open session, served as own or as a
    foreign window; returns the session id. `blunder_ply` gives the game a flaw row there."""
    game_id = await ctx.game(user_id, blunder_ply=blunder_ply)
    window_ids = await insert_windows(
        ctx.test_engine,
        [
            new_window(game_id=game_id, question_plies=plies, questions=qs, prepared_for=user_id)
            for plies, qs in specs
        ],
    )
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        available = [w for w in await repo.own_prepared_windows(session, user_id=user_id)]
        by_id = {w.window_id: w for w in available}
        header = await repo.insert_session(
            session,
            user_id=user_id,
            status="open",
            windows=[(by_id[wid], is_own) for wid in window_ids],
            now_utc=_T0,
        )
        return header.id


async def _begin(client: httpx.AsyncClient, session_id: int, position: int = 0) -> dict[str, Any]:
    start = await client.post(f"{_BASE}/{session_id}/windows/{position}/start")
    assert start.status_code == 200, start.text
    begin = await client.post(f"{_BASE}/{session_id}/windows/{position}/begin")
    assert begin.status_code == 200, begin.text
    return begin.json()


async def _answer(
    client: httpx.AsyncClient,
    session_id: int,
    idx: int,
    kind: str,
    arrow: str | None = None,
    position: int = 0,
) -> httpx.Response:
    return await client.post(
        f"{_BASE}/{session_id}/windows/{position}/answers",
        json={"question_idx": idx, "kind": kind, "arrow_uci": arrow, "client_elapsed_ms": 1500},
    )


def _keys(payload: Any) -> set[str]:
    """Every key anywhere in a JSON payload."""
    if isinstance(payload, dict):
        return set(payload) | {k for v in payload.values() for k in _keys(v)}
    if isinstance(payload, list):
        return {k for item in payload for k in _keys(item)}
    return set()


def _anim(moves: int) -> float:
    return moves * MOVE_ANIMATION_MS / 1000


_Q_THREAT = SeedQuestion("threat")
_Q_NONE = SeedQuestion("none")
_Q_UNCLEAR = SeedQuestion("unclear")


# ---------------------------------------------------------------------------
# AC-10: beta only
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_non_beta_user_is_refused(ctx: _Ctx) -> None:
    _, token = await ctx.user("tc-nobeta", beta=False)
    async with _client(token) as client:
        assert (await client.post(_BASE)).status_code == 403
        assert (await client.get(f"{_BASE}/open")).status_code == 403
        assert (await client.get(f"{_BASE}/1/windows/0/solution")).status_code == 403


# ---------------------------------------------------------------------------
# AC-8: grading and scoring, AC-9: the key stays on the server
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_correct_answers_walk_the_window_and_never_leak_the_key(
    ctx: _Ctx, clock: _Clock
) -> None:
    user_id, token = await ctx.user("tc-walk")
    plies = [20, 22, 24]
    session_id = await _open_session(ctx, user_id, [(plies, [_Q_NONE, _Q_UNCLEAR, _Q_THREAT])])
    async with _client(token) as client:
        start = (await client.post(f"{_BASE}/{session_id}/windows/0/start")).json()
        assert start["awaiting_ready"] is True and start["prompt"] is None
        begun = (await client.post(f"{_BASE}/{session_id}/windows/0/begin")).json()
        assert not _keys(begun) & _KEY_FIELDS
        prompt = begun["prompt"]
        assert prompt["question_idx"] == 1
        assert prompt["path_ucis"] == SEED_UCIS[19:20]
        # The open question's key is refused (AC-9).
        refused = await client.get(f"{_BASE}/{session_id}/windows/0/solution")
        assert refused.status_code == 409
        clock.advance(_anim(1) + 2)
        first = await _answer(client, session_id, 1, "no_threat")
        body = first.json()
        assert body["result"] == "correct_none" and body["points_awarded"] == NO_THREAT_POINTS
        assert not _keys(body) & _KEY_FIELDS
        assert body["next_prompt"]["path_ucis"] == SEED_UCIS[19:22]
        clock.advance(_anim(2) + 2)
        near = null_moves(22)[0]
        second = (await _answer(client, session_id, 2, "arrow", near)).json()
        assert second["result"] == "accepted_unclear"
        assert second["points_awarded"] == UNCLEAR_POINTS
        clock.advance(_anim(2) + 2)
        third = (await _answer(client, session_id, 3, "arrow", null_moves(24)[0])).json()
        assert third["result"] == "caught" and third["points_awarded"] == THREAT_POINTS
        assert third["window_ended"] is True and third["outcome"] == "cleared"
        assert third["window_points"] == NO_THREAT_POINTS + UNCLEAR_POINTS + THREAT_POINTS
        solution = (await client.get(f"{_BASE}/{session_id}/windows/0/solution")).json()
        assert [q["verdict"] for q in solution["questions"]] == ["none", "unclear", "threat"]
        assert solution["is_own"] is True
        assert solution["played_uci"] == SEED_UCIS[24]
        # D-40: Analyze opens the game at the question on screen, each with its own game ply
        # (the last one is the position before the blunder).
        assert solution["game_id"] is not None
        assert [q["ply"] for q in solution["questions"]] == [20, 22, 24]


@pytest.mark.asyncio
async def test_foreign_solution_names_the_game_and_its_moves_without_a_cost(
    ctx: _Ctx, clock: _Clock
) -> None:
    # D-40, D-42 (UAT): a foreign window opens its game too and shows what was played there.
    user_id, token = await ctx.user("tc-foreign-solution")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_NONE, _Q_THREAT])], is_own=False)
    async with _client(token) as client:
        await _begin(client, session_id)
        clock.advance(2)
        await _answer(client, session_id, 1, "no_threat")
        clock.advance(_anim(2) + 2)
        missed = (await _answer(client, session_id, 2, "no_threat")).json()
        assert missed["outcome"] == "missed"
        solution = (await client.get(f"{_BASE}/{session_id}/windows/0/solution")).json()
        assert solution["is_own"] is False
        assert solution["game_id"] is not None
        assert [q["ply"] for q in solution["questions"]] == [20, 22]
        assert solution["played_uci"] == SEED_UCIS[22]
        assert solution["refutation_uci"] == SEED_UCIS[23]
        assert solution["played_cost"] is None


@pytest.mark.asyncio
async def test_window_ended_early_analyzes_its_last_question(ctx: _Ctx, clock: _Clock) -> None:
    user_id, token = await ctx.user("tc-early-end")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_THREAT, _Q_THREAT])])
    async with _client(token) as client:
        await _begin(client, session_id)
        clock.advance(2)
        await _answer(client, session_id, 1, "no_threat")
        solution = (await client.get(f"{_BASE}/{session_id}/windows/0/solution")).json()
        assert [q["ply"] for q in solution["questions"]] == [20]
        # The anchor was not reached: nothing of the game's own continuation is shown.
        assert solution["played_uci"] is None and solution["refutation_uci"] is None
        assert solution["game_flaw"] is None


@pytest.mark.asyncio
async def test_anchor_solution_carries_the_game_blunder_as_a_flaw(ctx: _Ctx, clock: _Clock) -> None:
    # UAT: the avatar names what the game blunder allowed, as Blunder Check does.
    user_id, token = await ctx.user("tc-game-flaw")
    session_id = await _open_session(
        ctx, user_id, [([20, 22], [_Q_NONE, _Q_THREAT])], blunder_ply=22
    )
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(GameFlaw)
            .where(GameFlaw.game_id == ctx.game_ids[-1], GameFlaw.ply == 22)
            .values(
                allowed_tactic_motif=int(TacticMotifInt.FORK),
                allowed_tactic_confidence=90,
                allowed_tactic_depth=0,
            )
        )
    async with _client(token) as client:
        await _begin(client, session_id)
        clock.advance(2)
        await _answer(client, session_id, 1, "no_threat")
        clock.advance(_anim(2) + 2)
        await _answer(client, session_id, 2, "no_threat")
        solution = (await client.get(f"{_BASE}/{session_id}/windows/0/solution")).json()
        assert solution["played_uci"] == SEED_UCIS[22]
        assert solution["game_flaw"]["allowed_tactic"] == {"motif": "fork", "depth": 0}
        assert solution["game_flaw"]["missed_tactic"] is None


@pytest.mark.asyncio
async def test_any_accepted_arrow_of_a_multi_answer_threat(ctx: _Ctx, clock: _Clock) -> None:
    user_id, token = await ctx.user("tc-multi")
    session_id = await _open_session(ctx, user_id, [([20], [SeedQuestion("threat", 2)])])
    async with _client(token) as client:
        await _begin(client, session_id)
        clock.advance(2)
        second_key = null_moves(20)[1]
        body = (await _answer(client, session_id, 1, "arrow", second_key)).json()
        assert body["result"] == "caught"


@pytest.mark.asyncio
async def test_an_arrow_on_a_smaller_threat_scores_one_point_and_the_window_goes_on(
    ctx: _Ctx, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-70: the drill asks for the biggest threat. A smaller one drawn instead is a real threat
    seen: one point, no search of the arrow (it is a graded line), and the next question comes."""
    searched: list[str] = []

    async def _no_search(*args: object, **kwargs: object) -> None:
        searched.append("search")

    monkeypatch.setattr(threat_check_service, "search_arrow_line", _no_search)
    user_id, token = await ctx.user("tc-smaller")
    question = SeedQuestion("threat", key_count=1, smaller_count=1)
    session_id = await _open_session(ctx, user_id, [([20, 22], [question, _Q_THREAT])])
    async with _client(token) as client:
        await _begin(client, session_id)
        clock.advance(2)
        smaller = null_moves(20)[1]
        body = (await _answer(client, session_id, 1, "arrow", smaller)).json()
        assert body["result"] == "smaller_threat"
        assert body["points_awarded"] == SMALLER_THREAT_POINTS
        assert body["window_ended"] is False and body["outcome"] is None
        assert body["next_prompt"]["question_idx"] == 2
        assert searched == []
        clock.advance(2)
        last = (await _answer(client, session_id, 2, "arrow", null_moves(22)[0])).json()
        assert last["result"] == "caught" and last["outcome"] == "cleared"
        finished = (await client.post(f"{_BASE}/{session_id}/finish")).json()
        assert finished["session_points"] == SMALLER_THREAT_POINTS + THREAT_POINTS
        assert finished["points_possible"] == 2 * THREAT_POINTS
        solution = (await client.get(f"{_BASE}/{session_id}/windows/0/solution")).json()
        first = solution["questions"][0]
        assert (first["result"], first["points_awarded"]) == (
            "smaller_threat",
            SMALLER_THREAT_POINTS,
        )
        # The key stays the biggest threat; the smaller one is a line flagged as such.
        assert smaller not in first["key_ucis"]
        assert [line["smaller"] for line in first["lines"]] == [False, True]


@pytest.mark.asyncio
async def test_unclear_accepts_no_threat(ctx: _Ctx, clock: _Clock) -> None:
    user_id, token = await ctx.user("tc-unclear")
    session_id = await _open_session(ctx, user_id, [([20], [_Q_UNCLEAR])])
    async with _client(token) as client:
        await _begin(client, session_id)
        body = (await _answer(client, session_id, 1, "no_threat")).json()
        assert body["result"] == "accepted_unclear" and body["points_awarded"] == UNCLEAR_POINTS


class _OwnLineSearch:
    """Stub of the restricted search of a drawn move (D-48): a line of the given kind, counted."""

    def __init__(self, kind: LineKind | None) -> None:
        self.kind = kind
        self.calls: list[str] = []

    async def __call__(
        self, board: chess.Board, es_before: float, arrow_uci: str
    ) -> GradedLine | None:
        self.calls.append(arrow_uci)
        if self.kind is None:
            return None
        return GradedLine(
            move=arrow_uci,
            pv=(arrow_uci,),
            es_after=es_before - 0.2,
            gain=0.2,
            material=3,
            mate_ply=None,
            win_depth=3,
            kind=self.kind,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "own_kind", "expected", "points"),
    [
        (_Q_THREAT, "threat", "caught", THREAT_POINTS),
        (_Q_THREAT, "near", "wrong_arrow", 0),
        (_Q_THREAT, None, "wrong_arrow", 0),
        (_Q_UNCLEAR, "threat", "accepted_unclear", UNCLEAR_POINTS),
        (_Q_UNCLEAR, "quiet", "false_alarm", 0),
        (_Q_NONE, "near", "accepted_unclear", 1),
        (_Q_NONE, "quiet", "false_alarm", 0),
    ],
)
async def test_arrow_outside_the_key_is_graded_by_its_own_line(
    ctx: _Ctx,
    clock: _Clock,
    monkeypatch: pytest.MonkeyPatch,
    question: SeedQuestion,
    own_kind: LineKind | None,
    expected: str,
    points: int,
) -> None:
    """D-48: a qualifying move below the key's MultiPV lines was graded a wrong arrow."""
    search = _OwnLineSearch(own_kind)
    monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
    user_id, token = await ctx.user("tc-own-line")
    session_id = await _open_session(ctx, user_id, [([20], [question])])
    async with _client(token) as client:
        await _begin(client, session_id)
        arrow = null_moves(20)[-1]
        body = (await _answer(client, session_id, 1, "arrow", arrow)).json()
        assert body["result"] == expected and body["points_awarded"] == points
        assert search.calls == [arrow]
        solution = (await client.get(f"{_BASE}/{session_id}/windows/0/solution")).json()
        shown = solution["questions"][0]
        # The drawn move is named as a threat only when it was a catch; the answer's search is
        # reused, never repeated, unless it failed.
        assert (arrow in shown["key_ucis"]) is (expected == "caught")
        assert (shown["arrow_line"] is not None) is (own_kind is not None)
        assert len(search.calls) == (2 if own_kind is None else 1)


@pytest.mark.asyncio
async def test_keyed_arrow_and_no_threat_spend_no_search(
    ctx: _Ctx, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    search = _OwnLineSearch("threat")
    monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
    user_id, token = await ctx.user("tc-no-search")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_THREAT, _Q_THREAT])])
    async with _client(token) as client:
        await _begin(client, session_id)
        first = (await _answer(client, session_id, 1, "arrow", null_moves(20)[0])).json()
        assert first["result"] == "caught"
        clock.advance(_anim(2) + 1)
        second = (await _answer(client, session_id, 2, "no_threat")).json()
        assert second["result"] == "missed"
        assert search.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "kind", "arrow_index", "expected"),
    [
        (_Q_THREAT, "no_threat", None, "missed"),
        (_Q_THREAT, "arrow", -1, "wrong_arrow"),
        (_Q_NONE, "arrow", 0, "false_alarm"),
        (_Q_UNCLEAR, "arrow", -1, "false_alarm"),
        (_Q_NONE, "timeout", None, "timeout"),
    ],
)
async def test_wrong_answers_end_the_window_and_unreached_points_stay_possible(
    ctx: _Ctx,
    clock: _Clock,
    question: SeedQuestion,
    kind: str,
    arrow_index: int | None,
    expected: str,
) -> None:
    user_id, token = await ctx.user("tc-wrong")
    session_id = await _open_session(ctx, user_id, [([20, 22], [question, _Q_THREAT])])
    async with _client(token) as client:
        await _begin(client, session_id)
        arrow = None if arrow_index is None else null_moves(20)[arrow_index]
        body = (await _answer(client, session_id, 1, kind, arrow)).json()
        assert body["result"] == expected
        assert body["points_awarded"] == 0
        assert body["window_ended"] is True and body["outcome"] == expected
        assert body["next_prompt"] is None
        finished = (await client.post(f"{_BASE}/{session_id}/finish")).json()
        first_points = THREAT_POINTS if question.verdict == "threat" else 1
        assert finished["points_possible"] == first_points + THREAT_POINTS
        assert finished["score_pct"] == 0.0


@pytest.mark.asyncio
async def test_late_answer_is_a_timeout(ctx: _Ctx, clock: _Clock) -> None:
    user_id, token = await ctx.user("tc-late")
    session_id = await _open_session(ctx, user_id, [([20], [_Q_NONE])])
    async with _client(token) as client:
        await _begin(client, session_id)
        clock.advance(_anim(1) + QUESTION_SECONDS + ANSWER_GRACE_MS / 1000 + 1)
        body = (await _answer(client, session_id, 1, "no_threat")).json()
        assert body["result"] == "timeout"


@pytest.mark.asyncio
async def test_reload_settles_an_expired_question(ctx: _Ctx, clock: _Clock) -> None:
    user_id, token = await ctx.user("tc-reload")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_NONE, _Q_NONE])])
    async with _client(token) as client:
        await _begin(client, session_id)
        clock.advance(60)
        start = (await client.post(f"{_BASE}/{session_id}/windows/0/start")).json()
        assert start["outcome"] == "timeout" and start["prompt"] is None
        assert [a["result"] for a in start["answered"]] == ["timeout"]


@pytest.mark.asyncio
async def test_illegal_arrow_and_double_submit(ctx: _Ctx, clock: _Clock) -> None:
    user_id, token = await ctx.user("tc-illegal")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_NONE, _Q_NONE])])
    async with _client(token) as client:
        await _begin(client, session_id)
        assert (await _answer(client, session_id, 1, "arrow", "a1a8")).status_code == 422
        assert (await _answer(client, session_id, 1, "no_threat")).status_code == 200
        assert (await _answer(client, session_id, 1, "no_threat")).status_code == 409


@pytest.mark.asyncio
async def test_other_users_session_is_not_found(ctx: _Ctx) -> None:
    owner_id, _ = await ctx.user("tc-owner")
    _, intruder_token = await ctx.user("tc-intruder")
    session_id = await _open_session(ctx, owner_id, [([20], [_Q_NONE])])
    async with _client(intruder_token) as client:
        assert (await client.post(f"{_BASE}/{session_id}/windows/0/start")).status_code == 404


# ---------------------------------------------------------------------------
# AC-6: one session ahead
# ---------------------------------------------------------------------------


class _StubGrader:
    """Threat at the anchor plies with the stored refutation as key, none elsewhere."""

    def __init__(self, threats: dict[int, str]) -> None:
        self.threats = threats
        self.searches = 0
        self.failed_searches = 0

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
        self.searches += 1
        ply = len(board.move_stack)
        key = self.threats.get(ply)
        verdict = ThreatVerdict(
            verdict="threat" if key else "none", moves=(key,) if key else (), lines=()
        )
        return GradedQuestion(es_before=0.5 if es_before is None else es_before, verdict=verdict)


async def _count(test_engine, model: Any, *conditions: Any) -> int:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        stmt = select(func.count()).select_from(model).where(*conditions)
        return int((await session.execute(stmt)).scalar_one())


@pytest.mark.asyncio
async def test_finish_prepares_exactly_one_further_session(
    ctx: _Ctx, clock: _Clock, scheduled: _Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, token = await ctx.user("tc-ahead")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(3):
        game_id = await ctx.game(user_id, blunder_ply=anchor)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    monkeypatch.setattr(prep, "new_grader", lambda: _StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "new_rng", lambda: random.Random(1))
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng: [SlotPlan("own", "anchored")] * 2)
    monkeypatch.setattr(prep, "refill_pool", _no_refill)
    session_id = await _open_session(ctx, user_id, [([20], [_Q_NONE])])
    own_windows = (ThreatCheckWindow.prepared_for_user_id == user_id,)
    before = await _count(ctx.test_engine, ThreatCheckWindow, *own_windows)
    async with _client(token) as client:
        await _begin(client, session_id)
        await _answer(client, session_id, 1, "no_threat")
        # A user who never finishes has nothing prepared.
        assert scheduled.preparations == []
        assert (await client.post(f"{_BASE}/{session_id}/finish")).status_code == 200
        assert (await client.post(f"{_BASE}/{session_id}/finish")).status_code == 200
    assert scheduled.preparations == [user_id]
    stats = await prep.prepare_next_session(user_id)
    assert stats is not None and stats.windows >= 2
    assert await _count(ctx.test_engine, ThreatCheckWindow, *own_windows) == before + 2
    prepared = (ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "prepared")
    assert await _count(ctx.test_engine, ThreatCheckSession, *prepared) == 1
    # A second run prepares nothing more.
    assert await prep.prepare_next_session(user_id) is None
    async with _client(token) as client:
        started = (await client.post(_BASE)).json()
    assert started["window_count"] == 2
    assert await _count(ctx.test_engine, ThreatCheckSession, *prepared) == 0


class _DeadEngineGrader:
    """Every search fails, as when no engine is running."""

    def __init__(self) -> None:
        self.searches = 0
        self.failed_searches = 0

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
        self.searches += 1
        self.failed_searches += 1
        return None


@pytest.mark.asyncio
async def test_failed_search_does_not_reject_the_anchor(
    ctx: _Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A search that returns nothing is no verdict: the candidate stays for a later run (D-36).
    user_id, _ = await ctx.user("tc-dead-engine")
    game_id = await ctx.game(user_id, blunder_ply=30)
    grader = _DeadEngineGrader()
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "refill_pool", _no_refill)
    await prep.prepare_next_session(user_id)
    assert grader.searches == 1
    rejected = (ThreatCheckAnchorRejection.game_id == game_id,)
    assert await _count(ctx.test_engine, ThreatCheckAnchorRejection, *rejected) == 0


@pytest.mark.asyncio
async def test_unconfirmed_own_anchor_is_rejected_once(
    ctx: _Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await ctx.user("tc-reject")
    await ctx.game(user_id, blunder_ply=30)
    grader = _StubGrader({})
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "refill_pool", _no_refill)
    await prep.prepare_next_session(user_id)
    assert grader.searches == 1
    grader.searches = 0
    await prep.prepare_next_session(user_id)
    assert grader.searches == 0


async def _no_refill(**_: Any) -> None:
    return None


# ---------------------------------------------------------------------------
# AC-7: origin mix, first session, guests, pool refill
# ---------------------------------------------------------------------------


async def _pool_windows(ctx: _Ctx, owner_id: int, count: int, *, elo: int = 1500) -> list[int]:
    game_id = await ctx.game(owner_id, rating=elo)
    return await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=game_id,
                question_plies=[20 + 2 * i],
                questions=[_Q_THREAT],
                prepared_for=None,
                responder_elo=elo,
            )
            for i in range(count)
        ],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("guest", [False, True])
async def test_first_session_comes_from_the_pool(ctx: _Ctx, guest: bool) -> None:
    stranger_id, _ = await ctx.user("tc-stranger")
    pool_ids = set(await _pool_windows(ctx, stranger_id, THREAT_CHECK_SESSION_WINDOWS))
    user_id, token = await ctx.user("tc-first", guest=guest)
    async with _client(token) as client:
        response = await client.post(_BASE)
    assert response.status_code == 200, response.text
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        served = (
            (
                await session.execute(
                    select(ThreatCheckSessionWindow).where(
                        ThreatCheckSessionWindow.user_id == user_id
                    )
                )
            )
            .scalars()
            .all()
        )
    assert served and all(not row.is_own for row in served)
    # Leaked pool rows of other tests may join the draw, so membership is not asserted.
    assert len(served) <= THREAT_CHECK_SESSION_WINDOWS
    assert pool_ids


@pytest.mark.asyncio
async def test_origin_mix_own_and_pool(ctx: _Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-stranger2")
    user_id, _ = await ctx.user("tc-mix")
    await _pool_windows(ctx, stranger_id, 4, elo=2590)
    own_game = await ctx.game(user_id)
    own_ids = await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=own_game, question_plies=[20], questions=[_Q_THREAT], prepared_for=user_id
            )
        ],
    )
    plan = [
        SlotPlan("own", "anchored"),
        SlotPlan("foreign", "anchored"),
        SlotPlan("own", "anchored"),  # no own supply left: served from the pool
    ]
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        picked = await prep.compose_windows(session, user_id=user_id, plan=plan, level=2590)
    assert [is_own for _, is_own in picked] == [True, False, False]
    assert picked[0][0].window_id == own_ids[0]


@pytest.mark.asyncio
async def test_foreign_slot_without_pool_supply_takes_an_own_window(ctx: _Ctx) -> None:
    # D-64. UAT: a thin band gave a session of one window, though own windows could fill it.
    user_id, _ = await ctx.user("tc-thin-band")
    own_game = await ctx.game(user_id)
    own_ids = await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=own_game,
                question_plies=[20 + 2 * i],
                questions=[_Q_THREAT],
                prepared_for=user_id,
            )
            for i in range(2)
        ],
    )
    plan = [SlotPlan("foreign", "anchored"), SlotPlan("own", "anchored")]
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        # A band no test seeds a pool window in.
        picked = await prep.compose_windows(session, user_id=user_id, plan=plan, level=3400)
    assert [(w.window_id, is_own) for w, is_own in picked] == [(i, True) for i in own_ids]


@pytest.mark.asyncio
async def test_preparation_builds_own_windows_for_slots_the_pool_cannot_fill(
    ctx: _Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # D-64: two foreign slots and an empty band, so both windows come from the trainer's games.
    user_id, token = await ctx.user("tc-own-fill")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(3):
        game_id = await ctx.game(user_id, blunder_ply=anchor, rating=3400)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    monkeypatch.setattr(prep, "new_grader", lambda: _StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng: [SlotPlan("foreign", "anchored")] * 2)
    monkeypatch.setattr(prep, "refill_pool", _no_refill)
    stats = await prep.prepare_next_session(user_id)
    assert stats is not None and stats.windows == 2
    async with _client(token) as client:
        started = (await client.post(_BASE)).json()
    assert started["window_count"] == 2


@pytest.mark.asyncio
async def test_no_window_is_served_twice_and_a_short_supply_is_prepared(
    ctx: _Ctx, clock: _Clock, scheduled: _Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    stranger_id, _ = await ctx.user("tc-stranger3")
    user_id, token = await ctx.user("tc-twice")
    await _pool_windows(ctx, stranger_id, 1, elo=2600)
    monkeypatch.setattr(prep, "refill_pool", _no_refill)
    async with _client(token) as client:
        # D-64: one pool window is short of a session, so nothing is served as it stands; the
        # preparation (no own games here, so the pool window alone) leaves a prepared session.
        assert (await client.post(_BASE)).status_code == 409
        assert scheduled.preparations == [user_id]
        await prep.prepare_next_session(user_id)
        first = (await client.post(_BASE)).json()
        assert first["window_count"] == 1
        session_id = first["session_id"]
        for position in range(first["window_count"]):
            begun = await _begin(client, session_id, position)
            await _answer(
                client, session_id, begun["prompt"]["question_idx"], "timeout", position=position
            )
        assert (await client.post(f"{_BASE}/{session_id}/finish")).status_code == 200
        # The only pool window was served: the next start finds nothing and prepares again.
        assert (await client.post(_BASE)).status_code == 409
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        served = (
            (
                await session.execute(
                    select(ThreatCheckSessionWindow.window_id).where(
                        ThreatCheckSessionWindow.user_id == user_id
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(served) == len(set(served)) == first["window_count"]
    # The short first start, the finish (D-13) and the empty second start.
    assert scheduled.preparations == [user_id] * 3
    assert scheduled.refills == []


@pytest.mark.asyncio
async def test_pool_refill_builds_foreign_windows_in_the_band(
    ctx: _Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    stranger_id, _ = await ctx.user("tc-stranger4")
    user_id, _ = await ctx.user("tc-refill")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(3):
        game_id = await ctx.game(stranger_id, blunder_ply=anchor, rating=2600)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    monkeypatch.setattr(prep, "new_grader", lambda: _StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "POOL_SAMPLE_PERCENTS", (100.0,))
    stats = prep.PrepStats()
    await prep.refill_pool(user_id=user_id, level=2600, need={"anchored": 2}, stats=stats)
    assert stats.by_kind["anchored"] >= 2
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        in_band = await repo.count_pool_in_band(
            session, user_id=user_id, level=2600, band=150, kind="anchored"
        )
    assert in_band >= 2


# ---------------------------------------------------------------------------
# D-68: the analysis board's threat arrows (SEED-261208-r4k), AC-15
# ---------------------------------------------------------------------------

_THREATS = "/api/threat-check/position-threats"
# White to move, Black's rook hits the undefended knight on d4 (see test_threat_overlay.py).
_HANGING_KNIGHT = "3r2k1/5ppp/8/8/3N4/7P/5PP1/6K1 w - - 0 1"


async def _flat_search(board: chess.Board, multipv: int) -> Sequence[PvLine]:
    return [PvLine(cp=0, mate=None, pv=(m.uci(),)) for m in list(board.legal_moves)[:multipv]]


async def _no_search(board: chess.Board, multipv: int) -> None:
    return None


@pytest.fixture
def overlay_cache() -> Iterator[None]:
    threat_overlay.clear_cache()
    yield
    threat_overlay.clear_cache()


@pytest.mark.asyncio
async def test_position_threats_is_beta_only(ctx: _Ctx) -> None:
    _, token = await ctx.user("tc-ov-nobeta", beta=False)
    async with _client(token) as client:
        response = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_position_threats_draws_the_hanging_piece(
    ctx: _Ctx, monkeypatch: pytest.MonkeyPatch, overlay_cache: None
) -> None:
    monkeypatch.setattr(threat_search, "shared_pool_search", _flat_search)
    _, token = await ctx.user("tc-ov")
    async with _client(token) as client:
        response = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
    assert response.status_code == 200
    body = response.json()
    assert body["fen"] == _HANGING_KNIGHT
    assert body["threats"] == ["d8d4"]
    assert body["smaller"] == []


@pytest.mark.asyncio
async def test_position_threats_refuses_a_bad_fen_and_reports_engine_failure(
    ctx: _Ctx, monkeypatch: pytest.MonkeyPatch, overlay_cache: None
) -> None:
    monkeypatch.setattr(threat_search, "shared_pool_search", _no_search)
    _, token = await ctx.user("tc-ov-bad")
    async with _client(token) as client:
        junk = await client.get(_THREATS, params={"fen": "not a fen"})
        # Two white kings: parses, but is no legal position.
        invalid = await client.get(_THREATS, params={"fen": "6k1/8/8/8/8/8/8/K5K1 w - - 0 1"})
        failed = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
    assert junk.status_code == 422
    assert invalid.status_code == 422
    assert failed.status_code == 503


# ---------------------------------------------------------------------------
# Review fixes at the phase close (2026-12-11): races, the lapsed prompt, AC-9 by inference
# ---------------------------------------------------------------------------

_DAY_S = 86_400.0
_INT4_MAX_DAYS = 26  # 2**31 ms is 24.9 days


@pytest.mark.asyncio
async def test_question_left_open_for_weeks_settles_as_a_timeout(ctx: _Ctx, clock: _Clock) -> None:
    """The elapsed time overflowed its int4 column: the window could never be read again and the
    session never finished."""
    user_id, token = await ctx.user("tc-lapsed")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_NONE, _Q_NONE])])
    async with _client(token) as client:
        await _begin(client, session_id)
        clock.advance(_INT4_MAX_DAYS * _DAY_S)
        reload = await client.post(f"{_BASE}/{session_id}/windows/0/start")
        assert reload.status_code == 200, reload.text
        assert reload.json()["outcome"] == "timeout"
        assert (await client.post(f"{_BASE}/{session_id}/finish")).status_code == 200


@pytest.mark.asyncio
async def test_concurrent_starts_open_one_session(ctx: _Ctx, clock: _Clock) -> None:
    """Three starts at once gave one session, one unique-index error and one false "no supply"."""
    stranger_id, _ = await ctx.user("tc-race-stranger")
    await _pool_windows(ctx, stranger_id, THREAT_CHECK_SESSION_WINDOWS + 2)
    user_id, token = await ctx.user("tc-race-start")
    async with _client(token) as client:
        responses = await asyncio.gather(*[client.post(_BASE) for _ in range(3)])
    assert [r.status_code for r in responses] == [200, 200, 200]
    assert len({r.json()["session_id"] for r in responses}) == 1
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(ThreatCheckSession)
            .where(ThreatCheckSession.user_id == user_id)
        )
    assert count == 1


@pytest.mark.asyncio
async def test_concurrent_ready_issues_one_prompt(ctx: _Ctx, clock: _Clock) -> None:
    """A double click on Ready inserted the first prompt twice (a primary-key error)."""
    user_id, token = await ctx.user("tc-race-ready")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_NONE, _Q_NONE])])
    async with _client(token) as client:
        start = await client.post(f"{_BASE}/{session_id}/windows/0/start")
        assert start.status_code == 200
        begins = await asyncio.gather(
            *[client.post(f"{_BASE}/{session_id}/windows/0/begin") for _ in range(4)]
        )
    assert [r.status_code for r in begins] == [200] * 4
    assert {r.json()["prompt"]["question_idx"] for r in begins} == {1}


class _SlowOwnLineSearch:
    """`search_arrow_line` that takes real time, as the engine does."""

    def __init__(self, delay_s: float, kind: LineKind | None) -> None:
        self.delay_s = delay_s
        self.kind: LineKind | None = kind

    async def __call__(
        self, board: chess.Board, es_before: float, arrow_uci: str
    ) -> GradedLine | None:
        await asyncio.sleep(self.delay_s)
        if self.kind is None:
            return None
        return GradedLine(
            move=arrow_uci,
            pv=(arrow_uci,),
            es_after=es_before - 0.2,
            gain=0.2,
            material=3,
            mate_ply=None,
            win_depth=3,
            kind=self.kind,
        )


_SEARCH_DELAY_S = 0.6
_SECOND_ANSWER_AFTER_S = 0.2


@pytest.mark.asyncio
async def test_second_answer_cannot_overtake_an_arrow_being_searched(
    ctx: _Ctx, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An arrow outside the lines is searched before its grade is written. "No threat" sent during
    that search was graded in its place, so a slow response allowed a second try."""
    monkeypatch.setattr(
        threat_check_service, "search_arrow_line", _SlowOwnLineSearch(_SEARCH_DELAY_S, "quiet")
    )
    user_id, token = await ctx.user("tc-race-overtake")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_NONE, _Q_THREAT])])
    async with _client(token) as client:
        await _begin(client, session_id)
        first_task = asyncio.create_task(
            _answer(client, session_id, 1, "arrow", null_moves(20)[-1])
        )
        await asyncio.sleep(_SECOND_ANSWER_AFTER_S)
        second = await _answer(client, session_id, 1, "no_threat")
        first = await first_task
    assert first.status_code == 200 and first.json()["result"] == "false_alarm"
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_next_question_clock_starts_after_the_arrow_search(
    ctx: _Ctx, clock: _Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next prompt was dated at the request's arrival, so the search of an accepted arrow came
    out of the player's time for the following question."""
    monkeypatch.setattr(
        threat_check_service, "search_arrow_line", _SlowOwnLineSearch(_SEARCH_DELAY_S, "near")
    )
    user_id, token = await ctx.user("tc-clock-search")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_NONE, _Q_NONE])])
    async with _client(token) as client:
        await _begin(client, session_id)
        body = (await _answer(client, session_id, 1, "arrow", null_moves(20)[-1])).json()
        assert body["result"] == "accepted_unclear"
        # The test clock stands still, so a reload reads the prompt's date directly.
        reload = (await client.post(f"{_BASE}/{session_id}/windows/0/start")).json()
    full_ms = int((QUESTION_SECONDS + _anim(2)) * 1000)
    searched_ms = int(_SEARCH_DELAY_S * 1000)
    assert reload["prompt"]["timer_remaining_ms"] >= full_ms + searched_ms - 50


@pytest.mark.asyncio
async def test_possible_points_and_length_stay_hidden_until_a_window_ends(
    ctx: _Ctx, clock: _Clock
) -> None:
    """AC-9 by inference: (possible points - questions) / 2 is the number of threat questions."""
    user_id, token = await ctx.user("tc-leak")
    session_id = await _open_session(
        ctx,
        user_id,
        [([20, 22], [_Q_NONE, _Q_THREAT]), ([30, 32, 34], [_Q_THREAT, _Q_NONE, _Q_THREAT])],
    )
    async with _client(token) as client:
        before = (await client.get(f"{_BASE}/open")).json()
        assert [w["points_possible"] for w in before["windows"]] == [None, None]
        begun = await _begin(client, session_id)
        assert "question_count" not in _keys(begun)
        ended = (await _answer(client, session_id, 1, "arrow", null_moves(20)[-1])).json()
        assert ended["window_ended"]
        after = (await client.get(f"{_BASE}/open")).json()
    assert [w["points_possible"] for w in after["windows"]] == [
        NO_THREAT_POINTS + THREAT_POINTS,
        None,
    ]


@pytest.mark.asyncio
async def test_position_threats_is_refused_while_a_question_is_on_the_clock(
    ctx: _Ctx, clock: _Clock, monkeypatch: pytest.MonkeyPatch, overlay_cache: None
) -> None:
    """AC-9: the overlay runs the drill's grader, so it answered the open question's key."""
    monkeypatch.setattr(threat_search, "shared_pool_search", _flat_search)
    user_id, token = await ctx.user("tc-oracle")
    session_id = await _open_session(ctx, user_id, [([20, 22], [_Q_NONE, _Q_NONE])])
    async with _client(token) as client:
        gate = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
        await _begin(client, session_id)
        live = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
        clock.advance(_anim(2) + QUESTION_SECONDS + ANSWER_GRACE_MS / 1000 + 1)
        lapsed = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
    assert gate.status_code == 200
    assert live.status_code == 409
    assert lapsed.status_code == 200


@pytest.mark.asyncio
async def test_own_window_of_a_deleted_game_is_not_served(ctx: _Ctx) -> None:
    user_id, _ = await ctx.user("tc-gone-game")
    game_id = await ctx.game(user_id)
    await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=game_id, question_plies=[20], questions=[_Q_THREAT], prepared_for=user_id
            )
        ],
    )
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        assert len(await repo.own_prepared_windows(session, user_id=user_id)) == 1
    await delete_games(ctx.test_engine, [game_id])
    async with maker() as session:
        assert await repo.own_prepared_windows(session, user_id=user_id) == []
