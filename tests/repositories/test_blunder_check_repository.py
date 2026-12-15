"""Repository tests for the blunder check (Phase 249).

Coverage:
- schema CHECK constraints (herring/blunder_ply coupling, blunder_position bound, outcome
  range, answer result/answered_at coupling) and FK delete semantics (game SET NULL,
  session CASCADE)
- insert_session under the one-open-session race
- pick_own_game_ids / pick_foreign_game_ids filters (D-09)
- load_positions / load_blunder_flaws (facepalm filter, 250 D-09)
- served_for_games (250 D-17), require_facepalm picks
- recent_rated_games (250 D-14): rated human games only, scoped to the user, newest first

Every seeded game is deleted in `finally` (tier-3 lottery isolation).
"""

from __future__ import annotations

import datetime

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.blunder_check import (
    AnswerResult,
    BlunderCheckAnswer,
    BlunderCheckSession,
    BlunderCheckWindow,
    WindowCase,
)
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.repositories import blunder_check_repository as repo
from app.repositories.blunder_check_repository import NewWindow
from app.repositories.game_flaws_repository import _SEVERITY_INT
from app.services.blunder_check_rules import FACEPALM_DRILL_LAMBDA, FACEPALM_SCORE_MIN
from app.services.blunder_check_candidates import judge_game
from app.services.facepalm_score import facepalm_expr
from app.services.blunder_check_selection import legal_key_plies
from tests.facepalm_seed import (
    SEED_FACEPALM_MARGIN,
    SEED_FACEPALM_TOLERANCE,
    facepalm_fact_columns,
)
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

_NOW = datetime.datetime(2026, 11, 10, 12, 0, tzinfo=datetime.timezone.utc)
_START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
_ROWS = 60
_BLUNDER_PLY = 20
_BLUNDER_DROP_CP = 500
# Plies of the tracer game's three user blunders: below threshold, qualifying, unscored.
_TRACER_PLIES = (20, 30, 40)


def _blunder_evals() -> list[int]:
    return with_user_blunder(flat_evals(_ROWS, 0), _BLUNDER_PLY, _BLUNDER_DROP_CP)


def _window(game_id: int, position: int = 0, **overrides: object) -> NewWindow:
    """A valid blunder window (ALLOWED case, blunder at the 2nd judged move)."""
    fields: dict[str, object] = dict(
        position=position,
        game_id=game_id,
        is_own=True,
        window_length=3,
        blunder_position=2,
        first_ply=_BLUNDER_PLY - 2,
        blunder_ply=_BLUNDER_PLY,
        window_case=WindowCase.ALLOWED,
        mover_elo=1500,
        start_fen=_START_FEN,
        move_ucis="e2e4 e7e5 g1f3",
        lead_in_plies=0,
        key_uci="d2d4",
        refutation_uci="e7e5",
        points_possible=3,
    )
    fields.update(overrides)
    return NewWindow(**fields)  # ty: ignore[invalid-argument-type]  # dict of mixed kwargs


def _herring_window(game_id: int, position: int, first_ply: int, length: int) -> NewWindow:
    return _window(
        game_id,
        position,
        window_length=length,
        blunder_position=None,
        first_ply=first_ply,
        blunder_ply=None,
        window_case=WindowCase.HERRING,
        key_uci=None,
        refutation_uci=None,
    )


async def _insert(test_engine, user_id: int, windows: list[NewWindow]) -> int:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        async with session.begin():
            session_id = await repo.insert_session(
                session,
                user_id=user_id,
                windows=windows,
                now_utc=_NOW,
                session_date=_NOW.date(),
                expires_on=_NOW.date() + datetime.timedelta(days=1),
            )
    assert session_id is not None
    return session_id


async def _window_id(test_engine, session_id: int, position: int) -> int:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        return (
            await session.execute(
                select(BlunderCheckWindow.id).where(
                    BlunderCheckWindow.session_id == session_id,
                    BlunderCheckWindow.position == position,
                )
            )
        ).scalar_one()


async def _add_answer(test_engine, window_id: int, move_index: int, ply: int) -> None:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        async with session.begin():
            session.add(
                BlunderCheckAnswer(
                    window_id=window_id,
                    move_index=move_index,
                    ply=ply,
                    prompted_at=_NOW,
                    answer=0,
                    result=int(AnswerResult.CORRECT_SAFE),
                    answered_at=_NOW,
                )
            )


async def _user_and_game(test_engine, prefix: str, **game_kwargs: object) -> tuple[int, int]:
    user_id, _ = await register_user(prefix, beta=True, test_engine=test_engine)
    game_id = await seed_judged_game(
        test_engine,
        user_id=user_id,
        evals_cp=_blunder_evals(),
        blunders=[SeedBlunder(ply=_BLUNDER_PLY)],
        **game_kwargs,  # ty: ignore[invalid-argument-type]  # forwarded test overrides
    )
    return user_id, game_id


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


