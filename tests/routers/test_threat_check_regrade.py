"""Stored windows are graded again after a rule round instead of being deleted (SEED-261220-e4v).

Windows are seeded from the Blunder Check seed game with a key and with the engine answers
("evidence") the key came from. The grader is a stand-in that reads the key straight off the
answers of one search, so a test moves a key by changing the evidence, and every lookup goes
through the real `EvidenceSearch`. The real grader's round trip is
`tests/services/test_threat_search_evidence.py`.

The regrade floor equals the current rules version in the registry (nothing is regradable until
the next rule round), so these tests lower it by one and make a "stale" window by writing that
version onto a seeded row.
"""

from __future__ import annotations

import dataclasses
import random
from collections.abc import Mapping, Sequence
from typing import Any

import chess
import pytest
from sqlalchemy import inspect, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import undefer

from app.models.threat_check import (
    QuestionVerdict,
    ThreatCheckAnchorRejection,
    ThreatCheckQuestion,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
)
from app.repositories import threat_check_repository as repo
from app.repositories.threat_check_repository import NewQuestion
from app.services import threat_check_regrade as regrade_service
from app.services import threat_search
from app.services.engine import PvLine
from app.services.threat_check_asking import Asker, MaiaAsker, NotAsked
from app.services.threat_check_regrade import Regrade, regrade_window
from app.services.threat_check_rules import THREAT_RULES_VERSION, THREAT_SEARCH_NODES
from app.services.threat_grader import GradedLine, ThreatVerdict
from app.services.threat_search import (
    GradedQuestion,
    SearchFn,
    SearchRecord,
    evidence_json,
)
from scripts.threat_check import fill_pool, regrade_windows
from tests.threat_check_api import T0, Ctx, StubGrader, count
from tests.threat_check_stubs import AskAll, AskExcept, FixedPolicy
from tests.threat_check_seed import (
    SEED_UCIS,
    SeedQuestion,
    _line,  # noqa: PLC2701 - the seeded shape of a stored line
    board_before,
    insert_windows,
    new_window,
    set_refutation_pv,
)

pytestmark = pytest.mark.asyncio

_STALE = THREAT_RULES_VERSION - 1
_LEAD, _ANCHOR = 20, 22
# The game's reply to the move at the anchor: the arrow an anchored window must accept.
_REPLY = SEED_UCIS[_ANCHOR + 1]
_OTHER = "a7a6"
# A line with this score says "this position is no longer asked".
_UNASKED_CP = -1
_QUIET = (PvLine(cp=0, mate=None, pv=("h7h6",)),)

Lines = Sequence[PvLine]


@pytest.fixture(autouse=True)
def lowered_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repo, "THREAT_REGRADE_FROM_VERSION", _STALE)


def _threat(*moves: str) -> Lines:
    return tuple(PvLine(cp=100, mate=None, pv=(move,)) for move in moves)


async def _key_from_one_search(
    board: chess.Board, es_before: float | None, search: SearchFn, *, executor: object = None
) -> GradedQuestion | None:
    """Stands in for `grade_question`: every line with a score is a threat by its first move."""
    recorded = threat_search._Recorder(search)
    lines = await recorded(board, 4)
    if not lines or any(line.cp == _UNASKED_CP for line in lines):
        return None
    moves = tuple(line.pv[0] for line in lines if line.cp)
    graded = tuple(
        GradedLine(
            move=move,
            pv=(move,),
            es_after=0.2,
            gain=0.3,
            material=3,
            mate_ply=None,
            win_depth=3,
            kind="threat",
        )
        for move in moves
    )
    verdict = ThreatVerdict(verdict="threat" if moves else "none", moves=moves, lines=graded)
    return GradedQuestion(
        es_before=0.5 if es_before is None else es_before,
        verdict=verdict,
        evidence=tuple(recorded.records.values()),
    )


@pytest.fixture(autouse=True)
def stand_in_grader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(regrade_service, "grade_question", _key_from_one_search)


def _record(ply: int, lines: Lines) -> SearchRecord:
    return SearchRecord(board_before(ply).fen(), 4, THREAT_SEARCH_NODES, tuple(lines))


def _question(seeded: NewQuestion, key: Sequence[str], evidence: Lines | None) -> NewQuestion:
    return dataclasses.replace(
        seeded,
        verdict=int(QuestionVerdict.THREAT if key else QuestionVerdict.NONE),
        key_ucis=" ".join(sorted(key)),
        lines=[_line(move) for move in key],
        evidence=None if evidence is None else evidence_json([_record(seeded.ply, evidence)]),
    )


async def _window(
    ctx: Ctx,
    owner_id: int,
    *,
    evidence: Mapping[int, Lines | None],
    prepared_for: int | None = None,
    version: int = _STALE,
) -> int:
    """A window with a quiet lead question and the game's reply as the anchor's key. `evidence`:
    the stored answers per question ply; None for a question stored without any."""
    game_id = await ctx.game(owner_id)
    seeded = new_window(
        game_id=game_id,
        question_plies=[_LEAD, _ANCHOR],
        questions=[SeedQuestion("none"), SeedQuestion("threat")],
        prepared_for=prepared_for,
    )
    keys: dict[int, Sequence[str]] = {_LEAD: (), _ANCHOR: (_REPLY,)}
    window = dataclasses.replace(
        seeded,
        questions=tuple(_question(q, keys[q.ply], evidence[q.ply]) for q in seeded.questions),
    )
    (window_id,) = await insert_windows(ctx.test_engine, [window])
    await _set_version(ctx, window_id, version)
    return window_id


