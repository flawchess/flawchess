"""Integration tests for the blunder-check router's access rules and open-session read.

Coverage:
- test_open_session_anon_401          : no token -> 401
- test_open_session_non_beta_200_null : logged-in user with beta_enabled false -> 200 (D-18)
- test_guest_*                        : a guest uses the routes and composes at the stored level (D-17, D-18)
- test_non_beta_*                     : a non-beta registered user composes a session (D-18)
- test_open_session_beta_no_session_null : beta user without a session -> 200, body null
- test_open_session_beta_returns_progress : exact response key sets, derived fields
- test_open_session_never_returns_other_users_session : user-id scoping (T-249-03)
"""

from __future__ import annotations

import asyncio
import datetime
import random
import uuid

import chess
import httpx
import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.dev_clock import dev_now_utc
from app.main import app
from app.models.blunder_check import (
    BlunderCheckSession,
    BlunderCheckWindow,
    WindowCase,
    WindowOutcome,
)
from app.models.train_settings import TrainSettings
from app.models.user import User
from app.services import blunder_check_selection
from app.services.blunder_check_candidates import points_possible
from app.services.blunder_check_rules import BLUNDER_CHECK_SESSION_WINDOWS, SlotPlan, WindowShape
from app.services.train_scheduler import session_window
from tests.blunder_check_seed import (
    SeedBlunder,
    delete_blunder_check_sessions,
    delete_games,
    flat_evals,
    register_user,
    seed_judged_game,
    with_user_blunder,
)

_URL = "/api/blunder-check/sessions/open"
_START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
_SESSION_KEYS = {
    "session_id",
    "window_count",
    "current_position",
    "session_points",
    "windows",
    "completed",
}
_WINDOW_KEYS = {"position", "state", "outcome", "points_scored"}
_TS = datetime.datetime(2026, 11, 10, 12, 0, tzinfo=datetime.timezone.utc)


async def _register(prefix: str, *, beta: bool, test_engine) -> tuple[int, str]:
    """Register + log in a user over HTTP; optionally flip beta_enabled via direct UPDATE."""
    email = f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"
    password = "testpass123!"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        reg = await client.post("/api/auth/register", json={"email": email, "password": password})
        assert reg.status_code in (200, 201), reg.text
        user_id = int(reg.json()["id"])
        login = await client.post(
            "/api/auth/jwt/login", data={"username": email, "password": password}
        )
        assert login.status_code == 200, login.text
        token = str(login.json()["access_token"])
    if beta:
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with maker() as session:
            await session.execute(update(User).where(User.id == user_id).values(beta_enabled=True))
            await session.commit()
    return user_id, token


async def _insert_session(
    test_engine, user_id: int, outcomes: list[WindowOutcome | None], points: list[int]
) -> int:
    """Insert an open session with one window per outcome. Returns the session id."""
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        async with session.begin():
            # GET /open runs on the real clock here, so date the row with the real UTC day.
            today = datetime.datetime.now(datetime.timezone.utc).date()
            header = BlunderCheckSession(
                user_id=user_id,
                window_count=len(outcomes),
                session_date=today,
                expires_on=today + datetime.timedelta(days=1),
            )
            session.add(header)
            await session.flush()
            for position, (outcome, scored) in enumerate(zip(outcomes, points, strict=True)):
                session.add(
                    BlunderCheckWindow(
                        session_id=header.id,
                        position=position,
                        user_id=user_id,
                        game_id=None,
                        is_own=True,
                        window_length=3,
                        blunder_position=None,
                        first_ply=10,
                        blunder_ply=None,
                        window_case=int(WindowCase.HERRING),
                        start_fen=_START_FEN,
                        move_ucis="e2e4 e7e5 g1f3",
                        lead_in_plies=0,
                        points_possible=3,
                        points_scored=scored,
                        outcome=None if outcome is None else int(outcome),
                        started_at=_TS if outcome is not None else None,
                    )
                )
            return header.id


async def _delete_sessions(test_engine, session_ids: list[int]) -> None:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        async with session.begin():
            await session.execute(
                delete(BlunderCheckSession).where(BlunderCheckSession.id.in_(session_ids))
            )


async def _get(token: str | None) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(_URL, headers=headers)


@pytest.mark.asyncio
async def test_open_session_anon_401() -> None:
    assert (await _get(None)).status_code == 401


