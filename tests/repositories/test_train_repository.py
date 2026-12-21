"""Tests for app.repositories.train_repository's full session composition and
session lifecycle.

Coverage:
- TestComposeSlots                         : compose_slots pure arithmetic (sums to n,
                                              default N=12 -> (9, 3)).
- test_full_session_is_nine_sr_and_three_herrings : the default 75/25 mix with
                                              plenty of material on both sides.
- test_sr_shortfall_backfills_with_herrings / test_herring_shortfall_backfills_with_sr :
                                              honest cross-backfill.
- test_padding_introduces_new_drill_items_recency_first : new drill_items come
                                              from the most-recently-played games.
- test_new_drill_items_are_due_immediately : brand-new items are ACTIVE, streak 0,
                                              due the local day they are created, never pushed
                                              by FAIL_RETRY_DAYS (Phase 244).
- test_empty_pool_writes_no_session_row    : zero material -> zero puzzles, no
                                              drill_sessions row.
- test_blob_pending_count_reports_waiting_flaws : the thin-pool signal.
- Session lifecycle  : resume, expiry, eviction, frozen order.
- test_emptied_blob_item_not_reserved_when_due : an
                                              already-tracked drill_items row whose
                                              backing flaw's missed_pv_lines became
                                              the empty-array sentinel is
                                              skipped by due_stmt's fresh scan, not
                                              re-served.

get_progress:
- test_mastered_and_parked_counts_exclude_other_users_rows : the two-user
                                              isolation proof.
- test_first_settlement_replays_pre_existing_history : the all-null
                                              retroactivity case.
- test_progress_read_is_idempotent           : two reads with no new sessions
                                              leave the snapshot byte-identical
                                              (idempotence).
- test_settled_week_survives_mask_change     : a settled week's judgment
                                              survives a later weekday_mask
                                              change (regression test).

Data isolation: uses the rollback-scoped ``db_session`` fixture from
tests/conftest.py, following tests/repositories/test_bot_game_settings_repository.py's
precedent — no committed rows leak between tests.
"""

from __future__ import annotations

import dataclasses
import datetime
import random
import uuid
from collections.abc import Sequence
from typing import Literal, get_args

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.drill_item import DrillItem, DrillStatus
from app.models.drill_session import DrillSession
from app.models.drill_solve import DrillMoveQuality, DrillSolve, DrillSource
from app.models.game import Game
from app.models.game_best_move import GameBestMove
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.herring_pool import HerringPool
from app.models.train_settings import TrainSettings
from app.services.train_onboarding import FirstPuzzleTier
from app.services.train_scheduler import DEFAULT_PUZZLES_PER_SESSION
from app.repositories import train_repository
from app.schemas.train import OnboardingStep, SolveRecheck
from app.services.blunder_check_rules import FACEPALM_LIBRARY_LAMBDA
from app.services.flaws_service import classify_severity
from app.services.train_pool import (
    MAX_ITEMS_PER_GAME_PER_SESSION,
    ServerGradedMove,
    VettedMove,
    compose_slots,
    expected_score_for,
    pick_one_per_game,
)
from app.services.train_scheduler import ALL_WEEKDAYS_MASK, SHIELD_CAP
from tests.conftest import ensure_test_user
from tests.facepalm_seed import SEED_FACEPALM_TOLERANCE, facepalm_fact_columns
from tests.train_foreign_seed import (
    FOREIGN_KEY_UCI,
    FOREIGN_RUNNER_UP_UCI,
    FOREIGN_SHARP_PV_LINES,
    add_foreign_blunder_game,
    add_rated_games,
    add_stranger,
)

# Phase 282: these tests are about the puzzle and blunder-check rules, so Threat Check (on by
# default at size 3) is switched off for the settings rows they create.
pytestmark = pytest.mark.usefixtures("threat_check_off")

# Phase 251: the pre-existing tick tests below pin the puzzle-only completion rule, which the
# D-02 both-modes rule reduces to when blunder check is off (size 0 = not part of the day).
_PUZZLES_ONLY_BC_SIZE = 0

# Unique user ID for this test module (distinct from other repo test modules —
# see test_bot_game_settings_repository.py's 92400 / test_game_repository_persona_wins.py's
# 92401/92402). Every test in this file uses the same rollback-scoped db_session fixture,
# so reuse across test functions within the file is safe.
_USER_ID = 93100
# A second, distinct user for the get_progress cross-user isolation test.
_OTHER_USER_ID = 93101

# A real, legal opening PGN, 20 half-moves — long enough to replay every ply
# this file's fixtures use.
_PGN = (
    "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 "
    "8. c3 O-O 9. h3 Nb8 10. d4 Nbd7 *"
)

# Soft-fixture blob (dead-band exclusion): {"b": 40, "s": -30} has gap ~0.0643,
# squarely inside the [INACCURACY_DROP, BLUNDER_DROP) = [0.05, 0.15) band, so
# `pool_entry_stmt` would not admit it. `s` is 30 (holding `b` at 40) instead,
# giving a gap of ~0.0092 -- comfortably below INACCURACY_DROP -- so the
# fixture is "soft" (below SHARP_GAP_ES = 0.10) and stays admissible.
# The banded {"b": 40, "s": -30} blob survives verbatim as `_BANDED_PV_LINES`
# below, for the tests that need an in-band fixture.
_MISSED_PV_LINES = [{"b": 40, "bm": None, "s": 30, "sm": None, "su": "g8f6"}]

# The banded blob (gap ~0.0643,
# inside [INACCURACY_DROP, BLUNDER_DROP) = [0.05, 0.15)) -- the in-band
# fixture the dead-band tests use to prove pool_entry_stmt/due_stmt/
# get_waiting_puzzle_count all exclude it.
_BANDED_PV_LINES = [{"b": 40, "bm": None, "s": -30, "sm": None, "su": "g8f6"}]

# A node-0 whose best-vs-second gap CLEARS the dead
# band (900 vs 400 cp, gap ~0.151 >= BLUNDER_DROP=0.15, so dead_band_admissible
# is NOT what excludes this row) but whose second-best (400 cp) is at or above
# SECOND_BEST_WINNING_FLOOR_CP (200) from the white mover's POV at
# `_seed_flaw_game`'s default even ply (2, white mover) -- the runner-up still
# leaves the mover clearly winning, so second_best_not_winning_admissible is
# the only clause that can be responsible for excluding it.
_STILL_WINNING_PV_LINES = [{"b": 900, "bm": None, "s": 400, "sm": None, "su": "g8f6"}]

# A comfortably winnable eval for White (well above WINNABILITY_FLOOR_ES=0.20).
_WINNABLE_CP = 300

_NOW = datetime.datetime(2026, 1, 15, 12, 0, tzinfo=datetime.timezone.utc)
_TODAY = datetime.date(2026, 1, 15)


# ---------------------------------------------------------------------------
# Seed helpers
# ---------------------------------------------------------------------------


async def _seed_flaw_game(
    db_session: AsyncSession,
    user_id: int,
    label: str,
    *,
    ply: int = 2,
    user_color: str = "white",
    missed_pv_lines: list | None = _MISSED_PV_LINES,
    prior_eval_cp: int | None = _WINNABLE_CP,
    played_at: datetime.datetime | None = None,
    existing_game_id: int | None = None,
) -> int:
    """Seed one qualifying (or blob-pending) blunder flaw row + prior eval.

    Attaches to `existing_game_id` when given (mirroring
    `_seed_herring_pool_row`'s parameter of the same name) — for seeding
    several blunders on ONE game at different plies (the same-game cap tests)
    — else creates a fresh `Game` row as
    before.
    """
    if existing_game_id is not None:
        game_id = existing_game_id
    else:
        game = Game(
            user_id=user_id,
            platform="lichess",
            platform_game_id=f"{label}-{uuid.uuid4().hex[:8]}",
            platform_url="https://lichess.org/test",
            pgn=_PGN,
            result="1-0",
            user_color=user_color,
            time_control_str="600+0",
            time_control_bucket="blitz",
            time_control_seconds=600,
            base_time_seconds=600,
            increment_seconds=0.0,
            rated=True,
            is_computer_game=False,
            ply_count=20,
            full_evals_completed_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
            played_at=played_at,
        )
        db_session.add(game)
        await db_session.flush()
        game_id = game.id

    flaw_kwargs: dict[str, object] = dict(
        user_id=user_id,
        game_id=game_id,
        ply=ply,
        severity=2,  # blunder
        phase=0,
        is_miss=False,
        is_lucky=False,
        is_reversed=False,
        is_squandered=False,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR",
    )
    if missed_pv_lines is not None:
        # JSONB gotcha (project_asyncpg_jsonb_null_vs_sql_null): omit the column
        # entirely for a true SQL NULL rather than passing None explicitly.
        flaw_kwargs["missed_pv_lines"] = missed_pv_lines
    db_session.add(GameFlaw(**flaw_kwargs))

    if prior_eval_cp is not None:
        db_session.add(
            GamePosition(
                user_id=user_id,
                game_id=game_id,
                ply=ply - 1,
                full_hash=1_000_000 + game_id * 100 + ply,
                white_hash=2_000_000 + game_id * 100 + ply,
                black_hash=3_000_000 + game_id * 100 + ply,
                eval_cp=prior_eval_cp,
                eval_mate=None,
            )
        )
    await db_session.flush()
    return game_id


async def _seed_herring_game(
    db_session: AsyncSession,
    user_id: int,
    label: str,
    *,
    ply: int = 8,
    user_color: str = "white",
    best_cp: int = 50,
    second_cp: int = 45,
    maia_prob: float = 0.9,
    prior_eval_cp: int | None = 300,
    played_at: datetime.datetime | None = None,
) -> int:
    """Seed one game + one game_best_moves red-herring candidate + prior eval."""
    game = Game(
        user_id=user_id,
        platform="lichess",
        platform_game_id=f"{label}-{uuid.uuid4().hex[:8]}",
        platform_url="https://lichess.org/test",
        pgn=_PGN,
        result="1-0",
        user_color=user_color,
        time_control_str="600+0",
        time_control_bucket="blitz",
        time_control_seconds=600,
        base_time_seconds=600,
        increment_seconds=0.0,
        rated=True,
        is_computer_game=False,
        ply_count=20,
        full_evals_completed_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        played_at=played_at,
    )
    db_session.add(game)
    await db_session.flush()
    game_id: int = game.id

    db_session.add(
        GameBestMove(
            game_id=game_id,
            ply=ply,
            maia_prob=maia_prob,
            best_cp=best_cp,
            best_mate=None,
            second_cp=second_cp,
            second_mate=None,
        )
    )
    if prior_eval_cp is not None:
        db_session.add(
            GamePosition(
                user_id=user_id,
                game_id=game_id,
                ply=ply - 1,
                full_hash=4_000_000 + game_id * 100 + ply,
                white_hash=5_000_000 + game_id * 100 + ply,
                black_hash=6_000_000 + game_id * 100 + ply,
                eval_cp=prior_eval_cp,
                eval_mate=None,
            )
        )
    await db_session.flush()
    return game_id


# A default 5-entry MultiPV-5 ladder (white POV, best-first) for pool-row
# fixtures that don't care about the exact ladder shape. Deliberately clears
# BOTH of herring_stmt's query-time gates so a fixture
# using this default is, by construction, a valid non-degenerate herring:
# PV0/PV1/PV2 all fall within INACCURACY_DROP (0.05 ES) of PV0 (3 qualifying
# moves, above HERRING_MIN_QUALIFYING_MOVES=2), and PV0-to-PV4 is ~0.092 ES,
# comfortably above HERRING_DEGENERATE_MIN_GAP_ES (0.02).
_DEFAULT_LADDER: list[dict[str, object]] = [
    {"move_uci": "e2e4", "cp": 60, "mate": None},
    {"move_uci": "d2d4", "cp": 45, "mate": None},
    {"move_uci": "g1f3", "cp": 20, "mate": None},
    {"move_uci": "c2c4", "cp": -10, "mate": None},
    {"move_uci": "b1c3", "cp": -40, "mate": None},
]


async def _seed_herring_pool_row(
    db_session: AsyncSession,
    user_id: int,
    label: str,
    *,
    existing_game_id: int | None = None,
    ply: int = 8,
    mover_color: str = "white",
    fen: str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    arriving_move_uci: str | None = "e2e4",
    phase: int = 1,
    played_at: datetime.datetime | None = None,
    ladder: list[dict[str, object]] | None = None,
) -> tuple[int, int]:
    """Seed one `herring_pool` row (sibling to `_seed_herring_game`
    above, which seeds the superseded source and stays where it is until the
    herring-pool source replaces that block).

    Attaches to `existing_game_id` when given (for own-game-herring collision
    tests), else creates a fresh `Game` row. Returns `(game_id,
    herring_pool_id)`.
    """
    if existing_game_id is not None:
        game_id = existing_game_id
    else:
        game = Game(
            user_id=user_id,
            platform="lichess",
            platform_game_id=f"{label}-{uuid.uuid4().hex[:8]}",
            platform_url="https://lichess.org/test",
            pgn=_PGN,
            result="1-0",
            user_color="white",
            time_control_str="600+0",
            time_control_bucket="blitz",
            time_control_seconds=600,
            base_time_seconds=600,
            increment_seconds=0.0,
            rated=True,
            is_computer_game=False,
            ply_count=20,
            full_evals_completed_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
            played_at=played_at,
        )
        db_session.add(game)
        await db_session.flush()
        game_id = game.id

    row = HerringPool(
        user_id=user_id,
        game_id=game_id,
        ply=ply,
        mover_color=mover_color,
        fen=fen,
        arriving_move_uci=arriving_move_uci,
        phase=phase,
        source_played_at=played_at,
        ladder=ladder if ladder is not None else _DEFAULT_LADDER,
    )
    db_session.add(row)
    await db_session.flush()
    return game_id, row.id


# Phase 263: strangers' blunders are the only filler of a short session. The foreign draw is global
# across users, so a test that needs it requests `real_foreign_draw` and pins its solver to level
# 2600 (three rated games at raw 2700, where no other test seeds) with `_seed_foreign_blunders`.
_FOREIGN_RATING = 2700
_FOREIGN_SOLVER_RATED_GAMES = 3


async def _seed_foreign_blunders(
    db_session: AsyncSession,
    count: int,
    *,
    missed_pv_lines: list[dict[str, object]] | None = None,
) -> list[int]:
    """Pin `_USER_ID` to level 2600 and seed `count` games of one non-guest stranger.

    Each game holds one qualifying blunder at raw 2700, so the draw offers exactly `count`
    puzzles (one per game). The soft default blob keeps the type-sensitive tests unchanged. Rolled
    back with `db_session`, so nothing leaks into the global draw of other tests.
    """
    await ensure_test_user(db_session, _USER_ID)
    await add_rated_games(
        db_session,
        user_id=_USER_ID,
        rating=_FOREIGN_RATING,
        count=_FOREIGN_SOLVER_RATED_GAMES,
    )
    stranger_id = await add_stranger(db_session, label="repo-foreign")
    game_ids: list[int] = []
    for _ in range(count):
        if missed_pv_lines is None:
            game_id = await add_foreign_blunder_game(
                db_session, owner_id=stranger_id, owner_rating=_FOREIGN_RATING
            )
        else:
            game_id = await add_foreign_blunder_game(
                db_session,
                owner_id=stranger_id,
                owner_rating=_FOREIGN_RATING,
                missed_pv_lines=missed_pv_lines,
            )
        game_ids.append(game_id)
    return game_ids


# ---------------------------------------------------------------------------
# TestComposeSlots — pure arithmetic, no DB
# ---------------------------------------------------------------------------


class TestComposeSlots:
    @pytest.mark.parametrize("n", range(1, 21))
    def test_compose_slots_sums_to_n(self, n: int) -> None:
        sr_slots, herring_slots = compose_slots(n)
        assert sr_slots + herring_slots == n

    def test_compose_slots_default_n_is_nine_three(self) -> None:
        assert compose_slots(12) == (9, 3)