async def _set_version(ctx: Ctx, window_id: int, version: int) -> None:
    async with _maker(ctx)() as session, session.begin():
        await session.execute(
            update(ThreatCheckWindow)
            .where(ThreatCheckWindow.id == window_id)
            .values(rules_version=version)
        )


def _maker(ctx: Ctx) -> Any:
    return async_sessionmaker(ctx.test_engine, expire_on_commit=False)


async def _stored(ctx: Ctx, window_id: int) -> tuple[int | None, list[ThreatCheckQuestion]]:
    """The window's rules version (None when it is gone) and its questions with their evidence."""
    async with _maker(ctx)() as session:
        version = (
            await session.execute(
                select(ThreatCheckWindow.rules_version).where(ThreatCheckWindow.id == window_id)
            )
        ).scalar_one_or_none()
        questions = (
            await session.execute(
                select(ThreatCheckQuestion)
                .options(
                    undefer(ThreatCheckQuestion.evidence), undefer(ThreatCheckQuestion.maia_policy)
                )
                .where(ThreatCheckQuestion.window_id == window_id)
                .order_by(ThreatCheckQuestion.idx)
            )
        ).scalars()
        return version, list(questions)


async def _regrade(
    ctx: Ctx,
    window_id: int,
    *,
    search: SearchFn | None = None,
    write: bool = True,
    asker: Asker | None = None,
) -> Regrade:
    return await regrade_window(
        _maker(ctx), window_id, search=search, write=write, asker=asker or AskAll()
    )


async def _in_a_session(ctx: Ctx, user_id: int, window_id: int) -> int:
    """Put the window (of the current rules, prepared for the trainer) into an open session;
    returns the possible points frozen on the session's row."""
    async with _maker(ctx)() as session, session.begin():
        by_id = {w.window_id: w for w in await repo.own_prepared_windows(session, user_id=user_id)}
        await repo.insert_session(
            session,
            user_id=user_id,
            status="open",
            windows=[(by_id[window_id], True)],
            now_utc=T0,
            session_date=T0.date(),
            expires_on=T0.date(),
        )
    return await _points(ctx, window_id)


async def _points(ctx: Ctx, window_id: int) -> int:
    async with _maker(ctx)() as session:
        return (
            await session.execute(
                select(ThreatCheckSessionWindow.points_possible).where(
                    ThreatCheckSessionWindow.window_id == window_id
                )
            )
        ).scalar_one()


_SAME: Mapping[int, Lines | None] = {_LEAD: _QUIET, _ANCHOR: _threat(_REPLY)}


# ---------------------------------------------------------------------------
# AC-4: a window no session holds
# ---------------------------------------------------------------------------


