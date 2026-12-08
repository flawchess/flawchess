"""DB tests for the blunder-check session composer (Phase 249 plan 03).

Coverage:
- origin         : 250 D-12 / D-16, each slot is filled from the origin its drawn plan names
- foreign        : 250 D-15, a user without own supply gets foreign blunders and herrings
- fit            : D-03, a blunder only anchors a drawn position it fits
- repeat         : 250 D-17, served blunders (false alarm or not) and overlapping herrings are never composed again
- facepalm       : 250 D-09, only blunders at or above FACEPALM_SCORE_MIN are composed
- miss           : D-07, a pure miss at position 1 carries the opponent's blunder as last lead-in
- short          : a user whose supply fits fewer windows gets a gap-free short session
- helpers        : snapshot, key-ply legality and reference Elo

Every seeded game is deleted in `finally` (leaked non-guest full-eval games poison other tests).
"""

from __future__ import annotations

import datetime
import io
import itertools
import random
import statistics
from collections.abc import Sequence

import chess
import chess.pgn
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.blunder_check import (
    BlunderCheckAnswer,
    BlunderCheckSession,
    BlunderCheckWindow,
    WindowArm,
    WindowCase,
)
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.user import User
from app.repositories import blunder_check_repository as repo
from app.repositories.blunder_check_repository import CandidateGame, EloSourceRow, NewWindow
from app.services.blunder_check_candidates import BlunderCandidate, GameCandidates
from app.services import blunder_check_selection
from app.services.blunder_check_rules import (
    BLUNDER_CHECK_SESSION_WINDOWS,
    EXPLORATION_SHARE,
    FACEPALM_DRILL_LAMBDA,
    FACEPALM_SCORE_MIN,
    FOREIGN_RATING_BAND,
    LEAD_IN_PLIES,
    SlotPlan,
    WindowShape,
)
from app.services.blunder_check_selection import (
    DEFAULT_USER_LEVEL_ELO,
    REFERENCE_ELO_GAMES,
    Probe,
    _Batch,
    _Filled,
    _next_probe,
    _Pool,
    build_snapshot,
    compose_windows,
    level_fallback_elo,
    user_level_elo,
)
from app.services.facepalm_score import facepalm_expr
from tests.facepalm_seed import SEED_FACEPALM_MARGIN, SEED_FACEPALM_TOLERANCE
from tests.blunder_check_seed import (
    SEED_FACEPALM_SCORE,
    SEED_PGN,
    SeedBlunder,
    delete_blunder_check_sessions,
    delete_games,
    flat_evals,
    register_user,
    seed_judged_game,
    with_opponent_gift,
    with_user_blunder,
)

_ROWS = 61  # positions of SEED_PGN (60 plies + the final position)
_USER_BLUNDER_PLY = 40  # white user; 20 clean user moves precede it
_BLUNDER_DROP_CP = 600
_RATING = 1500
_SEEDS = (0, 1, 2, 3, 4)
_START_FEN = "rnbqkbnr/pppqpppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
_TS = datetime.datetime(2026, 11, 10, 12, 0, tzinfo=datetime.timezone.utc)
# Inside the raw-rating prefilter (band + FOREIGN_RAW_PREFILTER_MARGIN) but outside the pinned-Elo
# band, so only the exact post-load band check can exclude it.
_FOREIGN_RATING_FAR = _RATING + FOREIGN_RATING_BAND + 100
# Outside the band on the same side, so the nearer group must be served before the farther one.
_NEAR_GAP = 400
_FAR_GAP = 800
_BLUNDER_SHAPE = WindowShape(3, 1)
_HERRING_SHAPE = WindowShape(3, None)


def _maker(test_engine):
    return async_sessionmaker(test_engine, expire_on_commit=False)


async def _user(test_engine, prefix: str, *, guest: bool = False) -> int:
    user_id, _ = await register_user(prefix, beta=True, test_engine=test_engine, guest=guest)
    return user_id


async def _seed_games(
    test_engine,
    user_id: int,
    count: int,
    *,
    blunder_ply: int = _USER_BLUNDER_PLY,
    rating: int = _RATING,
    full_evals: bool = True,
) -> list[int]:
    """`count` games: a clean stretch, then one findable blunder by the (white) user."""
    evals = with_user_blunder(flat_evals(_ROWS, 0), blunder_ply, _BLUNDER_DROP_CP)
    return [
        await seed_judged_game(
            test_engine,
            user_id=user_id,
            evals_cp=evals,
            blunders=[SeedBlunder(ply=blunder_ply)],
            white_rating=rating,
            black_rating=rating,
            full_evals=full_evals,
        )
        for _ in range(count)
    ]


async def _compose(test_engine, user_id: int, seed: int = 0) -> list[NewWindow]:
    async with _maker(test_engine)() as session:
        return await compose_windows(session, user_id=user_id, rng=random.Random(seed), now_utc=_TS)


def _last_judged_ply(window: NewWindow) -> int:
    if window.blunder_ply is not None:
        return window.blunder_ply
    return window.first_ply + 2 * (window.window_length - 1)


