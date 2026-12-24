"""HTTP tests for the both-modes streak rule (Phase 251, D-02).

The streak ticks on a scheduled day only when every mode with a session size above 0 has a
completed session dated that day. These tests drive the rule through the real routes: compose
and solve today's puzzle session, then read `GET /train/progress`.

Covers:
  - test_day_completion_puzzles_only_waits_for_blunder_check: a streak holder who completes
    today's puzzles while blunder check (size 6) is pending keeps the same streak_count.
  - test_day_completion_blunder_check_off_ticks_on_puzzles: the same flow with blunder check at
    0 ticks the streak by exactly one.
  - test_bc_size_zero_composes_nothing: size 0 makes POST /blunder-check/sessions answer 409
    and writes no session row.
  - test_bc_compose_uses_settings_size: the composed session holds exactly the configured number
    of windows.

Every non-guest Game insert is deleted in `finally` (the eval lottery is global).
"""

from __future__ import annotations

import datetime

import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.main import app
from app.models.blunder_check import BlunderCheckSession
from app.models.drill_session import DrillSession
from app.models.train_settings import TrainSettings
from app.services import blunder_check_selection
from app.services.blunder_check_rules import SlotPlan, WindowShape
from app.services.train_scheduler import (
    ALL_WEEKDAYS_MASK,
    DEFAULT_BLUNDER_CHECK_PER_SESSION,
    DEFAULT_PUZZLES_PER_SESSION,
    DEFAULT_TIMEZONE,
)
from tests.blunder_check_seed import (
    SeedBlunder,
    delete_blunder_check_sessions,
    delete_games,
    flat_evals,
    register_user,
    seed_judged_game,
    with_user_blunder,
)

# Phase 282: these tests are about the puzzle and blunder-check rules, so Threat Check (on by
# default at size 3) is switched off for the settings rows they create.
pytestmark = pytest.mark.usefixtures("threat_check_off")

_SESSIONS = "/api/train/sessions"
_PROGRESS = "/api/train/progress"
_BC_SESSIONS = "/api/blunder-check/sessions"

_STARTING_STREAK = 3
_STARTING_SHIELD = 2
_SEED_PLAYOUT_PLIES = 61
_SEED_FLAT_CP = 0
_SEED_BLUNDER_PLY = 20
_SEED_BLUNDER_DROP_CP = 400
_SEED_BC_GAMES = 8
_CUSTOM_BC_SIZE = 3


@pytest.fixture(autouse=True)
def _filled_sessions(foreign_filler_pool: None) -> None:
    """A user with no games still composes a full session of DEFAULT_PUZZLES_PER_SESSION puzzles:
    the committed stranger pool (tests/conftest.py) is the only filler."""


async def _seed_streak_holder(test_engine, user_id: int, *, bc_size: int) -> None:
    """A streak holder settled through yesterday with the given blunder-check size.

    `blunder_check_streak_from` is NULL (the both-modes rule applies on every day) and the
    eligibility watermark sits at yesterday so today's day is judged normally.
    """
    today = datetime.datetime.now(datetime.timezone.utc).date()
    yesterday = today - datetime.timedelta(days=1)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        stmt = pg_insert(TrainSettings).values(
            user_id=user_id,
            timezone=DEFAULT_TIMEZONE,
            weekday_mask=ALL_WEEKDAYS_MASK,
            puzzles_per_session=DEFAULT_PUZZLES_PER_SESSION,
            streak_count=_STARTING_STREAK,
            shield_level=_STARTING_SHIELD,
            streak_settled_through=yesterday,
            pool_eligible_since=yesterday,
            blunder_check_per_session=bc_size,
            # Phase 282: Threat Check off (the table's default of 3 would make it a required mode).
            threat_check_per_session=0,
            sparring_games_per_day=0,
        )
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["user_id"],
                set_={
                    "streak_count": _STARTING_STREAK,
                    "shield_level": _STARTING_SHIELD,
                    "streak_settled_through": yesterday,
                    "pool_eligible_since": yesterday,
                    "blunder_check_per_session": bc_size,
                    "threat_check_per_session": 0,
                    "sparring_games_per_day": 0,
                },
            )
        )


async def _compose_and_solve_puzzles(token: str, test_engine) -> int:
    """Compose today's puzzle session over HTTP and solve every puzzle. Returns the session id."""
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        compose = await client.post(_SESSIONS, headers=headers)
        assert compose.status_code == 200, compose.text
        body = compose.json()
        session_id = int(body["session_id"])
        last: dict[str, object] = {}
        for position in range(body["puzzle_count"]):
            solve = await client.post(
                f"{_SESSIONS}/{session_id}/solve",
                headers=headers,
                json={
                    "position": position,
                    "guess": "critical",
                    "played_move": "e2e4",
                    "move_quality": "good",
                },
            )
            assert solve.status_code == 200, solve.text
            last = solve.json()
        assert last["session_complete"] is True
    return session_id


