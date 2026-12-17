"""The landing prepares a first Threat Check session (Phase 282 D-18, AC-11).

The Train landing sends `POST /threat-check/sessions/prepare`, which schedules a preparation when
the mode is on and the trainer has neither an open session of today nor a prepared one of the
current rules, at most once per cooldown. The nav badge's `GET /train/progress` schedules nothing
(review fix, Phase 282). The other tests of the suite never spawn that run
(`_no_landing_preparation` in `tests/conftest.py`); this module opts in with
`real_landing_preparation`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.threat_check import ThreatCheckSession, ThreatCheckWindow
from app.repositories import threat_check_repository as repo
from app.services import threat_check_prep as prep
from app.services import threat_check_service
from app.services.threat_check_rules import LANDING_PREP_COOLDOWN_S, THREAT_RULES_VERSION
from app.services.threat_check_windows import SlotPlan
from tests.threat_check_api import (
    BASE,
    Q_NONE,
    Clock,
    Ctx,
    StubGrader,
    api_client,
    count,
    no_refill,
    open_session,
    set_train_settings,
    stock_windows,
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.usefixtures("scheduled", "clock", "real_landing_preparation"),
]

_PROGRESS = "/api/train/progress"
_PREPARE = f"{BASE}/prepare"
_ONE_DAY_S = 24 * 60 * 60
_SIZE = 3


@pytest.fixture
def spawned(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The preparations the landing scheduled; no task runs. The cooldown starts empty."""
    calls: list[int] = []

    def _record(user_id: int, kind: str, level: float = 0.0) -> None:
        assert kind == "prepare"
        calls.append(user_id)

    monkeypatch.setattr(prep, "_spawn", _record)
    monkeypatch.setattr(prep, "_landing_scheduled_at", {})
    return calls


async def _load_landing(token: str) -> dict[str, Any]:
    """What the Train landing sends: its progress read and the request to prepare a session."""
    async with api_client(token) as client:
        response = await client.get(_PROGRESS)
        prepared = await client.post(_PREPARE)
    assert response.status_code == 200, response.text
    assert prepared.status_code == 204, prepared.text
    return response.json()


async def _prepared_session(ctx: Ctx, user_id: int, window_ids: Sequence[int]) -> None:
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        by_id = {w.window_id: w for w in await repo.own_prepared_windows(session, user_id=user_id)}
        await repo.insert_session(
            session,
            user_id=user_id,
            status="prepared",
            windows=[(by_id[wid], True) for wid in window_ids],
            now_utc=None,
        )


async def test_loading_the_landing_schedules_a_preparation_once(
    ctx: Ctx, spawned: list[int]
) -> None:
    user_id, token = await ctx.user("tc-land-once")
    progress = await _load_landing(token)
    assert progress["modes"]["threat_check"]["state"] == "pending"
    assert spawned == [user_id]
    # The landing reads its progress again on every focus: no second run inside the cooldown.
    await _load_landing(token)
    await _load_landing(token)
    assert spawned == [user_id]


async def test_the_progress_read_alone_prepares_nothing(ctx: Ctx, spawned: list[int]) -> None:
    """Review finding (Phase 282): the preparation hung on `GET /train/progress`, which the nav
    badge reads on every page. Every user's first page view after a deploy started engine
    searches in the API process, whether or not they ever open Train."""
    _, token = await ctx.user("tc-land-badge")
    async with api_client(token) as client:
        for _ in range(3):
            assert (await client.get(_PROGRESS)).status_code == 200
    assert spawned == []


async def test_an_open_session_of_a_day_that_has_passed_does_not_count(
    ctx: Ctx, clock: Clock, spawned: list[int]
) -> None:
    """Review finding (Phase 282): a session left unfinished yesterday is closed by the next
    Start, so it is no session to start. Counting it left the trainer without a prepared
    session, and that Start composed one on the spot, without windows from the own games."""
    user_id, token = await ctx.user("tc-land-stale-open")
    await open_session(ctx, user_id, [([20], [Q_NONE])])
    await _load_landing(token)
    assert spawned == []
    clock.advance(_ONE_DAY_S)
    await _load_landing(token)
    assert spawned == [user_id]