@pytest.mark.asyncio
async def test_open_session_non_beta_200_null(test_engine) -> None:
    """D-18: the beta gate is gone, so a non-beta user reads the open session (null here)."""
    _, token = await _register("bc-nonbeta", beta=False, test_engine=test_engine)
    resp = await _get(token)
    assert resp.status_code == 200, resp.text
    assert resp.json() is None


@pytest.mark.asyncio
async def test_guest_open_session_200_null(test_engine) -> None:
    """D-18: a guest reads the open session too."""
    _, token = await register_user("bc-guest-open", beta=False, test_engine=test_engine, guest=True)
    resp = await _get(token)
    assert resp.status_code == 200, resp.text
    assert resp.json() is None


@pytest.mark.asyncio
async def test_open_session_beta_no_session_null(test_engine) -> None:
    _, token = await _register("bc-beta-empty", beta=True, test_engine=test_engine)
    resp = await _get(token)
    assert resp.status_code == 200
    assert resp.json() is None


@pytest.mark.asyncio
async def test_open_session_beta_returns_progress(test_engine) -> None:
    user_id, token = await _register("bc-beta-progress", beta=True, test_engine=test_engine)
    session_id = await _insert_session(
        test_engine, user_id, [WindowOutcome.FALSE_ALARM, None], points=[3, 0]
    )
    # A false-alarm window is done; a caught or missed one stays current until its better move
    # is played (covered by the solution-router tests).
    try:
        resp = await _get(token)
    finally:
        await _delete_sessions(test_engine, [session_id])
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == _SESSION_KEYS
    assert body["session_id"] == session_id
    assert body["window_count"] == 2
    assert body["current_position"] == 1
    assert body["session_points"] == 3
    assert [set(w) for w in body["windows"]] == [_WINDOW_KEYS, _WINDOW_KEYS]
    assert body["windows"][0] == {
        "position": 0,
        "state": "ended",
        "outcome": "false_alarm",
        "points_scored": 3,
    }
    assert body["windows"][1]["state"] == "pending"
    assert body["windows"][1]["outcome"] is None


@pytest.mark.asyncio
async def test_open_session_never_returns_other_users_session(test_engine) -> None:
    owner_id, _ = await _register("bc-owner", beta=True, test_engine=test_engine)
    _, other_token = await _register("bc-other", beta=True, test_engine=test_engine)
    session_id = await _insert_session(test_engine, owner_id, [None], points=[0])
    try:
        resp = await _get(other_token)
    finally:
        await _delete_sessions(test_engine, [session_id])
    assert resp.status_code == 200
    assert resp.json() is None


# ---------------------------------------------------------------------------
# POST /sessions (plan 03 tracer): compose + persist from the user's own games
# ---------------------------------------------------------------------------

_START_URL = "/api/blunder-check/sessions"
_FORBIDDEN_KEYS = {"game_id", "ply", "case", "is_own"}
_USER_BLUNDER_PLY = 40  # user is white (even plies); 20 clean user moves precede it
_BLUNDER_DROP_CP = 600
_SEED_GAMES = 7
_RNG_SEED = 7


def _all_keys(value: object) -> set[str]:
    """Every dict key anywhere in a JSON value."""
    keys: set[str] = set()
    if isinstance(value, dict):
        keys |= set(value)
        for child in value.values():
            keys |= _all_keys(child)
    elif isinstance(value, list):
        for child in value:
            keys |= _all_keys(child)
    return keys


async def _seed_own_games(test_engine, user_id: int, count: int) -> list[int]:
    """`count` fully evaluated own games: a long clean stretch, then one findable user blunder."""
    evals = with_user_blunder(flat_evals(61, 0), _USER_BLUNDER_PLY, _BLUNDER_DROP_CP)
    return [
        await seed_judged_game(
            test_engine,
            user_id=user_id,
            evals_cp=evals,
            blunders=[SeedBlunder(ply=_USER_BLUNDER_PLY)],
        )
        for _ in range(count)
    ]


def _force_own_blunder_slots(monkeypatch) -> None:
    """Every slot is an own blunder window: these tests cover persistence and the API, not the
    mix (250 D-15 converts own slots to foreign, never the reverse, so a random plan with
    foreign slots would shorten a session that only has own supply)."""
    shape = WindowShape(3, 1)
    monkeypatch.setattr(
        blunder_check_selection, "draw_slot_plan", lambda rng: SlotPlan("own", shape)
    )
    monkeypatch.setattr(blunder_check_selection, "draw_blunder_shape", lambda rng: shape)
    monkeypatch.setattr(blunder_check_selection, "draw_herring_shape", lambda rng: shape)