async def _add_raw_window(test_engine, session_id: int, user_id: int, **overrides: object) -> None:
    """Direct ORM insert of a window row so CHECKs fire (bypasses the NewWindow dataclass)."""
    fields: dict[str, object] = dict(
        session_id=session_id,
        position=5,
        user_id=user_id,
        game_id=None,
        is_own=True,
        window_length=3,
        blunder_position=2,
        first_ply=10,
        blunder_ply=12,
        window_case=int(WindowCase.ALLOWED),
        start_fen=_START_FEN,
        move_ucis="e2e4",
        lead_in_plies=0,
        points_possible=3,
    )
    fields.update(overrides)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session:
        async with session.begin():
            session.add(BlunderCheckWindow(**fields))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"window_case": int(WindowCase.HERRING)},  # herring case but a blunder_ply is set
        {"blunder_position": 6},  # beyond window_length
        {"outcome": 7},  # outside the outcome enum
    ],
    ids=["herring_with_blunder_ply", "blunder_position_6", "outcome_7"],
)
async def test_schema_window_check_rejects(test_engine, overrides: dict[str, object]) -> None:
    user_id, game_id = await _user_and_game(test_engine, "bc-schema")
    session_id = await _insert(test_engine, user_id, [_window(game_id, 0)])
    try:
        with pytest.raises(IntegrityError):
            await _add_raw_window(test_engine, session_id, user_id, **overrides)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_schema_answer_result_without_answered_at_rejected(test_engine) -> None:
    user_id, game_id = await _user_and_game(test_engine, "bc-answer-check")
    session_id = await _insert(test_engine, user_id, [_window(game_id)])
    try:
        window_id = await _window_id(test_engine, session_id, 0)
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        with pytest.raises(IntegrityError):
            async with maker() as session:
                async with session.begin():
                    session.add(
                        BlunderCheckAnswer(
                            window_id=window_id,
                            move_index=1,
                            ply=18,
                            prompted_at=_NOW,
                            result=int(AnswerResult.CAUGHT),
                            answered_at=None,
                        )
                    )
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_schema_game_delete_nulls_window_game_id(test_engine) -> None:
    user_id, game_id = await _user_and_game(test_engine, "bc-game-delete")
    session_id = await _insert(test_engine, user_id, [_window(game_id)])
    try:
        await delete_games(test_engine, [game_id])
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with maker() as session:
            row = (
                await session.execute(
                    select(BlunderCheckWindow.game_id, BlunderCheckWindow.start_fen).where(
                        BlunderCheckWindow.session_id == session_id
                    )
                )
            ).one()
        assert row.game_id is None
        assert row.start_fen == _START_FEN  # the snapshot keeps the window servable
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_schema_session_delete_cascades_windows_and_answers(test_engine) -> None:
    user_id, game_id = await _user_and_game(test_engine, "bc-cascade")
    session_id = await _insert(test_engine, user_id, [_window(game_id)])
    try:
        window_id = await _window_id(test_engine, session_id, 0)
        await _add_answer(test_engine, window_id, 1, _BLUNDER_PLY - 2)
        await delete_blunder_check_sessions(test_engine, [session_id])
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with maker() as session:
            windows = (
                await session.execute(
                    select(func.count()).where(BlunderCheckWindow.session_id == session_id)
                )
            ).scalar_one()
            answers = (
                await session.execute(
                    select(func.count()).where(BlunderCheckAnswer.window_id == window_id)
                )
            ).scalar_one()
        assert (windows, answers) == (0, 0)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, [game_id])


# ---------------------------------------------------------------------------
# insert_session
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_insert_session_second_open_returns_none(test_engine) -> None:
    user_id, game_id = await _user_and_game(test_engine, "bc-insert-race")
    first_id = await _insert(test_engine, user_id, [_window(game_id)])
    try:
        maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with maker() as session:
            async with session.begin():
                second = await repo.insert_session(
                    session,
                    user_id=user_id,
                    windows=[_window(game_id)],
                    now_utc=_NOW,
                    session_date=_NOW.date(),
                    expires_on=_NOW.date() + datetime.timedelta(days=1),
                )
        assert second is None
        async with maker() as session:
            open_rows = (
                await session.execute(
                    select(func.count()).where(
                        BlunderCheckSession.user_id == user_id,
                        BlunderCheckSession.status == "open",
                    )
                )
            ).scalar_one()
        assert open_rows == 1
    finally:
        await delete_blunder_check_sessions(test_engine, [first_id])
        await delete_games(test_engine, [game_id])


# ---------------------------------------------------------------------------
# Picks
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pick_own_game_ids_filters_and_excludes(test_engine) -> None:
    user_id, evaluated_a = await _user_and_game(test_engine, "bc-pick-own")
    evaluated_b = await seed_judged_game(
        test_engine, user_id=user_id, evals_cp=_blunder_evals(), blunders=[]
    )
    unevaluated = await seed_judged_game(
        test_engine, user_id=user_id, evals_cp=_blunder_evals(), blunders=[], full_evals=False
    )
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            picked = await repo.pick_own_game_ids(
                session, user_id=user_id, limit=10, exclude_ids=[]
            )
            excluded = await repo.pick_own_game_ids(
                session, user_id=user_id, limit=10, exclude_ids=[evaluated_a]
            )
        assert set(picked) == {evaluated_a, evaluated_b}
        assert set(excluded) == {evaluated_b}
    finally:
        await delete_games(test_engine, [evaluated_a, evaluated_b, unevaluated])


