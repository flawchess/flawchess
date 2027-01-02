"""Rules version on stored keys and the report endpoint (Phase 282 D-11 to D-13, AC-1, AC-2).

A window stores the rules version its key was graded under. Reads serve only the current version,
a prepared session holding an older window is dropped and prepared again, an open session is
played out on its key, and served points never change. A "stale" window is made here by writing an
older version onto a seeded row, so no rule has to change for the test. The version written is
below the regrade floor, the case in which the app still deletes an unserved window.
"""

from __future__ import annotations

import datetime
import random
from collections.abc import Sequence
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.disagree_report import DisagreeReport
from app.models.threat_check import (
    ThreatCheckSession,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
)
from app.repositories import threat_check_repository as repo
from app.services import threat_check_prep as prep
from app.services.threat_check_rules import (
    BETTER_MOVE_POINTS,
    THREAT_POINTS,
    THREAT_REGRADE_FROM_VERSION,
    THREAT_RULES_VERSION,
)
from app.services.threat_check_windows import SlotPlan
from tests.threat_check_api import (
    BASE,
    Q_NONE,
    Q_THREAT,
    T0,
    Clock,
    Ctx,
    Scheduled,
    StubGrader,
    anim,
    answer,
    api_client,
    begin,
    count,
    no_refill,
    open_session,
    pool_windows,
    waste_better_move,
)
from tests.threat_check_seed import (
    SEED_UCIS,
    insert_windows,
    new_window,
    null_moves,
    set_refutation_pv,
)

pytestmark = pytest.mark.usefixtures("scheduled")

# Below the regrade floor: such a window is deleted once no session holds it. One at or above
# the floor waits for the operator's regrade instead (SEED-261220-e4v,
# `tests/routers/test_threat_check_regrade.py`).
_STALE_VERSION = THREAT_REGRADE_FROM_VERSION - 1
# A band no other test seeds a pool window in, so leaked rows cannot join these draws.
_QUIET_LEVEL = 3100


async def _set_version(test_engine: Any, window_ids: Sequence[int], version: int) -> None:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(ThreatCheckWindow)
            .where(ThreatCheckWindow.id.in_(window_ids))
            .values(rules_version=version)
        )


async def _own_windows(ctx: Ctx, user_id: int, plies: Sequence[int]) -> list[int]:
    game_id = await ctx.game(user_id, rating=_QUIET_LEVEL)
    return await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=game_id, question_plies=[ply], questions=[Q_THREAT], prepared_for=user_id
            )
            for ply in plies
        ],
    )


async def _prepared_session(ctx: Ctx, user_id: int, window_ids: Sequence[int]) -> int:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        by_id = {w.window_id: w for w in await repo.own_prepared_windows(session, user_id=user_id)}
        header = await repo.insert_session(
            session,
            user_id=user_id,
            status="prepared",
            windows=[(by_id[wid], True) for wid in window_ids],
            now_utc=None,
        )
        return header.id


# ---------------------------------------------------------------------------
# AC-1: rules version
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_window_is_stored_with_the_current_rules_version(ctx: Ctx) -> None:
    user_id, _ = await ctx.user("tc-rv-store")
    window_ids = await _own_windows(ctx, user_id, [20])
    stored = ThreatCheckWindow.id.in_(window_ids)
    current = ThreatCheckWindow.rules_version == THREAT_RULES_VERSION
    assert await count(ctx.test_engine, ThreatCheckWindow, stored, current) == 1


