"""Second and third chances at a missed blunder-check blunder (Phase 280, SEED-261208-q7m).

Coverage (the acceptance criteria of phases/280-blunder-check-second-chances/CONTEXT.md):
- AC-1 / AC-2 : a missed blunder comes back after its gap, as attempt 2 then 3, never a fourth time
- AC-3        : nothing else repeats (caught, first-serve false alarm, below the cut, no snapshot)
- AC-4        : the quota, blunder slots only
- AC-5        : the due order (own, score, age)
- AC-6        : the repeat is drawn at another blunder position
- AC-7        : the cross-mode cooldown holds a repeat back
- AC-8        : what uses up a chance (ended attempts, a pending one in an open session)
- AC-12       : the CHECK constraints behind the attempt column

Every seeded game and session is deleted in `finally`.
"""

from __future__ import annotations

import datetime
import random
from collections.abc import Sequence
from dataclasses import dataclass

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.models.blunder_check import (
    FIRST_ATTEMPT,
    MAX_ATTEMPTS,
    BlunderCheckSession,
    BlunderCheckWindow,
    WindowArm,
    WindowCase,
    WindowOutcome,
)
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.repositories import blunder_check_repository as repo
from app.repositories.blunder_check_repository import NewWindow
from app.services.blunder_check_rules import (
    FACEPALM_SCORE_MIN,
    MAX_BLUNDER_POSITION,
    REPEAT_ARM_PROBABILITY,
    REPEAT_CANDIDATE_FACTOR,
    REPEAT_GAP_DAYS,
    REPEAT_MAX_PAGES,
    REPEAT_SHARE,
    WINDOW_LENGTHS,
    draw_repeat_quota,
    draw_repeat_shape,
    max_repeat_quota,
)
from app.services import blunder_check_selection as selection
from app.services.blunder_check_selection import compose_windows
from tests.blunder_check_seed import (
    SEED_FACEPALM_SCORE,
    SeedBlunder,
    delete_blunder_check_sessions,
    delete_games,
    flat_evals,
    seed_judged_game,
    with_user_blunder,
)
from tests.services.test_blunder_check_selection import (
    _BLUNDER_SHAPE,
    _HERRING_SHAPE,
    _START_FEN,
    _USER_BLUNDER_PLY,
    _force_shape,
    _maker,
    _seed_games,
    _user,
)

_NOW = datetime.datetime(2026, 12, 1, 12, 0, tzinfo=datetime.timezone.utc)
_FIRST_GAP = REPEAT_GAP_DAYS[1]
_SECOND_GAP = REPEAT_GAP_DAYS[2]
_BELOW_CUT = FACEPALM_SCORE_MIN - 0.2
_SEVERITY_MISTAKE = 1
_MAIN_ARM_PROBABILITY = 0.8
_SESSION_SIZE = 6
_ROWS = 61
_BLUNDER_DROP_CP = 600


@dataclass(frozen=True)
class _Attempt:
    """One earlier serve of the blunder: which attempt, how it ended and how long ago."""

    attempt: int
    outcome: WindowOutcome | None
    days_ago: float
    score: float | None = SEED_FACEPALM_SCORE
    status: str = "completed"
    blunder_position: int = 1
    is_own: bool = True
    # The stored arm; None = the arm the attempt implies (main for a first serve, else repeat).
    arm: WindowArm | None = None


def _snapshot_columns(attempt: _Attempt) -> dict[str, object]:
    """The all-or-nothing serve-time record; a repeat carries the repeat arm (CHECK)."""
    if attempt.score is None:
        return {}
    is_repeat = attempt.attempt > 1
    implied = WindowArm.REPEAT if is_repeat else WindowArm.MAIN
    return {
        "selection_arm": int(implied if attempt.arm is None else attempt.arm),
        "arm_probability": REPEAT_ARM_PROBABILITY if is_repeat else _MAIN_ARM_PROBABILITY,
        "facepalm_score": attempt.score,
        "facepalm_played_prob": 0.1,
        "facepalm_loss": 3.0,
        "facepalm_missed": 0.0,
        "type_mate": False,
    }