@pytest.mark.asyncio
async def test_recent_rated_games_keeps_rated_human_games_newest_first(test_engine) -> None:
    user_id, _ = await register_user("bc-level", beta=False, test_engine=test_engine)
    other_id, _ = await register_user("bc-level-other", beta=False, test_engine=test_engine)
    evals = _blunder_evals()
    # Distinct user-side ratings (the user plays white) identify each game in the result.
    ratings = {"newer": 1600, "older": 1400, "unrated": 1700, "bot": 1800, "other": 1900}
    ids = {
        name: await seed_judged_game(
            test_engine,
            user_id=other_id if name == "other" else user_id,
            evals_cp=evals,
            blunders=[],
            white_rating=rating,
        )
        for name, rating in ratings.items()
    }
    played = {"older": 1, "newer": 3, "unrated": 4, "bot": 5, "other": 6}
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            async with session.begin():
                for name, day in played.items():
                    values: dict[str, object] = {
                        "played_at": datetime.datetime(2026, 6, day, tzinfo=datetime.timezone.utc)
                    }
                    if name == "unrated":
                        values["rated"] = False
                    if name == "bot":
                        values["is_computer_game"] = True
                    await session.execute(update(Game).where(Game.id == ids[name]).values(**values))
        async with maker() as session:
            rows = await repo.recent_rated_games(session, user_id=user_id, limit=10)
            limited = await repo.recent_rated_games(session, user_id=user_id, limit=1)
    finally:
        await delete_games(test_engine, list(ids.values()))
    # The unrated game and the game against a computer are excluded even though they are newer
    # (the bot-rating echo), and the other user's game never leaks in (T-250-17).
    assert [row.rating for row in rows] == [ratings["newer"], ratings["older"]]
    assert [row.rating for row in limited] == [ratings["newer"]]


@pytest.mark.asyncio
async def test_pick_foreign_game_ids_applies_every_filter(test_engine) -> None:
    caller_id, caller_game = await _user_and_game(test_engine, "bc-foreign-caller")
    owner_id, _ = await register_user("bc-foreign-owner", beta=False, test_engine=test_engine)
    guest_id, _ = await register_user(
        "bc-foreign-guest", beta=False, test_engine=test_engine, guest=True
    )
    evals = _blunder_evals()
    eligible = await seed_judged_game(test_engine, user_id=owner_id, evals_cp=evals, blunders=[])
    unevaluated = await seed_judged_game(
        test_engine, user_id=owner_id, evals_cp=evals, blunders=[], full_evals=False
    )
    out_of_range = await seed_judged_game(
        test_engine, user_id=owner_id, evals_cp=evals, blunders=[], white_rating=900
    )
    guest_game = await seed_judged_game(test_engine, user_id=guest_id, evals_cp=evals, blunders=[])
    seeded = [caller_game, eligible, unevaluated, out_of_range, guest_game]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            picked = await repo.pick_foreign_game_ids(
                session,
                user_id=caller_id,
                raw_low=1400,
                raw_high=1600,
                limit=100_000,
                exclude_ids=[],
                sample_percent=100,
            )
            excluding = await repo.pick_foreign_game_ids(
                session,
                user_id=caller_id,
                raw_low=1400,
                raw_high=1600,
                limit=100_000,
                exclude_ids=[eligible],
                sample_percent=100,
            )
        # Other tests' leaked games may exist; only the seeded ids are asserted on.
        assert set(picked) & set(seeded) == {eligible}
        assert eligible not in excluding
    finally:
        await delete_games(test_engine, seeded)


@pytest.mark.asyncio
async def test_pick_nearest_foreign_game_ids_keeps_the_closest_ratings(test_engine) -> None:
    caller_id, caller_game = await _user_and_game(test_engine, "bc-nearest-caller")
    owner_id, _ = await register_user("bc-nearest-owner", beta=False, test_engine=test_engine)
    guest_id, _ = await register_user(
        "bc-nearest-guest", beta=False, test_engine=test_engine, guest=True
    )
    evals = _blunder_evals()
    closest = await seed_judged_game(
        test_engine, user_id=owner_id, evals_cp=evals, blunders=[], white_rating=2390
    )
    farther = await seed_judged_game(
        test_engine, user_id=owner_id, evals_cp=evals, blunders=[], white_rating=2000
    )
    unevaluated = await seed_judged_game(
        test_engine,
        user_id=owner_id,
        evals_cp=evals,
        blunders=[],
        white_rating=2400,
        full_evals=False,
    )
    guest_game = await seed_judged_game(
        test_engine, user_id=guest_id, evals_cp=evals, blunders=[], white_rating=2400
    )
    seeded = [caller_game, closest, farther, unevaluated, guest_game]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)

    async def pick(pool_size: int, exclude_ids: list[int]) -> list[int]:
        async with maker() as session:
            return await repo.pick_nearest_foreign_game_ids(
                session,
                user_id=caller_id,
                level=2400,
                limit=100_000,
                pool_size=pool_size,
                exclude_ids=exclude_ids,
                sample_percent=100,
            )

    try:
        # No rating range: the one nearest eligible game wins, the next one follows when it is
        # excluded; unevaluated, guest and own games never count, however close.
        assert await pick(1, []) == [closest]
        assert await pick(1, [closest]) == [farther]
        assert set(await pick(100_000, [])) & set(seeded) == {closest, farther}
    finally:
        await delete_games(test_engine, seeded)