# ---------------------------------------------------------------------------
# Composition mix + backfill
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_full_session_is_nine_sr_and_three_herrings(db_session: AsyncSession) -> None:
    """Plenty of material on both sides -> exactly the 9/3 split at N=12.

    Pins puzzles_per_session=12 explicitly (DEFAULT_PUZZLES_PER_SESSION
    is 6) — this test is about compose_slots' 75/25 mix at a
    specific N, not about the ambient default value, which has its own
    coverage elsewhere (test_get_settings_creates_defaults_on_first_touch).
    """
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(12):
        await _seed_flaw_game(db_session, _USER_ID, f"full-sr-{i}")
    for i in range(5):
        await _seed_herring_pool_row(db_session, _USER_ID, f"full-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.session_id is not None
    assert composed.puzzle_count == 12
    assert composed.requested_count == 12

    rows = (
        (
            await db_session.execute(
                select(DrillSolve.source).where(DrillSolve.session_id == composed.session_id)
            )
        )
        .scalars()
        .all()
    )
    assert sum(1 for s in rows if s == DrillSource.SR_ITEM) == 9
    assert sum(1 for s in rows if s == DrillSource.RED_HERRING) == 3


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_sr_shortfall_backfills_with_herrings(db_session: AsyncSession) -> None:
    """Too few SR items no longer pull EXTRA herrings past `herring_slots`: the
    herring side is capped at `floor(n * HERRING_SHARE)` and every remaining
    shortfall routes to the foreign stage instead, so "2 SR + 10 herrings"
    becomes "2 SR + 3 herrings (the cap) + 7 foreign blunders".

    Pins puzzles_per_session=12 explicitly (DEFAULT_PUZZLES_PER_SESSION
    is 6) so the SR shortfall this test exercises stays a genuine
    shortfall relative to sr_slots.
    """
    await _seed_foreign_blunders(db_session, 10)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(2):
        await _seed_flaw_game(db_session, _USER_ID, f"short-sr-{i}")
    for i in range(15):
        await _seed_herring_pool_row(db_session, _USER_ID, f"short-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.session_id is not None
    assert composed.puzzle_count == 12  # full N despite the SR shortfall

    rows = (
        (
            await db_session.execute(
                select(DrillSolve.source).where(DrillSolve.session_id == composed.session_id)
            )
        )
        .scalars()
        .all()
    )
    assert sum(1 for s in rows if s == DrillSource.SR_ITEM) == 2
    # Capped at floor(12 * HERRING_SHARE) == 3, never grown past it.
    assert sum(1 for s in rows if s == DrillSource.RED_HERRING) == 3
    # The residual shortfall (12 - 2 - 3 == 7) is foreign blunders, not herring.
    assert sum(1 for s in rows if s == DrillSource.FOREIGN_BLUNDER) == 7
    assert sum(1 for s in rows if s == DrillSource.LEGACY_SHARP_FILLER) == 0


@pytest.mark.asyncio
async def test_herring_shortfall_backfills_with_sr(db_session: AsyncSession) -> None:
    """Too few herrings -> SR items fill the gap up to N.

    Pins puzzles_per_session=12 explicitly (DEFAULT_PUZZLES_PER_SESSION
    is 6) so the herring shortfall this test exercises stays a
    genuine shortfall relative to herring_slots.
    """
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(15):
        await _seed_flaw_game(db_session, _USER_ID, f"hshort-sr-{i}")
    await _seed_herring_pool_row(db_session, _USER_ID, "hshort-herring-0")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.session_id is not None
    assert composed.puzzle_count == 12  # full N despite the herring shortfall

    rows = (
        (
            await db_session.execute(
                select(DrillSolve.source).where(DrillSolve.session_id == composed.session_id)
            )
        )
        .scalars()
        .all()
    )
    assert sum(1 for s in rows if s == DrillSource.SR_ITEM) == 11
    assert sum(1 for s in rows if s == DrillSource.RED_HERRING) == 1


@pytest.mark.asyncio
async def test_fully_empty_herring_pool_backfills_with_sr(db_session: AsyncSession) -> None:
    """With ZERO herring_pool rows (not `test_herring_shortfall_
    backfills_with_sr`'s partial-shortfall ONE), a composed session still
    returns a full N of 100% SR items, `waiting_count` stays honest, and
    neither `herring_stmt` invocation (exclude_served=True, then the
    exclude_served=False fallback) raises on the empty table.

    This is a deliberate sibling of the partial-shortfall test above: that
    test hits the same cross-backfill branch, but the herring source is the
    `herring_pool` table, so the zero case deserves its own regression
    rather than inheriting confidence from a test that never exercised zero
    rows. The empty-pool window needs NO new handling in
    `compose_and_materialize_session` — if this test fails, the fix belongs in
    the herring source query, not in a new empty-pool special case here.

    Pins puzzles_per_session=12 explicitly (DEFAULT_PUZZLES_PER_SESSION
    is 6) so all 12 SR flaw games seeded below are needed to fill N.
    """
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(12):
        await _seed_flaw_game(db_session, _USER_ID, f"emptypool-sr-{i}")
    # Deliberately zero herring_pool rows — the case this test exists to pin.

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.session_id is not None
    assert composed.puzzle_count == 12  # full N from SR alone, no herring source at all

    rows = (
        await db_session.execute(
            select(DrillSolve.source, DrillSolve.herring_pool_id).where(
                DrillSolve.session_id == composed.session_id
            )
        )
    ).all()
    assert len(rows) == 12
    assert all(source == DrillSource.SR_ITEM for source, _herring_pool_id in rows)
    assert all(herring_pool_id is None for _source, herring_pool_id in rows)

    # waiting_count must stay honest (neither inflated nor deflated by the
    # absent herring source): the just-composed open session reserved all 12
    # seeded SR puzzles, none solved yet.
    waiting_count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=settings_row, today=_TODAY
    )
    assert waiting_count == 12


@pytest.mark.asyncio
async def test_padding_introduces_new_drill_items_recency_first(db_session: AsyncSession) -> None:
    """The newly-tracked drill_items correspond to the most recently played games.

    Pins puzzles_per_session=12 explicitly (DEFAULT_PUZZLES_PER_SESSION
    is 6) — the 9-most-recent/3-oldest split below is keyed to N=12.
    """
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    game_ids: list[int] = []
    base = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    for i in range(12):
        game_id = await _seed_flaw_game(
            db_session,
            _USER_ID,
            f"recency-sr-{i}",
            played_at=base + datetime.timedelta(days=i),  # game 11 is most recent
        )
        game_ids.append(game_id)
    # Enough herring material that the herring side is never short (no SR cross-backfill).
    for i in range(5):
        await _seed_herring_pool_row(db_session, _USER_ID, f"recency-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.puzzle_count == 12

    tracked_game_ids = set(
        (await db_session.execute(select(DrillItem.game_id).where(DrillItem.user_id == _USER_ID)))
        .scalars()
        .all()
    )
    expected_tracked = set(game_ids[3:])  # 9 most-recently-played games (indices 3..11)
    excluded = set(game_ids[:3])  # 3 oldest games

    assert tracked_game_ids == expected_tracked
    assert tracked_game_ids.isdisjoint(excluded)


@pytest.mark.asyncio
async def test_new_drill_items_are_due_immediately(db_session: AsyncSession) -> None:
    """Brand-new drill_items are due on their first session (Phase 244).

    Item creation in session composition sets `due_date` to the local day,
    status ACTIVE, streak 0: they are never pushed out by FAIL_RETRY_DAYS (that
    delay applies only to a wrong SOLVE). Each created item is served as an
    SR row of the composed session.
    """
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    base = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    for i in range(3):
        await _seed_flaw_game(
            db_session,
            _USER_ID,
            f"due-now-{i}",
            played_at=base + datetime.timedelta(days=i),
        )
    for i in range(5):
        await _seed_herring_pool_row(db_session, _USER_ID, f"due-now-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    items = (
        (await db_session.execute(select(DrillItem).where(DrillItem.user_id == _USER_ID)))
        .scalars()
        .all()
    )
    assert items, "composition must have created new drill_items"
    for item in items:
        assert item.status == DrillStatus.ACTIVE
        assert item.streak == 0
        assert item.fail_count == 0
        assert item.ever_correct is False
        assert item.due_date == _TODAY, "a new item is due immediately, not after a retry delay"

    served = set(
        (
            await db_session.execute(
                select(DrillSolve.game_id, DrillSolve.ply).where(
                    DrillSolve.session_id == composed.session_id,
                    DrillSolve.source == int(DrillSource.SR_ITEM),
                )
            )
        ).all()
    )
    assert served == {(item.game_id, item.ply) for item in items}


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_blunder_heavy_game_contributes_exactly_one_pool_pick(
    db_session: AsyncSession,
) -> None:
    """A fresh blunder-heavy game (6
    qualifying blunders, none yet tracked as a drill_items row) contributes
    EXACTLY ONE new drill_items row and exactly one SR_ITEM drill_solves row
    to the composed session — never one per qualifying blunder — and the
    served ply is exactly `pick_one_per_game`'s own prediction for
    `(user_id, today, game_id)` over that game's deduped candidate list.

    Uses the DEFAULT puzzles_per_session=6 (no upsert_settings override):
    compose_slots(6) = (sr_slots=5, herring_slots=1). With only one capped
    SR candidate, the SR side is short by construction, so plenty of
    herring material is seeded to prove the cap doesn't relax under
    cross-backfill (the due-item tests below cover that); this test must not
    accidentally depend on an unbacked cross-backfill assumption. The residual shortfall
    routes to the foreign stage (not extra herrings) — foreign blunders are
    seeded so `puzzle_count` still reaches the full 6; this test's own
    assertions are scoped to the SR side and are unaffected either way.
    """
    await _seed_foreign_blunders(db_session, 6)
    plies = [2, 4, 6, 8, 10, 12]
    game_id = await _seed_flaw_game(db_session, _USER_ID, "blunderheavy-0", ply=plies[0])
    for ply in plies[1:]:
        await _seed_flaw_game(
            db_session, _USER_ID, "blunderheavy-n", ply=ply, existing_game_id=game_id
        )
    for i in range(6):
        await _seed_herring_pool_row(db_session, _USER_ID, f"blunderheavy-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None
    assert composed.puzzle_count == 6

    tracked_items = (
        (
            await db_session.execute(
                select(DrillItem).where(DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(tracked_items) == 1

    sr_solves = (
        (
            await db_session.execute(
                select(DrillSolve).where(
                    DrillSolve.session_id == composed.session_id,
                    DrillSolve.source == DrillSource.SR_ITEM,
                    DrillSolve.game_id == game_id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(sr_solves) == 1

    # deduped_pool's order for a single game_id is GameFlaw.ply ASC (the
    # query's tertiary ORDER BY key, game_id/played_at both constant here)
    # — matches the ascending `plies` list built above.
    candidates = [(game_id, ply, None) for ply in plies]
    predicted = pick_one_per_game(candidates, user_id=_USER_ID, session_date=_TODAY)
    assert len(predicted) == MAX_ITEMS_PER_GAME_PER_SESSION
    assert sr_solves[0].ply == predicted[0][1]
    assert tracked_items[0].ply == predicted[0][1]


# --- Pool entry dedupes on position, not only on (game_id, ply) ---
# A position reached twice (a repetition, or the same position in two games) is one puzzle.
# `_seed_flaw_game` only seeds the ply-1 row, so these tests add the flaw ply's own row, whose
# pre-push full_hash is the position the user had to move in.

_TWIN_HASH = 7_777_000_001
_OTHER_HASH = 7_777_000_002


async def _seed_flaw_position(
    db_session: AsyncSession, *, game_id: int, ply: int, full_hash: int
) -> None:
    db_session.add(
        GamePosition(
            user_id=_USER_ID,
            game_id=game_id,
            ply=ply,
            full_hash=full_hash,
            white_hash=full_hash + 1,
            black_hash=full_hash + 2,
        )
    )
    await db_session.flush()


async def _seed_item(
    db_session: AsyncSession, *, game_id: int, ply: int, status: DrillStatus
) -> None:
    db_session.add(
        DrillItem(
            user_id=_USER_ID,
            game_id=game_id,
            ply=ply,
            status=status,
            streak=0,
            due_date=_TODAY,
            fail_count=3 if status == DrillStatus.PARKED else 0,
            ever_correct=False,
        )
    )
    await db_session.flush()


async def _fresh_pairs(db_session: AsyncSession) -> list[tuple[int, int]]:
    candidates = await train_repository._fresh_pool_candidates(
        db_session, user_id=_USER_ID, cooled=[]
    )
    return [(game_id, ply) for game_id, ply, _ in candidates]


@pytest.mark.asyncio
async def test_pool_admits_a_repeated_position_once(db_session: AsyncSession) -> None:
    """Two untracked flaws on the same position in one game: only the earlier ply is a candidate."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "repeat-0", ply=2)
    await _seed_flaw_game(db_session, _USER_ID, "repeat-1", ply=6, existing_game_id=game_id)
    await _seed_flaw_game(db_session, _USER_ID, "repeat-2", ply=10, existing_game_id=game_id)
    await _seed_flaw_position(db_session, game_id=game_id, ply=2, full_hash=_TWIN_HASH)
    await _seed_flaw_position(db_session, game_id=game_id, ply=6, full_hash=_TWIN_HASH)
    await _seed_flaw_position(db_session, game_id=game_id, ply=10, full_hash=_OTHER_HASH)

    assert await _fresh_pairs(db_session) == [(game_id, 2), (game_id, 10)]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [DrillStatus.ACTIVE, DrillStatus.MASTERED, DrillStatus.PARKED])
async def test_pool_skips_twin_of_tracked_item(
    db_session: AsyncSession, status: DrillStatus
) -> None:
    """A tracked item in any status blocks an untracked flaw on the same position, in the same game
    and in another game; a flaw on a different position still enters."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "twin-item", ply=2)
    await _seed_flaw_game(db_session, _USER_ID, "twin-same-game", ply=6, existing_game_id=game_id)
    other_game = await _seed_flaw_game(db_session, _USER_ID, "twin-other-game", ply=4)
    control_game = await _seed_flaw_game(db_session, _USER_ID, "twin-control", ply=4)
    await _seed_flaw_position(db_session, game_id=game_id, ply=2, full_hash=_TWIN_HASH)
    await _seed_flaw_position(db_session, game_id=game_id, ply=6, full_hash=_TWIN_HASH)
    await _seed_flaw_position(db_session, game_id=other_game, ply=4, full_hash=_TWIN_HASH)
    await _seed_flaw_position(db_session, game_id=control_game, ply=4, full_hash=_OTHER_HASH)
    await _seed_item(db_session, game_id=game_id, ply=2, status=status)

    assert await _fresh_pairs(db_session) == [(control_game, 4)]


@pytest.mark.asyncio
async def test_multiple_due_items_same_game_serves_only_one(db_session: AsyncSession) -> None:
    """Three ACTIVE due drill_items from ONE
    game, all due today -> exactly one is served; the other two stay
    status == ACTIVE with a due_date byte-identical to what was seeded (the
    cap's skip-but-leave-untouched contract, mirroring the pre-existing
    lazy-eviction pattern a few lines above it in the source)."""
    await ensure_test_user(db_session, _USER_ID)
    plies = [2, 4, 6]
    game_id = await _seed_flaw_game(db_session, _USER_ID, "duecap-0", ply=plies[0])
    for ply in plies[1:]:
        await _seed_flaw_game(db_session, _USER_ID, "duecap-n", ply=ply, existing_game_id=game_id)
    for ply in plies:
        db_session.add(
            DrillItem(
                user_id=_USER_ID,
                game_id=game_id,
                ply=ply,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_TODAY,
                fail_count=0,
                ever_correct=False,
            )
        )
    await db_session.flush()
    for i in range(6):
        await _seed_herring_pool_row(db_session, _USER_ID, f"duecap-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None

    sr_solves = (
        (
            await db_session.execute(
                select(DrillSolve).where(
                    DrillSolve.session_id == composed.session_id,
                    DrillSolve.source == DrillSource.SR_ITEM,
                    DrillSolve.game_id == game_id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(sr_solves) == 1
    served_ply = sr_solves[0].ply

    remaining_items = (
        (
            await db_session.execute(
                select(DrillItem).where(DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(remaining_items) == 3  # skip-and-leave: no deletion, all three rows survive
    for item in remaining_items:
        if item.ply == served_ply:
            continue
        assert item.status == DrillStatus.ACTIVE
        assert item.due_date == _TODAY


@pytest.mark.asyncio
async def test_due_and_untracked_pool_same_game_never_both_appear(
    db_session: AsyncSession,
) -> None:
    """A due drill_items row from game G plus
    an untracked fresh-pool blunder from the SAME game G -> only ONE puzzle
    from G appears in the session, and no second drill_items row is created
    for G. This is the session-wide half of the requirement — the
    pool-side pick_one_per_game alone cannot prevent this collision, since
    the due item and the pool candidate are resolved by two independent
    code paths; only the shared per_game_counts guard does."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "colliding-due", ply=2)
    await _seed_flaw_game(db_session, _USER_ID, "colliding-pool", ply=4, existing_game_id=game_id)
    db_session.add(
        DrillItem(
            user_id=_USER_ID,
            game_id=game_id,
            ply=2,
            status=DrillStatus.ACTIVE,
            streak=0,
            due_date=_TODAY,
            fail_count=0,
            ever_correct=False,
        )
    )
    await db_session.flush()
    for i in range(6):
        await _seed_herring_pool_row(db_session, _USER_ID, f"colliding-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None

    sr_solves = (
        (
            await db_session.execute(
                select(DrillSolve).where(
                    DrillSolve.session_id == composed.session_id,
                    DrillSolve.source == DrillSource.SR_ITEM,
                    DrillSolve.game_id == game_id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(sr_solves) == 1
    assert sr_solves[0].ply == 2  # the already-due item wins, never the untracked pool ply

    tracked_items = (
        (
            await db_session.execute(
                select(DrillItem).where(DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(tracked_items) == 1  # no new drill_items row created for the untracked ply=4


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_cap_shortened_sr_side_fills_via_herring_backfill(db_session: AsyncSession) -> None:
    """Two blunder-heavy games (5 qualifying blunders
    each, all untracked) at puzzles_per_session=12 with plenty of herring
    material -> the session still has 12 puzzles, but the cap-induced SR
    shortfall (2 candidates found vs sr_slots=9) does not relax the
    herring cap to absorb it — the herring side stops at
    `floor(12 * HERRING_SHARE) == 3` and the residual 7-puzzle gap is foreign
    blunders instead (2 SR + 3 herrings + 7 foreign blunders). The one-per-game SR
    cap itself is proven below."""
    await _seed_foreign_blunders(db_session, 10)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    game_ids: list[int] = []
    for g in range(2):
        plies = [2, 4, 6, 8, 10]
        game_id = await _seed_flaw_game(db_session, _USER_ID, f"capshort-{g}-0", ply=plies[0])
        for ply in plies[1:]:
            await _seed_flaw_game(
                db_session, _USER_ID, f"capshort-{g}-n", ply=ply, existing_game_id=game_id
            )
        game_ids.append(game_id)
    for i in range(15):
        await _seed_herring_pool_row(db_session, _USER_ID, f"capshort-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None
    assert composed.puzzle_count == 12

    rows = (
        await db_session.execute(
            select(DrillSolve.source, DrillSolve.game_id).where(
                DrillSolve.session_id == composed.session_id
            )
        )
    ).all()
    sr_rows = [(source, gid) for source, gid in rows if source == DrillSource.SR_ITEM]
    herring_rows = [row for row in rows if row[0] == DrillSource.RED_HERRING]
    foreign_rows = [row for row in rows if row[0] == DrillSource.FOREIGN_BLUNDER]
    assert len(sr_rows) == 2
    assert len(herring_rows) == 3  # capped at floor(12 * HERRING_SHARE), never grown
    assert len(foreign_rows) == 7  # the residual shortfall, foreign blunders not herring
    assert {gid for _source, gid in sr_rows} == set(game_ids)  # exactly one SR puzzle per game


# ---------------------------------------------------------------------------
# Sharp filler — composition-ratio tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_zero_sr_material_composes_herrings_and_foreign_blunders(
    db_session: AsyncSession,
) -> None:
    """Zero SR candidates + plenty of herring material, N=8 ->
    exactly 2 RED_HERRING (floor(8 * HERRING_SHARE)) + 6 FOREIGN_BLUNDER — never
    100% herrings (the defect the filler removes) and never
    100% foreign (the herring side is still used as-is). No lichess filler is composed."""
    await _seed_foreign_blunders(db_session, 10)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=8,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(10):
        await _seed_herring_pool_row(db_session, _USER_ID, f"zero-sr-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None
    assert composed.puzzle_count == 8

    rows = (
        (
            await db_session.execute(
                select(DrillSolve.source).where(DrillSolve.session_id == composed.session_id)
            )
        )
        .scalars()
        .all()
    )
    assert sum(1 for s in rows if s == DrillSource.SR_ITEM) == 0
    assert sum(1 for s in rows if s == DrillSource.RED_HERRING) == 2
    assert sum(1 for s in rows if s == DrillSource.FOREIGN_BLUNDER) == 6
    assert sum(1 for s in rows if s == DrillSource.LEGACY_SHARP_FILLER) == 0


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_three_sr_candidates_compose_sr_herrings_and_foreign_blunders(
    db_session: AsyncSession,
) -> None:
    """3 SR candidates, N=8 (sr_slots=6, herring_slots=2) -> 3 SR_ITEM (the
    SR side genuinely has no more material, so no cross-backfill triggers
    for it), 2 RED_HERRING (the cap, never grown), 3 FOREIGN_BLUNDER (the
    residual 8 - 3 - 2 shortfall) — the herring count equals
    math.floor(8 * HERRING_SHARE) exactly, never 5."""
    await _seed_foreign_blunders(db_session, 10)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=8,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(3):
        await _seed_flaw_game(db_session, _USER_ID, f"three-sr-{i}")
    for i in range(10):
        await _seed_herring_pool_row(db_session, _USER_ID, f"three-sr-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None
    assert composed.puzzle_count == 8

    rows = (
        (
            await db_session.execute(
                select(DrillSolve.source).where(DrillSolve.session_id == composed.session_id)
            )
        )
        .scalars()
        .all()
    )
    assert sum(1 for s in rows if s == DrillSource.SR_ITEM) == 3
    assert sum(1 for s in rows if s == DrillSource.RED_HERRING) == 2
    assert sum(1 for s in rows if s == DrillSource.FOREIGN_BLUNDER) == 3
    assert sum(1 for s in rows if s == DrillSource.LEGACY_SHARP_FILLER) == 0


# ---------------------------------------------------------------------------
# own_puzzle_count
# ---------------------------------------------------------------------------


async def _setup_own_count_user(db_session: AsyncSession, label: str, own_games: int) -> None:
    """Seed foreign blunders, an 8-puzzle setting, `own_games` flawed own games and herrings."""
    await _seed_foreign_blunders(db_session, 10)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=8,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(own_games):
        await _seed_flaw_game(db_session, _USER_ID, f"{label}-sr-{i}")
    for i in range(10):
        await _seed_herring_pool_row(db_session, _USER_ID, f"{label}-herring-{i}")


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_own_puzzle_count_fresh_and_resume(db_session: AsyncSession) -> None:
    """own_puzzle_count is the number of SR_ITEM rows of the session (every position, solved or
    not), derived per response: len(surviving_sr_keys) on a fresh composition, one COUNT on resume.
    A session with 2 own puzzles reports 2 fresh and on resume after one solve, even when new
    material arrives mid-session (the session is resumed, not recomposed)."""
    await _setup_own_count_user(db_session, "own-count-two", own_games=2)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.session_id is not None
    assert first.own_puzzle_count == 2

    # One own puzzle gets solved; a third own game lands with a due item mid-session.
    sr_position = (
        await db_session.execute(
            select(DrillSolve.position)
            .where(
                DrillSolve.session_id == first.session_id,
                DrillSolve.source == DrillSource.SR_ITEM,
            )
            .limit(1)
        )
    ).scalar_one()
    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == first.session_id, DrillSolve.position == sr_position)
        .values(solved_at=_NOW)
    )
    late_game_id = await _seed_flaw_game(db_session, _USER_ID, "own-count-late")
    db_session.add(
        DrillItem(
            user_id=_USER_ID,
            game_id=late_game_id,
            ply=2,
            status=DrillStatus.ACTIVE,
            streak=0,
            due_date=_TODAY,
            fail_count=0,
            ever_correct=False,
        )
    )
    await db_session.flush()

    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert resumed.session_id == first.session_id
    assert resumed.solved_count == 1
    assert resumed.own_puzzle_count == 2


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_own_puzzle_count_is_zero_for_an_all_foreign_session(
    db_session: AsyncSession,
) -> None:
    """No own puzzles: 0 on the fresh composition and on resume (the client reads only `=== 0`)."""
    await _setup_own_count_user(db_session, "own-count-zero", own_games=0)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.session_id is not None
    assert first.own_puzzle_count == 0

    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert resumed.session_id == first.session_id
    assert resumed.own_puzzle_count == 0


@pytest.mark.asyncio
async def test_empty_composition_reports_zero_own_puzzles(db_session: AsyncSession) -> None:
    """The nothing-qualified session_id=None path reports own_puzzle_count 0."""
    await ensure_test_user(db_session, _USER_ID)

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is None
    assert composed.own_puzzle_count == 0


# None = the source has no identity column: a retired LEGACY_SHARP_FILLER history row lost its
# puzzle id with migration c4e6a8b0d375 and composition never writes one (D-03).
_IDENTITY_COLUMN_BY_SOURCE: dict[DrillSource, str | None] = {
    DrillSource.SR_ITEM: "game_id",
    DrillSource.RED_HERRING: "herring_pool_id",
    DrillSource.LEGACY_SHARP_FILLER: None,
    # Phase 263: a foreign blunder drills a real (other user's) game, so game_id is its identity;
    # its row-level shape is asserted in tests/repositories/test_train_foreign.py.
    DrillSource.FOREIGN_BLUNDER: "game_id",
}


def test_drill_solve_identity_column_matches_source() -> None:
    """Success Criterion 8 / assumption-delta invariant test: the mapping's
    key set is asserted to equal set(DrillSource) BEFORE any per-source
    non-nullness assertion — so this test goes red the instant a fourth
    DrillSource member lands without a matching identity-column mapping,
    rather than silently passing because it only checked the three members
    it already knew about."""
    assert set(_IDENTITY_COLUMN_BY_SOURCE.keys()) == set(DrillSource)

    # game_id is shared by the two sources that drill a real game (SR item, foreign blunder);
    # herring_pool_id names exactly one source's identity key. (The
    # DB-backed companion test below proves the real per-row non-nullness;
    # game_id is deliberately NOT part of this mutual-exclusivity set — see
    # that test's docstring for why a RED_HERRING row's game_id is real
    # provenance, not forced null.)
    exclusive_columns = [
        c for c in _IDENTITY_COLUMN_BY_SOURCE.values() if c is not None and c != "game_id"
    ]
    assert len(set(exclusive_columns)) == len(exclusive_columns)


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_composed_session_rows_each_carry_exactly_one_identity_column(
    db_session: AsyncSession,
) -> None:
    """DB-backed companion to test_drill_solve_identity_column_matches_source:
    a real composed session (SR, herring and foreign blunder present) is checked
    row by row against `_IDENTITY_COLUMN_BY_SOURCE`.

    `herring_pool_id` is source-exclusive (non-null only on a herring row, null for every other
    source). `game_id` is NOT included in that check: a
    fresh `RED_HERRING` row legitimately carries a non-null `game_id` too
    (own-game herrings are permitted — the herring's identity key is
    `herring_pool_id`, not `game_id`, but `game_id` is still real provenance,
    not forced null). A `FOREIGN_BLUNDER` row carries `game_id` only (the stranger's
    game is its identity); composition never writes a `LEGACY_SHARP_FILLER` row any more (D-03).
    """
    await _seed_foreign_blunders(db_session, 10)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=8,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(3):
        await _seed_flaw_game(db_session, _USER_ID, f"identity-sr-{i}")
    for i in range(10):
        await _seed_herring_pool_row(db_session, _USER_ID, f"identity-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None
    rows = (
        await db_session.execute(
            select(
                DrillSolve.source,
                DrillSolve.game_id,
                DrillSolve.herring_pool_id,
            ).where(DrillSolve.session_id == composed.session_id)
        )
    ).all()
    assert len(rows) == 8
    seen_sources: set[DrillSource] = set()
    for source_int, game_id, herring_pool_id in rows:
        source = DrillSource(source_int)
        seen_sources.add(source)
        own_column = _IDENTITY_COLUMN_BY_SOURCE[source]
        values_by_column = {
            "game_id": game_id,
            "herring_pool_id": herring_pool_id,
        }
        assert own_column is not None
        assert values_by_column[own_column] is not None
        # herring_pool_id is non-null only on a herring row — see docstring for why game_id is
        # excluded from this check.
        if own_column != "herring_pool_id":
            assert values_by_column["herring_pool_id"] is None
        if source == DrillSource.SR_ITEM:
            assert values_by_column["game_id"] is not None
        elif source == DrillSource.FOREIGN_BLUNDER:
            assert values_by_column["game_id"] is not None
            assert values_by_column["herring_pool_id"] is None
    # Every source composition can write appeared (D-03: no lichess filler row any more).
    assert seen_sources == set(DrillSource) - {DrillSource.LEGACY_SHARP_FILLER}


@pytest.mark.asyncio
async def test_empty_pool_writes_no_session_row(db_session: AsyncSession) -> None:
    """Zero qualifying material -> zero puzzles, session_id None, no drill_sessions row."""
    await ensure_test_user(db_session, _USER_ID)

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.session_id is None
    assert composed.puzzle_count == 0
    assert composed.puzzles == []

    session_count = (
        (await db_session.execute(select(DrillSession).where(DrillSession.user_id == _USER_ID)))
        .scalars()
        .all()
    )
    assert session_count == []


@pytest.mark.asyncio
async def test_blob_pending_count_reports_waiting_flaws(db_session: AsyncSession) -> None:
    """A parity-passing, winnability-passing blunder with a NULL blob is counted as
    blob_pending, not served as a puzzle."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "pending-1", ply=2, missed_pv_lines=None)

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.blob_pending_count >= 1
    assert (game_id, 2) not in {(p.game_id, p.ply) for p in composed.puzzles}


@pytest.mark.asyncio
async def test_composition_on_off_day_draws_from_same_queue(db_session: AsyncSession) -> None:
    """Ad-hoc "train now" needs no new
    backend code — neither the fresh-composition path below nor its expiry and
    one-open-session guards ever consult `weekday_mask`, so composing on a
    day whose weekday bit is NOT set must draw from the exact same due-item
    + pool queue a scheduled day would use.

    `_NOW`/`_TODAY` (2026-01-15) is a Thursday (`date.weekday() == 3`);
    pinning `weekday_mask` to Monday-only (bit 0) makes today an explicitly
    UNSCHEDULED day for this user."""
    await ensure_test_user(db_session, _USER_ID)
    monday_only_mask = 1 << 0  # Monday only — _TODAY (a Thursday) is off-schedule.
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=monday_only_mask,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(9):
        await _seed_flaw_game(db_session, _USER_ID, f"offday-sr-{i}")
    for i in range(5):
        await _seed_herring_pool_row(db_session, _USER_ID, f"offday-herring-{i}")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.session_id is not None
    assert composed.puzzle_count > 0
    # Identical to the on-schedule test_full_session_is_nine_sr_and_three_herrings
    # mix above — off-day composition draws from the exact same queue, not a
    # degraded or bypassed one.
    assert composed.puzzle_count == 12

    rows = (
        (
            await db_session.execute(
                select(DrillSolve.source).where(DrillSolve.session_id == composed.session_id)
            )
        )
        .scalars()
        .all()
    )
    assert sum(1 for s in rows if s == DrillSource.SR_ITEM) == 9
    assert sum(1 for s in rows if s == DrillSource.RED_HERRING) == 3


# ---------------------------------------------------------------------------
# Herring source: the herring_pool row
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_herring_fen_comes_from_pool_row_not_pgn(db_session: AsyncSession) -> None:
    """A herring's FEN and arriving move are read straight off the
    `herring_pool` row, never re-derived from the source game's PGN.

    Seeds a pool row whose `fen` deliberately does NOT match what the game's
    PGN would produce at that ply — if composition ever fell back to
    `fen_and_last_move_at_ply`, this assertion would catch it.

    `puzzles_per_session=4` (sr_slots=3, herring_slots=1)
    with exactly 3 SR flaw games and exactly 1 herring row fills BOTH slots
    exactly — no shortfall, no cross-backfill of any kind, so this test
    exercises the herring FEN-source contract in isolation from the
    backfill arms (a `puzzles_per_session=1` session has no herring slot at
    all: `floor(1 * HERRING_SHARE) == 0`).
    """
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=4,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(3):
        await _seed_flaw_game(db_session, _USER_ID, f"fen-mismatch-sr-{i}")
    deliberately_wrong_fen = "8/8/8/8/8/8/8/K6k w - - 0 1"
    _game_id, pool_id = await _seed_herring_pool_row(
        db_session,
        _USER_ID,
        "fen-mismatch",
        fen=deliberately_wrong_fen,
        arriving_move_uci="a1a2",
    )

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.puzzle_count == 4
    herring_puzzles = [p for p in composed.puzzles if p.herring_pool_id == pool_id]
    assert len(herring_puzzles) == 1
    puzzle = herring_puzzles[0]
    assert puzzle.fen == deliberately_wrong_fen
    assert puzzle.last_move_uci == "a1a2"

    stored_herring_pool_id = (
        await db_session.execute(
            select(DrillSolve.herring_pool_id).where(
                DrillSolve.session_id == composed.session_id,
                DrillSolve.source == DrillSource.RED_HERRING,
            )
        )
    ).scalar_one()
    assert stored_herring_pool_id == pool_id


@pytest.mark.asyncio
async def test_own_game_herring_colliding_with_sr_pick_is_dropped(db_session: AsyncSession) -> None:
    """An own-game herring is permitted, but when its `(game_id, ply)`
    matches an SR pick already selected for this session, the herring is
    dropped before insert — `uq_drill_solves_session_puzzle` never fires and
    the SR row wins the slot.
    """
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=4,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    game_id = await _seed_flaw_game(db_session, _USER_ID, "collide-sr", ply=2)
    await _seed_herring_pool_row(
        db_session, _USER_ID, "collide-herring", existing_game_id=game_id, ply=2
    )

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    # Only the SR row survives — the colliding herring was dropped, not both
    # inserted (which would have raised IntegrityError on the unique index).
    assert composed.puzzle_count == 1
    rows = (
        await db_session.execute(
            select(DrillSolve.source, DrillSolve.herring_pool_id).where(
                DrillSolve.session_id == composed.session_id
            )
        )
    ).all()
    assert len(rows) == 1
    source, herring_pool_id = rows[0]
    assert source == DrillSource.SR_ITEM
    assert herring_pool_id is None


# ---------------------------------------------------------------------------
# Session lifecycle — resume, expire, freeze, evict
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_second_compose_resumes_open_session(db_session: AsyncSession) -> None:
    await ensure_test_user(db_session, _USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "resume-1")

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.session_id is not None
    assert first.puzzle_count == 1
    assert len(first.puzzles) == 1

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert second.session_id == first.session_id
    assert [(p.game_id, p.ply) for p in second.puzzles] == [
        (p.game_id, p.ply) for p in first.puzzles
    ]

    # Mark the only puzzle solved, then recompose again (still resumes the same
    # open session) — the solved puzzle is excluded from the returned list.
    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == first.session_id, DrillSolve.position == 0)
        .values(solved_at=_NOW, correct_move=True)
    )
    await db_session.flush()

    third = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert third.session_id == first.session_id
    assert third.puzzles == []
    assert third.solved_count == 1


@pytest.mark.asyncio
async def test_fresh_composition_returns_empty_solved_results(db_session: AsyncSession) -> None:
    """An untouched fresh session carries no recorded
    outcomes yet — `solved_results` must be `[]`, not omitted or None."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "fresh-solved-results")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None
    assert composed.solved_results == []


@pytest.mark.asyncio
async def test_resume_returns_solved_results_in_position_order(db_session: AsyncSession) -> None:
    """Resuming a
    session with a subset of its puzzles solved returns one `ComposedSolvedResult`
    per solved row, ordered by `position`, matching what was recorded — the
    ingredient set a second device aggregates into the same session score the
    solving device would show. Only solved rows (positions 0 and 2) produce
    entries; the unsolved row (position 1) is excluded."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_solves(
        db_session,
        _USER_ID,
        "resume-solved-results",
        puzzle_count=3,
        solved_count=0,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == drill_session.id, DrillSolve.position == 0)
        .values(
            solved_at=_NOW,
            correct_guess=True,
            correct_move=True,
            move_quality=int(DrillMoveQuality.GOOD),
        )
    )
    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == drill_session.id, DrillSolve.position == 2)
        .values(
            solved_at=_NOW,
            correct_guess=False,
            correct_move=True,
            move_quality=int(DrillMoveQuality.INACCURACY),
        )
    )
    await db_session.flush()

    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert resumed.session_id == drill_session.id
    assert resumed.solved_count == 2
    assert resumed.solved_count == len(resumed.solved_results)
    assert [(r.correct_guess, r.move_quality) for r in resumed.solved_results] == [
        (True, "good"),
        (False, "inaccuracy"),
    ]


@pytest.mark.asyncio
async def test_resume_solved_results_degrades_legacy_null_move_quality(
    db_session: AsyncSession,
) -> None:
    """A legacy row with `move_quality IS NULL` still yields a total
    tier via `_resolve_move_quality_tier`'s boolean degradation, never a
    validation error."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_solves(
        db_session,
        _USER_ID,
        "resume-legacy-null-tier",
        puzzle_count=1,
        solved_count=0,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == drill_session.id, DrillSolve.position == 0)
        .values(solved_at=_NOW, correct_guess=True, correct_move=True, move_quality=None)
    )
    await db_session.flush()

    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert [(r.correct_guess, r.move_quality) for r in resumed.solved_results] == [
        (True, "good"),
    ]


@pytest.mark.asyncio
async def test_resume_solved_results_include_source_item_status_due_date(
    db_session: AsyncSession,
) -> None:
    """A resumed session's solved_results
    carries the joined source/item_status/due_date for an sr_item solve
    (matched against its own drill_items row), and NULL/NULL for a
    red_herring and a sharp_filler solve — neither ever has a matching
    drill_items row (that table holds only the user's own qualifying
    blunders), so the LEFT JOIN naturally yields NULL for both, exactly
    `SolveResponse`'s own nullability rule for those sources."""
    await ensure_test_user(db_session, _USER_ID)
    sr_game_id = await _seed_bare_game(db_session, _USER_ID, "solved-source-sr")
    herring_game_id = await _seed_bare_game(db_session, _USER_ID, "solved-source-herring")
    due = _TODAY + datetime.timedelta(days=3)
    db_session.add(
        DrillItem(
            user_id=_USER_ID,
            game_id=sr_game_id,
            ply=2,
            status=DrillStatus.ACTIVE,
            streak=1,
            due_date=due,
            fail_count=0,
            ever_correct=True,
        )
    )
    drill_session = DrillSession(
        user_id=_USER_ID,
        session_date=_TODAY,
        status="open",
        puzzle_count=3,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add_all(
        [
            DrillSolve(
                session_id=drill_session.id,
                position=0,
                user_id=_USER_ID,
                game_id=sr_game_id,
                ply=2,
                source=DrillSource.SR_ITEM,
                solved_at=_NOW,
                correct_guess=True,
                correct_move=True,
                move_quality=int(DrillMoveQuality.GOOD),
            ),
            DrillSolve(
                session_id=drill_session.id,
                position=1,
                user_id=_USER_ID,
                game_id=herring_game_id,
                ply=4,
                source=DrillSource.RED_HERRING,
                solved_at=_NOW,
                correct_guess=True,
                correct_move=True,
                move_quality=int(DrillMoveQuality.GOOD),
            ),
            DrillSolve(
                session_id=drill_session.id,
                position=2,
                user_id=_USER_ID,
                game_id=None,
                ply=0,
                source=DrillSource.LEGACY_SHARP_FILLER,
                solved_at=_NOW,
                correct_guess=True,
                correct_move=True,
                move_quality=int(DrillMoveQuality.GOOD),
            ),
        ]
    )
    await db_session.flush()

    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert [(r.source, r.item_status, r.due_date) for r in resumed.solved_results] == [
        ("sr_item", "active", due),
        ("red_herring", None, None),
        ("sharp_filler", None, None),
    ]


@pytest.mark.asyncio
async def test_resume_solved_results_degrades_null_for_orphaned_drill_item(
    db_session: AsyncSession,
) -> None:
    """An sr_item solve whose backing
    drill_items row no longer exists (the game-deletion path, which
    orphans drill_solves.game_id to NULL via ON DELETE SET NULL) degrades
    to NULL item_status/due_date rather than an error — the LEFT JOIN
    simply finds no match when game_id is NULL."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = DrillSession(
        user_id=_USER_ID,
        session_date=_TODAY,
        status="open",
        puzzle_count=1,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=0,
            user_id=_USER_ID,
            game_id=None,  # Orphaned: the source game was deleted.
            ply=2,
            source=DrillSource.SR_ITEM,
            solved_at=_NOW,
            correct_guess=True,
            correct_move=True,
            move_quality=int(DrillMoveQuality.GOOD),
        )
    )
    await db_session.flush()

    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert len(resumed.solved_results) == 1
    result = resumed.solved_results[0]
    assert result.source == "sr_item"
    assert result.item_status is None
    assert result.due_date is None


@pytest.mark.asyncio
async def test_completed_session_in_window_blocks_recompose(db_session: AsyncSession) -> None:
    """Finishing a session must not unlock a fresh one within
    the same window. A `status='completed'` row is invisible to the
    open-session resume path, so without the `completed_session_in_window`
    guard the very next compose call would build a brand-new session on the same
    day (unlimited sessions per day, pool drained)."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "completed-window-1")

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.session_id is not None
    assert first.puzzle_count == 1

    # Solve the only puzzle and complete the session — the exact state
    # `_mark_session_complete_if_done` leaves behind after the last solve.
    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == first.session_id)
        .values(solved_at=_NOW, correct_move=True)
    )
    await db_session.execute(
        update(DrillSession)
        .where(DrillSession.id == first.session_id)
        .values(status="completed", completed_at=_NOW)
    )
    await db_session.flush()

    # Fresh material IS available — without the guard this composes a
    # brand-new session from it instead of returning the completed one.
    await _seed_flaw_game(db_session, _USER_ID, "completed-window-2")

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert second.session_id == first.session_id
    assert second.puzzles == []
    assert second.solved_count == 1
    assert second.puzzle_count == 1

    session_ids = (
        (await db_session.execute(select(DrillSession.id).where(DrillSession.user_id == _USER_ID)))
        .scalars()
        .all()
    )
    assert session_ids == [first.session_id]


@pytest.mark.asyncio
async def test_completed_session_past_window_recomposes(db_session: AsyncSession) -> None:
    """The completed-session guard only holds inside the session window: once
    `expires_on` arrives, compose builds the next session normally."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "completed-expired-1")

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.session_id is not None

    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == first.session_id)
        .values(solved_at=_NOW, correct_move=True)
    )
    await db_session.execute(
        update(DrillSession)
        .where(DrillSession.id == first.session_id)
        .values(status="completed", completed_at=_NOW, expires_on=datetime.date(2020, 1, 1))
    )
    await db_session.flush()

    await _seed_flaw_game(db_session, _USER_ID, "completed-expired-2")

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert second.session_id is not None
    assert second.session_id != first.session_id
    assert second.puzzle_count >= 1


@pytest.mark.asyncio
async def test_integrity_error_race_resumes_winner_session(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A race where the one-open-session fast-path check misses a concurrent
    winner's already-open session is caught via uq_drill_sessions_user_open
    at insert time and resumed rather than raised.

    Deterministic (no real concurrency needed): a winner's open session is
    seeded directly, `open_session_for_user`'s FIRST call is monkeypatched to
    return None (simulating the exact race window this guard exists for) so
    composition proceeds into a fresh `DrillSession` insert on the SAME
    connection — which then genuinely collides with the winner's row on the
    partial unique index, proving the `except IntegrityError` branch (not
    just the pre-check) is what resumes the winner.
    """
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "race-1")

    winner_session = DrillSession(
        user_id=_USER_ID,
        session_date=_TODAY,
        status="open",
        puzzle_count=1,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    db_session.add(winner_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=winner_session.id,
            position=0,
            user_id=_USER_ID,
            game_id=game_id,
            ply=2,
            source=DrillSource.SR_ITEM,
            solved_at=None,
        )
    )
    await db_session.flush()

    real_open_session_for_user = train_repository.open_session_for_user
    call_count = {"n": 0}

    async def _flaky_check(session: AsyncSession, *, user_id: int) -> DrillSession | None:
        call_count["n"] += 1
        if call_count["n"] == 1:
            return None  # simulate the race window: miss the winner's session
        return await real_open_session_for_user(session, user_id=user_id)

    monkeypatch.setattr(train_repository, "open_session_for_user", _flaky_check)

    result = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert result.session_id == winner_session.id
    assert call_count["n"] == 2  # the pre-check miss, then the except-branch re-fetch

    open_rows = (
        (
            await db_session.execute(
                select(DrillSession).where(
                    DrillSession.user_id == _USER_ID, DrillSession.status == "open"
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(open_rows) == 1  # the failed composition never left a second open row


@pytest.mark.asyncio
async def test_expired_session_is_marked_and_recomposed(db_session: AsyncSession) -> None:
    await ensure_test_user(db_session, _USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "expire-recompose-1")

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.session_id is not None

    await db_session.execute(
        update(DrillSession)
        .where(DrillSession.id == first.session_id)
        .values(expires_on=datetime.date(2020, 1, 1))
    )
    await db_session.flush()

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    old_row = (
        await db_session.execute(select(DrillSession).where(DrillSession.id == first.session_id))
    ).scalar_one()
    assert old_row.status == "expired"
    assert second.session_id is not None
    assert second.session_id != first.session_id


@pytest.mark.asyncio
async def test_expired_session_keeps_recorded_solves(db_session: AsyncSession) -> None:
    await ensure_test_user(db_session, _USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "expire-keep-solve-1")

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.session_id is not None

    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == first.session_id, DrillSolve.position == 0)
        .values(solved_at=_NOW, correct_move=True, played_move="e2e4")
    )
    await db_session.execute(
        update(DrillSession)
        .where(DrillSession.id == first.session_id)
        .values(expires_on=datetime.date(2020, 1, 1))
    )
    await db_session.flush()

    await train_repository.expire_stale_sessions(db_session, user_id=_USER_ID, today=_TODAY)
    await db_session.flush()

    solve_row = (
        await db_session.execute(
            select(DrillSolve).where(
                DrillSolve.session_id == first.session_id, DrillSolve.position == 0
            )
        )
    ).scalar_one()
    assert solve_row.solved_at is not None
    assert solve_row.correct_move is True
    assert solve_row.played_move == "e2e4"


@pytest.mark.asyncio
async def test_unsolved_items_stay_due_after_expiry(db_session: AsyncSession) -> None:
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "expire-due-1", ply=2)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.session_id is not None

    item_before = (
        await db_session.execute(
            select(DrillItem).where(
                DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id, DrillItem.ply == 2
            )
        )
    ).scalar_one()
    due_before = item_before.due_date

    await db_session.execute(
        update(DrillSession)
        .where(DrillSession.id == first.session_id)
        .values(expires_on=datetime.date(2020, 1, 1))
    )
    await db_session.flush()
    await train_repository.expire_stale_sessions(db_session, user_id=_USER_ID, today=_TODAY)
    await db_session.flush()

    item_after = (
        await db_session.execute(
            select(DrillItem).where(
                DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id, DrillItem.ply == 2
            )
        )
    ).scalar_one()
    assert item_after.due_date == due_before


@pytest.mark.asyncio
async def test_evicted_item_is_skipped_on_resume(db_session: AsyncSession) -> None:
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "evict-1", ply=2)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.puzzle_count == 1

    # Simulate a reclassification that removes the backing flaw row mid-window.
    await db_session.execute(
        delete(GameFlaw).where(
            GameFlaw.user_id == _USER_ID, GameFlaw.game_id == game_id, GameFlaw.ply == 2
        )
    )
    await db_session.flush()

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert second.session_id == first.session_id
    assert second.puzzles == []  # skipped, never served broken
    assert second.puzzle_count == first.puzzle_count  # frozen count unchanged

    item_row = (
        await db_session.execute(
            select(DrillItem).where(
                DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id, DrillItem.ply == 2
            )
        )
    ).scalar_one_or_none()
    assert item_row is not None  # skipped, not deleted


@pytest.mark.asyncio
async def test_emptied_blob_item_not_reserved_when_due(db_session: AsyncSession) -> None:
    """An already-tracked drill_items row whose backing
    flaw's missed_pv_lines was reset to the empty-array sentinel is
    skipped by due_stmt's fresh scan on the next session compose (isolates
    due_stmt specifically — pool_entry_stmt's padding scan already skips
    tracked items via existing_pairs regardless of this fix)."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "emptied-blob-1", ply=2)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.puzzle_count == 1

    # Force the session to expire so the NEXT compose runs a fresh due_stmt
    # scan rather than resuming (resume/load_session_puzzles is a distinct
    # code path already covered by test_evicted_item_is_skipped_on_resume).
    await db_session.execute(
        update(DrillSession)
        .where(DrillSession.id == first.session_id)
        .values(expires_on=datetime.date(2020, 1, 1))
    )
    await db_session.flush()

    # Simulate a re-blob that came back un-fillable: the empty-array sentinel.
    await db_session.execute(
        update(GameFlaw)
        .where(GameFlaw.user_id == _USER_ID, GameFlaw.game_id == game_id, GameFlaw.ply == 2)
        .values(missed_pv_lines=[])
    )
    await db_session.flush()

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert second.puzzle_count == 0

    item_row = (
        await db_session.execute(
            select(DrillItem).where(
                DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id, DrillItem.ply == 2
            )
        )
    ).scalar_one()
    assert item_row.status == DrillStatus.ACTIVE  # skipped, never deleted or parked


# ---------------------------------------------------------------------------
# The dead-band re-serve sites.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_banded_item_not_reserved_when_due(db_session: AsyncSession) -> None:
    """An already-tracked drill_items row whose backing flaw's missed_pv_lines
    is rewritten INTO the dead band ([INACCURACY_DROP, BLUNDER_DROP)) is
    skipped by due_stmt's fresh scan on the next session compose, with the
    row provably untouched -- it still EXISTS, its status is still ACTIVE,
    and its due_date is unchanged from the value captured before the
    rewrite. This isolates due_stmt's own re-serve clause specifically:
    pool_entry_stmt's entry gate already skips ALREADY-TRACKED items via
    existing_pairs regardless of the band, so only due_stmt's clause can be
    responsible for the second session composing empty. Modeled on
    test_emptied_blob_item_not_reserved_when_due (the empty-blob
    analog)."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "banded-reserve-1", ply=2)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.puzzle_count == 1

    item_row_before = (
        await db_session.execute(
            select(DrillItem).where(
                DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id, DrillItem.ply == 2
            )
        )
    ).scalar_one()
    due_date_before = item_row_before.due_date

    # Force the session to expire so the NEXT compose runs a fresh due_stmt
    # scan rather than resuming (resume/load_session_puzzles is a distinct
    # code path, covered separately below).
    await db_session.execute(
        update(DrillSession)
        .where(DrillSession.id == first.session_id)
        .values(expires_on=datetime.date(2020, 1, 1))
    )
    await db_session.flush()

    # Simulate a reclassification that moves the backing blob into the band.
    await db_session.execute(
        update(GameFlaw)
        .where(GameFlaw.user_id == _USER_ID, GameFlaw.game_id == game_id, GameFlaw.ply == 2)
        .values(missed_pv_lines=_BANDED_PV_LINES)
    )
    await db_session.flush()

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert second.puzzle_count == 0

    item_row_after = (
        await db_session.execute(
            select(DrillItem).where(
                DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id, DrillItem.ply == 2
            )
        )
    ).scalar_one()
    assert item_row_after.status == DrillStatus.ACTIVE  # skipped, never deleted or parked
    assert item_row_after.due_date == due_date_before  # untouched


# ---------------------------------------------------------------------------
# The second-best-still-winning re-serve sites.
# Mirrors the dead-band tests immediately above: the entry gate
# (pool_entry_stmt) and the re-serve site (due_stmt; get_waiting_puzzle_count's
# due_count_stmt) must all apply the SAME second_best_not_winning_admissible
# standard, read live from the flaw row and never snapshotted onto drill_items.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_still_winning_item_not_reserved_when_due(db_session: AsyncSession) -> None:
    """An already-tracked drill_items row whose backing flaw's
    missed_pv_lines is rewritten so the runner-up still leaves the mover
    clearly winning is skipped by due_stmt's fresh scan on the next session
    compose, with the row provably untouched -- it still EXISTS, its status
    is still ACTIVE, and its due_date is unchanged from the value captured
    before the rewrite. Modeled on test_banded_item_not_reserved_when_due."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "still-winning-reserve-1", ply=2)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.puzzle_count == 1

    item_row_before = (
        await db_session.execute(
            select(DrillItem).where(
                DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id, DrillItem.ply == 2
            )
        )
    ).scalar_one()
    due_date_before = item_row_before.due_date

    # Force the session to expire so the NEXT compose runs a fresh due_stmt
    # scan rather than resuming.
    await db_session.execute(
        update(DrillSession)
        .where(DrillSession.id == first.session_id)
        .values(expires_on=datetime.date(2020, 1, 1))
    )
    await db_session.flush()

    # Simulate a reclassification that moves the backing blob's runner-up
    # into "still winning" territory.
    await db_session.execute(
        update(GameFlaw)
        .where(GameFlaw.user_id == _USER_ID, GameFlaw.game_id == game_id, GameFlaw.ply == 2)
        .values(missed_pv_lines=_STILL_WINNING_PV_LINES)
    )
    await db_session.flush()

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert second.puzzle_count == 0

    item_row_after = (
        await db_session.execute(
            select(DrillItem).where(
                DrillItem.user_id == _USER_ID, DrillItem.game_id == game_id, DrillItem.ply == 2
            )
        )
    ).scalar_one()
    assert item_row_after.status == DrillStatus.ACTIVE  # skipped, never deleted or parked
    assert item_row_after.due_date == due_date_before  # untouched


@pytest.mark.asyncio
async def test_open_session_serves_item_after_backing_blob_moves_into_band(
    db_session: AsyncSession,
) -> None:
    """A banded item already materialized into an OPEN session is
    still served out -- no mid-session eviction. The boundary the user drew:
    banded items already inside a set-up session are fine, the goal is only
    to keep them out of newly generated ones."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "band-open-session-1", ply=2)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.puzzle_count == 1

    # Rewrite the backing blob into the band WITHOUT expiring the session.
    await db_session.execute(
        update(GameFlaw)
        .where(GameFlaw.user_id == _USER_ID, GameFlaw.game_id == game_id, GameFlaw.ply == 2)
        .values(missed_pv_lines=_BANDED_PV_LINES)
    )
    await db_session.flush()

    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert resumed.session_id == first.session_id
    assert resumed.puzzle_count == first.puzzle_count  # unchanged, no eviction
    assert len(resumed.puzzles) == 1
    assert resumed.puzzles[0].game_id == game_id
    assert resumed.puzzles[0].ply == 2


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_frozen_order_is_stable_across_resumes(db_session: AsyncSession) -> None:
    # 4 SR + 2 herring is a 1-puzzle shortfall against the
    # default puzzles_per_session=6 (sr_slots=5, herring_slots=1) that used
    # to route through the retired "SR short -> extra herrings" arm — a
    # foreign blunder fills it instead so the total stays 6, which is all this
    # test's own order-stability assertion cares about.
    await _seed_foreign_blunders(db_session, 8)
    for i in range(4):
        await _seed_flaw_game(db_session, _USER_ID, f"frozen-sr-{i}")
    for i in range(2):
        await _seed_herring_pool_row(db_session, _USER_ID, f"frozen-herring-{i}")

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    order_first = [(p.position, p.game_id, p.ply) for p in first.puzzles]
    assert len(order_first) == 6

    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    order_second = [(p.position, p.game_id, p.ply) for p in second.puzzles]

    assert order_first == order_second


# ---------------------------------------------------------------------------
# game_id nullability — orphaned SR vs orphaned herring
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resume_serves_herring_with_deleted_source_game(db_session: AsyncSession) -> None:
    """A herring whose source game has been deleted is still
    served on resume, FEN/arriving move read off its `herring_pool` row
    — `game_id` is nulled via the real `ON DELETE SET NULL` FK policy,
    never dropped, never crashing.
    """
    await ensure_test_user(db_session, _USER_ID)
    deliberately_wrong_fen = "8/8/8/8/8/8/8/K6k w - - 0 1"
    game_id, pool_id = await _seed_herring_pool_row(
        db_session,
        _USER_ID,
        "orphan-herring",
        ply=8,
        fen=deliberately_wrong_fen,
        arriving_move_uci="a1a2",
    )
    drill_session = DrillSession(
        user_id=_USER_ID,
        session_date=_TODAY,
        status="open",
        puzzle_count=1,
        expires_on=_TODAY + datetime.timedelta(days=7),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=0,
            user_id=_USER_ID,
            game_id=game_id,
            ply=8,
            source=DrillSource.RED_HERRING,
            herring_pool_id=pool_id,
            solved_at=None,
        )
    )
    await db_session.flush()

    # Delete the source game and let the real ON DELETE SET NULL FK policy
    # act — never null the column by hand, which would prove nothing about
    # the actual migration.
    await db_session.execute(delete(Game).where(Game.id == game_id))
    await db_session.flush()

    puzzles = await train_repository.load_session_puzzles(
        db_session, user_id=_USER_ID, session_id=drill_session.id
    )

    assert len(puzzles) == 1
    puzzle = puzzles[0]
    assert puzzle.game_id is None  # nulled by ON DELETE SET NULL, row survives
    assert puzzle.fen == deliberately_wrong_fen  # off the pool row, not a PGN
    assert puzzle.last_move_uci == "a1a2"
    assert puzzle.herring_pool_id == pool_id


@pytest.mark.asyncio
async def test_completion_ignores_orphaned_sr_row_but_counts_orphaned_herring(
    db_session: AsyncSession,
) -> None:
    """Two sides of the same `or_` clause in `_mark_session_complete_if_done`:

    - An orphaned SR row (source game deleted) is EXCLUDED from `remaining` —
      it can never be attempted again, so it must not block completion
      (the same outcome as the former CASCADE-deletion, preserved via lazy
      exclusion instead of a deleted row; this is the stuck-session
      fix, extended to also cover "game row gone").
    - An orphaned herring row (source game ALSO deleted) is NOT excluded —
      it is still perfectly servable off its `herring_pool` row and
      must keep pinning the session open until solved.

    A session with only these two rows must therefore stay open — handling
    only one side (the documented failure mode) would make it wrongly
    complete or wrongly stuck forever.
    """
    await ensure_test_user(db_session, _USER_ID)
    sr_game_id = await _seed_flaw_game(db_session, _USER_ID, "orphan-sr", ply=2)
    herring_game_id, pool_id = await _seed_herring_pool_row(
        db_session, _USER_ID, "orphan-herring-completion", ply=8
    )

    drill_session = DrillSession(
        user_id=_USER_ID,
        session_date=_TODAY,
        status="open",
        puzzle_count=2,
        expires_on=_TODAY + datetime.timedelta(days=7),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=0,
            user_id=_USER_ID,
            game_id=sr_game_id,
            ply=2,
            source=DrillSource.SR_ITEM,
            solved_at=None,
        )
    )
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=1,
            user_id=_USER_ID,
            game_id=herring_game_id,
            ply=8,
            source=DrillSource.RED_HERRING,
            herring_pool_id=pool_id,
            solved_at=None,
        )
    )
    await db_session.flush()

    # Delete BOTH source games via the real FK policy — never null by hand.
    await db_session.execute(delete(Game).where(Game.id.in_([sr_game_id, herring_game_id])))
    await db_session.flush()

    session_complete = await train_repository._mark_session_complete_if_done(
        db_session, session_id=drill_session.id, now_utc=_NOW
    )

    # The orphaned herring alone keeps `remaining` at 1 — the session must
    # NOT complete, even though the orphaned SR row is excluded.
    assert session_complete is False
    status = (
        await db_session.execute(
            select(DrillSession.status).where(DrillSession.id == drill_session.id)
        )
    ).scalar_one()
    assert status == "open"

    # Directly prove the SR-vs-herring asymmetry the docstring promises: mark
    # the still-servable herring solved and confirm the SR orphan alone no
    # longer blocks completion.
    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == drill_session.id, DrillSolve.position == 1)
        .values(solved_at=_NOW, correct_move=True)
    )
    await db_session.flush()

    session_complete_after = await train_repository._mark_session_complete_if_done(
        db_session, session_id=drill_session.id, now_utc=_NOW
    )
    assert session_complete_after is True


@pytest.mark.asyncio
async def test_completion_ignores_herring_with_missing_pool_row(
    db_session: AsyncSession,
) -> None:
    """A herring whose `herring_pool` row is gone must not pin the
    session open forever.

    The mirror image of the test above, and the distinction is the whole point:
    an orphaned *game* leaves the herring servable off its pool row (keeps
    counting), while an orphaned *pool row* leaves it unservable — and
    `load_session_puzzles` already drops it. Counting an undroppable-yet-
    unservable row made `remaining` unreachable, so the session stuck on
    "resume" until `expires_on` passed. Observed in prod 2026-07-28 across 14
    sessions; reachable any time a `herring_pool` row is pruned because
    `drill_solves.herring_pool_id` is `ON DELETE SET NULL`.
    """
    await ensure_test_user(db_session, _USER_ID)
    sr_game_id = await _seed_flaw_game(db_session, _USER_ID, "poolless-sr", ply=2)
    herring_game_id, pool_id = await _seed_herring_pool_row(
        db_session, _USER_ID, "poolless-herring", ply=8
    )

    drill_session = DrillSession(
        user_id=_USER_ID,
        session_date=_TODAY,
        status="open",
        puzzle_count=2,
        expires_on=_TODAY + datetime.timedelta(days=7),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=0,
            user_id=_USER_ID,
            game_id=sr_game_id,
            ply=2,
            source=DrillSource.SR_ITEM,
            solved_at=None,
        )
    )
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=1,
            user_id=_USER_ID,
            game_id=herring_game_id,
            ply=8,
            source=DrillSource.RED_HERRING,
            herring_pool_id=pool_id,
            solved_at=None,
        )
    )
    await db_session.flush()

    # Delete the POOL row (not the game) and let the real ON DELETE SET NULL FK
    # policy null the pointer — never null the column by hand, which would
    # prove nothing about the actual constraint. The source game stays alive,
    # isolating "pool row gone" from the orphaned-game case above.
    await db_session.execute(delete(HerringPool).where(HerringPool.id == pool_id))
    await db_session.flush()

    orphaned_pool_id = (
        await db_session.execute(
            select(DrillSolve.herring_pool_id).where(
                DrillSolve.session_id == drill_session.id, DrillSolve.position == 1
            )
        )
    ).scalar_one()
    assert orphaned_pool_id is None  # SET NULL fired; the drill_solves row survives

    # Half one: the herring is unservable and already dropped at serve time.
    puzzles = await train_repository.load_session_puzzles(
        db_session, user_id=_USER_ID, session_id=drill_session.id
    )
    assert [p.position for p in puzzles] == [0]

    # Half two (the fix): recording every SERVABLE puzzle completes the session.
    await db_session.execute(
        update(DrillSolve)
        .where(DrillSolve.session_id == drill_session.id, DrillSolve.position == 0)
        .values(solved_at=_NOW, correct_move=True)
    )
    await db_session.flush()

    session_complete = await train_repository._mark_session_complete_if_done(
        db_session, session_id=drill_session.id, now_utc=_NOW
    )

    assert session_complete is True
    status = (
        await db_session.execute(
            select(DrillSession.status).where(DrillSession.id == drill_session.id)
        )
    ).scalar_one()
    assert status == "completed"


# ---------------------------------------------------------------------------
# get_waiting_puzzle_count
# ---------------------------------------------------------------------------


async def _seed_bare_game(db_session: AsyncSession, user_id: int, label: str) -> int:
    """Seed a Game row with no flaw/best-move rows attached — never counted as
    pool material, so it's safe to back drill_solves fixtures with it."""
    game = Game(
        user_id=user_id,
        platform="lichess",
        platform_game_id=f"{label}-{uuid.uuid4().hex[:8]}",
        platform_url="https://lichess.org/test",
        pgn=_PGN,
        result="1-0",
        user_color="white",
        time_control_str="600+0",
        time_control_bucket="blitz",
        time_control_seconds=600,
        base_time_seconds=600,
        increment_seconds=0.0,
        rated=True,
        is_computer_game=False,
        ply_count=20,
        full_evals_completed_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
    )
    db_session.add(game)
    await db_session.flush()
    game_id: int = game.id
    return game_id


async def _seed_open_session_with_solves(
    db_session: AsyncSession,
    user_id: int,
    label: str,
    *,
    puzzle_count: int,
    solved_count: int,
    expires_on: datetime.date,
    requested_count: int | None = None,
) -> DrillSession:
    """Seed one open drill_sessions row + puzzle_count unsolved/solved drill_solves rows.

    Backed by a bare game (no flaw row) so this fixture never contributes
    extra `pool_entry_stmt` material of its own.

    `requested_count` defaults to None — the "seeded directly, never went
    through composition" shape that `_is_untouched_and_resized` deliberately
    treats as not-resized, so every pre-existing caller keeps its old behaviour.
    Pass it explicitly to exercise the resize path.
    """
    game_id = await _seed_bare_game(db_session, user_id, label)
    drill_session = DrillSession(
        user_id=user_id,
        session_date=_TODAY,
        status="open",
        puzzle_count=puzzle_count,
        requested_count=requested_count,
        expires_on=expires_on,
    )
    db_session.add(drill_session)
    await db_session.flush()
    for i in range(puzzle_count):
        db_session.add(
            DrillSolve(
                session_id=drill_session.id,
                position=i,
                user_id=user_id,
                game_id=game_id,
                ply=i,
                source=DrillSource.SR_ITEM,
                solved_at=_NOW if i < solved_count else None,
            )
        )
    await db_session.flush()
    return drill_session


@pytest.mark.asyncio
async def test_waiting_count_no_session_is_full_session_size(db_session: AsyncSession) -> None:
    """No session, no own material -> the full session size (Phase 269 D-03).

    Composition fills any own-material shortfall with foreign blunders, so a Start would
    compose a full session; the badge counts that, not the own-material estimate.
    """
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=settings_row, today=_TODAY
    )
    assert count == settings_row.puzzles_per_session


@pytest.mark.asyncio
async def test_waiting_count_open_unexpired_session_subtracts_solved(
    db_session: AsyncSession,
) -> None:
    """Open unexpired session, puzzle_count=12, 5 solved -> 7."""
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    await _seed_open_session_with_solves(
        db_session,
        _USER_ID,
        "waiting-open",
        puzzle_count=12,
        solved_count=5,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=settings_row, today=_TODAY
    )
    assert count == 7


@pytest.mark.asyncio
async def test_waiting_count_untouched_session_reflects_resized_setting(
    db_session: AsyncSession,
) -> None:
    """An UNTOUCHED open session whose size drifted must NOT report its frozen count.

    Bug: changing `puzzles_per_session` while a composed-but-unstarted session
    existed left the nav badge advertising the OLD size until the user pressed
    Start (which recomposes via `_discard_if_untouched_and_resized`). The badge
    must predict that discard instead of reporting a count no session will serve.

    Falling through to branch 3 yields the new session size (Phase 269 D-03).
    """
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    await _seed_open_session_with_solves(
        db_session,
        _USER_ID,
        "waiting-untouched-resized",
        puzzle_count=12,
        solved_count=0,
        requested_count=12,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    resized = dataclasses.replace(settings_row, puzzles_per_session=5)

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=resized, today=_TODAY
    )
    assert count != 12, "badge still reporting the stale pre-resize session size"
    assert count == 5


@pytest.mark.asyncio
async def test_waiting_count_active_session_ignores_resized_setting(
    db_session: AsyncSession,
) -> None:
    """An ACTIVE session (>=1 solve) keeps counting down from its OWN frozen size.

    The user's explicit requirement: changing puzzles-per-session mid-session
    must not resize the session in flight. `puzzle_count` stays load-bearing as
    the progress denominator, so 12 puzzles with 5 solved reports 7
    even though the setting now says 5.
    """
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    await _seed_open_session_with_solves(
        db_session,
        _USER_ID,
        "waiting-active-resized",
        puzzle_count=12,
        solved_count=5,
        requested_count=12,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    resized = dataclasses.replace(settings_row, puzzles_per_session=5)

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=resized, today=_TODAY
    )
    assert count == 7


@pytest.mark.asyncio
async def test_waiting_count_untouched_session_unchanged_size_still_reports_frozen(
    db_session: AsyncSession,
) -> None:
    """Untouched but NOT resized -> still branch 1, not the branch-3 estimate.

    Guards the other side of the predicate: an unstarted session whose size
    still matches the setting is resumed as-is by composition, so the badge must
    keep reporting its real remaining count rather than re-estimating material.
    """
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    await _seed_open_session_with_solves(
        db_session,
        _USER_ID,
        "waiting-untouched-same-size",
        puzzle_count=9,
        solved_count=0,
        requested_count=9,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    same_size = dataclasses.replace(settings_row, puzzles_per_session=9)

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=same_size, today=_TODAY
    )
    assert count == 9


@pytest.mark.asyncio
async def test_waiting_count_expired_open_session_ignored_and_not_flipped(
    db_session: AsyncSession,
) -> None:
    """An open session whose expires_on is on/before today is ignored -> the
    full session size is reported, and the row's status stays 'open'."""
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    drill_session = await _seed_open_session_with_solves(
        db_session,
        _USER_ID,
        "waiting-expired",
        puzzle_count=3,
        solved_count=0,
        expires_on=_TODAY,  # today >= expires_on -> expired
    )

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=settings_row, today=_TODAY
    )
    # The full session size, never derived from the expired session's 3.
    assert count == settings_row.puzzles_per_session

    row = (
        await db_session.execute(select(DrillSession).where(DrillSession.id == drill_session.id))
    ).scalar_one()
    assert row.status == "open"  # the read never flips it


@pytest.mark.asyncio
async def test_waiting_count_completed_session_in_window_returns_zero(
    db_session: AsyncSession,
) -> None:
    """A completed session still inside its session window -> 0."""
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    db_session.add(
        DrillSession(
            user_id=_USER_ID,
            session_date=_TODAY,
            status="completed",
            puzzle_count=1,
            expires_on=_TODAY + datetime.timedelta(days=1),
            completed_at=_NOW,
        )
    )
    await db_session.flush()

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=settings_row, today=_TODAY
    )
    assert count == 0