async def _insert_attempt(
    test_engine,
    *,
    user_id: int,
    game_id: int,
    attempt: _Attempt,
    blunder_ply: int = _USER_BLUNDER_PLY,
) -> int:
    """One session holding one served blunder window of `attempt`; returns the session id."""
    ended_at = _NOW - datetime.timedelta(days=attempt.days_ago)
    async with _maker(test_engine)() as session:
        async with session.begin():
            header = BlunderCheckSession(
                user_id=user_id,
                status=attempt.status,
                window_count=1,
                started_at=ended_at,
                completed_at=ended_at if attempt.status == "completed" else None,
                session_date=ended_at.date(),
                expires_on=ended_at.date() + datetime.timedelta(days=1),
            )
            session.add(header)
            await session.flush()
            session.add(
                BlunderCheckWindow(
                    session_id=header.id,
                    position=0,
                    user_id=user_id,
                    game_id=game_id,
                    is_own=attempt.is_own,
                    window_length=WINDOW_LENGTHS[0],
                    blunder_position=attempt.blunder_position,
                    first_ply=blunder_ply - 2 * (attempt.blunder_position - 1),
                    blunder_ply=blunder_ply,
                    window_case=int(WindowCase.ALLOWED),
                    start_fen=_START_FEN,
                    move_ucis="e2e4",
                    lead_in_plies=0,
                    points_possible=3,
                    attempt=attempt.attempt,
                    outcome=None if attempt.outcome is None else int(attempt.outcome),
                    started_at=ended_at,
                    ended_at=None if attempt.outcome is None else ended_at,
                    **_snapshot_columns(attempt),
                )
            )
            return header.id


async def _compose(
    test_engine,
    user_id: int,
    *,
    seed: int = 0,
    count: int = _SESSION_SIZE,
    cooled_pairs: Sequence[tuple[int, int]] = (),
) -> list[NewWindow]:
    async with _maker(test_engine)() as session:
        return await compose_windows(
            session,
            user_id=user_id,
            rng=random.Random(seed),
            now_utc=_NOW,
            count=count,
            cooled_pairs=cooled_pairs,
        )


async def _due(test_engine, user_id: int, limit: int = 10) -> list[repo.DueRepeat]:
    async with _maker(test_engine)() as session:
        return await repo.due_repeats(session, user_id=user_id, now_utc=_NOW, limit=limit)


async def _compose_after(
    test_engine, monkeypatch, attempts: Sequence[_Attempt], **compose_kwargs
) -> tuple[int, list[NewWindow]]:
    """One own game with its blunder served as `attempts`, then a session of blunder slots."""
    user_id = await _user(test_engine, "bc-repeat")
    game_ids = await _seed_games(test_engine, user_id, 1)
    session_ids: list[int] = []
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    try:
        for attempt in attempts:
            session_ids.append(
                await _insert_attempt(
                    test_engine, user_id=user_id, game_id=game_ids[0], attempt=attempt
                )
            )
        windows = await _compose(test_engine, user_id, **compose_kwargs)
    finally:
        await delete_blunder_check_sessions(test_engine, session_ids)
        await delete_games(test_engine, game_ids)
    return game_ids[0], windows


def _missed(attempt: int, days_ago: float, **kwargs) -> _Attempt:
    return _Attempt(attempt, WindowOutcome.MISSED, days_ago, **kwargs)


# ---------------------------------------------------------------------------
# AC-1 / AC-2: the chain
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_missed_blunder_is_served_again_after_the_first_gap(test_engine, monkeypatch) -> None:
    game_id, windows = await _compose_after(test_engine, monkeypatch, [_missed(1, _FIRST_GAP + 1)])
    assert len(windows) == 1
    repeat = windows[0]
    assert (repeat.game_id, repeat.blunder_ply, repeat.attempt) == (game_id, _USER_BLUNDER_PLY, 2)
    assert repeat.is_own is True
    assert repeat.selection is not None
    assert repeat.selection.arm == WindowArm.REPEAT
    assert repeat.selection.arm_probability == REPEAT_ARM_PROBABILITY
    assert repeat.selection.facepalm_score == pytest.approx(SEED_FACEPALM_SCORE, abs=0.01)