async def _post(token: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(_START_URL, headers={"Authorization": f"Bearer {token}"})


async def _windows_of(test_engine, session_id: int) -> list[BlunderCheckWindow]:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        rows = (
            await session.execute(
                select(BlunderCheckWindow)
                .where(BlunderCheckWindow.session_id == session_id)
                .order_by(BlunderCheckWindow.position)
            )
        ).scalars()
        return list(rows)


def _board_at_ply(window: BlunderCheckWindow, ply: int) -> chess.Board:
    """Replay the window snapshot to the board BEFORE the move at `ply`."""
    board = chess.Board(window.start_fen)
    lead_start = window.first_ply - window.lead_in_plies
    for uci in window.move_ucis.split()[: ply - lead_start]:
        move = chess.Move.from_uci(uci)
        assert move in board.legal_moves
        board.push(move)
    return board


@pytest.mark.asyncio
async def test_start_session_composes_six_own_windows(test_engine, monkeypatch) -> None:
    _force_own_blunder_slots(monkeypatch)
    monkeypatch.setattr(
        blunder_check_selection, "new_session_rng", lambda: random.Random(_RNG_SEED)
    )
    user_id, token = await _register("bc-start", beta=True, test_engine=test_engine)
    game_ids = await _seed_own_games(test_engine, user_id, _SEED_GAMES)
    session_id: int | None = None
    try:
        resp = await _post(token)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        session_id = body["session_id"]
        assert body["window_count"] == BLUNDER_CHECK_SESSION_WINDOWS
        assert set(body) == _SESSION_KEYS
        assert not (_all_keys(body) & _FORBIDDEN_KEYS)
        windows = await _windows_of(test_engine, session_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, game_ids)
    assert [w.position for w in windows] == list(range(BLUNDER_CHECK_SESSION_WINDOWS))
    assert len({w.game_id for w in windows}) == BLUNDER_CHECK_SESSION_WINDOWS
    for window in windows:
        assert window.is_own is True
        chess.Board(window.start_fen)  # parses
        expected = points_possible(WindowShape(window.window_length, window.blunder_position))
        assert window.points_possible == expected
        last_judged = window.blunder_ply if window.blunder_ply is not None else window.first_ply
        _board_at_ply(window, last_judged)  # every snapshot move up to it is legal
        if window.blunder_ply is not None:
            board = _board_at_ply(window, window.blunder_ply)
            assert window.key_uci is not None
            assert chess.Move.from_uci(window.key_uci) in board.legal_moves


_AUCKLAND_TZ = "Pacific/Auckland"
# 20:00 UTC on Nov 10 is already Nov 11 in Auckland (UTC+13 in southern summer).
_AUCKLAND_NOW_UTC = datetime.datetime(2026, 11, 10, 20, 0, tzinfo=datetime.timezone.utc)
_AUCKLAND_LOCAL_DAY = datetime.date(2026, 11, 11)


@pytest.mark.asyncio
async def test_start_session_dated_local_today(test_engine, monkeypatch) -> None:
    """Phase 251 tracer: a started session carries the user's LOCAL day and its window."""
    _force_own_blunder_slots(monkeypatch)
    monkeypatch.setattr(
        blunder_check_selection, "new_session_rng", lambda: random.Random(_RNG_SEED)
    )
    user_id, token = await _register("bc-start-dated", beta=True, test_engine=test_engine)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        async with session.begin():
            session.add(TrainSettings(user_id=user_id, timezone=_AUCKLAND_TZ))
    game_ids = await _seed_own_games(test_engine, user_id, _SEED_GAMES)
    session_id: int | None = None
    app.dependency_overrides[dev_now_utc] = lambda: _AUCKLAND_NOW_UTC
    try:
        resp = await _post(token)
        assert resp.status_code == 200, resp.text
        session_id = resp.json()["session_id"]
        async with maker() as session:
            header = (
                await session.execute(
                    select(BlunderCheckSession).where(BlunderCheckSession.id == session_id)
                )
            ).scalar_one()
            weekday_mask = (
                await session.execute(
                    select(TrainSettings.weekday_mask).where(TrainSettings.user_id == user_id)
                )
            ).scalar_one()
    finally:
        app.dependency_overrides.pop(dev_now_utc, None)
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, game_ids)
    assert header.session_date == _AUCKLAND_LOCAL_DAY  # the local day, not the UTC day
    assert header.expires_on == session_window(_AUCKLAND_LOCAL_DAY, weekday_mask)