@pytest.mark.asyncio
async def test_waiting_count_no_session_caps_at_puzzles_per_session(
    db_session: AsyncSession,
) -> None:
    """No session in window with 20 eligible due items and puzzles_per_session=12 -> 12 (the session size)."""
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    for i in range(20):
        game_id = await _seed_flaw_game(db_session, _USER_ID, f"waiting-cap-{i}")
        db_session.add(
            DrillItem(
                user_id=_USER_ID,
                game_id=game_id,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_TODAY,
                fail_count=0,
                ever_correct=False,
            )
        )
    await db_session.flush()

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=settings_row, today=_TODAY
    )
    assert count == 12


@pytest.mark.asyncio
async def test_waiting_count_never_writes_a_session_or_solve_row(
    db_session: AsyncSession,
) -> None:
    """Row-count invariant: drill_sessions/drill_solves counts are unchanged
    across the call, in the no-session case."""
    await ensure_test_user(db_session, _USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "waiting-invariant")

    sessions_before = (
        await db_session.execute(select(func.count()).select_from(DrillSession))
    ).scalar_one()
    solves_before = (
        await db_session.execute(select(func.count()).select_from(DrillSolve))
    ).scalar_one()

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=settings_row, today=_TODAY
    )
    assert count == settings_row.puzzles_per_session

    sessions_after = (
        await db_session.execute(select(func.count()).select_from(DrillSession))
    ).scalar_one()
    solves_after = (
        await db_session.execute(select(func.count()).select_from(DrillSolve))
    ).scalar_one()
    assert sessions_after == sessions_before
    assert solves_after == solves_before