@pytest.mark.asyncio
async def test_repeat_of_an_exploration_arm_miss_is_no_exploration_trial(
    test_engine, monkeypatch
) -> None:
    """Owner, 2026-12-08: the exploration arm stays clean for later analysis.

    A blunder first drawn by the exploration arm may come back (its stored score is at the cut),
    but the repeat is stored under the repeat arm, never as a second exploration trial, and the
    first trial's row is left as it was.
    """
    user_id = await _user(test_engine, "bc-repeat-exploration")
    game_ids = await _seed_games(test_engine, user_id, 1)
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    session_id = await _insert_attempt(
        test_engine,
        user_id=user_id,
        game_id=game_ids[0],
        attempt=_missed(1, _FIRST_GAP + 1, arm=WindowArm.EXPLORATION),
    )
    try:
        windows = await _compose(test_engine, user_id)
        async with _maker(test_engine)() as session:
            first = (
                await session.execute(
                    select(BlunderCheckWindow).where(BlunderCheckWindow.session_id == session_id)
                )
            ).scalar_one()
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, game_ids)
    assert [w.attempt for w in windows] == [2]
    assert windows[0].selection is not None
    assert windows[0].selection.arm == WindowArm.REPEAT
    assert (first.selection_arm, first.attempt, first.outcome) == (
        int(WindowArm.EXPLORATION),
        1,
        int(WindowOutcome.MISSED),
    )


@pytest.mark.asyncio
async def test_missed_blunder_is_not_served_again_before_the_gap(test_engine, monkeypatch) -> None:
    _, windows = await _compose_after(test_engine, monkeypatch, [_missed(1, _FIRST_GAP - 1)])
    assert windows == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("attempts", "expected_attempt"),
    [
        # A missed second chance comes back after the longer gap, not before.
        ([_missed(1, 40), _missed(2, _SECOND_GAP + 1)], 3),
        ([_missed(1, 40), _missed(2, _SECOND_GAP - 1)], None),
        # A catch ends the chain, at any attempt.
        ([_missed(1, 40), _Attempt(2, WindowOutcome.CAUGHT, 30)], None),
        # Three misses: dropped.
        ([_missed(1, 90), _missed(2, 60), _missed(3, 30)], None),
        # A false alarm inside a repeat uses the chance; the next one follows (D-12).
        ([_missed(1, 40), _Attempt(2, WindowOutcome.FALSE_ALARM, _SECOND_GAP + 1)], 3),
        # A repeat that never ended in an expired session does not use the chance.
        ([_missed(1, 40), _Attempt(2, None, 20, status="expired")], 2),
    ],
)
async def test_chain_of_attempts(
    test_engine, monkeypatch, attempts: list[_Attempt], expected_attempt: int | None
) -> None:
    _, windows = await _compose_after(test_engine, monkeypatch, attempts)
    assert [w.attempt for w in windows] == ([] if expected_attempt is None else [expected_attempt])


def test_gap_mapping_covers_every_attempt_but_the_last() -> None:
    assert sorted(REPEAT_GAP_DAYS) == list(range(1, MAX_ATTEMPTS))


# ---------------------------------------------------------------------------
# AC-3: nothing else repeats
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "attempt",
    [
        _Attempt(1, WindowOutcome.CAUGHT, 40),
        # A first serve that ended on a false alarm never reached the blunder.
        _Attempt(1, WindowOutcome.FALSE_ALARM, 40),
        _missed(1, 40, score=_BELOW_CUT),
        # A window from before the score snapshot (Phase 261).
        _missed(1, 40, score=None),
    ],
)
async def test_only_missed_blunders_at_the_cut_repeat(
    test_engine, monkeypatch, attempt: _Attempt
) -> None:
    _, windows = await _compose_after(test_engine, monkeypatch, [attempt])
    assert windows == []


@pytest.mark.asyncio
async def test_blunder_that_now_scores_below_the_cut_is_not_repeated(
    test_engine, monkeypatch
) -> None:
    """D-10, D-15: the stored score was above the cut, the live one (after a refit) is not.

    The due query leaves it out (review finding): skipped in Python only, it stayed at the head
    of the list for good.
    """
    user_id = await _user(test_engine, "bc-repeat-live")
    evals = with_user_blunder(flat_evals(_ROWS, 0), _USER_BLUNDER_PLY, _BLUNDER_DROP_CP)
    game_id = await seed_judged_game(
        test_engine,
        user_id=user_id,
        evals_cp=evals,
        blunders=[SeedBlunder(ply=_USER_BLUNDER_PLY, facepalm_target=_BELOW_CUT)],
    )
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    session_id = await _insert_attempt(
        test_engine, user_id=user_id, game_id=game_id, attempt=_missed(1, 40)
    )
    try:
        due = await _due(test_engine, user_id)
        windows = await _compose(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, [game_id])
    assert due == []
    assert windows == []