@pytest.mark.asyncio
async def test_own_and_pool_reads_skip_older_rules(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-rv-stranger")
    user_id, _ = await ctx.user("tc-rv-reads")
    pool_ids = await pool_windows(ctx, stranger_id, 2, elo=_QUIET_LEVEL)
    own_ids = await _own_windows(ctx, user_id, [20, 22])
    await _set_version(ctx.test_engine, [pool_ids[0], own_ids[0]], _STALE_VERSION)
    plan = [SlotPlan("own", "anchored"), SlotPlan("foreign", "anchored")] * 2
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        own = await repo.own_prepared_windows(session, user_id=user_id)
        in_band = await repo.count_pool_in_band(
            session, user_id=user_id, level=_QUIET_LEVEL, band=150, kind="anchored"
        )
        picked = await prep.compose_windows(session, user_id=user_id, plan=plan, level=_QUIET_LEVEL)
    assert [w.window_id for w in own] == [own_ids[1]]
    assert in_band == 1
    assert {w.window_id for w, _ in picked} == {own_ids[1], pool_ids[1]}


@pytest.mark.asyncio
async def test_prepared_session_with_an_older_window_is_dropped_and_prepared_again(
    ctx: Ctx, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, token = await ctx.user("tc-rv-prepared")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(3):
        game_id = await ctx.game(user_id, blunder_ply=anchor, rating=_QUIET_LEVEL)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    fresh_id, stale_id = await _own_windows(ctx, user_id, [20, 22])
    old_session = await _prepared_session(ctx, user_id, [fresh_id, stale_id])
    await _set_version(ctx.test_engine, [stale_id], _STALE_VERSION)
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "new_rng", lambda: random.Random(1))
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")] * 2)
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    async with api_client(token) as client:
        # The stale session is not opened: one fresh window is short of the plan, so the start
        # answers "being prepared" and schedules a preparation.
        assert (await client.post(BASE)).status_code == 409
    assert scheduled.preparations == [user_id]
    gone = ThreatCheckSession.id == old_session
    assert await count(ctx.test_engine, ThreatCheckSession, gone) == 0
    stats = await prep.prepare_next_session(user_id)
    assert stats is not None
    # The stale window is deleted (nothing references it), the fresh one is served again.
    assert await count(ctx.test_engine, ThreatCheckWindow, ThreatCheckWindow.id == stale_id) == 0
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        versions = (
            await session.execute(
                select(ThreatCheckWindow.id, ThreatCheckWindow.rules_version)
                .join(
                    ThreatCheckSessionWindow,
                    ThreatCheckSessionWindow.window_id == ThreatCheckWindow.id,
                )
                .join(
                    ThreatCheckSession,
                    ThreatCheckSession.id == ThreatCheckSessionWindow.session_id,
                )
                .where(
                    ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "prepared"
                )
            )
        ).all()
    assert len(versions) == 2
    assert {version for _, version in versions} == {THREAT_RULES_VERSION}
    assert fresh_id in {window_id for window_id, _ in versions}


@pytest.mark.asyncio
async def test_preparation_drops_a_stale_prepared_session_by_itself(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The landing-load path (D-12, D-18): no Start is needed for the stale session to leave.
    user_id, _ = await ctx.user("tc-rv-prep-drop")
    (stale_id,) = await _own_windows(ctx, user_id, [20])
    old_session = await _prepared_session(ctx, user_id, [stale_id])
    await _set_version(ctx.test_engine, [stale_id], _STALE_VERSION)
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({}))
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    assert await prep.prepare_next_session(user_id) is not None
    assert (
        await count(ctx.test_engine, ThreatCheckSession, ThreatCheckSession.id == old_session) == 0
    )
    assert await count(ctx.test_engine, ThreatCheckWindow, ThreatCheckWindow.id == stale_id) == 0


@pytest.mark.asyncio
async def test_a_prepared_session_opens_under_the_current_points(ctx: Ctx) -> None:
    """The better move went from 1 to 3 points on 2026-12-27, with 242 sessions prepared on prod."""
    user_id, _ = await ctx.user("tc-rv-points")
    window_ids = await _own_windows(ctx, user_id, [20, 22])
    session_id = await _prepared_session(ctx, user_id, window_ids)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(ThreatCheckSessionWindow)
            .where(ThreatCheckSessionWindow.session_id == session_id)
            .values(points_possible=THREAT_POINTS + 1)
        )
    async with maker() as session, session.begin():
        header = await session.get_one(ThreatCheckSession, session_id)
        await repo.activate_prepared(
            session,
            header=header,
            now_utc=T0,
            session_date=T0.date(),
            expires_on=T0.date() + datetime.timedelta(days=1),
        )
    async with maker() as session:
        slots = await repo.session_windows(session, session_id=session_id)
    assert [s.points_possible for s in slots] == [THREAT_POINTS + BETTER_MOVE_POINTS] * 2