@pytest.mark.asyncio
async def test_waiting_count_scoped_to_caller_user(db_session: AsyncSession) -> None:
    """Another user's open session and due items never change the caller's count."""
    await ensure_test_user(db_session, _USER_ID)
    await ensure_test_user(db_session, _OTHER_USER_ID)
    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)

    await _seed_open_session_with_solves(
        db_session,
        _OTHER_USER_ID,
        "waiting-scope-other-open",
        puzzle_count=5,
        solved_count=0,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    for i in range(3):
        game_id = await _seed_flaw_game(db_session, _OTHER_USER_ID, f"waiting-scope-other-{i}")
        db_session.add(
            DrillItem(
                user_id=_OTHER_USER_ID,
                game_id=game_id,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_TODAY,
                fail_count=0,
                ever_correct=False,
            )
        )
    await db_session.flush()

    count = await train_repository.get_waiting_puzzle_count(
        db_session, user_id=_USER_ID, settings_row=settings_row, today=_TODAY
    )
    # The caller's own no-session count, untouched by the other user's 5-puzzle open session.
    assert count == settings_row.puzzles_per_session


# ---------------------------------------------------------------------------
# get_progress (per-day tick + shield)
# ---------------------------------------------------------------------------

# 2026-01-15 is a Thursday. 2026-01-14 (Wednesday) is "yesterday" — a single
# day whose window has closed by _PROGRESS_NOW, so a session seeded there
# walks as exactly ONE judged day under the dense default mask (every day
# scheduled). 2026-01-05 (Monday) is used by the multi-week settle-before-
# mutate scenario below, which pins the schedule to a sparse Monday-only
# mask so consecutive weekly sessions land on scheduled days with no
# intervening misses.
_PROGRESS_NOW = datetime.datetime(2026, 1, 15, 12, 0, tzinfo=datetime.timezone.utc)
_PROGRESS_YESTERDAY = datetime.date(2026, 1, 14)


async def _seed_completed_session(
    db_session: AsyncSession, user_id: int, session_date: datetime.date
) -> None:
    """Seed a bare `status='completed'` `drill_sessions` row on a given date.

    `get_progress`/`settle_streak_snapshot` only reads `session_date` off
    `status='completed'` rows — no `drill_solves` rows are needed to exercise
    the streak replay.
    """
    db_session.add(
        DrillSession(
            user_id=user_id,
            session_date=session_date,
            status="completed",
            puzzle_count=1,
            expires_on=session_date + datetime.timedelta(days=1),
            completed_at=datetime.datetime.combine(
                session_date, datetime.time(12, 0), tzinfo=datetime.timezone.utc
            ),
        )
    )
    await db_session.flush()


async def _seed_pool_eligible_since(
    db_session: AsyncSession,
    user_id: int,
    since: datetime.date,
    *,
    blunder_check_per_session: int = _PUZZLES_ONLY_BC_SIZE,
) -> None:
    """Directly stamp the eligibility watermark, bypassing
    `_stamp_pool_eligibility`'s material-detection path.

    A row's `pool_eligible_since` staying NULL is a first-class, correct
    state (an all-neutral walk — see `TestStampPoolEligibility`
    for the material-detection path itself) — tests that want to exercise
    `tick_days`' day-walk machinery WITHOUT also constructing real
    `drill_items`/pool-candidate rows use this helper instead.

    Also writes `blunder_check_per_session` (default 0): the callers pin the
    pre-Phase-251 puzzle-only completion rule, which the D-02 both-modes rule
    reduces to when blunder check is off.
    """
    await train_repository.get_or_create_settings(db_session, user_id=user_id)
    await db_session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == user_id)
        .values(
            pool_eligible_since=since,
            blunder_check_per_session=blunder_check_per_session,
        )
    )
    await db_session.flush()


async def _set_blunder_check_size(db_session: AsyncSession, user_id: int, size: int) -> None:
    """Set `blunder_check_per_session` (creating the settings row first).

    Blunder check at the default 6 counts as trainable material (Phase 251), so the tests that
    mean "a user with nothing to train at all" switch it off explicitly.
    """
    await train_repository.get_or_create_settings(db_session, user_id=user_id)
    await db_session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == user_id)
        .values(blunder_check_per_session=size)
    )
    await db_session.flush()


async def _seed_drill_item_with_status(
    db_session: AsyncSession, user_id: int, label: str, *, status: DrillStatus
) -> None:
    """Seed one drill_items row in a given terminal status (mastered/parked)."""
    game_id = await _seed_flaw_game(db_session, user_id, label)
    db_session.add(
        DrillItem(
            user_id=user_id,
            game_id=game_id,
            ply=2,
            status=int(status),
            streak=0,
            due_date=_TODAY,
            fail_count=0,
            ever_correct=(status == DrillStatus.MASTERED),
        )
    )
    await db_session.flush()


@pytest.mark.asyncio
async def test_mastered_and_parked_counts_exclude_other_users_rows(
    db_session: AsyncSession,
) -> None:
    """mastered_count/parked_count are scoped strictly to user_id."""
    await ensure_test_user(db_session, _USER_ID)
    await ensure_test_user(db_session, _OTHER_USER_ID)

    await _seed_drill_item_with_status(
        db_session, _USER_ID, "progress-mine-mastered", status=DrillStatus.MASTERED
    )
    await _seed_drill_item_with_status(
        db_session, _USER_ID, "progress-mine-parked", status=DrillStatus.PARKED
    )
    # The other user has TWICE as many mastered/parked rows — if the query
    # were unscoped, these counts would leak into _USER_ID's totals.
    await _seed_drill_item_with_status(
        db_session, _OTHER_USER_ID, "progress-other-mastered-1", status=DrillStatus.MASTERED
    )
    await _seed_drill_item_with_status(
        db_session, _OTHER_USER_ID, "progress-other-mastered-2", status=DrillStatus.MASTERED
    )
    await _seed_drill_item_with_status(
        db_session, _OTHER_USER_ID, "progress-other-parked-1", status=DrillStatus.PARKED
    )
    await _seed_drill_item_with_status(
        db_session, _OTHER_USER_ID, "progress-other-parked-2", status=DrillStatus.PARKED
    )

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert progress.mastered_count == 1
    assert progress.parked_count == 1


@pytest.mark.asyncio
async def test_pool_state_no_material_when_nothing_exists(db_session: AsyncSession) -> None:
    """Zero drill_items, zero pool_entry_stmt candidates, zero blob-pending -> no_material."""
    await ensure_test_user(db_session, _USER_ID)

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert progress.pool_state == "no_material"
    # Phase 269 D-03: with no session the waiting count is the full session size.
    assert progress.waiting_count == DEFAULT_PUZZLES_PER_SESSION
    assert progress.next_due_date is None


@pytest.mark.asyncio
async def test_pool_state_exhausted_when_todays_session_is_done(
    db_session: AsyncSession,
) -> None:
    """Mastered-only drill_items and today's session completed, blob-pending 0 -> exhausted.

    Since Phase 269 D-03 the waiting count with no session is the full session size (a Start
    composes foreign blunders), so the only `waiting_count == 0` path left is a done session.
    """
    await ensure_test_user(db_session, _USER_ID)
    await _seed_drill_item_with_status(
        db_session, _USER_ID, "pool-state-mastered", status=DrillStatus.MASTERED
    )
    db_session.add(
        DrillSession(
            user_id=_USER_ID,
            session_date=_TODAY,
            status="completed",
            puzzle_count=1,
            expires_on=_TODAY + datetime.timedelta(days=1),
            completed_at=_NOW,
        )
    )
    await db_session.flush()

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert progress.waiting_count == 0
    assert progress.pool_state == "exhausted"


@pytest.mark.asyncio
async def test_pool_state_available_with_eligible_due_material(db_session: AsyncSession) -> None:
    """Eligible due material -> available."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "pool-state-available")
    db_session.add(
        DrillItem(
            user_id=_USER_ID,
            game_id=game_id,
            ply=2,
            status=DrillStatus.ACTIVE,
            streak=0,
            due_date=_TODAY,
            fail_count=0,
            ever_correct=False,
        )
    )
    await db_session.flush()

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert progress.waiting_count >= 1
    assert progress.pool_state == "available"


@pytest.mark.asyncio
async def test_pool_state_available_when_blob_pending_and_no_drill_items(
    db_session: AsyncSession,
) -> None:
    """Zero drill_items but a non-zero blob-pending count -> available (still
    catching up, not a cold start)."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "pool-state-pending", missed_pv_lines=None)

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert progress.pool_state == "available"


@pytest.mark.asyncio
async def test_next_due_date_is_min_future_due_date_of_active_items(
    db_session: AsyncSession,
) -> None:
    """next_due_date is the minimum due_date among ACTIVE items with due_date > today;
    an ACTIVE item due today or earlier does not set it."""
    await ensure_test_user(db_session, _USER_ID)
    game_today = await _seed_flaw_game(db_session, _USER_ID, "next-due-today")
    game_soon = await _seed_flaw_game(db_session, _USER_ID, "next-due-soon")
    game_later = await _seed_flaw_game(db_session, _USER_ID, "next-due-later")
    db_session.add_all(
        [
            DrillItem(
                user_id=_USER_ID,
                game_id=game_today,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_PROGRESS_NOW.date(),
                fail_count=0,
                ever_correct=False,
            ),
            DrillItem(
                user_id=_USER_ID,
                game_id=game_soon,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_PROGRESS_NOW.date() + datetime.timedelta(days=3),
                fail_count=0,
                ever_correct=False,
            ),
            DrillItem(
                user_id=_USER_ID,
                game_id=game_later,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_PROGRESS_NOW.date() + datetime.timedelta(days=10),
                fail_count=0,
                ever_correct=False,
            ),
        ]
    )
    await db_session.flush()

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert progress.next_due_date == _PROGRESS_NOW.date() + datetime.timedelta(days=3)


@pytest.mark.asyncio
async def test_next_due_date_is_none_with_no_future_active_item(db_session: AsyncSession) -> None:
    """next_due_date is None when the user has no ACTIVE item with a future due date."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_drill_item_with_status(
        db_session, _USER_ID, "next-due-none-mastered", status=DrillStatus.MASTERED
    )

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert progress.next_due_date is None


@pytest.mark.asyncio
async def test_first_settlement_replays_pre_existing_history(db_session: AsyncSession) -> None:
    """A brand-new all-zero snapshot replays the user's pre-existing
    completed-session history on the very first GET /train/progress, once
    the eligibility watermark covers it (the retroactivity mechanism, now
    at per-day granularity)."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_pool_eligible_since(db_session, _USER_ID, _PROGRESS_YESTERDAY)
    await _seed_completed_session(db_session, _USER_ID, _PROGRESS_YESTERDAY)

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert progress.session_streak_count == 1
    assert progress.shield_level == 1

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.streak_settled_through == _PROGRESS_YESTERDAY
    assert row.streak_count == 1


@pytest.mark.asyncio
async def test_progress_read_is_idempotent(db_session: AsyncSession) -> None:
    """Two reads with no new sessions leave streak_count, shield_level and
    streak_settled_through byte-identical on the row."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_pool_eligible_since(db_session, _USER_ID, _PROGRESS_YESTERDAY)
    await _seed_completed_session(db_session, _USER_ID, _PROGRESS_YESTERDAY)

    await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW)
    first_row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    first = (first_row.streak_count, first_row.shield_level, first_row.streak_settled_through)

    await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW)
    second_row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    second = (second_row.streak_count, second_row.shield_level, second_row.streak_settled_through)

    assert first == second


@pytest.mark.asyncio
async def test_settled_day_survives_mask_change(db_session: AsyncSession) -> None:
    """A settled day's judgment is unchanged by a later weekday_mask change
    (via direct row update, not through the eager-tick completion path) — the
    per-day granularity of the frozen-forever
    guarantee established at the week level."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_pool_eligible_since(db_session, _USER_ID, _PROGRESS_YESTERDAY)
    await _seed_completed_session(db_session, _USER_ID, _PROGRESS_YESTERDAY)

    first = await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW)
    assert first.session_streak_count == 1
    assert first.shield_level == 1

    # Change the mask to one that would have judged the ALREADY-SETTLED day
    # differently (a sparse mask that would not even schedule yesterday).
    three_bit_mask = (1 << 0) | (1 << 2) | (1 << 4)
    await db_session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == _USER_ID)
        .values(weekday_mask=three_bit_mask)
    )
    await db_session.flush()

    second = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )

    assert second.session_streak_count == first.session_streak_count
    assert second.shield_level == first.shield_level


# ---------------------------------------------------------------------------
# _stamp_pool_eligibility / eligibility watermark
# ---------------------------------------------------------------------------


class TestStampPoolEligibility:
    """The eligibility watermark is stamped exactly once, from real
    material, and never overwritten."""

    @pytest.mark.asyncio
    async def test_null_watermark_with_material_stamps_today_once_and_is_idempotent(
        self, db_session: AsyncSession
    ) -> None:
        await ensure_test_user(db_session, _USER_ID)
        game_id = await _seed_flaw_game(db_session, _USER_ID, "watermark-material")
        db_session.add(
            DrillItem(
                user_id=_USER_ID,
                game_id=game_id,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_PROGRESS_NOW.date(),
                fail_count=0,
                ever_correct=False,
            )
        )
        await db_session.flush()

        await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW)
        row = (
            await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
        ).scalar_one()
        assert row.pool_eligible_since == _PROGRESS_NOW.date()

        # A second read (a day later, material still present) must not move
        # the watermark — it is stamped ONCE, not re-derived every call.
        await train_repository.get_progress(
            db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW + datetime.timedelta(days=1)
        )
        row_after = (
            await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
        ).scalar_one()
        assert row_after.pool_eligible_since == _PROGRESS_NOW.date()

    @pytest.mark.asyncio
    async def test_null_watermark_with_no_material_stays_null(
        self, db_session: AsyncSession
    ) -> None:
        await ensure_test_user(db_session, _USER_ID)
        # "Nothing to train at all" includes blunder check being off (it is material when on).
        await _set_blunder_check_size(db_session, _USER_ID, _PUZZLES_ONLY_BC_SIZE)

        await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW)

        row = (
            await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
        ).scalar_one()
        assert row.pool_eligible_since is None

    @pytest.mark.asyncio
    async def test_existing_watermark_is_never_overwritten(self, db_session: AsyncSession) -> None:
        await ensure_test_user(db_session, _USER_ID)
        earlier = datetime.date(2025, 12, 1)
        await _seed_pool_eligible_since(db_session, _USER_ID, earlier)
        game_id = await _seed_flaw_game(db_session, _USER_ID, "watermark-existing")
        db_session.add(
            DrillItem(
                user_id=_USER_ID,
                game_id=game_id,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_PROGRESS_NOW.date(),
                fail_count=0,
                ever_correct=False,
            )
        )
        await db_session.flush()

        await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW)

        row = (
            await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
        ).scalar_one()
        assert row.pool_eligible_since == earlier

    @pytest.mark.asyncio
    async def test_null_watermark_produces_no_shield_change_across_elapsed_scheduled_days(
        self, db_session: AsyncSession
    ) -> None:
        """With pool_eligible_since NULL (no material ever observed), the
        tick machine never starts its clock: even after several scheduled
        days have elapsed in wall-clock time, the shield never drains and
        the streak never gets a false start."""
        await ensure_test_user(db_session, _USER_ID)
        # "Nothing to train at all" includes blunder check being off (it is material when on).
        await _set_blunder_check_size(db_session, _USER_ID, _PUZZLES_ONLY_BC_SIZE)

        first = await train_repository.get_progress(
            db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
        )
        later = await train_repository.get_progress(
            db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW + datetime.timedelta(days=5)
        )

        assert first.shield_level == 0
        assert later.shield_level == 0
        assert first.session_streak_count == 0
        assert later.session_streak_count == 0
        row = (
            await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
        ).scalar_one()
        assert row.pool_eligible_since is None

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("real_foreign_draw")
    async def test_foreign_only_session_stamps_pool_eligible_since(
        self, db_session: AsyncSession
    ) -> None:
        """A user with zero drill_items and zero pool candidates, but foreign
        blunders to draw, gets pool_eligible_since stamped to today on the first
        compose_and_materialize_session call — a foreign-only session is
        still a real, completable session the user can accrue streak for. The
        stamp happens AFTER the session row is written (no static-set term any
        more), so this fails when that post-materialize stamp is removed.

        Blunder check is switched off: at its default size it already counts as material and
        would stamp before composition, masking the stamp under test."""
        await _seed_foreign_blunders(db_session, 8)
        await _set_blunder_check_size(db_session, _USER_ID, _PUZZLES_ONLY_BC_SIZE)

        composed = await train_repository.compose_and_materialize_session(
            db_session, user_id=_USER_ID, now_utc=_NOW
        )
        assert composed.session_id is not None
        assert composed.own_puzzle_count == 0

        row = (
            await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
        ).scalar_one()
        assert row.pool_eligible_since == _TODAY

    @pytest.mark.asyncio
    async def test_empty_foreign_pool_composes_nothing_and_stamps_nothing(
        self, db_session: AsyncSession
    ) -> None:
        """No own material, blunder check off and an empty foreign pool (the conftest stub):
        no session row is written and the eligibility floor stays NULL, so a user with nothing
        completable accrues no streak."""
        await ensure_test_user(db_session, _USER_ID)
        await _set_blunder_check_size(db_session, _USER_ID, _PUZZLES_ONLY_BC_SIZE)

        composed = await train_repository.compose_and_materialize_session(
            db_session, user_id=_USER_ID, now_utc=_NOW
        )

        assert composed.session_id is None
        row = (
            await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
        ).scalar_one()
        assert row.pool_eligible_since is None

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("real_foreign_draw")
    async def test_existing_watermark_is_not_overwritten_by_filler_session(
        self, db_session: AsyncSession
    ) -> None:
        """A pre-set watermark survives a foreign-only composition unchanged
        — the post-materialize stamp only ever moves the floor from
        unset to today, never overwrites an existing value."""
        await _seed_foreign_blunders(db_session, 8)
        earlier = datetime.date(2025, 12, 1)
        await _seed_pool_eligible_since(db_session, _USER_ID, earlier)

        composed = await train_repository.compose_and_materialize_session(
            db_session, user_id=_USER_ID, now_utc=_NOW
        )
        assert composed.session_id is not None

        row = (
            await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
        ).scalar_one()
        assert row.pool_eligible_since == earlier