async def _progress(token: str) -> dict[str, object]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(_PROGRESS, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    return dict(resp.json())


async def _delete_drill_sessions(test_engine, session_ids: list[int]) -> None:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(delete(DrillSession).where(DrillSession.id.in_(session_ids)))


@pytest.mark.asyncio
async def test_day_completion_puzzles_only_ticks_with_blunder_check_on(test_engine) -> None:
    """282 D-30: completing today's puzzles with blunder check on and not started ticks the
    streak by one (under the every-mode rule it waited for blunder check)."""
    user_id, token = await register_user("two-mode-wait", beta=False, test_engine=test_engine)
    await _seed_streak_holder(test_engine, user_id, bc_size=DEFAULT_BLUNDER_CHECK_PER_SESSION)
    session_ids: list[int] = []
    try:
        session_ids.append(await _compose_and_solve_puzzles(token, test_engine))
        progress = await _progress(token)
        assert progress["session_streak_count"] == _STARTING_STREAK + 1
        assert progress["shield_level"] == _STARTING_SHIELD + 1
        assert progress["day_complete"] is True
    finally:
        await _delete_drill_sessions(test_engine, session_ids)


@pytest.mark.asyncio
async def test_day_completion_blunder_check_off_ticks_on_puzzles(test_engine) -> None:
    """With blunder check at 0 the puzzle-only completion ticks the streak by exactly one."""
    user_id, token = await register_user("two-mode-off", beta=False, test_engine=test_engine)
    await _seed_streak_holder(test_engine, user_id, bc_size=0)
    session_ids: list[int] = []
    try:
        session_ids.append(await _compose_and_solve_puzzles(token, test_engine))
        progress = await _progress(token)
        assert progress["session_streak_count"] == _STARTING_STREAK + 1
        assert progress["shield_level"] == _STARTING_SHIELD + 1
    finally:
        await _delete_drill_sessions(test_engine, session_ids)


async def _seed_bc_supply(test_engine, user_id: int) -> list[int]:
    """Seed enough own judged games that blunder-check composition has windows to pick."""
    game_ids: list[int] = []
    evals = with_user_blunder(
        flat_evals(_SEED_PLAYOUT_PLIES, _SEED_FLAT_CP), _SEED_BLUNDER_PLY, _SEED_BLUNDER_DROP_CP
    )
    for _ in range(_SEED_BC_GAMES):
        game_ids.append(
            await seed_judged_game(
                test_engine,
                user_id=user_id,
                evals_cp=evals,
                blunders=[SeedBlunder(ply=_SEED_BLUNDER_PLY)],
            )
        )
    return game_ids


async def _bc_session_count(test_engine, user_id: int) -> int:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        return (
            await session.execute(
                select(func.count())
                .select_from(BlunderCheckSession)
                .where(BlunderCheckSession.user_id == user_id)
            )
        ).scalar_one()


@pytest.mark.asyncio
async def test_bc_size_zero_composes_nothing(test_engine) -> None:
    """D-04: at blunder_check_per_session = 0, Start answers 409 and writes no session row."""
    user_id, token = await register_user("two-mode-bc0", beta=True, test_engine=test_engine)
    await _seed_streak_holder(test_engine, user_id, bc_size=0)
    game_ids = await _seed_bc_supply(test_engine, user_id)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(_BC_SESSIONS, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 409, resp.text
        assert await _bc_session_count(test_engine, user_id) == 0
    finally:
        await delete_games(test_engine, game_ids)


@pytest.mark.asyncio
async def test_bc_compose_uses_settings_size(test_engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """D-04: the composed session holds at most the user's configured number of windows.

    Supply is made deterministic (W-05): every slot is forced to an own blunder window, so the
    random slot-shape draw cannot come up short over the few seeded own games and turn the
    compose into a 409 under heavy `-n auto` runs. The size handed to the composer is also
    captured: a regression that ignores the settings row cannot hide behind a short pool.
    """
    shape = WindowShape(3, 1)
    monkeypatch.setattr(
        blunder_check_selection, "draw_slot_plan", lambda rng: SlotPlan("own", shape)
    )
    monkeypatch.setattr(blunder_check_selection, "draw_blunder_shape", lambda rng: shape)
    monkeypatch.setattr(blunder_check_selection, "draw_herring_shape", lambda rng: shape)
    seen_counts: list[int | None] = []
    original = blunder_check_selection.compose_windows

    async def spy(*args: object, **kwargs: object):  # noqa: ANN202 - passthrough wrapper
        count = kwargs.get("count")
        seen_counts.append(count if isinstance(count, int) else None)
        return await original(*args, **kwargs)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(blunder_check_selection, "compose_windows", spy)
    user_id, token = await register_user("two-mode-bc3", beta=True, test_engine=test_engine)
    await _seed_streak_holder(test_engine, user_id, bc_size=_CUSTOM_BC_SIZE)
    game_ids = await _seed_bc_supply(test_engine, user_id)
    session_ids: list[int] = []
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(_BC_SESSIONS, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        session_ids.append(int(body["session_id"]))
        assert body["window_count"] == _CUSTOM_BC_SIZE
        assert seen_counts == [_CUSTOM_BC_SIZE]
    finally:
        await delete_blunder_check_sessions(test_engine, session_ids)
        await delete_games(test_engine, game_ids)