@pytest.mark.asyncio
async def test_open_session_keeps_its_key_and_served_points_are_unchanged(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, token = await ctx.user("tc-rv-open")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])])
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        window_id = (
            await session.execute(
                select(ThreatCheckSessionWindow.window_id).where(
                    ThreatCheckSessionWindow.session_id == session_id
                )
            )
        ).scalar_one()
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({}))
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        assert (await answer(client, session_id, 1, "no_threat")).json()["result"] == "correct_none"
        # The rules move on while the session is open: its window is now of an older version.
        await _set_version(ctx.test_engine, [window_id], _STALE_VERSION)
        await prep.prepare_next_session(user_id)
        clock.advance(anim(2) + 1)
        caught = (await answer(client, session_id, 2, "arrow", null_moves(22)[0])).json()
        assert caught["result"] == "caught" and caught["points_awarded"] == THREAT_POINTS
        await waste_better_move(client, session_id)
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
        assert [q["verdict"] for q in solution["questions"]] == ["none", "threat"]
        finished = (await client.post(f"{BASE}/{session_id}/finish")).json()
    # The served window, its key and its points are untouched by the version change and by the
    # preparation's cleanup of unserved older windows.
    assert await count(ctx.test_engine, ThreatCheckWindow, ThreatCheckWindow.id == window_id) == 1
    assert finished["session_points"] == solution["window_points"] == 1 + THREAT_POINTS
    assert finished["points_possible"] == 1 + THREAT_POINTS + BETTER_MOVE_POINTS


# ---------------------------------------------------------------------------
# AC-2: reports
# ---------------------------------------------------------------------------


async def _reports(test_engine: Any, user_id: int) -> list[DisagreeReport]:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        stmt = select(DisagreeReport).where(DisagreeReport.user_id == user_id)
        return list((await session.execute(stmt)).scalars().all())


async def _report(client: Any, session_id: int, body: dict[str, Any], position: int = 0) -> Any:
    return await client.post(f"{BASE}/{session_id}/windows/{position}/reports", json=body)