# ---------------------------------------------------------------------------
# upsert_settings settle-before-mutate (per-day tick)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_settings_update_settles_with_old_mask_first(db_session: AsyncSession) -> None:
    """Three fully-elapsed scheduled Mondays, each with exactly one
    completed session, are settled under the OLD Monday-only weekday_mask
    BEFORE a new 3-bit mask is persisted — they must be judged fulfilled
    under the OLD schedule (no intervening days were ever scheduled), not
    re-judged as misses under a NEW schedule that would have required
    activity on days that were never scheduled at the time."""
    await ensure_test_user(db_session, _USER_ID)
    monday_only_mask = 1 << 0
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=monday_only_mask,
        puzzles_per_session=6,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )
    await _seed_pool_eligible_since(db_session, _USER_ID, datetime.date(2025, 12, 22))

    for week_monday in (
        datetime.date(2025, 12, 22),
        datetime.date(2025, 12, 29),
        datetime.date(2026, 1, 5),
    ):
        await _seed_completed_session(db_session, _USER_ID, week_monday)

    three_bit_mask = (1 << 0) | (1 << 2) | (1 << 4)
    updated = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=three_bit_mask,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )

    assert updated.streak_count == 3
    assert updated.shield_level == 3
    assert updated.weekday_mask == three_bit_mask

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.weekday_mask == three_bit_mask
    assert row.streak_count == 3


@pytest.mark.asyncio
async def test_settings_update_timezone_only_change_still_settles(
    db_session: AsyncSession,
) -> None:
    """A timezone-only change still runs settlement (a timezone shift moves
    local day boundaries, which the tick machine's elapsed-day judgment
    depends on)."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_pool_eligible_since(db_session, _USER_ID, _PROGRESS_YESTERDAY)
    await _seed_completed_session(db_session, _USER_ID, _PROGRESS_YESTERDAY)

    updated = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="America/New_York",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )

    assert updated.streak_settled_through == _PROGRESS_YESTERDAY
    assert updated.timezone == "America/New_York"

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.timezone == "America/New_York"
    assert row.streak_settled_through == _PROGRESS_YESTERDAY


@pytest.mark.asyncio
async def test_settings_update_no_elapsed_days_leaves_snapshot_unchanged(
    db_session: AsyncSession,
) -> None:
    """No elapsed unsettled days: upsert_settings leaves streak_count/
    shield_level/streak_settled_through unchanged and still persists the new
    values."""
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    # No completed sessions at all -> nothing to settle.

    updated = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0b0000101,
        puzzles_per_session=8,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )

    assert updated.streak_count == 0
    assert updated.shield_level == 0
    assert updated.streak_settled_through is None
    assert updated.weekday_mask == 0b0000101
    assert updated.puzzles_per_session == 8


@pytest.mark.asyncio
async def test_settings_update_first_touch_creates_defaults_then_persists(
    db_session: AsyncSession,
) -> None:
    """upsert_settings on a user with no train_settings row creates the row
    with the default settings and an all-zero snapshot, then persists
    the requested values, with no settlement error."""
    await ensure_test_user(db_session, _USER_ID)
    # No get_or_create_settings call beforehand — this IS the first touch.

    updated = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="Europe/Zurich",
        weekday_mask=0b0010101,
        puzzles_per_session=6,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )

    assert updated.streak_count == 0
    assert updated.shield_level == 0
    assert updated.streak_settled_through is None
    assert updated.timezone == "Europe/Zurich"
    assert updated.weekday_mask == 0b0010101
    assert updated.puzzles_per_session == 6

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.timezone == "Europe/Zurich"


@pytest.mark.asyncio
async def test_settings_update_after_progress_read_does_not_resettle(
    db_session: AsyncSession,
) -> None:
    """A settlement already performed by a preceding GET /train/progress is
    not repeated: calling get_progress then upsert_settings in sequence
    leaves streak_count at the value the read produced."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_pool_eligible_since(db_session, _USER_ID, _PROGRESS_YESTERDAY)
    await _seed_completed_session(db_session, _USER_ID, _PROGRESS_YESTERDAY)

    progress = await train_repository.get_progress(
        db_session, user_id=_USER_ID, now_utc=_PROGRESS_NOW
    )
    assert progress.session_streak_count == 1

    updated = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )

    assert updated.streak_count == 1


# ---------------------------------------------------------------------------
# Reminder configuration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_or_create_settings_reminder_defaults(db_session: AsyncSession) -> None:
    """A user with no train_settings row gets reminder_enabled False,
    reminder_hour 18 and reminder_last_sent_on None on first touch — the
    same DEFAULT_REMINDER_ENABLED/DEFAULT_REMINDER_HOUR that
    get_or_create_settings applies for weekday_mask/puzzles_per_session —
    and the persisted row carries the same values."""
    await ensure_test_user(db_session, _USER_ID)

    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)

    assert settings_row.reminder_enabled is False
    assert settings_row.reminder_hour == 18
    assert settings_row.reminder_last_sent_on is None

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.reminder_enabled is False
    assert row.reminder_hour == 18
    assert row.reminder_last_sent_on is None


@pytest.mark.asyncio
async def test_get_settings_reminder_defaults_from_raw_insert(db_session: AsyncSession) -> None:
    """A row created by a raw INSERT of just user_id (i.e. relying entirely
    on the server defaults, never the application-layer defaults) still
    reads back reminder_enabled False, reminder_hour 18 and
    reminder_last_sent_on None — proving the migration's server_defaults
    keep every pre-existing row valid, independent of get_or_create_settings."""
    await ensure_test_user(db_session, _USER_ID)
    db_session.add(TrainSettings(user_id=_USER_ID))
    await db_session.flush()

    settings_row = await train_repository.get_settings(db_session, user_id=_USER_ID)

    assert settings_row is not None
    assert settings_row.reminder_enabled is False
    assert settings_row.reminder_hour == 18
    assert settings_row.reminder_last_sent_on is None


@pytest.mark.asyncio
async def test_upsert_settings_persists_reminder_fields(db_session: AsyncSession) -> None:
    """upsert_settings with reminder_enabled=True, reminder_hour=7 persists
    both and returns them on the row."""
    await ensure_test_user(db_session, _USER_ID)

    updated = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=True,
        reminder_hour=7,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )

    assert updated.reminder_enabled is True
    assert updated.reminder_hour == 7

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.reminder_enabled is True
    assert row.reminder_hour == 7


@pytest.mark.asyncio
async def test_upsert_settings_leaves_reminder_last_sent_on_unchanged(
    db_session: AsyncSession,
) -> None:
    """upsert_settings called after a row already carries a
    non-NULL reminder_last_sent_on leaves that value byte-identical — the
    watermark is written ONLY by the reminder job's claim UPDATE,
    never by a settings PUT. This is the assertion that would fail
    if reminder_last_sent_on were later "tidied" into upsert_settings' ON
    CONFLICT DO UPDATE set_ dict, which would let a settings save silently
    clear a user's daily send guard and let the scheduler re-send."""
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    claimed_date = datetime.date(2026, 1, 10)
    await db_session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == _USER_ID)
        .values(reminder_last_sent_on=claimed_date)
    )

    updated = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=True,
        reminder_hour=9,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )

    assert updated.reminder_last_sent_on == claimed_date

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.reminder_last_sent_on == claimed_date


@pytest.mark.asyncio
async def test_get_or_create_settings_onboarding_seen_defaults_null(
    db_session: AsyncSession,
) -> None:
    """A freshly created
    settings row reads back NULL on both onboarding-seen timestamps and stage 0
    on reveal_tour_stage via get_or_create_settings — no backfill, every
    brand-new user starts unseen."""
    await ensure_test_user(db_session, _USER_ID)

    settings_row = await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)

    assert settings_row.intro_seen_at is None
    assert settings_row.reveal_tour_stage == 0
    assert settings_row.sr_explained_at is None

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.intro_seen_at is None
    assert row.reveal_tour_stage == 0
    assert row.sr_explained_at is None


@pytest.mark.asyncio
async def test_get_settings_round_trips_onboarding_seen_timestamps(
    db_session: AsyncSession,
) -> None:
    """get_settings round-trips a manually stamped onboarding-seen value
    exactly, for each of the three onboarding columns independently."""
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    stamped_at = datetime.datetime(2026, 9, 13, 10, 0, tzinfo=datetime.timezone.utc)
    await db_session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == _USER_ID)
        .values(
            intro_seen_at=stamped_at,
            reveal_tour_stage=2,
            sr_explained_at=stamped_at,
        )
    )

    settings_row = await train_repository.get_settings(db_session, user_id=_USER_ID)

    assert settings_row is not None
    assert settings_row.intro_seen_at == stamped_at
    assert settings_row.reveal_tour_stage == 2
    assert settings_row.sr_explained_at == stamped_at


@pytest.mark.asyncio
async def test_upsert_settings_leaves_onboarding_seen_unchanged(db_session: AsyncSession) -> None:
    """upsert_settings (PUT /train/settings)
    must never move any of the three onboarding columns (two timestamps and
    the reveal_tour_stage) — the same
    "leaves it unchanged" contract as reminder_last_sent_on above. This is
    the assertion that would fail if the PUT handler's settings save ever
    caused a completed stepper to silently replay."""
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    stamped_at = datetime.datetime(2026, 9, 13, 10, 0, tzinfo=datetime.timezone.utc)
    await db_session.execute(
        update(TrainSettings)
        .where(TrainSettings.user_id == _USER_ID)
        .values(
            intro_seen_at=stamped_at,
            reveal_tour_stage=2,
            sr_explained_at=stamped_at,
        )
    )

    updated = await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=True,
        reminder_hour=9,
        reminder_intent_at=None,
        now_utc=_PROGRESS_NOW,
    )

    assert updated.intro_seen_at == stamped_at
    assert updated.reveal_tour_stage == 2
    assert updated.sr_explained_at == stamped_at

    row = (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == _USER_ID))
    ).scalar_one()
    assert row.intro_seen_at == stamped_at
    assert row.reveal_tour_stage == 2
    assert row.sr_explained_at == stamped_at


@pytest.mark.asyncio
async def test_stamp_onboarding_step_reveal_tour_forward_only(db_session: AsyncSession) -> None:
    """stamp_onboarding_step with reveal_tour_1..3 advances
    reveal_tour_stage in order, ignores an out-of-order step and a replay, never
    moves the stage backwards, and never writes a timestamp column."""
    await ensure_test_user(db_session, _USER_ID)

    async def stamp(step: OnboardingStep) -> int:
        row = await train_repository.stamp_onboarding_step(
            db_session, user_id=_USER_ID, step=step, now_utc=_PROGRESS_NOW
        )
        assert row.intro_seen_at is None
        assert row.sr_explained_at is None
        return row.reveal_tour_stage

    # Out of order from stage 0: parts 2 and 3 match zero rows.
    assert await stamp("reveal_tour_2") == 0
    assert await stamp("reveal_tour_3") == 0
    # In order.
    assert await stamp("reveal_tour_1") == 1
    assert await stamp("reveal_tour_3") == 1  # still skips a part
    assert await stamp("reveal_tour_2") == 2
    # Replays never move it.
    assert await stamp("reveal_tour_2") == 2
    assert await stamp("reveal_tour_3") == 3
    # Never backwards.
    assert await stamp("reveal_tour_1") == 3
    assert await stamp("reveal_tour_2") == 3
    assert await stamp("reveal_tour_3") == 3


def test_onboarding_step_dicts_partition_the_literal() -> None:
    """The timestamp-step dict and the tour-stage
    dict are disjoint and together cover every OnboardingStep member, so no step
    can fall through `stamp_onboarding_step` unhandled."""
    timestamp_steps = set(train_repository._ONBOARDING_COLUMNS)
    tour_steps = set(train_repository._REVEAL_TOUR_TARGET_STAGE)

    assert timestamp_steps.isdisjoint(tour_steps)
    assert timestamp_steps | tour_steps == set(get_args(OnboardingStep))


@pytest.mark.asyncio
async def test_reminder_hour_check_constraint_rejects_out_of_range(
    db_session: AsyncSession,
) -> None:
    """A direct SQL write of reminder_hour=24 raises an IntegrityError from
    the ck_train_settings_reminder_hour CHECK constraint — proving the DB
    bound holds independently of Pydantic's Field(ge=..., le=...), so a
    future schema refactor that loosens the Pydantic bound still cannot
    write an invalid hour."""
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)

    with pytest.raises(IntegrityError, match="ck_train_settings_reminder_hour"):
        await db_session.execute(
            update(TrainSettings).where(TrainSettings.user_id == _USER_ID).values(reminder_hour=24)
        )
        await db_session.flush()


# ---------------------------------------------------------------------------
# record_solve — tiered move_quality
# ---------------------------------------------------------------------------


async def _seed_open_session_with_sr_item(
    db_session: AsyncSession,
    user_id: int,
    label: str,
    *,
    streak: int = 0,
    missed_pv_lines: list | None = _MISSED_PV_LINES,
    best_move: str | None = None,
) -> DrillSession:
    """Seed one ACTIVE drill_items row + one open session with a single
    unsolved SR-source drill_solves row at position 0, ready for record_solve.

    `missed_pv_lines` overrides the default soft blob and `best_move`
    (when given) seeds the `game_positions.best_move` row at the flaw ply (the
    SR answer key)."""
    game_id = await _seed_flaw_game(db_session, user_id, label, missed_pv_lines=missed_pv_lines)
    if best_move is not None:
        await _seed_best_move_position(db_session, user_id, game_id, 2, best_move)
    db_session.add(
        DrillItem(
            user_id=user_id,
            game_id=game_id,
            ply=2,
            status=DrillStatus.ACTIVE,
            streak=streak,
            due_date=_TODAY,
            fail_count=0,
            ever_correct=(streak > 0),
        )
    )
    drill_session = DrillSession(
        user_id=user_id,
        session_date=_TODAY,
        status="open",
        puzzle_count=1,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=0,
            user_id=user_id,
            game_id=game_id,
            ply=2,
            source=DrillSource.SR_ITEM,
            solved_at=None,
        )
    )
    await db_session.flush()
    return drill_session


@pytest.mark.asyncio
async def test_record_solve_persists_move_quality_alongside_correct_move(
    db_session: AsyncSession,
) -> None:
    """record_solve persists the DrillMoveQuality int and the
    derived correct_move boolean side by side."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "mq-persist")

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="critical",
        played_move="e2e4",
        move_quality="inaccuracy",
        now_utc=_NOW,
    )
    assert recorded is not None
    assert recorded.move_quality == "inaccuracy"
    assert recorded.correct_move is True  # inaccuracy still passes the ladder

    row = (
        await db_session.execute(
            select(DrillSolve).where(
                DrillSolve.session_id == drill_session.id, DrillSolve.position == 0
            )
        )
    ).scalar_one()
    assert row.move_quality == int(DrillMoveQuality.INACCURACY)
    assert row.correct_move is True


@pytest.mark.asyncio
async def test_record_solve_inaccuracy_advances_ladder_exactly_like_good(
    db_session: AsyncSession,
) -> None:
    """Regression guard: an inaccuracy must advance drill_items'
    SR state (status/streak/due_date) identically to a good move — this is
    the invariant the whole tiering change must not break."""
    await ensure_test_user(db_session, _USER_ID)
    await ensure_test_user(db_session, _OTHER_USER_ID)

    good_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "mq-good", streak=1)
    inaccuracy_session = await _seed_open_session_with_sr_item(
        db_session, _OTHER_USER_ID, "mq-inaccuracy", streak=1
    )

    good_result = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=good_session.id,
        position=0,
        guess="critical",
        played_move="e2e4",
        move_quality="good",
        now_utc=_NOW,
    )
    inaccuracy_result = await train_repository.record_solve(
        db_session,
        user_id=_OTHER_USER_ID,
        session_id=inaccuracy_session.id,
        position=0,
        guess="critical",
        played_move="e2e4",
        move_quality="inaccuracy",
        now_utc=_NOW,
    )

    assert good_result is not None
    assert inaccuracy_result is not None
    assert inaccuracy_result.item_status == good_result.item_status
    assert inaccuracy_result.streak == good_result.streak
    assert inaccuracy_result.due_date == good_result.due_date


@pytest.mark.asyncio
async def test_record_solve_resubmit_returns_first_recorded_tier(
    db_session: AsyncSession,
) -> None:
    """A re-submit with a DIFFERENT move_quality returns the FIRST recorded
    tier, never the second call's (mirrors the pre-existing
    correct_guess/correct_move idempotence contract)."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "mq-resubmit")

    first = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="critical",
        played_move="e2e4",
        move_quality="good",
        now_utc=_NOW,
    )
    second = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="d2d4",
        move_quality="wrong",
        now_utc=_NOW,
    )

    assert first is not None
    assert second is not None
    assert first.move_quality == "good"
    assert second.move_quality == "good"  # first recorded tier wins, not "wrong"
    assert second.correct_move == first.correct_move


@pytest.mark.asyncio
async def test_record_solve_overrides_key_move_grade(db_session: AsyncSession) -> None:
    """Playing the certified key move (the soft blob's
    `su`, "g8f6" in `_MISSED_PV_LINES`) records and returns the SERVER's tier
    even when the client deliberately asserts "wrong" — and the graded-ES pair
    carries the exact blob-derived expected scores the override used."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "vet-override")

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="g8f6",  # the blob's `su` — the certified key move
        move_quality="wrong",  # deliberately wrong client assertion
        now_utc=_NOW,
    )
    assert recorded is not None
    # _MISSED_PV_LINES gap (~0.0092) is inside the good band, so the server
    # certifies g8f6 as "good" and its tier wins over the client's "wrong".
    assert recorded.move_quality == "good"
    assert recorded.correct_move is True
    # The blob-derived expected scores the override used (b=40, s=30, white
    # mover at ply 2).
    blob_best_es = expected_score_for(40, None, "white")
    blob_second_es = expected_score_for(30, None, "white")
    assert blob_best_es is not None and blob_second_es is not None
    assert recorded.vetted_moves == [
        VettedMove(uci="g8f6", quality="good", es_before=blob_best_es, es_after=blob_second_es)
    ]
    assert recorded.graded_es_before == blob_best_es
    assert recorded.graded_es_after == blob_second_es

    # The PERSISTED row carries the server's tier too — the override happens
    # before the claim UPDATE, not just on the wire.
    row = (
        await db_session.execute(
            select(DrillSolve).where(
                DrillSolve.session_id == drill_session.id, DrillSolve.position == 0
            )
        )
    ).scalar_one()
    assert row.move_quality == int(DrillMoveQuality.GOOD)
    assert row.correct_move is True


@pytest.mark.asyncio
async def test_record_solve_leaves_off_key_grade_untouched(db_session: AsyncSession) -> None:
    """An OFF-key played move's tier
    stays byte-identical to the client's assertion, and no graded-ES pair is
    returned — the server has no basis to grade a move outside its key."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "vet-offkey")

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="d2d4",  # not the blob's `su`
        move_quality="inaccuracy",
        now_utc=_NOW,
    )
    assert recorded is not None
    assert recorded.move_quality == "inaccuracy"  # the client's tier, verbatim
    assert recorded.graded_es_before is None
    assert recorded.graded_es_after is None
    # The vetted list is a property of the PUZZLE — served regardless of what
    # was played.
    assert [v.uci for v in recorded.vetted_moves] == ["g8f6"]

    row = (
        await db_session.execute(
            select(DrillSolve).where(
                DrillSolve.session_id == drill_session.id, DrillSolve.position == 0
            )
        )
    ).scalar_one()
    assert row.move_quality == int(DrillMoveQuality.INACCURACY)


@pytest.mark.asyncio
async def test_key_move_grade_matches_its_own_vetted_entry(db_session: AsyncSession) -> None:
    """For a key-move solve, the
    recorded `move_quality`, the matching vetted entry's own `quality`, and
    the tier implied by `classify_severity(graded_es_before - graded_es_after)`
    all agree — the verdict can never contradict the "Also fine" list."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "vet-invariant")

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="g8f6",
        move_quality="wrong",
        now_utc=_NOW,
    )
    assert recorded is not None
    entry = next(v for v in recorded.vetted_moves if v.uci == "g8f6")
    assert recorded.move_quality == entry.quality
    assert recorded.graded_es_before is not None
    assert recorded.graded_es_after is not None
    severity = classify_severity(recorded.graded_es_before - recorded.graded_es_after)
    implied_tier = "good" if severity is None else severity
    assert recorded.move_quality == implied_tier


async def _add_flaw_ply_position(
    db_session: AsyncSession, user_id: int, game_id: int, *, best_move: str | None
) -> None:
    """Add the game_positions row AT the flaw ply (2) carrying the stored deep
    best-move UCI — the source of the vetted "best" entry.
    (`_seed_flaw_game` only seeds ply-1 for the prior eval, so other
    fixtures exercise the no-row degrade path by construction.)"""
    db_session.add(
        GamePosition(
            user_id=user_id,
            game_id=game_id,
            ply=2,
            full_hash=7_000_000 + game_id,
            white_hash=8_000_000 + game_id,
            black_hash=9_000_000 + game_id,
            best_move=best_move,
        )
    )
    await db_session.flush()


@pytest.mark.asyncio
async def test_soft_vetted_list_serves_deep_best_first(db_session: AsyncSession) -> None:
    """A soft puzzle
    whose flaw-ply game_positions row carries a best_move serves TWO vetted
    entries, best-first — [deep best (quality "best"), su (quality "good")] —
    so the "several fine moves" copy is always backed by at least one
    displayable alternative after the client filters out its own best/played
    move."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "vet-best-list")
    solve_row = (
        await db_session.execute(
            select(DrillSolve).where(DrillSolve.session_id == drill_session.id)
        )
    ).scalar_one()
    assert solve_row.game_id is not None
    await _add_flaw_ply_position(db_session, _USER_ID, solve_row.game_id, best_move="e2e4")

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="d2d4",  # off-key — the list is a property of the puzzle
        move_quality="inaccuracy",
        now_utc=_NOW,
    )
    assert recorded is not None
    blob_best_es = expected_score_for(40, None, "white")
    blob_second_es = expected_score_for(30, None, "white")
    assert blob_best_es is not None and blob_second_es is not None
    assert recorded.vetted_moves == [
        VettedMove(uci="e2e4", quality="best", es_before=blob_best_es, es_after=blob_best_es),
        VettedMove(uci="g8f6", quality="good", es_before=blob_best_es, es_after=blob_second_es),
    ]


@pytest.mark.asyncio
async def test_played_deep_best_gets_key_move_override(db_session: AsyncSession) -> None:
    """Playing the deep best matches
    the certified key, so the server override fires — the recorded tier is
    "good" (the score ladder has no "best" tier; the client itself asserts
    "good" for a played engine-best move) and the graded-ES pair is the best
    eval against itself (drop 0), even against a deliberately wrong client
    assertion."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "vet-best-play")
    solve_row = (
        await db_session.execute(
            select(DrillSolve).where(DrillSolve.session_id == drill_session.id)
        )
    ).scalar_one()
    assert solve_row.game_id is not None
    await _add_flaw_ply_position(db_session, _USER_ID, solve_row.game_id, best_move="e2e4")

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="e2e4",  # the deep best — now a certified key move
        move_quality="wrong",  # deliberately wrong client assertion
        now_utc=_NOW,
    )
    assert recorded is not None
    assert recorded.move_quality == "good"
    assert recorded.correct_move is True
    blob_best_es = expected_score_for(40, None, "white")
    assert blob_best_es is not None
    assert recorded.graded_es_before == blob_best_es
    assert recorded.graded_es_after == blob_best_es

    row = (
        await db_session.execute(
            select(DrillSolve).where(
                DrillSolve.session_id == drill_session.id, DrillSolve.position == 0
            )
        )
    ).scalar_one()
    assert row.move_quality == int(DrillMoveQuality.GOOD)
    assert row.correct_move is True


@pytest.mark.asyncio
async def test_null_best_move_degrades_to_su_only(db_session: AsyncSession) -> None:
    """A flaw-ply game_positions row whose best_move is NULL (not yet
    backfilled) degrades to today's su-only list — never a failed solve
    (the no-row case is covered by every
    other fixture in this file)."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "vet-best-null")
    solve_row = (
        await db_session.execute(
            select(DrillSolve).where(DrillSolve.session_id == drill_session.id)
        )
    ).scalar_one()
    assert solve_row.game_id is not None
    await _add_flaw_ply_position(db_session, _USER_ID, solve_row.game_id, best_move=None)

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="d2d4",
        move_quality="inaccuracy",
        now_utc=_NOW,
    )
    assert recorded is not None
    assert [(v.uci, v.quality) for v in recorded.vetted_moves] == [("g8f6", "good")]


