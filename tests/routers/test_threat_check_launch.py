"""Threat Check for everyone (Phase 282 D-21, AC-9).

The session routes take any authenticated user, guests included; `position-threats` is for
admins only. A guest plays windows from the pool only, also when the plan draws own slots and the
guest has games of their own, and a preparation never builds a window from a guest's games.

That a guest is on no board is covered by
`tests/routers/test_train_leaderboard.py::test_tc_boards_guest_viewer_sees_a_private_row`.
"""

from __future__ import annotations

import random

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.threat_check import ThreatCheckSession, ThreatCheckWindow
from app.repositories import threat_check_repository as repo
from app.services import threat_check_prep as prep
from app.services import threat_check_service
from app.services.threat_check_windows import SlotPlan
from tests.threat_check_api import (
    BASE,
    Ctx,
    StubGrader,
    api_client,
    count,
    no_refill,
    play_window,
    pool_windows,
    set_train_settings,
    stock_windows,
)
from tests.threat_check_seed import SEED_UCIS, set_refutation_pv

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("scheduled", "clock")]

_THREATS = "/api/threat-check/position-threats"
_START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
_SIZE = 3


def _all_own(rng: object, size: int) -> list[SlotPlan]:
    return [SlotPlan("own", "anchored")] * size


@pytest.fixture
def own_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every drawn slot asks for an own window, so a guest's plan has to be turned around."""
    monkeypatch.setattr(threat_check_service, "draw_slot_plan", _all_own)
    monkeypatch.setattr(prep, "draw_slot_plan", _all_own)


async def _slots(ctx: Ctx, session_id: int) -> list[tuple[int, bool]]:
    """(window id, served as own) of the session's slots, in order."""
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        rows = await repo.session_windows(session, session_id=session_id)
        return [(row.window_id, row.is_own) for row in rows]


@pytest.mark.usefixtures("own_plan")
async def test_a_user_without_the_beta_flag_plays_a_session_to_its_score(ctx: Ctx) -> None:
    user_id, token = await ctx.user("tc-launch-nobeta", beta=False)
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=_SIZE)
    await stock_windows(ctx, user_id, _SIZE)
    async with api_client(token) as client:
        started = await client.post(BASE)
        assert started.status_code == 200, started.text
        session_id = started.json()["session_id"]
        assert started.json()["window_count"] == _SIZE
        assert (await client.get(f"{BASE}/open")).status_code == 200
        for position in range(_SIZE):
            await play_window(client, session_id, position)
            solution = await client.get(f"{BASE}/{session_id}/windows/{position}/solution")
            assert solution.status_code == 200, solution.text
        finished = await client.post(f"{BASE}/{session_id}/finish")
        assert finished.status_code == 200, finished.text
        # `play_window` answers every question right and misses the better move (D-33):
        # 1 of 4 points per window.
        assert finished.json()["score_pct"] == 25
        # The analysis board's arrows are for admins only (D-50).
        assert (await client.get(_THREATS, params={"fen": _START_FEN})).status_code == 403


@pytest.mark.usefixtures("own_plan")
async def test_a_guest_plays_a_session_of_foreign_windows_only(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-launch-owner")
    guest_id, token = await ctx.user("tc-launch-guest", beta=False, guest=True)
    await set_train_settings(ctx.test_engine, guest_id, threat_check_per_session=_SIZE)
    await pool_windows(ctx, owner_id, _SIZE)
    # A guest can import games. Windows of their own must never reach their session, not even
    # with a plan of own slots and a stock to serve them from.
    own_ids = await stock_windows(ctx, guest_id, _SIZE)
    async with api_client(token) as client:
        started = await client.post(BASE)
        assert started.status_code == 200, started.text
        session_id = started.json()["session_id"]
        slots = await _slots(ctx, session_id)
        assert len(slots) == _SIZE
        assert [is_own for _, is_own in slots] == [False] * _SIZE
        assert not {window_id for window_id, _ in slots} & set(own_ids)
        begun = await client.post(f"{BASE}/{session_id}/windows/0/start")
        assert begun.status_code == 200, begun.text
        assert (await client.get(_THREATS, params={"fen": _START_FEN})).status_code == 403


async def test_a_guests_plan_is_all_foreign_and_a_registered_users_is_kept(ctx: Ctx) -> None:
    user_id, _ = await ctx.user("tc-launch-plan", beta=False)
    guest_id, _ = await ctx.user("tc-launch-plan-guest", beta=False, guest=True)
    drawn = [SlotPlan("own", "anchored"), SlotPlan("foreign", "anchored")]
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        assert await prep.plan_for_trainer(session, user_id=user_id, plan=drawn) == drawn
        assert await prep.plan_for_trainer(session, user_id=guest_id, plan=drawn) == [
            SlotPlan("foreign", "anchored"),
            SlotPlan("foreign", "anchored"),
        ]


@pytest.mark.parametrize("guest", [True, False])
async def test_a_preparation_builds_own_windows_for_a_registered_user_only(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch, guest: bool
) -> None:
    """The pool gives nothing here, so every slot falls back to the trainer's own games (D-64).
    A registered user gets windows built from them; a guest's games are left alone."""
    user_id, _ = await ctx.user("tc-launch-prep", beta=False, guest=guest)
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(2):
        game_id = await ctx.game(user_id, blunder_ply=anchor)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    grader = StubGrader({anchor: refutation})
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "new_rng", lambda: random.Random(1))
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")] * 2)
    monkeypatch.setattr(prep, "refill_pool", no_refill)

    async def empty_pool(*args: object, **kwargs: object) -> list[object]:
        return []

    monkeypatch.setattr(repo, "pool_windows", empty_pool)
    await prep.prepare_next_session(user_id)
    own = (ThreatCheckWindow.prepared_for_user_id == user_id,)
    prepared = (ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "prepared")
    if guest:
        assert grader.searches == 0
        assert await count(ctx.test_engine, ThreatCheckWindow, *own) == 0
        assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 0
    else:
        assert await count(ctx.test_engine, ThreatCheckWindow, *own) == 2
        assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 1