_TWO_DAYS = datetime.timedelta(days=2)


@pytest.mark.asyncio
async def test_start_after_window_expires_old_session_and_composes_new(
    test_engine, monkeypatch
) -> None:
    """Start past the window expires the stale open session (D-01: shown windows stay)."""
    _force_own_blunder_slots(monkeypatch)
    monkeypatch.setattr(
        blunder_check_selection, "new_session_rng", lambda: random.Random(_RNG_SEED)
    )
    user_id, token = await _register("bc-start-expire", beta=True, test_engine=test_engine)
    game_ids = await _seed_own_games(test_engine, user_id, _SEED_GAMES)
    # One shown and one never-started window; dated today on the real clock, expiring tomorrow.
    stale_id = await _insert_session(test_engine, user_id, [None, WindowOutcome.CLEARED], [0, 3])
    fresh_id: int | None = None
    real_now = datetime.datetime.now(datetime.timezone.utc)
    app.dependency_overrides[dev_now_utc] = lambda: real_now + _TWO_DAYS
    try:
        resp = await _post(token)
        assert resp.status_code == 200, resp.text
        fresh_id = resp.json()["session_id"]
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with maker() as session:
            stale_status = (
                await session.execute(
                    select(BlunderCheckSession.status).where(BlunderCheckSession.id == stale_id)
                )
            ).scalar_one()
        stale_windows = await _windows_of(test_engine, stale_id)
    finally:
        app.dependency_overrides.pop(dev_now_utc, None)
        await delete_blunder_check_sessions(
            test_engine, [stale_id] + ([fresh_id] if fresh_id else [])
        )
        await delete_games(test_engine, game_ids)
    assert fresh_id != stale_id
    assert stale_status == "expired"
    # Only the window that was shown (position 1, outcome set) stays stored.
    assert [w.position for w in stale_windows] == [1]


_LEVEL_RATINGS = {"beginner": 1000, "intermediate": 1500, "advanced": 2000}
_GUEST_FOREIGN_GAMES = 8
_ELO_ROUNDING_SLACK = 1


async def _seed_foreign_games(test_engine, owner_id: int, count: int, rating: int) -> list[int]:
    """`count` fully evaluated games of another user, both players rated `rating`."""
    evals = with_user_blunder(flat_evals(61, 0), _USER_BLUNDER_PLY, _BLUNDER_DROP_CP)
    return [
        await seed_judged_game(
            test_engine,
            user_id=owner_id,
            evals_cp=evals,
            blunders=[SeedBlunder(ply=_USER_BLUNDER_PLY)],
            white_rating=rating,
            black_rating=rating,
        )
        for _ in range(count)
    ]


async def _set_level(test_engine, user_id: int, level: str) -> None:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        async with session.begin():
            session.add(TrainSettings(user_id=user_id, blunder_check_level=level))


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["beginner", "advanced"])
async def test_guest_start_session_composes_at_stored_level(
    test_engine, monkeypatch, level: str
) -> None:
    """D-17 / D-18: a guest has no own supply and composes foreign windows at the stored level."""
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    _force_own_blunder_slots(monkeypatch)
    guest_id, token = await register_user(
        "bc-guest-start", beta=False, test_engine=test_engine, guest=True
    )
    await _set_level(test_engine, guest_id, level)
    stranger_id, _ = await register_user("bc-guest-stranger", beta=False, test_engine=test_engine)
    in_band = await _seed_foreign_games(
        test_engine, stranger_id, _GUEST_FOREIGN_GAMES, _LEVEL_RATINGS[level]
    )
    # Games at the other levels fall outside the band of the stored level and must not be picked.
    others: list[int] = []
    for other_level, rating in _LEVEL_RATINGS.items():
        if other_level != level:
            others += await _seed_foreign_games(
                test_engine, stranger_id, _GUEST_FOREIGN_GAMES, rating
            )
    session_id: int | None = None
    try:
        resp = await _post(token)
        assert resp.status_code == 200, resp.text
        session_id = resp.json()["session_id"]
        windows = await _windows_of(test_engine, session_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, in_band + others)
    assert windows, "a guest composes a session from foreign supply"
    assert all(window.is_own is False for window in windows)
    assert {window.game_id for window in windows} <= set(in_band)
    assert all(
        window.mover_elo is not None
        and abs(window.mover_elo - _LEVEL_RATINGS[level]) <= _ELO_ROUNDING_SLACK
        for window in windows
    )