@pytest.mark.asyncio
async def test_pick_own_require_facepalm_skips_games_without_unserved_qualifying_blunder(
    test_engine,
) -> None:
    low_ply, qualifying_ply, _ = _TRACER_PLIES
    user_id, _ = await register_user("bc-pick-fp", beta=True, test_engine=test_engine)
    evals = _three_blunder_evals()
    qualifying = await seed_judged_game(
        test_engine,
        user_id=user_id,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=qualifying_ply)],
    )
    below = await seed_judged_game(
        test_engine,
        user_id=user_id,
        evals_cp=evals,
        blunders=[
            SeedBlunder(ply=low_ply, facepalm_target=FACEPALM_SCORE_MIN - SEED_FACEPALM_MARGIN)
        ],
    )
    unscored = await seed_judged_game(
        test_engine,
        user_id=user_id,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=low_ply, facepalm_target=None)],
    )
    served = await seed_judged_game(
        test_engine,
        user_id=user_id,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=qualifying_ply)],
    )
    session_id = await _insert(
        test_engine,
        user_id,
        [_window(served, 0, first_ply=qualifying_ply - 2, blunder_ply=qualifying_ply)],
    )
    seeded = [qualifying, below, unscored, served]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            plain = await repo.pick_own_game_ids(session, user_id=user_id, limit=10, exclude_ids=[])
            required = await repo.pick_own_game_ids(
                session, user_id=user_id, limit=10, exclude_ids=[], require_facepalm=True
            )
        assert set(plain) == set(seeded)
        # Below-threshold, unscored and already-served blunders do not make a game eligible.
        assert set(required) == {qualifying}
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, seeded)


@pytest.mark.asyncio
async def test_pick_own_require_facepalm_ignores_scored_mistakes(test_engine) -> None:
    """A scored row of severity "mistake" does not make its game eligible: no blunder loads there."""
    user_id, game_id = await _user_and_game(test_engine, "bc-pick-mistake")
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            before = await repo.pick_own_game_ids(
                session, user_id=user_id, limit=10, exclude_ids=[], require_facepalm=True
            )
            await session.execute(
                update(GameFlaw)
                .where(GameFlaw.game_id == game_id)
                .values(severity=_SEVERITY_INT["mistake"])
            )
            after = await repo.pick_own_game_ids(
                session, user_id=user_id, limit=10, exclude_ids=[], require_facepalm=True
            )
            await session.rollback()
        assert before == [game_id]
        assert after == []
    finally:
        await delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_pick_foreign_require_facepalm_skips_games_without_unserved_qualifying_blunder(
    test_engine,
) -> None:
    low_ply, qualifying_ply, _ = _TRACER_PLIES
    caller_id, caller_game = await _user_and_game(test_engine, "bc-fpf-caller")
    owner_id, _ = await register_user("bc-fpf-owner", beta=False, test_engine=test_engine)
    evals = _three_blunder_evals()
    qualifying = await seed_judged_game(
        test_engine,
        user_id=owner_id,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=qualifying_ply)],
    )
    below = await seed_judged_game(
        test_engine,
        user_id=owner_id,
        evals_cp=evals,
        blunders=[
            SeedBlunder(ply=low_ply, facepalm_target=FACEPALM_SCORE_MIN - SEED_FACEPALM_MARGIN)
        ],
    )
    served_to_caller = await seed_judged_game(
        test_engine,
        user_id=owner_id,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=qualifying_ply)],
    )
    served_to_other = await seed_judged_game(
        test_engine,
        user_id=owner_id,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=qualifying_ply)],
    )
    other_id, _ = await register_user("bc-fpf-other", beta=True, test_engine=test_engine)
    caller_session = await _insert(
        test_engine,
        caller_id,
        [_window(served_to_caller, 0, first_ply=qualifying_ply - 2, blunder_ply=qualifying_ply)],
    )
    other_session = await _insert(
        test_engine,
        other_id,
        [_window(served_to_other, 0, first_ply=qualifying_ply - 2, blunder_ply=qualifying_ply)],
    )
    seeded = [caller_game, qualifying, below, served_to_caller, served_to_other]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            picked = await repo.pick_foreign_game_ids(
                session,
                user_id=caller_id,
                raw_low=1400,
                raw_high=1600,
                limit=100_000,
                exclude_ids=[],
                sample_percent=100.0,
                require_facepalm=True,
            )
            unfiltered = await repo.pick_foreign_game_ids(
                session,
                user_id=caller_id,
                raw_low=1400,
                raw_high=1600,
                limit=100_000,
                exclude_ids=[],
                sample_percent=100.0,
            )
        # Other tests' leaked games may exist; only the seeded ids are asserted on. A window served
        # to ANOTHER user never hides a game from the caller (T-250-08).
        assert set(picked) & set(seeded) == {qualifying, served_to_other}
        assert set(unfiltered) & set(seeded) == {
            qualifying,
            below,
            served_to_caller,
            served_to_other,
        }
    finally:
        await delete_blunder_check_sessions(test_engine, [caller_session, other_session])
        await delete_games(test_engine, seeded)


# ---------------------------------------------------------------------------
# Phase 261: the scored probe (min_score=None) keeps below-cut games
# ---------------------------------------------------------------------------

_BELOW_CUT = FACEPALM_SCORE_MIN - 0.3
_SCORED_PLY = _TRACER_PLIES[1]