async def _insert_prior_window(
    test_engine,
    *,
    user_id: int,
    game_id: int,
    first_ply: int,
    blunder_ply: int | None,
    window_length: int,
    answer_plies: Sequence[int],
) -> int:
    """A completed session with one served window and an answer row per prompted ply."""
    blunder_position = None if blunder_ply is None else (blunder_ply - first_ply) // 2 + 1
    async with _maker(test_engine)() as session:
        async with session.begin():
            header = BlunderCheckSession(
                user_id=user_id,
                status="completed",
                window_count=1,
                started_at=_TS,
                completed_at=_TS,
                session_date=_TS.date(),
                expires_on=_TS.date() + datetime.timedelta(days=1),
            )
            session.add(header)
            await session.flush()
            window = BlunderCheckWindow(
                session_id=header.id,
                position=0,
                user_id=user_id,
                game_id=game_id,
                is_own=True,
                window_length=window_length,
                blunder_position=blunder_position,
                first_ply=first_ply,
                blunder_ply=blunder_ply,
                window_case=int(WindowCase.HERRING if blunder_ply is None else WindowCase.ALLOWED),
                start_fen=_START_FEN,
                move_ucis="e2e4",
                lead_in_plies=0,
                points_possible=3,
            )
            session.add(window)
            await session.flush()
            for index, ply in enumerate(answer_plies, start=1):
                session.add(
                    BlunderCheckAnswer(
                        window_id=window.id, move_index=index, ply=ply, prompted_at=_TS
                    )
                )
            return header.id


def _force_shape(monkeypatch, shape: WindowShape) -> None:
    """Every slot is an own slot of `shape`; redraws return the same shape."""
    monkeypatch.setattr(
        blunder_check_selection, "draw_slot_plan", lambda rng: SlotPlan("own", shape)
    )
    monkeypatch.setattr(blunder_check_selection, "draw_blunder_shape", lambda rng: shape)
    monkeypatch.setattr(blunder_check_selection, "draw_herring_shape", lambda rng: shape)


def _force_plans(monkeypatch, plans: Sequence[SlotPlan]) -> None:
    """Hand out `plans` in order (cycled); redraws return each kind's own shape."""
    supply = itertools.cycle(plans)
    monkeypatch.setattr(blunder_check_selection, "draw_slot_plan", lambda rng: next(supply))
    monkeypatch.setattr(blunder_check_selection, "draw_blunder_shape", lambda rng: _BLUNDER_SHAPE)
    monkeypatch.setattr(blunder_check_selection, "draw_herring_shape", lambda rng: _HERRING_SHAPE)


async def _owners(test_engine, game_ids: Sequence[int]) -> dict[int, int]:
    async with _maker(test_engine)() as session:
        rows = (
            await session.execute(select(Game.id, Game.user_id).where(Game.id.in_(game_ids)))
        ).all()
    return {row.id: row.user_id for row in rows}


# ---------------------------------------------------------------------------
# 250 D-12 / D-15 / D-16 slot origins
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_slot_origins_follow_the_drawn_plan(test_engine, monkeypatch) -> None:
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    plans = [
        SlotPlan("own", _BLUNDER_SHAPE),
        SlotPlan("foreign", _BLUNDER_SHAPE),
        SlotPlan("own", _HERRING_SHAPE),
        SlotPlan("foreign", _HERRING_SHAPE),
    ]
    _force_plans(monkeypatch, plans)
    caller = await _user(test_engine, "bcs-origin")
    stranger = await _user(test_engine, "bcs-origin-stranger")
    own_ids = await _seed_games(test_engine, caller, 5)
    foreign_ids = await _seed_games(test_engine, stranger, 5)
    try:
        windows = await _compose(test_engine, caller, seed=3)
        owners = await _owners(test_engine, [w.game_id for w in windows])
    finally:
        await delete_games(test_engine, own_ids + foreign_ids)
    # Six slots cycle the four plans: own B, foreign B, own H, foreign H, own B, foreign B.
    expected = list(itertools.islice(itertools.cycle(plans), BLUNDER_CHECK_SESSION_WINDOWS))
    assert len(windows) == BLUNDER_CHECK_SESSION_WINDOWS
    assert [(w.is_own, w.blunder_ply is not None) for w in windows] == [
        (plan.origin == "own", plan.shape.blunder_position is not None) for plan in expected
    ]
    assert len({w.game_id for w in windows}) == len(windows), "one window per game"
    # T-250-16: is_own is True exactly when the game belongs to the caller.
    assert all(w.is_own == (owners[w.game_id] == caller) for w in windows)
    assert {w.game_id for w in windows if w.is_own} <= set(own_ids)
    assert {w.game_id for w in windows if not w.is_own} <= set(foreign_ids)


@pytest.mark.asyncio
async def test_no_own_supply_gets_foreign_blunders_and_herrings(test_engine, monkeypatch) -> None:
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    _force_plans(monkeypatch, [SlotPlan("own", _BLUNDER_SHAPE), SlotPlan("own", _HERRING_SHAPE)])
    caller = await _user(test_engine, "bcs-noown")
    stranger = await _user(test_engine, "bcs-noown-stranger")
    # The caller has rated games (a level) but nothing fully evaluated: no own supply (D-15).
    own_ids = await _seed_games(test_engine, caller, 2, full_evals=False)
    foreign_ids = await _seed_games(test_engine, stranger, 8)
    try:
        windows = await _compose(test_engine, caller, seed=1)
        owners = await _owners(test_engine, [w.game_id for w in windows])
    finally:
        await delete_games(test_engine, own_ids + foreign_ids)
    assert len(windows) == BLUNDER_CHECK_SESSION_WINDOWS
    assert all(not w.is_own for w in windows)
    assert all(owners[w.game_id] != caller for w in windows)
    assert {w.game_id for w in windows} <= set(foreign_ids)
    # Both kinds survive the conversion (D-16): the own herring slots became foreign herrings.
    assert any(w.blunder_ply is None for w in windows)
    assert any(w.blunder_ply is not None for w in windows)