async def _seed_open_session_with_herring(
    db_session: AsyncSession, user_id: int, label: str
) -> tuple[DrillSession, int]:
    """Seed one open session with a single unsolved RED_HERRING drill_solves
    row at position 0, backed by a `_DEFAULT_LADDER` herring_pool row.
    Returns `(drill_session, herring_pool_id)`."""
    game_id, pool_id = await _seed_herring_pool_row(db_session, user_id, label)
    drill_session = DrillSession(
        user_id=user_id,
        session_date=_TODAY,
        status="open",
        puzzle_count=1,
        expires_on=_TODAY + datetime.timedelta(days=1),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=0,
            user_id=user_id,
            game_id=game_id,
            ply=8,
            source=DrillSource.RED_HERRING,
            herring_pool_id=pool_id,
            solved_at=None,
        )
    )
    await db_session.flush()
    return drill_session, pool_id


@pytest.mark.asyncio
async def test_record_solve_herring_key_move_gets_server_tier(db_session: AsyncSession) -> None:
    """A herring solve playing a GOOD-BAND ladder entry
    ("d2d4", `_DEFAULT_LADDER` index 1 — gap ~0.014 ES vs the best) gets the
    server's tier and the non-null graded-ES pair, overriding the client's
    deliberately-wrong assertion. The vetted set is the good-band prefix
    (indices 0-2), index 0 included, in ladder order."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session, _pool_id = await _seed_open_session_with_herring(
        db_session, _USER_ID, "vet-herring-key"
    )

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="d2d4",
        move_quality="wrong",
        now_utc=_NOW,
    )
    assert recorded is not None
    assert recorded.puzzle_type == "herring"
    assert recorded.move_quality == "good"
    assert recorded.correct_move is True
    # _DEFAULT_LADDER (white mover): 60/45/20 cp are within INACCURACY_DROP
    # of the best; -10 and -40 are not.
    assert [v.uci for v in recorded.vetted_moves] == ["e2e4", "d2d4", "g1f3"]
    assert recorded.graded_es_before == expected_score_for(60, None, "white")
    assert recorded.graded_es_after == expected_score_for(45, None, "white")


@pytest.mark.asyncio
async def test_record_solve_herring_off_band_ladder_move_keeps_client_tier(
    db_session: AsyncSession,
) -> None:
    """Ladder index 4 ("b1c3", gap ~0.092 ES — outside the
    good band) is NOT a key move: the client's asserted tier stands and no
    graded-ES pair is returned."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session, _pool_id = await _seed_open_session_with_herring(
        db_session, _USER_ID, "vet-herring-offband"
    )

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="b1c3",
        move_quality="wrong",
        now_utc=_NOW,
    )
    assert recorded is not None
    assert recorded.move_quality == "wrong"  # the client's tier, verbatim
    assert recorded.graded_es_before is None
    assert recorded.graded_es_after is None
    assert "b1c3" not in [v.uci for v in recorded.vetted_moves]


@pytest.mark.asyncio
async def test_record_solve_foreign_user_returns_none_before_herring_read(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """IDOR guard: a second user's `(session_id, position)` resolves
    to nothing in `record_solve`'s own user-scoped SELECT — the router 404s —
    and the herring ladder is never read (the certification function is
    patched to prove it is not reached)."""
    await ensure_test_user(db_session, _USER_ID)
    await ensure_test_user(db_session, _OTHER_USER_ID)
    drill_session, _pool_id = await _seed_open_session_with_herring(
        db_session, _USER_ID, "vet-herring-idor"
    )

    def _must_not_be_called(*args: object, **kwargs: object) -> object:
        raise AssertionError("ladder certification reached for a foreign user's solve")

    monkeypatch.setattr(train_repository, "vetted_moves_from_ladder", _must_not_be_called)

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_OTHER_USER_ID,  # not the session owner
        session_id=drill_session.id,
        position=0,
        guess="several",
        played_move="d2d4",
        move_quality="good",
        now_utc=_NOW,
    )
    assert recorded is None  # the router maps this to 404

    # The owner's row is untouched — still unsolved.
    row = (
        await db_session.execute(
            select(DrillSolve).where(
                DrillSolve.session_id == drill_session.id, DrillSolve.position == 0
            )
        )
    ).scalar_one()
    assert row.solved_at is None


@pytest.mark.asyncio
async def test_out_of_range_move_quality_violates_check_constraint(
    db_session: AsyncSession,
) -> None:
    """The ck_drill_solves_move_quality CHECK constraint rejects a direct
    UPDATE writing an out-of-range value (3) — proving the constraint
    actually reached the migrated schema, not just the ORM-level enum."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(db_session, _USER_ID, "mq-outofrange")

    with pytest.raises(IntegrityError):
        await db_session.execute(
            update(DrillSolve)
            .where(DrillSolve.session_id == drill_session.id, DrillSolve.position == 0)
            .values(move_quality=3)
        )
        await db_session.flush()


# ---------------------------------------------------------------------------
# apply_day_completion — eager completion tick (the eager entry point that replaced
# the old completion tick)
# ---------------------------------------------------------------------------

_MONDAY_ONLY_MASK = 1 << 0  # weekday_mask bit for Monday

# 2026-01-12 (Mon) / 2026-01-13 (Tue) / 2026-01-14 (Wed) / 2026-01-15 (Thu, == _TODAY/_NOW).
_TICK_MONDAY = datetime.date(2026, 1, 12)
_TICK_WEDNESDAY = datetime.date(2026, 1, 14)


async def _seed_open_session_dated(
    db_session: AsyncSession,
    user_id: int,
    label: str,
    *,
    session_date: datetime.date,
    puzzle_count: int = 1,
) -> DrillSession:
    """Seed `puzzle_count` ACTIVE drill_items + one open session on
    `session_date`, with that many unsolved SR-source drill_solves rows
    (positions 0..puzzle_count-1), ready for record_solve.

    A dated variant of `_seed_open_session_with_sr_item` (which pins
    session_date to _TODAY) — the completion-tick tests need to place a
    session on an arbitrary date relative to a seeded tick snapshot.
    """
    drill_session = DrillSession(
        user_id=user_id,
        session_date=session_date,
        status="open",
        puzzle_count=puzzle_count,
        expires_on=session_date + datetime.timedelta(days=1),
    )
    db_session.add(drill_session)
    await db_session.flush()
    for position in range(puzzle_count):
        game_id = await _seed_flaw_game(db_session, user_id, f"{label}-{position}")
        db_session.add(
            DrillItem(
                user_id=user_id,
                game_id=game_id,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=session_date,
                fail_count=0,
                ever_correct=False,
            )
        )
        await db_session.flush()
        db_session.add(
            DrillSolve(
                session_id=drill_session.id,
                position=position,
                user_id=user_id,
                game_id=game_id,
                ply=2,
                source=DrillSource.SR_ITEM,
                solved_at=None,
            )
        )
    await db_session.flush()
    return drill_session


async def _seed_tick_state(
    db_session: AsyncSession,
    user_id: int,
    *,
    streak_count: int = 0,
    shield_level: int = 0,
    streak_settled_through: datetime.date | None,
    pool_eligible_since: datetime.date | None,
    weekday_mask: int | None = None,
    blunder_check_per_session: int = _PUZZLES_ONLY_BC_SIZE,
) -> None:
    """Directly seed the full persisted tick snapshot (+ optionally the
    weekday_mask), bypassing tick_days/settle_streak_snapshot's own replay —
    the completion-tick tests need precise, arbitrary starting states.

    Also writes `blunder_check_per_session` (default 0): these tests pin the
    pre-Phase-251 puzzle-only completion rule, which the D-02 both-modes rule
    reduces to when blunder check is off."""
    await train_repository.get_or_create_settings(db_session, user_id=user_id)
    values: dict[str, object] = {
        "streak_count": streak_count,
        "shield_level": shield_level,
        "streak_settled_through": streak_settled_through,
        "pool_eligible_since": pool_eligible_since,
        "blunder_check_per_session": blunder_check_per_session,
    }
    if weekday_mask is not None:
        values["weekday_mask"] = weekday_mask
    await db_session.execute(
        update(TrainSettings).where(TrainSettings.user_id == user_id).values(**values)
    )
    await db_session.flush()


async def _read_tick_row(db_session: AsyncSession, user_id: int) -> TrainSettings:
    return (
        await db_session.execute(select(TrainSettings).where(TrainSettings.user_id == user_id))
    ).scalar_one()


class TestCompletionTick:
    """Eager tick on completion, off-day credit-only, an abandoned session as a
    plain lazy miss, and the double-count/skip
    guards that make the eager and lazy paths
    compose safely."""

    @pytest.mark.asyncio
    async def test_fulfilled_completion_ticks_count_and_shield_and_advances_settled_through(
        self, db_session: AsyncSession
    ) -> None:
        await ensure_test_user(db_session, _USER_ID)
        await _seed_tick_state(
            db_session,
            _USER_ID,
            streak_count=2,
            shield_level=3,
            streak_settled_through=_TICK_WEDNESDAY,  # yesterday relative to _TODAY
            pool_eligible_since=datetime.date(2026, 1, 1),
        )
        drill_session = await _seed_open_session_dated(
            db_session, _USER_ID, "fulfilled", session_date=_TODAY
        )

        recorded = await train_repository.record_solve(
            db_session,
            user_id=_USER_ID,
            session_id=drill_session.id,
            position=0,
            guess="critical",
            played_move="e2e4",
            move_quality="good",
            now_utc=_NOW,
        )
        assert recorded is not None
        assert recorded.session_complete is True

        row = await _read_tick_row(db_session, _USER_ID)
        assert row.streak_count == 3
        assert row.shield_level == 4
        assert row.streak_settled_through == _TODAY

    @pytest.mark.asyncio
    async def test_fulfilled_completion_at_cap_leaves_shield_unchanged(
        self, db_session: AsyncSession
    ) -> None:
        await ensure_test_user(db_session, _USER_ID)
        await _seed_tick_state(
            db_session,
            _USER_ID,
            streak_count=2,
            shield_level=SHIELD_CAP,
            streak_settled_through=_TICK_WEDNESDAY,
            pool_eligible_since=datetime.date(2026, 1, 1),
        )
        drill_session = await _seed_open_session_dated(
            db_session, _USER_ID, "capfulfilled", session_date=_TODAY
        )

        await train_repository.record_solve(
            db_session,
            user_id=_USER_ID,
            session_id=drill_session.id,
            position=0,
            guess="critical",
            played_move="e2e4",
            move_quality="good",
            now_utc=_NOW,
        )

        row = await _read_tick_row(db_session, _USER_ID)
        assert row.shield_level == SHIELD_CAP
        assert row.streak_count == 3

    @pytest.mark.asyncio
    async def test_off_day_completion_credits_shield_only(self, db_session: AsyncSession) -> None:
        """An off-day (narrowed mask) completion raises shield_level by
        1 and leaves streak_count and streak_settled_through byte-identical."""
        await ensure_test_user(db_session, _USER_ID)
        await _seed_tick_state(
            db_session,
            _USER_ID,
            streak_count=2,
            shield_level=3,
            streak_settled_through=_TICK_MONDAY,
            pool_eligible_since=datetime.date(2026, 1, 1),
            weekday_mask=_MONDAY_ONLY_MASK,
        )
        # _TICK_WEDNESDAY is not scheduled under a Monday-only mask.
        drill_session = await _seed_open_session_dated(
            db_session, _USER_ID, "offday", session_date=_TICK_WEDNESDAY
        )

        recorded = await train_repository.record_solve(
            db_session,
            user_id=_USER_ID,
            session_id=drill_session.id,
            position=0,
            guess="critical",
            played_move="e2e4",
            move_quality="good",
            now_utc=datetime.datetime.combine(
                _TICK_WEDNESDAY, datetime.time(12, 0), tzinfo=datetime.timezone.utc
            ),
        )
        assert recorded is not None
        assert recorded.session_complete is True

        row = await _read_tick_row(db_session, _USER_ID)
        assert row.shield_level == 4
        assert row.streak_count == 2  # unchanged
        assert row.streak_settled_through == _TICK_MONDAY  # unchanged

    @pytest.mark.asyncio
    async def test_cap_parity_between_fulfilled_and_off_day_branches(
        self, db_session: AsyncSession
    ) -> None:
        """Divergence gate (behaviour): a scheduled-day completion and an
        off-day completion clamp IDENTICALLY at SHIELD_CAP, from both a
        starting shield of SHIELD_CAP (stays put) and SHIELD_CAP - 1
        (reaches the cap, never overshoots it)."""
        off_day_now = datetime.datetime.combine(
            _TICK_WEDNESDAY, datetime.time(12, 0), tzinfo=datetime.timezone.utc
        )
        cases = [
            # (user_id, mask, session_date, now_utc, settled_through, start_shield)
            (93120, ALL_WEEKDAYS_MASK, _TODAY, _NOW, _TICK_WEDNESDAY, SHIELD_CAP),
            (93121, _MONDAY_ONLY_MASK, _TICK_WEDNESDAY, off_day_now, _TICK_MONDAY, SHIELD_CAP),
            (93122, ALL_WEEKDAYS_MASK, _TODAY, _NOW, _TICK_WEDNESDAY, SHIELD_CAP - 1),
            (93123, _MONDAY_ONLY_MASK, _TICK_WEDNESDAY, off_day_now, _TICK_MONDAY, SHIELD_CAP - 1),
        ]
        for user_id, mask, session_date, now_utc, settled_through, start_shield in cases:
            await ensure_test_user(db_session, user_id)
            await _seed_tick_state(
                db_session,
                user_id,
                streak_count=1,
                shield_level=start_shield,
                streak_settled_through=settled_through,
                pool_eligible_since=datetime.date(2026, 1, 1),
                weekday_mask=mask,
            )
            drill_session = await _seed_open_session_dated(
                db_session, user_id, f"cap-{user_id}", session_date=session_date
            )

            await train_repository.record_solve(
                db_session,
                user_id=user_id,
                session_id=drill_session.id,
                position=0,
                guess="critical",
                played_move="e2e4",
                move_quality="good",
                now_utc=now_utc,
            )

            row = await _read_tick_row(db_session, user_id)
            assert row.shield_level == SHIELD_CAP, (user_id, row.shield_level)

    @pytest.mark.asyncio
    async def test_abandoned_session_drains_one_pip_with_no_count_change(
        self, db_session: AsyncSession
    ) -> None:
        """A session left open past its window and never completed is
        judged by the LAZY walk (via get_progress) as a plain missed
        scheduled day — never by the eager completion path."""
        await ensure_test_user(db_session, _USER_ID)
        await _seed_tick_state(
            db_session,
            _USER_ID,
            streak_count=3,
            shield_level=5,
            streak_settled_through=datetime.date(2026, 1, 13),
            pool_eligible_since=datetime.date(2026, 1, 1),
        )
        # Left open, never solved.
        await _seed_open_session_dated(
            db_session, _USER_ID, "abandoned", session_date=_TICK_WEDNESDAY
        )

        progress = await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_NOW)

        assert progress.shield_level == 4
        assert progress.session_streak_count == 3  # unchanged — no count tick on a miss

    @pytest.mark.asyncio
    async def test_double_count_guard_late_completion_after_lazy_miss(
        self, db_session: AsyncSession
    ) -> None:
        """Dev-clock shifted: compose on a scheduled
        day, advance the clock past its window without completing it, call
        get_progress so the lazy walk judges that day a miss, THEN complete
        the stale open session via record_solve. The net effect across both
        steps must be at most +1 shield relative to the post-miss state,
        streak_count must be unchanged by the late completion, and
        streak_settled_through must not move backwards."""
        await ensure_test_user(db_session, _USER_ID)
        await _seed_tick_state(
            db_session,
            _USER_ID,
            streak_count=2,
            shield_level=5,
            streak_settled_through=datetime.date(2026, 1, 13),
            pool_eligible_since=datetime.date(2026, 1, 1),
        )
        drill_session = await _seed_open_session_dated(
            db_session, _USER_ID, "stale", session_date=_TICK_WEDNESDAY
        )

        # The window for _TICK_WEDNESDAY (dense mask) closes at _TODAY
        # (2026-01-15) — a progress read "now" judges it a miss.
        post_miss = await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_NOW)
        assert post_miss.shield_level == 4  # one miss drained
        assert post_miss.session_streak_count == 2  # unchanged by a miss

        post_miss_row = await _read_tick_row(db_session, _USER_ID)
        assert post_miss_row.streak_settled_through == _TICK_WEDNESDAY

        # The late completion: the stale open session is still 'open' —
        # record_solve has no expiry check, exactly the bug this guard closes.
        recorded = await train_repository.record_solve(
            db_session,
            user_id=_USER_ID,
            session_id=drill_session.id,
            position=0,
            guess="critical",
            played_move="e2e4",
            move_quality="good",
            now_utc=_NOW,
        )
        assert recorded is not None
        assert recorded.session_complete is True

        row = await _read_tick_row(db_session, _USER_ID)
        assert row.shield_level == post_miss.shield_level + 1
        assert row.shield_level == 5
        assert row.streak_count == post_miss.session_streak_count  # unchanged
        assert row.streak_settled_through == _TICK_WEDNESDAY  # unchanged (never moves backwards)

    @pytest.mark.asyncio
    async def test_skip_guard_drains_intervening_misses_before_applying_completion(
        self, db_session: AsyncSession
    ) -> None:
        """With streak_settled_through two scheduled days in the past and two
        intervening missed scheduled days, completing today drains both
        missed days first and then applies the completion — shield_level
        ends at start - 2 + 1, never start + 1."""
        await ensure_test_user(db_session, _USER_ID)
        start_shield = 5
        start_count = 2
        await _seed_tick_state(
            db_session,
            _USER_ID,
            streak_count=start_count,
            shield_level=start_shield,
            streak_settled_through=_TICK_MONDAY,  # 2026-01-12
            pool_eligible_since=datetime.date(2026, 1, 1),
        )
        # 2026-01-13 (Tue) and 2026-01-14 (Wed) are the two intervening
        # missed scheduled days under the dense default mask; _TODAY
        # (2026-01-15, Thu) is the completed day.
        drill_session = await _seed_open_session_dated(
            db_session, _USER_ID, "skip-guard", session_date=_TODAY
        )

        await train_repository.record_solve(
            db_session,
            user_id=_USER_ID,
            session_id=drill_session.id,
            position=0,
            guess="critical",
            played_move="e2e4",
            move_quality="good",
            now_utc=_NOW,
        )

        row = await _read_tick_row(db_session, _USER_ID)
        assert row.shield_level == start_shield - 2 + 1
        assert row.streak_count == start_count + 1
        assert row.streak_settled_through == _TODAY

    @pytest.mark.asyncio
    async def test_non_final_puzzle_writes_no_snapshot_change(
        self, db_session: AsyncSession
    ) -> None:
        await ensure_test_user(db_session, _USER_ID)
        await _seed_tick_state(
            db_session,
            _USER_ID,
            streak_count=2,
            shield_level=3,
            streak_settled_through=_TICK_WEDNESDAY,
            pool_eligible_since=datetime.date(2026, 1, 1),
        )
        drill_session = await _seed_open_session_dated(
            db_session, _USER_ID, "nonfinal", session_date=_TODAY, puzzle_count=2
        )
        before = await _read_tick_row(db_session, _USER_ID)

        recorded = await train_repository.record_solve(
            db_session,
            user_id=_USER_ID,
            session_id=drill_session.id,
            position=0,
            guess="critical",
            played_move="e2e4",
            move_quality="good",
            now_utc=_NOW,
        )
        assert recorded is not None
        assert recorded.session_complete is False

        after = await _read_tick_row(db_session, _USER_ID)
        assert after.streak_count == before.streak_count
        assert after.shield_level == before.shield_level
        assert after.streak_settled_through == before.streak_settled_through

    @pytest.mark.asyncio
    async def test_resubmit_of_already_solved_final_puzzle_does_not_apply_second_tick(
        self, db_session: AsyncSession
    ) -> None:
        """The lost-claim branch (re-submitting an already-solved final
        puzzle) must not apply a second tick — this is what requires gating
        the eager-tick call on `claimed`, not on `session_complete` alone."""
        await ensure_test_user(db_session, _USER_ID)
        await _seed_tick_state(
            db_session,
            _USER_ID,
            streak_count=2,
            shield_level=3,
            streak_settled_through=_TICK_WEDNESDAY,
            pool_eligible_since=datetime.date(2026, 1, 1),
        )
        drill_session = await _seed_open_session_dated(
            db_session, _USER_ID, "resubmit", session_date=_TODAY
        )

        first = await train_repository.record_solve(
            db_session,
            user_id=_USER_ID,
            session_id=drill_session.id,
            position=0,
            guess="critical",
            played_move="e2e4",
            move_quality="good",
            now_utc=_NOW,
        )
        assert first is not None
        assert first.session_complete is True
        after_first = await _read_tick_row(db_session, _USER_ID)
        assert after_first.shield_level == 4
        assert after_first.streak_count == 3
        assert after_first.streak_settled_through == _TODAY

        second = await train_repository.record_solve(
            db_session,
            user_id=_USER_ID,
            session_id=drill_session.id,
            position=0,
            guess="several",
            played_move="d2d4",
            move_quality="wrong",
            now_utc=_NOW,
        )
        assert second is not None
        assert second.session_complete is True  # still complete — re-derived, not re-applied

        after_second = await _read_tick_row(db_session, _USER_ID)
        assert after_second.shield_level == after_first.shield_level
        assert after_second.streak_count == after_first.streak_count
        assert after_second.streak_settled_through == after_first.streak_settled_through


# ---------------------------------------------------------------------------
# badge_visible — nav-badge signal
# ---------------------------------------------------------------------------

# 2026-01-13 is a Tuesday — not scheduled under a Mon/Wed/Fri mask.
_BADGE_TUESDAY = datetime.date(2026, 1, 13)
_BADGE_TUESDAY_NOW = datetime.datetime.combine(
    _BADGE_TUESDAY, datetime.time(12, 0), tzinfo=datetime.timezone.utc
)
_MON_WED_FRI_MASK = 0b0010101


async def _set_weekday_mask(db_session: AsyncSession, user_id: int, mask: int) -> None:
    await train_repository.get_or_create_settings(db_session, user_id=user_id)
    await db_session.execute(
        update(TrainSettings).where(TrainSettings.user_id == user_id).values(weekday_mask=mask)
    )
    await db_session.flush()


class TestBadgeVisible:
    """The scheduled-day gate and the open-session carve-out for the
    server-computed nav-badge visibility signal (`ProgressSnapshot.badge_visible`)."""

    @pytest.mark.asyncio
    async def test_default_mask_with_waiting_material_is_visible(
        self, db_session: AsyncSession
    ) -> None:
        """No-op collapse for the default user (ALL_WEEKDAYS_MASK): every day
        is scheduled, so a non-zero waiting_count always shows the badge."""
        await ensure_test_user(db_session, _USER_ID)
        game_id = await _seed_flaw_game(db_session, _USER_ID, "badge-default")
        db_session.add(
            DrillItem(
                user_id=_USER_ID,
                game_id=game_id,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_TODAY,
                fail_count=0,
                ever_correct=False,
            )
        )
        await db_session.flush()

        progress = await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_NOW)

        assert progress.waiting_count > 0
        assert progress.badge_visible is True

    @pytest.mark.asyncio
    async def test_train_anytime_mask_with_waiting_material_is_visible(
        self, db_session: AsyncSession
    ) -> None:
        """No-op collapse for weekday_mask == 0 ("train anytime"): the
        identity mask schedules every day too."""
        await ensure_test_user(db_session, _USER_ID)
        await _set_weekday_mask(db_session, _USER_ID, 0)
        game_id = await _seed_flaw_game(db_session, _USER_ID, "badge-anytime")
        db_session.add(
            DrillItem(
                user_id=_USER_ID,
                game_id=game_id,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_TODAY,
                fail_count=0,
                ever_correct=False,
            )
        )
        await db_session.flush()

        progress = await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_NOW)

        assert progress.waiting_count > 0
        assert progress.badge_visible is True

    @pytest.mark.asyncio
    async def test_narrowed_mask_off_day_no_open_session_is_hidden(
        self, db_session: AsyncSession
    ) -> None:
        """A Mon/Wed/Fri mask on a Tuesday, with material waiting but
        no open session, hides the badge."""
        await ensure_test_user(db_session, _USER_ID)
        await _set_weekday_mask(db_session, _USER_ID, _MON_WED_FRI_MASK)
        game_id = await _seed_flaw_game(db_session, _USER_ID, "badge-offday")
        db_session.add(
            DrillItem(
                user_id=_USER_ID,
                game_id=game_id,
                ply=2,
                status=DrillStatus.ACTIVE,
                streak=0,
                due_date=_BADGE_TUESDAY,
                fail_count=0,
                ever_correct=False,
            )
        )
        await db_session.flush()

        progress = await train_repository.get_progress(
            db_session, user_id=_USER_ID, now_utc=_BADGE_TUESDAY_NOW
        )

        assert progress.waiting_count > 0
        assert progress.badge_visible is False

    @pytest.mark.asyncio
    async def test_narrowed_mask_off_day_with_open_unfinished_session_is_visible(
        self, db_session: AsyncSession
    ) -> None:
        """The same off-day carve-out — an already-open unexpired
        session with unsolved puzzles keeps the badge lit."""
        await ensure_test_user(db_session, _USER_ID)
        await _set_weekday_mask(db_session, _USER_ID, _MON_WED_FRI_MASK)
        await _seed_open_session_with_solves(
            db_session,
            _USER_ID,
            "badge-d10",
            puzzle_count=3,
            solved_count=0,
            expires_on=_BADGE_TUESDAY + datetime.timedelta(days=3),
        )

        progress = await train_repository.get_progress(
            db_session, user_id=_USER_ID, now_utc=_BADGE_TUESDAY_NOW
        )

        assert progress.badge_visible is True

    @pytest.mark.asyncio
    async def test_zero_waiting_count_on_scheduled_day_is_hidden(
        self, db_session: AsyncSession
    ) -> None:
        """Today's session done -> waiting 0 -> no badge, even on a scheduled day."""
        await ensure_test_user(db_session, _USER_ID)
        db_session.add(
            DrillSession(
                user_id=_USER_ID,
                session_date=_TODAY,
                status="completed",
                puzzle_count=1,
                expires_on=_TODAY + datetime.timedelta(days=1),
                completed_at=_NOW,
            )
        )
        await db_session.flush()

        progress = await train_repository.get_progress(db_session, user_id=_USER_ID, now_utc=_NOW)

        assert progress.waiting_count == 0
        assert progress.badge_visible is False

    @pytest.mark.asyncio
    async def test_fully_solved_open_session_contributes_no_carve_out(
        self, db_session: AsyncSession
    ) -> None:
        """An open session whose every puzzle is solved contributes no open-session
        carve-out — get_waiting_puzzle_count's own branch 1 already reports
        0 for it, so the badge stays hidden."""
        await ensure_test_user(db_session, _USER_ID)
        await _set_weekday_mask(db_session, _USER_ID, _MON_WED_FRI_MASK)
        await _seed_open_session_with_solves(
            db_session,
            _USER_ID,
            "badge-fully-solved",
            puzzle_count=2,
            solved_count=2,
            expires_on=_BADGE_TUESDAY + datetime.timedelta(days=3),
        )

        progress = await train_repository.get_progress(
            db_session, user_id=_USER_ID, now_utc=_BADGE_TUESDAY_NOW
        )

        assert progress.waiting_count == 0
        assert progress.badge_visible is False