@pytest.mark.asyncio
async def test_another_qualifying_blunder_in_the_game_does_not_keep_a_missed_one_due(
    test_engine,
) -> None:
    """The live check reads the missed blunder's own flaw row, not any blunder of the game.

    The window names a ply that holds no stored blunder (a retag removed it), while the game
    still holds a qualifying blunder at another ply.
    """
    user_id = await _user(test_engine, "bc-repeat-other-ply")
    game_ids = await _seed_games(test_engine, user_id, 1)
    session_id = await _insert_attempt(
        test_engine,
        user_id=user_id,
        game_id=game_ids[0],
        attempt=_missed(1, 40),
        blunder_ply=_USER_BLUNDER_PLY - 2,
    )
    try:
        due = await _due(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, game_ids)
    assert due == []


@pytest.mark.asyncio
async def test_missed_blunder_that_is_no_longer_a_blunder_is_not_due(test_engine) -> None:
    """A retag can turn the stored blunder into a mistake; its score facts stay as they were."""
    user_id = await _user(test_engine, "bc-repeat-retagged")
    game_ids = await _seed_games(test_engine, user_id, 1)
    session_id = await _insert_attempt(
        test_engine, user_id=user_id, game_id=game_ids[0], attempt=_missed(1, 40)
    )
    try:
        before = await _due(test_engine, user_id)
        async with test_engine.begin() as conn:
            await conn.execute(
                update(GameFlaw)
                .where(GameFlaw.game_id == game_ids[0], GameFlaw.ply == _USER_BLUNDER_PLY)
                .values(severity=_SEVERITY_MISTAKE)
            )
        after = await _due(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, game_ids)
    assert len(before) == 1
    assert after == []


@pytest.mark.asyncio
async def test_missed_blunder_of_a_game_that_is_not_fully_evaluated_is_not_due(test_engine) -> None:
    """The fresh composer only picks fully evaluated games; a game under re-evaluation waits."""
    user_id = await _user(test_engine, "bc-repeat-unevaluated")
    game_ids = await _seed_games(test_engine, user_id, 1)
    session_id = await _insert_attempt(
        test_engine, user_id=user_id, game_id=game_ids[0], attempt=_missed(1, 40)
    )
    try:
        before = await _due(test_engine, user_id)
        async with test_engine.begin() as conn:
            await conn.execute(
                update(Game).where(Game.id == game_ids[0]).values(full_evals_completed_at=None)
            )
        after = await _due(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, game_ids)
    assert len(before) == 1
    assert after == []


@pytest.mark.asyncio
async def test_due_blunders_the_judge_rejects_do_not_block_the_ones_behind_them(
    test_engine, monkeypatch
) -> None:
    """D-15 (review finding): a rejected due blunder stays in the list, so the composer reads on.

    A six-sequence session reads pages of four. The five most wanted due blunders cannot be
    served; the sixth sits on the second page and must still get the repeat slot.
    """
    page_size = max_repeat_quota(_SESSION_SIZE) * REPEAT_CANDIDATE_FACTOR
    count = page_size + 2
    assert count <= page_size * REPEAT_MAX_PAGES
    user_id = await _user(test_engine, "bc-repeat-paging")
    game_ids = await _seed_games(test_engine, user_id, count)
    rejected = set(game_ids[:-1])
    original = selection._repeat_item

    def reject_all_but_the_last(slot, item, batch, rng):  # noqa: ANN001, ANN202
        return None if item.game_id in rejected else original(slot, item, batch, rng)

    monkeypatch.setattr(selection, "_repeat_item", reject_all_but_the_last)
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    session_ids: list[int] = []
    try:
        for rank, game_id in enumerate(game_ids):
            # The older miss comes first, so the servable game is the last of the list.
            session_ids.append(
                await _insert_attempt(
                    test_engine,
                    user_id=user_id,
                    game_id=game_id,
                    attempt=_missed(1, 60 - rank),
                )
            )
        windows = await _compose(test_engine, user_id, count=_SESSION_SIZE)
    finally:
        await delete_blunder_check_sessions(test_engine, session_ids)
        await delete_games(test_engine, game_ids)
    assert [w.game_id for w in windows if w.attempt > FIRST_ATTEMPT] == [game_ids[-1]]