@pytest.mark.asyncio
async def test_own_herrings_are_served_when_no_own_game_holds_a_blunder(
    test_engine, monkeypatch
) -> None:
    """Own blunder supply exhausted must not strand the own herring slots (plain pick follows)."""
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    _force_plans(monkeypatch, [SlotPlan("own", _BLUNDER_SHAPE), SlotPlan("own", _HERRING_SHAPE)])
    caller = await _user(test_engine, "bcs-herring-own")
    evals = with_user_blunder(flat_evals(_ROWS, 0), _USER_BLUNDER_PLY, _BLUNDER_DROP_CP)
    # No flaw rows: the games are clean as far as the facepalm gate goes, yet supply herrings.
    game_ids = [
        await seed_judged_game(test_engine, user_id=caller, evals_cp=evals, blunders=[])
        for _ in range(4)
    ]
    try:
        windows = await _compose(test_engine, caller, seed=2)
    finally:
        await delete_games(test_engine, game_ids)
    assert windows, "own games still supply herring runs"
    assert all(w.is_own and w.blunder_ply is None for w in windows)


@pytest.mark.asyncio
async def test_foreign_band_games_come_first_then_the_nearest(test_engine, monkeypatch) -> None:
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    caller = await _user(test_engine, "bcs-band")
    stranger = await _user(test_engine, "bcs-band-stranger")
    guest = await _user(test_engine, "bcs-band-guest", guest=True)
    # The caller has rated games (the level) but nothing fully evaluated: no own supply.
    own_ids = await _seed_games(test_engine, caller, 3, full_evals=False)
    at_level = await _seed_games(test_engine, stranger, 2)
    too_strong = await _seed_games(test_engine, stranger, 6, rating=_FOREIGN_RATING_FAR)
    guest_ids = await _seed_games(test_engine, guest, 2)
    all_ids = own_ids + at_level + too_strong + guest_ids
    try:
        windows = await _compose(test_engine, caller, seed=5)
        owners = await _owners(test_engine, [w.game_id for w in windows])
        async with _maker(test_engine)() as session:
            guests = set(
                (await session.execute(select(User.id).where(User.is_guest.is_(True))))
                .scalars()
                .all()
            )
    finally:
        await delete_games(test_engine, all_ids)
    # Both in-band games are used; the out-of-band ones only top the session up (Phase 251 UAT:
    # a slot the band cannot fill is no longer dropped).
    picked = {w.game_id for w in windows}
    assert len(windows) == BLUNDER_CHECK_SESSION_WINDOWS
    assert set(at_level) <= picked <= set(at_level + too_strong)
    assert all(not w.is_own for w in windows)
    assert all(owners[w.game_id] != caller and owners[w.game_id] not in guests for w in windows)
    assert all(w.mover_elo is not None for w in windows)


@pytest.mark.asyncio
async def test_foreign_out_of_band_slots_take_the_closest_games(test_engine, monkeypatch) -> None:
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    caller = await _user(test_engine, "bcs-near")
    stranger = await _user(test_engine, "bcs-near-stranger")
    # No game in the caller's band at all: the level sits at the edge of the supply.
    own_ids = await _seed_games(test_engine, caller, 3, full_evals=False)
    near = await _seed_games(test_engine, stranger, 2, rating=_RATING + _NEAR_GAP)
    far = await _seed_games(test_engine, stranger, 6, rating=_RATING + _FAR_GAP)
    try:
        async with _maker(test_engine)() as session:
            windows = await compose_windows(
                session, user_id=caller, rng=random.Random(3), now_utc=_TS, count=len(near)
            )
    finally:
        await delete_games(test_engine, own_ids + near + far)
    assert {w.game_id for w in windows} == set(near)


@pytest.mark.asyncio
async def test_foreign_slot_without_foreign_supply_goes_to_own_games(
    test_engine, monkeypatch
) -> None:
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    _force_plans(monkeypatch, [SlotPlan("foreign", _BLUNDER_SHAPE)] * 2)
    caller = await _user(test_engine, "bcs-own-last")
    own_ids = await _seed_games(test_engine, caller, 2)
    try:
        async with _maker(test_engine)() as session:
            windows = await compose_windows(
                session, user_id=caller, rng=random.Random(1), now_utc=_TS, count=2
            )
    finally:
        await delete_games(test_engine, own_ids)
    # Nobody else has a game: the two foreign slots are served from the caller's own games.
    assert {w.game_id for w in windows} == set(own_ids)
    assert all(w.is_own for w in windows)


# ---------------------------------------------------------------------------
# D-03 shape and fit
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fit_blunder_only_anchors_positions_it_fits(test_engine, monkeypatch) -> None:
    _force_shape(monkeypatch, WindowShape(5, 3))
    caller = await _user(test_engine, "bcs-fit")
    fitting = await _seed_games(test_engine, caller, 3)
    # Only one user move precedes this blunder, so it can anchor position 1 or 2, never 3.
    too_early = await _seed_games(test_engine, caller, 1, blunder_ply=2)
    try:
        windows = await _compose(test_engine, caller, seed=1)
    finally:
        await delete_games(test_engine, fitting + too_early)
    assert {w.game_id for w in windows} == set(fitting)
    for window in windows:
        assert window.blunder_position == 3
        assert window.blunder_ply == _USER_BLUNDER_PLY
        # Two clean user moves precede it, judged plies step by 2.
        assert window.first_ply == _USER_BLUNDER_PLY - 4