async def test_a_new_run_is_scheduled_once_the_cooldown_has_passed(
    ctx: Ctx, spawned: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, token = await ctx.user("tc-land-cooldown")
    now = [1000.0]
    monkeypatch.setattr(prep.time, "monotonic", lambda: now[0])
    await _load_landing(token)
    now[0] += LANDING_PREP_COOLDOWN_S - 1
    await _load_landing(token)
    assert spawned == [user_id]
    now[0] += 1
    await _load_landing(token)
    assert spawned == [user_id, user_id]


async def test_the_cooldown_is_per_trainer(ctx: Ctx, spawned: list[int]) -> None:
    first_id, first_token = await ctx.user("tc-land-first")
    second_id, second_token = await ctx.user("tc-land-second")
    await _load_landing(first_token)
    await _load_landing(second_token)
    assert spawned == [first_id, second_id]


async def test_nothing_is_prepared_while_the_mode_is_off(ctx: Ctx, spawned: list[int]) -> None:
    user_id, token = await ctx.user("tc-land-off")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=0)
    progress = await _load_landing(token)
    assert progress["modes"]["threat_check"]["state"] == "off"
    assert spawned == []


async def test_nothing_is_prepared_while_a_session_is_open(ctx: Ctx, spawned: list[int]) -> None:
    user_id, token = await ctx.user("tc-land-open")
    await open_session(ctx, user_id, [([20], [Q_NONE])])
    progress = await _load_landing(token)
    # Opened but not played yet: the card still says "pending", so the state alone cannot tell.
    assert progress["modes"]["threat_check"]["state"] == "pending"
    assert spawned == []


async def test_a_prepared_session_of_the_current_rules_is_enough(
    ctx: Ctx, spawned: list[int]
) -> None:
    user_id, token = await ctx.user("tc-land-prepared")
    window_ids = await stock_windows(ctx, user_id, _SIZE)
    await _prepared_session(ctx, user_id, window_ids)
    await _load_landing(token)
    assert spawned == []


async def test_a_session_prepared_under_older_rules_counts_as_none(
    ctx: Ctx, spawned: list[int]
) -> None:
    user_id, token = await ctx.user("tc-land-stale")
    window_ids = await stock_windows(ctx, user_id, _SIZE)
    await _prepared_session(ctx, user_id, window_ids)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(ThreatCheckWindow)
            .where(ThreatCheckWindow.id == window_ids[0])
            .values(rules_version=THREAT_RULES_VERSION - 1)
        )
    await _load_landing(token)
    assert spawned == [user_id]


async def test_no_second_run_while_one_is_in_progress(
    ctx: Ctx, spawned: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, token = await ctx.user("tc-land-running")
    monkeypatch.setattr(prep, "_preparing", {user_id})
    await _load_landing(token)
    assert spawned == []


async def test_a_guest_gets_a_preparation_too(ctx: Ctx, spawned: list[int]) -> None:
    user_id, token = await ctx.user("tc-land-guest", guest=True)
    await _load_landing(token)
    assert spawned == [user_id]


async def test_the_landing_load_leaves_a_session_the_first_start_opens(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end with the real task: load the landing, let the run finish, then Start opens the
    prepared session at once (no "being prepared", nothing built inside the request)."""
    user_id, token = await ctx.user("tc-land-e2e")
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=_SIZE)
    window_ids = await stock_windows(ctx, user_id, _SIZE)
    all_own = [SlotPlan("own", "anchored")] * _SIZE
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: all_own[:size])
    monkeypatch.setattr(threat_check_service, "draw_slot_plan", lambda rng, size: all_own[:size])
    grader = StubGrader({})
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    monkeypatch.setattr(prep, "_landing_scheduled_at", {})
    prepared = (ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "prepared")
    assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 0

    await _load_landing(token)
    await asyncio.gather(*list(prep._background))

    assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 1
    async with api_client(token) as client:
        started = await client.post(BASE)
    assert started.status_code == 200, started.text
    assert started.json()["window_count"] == _SIZE
    assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 0
    opened = (ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "open")
    assert await count(ctx.test_engine, ThreatCheckSession, *opened) == 1
    # The stock was enough: the run searched nothing.
    assert grader.searches == 0
    assert len(window_ids) == _SIZE