async def test_an_unserved_window_is_regraded_in_place_from_its_evidence(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-same")
    window_id = await _window(ctx, owner_id, evidence=_SAME)
    # No engine at all: every search is answered from the stored evidence.
    result = await _regrade(ctx, window_id)
    assert (result.outcome, result.changed_questions) == ("regraded", 0)
    assert (result.hits, result.misses) == (2, 0)
    version, questions = await _stored(ctx, window_id)
    assert version == THREAT_RULES_VERSION
    assert [q.key_ucis for q in questions] == ["", _REPLY]
    assert all(q.evidence for q in questions)
    # It is of the current rules now: a second run does not read it again.
    async with _maker(ctx)() as session:
        assert window_id not in await repo.regrade_window_ids(session)


async def test_a_key_the_rules_changed_is_written_over(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-changed")
    window_id = await _window(
        ctx, owner_id, evidence={_LEAD: _threat(_OTHER), _ANCHOR: _threat(_REPLY, _OTHER)}
    )
    result = await _regrade(ctx, window_id)
    assert (result.outcome, result.changed_questions) == ("regraded", 2)
    version, questions = await _stored(ctx, window_id)
    assert version == THREAT_RULES_VERSION
    assert [q.verdict for q in questions] == [int(QuestionVerdict.THREAT)] * 2
    assert [q.key_ucis for q in questions] == [_OTHER, " ".join(sorted([_REPLY, _OTHER]))]
    assert [line["move"] for line in questions[0].lines] == [_OTHER]


async def test_a_window_whose_anchor_no_longer_holds_is_deleted_and_rejected(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-anchor")
    window_id = await _window(ctx, owner_id, evidence={_LEAD: _QUIET, _ANCHOR: _threat(_OTHER)})
    result = await _regrade(ctx, window_id)
    assert (result.outcome, result.anchor_rejected) == ("deleted", True)
    # The anchor is graded first: the lead question cost nothing.
    assert result.hits == 1
    assert (await _stored(ctx, window_id))[0] is None
    rejected = ThreatCheckAnchorRejection.ply == _ANCHOR
    in_game = ThreatCheckAnchorRejection.game_id.in_(ctx.game_ids)
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, rejected, in_game) == 1


async def test_a_window_with_a_question_no_longer_asked_is_deleted_without_a_rejection(
    ctx: Ctx,
) -> None:
    owner_id, _ = await ctx.user("tc-rg-unasked")
    unasked = (PvLine(cp=_UNASKED_CP, mate=None, pv=("h7h6",)),)
    window_id = await _window(ctx, owner_id, evidence={_LEAD: unasked, _ANCHOR: _threat(_REPLY)})
    result = await _regrade(ctx, window_id)
    assert (result.outcome, result.anchor_rejected) == ("deleted", False)
    assert (await _stored(ctx, window_id))[0] is None
    # The anchor itself still holds, so another window may be built on it.
    in_game = ThreatCheckAnchorRejection.game_id.in_(ctx.game_ids)
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, in_game) == 0


async def test_a_window_whose_game_is_gone_is_deleted_without_a_search(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-gone")
    window_id = await _window(ctx, owner_id, evidence=_SAME, prepared_for=owner_id)
    async with _maker(ctx)() as session, session.begin():
        await session.execute(
            update(ThreatCheckWindow).where(ThreatCheckWindow.id == window_id).values(game_id=None)
        )
    result = await _regrade(ctx, window_id)
    assert (result.outcome, result.hits, result.anchor_rejected) == ("deleted", 0, False)
    assert (await _stored(ctx, window_id))[0] is None


async def test_without_evidence_the_engine_is_asked_and_its_answers_are_stored(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-none")
    window_id = await _window(ctx, owner_id, evidence={_LEAD: None, _ANCHOR: None})
    # No engine (the dry run): nothing can be decided, nothing is written.
    dry = await _regrade(ctx, window_id)
    assert (dry.outcome, dry.misses) == ("undecided", 1)
    assert (await _stored(ctx, window_id))[0] == _STALE

    asked: list[str] = []

    async def engine(board: chess.Board, multipv: int, *, deep: bool = False) -> Lines:
        asked.append(board.fen())
        return _threat(_REPLY) if board.fen() == board_before(_ANCHOR).fen() else _QUIET

    result = await _regrade(ctx, window_id, search=engine)
    assert (result.outcome, result.hits, result.misses) == ("regraded", 0, 2)
    assert asked == [board_before(_ANCHOR).fen(), board_before(_LEAD).fen()]
    version, questions = await _stored(ctx, window_id)
    assert version == THREAT_RULES_VERSION
    assert [(q.evidence or [{}])[0].get("fen") for q in questions] == [
        board_before(_LEAD).fen(),
        board_before(_ANCHOR).fen(),
    ]


async def test_a_failed_search_leaves_the_window_as_it_is(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-failed")
    window_id = await _window(ctx, owner_id, evidence={_LEAD: None, _ANCHOR: _threat(_REPLY)})

    async def dead(board: chess.Board, multipv: int, *, deep: bool = False) -> Lines | None:
        return None

    result = await _regrade(ctx, window_id, search=dead)
    assert result.outcome == "undecided"
    version, questions = await _stored(ctx, window_id)
    assert version == _STALE and questions[0].evidence is None


async def test_without_write_nothing_changes(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-dry")
    window_id = await _window(ctx, owner_id, evidence={_LEAD: _QUIET, _ANCHOR: _threat(_OTHER)})
    result = await _regrade(ctx, window_id, write=False)
    assert (result.outcome, result.anchor_rejected) == ("deleted", True)
    assert (await _stored(ctx, window_id))[0] == _STALE
    in_game = ThreatCheckAnchorRejection.game_id.in_(ctx.game_ids)
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, in_game) == 0


async def test_a_window_the_app_changed_meanwhile_is_left_alone(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-race")
    window_id = await _window(
        ctx, owner_id, evidence={_LEAD: None, _ANCHOR: _threat(_OTHER)}, prepared_for=owner_id
    )

    async def engine(board: chess.Board, multipv: int, *, deep: bool = False) -> Lines:
        # While the window is graded, something else brings it to the current rules.
        await _set_version(ctx, window_id, THREAT_RULES_VERSION)
        return _QUIET

    await _set_version(ctx, window_id, _STALE)
    # The anchor's evidence would delete it; the lead's search is where the change happens. The
    # anchor is graded first, so make the anchor the one that needs the engine instead.
    async with _maker(ctx)() as session, session.begin():
        await session.execute(
            update(ThreatCheckQuestion)
            .where(ThreatCheckQuestion.window_id == window_id, ThreatCheckQuestion.idx == 2)
            .values(evidence=None)
        )
    result = await _regrade(ctx, window_id, search=engine)
    assert result.outcome == "undecided" and "changed" in result.reason
    version, questions = await _stored(ctx, window_id)
    assert version == THREAT_RULES_VERSION
    assert questions[1].key_ucis == _REPLY


# ---------------------------------------------------------------------------
# AC-5: a window a session holds, and the backfill of the current rules
# ---------------------------------------------------------------------------


async def test_a_served_window_with_the_same_key_is_confirmed_and_keeps_its_rows(ctx: Ctx) -> None:
    user_id, _ = await ctx.user("tc-rg-held-same")
    window_id = await _window(
        ctx, user_id, evidence=_SAME, prepared_for=user_id, version=THREAT_RULES_VERSION
    )
    points = await _in_a_session(ctx, user_id, window_id)
    await _set_version(ctx, window_id, _STALE)
    _, before = await _stored(ctx, window_id)
    result = await _regrade(ctx, window_id)
    assert result.outcome == "confirmed"
    version, after = await _stored(ctx, window_id)
    assert version == THREAT_RULES_VERSION
    assert [(q.verdict, q.key_ucis, q.lines) for q in after] == [
        (q.verdict, q.key_ucis, q.lines) for q in before
    ]
    assert await _points(ctx, window_id) == points


async def test_a_served_window_with_another_key_keeps_key_version_and_points(ctx: Ctx) -> None:
    user_id, _ = await ctx.user("tc-rg-held-diff")
    window_id = await _window(
        ctx,
        user_id,
        evidence={_LEAD: _threat(_OTHER), _ANCHOR: _threat(_REPLY)},
        prepared_for=user_id,
        version=THREAT_RULES_VERSION,
    )
    points = await _in_a_session(ctx, user_id, window_id)
    await _set_version(ctx, window_id, _STALE)
    result = await _regrade(ctx, window_id)
    assert (result.outcome, result.changed_questions) == ("kept", 1)
    version, questions = await _stored(ctx, window_id)
    assert version == _STALE
    assert [q.key_ucis for q in questions] == ["", _REPLY]
    assert await _points(ctx, window_id) == points
    # Nothing that waits for a regrade: a pool fill is not held up by it. And as an own window
    # its trainer has started, it is history: later runs do not read it again.
    async with _maker(ctx)() as session:
        assert window_id not in await repo.regrade_window_ids(session)
    assert await _waiting_among(ctx, [window_id]) == 0


async def test_a_backfill_stores_evidence_and_never_changes_a_current_key(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-backfill")
    none: Mapping[int, Lines | None] = {_LEAD: None, _ANCHOR: None}
    agrees = await _window(ctx, owner_id, evidence=none, version=THREAT_RULES_VERSION)
    differs = await _window(ctx, owner_id, evidence=none, version=THREAT_RULES_VERSION)
    async with _maker(ctx)() as session:
        assert agrees not in await repo.regrade_window_ids(session)
        with_backfill = await repo.regrade_window_ids(session, backfill=True)
    assert {agrees, differs} <= set(with_backfill)

    def engine(anchor_lines: Lines) -> SearchFn:
        async def search(board: chess.Board, multipv: int, *, deep: bool = False) -> Lines:
            return anchor_lines if board.fen() == board_before(_ANCHOR).fen() else _QUIET

        return search

    assert (await _regrade(ctx, agrees, search=engine(_threat(_REPLY)))).outcome == "confirmed"
    _, questions = await _stored(ctx, agrees)
    assert all(q.evidence for q in questions)
    # A fresh search that reads the anchor differently: the stored key stands, no evidence.
    other = await _regrade(ctx, differs, search=engine(_threat(_REPLY, _OTHER)))
    assert other.outcome == "kept"
    version, questions = await _stored(ctx, differs)
    assert version == THREAT_RULES_VERSION
    assert [q.key_ucis for q in questions] == ["", _REPLY]
    assert all(q.evidence is None for q in questions)


async def test_the_same_key_means_verdict_arrows_and_smaller_threats() -> None:
    stored = repo.StoredQuestion(
        idx=1, ply=20, es_before=0.5, verdict=2, key_ucis="a1a2 b1b2", lines=[], evidence=None
    )
    new = NewQuestion(idx=1, ply=20, es_before=0.5, verdict=2, key_ucis="b1b2 a1a2", lines=[])
    assert regrade_service.same_key(stored, new)
    smaller = [{"move": "c1c2", "smaller": True}]
    assert not regrade_service.same_key(stored, dataclasses.replace(new, lines=smaller))
    # Rule round 10: a win as strong as the key earns points too, so it is part of the key here.
    close = [{"move": "c1c2", "close": True}]
    assert not regrade_service.same_key(stored, dataclasses.replace(new, lines=close))
    assert not regrade_service.same_key(stored, dataclasses.replace(new, verdict=1))
    assert not regrade_service.same_key(stored, dataclasses.replace(new, key_ucis="a1a2"))


# ---------------------------------------------------------------------------
# Phase 285 (SEED-261220-s7t), AC-9: threat questions that are not asked
# ---------------------------------------------------------------------------

# Both questions hold a threat, so each can be the one that is not asked.
_TWO_THREATS: Mapping[int, Lines | None] = {_LEAD: _threat(_OTHER), _ANCHOR: _threat(_REPLY)}


def _not_asked(ply: int, reason: NotAsked) -> AskExcept:
    """An asker that turns the question at game ply `ply` down. The regrade's board starts at
    the window's snapshot (the move before the first question), so `AskExcept` sees its move
    count, not the game ply."""
    return AskExcept({ply - (_LEAD - 1): reason})


def _maia(probs: Mapping[str, float] | None) -> tuple[MaiaAsker, FixedPolicy]:
    policy = FixedPolicy(probs)
    return MaiaAsker(policy=policy, is_available=lambda: True), policy


async def _rejections(ctx: Ctx) -> list[tuple[int, int | None]]:
    async with _maker(ctx)() as session:
        rows = await session.execute(
            select(ThreatCheckAnchorRejection.ply, ThreatCheckAnchorRejection.rules_version).where(
                ThreatCheckAnchorRejection.game_id.in_(ctx.game_ids)
            )
        )
        return [(ply, version) for ply, version in rows]


@pytest.mark.parametrize("reason", ["engine_only", "maia_cut"])
async def test_a_window_with_an_excluded_lead_question_is_deleted_without_a_rejection(
    ctx: Ctx, reason: NotAsked
) -> None:
    owner_id, _ = await ctx.user("tc-rg-excl-lead")
    window_id = await _window(ctx, owner_id, evidence=_TWO_THREATS)
    result = await _regrade(ctx, window_id, asker=_not_asked(_LEAD, reason))
    assert (result.outcome, result.anchor_rejected, result.anchor_excluded) == (
        "deleted",
        False,
        False,
    )
    assert "question 1 is not asked" in result.reason
    assert (await _stored(ctx, window_id))[0] is None
    # The anchor's own question is asked: the fill may build a window on it that plays the
    # lead position through.
    assert await _rejections(ctx) == []


@pytest.mark.parametrize("reason", ["engine_only", "maia_cut"])
async def test_a_window_with_an_excluded_anchor_question_is_deleted_and_the_anchor_versioned(
    ctx: Ctx, reason: NotAsked
) -> None:
    owner_id, _ = await ctx.user("tc-rg-excl-anchor")
    window_id = await _window(ctx, owner_id, evidence=_TWO_THREATS)
    result = await _regrade(ctx, window_id, asker=_not_asked(_ANCHOR, reason))
    assert (result.outcome, result.anchor_rejected, result.anchor_excluded) == (
        "deleted",
        False,
        True,
    )
    # The anchor is judged first: the lead question cost nothing.
    assert result.hits == 1
    assert (await _stored(ctx, window_id))[0] is None
    # Not a rejection by verdict: it stops counting when the rules version changes.
    assert await _rejections(ctx) == [(_ANCHOR, THREAT_RULES_VERSION)]


async def test_the_maia_cut_itself_deletes_a_window_of_before(ctx: Ctx) -> None:
    # The production asker on a stubbed model: the stored window holds no policy (it is of
    # before Phase 285), so Maia is asked, and it gives the anchor's key 5%.
    owner_id, _ = await ctx.user("tc-rg-excl-cut")
    window_id = await _window(ctx, owner_id, evidence=_SAME)
    asker, policy = _maia({_REPLY: 0.05, "h7h6": 0.95})
    result = await _regrade(ctx, window_id, asker=asker)
    assert (result.outcome, result.anchor_excluded) == ("deleted", True)
    assert "Maia gives its key less than the cut" in result.reason
    assert len(policy.calls) == 1


async def test_a_regraded_window_stores_its_policies_and_the_next_regrade_reads_them(
    ctx: Ctx,
) -> None:
    owner_id, _ = await ctx.user("tc-rg-policy")
    window_id = await _window(ctx, owner_id, evidence=_SAME)
    asker, policy = _maia({_REPLY: 0.4, "h7h6": 0.6})
    result = await _regrade(ctx, window_id, asker=asker)
    assert result.outcome == "regraded"
    version, questions = await _stored(ctx, window_id)
    assert version == THREAT_RULES_VERSION
    # The quiet lead question has no policy (SQL NULL), the anchor's threat question has one.
    assert questions[0].maia_policy is None
    assert questions[1].maia_policy == {"elo": 1500.0, "probs": {_REPLY: 0.4, "h7h6": 0.6}}
    assert len(policy.calls) == 1
    # A later rule round: the stored policy answers, and this Maia (which would now put the key
    # under the cut) is not asked.
    await _set_version(ctx, window_id, _STALE)
    later, later_policy = _maia({_REPLY: 0.0})
    assert (await _regrade(ctx, window_id, asker=later)).outcome == "regraded"
    assert (later.inferences, later.stored_hits, later_policy.calls) == (0, 1, [])
    assert (await _stored(ctx, window_id))[1][1].maia_policy == questions[1].maia_policy


async def test_no_answer_from_maia_leaves_the_window_as_it_is(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-excl-nomaia")
    window_id = await _window(ctx, owner_id, evidence=_SAME)
    asker, _ = _maia(None)
    result = await _regrade(ctx, window_id, asker=asker)
    assert (result.outcome, result.anchor_excluded) == ("undecided", False)
    assert "Maia has no answer" in result.reason
    version, questions = await _stored(ctx, window_id)
    assert version == _STALE and all(q.maia_policy is None for q in questions)
    assert await _rejections(ctx) == []


async def test_no_answer_for_a_lead_question_leaves_the_window_as_it_is_too(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-excl-nomaia-lead")
    window_id = await _window(ctx, owner_id, evidence=_TWO_THREATS)
    result = await _regrade(ctx, window_id, asker=_not_asked(_LEAD, "no_maia"))
    assert (result.outcome, result.anchor_excluded, result.anchor_rejected) == (
        "undecided",
        False,
        False,
    )
    assert (await _stored(ctx, window_id))[0] == _STALE
    assert await _rejections(ctx) == []


async def test_a_served_window_with_an_excluded_question_keeps_key_version_and_points(
    ctx: Ctx,
) -> None:
    user_id, _ = await ctx.user("tc-rg-excl-held")
    window_id = await _window(
        ctx, user_id, evidence=_SAME, prepared_for=user_id, version=THREAT_RULES_VERSION
    )
    points = await _in_a_session(ctx, user_id, window_id)
    await _set_version(ctx, window_id, _STALE)
    _, before = await _stored(ctx, window_id)
    result = await _regrade(ctx, window_id, asker=_not_asked(_ANCHOR, "engine_only"))
    # History: nothing is written, it stays on its version (never served again), and the anchor
    # is not recorded, since the window still holds it.
    assert (result.outcome, result.anchor_excluded) == ("kept", False)
    version, after = await _stored(ctx, window_id)
    assert version == _STALE
    assert [(q.verdict, q.key_ucis, q.lines, q.maia_policy) for q in after] == [
        (q.verdict, q.key_ucis, q.lines, q.maia_policy) for q in before
    ]
    assert await _points(ctx, window_id) == points
    assert await _rejections(ctx) == []


async def test_a_confirmed_window_gets_its_policy_and_keeps_key_and_lines(ctx: Ctx) -> None:
    user_id, _ = await ctx.user("tc-rg-excl-confirm")
    window_id = await _window(
        ctx, user_id, evidence=_SAME, prepared_for=user_id, version=THREAT_RULES_VERSION
    )
    points = await _in_a_session(ctx, user_id, window_id)
    await _set_version(ctx, window_id, _STALE)
    _, before = await _stored(ctx, window_id)
    asker, _ = _maia({_REPLY: 0.7, "h7h6": 0.3})
    assert (await _regrade(ctx, window_id, asker=asker)).outcome == "confirmed"
    version, after = await _stored(ctx, window_id)
    assert version == THREAT_RULES_VERSION
    assert [(q.verdict, q.key_ucis, q.lines) for q in after] == [
        (q.verdict, q.key_ucis, q.lines) for q in before
    ]
    assert [q.maia_policy for q in after] == [
        None,
        {"elo": 1500.0, "probs": {_REPLY: 0.7, "h7h6": 0.3}},
    ]
    assert await _points(ctx, window_id) == points


async def test_the_script_counts_the_anchors_it_recorded_as_excluded(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-excl-script")
    window_id = await _window(ctx, owner_id, evidence=_TWO_THREATS)
    tally = await regrade_windows.regrade(
        session_maker=_maker(ctx),
        search=None,
        asker=_not_asked(_ANCHOR, "maia_cut"),
        execute=True,
        log=lambda _line: None,
    )
    assert tally.outcomes["deleted"] >= 1 and tally.anchors_excluded >= 1
    assert (await _stored(ctx, window_id))[0] is None
    report = regrade_windows.summary(tally, execute=True)
    assert f"recorded as excluded by rules version {THREAT_RULES_VERSION}" in report
    assert "is not asked: Maia gives its key less than the cut" in report


# ---------------------------------------------------------------------------
# AC-3: the app keeps what a regrade can bring back
# ---------------------------------------------------------------------------


async def test_the_app_deletes_only_unserved_windows_below_the_floor_or_of_newer_rules(
    ctx: Ctx,
) -> None:
    owner_id, _ = await ctx.user("tc-rg-floor")
    waiting = await _window(ctx, owner_id, evidence=_SAME)
    below = await _window(ctx, owner_id, evidence=_SAME, version=_STALE - 1)
    newer = await _window(ctx, owner_id, evidence=_SAME, version=THREAT_RULES_VERSION + 1)
    current = await _window(ctx, owner_id, evidence=_SAME, version=THREAT_RULES_VERSION)
    try:
        async with _maker(ctx)() as session, session.begin():
            await repo.delete_stale_unserved_windows(session)
        left = [(await _stored(ctx, w))[0] for w in (waiting, below, newer, current)]
        assert left == [_STALE, None, None, THREAT_RULES_VERSION]
        # Kept, and still not served: the pool counts only the current rules.
        async with _maker(ctx)() as session:
            stock = await repo.count_pool_in_cell(session, low=1500, high=1501, include_high=False)
        assert stock >= 1
        await _set_version(ctx, current, _STALE)
        async with _maker(ctx)() as session:
            assert (
                await repo.count_pool_in_cell(session, low=1500, high=1501, include_high=False)
                == stock - 1
            )
    finally:
        # A newer version than the registry's makes every other test's fill refuse.
        await _set_version(ctx, newer, THREAT_RULES_VERSION)


async def test_a_stored_question_does_not_load_its_evidence_with_the_row(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-deferred")
    window_id = await _window(ctx, owner_id, evidence=_SAME)
    async with _maker(ctx)() as session:
        question = (
            (
                await session.execute(
                    select(ThreatCheckQuestion).where(ThreatCheckQuestion.window_id == window_id)
                )
            )
            .scalars()
            .first()
        )
        assert question is not None
        assert "evidence" in inspect(question).unloaded
    # A question stored without evidence holds SQL NULL, which is what "no evidence" selects.
    bare = await _window(ctx, owner_id, evidence={_LEAD: None, _ANCHOR: None})
    without = ThreatCheckQuestion.evidence.is_(None)
    of_bare = ThreatCheckQuestion.window_id == bare
    assert await count(ctx.test_engine, ThreatCheckQuestion, of_bare, without) == 2


# ---------------------------------------------------------------------------
# AC-1: a built window stores its evidence
# ---------------------------------------------------------------------------


class _RecordingGrader(StubGrader):
    """The stub grader with what the production grader adds: the searches behind the key."""

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
        graded = await super().grade(board, es_before)
        assert graded is not None
        record = SearchRecord(board.fen(), 4, THREAT_SEARCH_NODES, tuple(_QUIET))
        return dataclasses.replace(graded, evidence=(record,))


async def test_a_window_the_builder_stores_carries_the_evidence_of_every_question(
    ctx: Ctx,
) -> None:
    owner_id, _ = await ctx.user("tc-rg-built")
    anchor, cell = 30, (2300, 2400)
    game_id = await ctx.game(owner_id, blunder_ply=anchor, rating=2350)
    reply = SEED_UCIS[anchor + 1]
    await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=reply)
    (report,) = await fill_pool.fill(
        session_maker=_maker(ctx),
        new_grader=lambda: _RecordingGrader({anchor: reply}),
        new_asker=AskAll,
        execute=True,
        cells=[cell],
        target=1,
        workers=1,
        percents=(100.0,),
        rng=random.Random(1),
        log=lambda _line: None,
    )
    assert report.built == 1
    async with _maker(ctx)() as session:
        evidence = (
            await session.execute(
                select(ThreatCheckQuestion.ply, ThreatCheckQuestion.evidence)
                .join(ThreatCheckWindow, ThreatCheckWindow.id == ThreatCheckQuestion.window_id)
                .where(ThreatCheckWindow.game_id == game_id)
            )
        ).all()
    assert len(evidence) >= 3
    assert all(records and records[0]["multipv"] == 4 for _, records in evidence)
    assert {records[0]["fen"] for _, records in evidence} == {
        board_before(ply).fen() for ply, _ in evidence
    }


# ---------------------------------------------------------------------------
# AC-6, AC-7: the operator's script
# ---------------------------------------------------------------------------


async def _waiting_among(ctx: Ctx, window_ids: Sequence[int]) -> int:
    """How many of these windows a pool fill would wait for."""
    referenced = select(ThreatCheckSessionWindow.window_id)
    return await count(
        ctx.test_engine,
        ThreatCheckWindow,
        ThreatCheckWindow.id.in_(window_ids),
        ThreatCheckWindow.rules_version < THREAT_RULES_VERSION,
        ThreatCheckWindow.id.not_in(referenced),
    )


async def test_a_dry_run_reports_and_cannot_write(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-script-dry")
    from_evidence = await _window(ctx, owner_id, evidence=_SAME)
    needs_engine = await _window(ctx, owner_id, evidence={_LEAD: _QUIET, _ANCHOR: None})
    # The script's dry-run connection: every transaction is read-only.
    read_only = create_async_engine(
        ctx.test_engine.url,
        connect_args={"server_settings": {"default_transaction_read_only": "on"}},
    )
    try:
        maker = async_sessionmaker(read_only, expire_on_commit=False)
        with pytest.raises(DBAPIError):
            async with maker() as session, session.begin():
                await repo.delete_window(session, window_id=from_evidence)
        lines: list[str] = []
        tally = await regrade_windows.regrade(
            session_maker=maker, search=None, asker=AskAll(), execute=False, log=lines.append
        )
    finally:
        await read_only.dispose()
    assert tally.outcomes["regraded"] >= 1 and tally.outcomes["undecided"] >= 1
    assert tally.from_evidence >= 1
    assert regrade_windows.exit_code_for(tally, execute=False) == regrade_windows.EXIT_OK
    report = regrade_windows.summary(tally, execute=False)
    assert "would be regraded in place" in report and "need the engine" in report
    assert [(await _stored(ctx, w))[0] for w in (from_evidence, needs_engine)] == [_STALE, _STALE]


async def test_an_executing_run_regrades_and_frees_the_pool_fill(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-rg-script-run")
    kept = await _window(ctx, owner_id, evidence=_SAME)
    dropped = await _window(ctx, owner_id, evidence={_LEAD: _QUIET, _ANCHOR: _threat(_OTHER)})
    assert await fill_pool.waiting_for_regrade(_maker(ctx)) >= 2
    notice, refused = fill_pool.regrade_notice(2, execute=True, skip=False)
    assert refused and notice is not None and "regrade_windows.py first" in notice
    # A dry run only says so, the override is explicit, and nothing waiting says nothing.
    assert fill_pool.regrade_notice(2, execute=False, skip=False)[1] is False
    assert fill_pool.regrade_notice(2, execute=True, skip=True)[1] is False
    assert fill_pool.regrade_notice(0, execute=True, skip=False) == (None, False)
    tally = await regrade_windows.regrade(
        session_maker=_maker(ctx),
        search=None,
        asker=AskAll(),
        execute=True,
        workers=2,
        log=lambda _line: None,
    )
    assert tally.outcomes["regraded"] >= 1 and tally.outcomes["deleted"] >= 1
    assert tally.anchors_rejected >= 1
    assert [(await _stored(ctx, w))[0] for w in (kept, dropped)] == [THREAT_RULES_VERSION, None]
    assert await _waiting_among(ctx, [kept, dropped]) == 0
    assert not tally.errors


async def test_the_exit_code_tells_undecided_windows_and_a_dead_engine() -> None:
    def tally(*results: Regrade) -> regrade_windows.Tally:
        made = regrade_windows.Tally()
        for result in results:
            made.add(result)
        return made

    done = Regrade(1, "regraded", hits=2)
    open_one = Regrade(2, "undecided", misses=1, reason="a search has no answer")
    code = regrade_windows.exit_code_for
    assert code(tally(done), execute=True) == regrade_windows.EXIT_OK
    assert code(tally(done, open_one), execute=True) == regrade_windows.EXIT_UNDECIDED
    assert code(tally(open_one), execute=True) == regrade_windows.EXIT_ENGINE_FAILED
    # A dry run has no engine: windows that need one are its report, not a failure.
    assert code(tally(open_one), execute=False) == regrade_windows.EXIT_OK
    stopped = tally(done)
    stopped.stopped = True
    assert code(stopped, execute=True) == regrade_windows.EXIT_STOPPED
    broken = tally(done)
    broken.errors.append("  window 3: DBAPIError: deadlock detected")
    assert code(broken, execute=True) == regrade_windows.EXIT_ERROR
    # Review fix (Phase 285): a dry run with errors is no clean run either.
    assert code(broken, execute=False) == regrade_windows.EXIT_ERROR
    # Second review: a Maia inference that raised leaves its windows undecided, which read as
    # "need the engine" (dry run) or "engine failed" (no window decided). It is an error.
    assert code(tally(open_one), execute=False, maia_failures=1) == regrade_windows.EXIT_ERROR
    assert code(tally(open_one), execute=True, maia_failures=1) == regrade_windows.EXIT_ERROR
    assert "window 3: DBAPIError" in regrade_windows.summary(broken, execute=True)
    assert "window 2: undecided, a search has no answer" in regrade_windows.summary(
        tally(done, open_one), execute=True
    )


async def test_one_window_that_raises_does_not_end_the_run(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner_id, _ = await ctx.user("tc-rg-script-error")
    broken = await _window(ctx, owner_id, evidence=_SAME)
    fine = await _window(ctx, owner_id, evidence=_SAME)
    real = regrade_windows.regrade_window

    async def raising(maker: Any, window_id: int, **kwargs: Any) -> Regrade:
        if window_id == broken:
            raise ValueError("illegal uci in move_ucis")
        return await real(maker, window_id, **kwargs)

    monkeypatch.setattr(regrade_windows, "regrade_window", raising)
    tally = await regrade_windows.regrade(
        session_maker=_maker(ctx), search=None, asker=AskAll(), execute=True, log=lambda _line: None
    )
    assert [(await _stored(ctx, w))[0] for w in (broken, fine)] == [_STALE, THREAT_RULES_VERSION]
    assert any(f"window {broken}: ValueError" in line for line in tally.errors)
    assert regrade_windows.exit_code_for(tally, execute=True) == regrade_windows.EXIT_ERROR


async def test_an_own_window_its_trainer_has_played_is_not_regraded_again(ctx: Ctx) -> None:
    user_id, _ = await ctx.user("tc-rg-history")
    played = await _window(
        ctx, user_id, evidence=_SAME, prepared_for=user_id, version=THREAT_RULES_VERSION
    )
    await _in_a_session(ctx, user_id, played)
    await _set_version(ctx, played, _STALE)
    waiting = await _window(ctx, user_id, evidence=_SAME, prepared_for=user_id)
    async with _maker(ctx)() as session:
        ids = await repo.regrade_window_ids(session, backfill=True)
        # An own window holds no pool anchor: a pool fill does not wait for it.
        assert await repo.count_regradable_pool(session) == await _pool_waiting(ctx)
    # History: served once, to its trainer only. The unserved one is worth a regrade.
    assert played not in ids and waiting in ids


async def _pool_waiting(ctx: Ctx) -> int:
    referenced = select(ThreatCheckSessionWindow.window_id)
    return await count(
        ctx.test_engine,
        ThreatCheckWindow,
        ThreatCheckWindow.rules_version == _STALE,
        ThreatCheckWindow.prepared_for_user_id.is_(None),
        ThreatCheckWindow.id.not_in(referenced),
    )