# ---------------------------------------------------------------------------
# D-10 no repeats
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_repeat_prompted_blunder_is_never_composed_again(test_engine, monkeypatch) -> None:
    _force_shape(monkeypatch, WindowShape(3, 1))
    caller = await _user(test_engine, "bcs-rep-prompted")
    (game_id,) = await _seed_games(test_engine, caller, 1)
    prior = await _insert_prior_window(
        test_engine,
        user_id=caller,
        game_id=game_id,
        first_ply=36,
        blunder_ply=_USER_BLUNDER_PLY,
        window_length=3,
        answer_plies=[36, 38, _USER_BLUNDER_PLY],
    )
    try:
        windows = await _compose(test_engine, caller)
    finally:
        await delete_blunder_check_sessions(test_engine, [prior])
        await delete_games(test_engine, [game_id])
    assert windows == []


@pytest.mark.asyncio
async def test_repeat_false_alarm_before_blunder_is_never_served_again(
    test_engine, monkeypatch
) -> None:
    _force_shape(monkeypatch, WindowShape(3, 1))
    caller = await _user(test_engine, "bcs-rep-alarm")
    (game_id,) = await _seed_games(test_engine, caller, 1)
    # The prior window ended on a false alarm at its first move: the blunder ply was never
    # prompted, but 250 D-17 counts it as served the moment the window was served.
    prior = await _insert_prior_window(
        test_engine,
        user_id=caller,
        game_id=game_id,
        first_ply=34,
        blunder_ply=_USER_BLUNDER_PLY,
        window_length=4,
        answer_plies=[34],
    )
    try:
        windows = await _compose(test_engine, caller)
    finally:
        await delete_blunder_check_sessions(test_engine, [prior])
        await delete_games(test_engine, [game_id])
    assert all(w.blunder_ply != _USER_BLUNDER_PLY for w in windows)


@pytest.mark.asyncio
async def test_repeat_herring_never_overlaps_a_served_range(test_engine, monkeypatch) -> None:
    _force_shape(monkeypatch, WindowShape(3, None))
    caller = await _user(test_engine, "bcs-rep-herring")
    (game_id,) = await _seed_games(test_engine, caller, 1)
    served_first, served_last = 20, 24
    prior = await _insert_prior_window(
        test_engine,
        user_id=caller,
        game_id=game_id,
        first_ply=served_first,
        blunder_ply=None,
        window_length=3,
        answer_plies=[20, 22, 24],
    )
    try:
        composed = [await _compose(test_engine, caller, seed=seed) for seed in _SEEDS]
    finally:
        await delete_blunder_check_sessions(test_engine, [prior])
        await delete_games(test_engine, [game_id])
    windows = [window for batch in composed for window in batch]
    assert windows, "the game still supplies herring runs outside the served range"
    for window in windows:
        last = _last_judged_ply(window)
        assert last < served_first or window.first_ply > served_last


# ---------------------------------------------------------------------------
# 250 D-09 facepalm gate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_facepalm_only_qualifying_blunders_are_composed(test_engine, monkeypatch) -> None:
    _force_shape(monkeypatch, WindowShape(3, 1))
    caller = await _user(test_engine, "bcs-facepalm")
    evals = with_user_blunder(flat_evals(_ROWS, 0), _USER_BLUNDER_PLY, _BLUNDER_DROP_CP)
    qualifying, below = [
        await seed_judged_game(
            test_engine,
            user_id=caller,
            evals_cp=evals,
            blunders=[SeedBlunder(ply=_USER_BLUNDER_PLY, facepalm_target=score)],
        )
        for score in (SEED_FACEPALM_SCORE, FACEPALM_SCORE_MIN - SEED_FACEPALM_MARGIN)
    ]
    try:
        composed = [await _compose(test_engine, caller, seed=seed) for seed in _SEEDS]
    finally:
        await delete_games(test_engine, [qualifying, below])
    for windows in composed:
        assert [w.game_id for w in windows] == [qualifying]
        assert windows[0].blunder_ply == _USER_BLUNDER_PLY


# ---------------------------------------------------------------------------
# D-07 miss lead-in and short sessions
# ---------------------------------------------------------------------------

_GIFT_PLY = 33  # black (opponent) blunders and hands the white user an advantage
_MISS_PLY = 34  # the user fails to use it


@pytest.mark.asyncio
async def test_miss_lead_in_ends_with_the_opponents_blunder(test_engine, monkeypatch) -> None:
    _force_shape(monkeypatch, WindowShape(3, 1))
    caller = await _user(test_engine, "bcs-miss")
    evals = with_opponent_gift(flat_evals(_ROWS, 0), _GIFT_PLY, 400)
    evals = with_user_blunder(evals, _MISS_PLY, 400)
    game_id = await seed_judged_game(
        test_engine,
        user_id=caller,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=_MISS_PLY, is_miss=True)],
    )
    try:
        windows = await _compose(test_engine, caller)
    finally:
        await delete_games(test_engine, [game_id])
    assert len(windows) == 1
    window = windows[0]
    assert window.window_case == WindowCase.PURE_MISS
    assert (window.blunder_ply, window.first_ply) == (_MISS_PLY, _MISS_PLY)
    pgn_game = chess.pgn.read_game(io.StringIO(SEED_PGN))
    assert pgn_game is not None
    opponent_blunder = list(pgn_game.mainline_moves())[_GIFT_PLY].uci()
    assert window.lead_in_plies == LEAD_IN_PLIES
    assert window.move_ucis.split()[window.lead_in_plies - 1] == opponent_blunder