# ---------------------------------------------------------------------------
# compose_and_materialize_session — eligibility watermark stamp
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_compose_stamps_pool_eligible_since_once(db_session: AsyncSession) -> None:
    """A user whose first drill_items row is created by composition also
    gets the eligibility watermark, without waiting for a GET /train/progress
    read to discover it. A second compose call (resuming the same open
    session) must not move it."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_flaw_game(db_session, _USER_ID, "compose-stamp")

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert composed.session_id is not None

    row = await _read_tick_row(db_session, _USER_ID)
    assert row.pool_eligible_since == _TODAY

    await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    row_after = await _read_tick_row(db_session, _USER_ID)
    assert row_after.pool_eligible_since == _TODAY


# ---------------------------------------------------------------------------
# The server answer key attached to every composed/resumed puzzle by
# `_attach_answer_keys`.
# ---------------------------------------------------------------------------

# Sharp for the white mover at ply 2 (best +200, second -200); `su` b1c3 is
# legal in the position after 1.e4 e5 (white to move), so the legality check
# keeps it on the key.
_SHARP_KEYED_PV_LINES = [{"b": 200, "bm": None, "s": -200, "sm": None, "su": "b1c3"}]

# A soft blob (gap ~0.009, inside the good band) whose `su`
# b1c3 is legal at ply 2, so with best g1f3 the server-graded set is
# [g1f3 good, b1c3 good].
_SOFT_KEYED_PV_LINES = [{"b": 40, "bm": None, "s": 30, "sm": None, "su": "b1c3"}]


async def _seed_best_move_position(
    db_session: AsyncSession, user_id: int, game_id: int, ply: int, best_move: str
) -> None:
    """Seed the `game_positions` row AT the flaw ply carrying `best_move`.

    Hashes are distinct from `_seed_flaw_game`'s prior (ply-1) row
    (1_000_000 / 2_000_000 / 3_000_000 + game_id * 100 + ply).
    """
    db_session.add(
        GamePosition(
            user_id=user_id,
            game_id=game_id,
            ply=ply,
            full_hash=4_000_000 + game_id * 100 + ply,
            white_hash=5_000_000 + game_id * 100 + ply,
            black_hash=6_000_000 + game_id * 100 + ply,
            best_move=best_move,
        )
    )
    await db_session.flush()


async def _answer_key_by_source(
    db_session: AsyncSession, composed: train_repository.ComposedSession
) -> dict[int, list[tuple[str | None, str | None, str | None]]]:
    """Group each puzzle's (key, type, runner-up) by its drill_solves source."""
    source_by_position = dict(
        (
            await db_session.execute(
                select(DrillSolve.position, DrillSolve.source).where(
                    DrillSolve.session_id == composed.session_id
                )
            )
        )
        .tuples()
        .all()
    )
    grouped: dict[int, list[tuple[str | None, str | None, str | None]]] = {}
    for puzzle in composed.puzzles:
        grouped.setdefault(source_by_position[puzzle.position], []).append(
            (puzzle.key_move_uci, puzzle.puzzle_type, puzzle.runner_up_uci)
        )
    return grouped


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_compose_attaches_answer_keys_for_every_source(db_session: AsyncSession) -> None:
    """Fresh composition AND the resumed session carry the same answer keys:
    SR item = stored best_move + live-blob type + sharp `su`; herring = top of
    its ladder; foreign blunder = the game OWNER's stored best_move, blob type and `su`."""
    await _seed_foreign_blunders(db_session, 8, missed_pv_lines=FOREIGN_SHARP_PV_LINES)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=4,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    sr_game_id = await _seed_flaw_game(
        db_session, _USER_ID, "key-sr", missed_pv_lines=_SHARP_KEYED_PV_LINES
    )
    await _seed_best_move_position(db_session, _USER_ID, sr_game_id, 2, "g1f3")
    await _seed_herring_pool_row(db_session, _USER_ID, "key-herring")

    fresh = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert fresh.session_id is not None
    by_source = await _answer_key_by_source(db_session, fresh)

    assert by_source[DrillSource.SR_ITEM] == [("g1f3", "sharp", "b1c3")]
    assert by_source[DrillSource.RED_HERRING] == [("e2e4", "herring", None)]
    foreign = by_source[DrillSource.FOREIGN_BLUNDER]
    assert len(foreign) == 2
    assert all(entry == (FOREIGN_KEY_UCI, "sharp", FOREIGN_RUNNER_UP_UCI) for entry in foreign)
    assert DrillSource.LEGACY_SHARP_FILLER not in by_source

    # Second call, same instant: resumes the open session (deferred ladder
    # column must not raise MissingGreenlet) and returns the identical keys.
    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert resumed.session_id == fresh.session_id

    def key_map(c: train_repository.ComposedSession) -> dict[int, tuple[str | None, ...]]:
        return {p.position: (p.key_move_uci, p.puzzle_type, p.runner_up_uci) for p in c.puzzles}

    assert key_map(resumed) == key_map(fresh)


@pytest.mark.asyncio
async def test_answer_keys_ignore_own_game_flaw_for_herring(db_session: AsyncSession) -> None:
    """A RED_HERRING drill_solves row that shares
    (user, game, ply) with the user's OWN sharp game_flaws row must still read
    puzzle_type "herring" with no runner-up — the SR joins are source-gated."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(
        db_session, _USER_ID, "own-game-herring", ply=8, missed_pv_lines=_SHARP_KEYED_PV_LINES
    )
    await _seed_best_move_position(db_session, _USER_ID, game_id, 8, "g1f3")
    _, pool_id = await _seed_herring_pool_row(
        db_session, _USER_ID, "own-game-herring", existing_game_id=game_id, ply=8
    )
    drill_session = DrillSession(
        user_id=_USER_ID,
        session_date=_TODAY,
        status="open",
        puzzle_count=1,
        expires_on=_TODAY + datetime.timedelta(days=7),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=0,
            user_id=_USER_ID,
            game_id=game_id,
            ply=8,
            source=DrillSource.RED_HERRING,
            herring_pool_id=pool_id,
            solved_at=None,
        )
    )
    await db_session.flush()

    keys = await train_repository._answer_keys_by_position(
        db_session, user_id=_USER_ID, session_id=drill_session.id
    )

    assert keys[0].key.puzzle_type == "herring"
    assert keys[0].key.runner_up_uci is None
    assert keys[0].key.key_uci == "e2e4"
    # The herring grades its LADDER band, not the user's own
    # sharp game_flaws blob (which would give a runner-up "wrong" entry instead).
    assert [m.uci for m in keys[0].server_graded_moves] == ["e2e4", "d2d4", "g1f3"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_server_graded_moves_graded_parity_fresh_and_resumed(
    db_session: AsyncSession,
) -> None:
    """For EVERY composed puzzle (soft SR, sharp SR, herring, foreign
    blunder), fresh and resumed, the pre-attempt `server_graded_moves` equals
    `SolveClassification.graded_moves` from `_classify_and_certify_solve` on the
    same drill_solves row (uci, tier, order): composition and the solve path call
    the one shared function, so a drift would be a real divergence."""
    await _seed_foreign_blunders(db_session, 8, missed_pv_lines=FOREIGN_SHARP_PV_LINES)
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=4,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )
    soft_game = await _seed_flaw_game(
        db_session, _USER_ID, "parity-soft", missed_pv_lines=_SOFT_KEYED_PV_LINES
    )
    await _seed_best_move_position(db_session, _USER_ID, soft_game, 2, "g1f3")
    sharp_game = await _seed_flaw_game(
        db_session, _USER_ID, "parity-sharp", missed_pv_lines=_SHARP_KEYED_PV_LINES
    )
    await _seed_best_move_position(db_session, _USER_ID, sharp_game, 2, "g1f3")
    await _seed_herring_pool_row(db_session, _USER_ID, "parity-herring")

    fresh = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    resumed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert fresh.session_id is not None
    assert resumed.session_id == fresh.session_id

    # (source, wire puzzle_type) -> the exact non-vacuous expected set.
    expected: dict[tuple[int, str | None], list[tuple[str, str]]] = {
        (DrillSource.SR_ITEM, "soft"): [("g1f3", "good"), ("b1c3", "good")],
        (DrillSource.SR_ITEM, "sharp"): [("b1c3", "wrong")],
        (DrillSource.RED_HERRING, "herring"): [
            ("e2e4", "good"),
            ("d2d4", "good"),
            ("g1f3", "good"),
        ],
        # The foreign blunder grades like an SR item on its OWNER's blob: the runner-up is "wrong".
        (DrillSource.FOREIGN_BLUNDER, "sharp"): [(FOREIGN_RUNNER_UP_UCI, "wrong")],
    }
    for composed in (fresh, resumed):
        seen: set[tuple[int, str | None]] = set()
        for puzzle in composed.puzzles:
            row = (
                await db_session.execute(
                    select(DrillSolve).where(
                        DrillSolve.session_id == composed.session_id,
                        DrillSolve.position == puzzle.position,
                    )
                )
            ).scalar_one()
            classification = await train_repository._classify_and_certify_solve(
                db_session, solve=row
            )
            wire = [(m.uci, m.tier) for m in puzzle.server_graded_moves]
            assert wire == [(m.uci, m.tier) for m in classification.graded_moves]
            variant = (row.source, puzzle.puzzle_type)
            assert wire == expected[variant]
            seen.add(variant)
        # Non-vacuous: every source and both SR shapes were composed.
        assert seen == set(expected)


# ---------------------------------------------------------------------------
# Server-graded sharp runner-up and the pure `_resolve_grade` decision.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_solve_grades_sharp_runner_up_server_side(db_session: AsyncSession) -> None:
    """On a sharp SR item the played runner-up `su` is graded by the server
    from the blob's b/s evals, whatever tier the client asserted; the runner-up is
    never shown as also fine (vetted_moves stays empty)."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(
        db_session,
        _USER_ID,
        "sharp-su",
        missed_pv_lines=_SHARP_KEYED_PV_LINES,
        best_move="g1f3",
    )

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="critical",
        played_move="b1c3",  # the sharp blob's `su`
        move_quality="good",  # a wrong client assertion
        now_utc=_NOW,
    )

    assert recorded is not None
    assert recorded.puzzle_type == "sharp"
    assert recorded.move_quality == "wrong"
    assert recorded.correct_move is False
    assert recorded.correct_guess is True
    assert recorded.vetted_moves == []
    assert recorded.graded_es_before == expected_score_for(200, None, "white")
    assert recorded.graded_es_after == expected_score_for(-200, None, "white")
    assert recorded.disagreement is False


@pytest.mark.asyncio
async def test_record_solve_sharp_key_keeps_client_tier(db_session: AsyncSession) -> None:
    """Playing the sharp KEY is not graded by the server (the key is never
    a mistake): the client's tier stands and no graded-ES pair is returned."""
    await ensure_test_user(db_session, _USER_ID)
    drill_session = await _seed_open_session_with_sr_item(
        db_session,
        _USER_ID,
        "sharp-key",
        missed_pv_lines=_SHARP_KEYED_PV_LINES,
        best_move="g1f3",
    )

    recorded = await train_repository.record_solve(
        db_session,
        user_id=_USER_ID,
        session_id=drill_session.id,
        position=0,
        guess="critical",
        played_move="g1f3",  # the key
        move_quality="good",
        now_utc=_NOW,
    )

    assert recorded is not None
    assert recorded.move_quality == "good"
    assert recorded.graded_es_before is None
    assert recorded.graded_es_after is None
    assert recorded.vetted_moves == []


_RECHECK_OK: dict[str, object] = {
    "v": 1,
    "outcome": "confirmed",
    "key_es": 0.6,
    "played_es": 0.62,
    "key_es_recheck": 0.7,
    "played_es_recheck": 0.69,
    "key_depth": 15,
    "played_depth": 16,
    "key_depth_recheck": 18,
    "played_depth_recheck": 20,
}


def _recheck(**overrides: object) -> SolveRecheck:
    return SolveRecheck.model_validate({**_RECHECK_OK, **overrides})


_SU_GRADED = ServerGradedMove(uci="b5c6", tier="wrong", es_before=0.7, es_after=0.3)


def _classification(
    puzzle_type: Literal["sharp", "soft", "herring"] = "sharp",
    *,
    key_uci: str | None = "b5a4",
    runner_up_uci: str | None = "b5c6",
    graded_moves: list[ServerGradedMove] | None = None,
) -> train_repository.SolveClassification:
    return train_repository.SolveClassification(
        puzzle_type=puzzle_type,
        vetted_moves=[],
        key_uci=key_uci,
        runner_up_uci=runner_up_uci,
        graded_moves=graded_moves if graded_moves is not None else [],
    )


@pytest.mark.parametrize(
    "guess,played,tier,classification,recheck",
    [
        pytest.param(
            "critical", "b1c3", "good", _classification(), _recheck(), id="accepted-critical"
        ),
        pytest.param(
            "several", "b1c3", "good", _classification(), _recheck(), id="accepted-several"
        ),
    ],
)
def test_resolve_grade_accepts_a_confirmed_sharp_disagreement(
    guess: Literal["critical", "several"],
    played: str,
    tier: Literal["good", "inaccuracy", "wrong"],
    classification: train_repository.SolveClassification,
    recheck: SolveRecheck,
) -> None:
    """Either guess earns the point, tier good, no graded ES pair."""
    resolved = train_repository._resolve_grade(
        guess=guess,
        played_move=played,
        client_tier=tier,
        classification=classification,
        recheck=recheck,
    )
    assert resolved == train_repository.ResolvedGrade("good", True, True, None, None)


@pytest.mark.parametrize(
    "guess,played,tier,classification,recheck,expected_quality,expected_correct_guess",
    [
        pytest.param(
            "critical",
            "b1c3",
            "good",
            _classification("soft"),
            _recheck(),
            "good",
            False,
            id="live-type-soft",
        ),
        pytest.param(
            "critical",
            "b1c3",
            "good",
            _classification("herring"),
            _recheck(),
            "good",
            False,
            id="live-type-herring",
        ),
        pytest.param(
            "several",
            "b5a4",
            "good",
            _classification(),
            _recheck(),
            "good",
            False,
            id="played-equals-key",
        ),
        pytest.param(
            "several",
            "b5c6",
            "good",
            _classification(graded_moves=[]),
            _recheck(),
            "good",
            False,
            id="played-equals-runner-up-without-graded-entry",
        ),
        pytest.param(
            "several",
            "b1c3",
            "inaccuracy",
            _classification(),
            _recheck(),
            "inaccuracy",
            False,
            id="client-tier-inaccuracy",
        ),
        pytest.param(
            "several",
            "b1c3",
            "wrong",
            _classification(),
            _recheck(),
            "wrong",
            False,
            id="client-tier-wrong",
        ),
        pytest.param(
            "several",
            "b1c3",
            "good",
            _classification(),
            _recheck(outcome="resolved"),
            "good",
            False,
            id="outcome-resolved",
        ),
        pytest.param(
            "several", "b1c3", "good", _classification(), None, "good", False, id="no-recheck"
        ),
        pytest.param(
            "several",
            "b1c3",
            "good",
            _classification(key_uci=None),
            _recheck(),
            "good",
            False,
            id="no-server-key",
        ),
        pytest.param(
            "several",
            "b1c3",
            "good",
            _classification(),
            _recheck(played_es=0.3),
            "good",
            False,
            id="fast-pair-not-good",
        ),
        pytest.param(
            "several",
            "b1c3",
            "good",
            _classification(),
            _recheck(played_es_recheck=0.3),
            "good",
            False,
            id="slow-pair-not-good",
        ),
    ],
)
def test_resolve_grade_rejects_every_failed_sanity_check(
    guess: Literal["critical", "several"],
    played: str,
    tier: Literal["good", "inaccuracy", "wrong"],
    classification: train_repository.SolveClassification,
    recheck: SolveRecheck | None,
    expected_quality: str,
    expected_correct_guess: bool,
) -> None:
    """Sanity-rejected claims grade exactly as without the claim: the client tier and
    the normal server-computed guess verdict, disagreement False."""
    resolved = train_repository._resolve_grade(
        guess=guess,
        played_move=played,
        client_tier=tier,
        classification=classification,
        recheck=recheck,
    )
    assert resolved.disagreement is False
    assert resolved.effective_quality == expected_quality
    assert resolved.correct_guess is expected_correct_guess
    assert resolved.graded_es_before is None
    assert resolved.graded_es_after is None


def test_resolve_grade_server_graded_move_wins_over_a_confirmed_claim() -> None:
    """A played sharp runner-up is graded by the server even when
    the phone claims a confirmed disagreement."""
    resolved = train_repository._resolve_grade(
        guess="critical",
        played_move="b5c6",
        client_tier="good",
        classification=_classification(graded_moves=[_SU_GRADED]),
        recheck=_recheck(),
    )
    assert resolved == train_repository.ResolvedGrade("wrong", True, False, 0.7, 0.3)


def test_resolve_grade_instant_payload_tier() -> None:
    """The instant path POSTs the payload tier. A set member that
    left the live classification (blob changed between composition and solve)
    records the client-asserted tier via path 3 with no graded ES pair; a member
    still in the live set records the live server tier via path 1."""
    dropped = train_repository._resolve_grade(
        guess="several",
        played_move="b1c3",
        client_tier="inaccuracy",
        classification=_classification("soft", key_uci="g1f3", runner_up_uci=None),
        recheck=None,
    )
    assert dropped.effective_quality == "inaccuracy"
    assert dropped.graded_es_before is None
    assert dropped.graded_es_after is None

    live = train_repository._resolve_grade(
        guess="several",
        played_move="b1c3",
        client_tier="inaccuracy",
        classification=_classification(
            "soft",
            key_uci="g1f3",
            runner_up_uci=None,
            graded_moves=[ServerGradedMove(uci="b1c3", tier="good", es_before=0.6, es_after=0.58)],
        ),
        recheck=None,
    )
    assert live.effective_quality == "good"
    assert (live.graded_es_before, live.graded_es_after) == (0.6, 0.58)


# ---------------------------------------------------------------------------
# The first-ever session opens on a sharp puzzle and
# carries a "several" puzzle at puzzle 2 or 3.
# ---------------------------------------------------------------------------

_FIRST_SESSION_SOFT_TYPES: frozenset[str] = frozenset({"soft", "herring"})


def _reconstructed(
    ply: int, source: int = DrillSource.SR_ITEM
) -> train_repository._ReconstructedPuzzle:
    """A lightweight puzzle whose `ply` doubles as its identity in the pure-helper table."""
    return train_repository._ReconstructedPuzzle(
        game_id=ply,
        ply=ply,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        last_move_uci=None,
        side_to_move="white",
        source=source,
        herring_pool_id=None,
    )


_Type = Literal["sharp", "soft", "herring"]


def _order_types(types: list[_Type], seed: str = "fixed") -> tuple[list[int], list[_Type]]:
    """Run `_first_session_order` over puzzles identified 0..n-1; return
    (the resulting identity order, the types in that order)."""
    puzzles = [_reconstructed(i) for i in range(len(types))]
    ordered = train_repository._first_session_order(puzzles, types, random.Random(seed))
    identities = [p.ply for p in ordered]
    return identities, [types[i] for i in identities]


def test_first_session_order_sharp_first_and_several_in_slot_1_or_2() -> None:
    identities, ordered_types = _order_types(["soft", "herring", "sharp", "soft", "soft", "soft"])
    assert ordered_types[0] == "sharp"
    assert ordered_types[1] in _FIRST_SESSION_SOFT_TYPES or ordered_types[2] in (
        _FIRST_SESSION_SOFT_TYPES
    )
    assert sorted(identities) == [0, 1, 2, 3, 4, 5]


def test_first_session_order_no_sharp_keeps_input_order() -> None:
    identities, _ = _order_types(["soft", "soft", "herring", "soft"])
    assert identities == [0, 1, 2, 3]


def test_first_session_order_sharp_without_several_only_moves_the_sharp() -> None:
    identities, _ = _order_types(["sharp", "sharp", "sharp", "sharp"])
    assert identities == [0, 1, 2, 3]


def test_first_session_order_sharp_moves_to_front_preserving_the_rest() -> None:
    identities, _ = _order_types(["soft", "soft", "soft", "sharp", "soft"])
    assert identities == [3, 0, 1, 2, 4]


def test_first_session_order_several_already_in_slot_1_or_2_means_no_swap() -> None:
    identities, _ = _order_types(["sharp", "sharp", "soft", "sharp", "herring"])
    assert identities == [0, 1, 2, 3, 4]


def test_first_session_order_swaps_a_several_into_slot_1_or_2() -> None:
    seen_slots: set[int] = set()
    for seed in range(40):
        identities, ordered_types = _order_types(
            ["sharp", "sharp", "sharp", "sharp", "soft"], seed=str(seed)
        )
        assert ordered_types[0] == "sharp"
        slot = identities.index(4)
        assert slot in (1, 2)
        seen_slots.add(slot)
    assert seen_slots == {1, 2}


@pytest.mark.parametrize("only_type", ["sharp", "soft", "herring"])
def test_first_session_order_single_puzzle_never_raises(only_type: _Type) -> None:
    identities, _ = _order_types([only_type])
    assert identities == [0]


def test_first_session_order_two_puzzles_put_the_sharp_first() -> None:
    identities, ordered_types = _order_types(["soft", "sharp"])
    assert identities == [1, 0]
    assert ordered_types == ["sharp", "soft"]
    identities, _ = _order_types(["herring", "soft"])
    assert identities == [0, 1]


def test_first_session_order_is_deterministic_for_the_same_seed() -> None:
    types: list[_Type] = ["sharp", "sharp", "sharp", "soft", "herring", "sharp"]
    assert _order_types(types, seed="day-1") == _order_types(types, seed="day-1")


class _FirstSessionSpy:
    """Records every `_first_session_order` call and delegates to the real one."""

    def __init__(self) -> None:
        self.calls: list[
            tuple[
                list[train_repository._ReconstructedPuzzle],
                list[train_repository._ReconstructedPuzzle],
            ]
        ] = []
        self._real = train_repository._first_session_order

    def __call__(
        self,
        puzzles: Sequence[train_repository._ReconstructedPuzzle],
        types: Sequence[Literal["sharp", "soft", "herring"]],
        rng: random.Random,
        tiers: Sequence[FirstPuzzleTier] | None = None,
    ) -> list[train_repository._ReconstructedPuzzle]:
        result = self._real(puzzles, types, rng, tiers)
        self.calls.append((list(puzzles), result))
        return result


def _install_first_session_spy(monkeypatch: pytest.MonkeyPatch) -> _FirstSessionSpy:
    spy = _FirstSessionSpy()
    monkeypatch.setattr(train_repository, "_first_session_order", spy)
    return spy


async def _set_session_size(db_session: AsyncSession, n: int) -> None:
    await train_repository.upsert_settings(
        db_session,
        user_id=_USER_ID,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=n,
        reminder_enabled=False,
        reminder_hour=18,
        reminder_intent_at=None,
        now_utc=_NOW,
    )


async def _seed_first_session_material(
    db_session: AsyncSession, *, sharp_sr: int, soft_sr: int, herrings: int
) -> None:
    for i in range(sharp_sr):
        await _seed_flaw_game(
            db_session, _USER_ID, f"fs-sharp-{i}", missed_pv_lines=_SHARP_KEYED_PV_LINES
        )
    for i in range(soft_sr):
        await _seed_flaw_game(
            db_session, _USER_ID, f"fs-soft-{i}", missed_pv_lines=_SOFT_KEYED_PV_LINES
        )
    for i in range(herrings):
        await _seed_herring_pool_row(db_session, _USER_ID, f"fs-herring-{i}")