async def _seed_scored_probe_games(test_engine, owner_id: int) -> dict[str, int]:
    """Games that separate the scored probe from the cut probe, all owned by `owner_id`."""
    evals = _three_blunder_evals()

    async def game(color: str, target: float | None) -> int:
        return await seed_judged_game(
            test_engine,
            user_id=owner_id,
            user_color=color,
            evals_cp=evals,
            blunders=[SeedBlunder(ply=_SCORED_PLY, facepalm_target=target)],
        )

    return {
        "above": await game("white", SEED_FACEPALM_SCORE),
        "below": await game("white", _BELOW_CUT),
        "unscored": await game("white", None),
        "served": await game("white", _BELOW_CUT),
        # The opponent's blunder at an even ply of a black-owner game: scored, but not the owner's.
        "opponent": await game("black", _BELOW_CUT),
        "cooled": await game("white", _BELOW_CUT),
    }


@pytest.mark.asyncio
async def test_pick_own_scored_probe_keeps_below_cut_games(test_engine) -> None:
    user_id, _ = await register_user("bc-scored-own", beta=True, test_engine=test_engine)
    games = await _seed_scored_probe_games(test_engine, user_id)
    session_id = await _insert(
        test_engine,
        user_id,
        [_window(games["served"], 0, first_ply=_SCORED_PLY - 2, blunder_ply=_SCORED_PLY)],
    )
    cooled_pairs = [(games["cooled"], _SCORED_PLY)]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            scored = await repo.pick_own_game_ids(
                session,
                user_id=user_id,
                limit=10,
                exclude_ids=[],
                require_facepalm=True,
                cooled_pairs=cooled_pairs,
                min_score=None,
            )
            cut = await repo.pick_own_game_ids(
                session,
                user_id=user_id,
                limit=10,
                exclude_ids=[],
                require_facepalm=True,
                cooled_pairs=cooled_pairs,
            )
        # Unscored, already served, opponent-side and cooled games never qualify, whatever the cut.
        assert set(scored) == {games["above"], games["below"]}
        assert set(cut) == {games["above"]}
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, list(games.values()))


@pytest.mark.asyncio
async def test_pick_foreign_scored_probe_keeps_below_cut_games(test_engine) -> None:
    caller_id, caller_game = await _user_and_game(test_engine, "bc-scored-fcaller")
    owner_id, _ = await register_user("bc-scored-fowner", beta=False, test_engine=test_engine)
    games = await _seed_scored_probe_games(test_engine, owner_id)
    session_id = await _insert(
        test_engine,
        caller_id,
        [_window(games["served"], 0, first_ply=_SCORED_PLY - 2, blunder_ply=_SCORED_PLY)],
    )
    seeded = [caller_game, *games.values()]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)

    async def pick(min_score: float | None) -> set[int]:
        async with maker() as session:
            ids = await repo.pick_foreign_game_ids(
                session,
                user_id=caller_id,
                raw_low=1400,
                raw_high=1600,
                limit=100_000,
                exclude_ids=[],
                sample_percent=100.0,
                require_facepalm=True,
                min_score=min_score,
            )
        return set(ids) & set(seeded)

    try:
        # The cooled game has no cooldown on the foreign pick (it is another user's flaw), so it
        # is as eligible as the plain below-cut game; only the served, unscored and opponent games
        # drop out.
        assert await pick(min_score=None) == {games["above"], games["below"], games["cooled"]}
        assert await pick(min_score=FACEPALM_SCORE_MIN) == {games["above"]}
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, seeded)


@pytest.mark.asyncio
async def test_pick_nearest_foreign_scored_probe_keeps_below_cut_games(test_engine) -> None:
    caller_id, caller_game = await _user_and_game(test_engine, "bc-scored-ncaller")
    owner_id, _ = await register_user("bc-scored-nowner", beta=False, test_engine=test_engine)
    games = await _seed_scored_probe_games(test_engine, owner_id)
    session_id = await _insert(
        test_engine,
        caller_id,
        [_window(games["served"], 0, first_ply=_SCORED_PLY - 2, blunder_ply=_SCORED_PLY)],
    )
    seeded = [caller_game, *games.values()]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)

    async def pick(min_score: float | None) -> set[int]:
        async with maker() as session:
            ids = await repo.pick_nearest_foreign_game_ids(
                session,
                user_id=caller_id,
                level=1500,
                limit=100_000,
                pool_size=100_000,
                exclude_ids=[],
                sample_percent=100.0,
                require_facepalm=True,
                min_score=min_score,
            )
        return set(ids) & set(seeded)

    try:
        assert await pick(min_score=None) == {games["above"], games["below"], games["cooled"]}
        assert await pick(min_score=FACEPALM_SCORE_MIN) == {games["above"]}
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, seeded)