@pytest.mark.asyncio
async def test_short_session_keeps_gap_free_positions(test_engine, monkeypatch) -> None:
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    caller = await _user(test_engine, "bcs-short")
    game_ids = await _seed_games(test_engine, caller, 2)
    try:
        windows = await _compose(test_engine, caller, seed=2)
    finally:
        await delete_games(test_engine, game_ids)
    assert [w.position for w in windows] == [0, 1]


# ---------------------------------------------------------------------------
# Phase 261: the serve-time record
# ---------------------------------------------------------------------------


async def _fresh_flaw_facts(test_engine, game_id: int, ply: int):
    """The loader's score expression and the five stored inputs of one game_flaws row, re-read."""
    async with _maker(test_engine)() as session:
        return (
            await session.execute(
                select(
                    facepalm_expr(FACEPALM_DRILL_LAMBDA),
                    GameFlaw.maia_played_prob,
                    GameFlaw.material_loss,
                    GameFlaw.material_missed,
                    GameFlaw.maia_best_prob,
                    GameFlaw.maia_best_reply_prob,
                ).where(GameFlaw.game_id == game_id, GameFlaw.ply == ply)
            )
        ).one()


async def _insert_and_read_back(
    test_engine, user_id: int, windows: Sequence[NewWindow]
) -> tuple[int, list[BlunderCheckWindow]]:
    """Insert the windows as one session and read the stored rows back, ordered by position."""
    async with _maker(test_engine)() as session:
        async with session.begin():
            session_id = await repo.insert_session(
                session,
                user_id=user_id,
                windows=windows,
                now_utc=_TS,
                session_date=_TS.date(),
                expires_on=_TS.date() + datetime.timedelta(days=1),
            )
    assert session_id is not None
    async with _maker(test_engine)() as session:
        rows = (
            (
                await session.execute(
                    select(BlunderCheckWindow)
                    .where(BlunderCheckWindow.session_id == session_id)
                    .order_by(BlunderCheckWindow.position)
                )
            )
            .scalars()
            .all()
        )
    return session_id, list(rows)


@pytest.mark.asyncio
async def test_blunder_window_records_the_main_arm_snapshot(test_engine, monkeypatch) -> None:
    _force_plans(monkeypatch, [SlotPlan("own", _BLUNDER_SHAPE)])
    caller = await _user(test_engine, "bcs-record")
    game_ids = await _seed_games(test_engine, caller, 8)
    session_id: int | None = None
    try:
        windows = await _compose(test_engine, caller, seed=2)
        assert windows, "the seeded games must compose at least one blunder window"
        facts = {
            w.game_id: await _fresh_flaw_facts(test_engine, w.game_id, _USER_BLUNDER_PLY)
            for w in windows
        }
        session_id, rows = await _insert_and_read_back(test_engine, caller, windows)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, game_ids)
    for window in windows:
        record = window.selection
        assert record is not None
        score, played_prob, loss, missed, best_prob, reply_prob = facts[window.game_id]
        assert record.arm == WindowArm.MAIN
        assert record.arm_probability == pytest.approx(1 - EXPLORATION_SHARE)
        assert record.facepalm_score == pytest.approx(score)
        assert record.played_prob == pytest.approx(played_prob)
        assert record.loss == pytest.approx(loss)
        assert record.missed == pytest.approx(missed)
        assert record.best_prob == (pytest.approx(best_prob) if best_prob is not None else None)
        assert record.reply_prob == (pytest.approx(reply_prob) if reply_prob is not None else None)
        # The seed stores no pv, so no line settles and nothing mates.
        assert record.type_swing is None
        assert record.type_mate is False
    for window, row in zip(windows, rows, strict=True):
        record = window.selection
        assert record is not None
        assert row.selection_arm == int(WindowArm.MAIN)
        assert row.arm_probability == pytest.approx(record.arm_probability)
        assert row.facepalm_score == pytest.approx(record.facepalm_score)
        assert row.facepalm_played_prob == pytest.approx(record.played_prob)
        assert row.facepalm_loss == pytest.approx(record.loss)
        assert row.facepalm_missed == pytest.approx(record.missed)
        assert row.type_swing is None
        assert row.type_mate is False


@pytest.mark.asyncio
async def test_herring_window_records_nothing(test_engine, monkeypatch) -> None:
    _force_plans(monkeypatch, [SlotPlan("own", _HERRING_SHAPE)])
    caller = await _user(test_engine, "bcs-record-herring")
    game_ids = await _seed_games(test_engine, caller, 8)
    session_id: int | None = None
    try:
        windows = await _compose(test_engine, caller, seed=2)
        assert windows, "the seeded games must compose at least one herring window"
        session_id, rows = await _insert_and_read_back(test_engine, caller, windows)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id] if session_id else [])
        await delete_games(test_engine, game_ids)
    assert all(w.blunder_ply is None and w.selection is None for w in windows)
    for row in rows:
        assert row.selection_arm is None
        assert row.arm_probability is None
        assert row.facepalm_score is None
        assert row.facepalm_played_prob is None
        assert row.facepalm_loss is None
        assert row.facepalm_missed is None
        assert row.facepalm_best_prob is None
        assert row.facepalm_reply_prob is None
        assert row.type_swing is None
        assert row.type_mate is None