@pytest.mark.asyncio
async def test_missed_blunder_of_a_deleted_game_is_not_due(test_engine) -> None:
    """D-13: the window outlives its game (SET NULL), but the re-draw needs the game."""
    user_id = await _user(test_engine, "bc-repeat-gone")
    game_ids = await _seed_games(test_engine, user_id, 1)
    session_id = await _insert_attempt(
        test_engine, user_id=user_id, game_id=game_ids[0], attempt=_missed(1, 40)
    )
    try:
        before = await _due(test_engine, user_id)
        await delete_games(test_engine, game_ids)
        after = await _due(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, game_ids)
    assert len(before) == 1 and after == []


# ---------------------------------------------------------------------------
# AC-4 / AC-5: quota and order
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("count", "quota"), [(6, 1), (12, 2), (18, 3)])
def test_quota_is_one_per_six_sequences_without_a_draw(count: int, quota: int) -> None:
    rng = random.Random(0)
    state = rng.getstate()
    assert draw_repeat_quota(count, rng) == quota
    # A whole quota consumes no randomness: the usual session composes on the same stream.
    assert rng.getstate() == state
    assert max_repeat_quota(count) == quota


@pytest.mark.parametrize("count", [1, 3, 8, 10])
def test_fractional_quota_is_rounded_at_random_around_the_share(count: int) -> None:
    rng = random.Random(count)
    draws = [draw_repeat_quota(count, rng) for _ in range(4000)]
    low = int(count * REPEAT_SHARE)
    assert set(draws) == {low, low + 1}
    assert max(draws) <= max_repeat_quota(count)
    assert sum(draws) / len(draws) == pytest.approx(count * REPEAT_SHARE, abs=0.03)


@pytest.mark.asyncio
async def test_session_holds_no_more_repeats_than_the_quota_and_takes_the_top_of_the_list(
    test_engine, monkeypatch
) -> None:
    user_id = await _user(test_engine, "bc-repeat-quota")
    game_ids = await _seed_games(test_engine, user_id, 3)
    scores = dict(zip(game_ids, (0.80, 0.95, 0.90)))
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    session_ids: list[int] = []
    try:
        for game_id, score in scores.items():
            session_ids.append(
                await _insert_attempt(
                    test_engine,
                    user_id=user_id,
                    game_id=game_id,
                    attempt=_missed(1, 40, score=score),
                )
            )
        one = await _compose(test_engine, user_id, count=_SESSION_SIZE)
        two = await _compose(test_engine, user_id, count=2 * _SESSION_SIZE)
    finally:
        await delete_blunder_check_sessions(test_engine, session_ids)
        await delete_games(test_engine, game_ids)
    by_score = sorted(game_ids, key=lambda game_id: -scores[game_id])
    assert [w.game_id for w in one] == by_score[:1]
    assert {w.game_id for w in two} == set(by_score[:2])
    assert all(w.attempt == 2 for w in one + two)


@pytest.mark.asyncio
async def test_repeats_never_take_a_herring_slot(test_engine, monkeypatch) -> None:
    user_id = await _user(test_engine, "bc-repeat-herring")
    game_ids = await _seed_games(test_engine, user_id, 1)
    _force_shape(monkeypatch, _HERRING_SHAPE)
    session_id = await _insert_attempt(
        test_engine, user_id=user_id, game_id=game_ids[0], attempt=_missed(1, 40)
    )
    try:
        windows = await _compose(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, game_ids)
    assert windows, "the game still supplies herring windows"
    assert all(w.blunder_ply is None and w.attempt == 1 for w in windows)


@pytest.mark.asyncio
async def test_due_order_is_own_first_then_score_then_age(test_engine) -> None:
    user_id = await _user(test_engine, "bc-repeat-order")
    stranger = await _user(test_engine, "bc-repeat-order-stranger")
    own = await _seed_games(test_engine, user_id, 3)
    foreign = await _seed_games(test_engine, stranger, 1)
    plan = [
        (foreign[0], _missed(1, 40, score=0.99, is_own=False)),
        (own[0], _missed(1, 20, score=0.90)),
        (own[1], _missed(1, 30, score=0.90)),
        (own[2], _missed(1, 40, score=0.95)),
    ]
    session_ids: list[int] = []
    try:
        for game_id, attempt in plan:
            session_ids.append(
                await _insert_attempt(
                    test_engine, user_id=user_id, game_id=game_id, attempt=attempt
                )
            )
        due = await _due(test_engine, user_id)
        capped = await _due(test_engine, user_id, limit=2)
    finally:
        await delete_blunder_check_sessions(test_engine, session_ids)
        await delete_games(test_engine, own + foreign)
    # Own before foreign; the higher score; at equal score the older miss.
    assert [item.game_id for item in due] == [own[2], own[1], own[0], foreign[0]]
    assert [item.is_own for item in due] == [True, True, True, False]
    assert all(item.attempt == 2 and item.missed_position == 1 for item in due)
    assert [item.game_id for item in capped] == [own[2], own[1]]


