"""Fixtures of the Threat Check API tests, shared by the router test modules (Phase 282).

`scheduled` is not autouse here: a module that wants no background preparation in any of its tests
declares `pytestmark = pytest.mark.usefixtures("scheduled")`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import pytest
import pytest_asyncio

from app.core.dev_clock import dev_now_utc
from app.main import app
from app.services import threat_check_prep as prep
from tests.blunder_check_seed import delete_games
from tests.threat_check_api import Clock, Ctx, Scheduled
from tests.threat_check_seed import delete_threat_check_rows


@pytest.fixture
def clock() -> Iterator[Clock]:
    c = Clock()
    app.dependency_overrides[dev_now_utc] = lambda: c.now
    yield c
    app.dependency_overrides.pop(dev_now_utc, None)


@pytest.fixture
def scheduled(monkeypatch: pytest.MonkeyPatch) -> Scheduled:
    """No background task runs in these tests; the calls are recorded instead."""
    rec = Scheduled()
    monkeypatch.setattr(prep, "schedule_preparation", rec.preparations.append)
    monkeypatch.setattr(prep, "schedule_top_up", rec.top_ups.append)
    monkeypatch.setattr(prep, "schedule_pool_refill", lambda uid, level: rec.refills.append(uid))
    return rec


@pytest_asyncio.fixture
async def ctx(test_engine) -> AsyncIterator[Ctx]:
    c = Ctx(test_engine=test_engine)
    try:
        yield c
    finally:
        await delete_threat_check_rows(test_engine, user_ids=c.user_ids, game_ids=c.game_ids)
        await delete_games(test_engine, c.game_ids)