@pytest.mark.asyncio
async def test_guest_start_session_no_supply_409(test_engine) -> None:
    """A guest with no foreign supply gets the expected 409, not a 403."""
    _, token = await register_user(
        "bc-guest-empty", beta=False, test_engine=test_engine, guest=True
    )
    assert (await _post(token)).status_code == 409


@pytest.mark.asyncio
async def test_non_beta_start_session_composes_foreign_at_default_level(
    test_engine, monkeypatch
) -> None:
    """D-18: a non-beta registered user without games composes at the 1500 default."""
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    _force_own_blunder_slots(monkeypatch)
    _, token = await _register("bc-start-nonbeta", beta=False, test_engine=test_engine)
    stranger_id, _ = await register_user("bc-nonbeta-stranger", beta=False, test_engine=test_engine)
    game_ids = await _seed_foreign_games(test_engine, stranger_id, _GUEST_FOREIGN_GAMES, 1500)
    session_id: int | None = None
    try:
        resp = await _post(token)
        assert resp.status_code == 200, resp.text
        session_id = resp.json()["session_id"]
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, game_ids)


@pytest.mark.asyncio
async def test_start_session_no_supply_409(test_engine) -> None:
    _, token = await _register("bc-start-empty", beta=True, test_engine=test_engine)
    resp = await _post(token)
    assert resp.status_code == 409


async def _window_count(test_engine, user_id: int) -> int:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        return (
            await session.execute(
                select(func.count())
                .select_from(BlunderCheckWindow)
                .where(BlunderCheckWindow.user_id == user_id)
            )
        ).scalar_one()


@pytest.mark.asyncio
async def test_resume_second_post_returns_same_session(test_engine, monkeypatch) -> None:
    _force_own_blunder_slots(monkeypatch)
    user_id, token = await _register("bc-resume", beta=True, test_engine=test_engine)
    game_ids = await _seed_own_games(test_engine, user_id, _SEED_GAMES)
    session_id: int | None = None
    try:
        first = await _post(token)
        assert first.status_code == 200, first.text
        session_id = first.json()["session_id"]
        rows_after_first = await _window_count(test_engine, user_id)
        second = await _post(token)
        assert second.status_code == 200, second.text
        assert second.json()["session_id"] == session_id
        assert await _window_count(test_engine, user_id) == rows_after_first
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, game_ids)


@pytest.mark.asyncio
async def test_concurrent_start_yields_one_open_session(test_engine, monkeypatch) -> None:
    _force_own_blunder_slots(monkeypatch)
    """Two simultaneous POSTs from independent clients (own DB session each) leave one open row."""
    user_id, token = await _register("bc-concurrent", beta=True, test_engine=test_engine)
    game_ids = await _seed_own_games(test_engine, user_id, _SEED_GAMES)
    session_id: int | None = None
    try:
        resp_a, resp_b = await asyncio.gather(_post(token), _post(token))
        assert resp_a.status_code == 200, resp_a.text
        assert resp_b.status_code == 200, resp_b.text
        session_id = resp_a.json()["session_id"]
        assert resp_b.json()["session_id"] == session_id
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with maker() as session:
            open_count = (
                await session.execute(
                    select(func.count())
                    .select_from(BlunderCheckSession)
                    .where(
                        BlunderCheckSession.user_id == user_id, BlunderCheckSession.status == "open"
                    )
                )
            ).scalar_one()
        assert open_count == 1
        assert await _window_count(test_engine, user_id) == BLUNDER_CHECK_SESSION_WINDOWS
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, game_ids)


@pytest.mark.asyncio
async def test_open_session_after_start_reports_pending_windows(test_engine, monkeypatch) -> None:
    _force_own_blunder_slots(monkeypatch)
    user_id, token = await _register("bc-open-after", beta=True, test_engine=test_engine)
    game_ids = await _seed_own_games(test_engine, user_id, _SEED_GAMES)
    session_id: int | None = None
    try:
        started = await _post(token)
        assert started.status_code == 200, started.text
        session_id = started.json()["session_id"]
        resp = await _get(token)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, game_ids)
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"] == session_id
    assert body["current_position"] == 0
    assert body["session_points"] == 0
    assert [w["state"] for w in body["windows"]] == ["pending"] * BLUNDER_CHECK_SESSION_WINDOWS