@pytest.mark.asyncio
async def test_load_blunder_flaws_returns_every_scored_owner_blunder_with_inputs(
    test_engine,
) -> None:
    user_id, _ = await register_user("bc-load-all", beta=True, test_engine=test_engine)
    games = await _seed_scored_probe_games(test_engine, user_id)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            loaded = await repo.load_blunder_flaws(session, list(games.values()))
            stored = (
                await session.execute(
                    select(
                        GameFlaw.maia_played_prob,
                        GameFlaw.material_loss,
                        GameFlaw.material_missed,
                        GameFlaw.maia_best_prob,
                        GameFlaw.maia_best_reply_prob,
                    ).where(GameFlaw.game_id == games["below"], GameFlaw.ply == _SCORED_PLY)
                )
            ).one()
        # Scored owner-side rows come back whatever their score; unscored and opponent rows do not.
        assert set(loaded) == {games["above"], games["below"], games["served"], games["cooled"]}
        (row,) = loaded[games["below"]]
        assert row.facepalm_score == pytest.approx(_BELOW_CUT, abs=SEED_FACEPALM_TOLERANCE)
        returned = (
            row.maia_played_prob,
            row.material_loss,
            row.material_missed,
            row.maia_best_prob,
            row.maia_best_reply_prob,
        )
        assert returned == tuple(stored)
    finally:
        await delete_games(test_engine, list(games.values()))


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_load_positions_contiguous_with_best_move(test_engine) -> None:
    _, game_id = await _user_and_game(test_engine, "bc-load-pos")
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            by_game = await repo.load_positions(session, [game_id])
        rows = by_game[game_id]
        assert [r.ply for r in rows] == list(range(len(rows)))
        by_ply = {r.ply: r for r in rows}
        assert by_ply[_BLUNDER_PLY].best_move is not None
        assert by_ply[_BLUNDER_PLY + 1].best_move is not None
        assert by_ply[3].best_move is None
        assert by_ply[_BLUNDER_PLY].eval_cp == -_BLUNDER_DROP_CP
    finally:
        await delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_load_blunder_flaws_only_qualifying_blunders(test_engine) -> None:
    user_id, game_id = await _user_and_game(test_engine, "bc-load-flaws")
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            # A mistake-severity row must not come back, even with a qualifying score.
            async with session.begin():
                session.add(
                    GameFlaw(
                        user_id=user_id,
                        game_id=game_id,
                        ply=30,
                        severity=1,
                        phase=1,
                        is_miss=False,
                        is_lucky=False,
                        is_reversed=False,
                        is_squandered=False,
                        fen="8/8/8/8/8/8/8/8",
                        **facepalm_fact_columns(SEED_FACEPALM_SCORE, lam=FACEPALM_DRILL_LAMBDA),
                    )
                )
        async with maker() as session:
            flaws = await repo.load_blunder_flaws(session, [game_id])
        assert [(f.ply, f.severity) for f in flaws[game_id]] == [(_BLUNDER_PLY, 2)]
        assert flaws[game_id][0].facepalm_score == pytest.approx(SEED_FACEPALM_SCORE)
    finally:
        await delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_own_pick_uses_drill_expression(test_engine) -> None:
    """254 D-01: the own pick qualifies a blunder through the drill expression, band-edge on both sides."""
    ply = _TRACER_PLIES[1]
    user_id, _ = await register_user("bc-own-expr", beta=True, test_engine=test_engine)
    evals = _three_blunder_evals()
    seeds = {
        "above": FACEPALM_SCORE_MIN + SEED_FACEPALM_MARGIN,
        "below": FACEPALM_SCORE_MIN - SEED_FACEPALM_MARGIN,
        "unscored": None,
    }
    games = {
        name: await seed_judged_game(
            test_engine,
            user_id=user_id,
            evals_cp=evals,
            blunders=[SeedBlunder(ply=ply, facepalm_target=target)],
        )
        for name, target in seeds.items()
    }
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            required = await repo.pick_own_game_ids(
                session, user_id=user_id, limit=10, exclude_ids=[], require_facepalm=True
            )
        assert set(required) == {games["above"]}
    finally:
        await delete_games(test_engine, list(games.values()))


@pytest.mark.asyncio
async def test_foreign_pick_uses_drill_expression(test_engine) -> None:
    """254 D-01 / T-254-42: the foreign pick uses the expression and still returns game ids only."""
    ply = _TRACER_PLIES[1]
    caller_id, caller_game = await _user_and_game(test_engine, "bc-fpx-caller")
    owner_id, _ = await register_user("bc-fpx-owner", beta=False, test_engine=test_engine)
    evals = _three_blunder_evals()
    seeds = {
        "above": FACEPALM_SCORE_MIN + SEED_FACEPALM_MARGIN,
        "below": FACEPALM_SCORE_MIN - SEED_FACEPALM_MARGIN,
        "unscored": None,
    }
    games = {
        name: await seed_judged_game(
            test_engine,
            user_id=owner_id,
            evals_cp=evals,
            blunders=[SeedBlunder(ply=ply, facepalm_target=target)],
        )
        for name, target in seeds.items()
    }
    seeded = [caller_game, *games.values()]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            picked = await repo.pick_foreign_game_ids(
                session,
                user_id=caller_id,
                raw_low=1400,
                raw_high=1600,
                limit=100_000,
                exclude_ids=[],
                sample_percent=100.0,
                require_facepalm=True,
            )
        assert all(type(game_id) is int for game_id in picked)
        # Other tests' leaked games may exist; only the seeded ids are asserted on.
        assert set(picked) & set(seeded) == {games["above"]}
    finally:
        await delete_games(test_engine, seeded)