@pytest.mark.asyncio
async def test_first_session_opens_on_sharp_and_several_in_slot_1_or_2(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tracer: the spy proves the stage is wired between assembly and
    materialization regardless of how the shuffle happened to fall."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_first_session_material(db_session, sharp_sr=1, soft_sr=4, herrings=2)
    spy = _install_first_session_spy(monkeypatch)

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert len(spy.calls) == 1
    assert composed.puzzle_count == 6
    types = [p.puzzle_type for p in composed.puzzles]
    assert types[0] == "sharp"
    assert types[1] in _FIRST_SESSION_SOFT_TYPES or types[2] in _FIRST_SESSION_SOFT_TYPES
    # Positions are the frozen order: the served order IS the materialized order.
    assert [p.position for p in composed.puzzles] == list(range(6))


@pytest.mark.asyncio
async def test_first_session_order_is_reproducible_for_the_same_user_and_day(
    db_session: AsyncSession,
) -> None:
    """The stage is a pure function of (user, day, assembled items), so
    re-running it on the same assembly yields the same order."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_first_session_material(db_session, sharp_sr=1, soft_sr=4, herrings=2)
    items = await train_repository._assemble_session_items(
        db_session, user_id=_USER_ID, today=_TODAY, n=6, reveal_tour_stage=0
    )

    first = await train_repository._order_first_ever_session(
        db_session, user_id=_USER_ID, today=_TODAY, items=items
    )
    second = await train_repository._order_first_ever_session(
        db_session, user_id=_USER_ID, today=_TODAY, items=items
    )

    assert first.reconstructed == second.reconstructed
    assert first.reconstructed != items.reconstructed or items.reconstructed[0].ply == 2


@pytest.mark.asyncio
async def test_first_session_gate_blocks_an_expired_earlier_session(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An earlier drill_sessions row of status expired disables the reorder."""
    await ensure_test_user(db_session, _USER_ID)
    old = await _seed_open_session_dated(
        db_session, _USER_ID, "fs-expired", session_date=_TODAY - datetime.timedelta(days=10)
    )
    await _seed_first_session_material(db_session, sharp_sr=1, soft_sr=4, herrings=2)
    spy = _install_first_session_spy(monkeypatch)

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.session_id is not None and composed.session_id != old.id
    status = (
        await db_session.execute(select(DrillSession.status).where(DrillSession.id == old.id))
    ).scalar_one()
    assert status == "expired"
    assert spy.calls == []


@pytest.mark.asyncio
async def test_first_session_gate_blocks_an_earlier_completed_session(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An earlier completed session outside today's window disables the reorder."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_completed_session(db_session, _USER_ID, _TODAY - datetime.timedelta(days=10))
    await _seed_first_session_material(db_session, sharp_sr=1, soft_sr=4, herrings=2)
    spy = _install_first_session_spy(monkeypatch)

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.session_id is not None
    assert spy.calls == []


@pytest.mark.asyncio
@pytest.mark.usefixtures("real_foreign_draw")
async def test_first_session_resized_untouched_session_is_recomposed_with_the_reorder(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A first session discarded as untouched-and-resized still counts as
    first-ever, because the discard DELETE runs before the check."""
    # Sharp foreign blunders make a sharp puzzle available at every session size.
    await _seed_foreign_blunders(db_session, 10, missed_pv_lines=FOREIGN_SHARP_PV_LINES)
    await _set_session_size(db_session, 6)
    await _seed_first_session_material(db_session, sharp_sr=0, soft_sr=2, herrings=1)
    spy = _install_first_session_spy(monkeypatch)

    first = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )
    assert first.puzzle_count == 6
    assert len(spy.calls) == 1
    assert first.puzzles[0].puzzle_type == "sharp"

    await _set_session_size(db_session, 7)
    second = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert second.session_id != first.session_id
    assert second.puzzle_count == 7
    assert len(spy.calls) == 2
    assert second.puzzles[0].puzzle_type == "sharp"


@pytest.mark.asyncio
async def test_first_session_without_sharp_or_several_slots_keeps_the_shuffled_order(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only soft SR items and an empty sharp set: no sharp to promote and slots 1-2
    already hold several puzzles, so the spy returns exactly what it received."""
    await ensure_test_user(db_session, _USER_ID)
    await _seed_first_session_material(db_session, sharp_sr=0, soft_sr=6, herrings=0)
    spy = _install_first_session_spy(monkeypatch)

    composed = await train_repository.compose_and_materialize_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert composed.puzzle_count == 6
    assert len(spy.calls) == 1
    received, returned = spy.calls[0]
    assert returned == received


# ---------------------------------------------------------------------------
# get_archive_page: the mastered / parked puzzle list
# ---------------------------------------------------------------------------

_ARCHIVE_T0 = datetime.datetime(2026, 2, 1, 9, 0, tzinfo=datetime.timezone.utc)


def _archive_day(days: int) -> datetime.datetime:
    """A solve instant `days` after the fixed base, so tests read as an ordering."""
    return _ARCHIVE_T0 + datetime.timedelta(days=days)


async def _add_archive_item(
    db_session: AsyncSession,
    user_id: int,
    game_id: int,
    ply: int = 2,
    *,
    status: DrillStatus = DrillStatus.MASTERED,
    fail_count: int = 0,
) -> None:
    db_session.add(
        DrillItem(
            user_id=user_id,
            game_id=game_id,
            ply=ply,
            status=int(status),
            streak=0,
            due_date=_TODAY,
            fail_count=fail_count,
            ever_correct=(status == DrillStatus.MASTERED),
        )
    )
    await db_session.flush()


async def _add_archive_solve(
    db_session: AsyncSession,
    solver_id: int,
    game_id: int,
    ply: int,
    *,
    source: DrillSource = DrillSource.SR_ITEM,
    solved_at: datetime.datetime | None,
) -> None:
    """Insert one drill_solves row in its OWN session.

    One session per solve because `uq_drill_solves_session_puzzle` is unique on
    (session_id, game_id, ply), and a puzzle needs several solves in these tests.
    """
    drill_session = DrillSession(
        user_id=solver_id,
        session_date=_TODAY,
        status="completed",
        puzzle_count=1,
        expires_on=_TODAY + datetime.timedelta(days=7),
    )
    db_session.add(drill_session)
    await db_session.flush()
    db_session.add(
        DrillSolve(
            session_id=drill_session.id,
            position=0,
            user_id=solver_id,
            game_id=game_id,
            ply=ply,
            source=int(source),
            solved_at=solved_at,
        )
    )
    await db_session.flush()


async def _archive_rows(
    db_session: AsyncSession,
    *,
    list_name: Literal["mastered", "parked"] = "mastered",
    limit: int = 50,
    offset: int = 0,
) -> train_repository.ArchivePage:
    return await train_repository.get_archive_page(
        db_session, user_id=_USER_ID, list_name=list_name, limit=limit, offset=offset
    )


@pytest.mark.asyncio
async def test_archive_orders_by_latest_solve_newest_first(db_session: AsyncSession) -> None:
    """An item with solves on two dates reports the LATER one and sorts by it.

    Item A has solves on day 1 and day 3 while B has day 2: sorting by the earliest
    (or any arbitrary) solve would put B first, sorting by the latest puts A first.
    """
    await ensure_test_user(db_session, _USER_ID)
    game_a = await _seed_flaw_game(db_session, _USER_ID, "arch-order-a")
    game_b = await _seed_flaw_game(db_session, _USER_ID, "arch-order-b")
    game_c = await _seed_flaw_game(db_session, _USER_ID, "arch-order-c")
    for game_id in (game_a, game_b, game_c):
        await _add_archive_item(db_session, _USER_ID, game_id)
    await _add_archive_solve(db_session, _USER_ID, game_a, 2, solved_at=_archive_day(1))
    await _add_archive_solve(db_session, _USER_ID, game_a, 2, solved_at=_archive_day(3))
    await _add_archive_solve(db_session, _USER_ID, game_b, 2, solved_at=_archive_day(2))
    await _add_archive_solve(db_session, _USER_ID, game_c, 2, solved_at=_archive_day(0))

    page = await _archive_rows(db_session)

    assert [row.game_id for row in page.rows] == [game_a, game_b, game_c]
    assert page.rows[0].last_solved_at == _archive_day(3)
    assert page.total == 3


@pytest.mark.asyncio
async def test_archive_tiebreak_is_stable_across_pages(db_session: AsyncSession) -> None:
    """Equal solve dates order by game_id DESC then ply DESC, and one-row pages
    cover every item exactly once."""
    await ensure_test_user(db_session, _USER_ID)
    game_low = await _seed_flaw_game(db_session, _USER_ID, "arch-tie-low")
    game_high = await _seed_flaw_game(db_session, _USER_ID, "arch-tie-high")
    assert game_high > game_low
    keys = [(game_low, 2), (game_high, 2), (game_high, 4)]
    for game_id, ply in keys:
        await _add_archive_item(db_session, _USER_ID, game_id, ply)
        await _add_archive_solve(db_session, _USER_ID, game_id, ply, solved_at=_archive_day(1))

    full = await _archive_rows(db_session)
    expected = [(game_high, 4), (game_high, 2), (game_low, 2)]
    assert [(row.game_id, row.ply) for row in full.rows] == expected

    paged: list[tuple[int, int]] = []
    for offset in range(3):
        one = await _archive_rows(db_session, limit=1, offset=offset)
        assert one.total == 3
        paged.extend((row.game_id, row.ply) for row in one.rows)
    assert paged == expected


@pytest.mark.asyncio
async def test_archive_ignores_herring_filler_and_other_user_solves(
    db_session: AsyncSession,
) -> None:
    """Only THIS user's SR_ITEM solves feed the date and the order.

    A later RED_HERRING solve on the same (game_id, ply), and another user's later
    SR solve on the same (game_id, ply), must change neither.
    """
    await ensure_test_user(db_session, _USER_ID)
    await ensure_test_user(db_session, _OTHER_USER_ID)
    game_a = await _seed_flaw_game(db_session, _USER_ID, "arch-src-a")
    game_b = await _seed_flaw_game(db_session, _USER_ID, "arch-src-b")
    await _add_archive_item(db_session, _USER_ID, game_a)
    await _add_archive_item(db_session, _USER_ID, game_b)
    await _add_archive_solve(db_session, _USER_ID, game_a, 2, solved_at=_archive_day(1))
    await _add_archive_solve(db_session, _USER_ID, game_b, 2, solved_at=_archive_day(3))
    # Both are later than B's real solve, so a leak would put A first.
    await _add_archive_solve(
        db_session, _USER_ID, game_a, 2, source=DrillSource.RED_HERRING, solved_at=_archive_day(5)
    )
    await _add_archive_solve(db_session, _OTHER_USER_ID, game_a, 2, solved_at=_archive_day(6))

    page = await _archive_rows(db_session)

    assert [row.game_id for row in page.rows] == [game_b, game_a]
    assert page.rows[1].last_solved_at == _archive_day(1)


@pytest.mark.asyncio
async def test_archive_keeps_item_without_game_flaw_row(db_session: AsyncSession) -> None:
    """D-14: a puzzle whose game_flaws row was evicted is still listed, and the
    total still equals the toggle count."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "arch-evicted")
    await _add_archive_item(db_session, _USER_ID, game_id, status=DrillStatus.PARKED)
    await _add_archive_solve(db_session, _USER_ID, game_id, 2, solved_at=_archive_day(1))
    await db_session.execute(delete(GameFlaw).where(GameFlaw.game_id == game_id, GameFlaw.ply == 2))
    await db_session.flush()

    page = await _archive_rows(db_session, list_name="parked")

    assert [(row.game_id, row.ply) for row in page.rows] == [(game_id, 2)]
    assert page.rows[0].fen_after is not None
    assert page.total == await train_repository._count_drill_items_by_status(
        db_session, user_id=_USER_ID, status=DrillStatus.PARKED
    )


@pytest.mark.asyncio
async def test_archive_corrupt_pgn_keeps_row_with_null_fen(db_session: AsyncSession) -> None:
    """An unreplayable PGN keeps the row with a null position, so the list length
    still equals the total (dropping it would drift the page math)."""
    await ensure_test_user(db_session, _USER_ID)
    good_game = await _seed_flaw_game(db_session, _USER_ID, "arch-corrupt-good")
    bad_game = await _seed_flaw_game(db_session, _USER_ID, "arch-corrupt-bad")
    await _add_archive_item(db_session, _USER_ID, good_game)
    await _add_archive_item(db_session, _USER_ID, bad_game)
    await _add_archive_solve(db_session, _USER_ID, good_game, 2, solved_at=_archive_day(1))
    await _add_archive_solve(db_session, _USER_ID, bad_game, 2, solved_at=_archive_day(2))
    await db_session.execute(update(Game).where(Game.id == bad_game).values(pgn="not a pgn"))
    await db_session.flush()

    page = await _archive_rows(db_session)

    assert len(page.rows) == page.total == 2
    bad = page.rows[0]
    assert bad.game_id == bad_game
    assert bad.fen_after is None
    assert bad.played_move_uci is None
    assert bad.played_move_san is None
    assert page.rows[1].fen_after is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("severity_int", "expected"), [(1, "mistake"), (2, "blunder")], ids=["mistake", "blunder"]
)
async def test_archive_reports_the_played_move_and_severity(
    db_session: AsyncSession, severity_int: int, expected: str
) -> None:
    """The move comes from the PGN at the puzzle's own ply, not the arriving move,
    the board is the one after it, and the severity comes from its flaw row."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "arch-played")
    await _add_archive_item(db_session, _USER_ID, game_id)
    await db_session.execute(
        update(GameFlaw)
        .where(GameFlaw.game_id == game_id, GameFlaw.ply == 2)
        .values(severity=severity_int)
    )
    await db_session.flush()

    page = await _archive_rows(db_session)

    row = page.rows[0]
    assert row.fen_after == _ARCHIVE_FEN_AFTER_NF3
    assert row.played_move_uci == "g1f3"
    assert row.played_move_san == "Nf3"
    assert row.severity == expected


#: `_PGN` after 1. e4 e5 2. Nf3: the board after the ply-2 puzzle's played move.
_ARCHIVE_FEN_AFTER_NF3 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2"

#: A pre-move eval past the decided-lost line for White (MATE_LADDER_LOPSIDED_CP).
_DECIDED_LOST_CP = -5000


async def _add_archive_position(
    db_session: AsyncSession,
    game_id: int,
    ply: int,
    *,
    best_move: str | None = None,
    pv: str | None = None,
) -> None:
    """One game_positions row holding an engine move and/or line (hashes are filler)."""
    db_session.add(
        GamePosition(
            user_id=_USER_ID,
            game_id=game_id,
            ply=ply,
            full_hash=4_000_000 + game_id * 100 + ply,
            white_hash=5_000_000 + game_id * 100 + ply,
            black_hash=6_000_000 + game_id * 100 + ply,
            best_move=best_move,
            pv=pv,
        )
    )
    await db_session.flush()


async def _set_archive_tactics(
    db_session: AsyncSession,
    game_id: int,
    *,
    allowed: tuple[int, int, int] | None = None,
    missed: tuple[int, int, int] | None = None,
) -> None:
    """Set the flaw row's tactic slots as (motif int, confidence, stored depth)."""
    values: dict[str, int] = {}
    for kind, slot in (("allowed", allowed), ("missed", missed)):
        if slot is None:
            continue
        motif, confidence, depth = slot
        values[f"{kind}_tactic_motif"] = motif
        values[f"{kind}_tactic_confidence"] = confidence
        values[f"{kind}_tactic_depth"] = depth
    await db_session.execute(
        update(GameFlaw).where(GameFlaw.game_id == game_id, GameFlaw.ply == 2).values(**values)
    )
    await db_session.flush()


@pytest.mark.asyncio
async def test_archive_carries_the_flaw_card_board(db_session: AsyncSession) -> None:
    """Phase 279 AC-1: best move from the row at ply, reply from the row at ply + 1,
    both tactic slots with their stored depths (fork = 1, pin = 3)."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "arch-board")
    await _add_archive_item(db_session, _USER_ID, game_id)
    await _add_archive_position(db_session, game_id, 2, best_move="d2d4")
    await _add_archive_position(db_session, game_id, 3, best_move="b8c6", pv="g8f6 b1c3")
    await _set_archive_tactics(db_session, game_id, allowed=(1, 90, 0), missed=(3, 80, 2))

    row = (await _archive_rows(db_session)).rows[0]

    assert row.fen_after == _ARCHIVE_FEN_AFTER_NF3
    assert row.best_move == "d2d4"
    # best_move wins over the line's first move, as on the Flaw card.
    assert row.reply_move == "b8c6"
    assert (row.allowed_tactic_motif, row.allowed_tactic_depth) == ("fork", 0)
    assert (row.missed_tactic_motif, row.missed_tactic_depth) == ("pin", 2)


@pytest.mark.asyncio
async def test_archive_reply_falls_back_to_the_stored_line(db_session: AsyncSession) -> None:
    """The shared reply rule: without best_move at ply + 1 the line's first move answers,
    and without the row nothing does."""
    await ensure_test_user(db_session, _USER_ID)
    with_line = await _seed_flaw_game(db_session, _USER_ID, "arch-reply-pv")
    without_row = await _seed_flaw_game(db_session, _USER_ID, "arch-reply-none")
    for game_id in (with_line, without_row):
        await _add_archive_item(db_session, _USER_ID, game_id)
    await _add_archive_position(db_session, with_line, 3, pv="g8f6 b1c3")

    rows = {row.game_id: row for row in (await _archive_rows(db_session)).rows}

    assert rows[with_line].reply_move == "g8f6"
    assert rows[without_row].reply_move is None
    assert rows[without_row].best_move is None


@pytest.mark.asyncio
async def test_archive_tactic_slots_pass_the_display_gate(db_session: AsyncSession) -> None:
    """Phase 279 AC-2: a slot under the confidence floor is null, and a flaw whose
    pre-move position was already decided lost shows no tactic at all."""
    await ensure_test_user(db_session, _USER_ID)
    low_confidence = await _seed_flaw_game(db_session, _USER_ID, "arch-gate-conf")
    decided_lost = await _seed_flaw_game(
        db_session, _USER_ID, "arch-gate-lost", prior_eval_cp=_DECIDED_LOST_CP
    )
    for game_id in (low_confidence, decided_lost):
        await _add_archive_item(db_session, _USER_ID, game_id)
    await _set_archive_tactics(db_session, low_confidence, allowed=(1, 10, 0), missed=(3, 80, 2))
    await _set_archive_tactics(db_session, decided_lost, allowed=(1, 90, 0), missed=(3, 80, 2))

    rows = {row.game_id: row for row in (await _archive_rows(db_session)).rows}

    assert rows[low_confidence].allowed_tactic_motif is None
    assert rows[low_confidence].allowed_tactic_depth is None
    assert rows[low_confidence].missed_tactic_motif == "pin"
    lost = rows[decided_lost]
    assert (lost.allowed_tactic_motif, lost.missed_tactic_motif) == (None, None)


@pytest.mark.asyncio
async def test_archive_evicted_puzzle_keeps_its_board_without_tactics(
    db_session: AsyncSession,
) -> None:
    """With its flaw row gone the item keeps the post-move board and the engine moves
    (they live on game_positions), but carries no tactic slot."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "arch-evicted-board")
    await _add_archive_item(db_session, _USER_ID, game_id)
    await _set_archive_tactics(db_session, game_id, allowed=(1, 90, 0))
    await _add_archive_position(db_session, game_id, 3, best_move="b8c6")
    await db_session.execute(delete(GameFlaw).where(GameFlaw.game_id == game_id))
    await db_session.flush()

    row = (await _archive_rows(db_session)).rows[0]

    assert row.severity is None
    assert row.fen_after == _ARCHIVE_FEN_AFTER_NF3
    assert row.reply_move == "b8c6"
    assert (row.allowed_tactic_motif, row.allowed_tactic_depth) == (None, None)


#: `_PGN`'s 4. Ba4 (ply 6) lets 4...b5 win the bishop: this stored refutation at ply 7 is a
#: two-point swing, the "allowed material" type line (the Train reveal's fixture).
_ARCHIVE_FACEPALM_PLY = 6
_ARCHIVE_REFUTATION_PV = "b7b5 b1c3 b5a4 c3a4 g8f6 d2d3 f8e7 e1g1"
#: `game_flaws.severity` values (game_flaws is mistakes and blunders only).
_MISTAKE_SEVERITY_INT = 1
_BLUNDER_SEVERITY_INT = 2
#: A facepalm score above the 70% cut, seeded as facts (readers never read the stored score).
_ARCHIVE_FACEPALM_TARGET = 0.8


async def _seed_scored_archive_flaw(
    db_session: AsyncSession, label: str, *, severity: int, target: float | None
) -> int:
    """A mastered puzzle at ply 6 whose flaw row carries facepalm facts and a stored refutation."""
    game_id = await _seed_flaw_game(db_session, _USER_ID, label, ply=_ARCHIVE_FACEPALM_PLY)
    await _add_archive_item(db_session, _USER_ID, game_id, _ARCHIVE_FACEPALM_PLY)
    facts = facepalm_fact_columns(
        target, lam=FACEPALM_LIBRARY_LAMBDA, facepalm_type="allowed_loss" if target else None
    )
    await db_session.execute(
        update(GameFlaw)
        .where(GameFlaw.game_id == game_id, GameFlaw.ply == _ARCHIVE_FACEPALM_PLY)
        .values(severity=severity, **facts)
    )
    await _add_archive_position(db_session, game_id, _ARCHIVE_FACEPALM_PLY, best_move="a4b3")
    await _add_archive_position(
        db_session, game_id, _ARCHIVE_FACEPALM_PLY + 1, pv=_ARCHIVE_REFUTATION_PV
    )
    return game_id


@pytest.mark.asyncio
async def test_archive_scored_blunder_carries_its_facepalm_badge(db_session: AsyncSession) -> None:
    """The Flaw card's "???" inputs: the library-lambda score of the stored facts, its type and
    the type line replayed from the stored refutation. A mistake and an unscored blunder carry
    none of the three."""
    await ensure_test_user(db_session, _USER_ID)
    blunder = _BLUNDER_SEVERITY_INT
    scored = await _seed_scored_archive_flaw(
        db_session, "arch-fp-scored", severity=blunder, target=_ARCHIVE_FACEPALM_TARGET
    )
    mistake = await _seed_scored_archive_flaw(
        db_session,
        "arch-fp-mistake",
        severity=_MISTAKE_SEVERITY_INT,
        target=_ARCHIVE_FACEPALM_TARGET,
    )
    unscored = await _seed_scored_archive_flaw(
        db_session, "arch-fp-unscored", severity=blunder, target=None
    )

    rows = {row.game_id: row for row in (await _archive_rows(db_session)).rows}

    row = rows[scored]
    assert row.facepalm_score == pytest.approx(
        _ARCHIVE_FACEPALM_TARGET, abs=SEED_FACEPALM_TOLERANCE
    )
    assert row.facepalm_type == "allowed_loss"
    assert row.type_line == "allowed_material"
    for game_id in (mistake, unscored):
        other = rows[game_id]
        assert (other.facepalm_score, other.facepalm_type, other.type_line) == (None, None, None)


@pytest.mark.asyncio
async def test_archive_evicted_puzzle_stays_listed_with_null_severity(
    db_session: AsyncSession,
) -> None:
    """D-14: with its flaw row gone the puzzle is still listed, and severity is null."""
    await ensure_test_user(db_session, _USER_ID)
    game_id = await _seed_flaw_game(db_session, _USER_ID, "arch-evicted")
    await _add_archive_item(db_session, _USER_ID, game_id)
    await db_session.execute(delete(GameFlaw).where(GameFlaw.game_id == game_id))
    await db_session.flush()

    page = await _archive_rows(db_session)

    assert page.total == len(page.rows) == 1
    assert page.rows[0].severity is None


@pytest.mark.asyncio
async def test_archive_item_without_solve_sorts_last(db_session: AsyncSession) -> None:
    """An item with no solve row, or only an unattempted one, sorts last with a
    null date."""
    await ensure_test_user(db_session, _USER_ID)
    game_solved = await _seed_flaw_game(db_session, _USER_ID, "arch-null-solved")
    game_none = await _seed_flaw_game(db_session, _USER_ID, "arch-null-none")
    game_unattempted = await _seed_flaw_game(db_session, _USER_ID, "arch-null-unattempted")
    for game_id in (game_solved, game_none, game_unattempted):
        await _add_archive_item(db_session, _USER_ID, game_id)
    await _add_archive_solve(db_session, _USER_ID, game_solved, 2, solved_at=_archive_day(1))
    await _add_archive_solve(db_session, _USER_ID, game_unattempted, 2, solved_at=None)

    page = await _archive_rows(db_session)

    assert page.rows[0].game_id == game_solved
    # Both undated items follow, tiebroken by game_id DESC.
    assert [row.game_id for row in page.rows[1:]] == sorted(
        [game_none, game_unattempted], reverse=True
    )
    assert all(row.last_solved_at is None for row in page.rows[1:])


@pytest.mark.asyncio
async def test_archive_excludes_active_and_other_users_items(db_session: AsyncSession) -> None:
    """ACTIVE puzzles never appear, nor does another user's mastered puzzle; each
    list shows only its own status."""
    await ensure_test_user(db_session, _USER_ID)
    await ensure_test_user(db_session, _OTHER_USER_ID)
    mine_mastered = await _seed_flaw_game(db_session, _USER_ID, "arch-excl-mastered")
    mine_parked = await _seed_flaw_game(db_session, _USER_ID, "arch-excl-parked")
    mine_active = await _seed_flaw_game(db_session, _USER_ID, "arch-excl-active")
    other_mastered = await _seed_flaw_game(db_session, _OTHER_USER_ID, "arch-excl-other")
    await _add_archive_item(db_session, _USER_ID, mine_mastered)
    await _add_archive_item(db_session, _USER_ID, mine_parked, status=DrillStatus.PARKED)
    await _add_archive_item(db_session, _USER_ID, mine_active, status=DrillStatus.ACTIVE)
    await _add_archive_item(db_session, _OTHER_USER_ID, other_mastered)

    mastered = await _archive_rows(db_session)
    parked = await _archive_rows(db_session, list_name="parked")

    assert [row.game_id for row in mastered.rows] == [mine_mastered]
    assert mastered.total == 1
    assert [row.game_id for row in parked.rows] == [mine_parked]
    assert parked.total == 1


# ---------------------------------------------------------------------------
# read_current_session (Phase 269)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_read_current_session_expired_open_session_is_absent_and_not_flipped(
    db_session: AsyncSession,
) -> None:
    """AC-3: an expired open session reads as None and the read never flips it to expired."""
    await ensure_test_user(db_session, _USER_ID)
    await train_repository.get_or_create_settings(db_session, user_id=_USER_ID)
    drill_session = await _seed_open_session_with_solves(
        db_session,
        _USER_ID,
        "current-expired",
        puzzle_count=3,
        solved_count=0,
        expires_on=_TODAY,  # today >= expires_on -> expired
    )

    current = await train_repository.read_current_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert current.composed is None
    row = (
        await db_session.execute(select(DrillSession).where(DrillSession.id == drill_session.id))
    ).scalar_one()
    assert row.status == "open"


@pytest.mark.asyncio
async def test_read_current_session_without_settings_writes_nothing(
    db_session: AsyncSession,
) -> None:
    """AC-1: a user with no settings row gets None and no settings row is created."""
    await ensure_test_user(db_session, _USER_ID)

    current = await train_repository.read_current_session(
        db_session, user_id=_USER_ID, now_utc=_NOW
    )

    assert current.composed is None
    assert await train_repository.get_settings(db_session, user_id=_USER_ID) is None