# ---------------------------------------------------------------------------
# Phase 261: the exploration arm serves below-cut scored blunders, the main arm never does
# ---------------------------------------------------------------------------

_BELOW_CUT = FACEPALM_SCORE_MIN - 0.3


async def _seed_one_blunder_game(test_engine, user_id: int, target: float | None) -> int:
    """One own game whose only blunder (the white user's, at _USER_BLUNDER_PLY) targets `target`."""
    evals = with_user_blunder(flat_evals(_ROWS, 0), _USER_BLUNDER_PLY, _BLUNDER_DROP_CP)
    return await seed_judged_game(
        test_engine,
        user_id=user_id,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=_USER_BLUNDER_PLY, facepalm_target=target)],
    )


@pytest.mark.asyncio
async def test_exploration_slot_serves_a_below_cut_blunder(test_engine, monkeypatch) -> None:
    _force_plans(monkeypatch, [SlotPlan("own", _BLUNDER_SHAPE, "exploration")])
    caller = await _user(test_engine, "bcs-explore")
    game_id = await _seed_one_blunder_game(test_engine, caller, _BELOW_CUT)
    try:
        async with _maker(test_engine)() as session:
            windows = await compose_windows(
                session, user_id=caller, rng=random.Random(1), now_utc=_TS, count=1
            )
    finally:
        await delete_games(test_engine, [game_id])
    assert [w.game_id for w in windows] == [game_id]
    record = windows[0].selection
    assert record is not None
    assert record.arm == WindowArm.EXPLORATION
    assert record.arm_probability == pytest.approx(EXPLORATION_SHARE)
    assert record.facepalm_score == pytest.approx(_BELOW_CUT, abs=SEED_FACEPALM_TOLERANCE)


@pytest.mark.asyncio
async def test_main_slot_never_serves_a_below_cut_blunder(test_engine, monkeypatch) -> None:
    _force_plans(monkeypatch, [SlotPlan("own", _BLUNDER_SHAPE, "main")])
    caller = await _user(test_engine, "bcs-main-cut")
    game_id = await _seed_one_blunder_game(test_engine, caller, _BELOW_CUT)
    try:
        windows = [await _compose(test_engine, caller, seed=seed) for seed in _SEEDS]
    finally:
        await delete_games(test_engine, [game_id])
    assert all(w.game_id != game_id for batch in windows for w in batch)


@pytest.mark.asyncio
async def test_unscored_blunder_is_served_by_neither_arm(test_engine, monkeypatch) -> None:
    caller = await _user(test_engine, "bcs-unscored")
    game_id = await _seed_one_blunder_game(test_engine, caller, None)
    try:
        for arm in ("main", "exploration"):
            _force_plans(monkeypatch, [SlotPlan("own", _BLUNDER_SHAPE, arm)])
            windows = [await _compose(test_engine, caller, seed=seed) for seed in _SEEDS]
            assert all(w.game_id != game_id for batch in windows for w in batch), arm
    finally:
        await delete_games(test_engine, [game_id])


# ---------------------------------------------------------------------------
# Phase 261: pool provenance, per-probe exclusion and arm survival (deterministic detectors)
# ---------------------------------------------------------------------------

_HIGH_SCORE = 0.95


def _unit_batch(game_id: int, probe: Probe, score: float) -> _Batch:
    """A judged game holding one blunder candidate that fits _BLUNDER_SHAPE, built without a DB."""
    game = CandidateGame(
        game_id=game_id,
        user_color="white",
        platform="lichess",
        time_control_bucket="blitz",
        time_control_str="300+0",
        white_rating=_RATING,
        black_rating=_RATING,
        pgn="",
    )
    blunder = BlunderCandidate(
        game_id=game_id,
        ply=_USER_BLUNDER_PLY,
        case="allowed",
        max_position=3,
        preceding_plies=(36, 38),
        facepalm_score=score,
    )
    candidates = GameCandidates(game_id=game_id, blunders=(blunder,), herrings={})
    return _Batch(game, [], candidates, True, float(_RATING), probe)


def _pool_of(*batches: _Batch) -> _Pool:
    pool = _Pool()
    for batch in batches:
        pool.batches[batch.game.game_id] = batch
        pool.loaded_by[batch.game.game_id] = batch.probe
    return pool


def test_exploration_never_draws_from_a_cut_batch() -> None:
    pool = _pool_of(
        _unit_batch(1, "cut", _HIGH_SCORE),
        _unit_batch(2, "scored", _BELOW_CUT),
        _unit_batch(3, "plain", _BELOW_CUT),
    )
    assert [c.game_id for c in pool.candidates(for_exploration=True)] == [2, 3]
    assert [c.game_id for c in pool.candidates()] == [1, 2, 3]


def test_fill_from_pool_exploration_slot_skips_cut_batch() -> None:
    empty = {0: SlotPlan("own", _BLUNDER_SHAPE, "exploration")}
    filled: dict[int, _Filled] = {}
    cut_only = _pool_of(_unit_batch(1, "cut", _HIGH_SCORE))
    # The cut batch's one candidate fits the slot and clears the cut, yet the slot stays empty:
    # neither the exploration pass nor the main (cut) pass may take it.
    blunder_check_selection._fill_from_pool(empty, cut_only, filled, rng=random.Random(1))
    assert filled == {}
    with_scored = _pool_of(_unit_batch(1, "cut", _HIGH_SCORE), _unit_batch(2, "scored", _BELOW_CUT))
    blunder_check_selection._fill_from_pool(empty, with_scored, filled, rng=random.Random(1))
    assert filled[0].pick.game_id == 2
    assert filled[0].arm == "exploration"