@pytest.mark.asyncio
async def test_a_nul_character_in_a_comment_is_dropped(ctx: Ctx, clock: Clock) -> None:
    """Review finding (Phase 282): Postgres text cannot hold a NUL, so a comment with one failed
    in the database: a 500 and a Sentry event that any user could trigger at will."""
    user_id, token = await ctx.user("tc-report-nul")
    session_id = await open_session(ctx, user_id, [([20], [Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        await answer(client, session_id, 1, "no_threat")
        await waste_better_move(client, session_id)
        sent = await _report(
            client,
            session_id,
            {"question_idx": 1, "reason": "not_a_threat", "comment": "pinned\x00 knight"},
        )
    assert sent.status_code == 200, sent.text
    assert sent.json()["comment"] == "pinned knight"
    assert [r.comment for r in await _reports(ctx.test_engine, user_id)] == ["pinned knight"]


@pytest.mark.asyncio
async def test_a_reached_question_can_be_reported_once_its_window_ended(
    ctx: Ctx, clock: Clock
) -> None:
    user_id, token = await ctx.user("tc-report")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        # Refused while the window is open: the key is not shown yet (D-13).
        early = await _report(client, session_id, {"question_idx": 1, "reason": "threat_missed"})
        assert early.status_code == 409
        await answer(client, session_id, 1, "no_threat")
        clock.advance(anim(2) + 1)
        await answer(client, session_id, 2, "no_threat")  # missed
        # D-33: still refused, the better move is to be played first.
        waiting = await _report(client, session_id, {"question_idx": 2, "reason": "not_a_threat"})
        assert waiting.status_code == 409
        await waste_better_move(client, session_id)
        first = await _report(
            client,
            session_id,
            {"question_idx": 2, "reason": "not_a_threat", "comment": "  The knight is pinned.  "},
        )
        assert first.status_code == 200, first.text
        assert first.json() == {
            "question_idx": 2,
            "reason": "not_a_threat",
            "comment": "The knight is pinned.",
        }
        rows = await _reports(ctx.test_engine, user_id)
        assert len(rows) == 1
        row = rows[0]
        assert (row.user_id, row.question_idx, row.reason) == (user_id, 2, "not_a_threat")
        assert row.comment == "The knight is pinned."
        assert row.rules_version == THREAT_RULES_VERSION
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
        assert [q["report"] for q in solution["questions"]] == [
            None,
            {"reason": "not_a_threat", "comment": "The knight is pinned."},
        ]
        # A second report on the same question replaces the first; a blank comment is stored as none.
        second = await _report(
            client, session_id, {"question_idx": 2, "reason": "answer_should_count", "comment": " "}
        )
        assert second.status_code == 200
        rows = await _reports(ctx.test_engine, user_id)
        assert [(r.id, r.reason, r.comment) for r in rows] == [
            (row.id, "answer_should_count", None)
        ]
        # Another question of the window is a row of its own.
        assert (
            await _report(client, session_id, {"question_idx": 1, "reason": "threat_missed"})
        ).status_code == 200
        assert len(await _reports(ctx.test_engine, user_id)) == 2


@pytest.mark.asyncio
async def test_report_stores_the_rules_version_of_the_key_it_was_made_against(
    ctx: Ctx, clock: Clock
) -> None:
    user_id, token = await ctx.user("tc-report-version")
    session_id = await open_session(ctx, user_id, [([20], [Q_THREAT])])
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        window_id = (
            await session.execute(
                select(ThreatCheckSessionWindow.window_id).where(
                    ThreatCheckSessionWindow.session_id == session_id
                )
            )
        ).scalar_one()
    await _set_version(ctx.test_engine, [window_id], _STALE_VERSION)
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        await answer(client, session_id, 1, "no_threat")
        await waste_better_move(client, session_id)
        assert (
            await _report(client, session_id, {"question_idx": 1, "reason": "not_a_threat"})
        ).status_code == 200
    assert [r.rules_version for r in await _reports(ctx.test_engine, user_id)] == [_STALE_VERSION]


@pytest.mark.asyncio
async def test_report_refusals(ctx: Ctx, clock: Clock) -> None:
    owner_id, owner_token = await ctx.user("tc-report-owner")
    _, other_token = await ctx.user("tc-report-other")
    session_id = await open_session(ctx, owner_id, [([20, 22], [Q_THREAT, Q_NONE])])
    async with api_client(owner_token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        await answer(client, session_id, 1, "no_threat")  # missed on question 1
        # Phase 283: the sequence goes on after a wrong answer, and nothing of it can be reported
        # while it is played: no key was shown yet.
        open_window = await _report(
            client, session_id, {"question_idx": 1, "reason": "not_a_threat"}
        )
        assert open_window.status_code == 409
        clock.advance(anim(2) + 1)
        await answer(client, session_id, 2, "no_threat")
        await waste_better_move(client, session_id)
        unknown = await _report(client, session_id, {"question_idx": 1, "reason": "too_hard"})
        assert unknown.status_code == 422
        # Phase 292: the reasons of a Sparring turn, and "Other" without a comment.
        for reason in ("critical_guess_wrong", "move_good_enough", "other"):
            refused = await _report(client, session_id, {"question_idx": 1, "reason": reason})
            assert refused.status_code == 422
        long_comment = await _report(
            client,
            session_id,
            {"question_idx": 1, "reason": "not_a_threat", "comment": "x" * 501},
        )
        assert long_comment.status_code == 422
        # A question that does not exist: there is no shown key to disagree with.
        unreached = await _report(client, session_id, {"question_idx": 3, "reason": "not_a_threat"})
        assert unreached.status_code == 404
        no_window = await _report(
            client, session_id, {"question_idx": 1, "reason": "not_a_threat"}, position=5
        )
        assert no_window.status_code == 404
    async with api_client(other_token) as client:
        foreign = await _report(client, session_id, {"question_idx": 1, "reason": "not_a_threat"})
        assert foreign.status_code == 404
    assert await _reports(ctx.test_engine, owner_id) == []
    async with api_client(owner_token) as client:
        other = await _report(
            client, session_id, {"question_idx": 1, "reason": "other", "comment": "Too fast."}
        )
        assert other.status_code == 200


@pytest.mark.asyncio
async def test_deleting_the_session_deletes_its_reports(ctx: Ctx, clock: Clock) -> None:
    # The comment is the user's text: it goes with the session rows (and so with the account).
    user_id, token = await ctx.user("tc-report-cascade")
    session_id = await open_session(ctx, user_id, [([20], [Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        await answer(client, session_id, 1, "no_threat")
        await waste_better_move(client, session_id)
        await _report(client, session_id, {"question_idx": 1, "reason": "threat_missed"})
    assert len(await _reports(ctx.test_engine, user_id)) == 1
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        header = await session.get(ThreatCheckSession, session_id)
        await session.delete(header)
    assert await _reports(ctx.test_engine, user_id) == []