# ---------------------------------------------------------------------------
# AC-6: the re-draw
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("missed_position", [1, 2, 3])
def test_repeat_shape_avoids_the_missed_position_when_the_blunder_fits_elsewhere(
    missed_position: int,
) -> None:
    for seed in range(200):
        shape = draw_repeat_shape(MAX_BLUNDER_POSITION, missed_position, random.Random(seed))
        assert shape.blunder_position is not None
        assert shape.blunder_position != missed_position
        assert 1 <= shape.blunder_position <= shape.length


def test_repeat_shape_stays_within_the_positions_the_blunder_fits() -> None:
    positions = {
        draw_repeat_shape(2, 1, random.Random(seed)).blunder_position for seed in range(200)
    }
    assert positions == {2}
    spread = {
        draw_repeat_shape(3, None, random.Random(seed)).blunder_position for seed in range(200)
    }
    assert spread == {1, 2, 3}


def test_repeat_shape_falls_back_to_the_only_position_that_fits() -> None:
    for seed in range(50):
        shape = draw_repeat_shape(1, 1, random.Random(seed))
        assert shape.blunder_position == 1
        assert shape.length in WINDOW_LENGTHS


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [0, 1, 2, 3])
async def test_repeat_window_starts_at_another_move_than_the_missed_one(
    test_engine, monkeypatch, seed: int
) -> None:
    # The seeded blunder has 20 clean user moves before it, so it fits every position.
    _, windows = await _compose_after(
        test_engine, monkeypatch, [_missed(1, 40, blunder_position=1)], seed=seed
    )
    assert len(windows) == 1
    repeat = windows[0]
    assert repeat.blunder_position is not None and repeat.blunder_position > 1
    assert repeat.blunder_ply == _USER_BLUNDER_PLY
    assert repeat.first_ply == _USER_BLUNDER_PLY - 2 * (repeat.blunder_position - 1)
    assert repeat.window_length >= repeat.blunder_position


# ---------------------------------------------------------------------------
# AC-7: cross-mode cooldown
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_repeat_inside_the_puzzle_cooldown_waits(test_engine, monkeypatch) -> None:
    user_id = await _user(test_engine, "bc-repeat-cooled")
    game_ids = await _seed_games(test_engine, user_id, 1)
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    session_id = await _insert_attempt(
        test_engine, user_id=user_id, game_id=game_ids[0], attempt=_missed(1, 40)
    )
    try:
        cooled = await _compose(
            test_engine, user_id, cooled_pairs=[(game_ids[0], _USER_BLUNDER_PLY)]
        )
        free = await _compose(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, [session_id])
        await delete_games(test_engine, game_ids)
    assert cooled == []
    assert [w.attempt for w in free] == [2]