def test_pool_exclude_ids_keeps_cut_loaded_games_for_scored_probe() -> None:
    pool = _Pool()
    pool.loaded_by.update({1: "cut", 2: "cut", 3: "scored", 4: "plain"})
    assert sorted(pool.exclude_ids("scored")) == [3, 4]
    assert sorted(pool.exclude_ids("cut")) == [1, 2, 3, 4]
    assert sorted(pool.exclude_ids("plain")) == [1, 2, 3, 4]
    pool.loaded_by[2] = "scored"
    assert sorted(pool.exclude_ids("scored")) == [2, 3, 4]


def test_convert_own_to_foreign_keeps_the_arm() -> None:
    plans = {0: SlotPlan("own", _BLUNDER_SHAPE, "exploration")}
    blunder_check_selection._convert_empty_own_to_foreign(plans, {})
    assert plans[0] == SlotPlan("foreign", _BLUNDER_SHAPE, "exploration")


def test_redraw_keeps_the_arm(monkeypatch) -> None:
    redrawn = WindowShape(5, 2)
    monkeypatch.setattr(blunder_check_selection, "draw_blunder_shape", lambda rng: redrawn)
    plans = {0: SlotPlan("own", _BLUNDER_SHAPE, "exploration")}
    blunder_check_selection._redraw_and_refill(plans, "own", _Pool(), {}, rng=random.Random(1))
    assert plans[0] == SlotPlan("own", redrawn, "exploration")


def test_next_probe_order() -> None:
    explore = SlotPlan("own", _BLUNDER_SHAPE, "exploration")
    main = SlotPlan("own", _BLUNDER_SHAPE, "main")
    herring = SlotPlan("own", _HERRING_SHAPE, "main")
    assert _next_probe({0: explore, 1: main}, set()) == "scored"
    assert _next_probe({0: main}, set()) == "cut"
    assert _next_probe({0: main, 1: herring}, {"cut"}) == "plain"
    assert _next_probe({0: explore, 1: herring}, {"scored", "cut"}) == "plain"
    assert _next_probe({0: explore, 1: main}, {"scored", "cut"}) is None
    assert _next_probe({0: herring}, set()) == "plain"
    assert _next_probe({}, set()) is None


def _arm_of(window: NewWindow) -> WindowArm | None:
    return None if window.selection is None else window.selection.arm


@pytest.mark.asyncio
async def test_refill_from_own_keeps_exploration_off_cut_batches(test_engine, monkeypatch) -> None:
    _force_plans(
        monkeypatch,
        [
            SlotPlan("own", _BLUNDER_SHAPE, "main"),
            SlotPlan("foreign", _BLUNDER_SHAPE, "exploration"),
        ],
    )

    async def no_foreign_supply(*args, **kwargs) -> None:
        return None

    monkeypatch.setattr(blunder_check_selection, "_fill_foreign_slots", no_foreign_supply)
    original = repo.pick_own_game_ids
    calls: list[dict] = []

    async def spy(session, **kwargs):
        ids = await original(session, **kwargs)
        calls.append(
            {
                "require_facepalm": kwargs.get("require_facepalm", False),
                "min_score": kwargs.get("min_score", FACEPALM_SCORE_MIN),
                "exclude_ids": list(kwargs["exclude_ids"]),
                "ids": ids,
            }
        )
        return ids

    monkeypatch.setattr(repo, "pick_own_game_ids", spy)
    caller = await _user(test_engine, "bcs-trap")
    high_1 = await _seed_one_blunder_game(test_engine, caller, _HIGH_SCORE)
    high_2 = await _seed_one_blunder_game(test_engine, caller, _HIGH_SCORE)
    low = await _seed_one_blunder_game(test_engine, caller, _BELOW_CUT)
    try:
        async with _maker(test_engine)() as session:
            windows = await compose_windows(
                session, user_id=caller, rng=random.Random(4), now_utc=_TS, count=2
            )
    finally:
        await delete_games(test_engine, [high_1, high_2, low])
    cut_calls = [c for c in calls if c["require_facepalm"] and c["min_score"] is not None]
    scored_calls = [c for c in calls if c["require_facepalm"] and c["min_score"] is None]
    assert len(cut_calls) >= 1 and len(scored_calls) >= 1
    assert set(cut_calls[0]["ids"]) == {high_1, high_2}
    # The scored pick ran after the cut pick and still saw the cut-loaded games.
    assert calls.index(scored_calls[0]) > calls.index(cut_calls[0])
    assert not {high_1, high_2} & set(scored_calls[0]["exclude_ids"])
    exploration = [w for w in windows if _arm_of(w) == WindowArm.EXPLORATION]
    assert len(exploration) == 1
    assert exploration[0].game_id in scored_calls[0]["ids"]
    assert exploration[0].game_id in {high_1, high_2, low}