@pytest.mark.asyncio
async def test_own_pick_gates_drill_to_owner_side(test_engine) -> None:
    """L-01: the same high-scoring blunder row qualifies a white-owner game but not a black-owner one.

    Plies are even (White's moves): the owner's blunder in the white game, the OPPONENT's row
    in the black game, where it carries a full set of facts and the same drill score.
    """
    ply = _TRACER_PLIES[1]
    user_id, _ = await register_user("bc-own-gate", beta=True, test_engine=test_engine)
    evals = _three_blunder_evals()
    white_game = await seed_judged_game(
        test_engine,
        user_id=user_id,
        user_color="white",
        evals_cp=evals,
        blunders=[SeedBlunder(ply=ply)],
    )
    black_game = await seed_judged_game(
        test_engine,
        user_id=user_id,
        user_color="black",
        evals_cp=evals,
        blunders=[SeedBlunder(ply=ply)],
    )
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            required = await repo.pick_own_game_ids(
                session, user_id=user_id, limit=10, exclude_ids=[], require_facepalm=True
            )
            # The black game's row really scores high, so only the parity gate excludes it.
            opponent_score = (
                await session.execute(
                    select(facepalm_expr(FACEPALM_DRILL_LAMBDA)).where(
                        GameFlaw.game_id == black_game, GameFlaw.ply == ply
                    )
                )
            ).scalar_one()
        assert opponent_score >= FACEPALM_SCORE_MIN
        assert set(required) == {white_game}
    finally:
        await delete_games(test_engine, [white_game, black_game])


@pytest.mark.asyncio
async def test_foreign_pick_gates_drill_to_owner_side(test_engine) -> None:
    """L-01: the gate is on the game OWNER's color, never the requester's.

    The caller (a different user) still gets the white-owner game whose OWNER blunder
    qualifies, and never the black-owner game whose only high-scoring blunder is the opponent's.
    """
    ply = _TRACER_PLIES[1]
    caller_id, caller_game = await _user_and_game(test_engine, "bc-fpg-caller")
    owner_id, _ = await register_user("bc-fpg-owner", beta=False, test_engine=test_engine)
    evals = _three_blunder_evals()
    white_game = await seed_judged_game(
        test_engine,
        user_id=owner_id,
        user_color="white",
        evals_cp=evals,
        blunders=[SeedBlunder(ply=ply)],
    )
    black_game = await seed_judged_game(
        test_engine,
        user_id=owner_id,
        user_color="black",
        evals_cp=evals,
        blunders=[SeedBlunder(ply=ply)],
    )
    seeded = [caller_game, white_game, black_game]
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            picked = await repo.pick_foreign_game_ids(
                session,
                user_id=caller_id,
                raw_low=1400,
                raw_high=1600,
                limit=100_000,
                exclude_ids=[],
                sample_percent=100.0,
                require_facepalm=True,
            )
        assert set(picked) & set(seeded) == {white_game}
    finally:
        await delete_games(test_engine, seeded)


@pytest.mark.asyncio
async def test_load_blunder_flaws_gates_to_owner_side(test_engine) -> None:
    """L-01: an opponent blunder scoring >= FACEPALM_SCORE_MIN is never loaded; the owner control is."""
    ply = _TRACER_PLIES[1]
    user_id, _ = await register_user("bc-load-gate", beta=True, test_engine=test_engine)
    evals = _three_blunder_evals()
    white_game = await seed_judged_game(
        test_engine,
        user_id=user_id,
        user_color="white",
        evals_cp=evals,
        blunders=[SeedBlunder(ply=ply)],
    )
    black_game = await seed_judged_game(
        test_engine,
        user_id=user_id,
        user_color="black",
        evals_cp=evals,
        blunders=[SeedBlunder(ply=ply)],
    )
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            flaws = await repo.load_blunder_flaws(session, [white_game, black_game])
            opponent_score = (
                await session.execute(
                    select(facepalm_expr(FACEPALM_DRILL_LAMBDA)).where(
                        GameFlaw.game_id == black_game, GameFlaw.ply == ply
                    )
                )
            ).scalar_one()
        assert opponent_score >= FACEPALM_SCORE_MIN
        assert black_game not in flaws
        assert [f.ply for f in flaws[white_game]] == [ply]
        assert flaws[white_game][0].facepalm_score == pytest.approx(
            SEED_FACEPALM_SCORE, abs=SEED_FACEPALM_TOLERANCE
        )
    finally:
        await delete_games(test_engine, [white_game, black_game])


def test_unserved_exists_shape_keeps_one_games_reference_and_owner_pin() -> None:
    """L-01 / T-261118v32-03: the EXISTS gets a parity gate without a second games join.

    The own pick's selective game_flaws.user_id pin stays, and the games table appears in
    exactly one FROM (the outer select), never inside the EXISTS.
    """
    stmt = select(Game.id).where(
        repo._unserved_qualifying_blunder_exists(Game.id, Game.user_color, 1, flaw_owner_id=1)
    )
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "game_flaws.user_id =" in sql
    # Without the severity the partial index ix_game_flaws_facepalm_inputs cannot serve the probe.
    assert "game_flaws.severity =" in sql
    # The parity gate reads the OUTER games row's color (correlated, not joined in).
    assert "game_flaws.ply %%" in sql
    assert "games.user_color = " in sql
    assert sql.count("FROM games") == 1
    assert "JOIN games" not in sql
    assert "game_flaws.game_id = games.id" in sql