# ---------------------------------------------------------------------------
# AC-8: a pending repeat in the open session
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pending_repeat_in_the_open_session_blocks_a_second_copy(test_engine) -> None:
    user_id = await _user(test_engine, "bc-repeat-pending")
    game_ids = await _seed_games(test_engine, user_id, 1)
    session_ids = [
        await _insert_attempt(
            test_engine, user_id=user_id, game_id=game_ids[0], attempt=_missed(1, 40)
        )
    ]
    try:
        before = await _due(test_engine, user_id)
        session_ids.append(
            await _insert_attempt(
                test_engine,
                user_id=user_id,
                game_id=game_ids[0],
                attempt=_Attempt(2, None, 0, status="open"),
            )
        )
        pending = await _due(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, session_ids)
        await delete_games(test_engine, game_ids)
    assert len(before) == 1
    assert pending == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("copies", "expected_attempts"),
    [
        # Missed in the stale copy, caught in the live one: the catch ends the chain.
        ((WindowOutcome.MISSED, WindowOutcome.CAUGHT), []),
        # Caught in the stale copy, missed in the live one: still caught.
        ((WindowOutcome.CAUGHT, WindowOutcome.MISSED), []),
        # Missed in both: one third chance, not two.
        ((WindowOutcome.MISSED, WindowOutcome.MISSED), [MAX_ATTEMPTS]),
    ],
)
async def test_two_ended_copies_of_one_attempt_read_as_one_chain(
    test_engine, copies: tuple[WindowOutcome, WindowOutcome], expected_attempts: list[int]
) -> None:
    """Review finding: a started repeat left in an expired session can be ended by a stale tab.

    The blunder was composed again with the same attempt number meanwhile, so the chain holds
    two ended second attempts. The due list must read the chain, not each row on its own.
    """
    user_id = await _user(test_engine, "bc-repeat-copies")
    game_ids = await _seed_games(test_engine, user_id, 1)
    attempts = [
        _missed(1, 60),
        _Attempt(2, copies[0], 31, status="expired"),
        _Attempt(2, copies[1], 30),
    ]
    session_ids: list[int] = []
    try:
        for attempt in attempts:
            session_ids.append(
                await _insert_attempt(
                    test_engine, user_id=user_id, game_id=game_ids[0], attempt=attempt
                )
            )
        due = await _due(test_engine, user_id)
    finally:
        await delete_blunder_check_sessions(test_engine, session_ids)
        await delete_games(test_engine, game_ids)
    assert [item.attempt for item in due] == expected_attempts


# ---------------------------------------------------------------------------
# Stored rows: the repeat arm, the first-miss lookup and the CHECK constraints (AC-12)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_repeat_window_is_stored_with_its_attempt_and_the_repeat_arm(
    test_engine, monkeypatch
) -> None:
    user_id = await _user(test_engine, "bc-repeat-stored")
    game_ids = await _seed_games(test_engine, user_id, 1)
    _force_shape(monkeypatch, _BLUNDER_SHAPE)
    first_miss = _missed(1, 40)
    session_ids = [
        await _insert_attempt(test_engine, user_id=user_id, game_id=game_ids[0], attempt=first_miss)
    ]
    try:
        windows = await _compose(test_engine, user_id)
        async with _maker(test_engine)() as session:
            async with session.begin():
                new_id = await repo.insert_session(
                    session,
                    user_id=user_id,
                    windows=windows,
                    now_utc=_NOW,
                    session_date=_NOW.date(),
                    expires_on=_NOW.date() + datetime.timedelta(days=1),
                )
            assert new_id is not None
            session_ids.append(new_id)
            row = (
                await session.execute(
                    select(BlunderCheckWindow).where(BlunderCheckWindow.session_id == new_id)
                )
            ).scalar_one()
            missed_at = await repo.first_missed_at(
                session, user_id=user_id, game_id=game_ids[0], blunder_ply=_USER_BLUNDER_PLY
            )
            gone = await repo.first_missed_at(
                session, user_id=user_id, game_id=None, blunder_ply=_USER_BLUNDER_PLY
            )
    finally:
        await delete_blunder_check_sessions(test_engine, session_ids)
        await delete_games(test_engine, game_ids)
    assert (row.attempt, row.selection_arm) == (2, int(WindowArm.REPEAT))
    assert row.arm_probability == pytest.approx(REPEAT_ARM_PROBABILITY)
    assert missed_at == _NOW - datetime.timedelta(days=first_miss.days_ago)
    assert gone is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("attempt", "arm"),
    [
        (2, WindowArm.MAIN),  # a repeat must carry the repeat arm
        (1, WindowArm.REPEAT),  # a first serve must not
        (MAX_ATTEMPTS + 1, WindowArm.REPEAT),  # no fourth attempt
    ],
)
async def test_attempt_constraints_reject_inconsistent_rows(
    test_engine, attempt: int, arm: WindowArm
) -> None:
    user_id = await _user(test_engine, "bc-repeat-check")
    game_ids = await _seed_games(test_engine, user_id, 1)
    try:
        with pytest.raises(IntegrityError):
            await _insert_attempt(
                test_engine,
                user_id=user_id,
                game_id=game_ids[0],
                attempt=_missed(attempt, 40, arm=arm),
            )
    finally:
        await delete_games(test_engine, game_ids)