@pytest.mark.asyncio
async def test_own_to_foreign_conversion_keeps_the_exploration_arm(
    test_engine, monkeypatch
) -> None:
    monkeypatch.setattr(blunder_check_selection, "FOREIGN_SAMPLE_PERCENT", 100.0)
    _force_plans(monkeypatch, [SlotPlan("own", _BLUNDER_SHAPE, "exploration")])
    caller = await _user(test_engine, "bcs-conv")
    stranger = await _user(test_engine, "bcs-conv-stranger")
    foreign_game = await _seed_one_blunder_game(test_engine, stranger, _BELOW_CUT)
    try:
        async with _maker(test_engine)() as session:
            windows = await compose_windows(
                session, user_id=caller, rng=random.Random(2), now_utc=_TS, count=1
            )
    finally:
        await delete_games(test_engine, [foreign_game])
    assert [w.game_id for w in windows] == [foreign_game]
    assert not windows[0].is_own
    assert _arm_of(windows[0]) == WindowArm.EXPLORATION


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def test_build_snapshot_includes_lead_in_and_reply() -> None:
    snapshot = build_snapshot(SEED_PGN, first_ply=10, last_ply=14)
    assert snapshot is not None
    assert snapshot.lead_in_plies == LEAD_IN_PLIES == 1
    # Plies 9..15: lead-in (1) + judged span 10..14 (5 plies) + the reply at 15.
    assert len(snapshot.move_ucis.split()) == 7
    # The move that led to the start position is ply 8, the one before the lead-in.
    game = chess.pgn.read_game(io.StringIO(SEED_PGN))
    assert game is not None
    assert snapshot.prior_uci == list(game.mainline_moves())[8].uci()
    board = chess.Board(snapshot.start_fen)
    for uci in snapshot.move_ucis.split():
        move = chess.Move.from_uci(uci)
        assert move in board.legal_moves
        board.push(move)


def test_build_snapshot_clamps_at_game_start_and_rejects_past_end() -> None:
    early = build_snapshot(SEED_PGN, first_ply=0, last_ply=4)
    assert early is not None
    assert early.lead_in_plies == 0
    assert early.start_fen == chess.STARTING_FEN
    assert early.prior_uci is None
    assert build_snapshot(SEED_PGN, first_ply=58, last_ply=70) is None
    assert build_snapshot("not a pgn at all (", first_ply=4, last_ply=6) is None


def _row(
    rating: int,
    bucket: str | None = "blitz",
    time_control_str: str | None = "300+0",
    platform: str = "lichess",
) -> EloSourceRow:
    return EloSourceRow(
        platform=platform,
        time_control_bucket=bucket,
        time_control_str=time_control_str,
        rating=rating,
    )


def test_user_level_picks_the_most_played_bucket_not_the_most_recent() -> None:
    # Newest first: one recent rapid game, then four older blitz games.
    rows = [_row(2000, "rapid", "900+0")] + [_row(r) for r in (1400, 1500, 1600, 1700)]
    assert user_level_elo(rows) == statistics.median([1400, 1500, 1600, 1700])


def test_user_level_count_tie_goes_to_the_bucket_with_the_newest_row() -> None:
    rapid = [_row(1300, "rapid", "900+0"), _row(1350, "rapid", "900+0")]
    blitz = [_row(1800), _row(1900)]
    # Raw ratings are normalised per platform and bucket, so compare with the single-bucket level.
    assert user_level_elo([rapid[0], blitz[0], rapid[1], blitz[1]]) == user_level_elo(rapid)
    assert user_level_elo([blitz[0], rapid[0], blitz[1], rapid[1]]) == statistics.median(
        [1800, 1900]
    )
    assert user_level_elo(rapid) != user_level_elo(blitz)


def test_user_level_uses_at_most_reference_games_of_the_bucket() -> None:
    newest = [_row(1500)] * REFERENCE_ELO_GAMES
    rows = newest + [_row(2200)] * REFERENCE_ELO_GAMES
    assert user_level_elo(rows) == 1500


def test_user_level_ignores_correspondence_and_unbucketed_rows_for_the_bucket() -> None:
    # Five correspondence rows outnumber the two blitz rows but never decide the bucket.
    correspondence = [_row(1000, "classical", "1/86400") for _ in range(5)]
    rows = correspondence + [_row(1500), _row(1700)]
    assert user_level_elo(rows) == 1600


def test_user_level_without_bucketed_rows_is_the_median_of_all_rows() -> None:
    rows = [_row(1400, None, None), _row(1500, "classical", "1/86400"), _row(1800, None, None)]
    assert user_level_elo(rows) == 1500


def test_user_level_without_rows_is_the_named_default() -> None:
    assert user_level_elo([]) == DEFAULT_USER_LEVEL_ELO == 1500.0


# ---------------------------------------------------------------------------
# Phase 251 D-17: the stored level is the Elo of a user without rated games
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("level", "elo"),
    [("beginner", 1000.0), ("intermediate", 1500.0), ("advanced", 2000.0), (None, 1500.0)],
)
def test_level_fallback_elo_maps_each_stored_level(level, elo) -> None:
    assert level_fallback_elo(level) == elo


def test_level_stored_level_is_used_when_the_user_has_no_rated_games() -> None:
    assert user_level_elo([], fallback=level_fallback_elo("beginner")) == 1000.0
    assert user_level_elo([], fallback=level_fallback_elo("advanced")) == 2000.0


def test_level_no_stored_level_gives_the_1500_default() -> None:
    assert user_level_elo([], fallback=level_fallback_elo(None)) == 1500.0


def test_level_rated_games_win_over_the_stored_level() -> None:
    rows = [_row(r) for r in (1400, 1500, 1600, 1700)]
    expected = statistics.median([1400, 1500, 1600, 1700])
    assert user_level_elo(rows, fallback=level_fallback_elo("beginner")) == expected
    assert user_level_elo(rows, fallback=level_fallback_elo("advanced")) == expected