@pytest.mark.asyncio
async def test_load_blunder_flaws_returns_expression_score(test_engine) -> None:
    """254 D-12: the loader's facepalm_score is facepalm_expr(FACEPALM_DRILL_LAMBDA) of the row."""
    user_id, game_id = await _user_and_game(test_engine, "bc-load-expr")
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            flaws = await repo.load_blunder_flaws(session, [game_id])
            expected = (
                await session.execute(
                    select(facepalm_expr(FACEPALM_DRILL_LAMBDA)).where(
                        GameFlaw.game_id == game_id, GameFlaw.ply == _BLUNDER_PLY
                    )
                )
            ).scalar_one()
        assert [f.ply for f in flaws[game_id]] == [_BLUNDER_PLY]
        score = flaws[game_id][0].facepalm_score
        assert score == pytest.approx(expected)
        assert score == pytest.approx(SEED_FACEPALM_SCORE, abs=SEED_FACEPALM_TOLERANCE)
    finally:
        await delete_games(test_engine, [game_id])


def _three_blunder_evals() -> list[int]:
    """White user blunders at plies 20, 30 and 40; black hands the balance back right after each."""
    evals = flat_evals(_ROWS, 0)
    for ply in _TRACER_PLIES:
        evals = with_user_blunder(evals, ply, _BLUNDER_DROP_CP)
        evals = with_opponent_gift(evals, ply + 1, _BLUNDER_DROP_CP)
    return evals


@pytest.mark.asyncio
async def test_facepalm_loader_keeps_scored_and_judge_cuts_by_default(test_engine) -> None:
    """Phase 261: the loader returns every scored owner-side blunder (the low and the qualifying
    ply, not the unscored one); the judge keeps only the qualifying ply by default (250 D-09) and
    both with min_score None (the composer's judging pass, the cut applied per slot later)."""
    low_ply, qualifying_ply, null_ply = _TRACER_PLIES
    user_id, _ = await register_user("bc-facepalm", beta=True, test_engine=test_engine)
    game_id = await seed_judged_game(
        test_engine,
        user_id=user_id,
        evals_cp=_three_blunder_evals(),
        blunders=[
            SeedBlunder(ply=low_ply, facepalm_target=FACEPALM_SCORE_MIN - SEED_FACEPALM_MARGIN),
            SeedBlunder(ply=qualifying_ply, facepalm_target=SEED_FACEPALM_SCORE),
            SeedBlunder(ply=null_ply, facepalm_target=None),
        ],
    )
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            flaws = (await repo.load_blunder_flaws(session, [game_id]))[game_id]
            positions = (await repo.load_positions(session, [game_id]))[game_id]
        assert [f.ply for f in flaws] == [low_ply, qualifying_ply]
        key_plies = legal_key_plies(SEED_PGN, positions, {f.ply for f in flaws})

        def judged_plies(**kwargs: float | None) -> list[int]:
            candidates = judge_game(
                game_id=game_id,
                user_is_white=True,
                positions=positions,
                flaws=flaws,
                key_plies=key_plies,
                served_blunder_plies=set(),
                served_ply_ranges=[],
                **kwargs,
            )
            assert candidates is not None
            return [c.ply for c in candidates.blunders]

        assert judged_plies() == [qualifying_ply]
        assert judged_plies(min_score=None) == [low_ply, qualifying_ply]
    finally:
        await delete_games(test_engine, [game_id])


# ---------------------------------------------------------------------------
# Served sets
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_served_blunder_counts_once_its_window_was_served(test_engine) -> None:
    """250 D-17: a false-alarm window still burns its blunder, answered at that ply or not."""
    user_id, game_id = await _user_and_game(test_engine, "bc-served")
    session_id = await _insert(test_engine, user_id, [_window(game_id)])
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        window_id = await _window_id(test_engine, session_id, 0)
        # A false alarm at move 1 ends the window before the blunder ply is prompted: no answer
        # row exists for the blunder ply, yet the blunder is served.
        await _add_answer(test_engine, window_id, 1, _BLUNDER_PLY - 2)
        async with maker() as session:
            served = await repo.served_for_games(session, user_id=user_id, game_ids=[game_id])
            other = await repo.served_for_games(
                session, user_id=user_id + 10**6, game_ids=[game_id]
            )
        assert served.served_blunder_plies[game_id] == {_BLUNDER_PLY}
        # The window's judged range is (first_ply, blunder_ply).
        assert served.judged_ranges[game_id] == [(_BLUNDER_PLY - 2, _BLUNDER_PLY)]
        # Another solver has been served nothing (user-scoped, T-250-08).
        assert other.served_blunder_plies.get(game_id, set()) == set()
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_served_judged_ranges_for_herring_and_blunder_windows(test_engine) -> None:
    user_id, game_id = await _user_and_game(test_engine, "bc-ranges")
    herring_first, herring_len = 30, 4
    session_id = await _insert(
        test_engine,
        user_id,
        [_window(game_id, 0), _herring_window(game_id, 1, herring_first, herring_len)],
    )
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        async with maker() as session:
            served = await repo.served_for_games(session, user_id=user_id, game_ids=[game_id])
            other = await repo.served_for_games(
                session, user_id=user_id + 10**6, game_ids=[game_id]
            )
        # Herring: first_ply + 2 * (window_length - 1) = 30 + 6.
        assert sorted(served.judged_ranges[game_id]) == [
            (_BLUNDER_PLY - 2, _BLUNDER_PLY),
            (herring_first, herring_first + 2 * (herring_len - 1)),
        ]
        # Another solver sees nothing (user-scoped).
        assert other.judged_ranges.get(game_id, []) == []
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, [game_id])
