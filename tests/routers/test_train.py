"""Integration tests for the Train router.

Coverage:
- test_compose_session_serves_own_blunder : a qualifying own blunder is served as
                                             one puzzle, 200, full 6-field FEN
- test_opponent_flaw_excluded             : an opponent-side flaw never enters the pool
- test_null_blob_excluded                 : a blunder with no missed_pv_lines blob is excluded
- test_empty_blob_excluded                : a non-NULL EMPTY
                                             missed_pv_lines (`[]`, the un-fillable
                                             sentinel) is excluded, same as a NULL blob
- test_below_winnability_floor_excluded   : a hopeless pre-flaw position is excluded
- test_guest_composes_session_200         : a guest composes a
                                             foreign-blunder session like any zero-game
                                             account, 200
- test_401_unauthenticated                : no auth token returns 401
- test_pre_attempt_payload_shape          : the puzzle dict's key set is exactly the documented wire set
- test_drill_items_fk_targets             : drill_items' FK referenced-table set is {users, games}
- test_compose_twice_returns_same_session_id      : resume over real HTTP
- test_concurrent_compose_yields_one_open_session : uq_drill_sessions_user_open holds
                                             under two simultaneous requests

Dev clock override (app/core/dev_clock.py) — unit coverage in tests/test_dev_clock.py:
- test_dev_clock_header_shifts_composition_in_development : the shifted instant reaches
                                             composition's expiry/session_date logic
- test_dev_clock_header_ignored_outside_development : the fail-closed gate — a forged
                                             header cannot shift a real deployment's calendar

Payload additions (last_move_uci):
- test_last_move_uci_matches_pgn_at_ply_minus_one : last_move_uci is the game's own
                                             PGN half-move at ply-1
- test_ply_zero_puzzle_serialises_last_move_uci_as_null : ply=0 -> null, not "" or a
                                             fabricated move

best_move/best_move_san/pv are not part of the reveal:
- test_reveal_key_set_excludes_stored_answer_key_fields : the exact response key
                                             set is the standing assertion that no
                                             stored engine line/eval creeps back in

Solve/reveal/settings:
- test_solve_records_and_advances_streak / test_solve_masters_item_at_two /
  test_solve_wrong_resets_streak_and_counts_fail / test_solve_parks_item_at_three_never_correct :
      the interval ladder advances exactly per app.services.train_scheduler.apply_result
- test_solve_due_date_ignores_sparse_weekday_mask : due dates are exact +10 / +4 day
      offsets from the solve day, never snapped to a scheduled weekday (Phase 244 D-02)
- test_solve_herring_touches_no_drill_item : a red herring carries no SR bookkeeping
- test_correct_guess_computed_server_side  : the guess verdict is server-computed, never
                                              client-asserted (parametrized 2 guesses x 2 types)
- test_solve_is_idempotent_per_position / test_concurrent_solve_advances_streak_once :
      the claiming UPDATE's solved_at IS NULL guard is the whole concurrency story
- test_solve_foreign_session_404 / test_solve_unknown_position_404 : IDOR guard
- test_last_solve_completes_session : session_complete flips once every puzzle is recorded
- test_reveal_409_before_attempt / test_reveal_200_after_attempt /
  test_reveal_herring_reports_herring_type / test_reveal_foreign_session_404 /
  test_reveal_unknown_position_404 / test_reveal_has_tactic_lines_flag :
      the reveal gate and its tactic-lines-pointer fields
- test_get_settings_creates_defaults_on_first_touch / test_get_settings_is_idempotent /
  test_put_settings_persists_and_round_trips / test_put_settings_rejects_bad_timezone_422 /
  test_put_settings_rejects_out_of_range_mask_422 / test_guest_settings_round_trip_200 /
  test_session_size_follows_settings : the settings surface

reminder_enabled/reminder_hour on GET/PUT /train/settings:
- test_get_settings_creates_defaults_on_first_touch (extended) : first-touch
  reminder_enabled/reminder_hour defaults (False/18)
- test_put_settings_persists_and_round_trips (extended) : reminder fields
  round-trip through PUT then GET
- test_put_settings_rejects_out_of_range_reminder_hour_422 : reminder_hour
  outside [0, 23] is rejected 422 on both boundaries
- test_guest_settings_round_trip_200 : the guest gate is gone —
  a guest may set reminder_enabled=True on the settings row, but the
  reminder fan-out itself still excludes guests (train_reminder_repository.py)

reminder_intent_at on GET/PUT /train/settings:
- test_put_settings_writes_and_round_trips_reminder_intent_at : a PUT'd
  instant round-trips through the next GET exactly
- test_put_settings_rejects_missing_reminder_intent_at_422 : a body omitting
  the key 422s (full-replace loud-failure semantics)
- test_put_settings_clears_reminder_intent_at : an explicit null PUT after a
  non-null PUT reads back null

GET /train/progress:
- test_progress_returns_200_with_every_field : an authenticated non-guest
                                                      account gets a full payload
- test_guest_progress_200                          : a guest
                                                      gets the same full payload, 200

Server-vetted moves +
key-move grading on the solve response:
- test_solve_response_key_set_is_exactly_the_wire_contract : EQUALITY key-set
  assertion for the solve body (the nine base fields plus
  vetted_moves/graded_es_before/graded_es_after) — a future widening fails loudly
- test_solve_key_move_override_at_http_boundary : a deliberately-wrong client
  tier for the certified key move loses to the server at the HTTP boundary
  (server tier, one-entry vetted_moves, non-null graded ES)
- test_vetted_move_material_absent_from_request_and_pre_attempt_schemas :
  the request body and pre-attempt payload stay free of key material in both
  directions (schema-level, beside the other field assertions)
- test_reveal_key_set_excludes_stored_answer_key_fields (extended) : the
  reveal body's key set stays byte-identical to its nine base fields —
  no vetted-move material moves through the reveal GET (so the 409 race stays moot)

POST /train/onboarding/{step} + GET/PUT /train/settings extension:
- test_get_settings_creates_defaults_on_first_touch (extended) : the three
  onboarding-seen fields default to None (no backfill)
- test_put_settings_persists_and_round_trips (extended) : the three fields
  appear on the PUT response body, still None
- test_guest_onboarding_stamp_200 : a guest gets
  200 on the stamp endpoint, no guest gate
- test_zero_game_guest_foreign_session_end_to_end : a zero-game guest composes, solves to streak 1, and round-trips
  the weekday cadence, all over HTTP in one test
- test_onboarding_unknown_step_422_no_db_write : an unrecognized step name
  422s via FastAPI's Literal path-param validation, no DB write
- test_onboarding_stamps_matching_column_others_stay_null : a valid POST
  sets exactly the matching column
- test_onboarding_replay_leaves_first_timestamp_unchanged : first-write-wins
- test_onboarding_each_step_writes_only_its_own_column : all three steps,
  independently
- test_get_settings_exposes_all_three_onboarding_timestamps
- test_put_settings_cannot_smuggle_onboarding_seen_timestamp : the
  write schema cannot smuggle a server-owned field
- test_onboarding_stamp_scoped_to_caller : IDOR
"""

from __future__ import annotations

import asyncio
import datetime
import uuid
from collections.abc import Sequence
from typing import Any, Literal

import httpx
import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services.blunder_check_rules import FACEPALM_STATS_MIN
from app.core.config import settings as config_settings
from app.core.dev_clock import DEV_CLOCK_OFFSET_HEADER
from app.main import app
from app.models.drill_item import DrillItem, DrillStatus
from app.models.drill_session import DrillSession
from app.models.drill_solve import DrillSolve, DrillSource
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.herring_pool import HerringPool
from app.models.user import User
from app.schemas.train import ServerGradedMove, SolveRequest, TrainPuzzle
from app.services.train_scheduler import (
    CORRECT_RETRY_DAYS,
    DEFAULT_PUZZLES_PER_SESSION,
    FAIL_RETRY_DAYS,
    MASTERY_STREAK_THRESHOLD,
)
from tests.train_foreign_seed import (
    FOREIGN_SEED_PLY,
    FOREIGN_SHARP_PV_LINES,
    add_foreign_blunder_game,
    add_stranger,
)

# Phase 282: these tests are about the puzzle and blunder-check rules, so Threat Check (on by
# default at size 3) is switched off for the settings rows they create.
pytestmark = pytest.mark.usefixtures("threat_check_off")

ENDPOINT = "/api/train/sessions"
# The stranger's rating in the foreign solve test: the solve path never reads it, any value works.
_FOREIGN_SOLVE_RATING = 2700

# Puzzle-type fixtures: a "sharp" blob has a wide best-vs-second gap
# (>= SHARP_GAP_ES == MISTAKE_DROP == 0.10). The module's default
# _MISSED_PV_LINES blob is deliberately "soft".
_SHARP_PV_LINES = [{"b": 200, "bm": None, "s": -200, "sm": None, "su": "g8f6"}]

# A sharp blob whose runner-up `su` is LEGAL at _FLAW_PLY_WHITE
# (white to move after 1.e4 e5 2.Nf3 Nc6 3.Bb5 a6: b5a4 and b5c6 are both legal),
# so the answer key's legality check keeps it on the wire.
_SHARP_KEYED_PV_LINES = [{"b": 200, "bm": None, "s": -200, "sm": None, "su": "b5c6"}]

# A soft blob whose `su` is legal at _FLAW_PLY_WHITE and inside
# the good band (gap ~0.009 < INACCURACY_DROP), so a stored best move b5a4 gives
# the server-graded set [b5a4 good, b5c6 good].
_SOFT_KEYED_PV_LINES = [{"b": 40, "bm": None, "s": 30, "sm": None, "su": "b5c6"}]

# A real, legal Ruy Lopez opening PGN — long enough (10 half-moves) to replay
# any flaw ply this file exercises via chess.pgn.
_PGN = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 *"

# ply=6 (even -> white mover): position before white's 4th move (Ba4).
_FLAW_PLY_WHITE = 6
# ply=7 (odd -> black mover): position before black's 4th move (Nf6).
_FLAW_PLY_BLACK = 7

# Soft-fixture blob (dead-band exclusion): {"b": 40, "s": -30} has gap ~0.0643,
# squarely inside the [INACCURACY_DROP, BLUNDER_DROP) = [0.05, 0.15) band, so
# `pool_entry_stmt` would not admit it. `s` is 30 (holding `b` at 40) instead,
# giving a gap of ~0.0092 -- comfortably below INACCURACY_DROP -- so the
# fixture is "soft" (below SHARP_GAP_ES = 0.10) and stays admissible.
_MISSED_PV_LINES = [{"b": 40, "bm": None, "s": 30, "sm": None, "su": "g8f6"}]

# A comfortably winnable eval for White (well above WINNABILITY_FLOOR_ES=0.20).
_WINNABLE_CP = 300
# A hopeless eval for White (well below the floor).
_HOPELESS_CP = -2000

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _register_and_login(email: str, password: str = "testpass123!") -> tuple[int, str]:
    """Register a user via HTTP and return (user_id, auth_token)."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        reg = await client.post("/api/auth/register", json={"email": email, "password": password})
        assert reg.status_code in (200, 201), f"register failed: {reg.text}"
        user_id = int(reg.json()["id"])

        login = await client.post(
            "/api/auth/jwt/login",
            data={"username": email, "password": password},
        )
        assert login.status_code == 200, f"login failed: {login.text}"
        token = str(login.json()["access_token"])
    return user_id, token


async def _seed_game_with_blunder(
    test_engine,
    user_id: int,
    *,
    ply: int = _FLAW_PLY_WHITE,
    user_color: str = "white",
    missed_pv_lines: list | None = _MISSED_PV_LINES,
    prior_eval_cp: int | None = _WINNABLE_CP,
    seed_prior_position: bool = True,
    missed_tactic_motif: int | None = None,
    allowed_tactic_motif: int | None = None,
) -> int:
    """Seed one game + one blunder flaw row (+ optional prior-ply eval). Returns game_id.

    `missed_pv_lines` defaults to a non-empty blob (the qualifying case);
    pass `missed_pv_lines=None` explicitly to test the no-answer-key
    exclusion path — `None` is a real, distinct value here, not a "use the
    default" sentinel (the module-level `_MISSED_PV_LINES` constant is never
    mutated, so reusing it as a default parameter value is safe).
    """
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            game = Game(
                user_id=user_id,
                platform="lichess",
                platform_game_id=str(uuid.uuid4()),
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
                ply_count=10,
                full_evals_completed_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
            )
            session.add(game)
            await session.flush()
            game_id: int = game.id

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
                # JSONB gotcha (project_asyncpg_jsonb_null_vs_sql_null): passing
                # missed_pv_lines=None explicitly would write null::jsonb, which
                # `IS NOT NULL` treats as present — OMIT the column entirely to
                # get a true SQL NULL (the "no blob" state pool_entry_stmt tests
                # for via GameFlaw.missed_pv_lines.isnot(None)).
                flaw_kwargs["missed_pv_lines"] = missed_pv_lines
            if missed_tactic_motif is not None:
                flaw_kwargs["missed_tactic_motif"] = missed_tactic_motif
            if allowed_tactic_motif is not None:
                flaw_kwargs["allowed_tactic_motif"] = allowed_tactic_motif
            flaw = GameFlaw(**flaw_kwargs)
            session.add(flaw)

            if seed_prior_position and prior_eval_cp is not None:
                prior = GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply - 1,
                    full_hash=1000 + game_id,
                    white_hash=2000 + game_id,
                    black_hash=3000 + game_id,
                    eval_cp=prior_eval_cp,
                    eval_mate=None,
                )
                session.add(prior)

    return game_id


async def _seed_flaw_best_move(
    test_engine, user_id: int, game_id: int, ply: int, best_move: str
) -> None:
    """Seed the `game_positions` row AT the flaw ply carrying `best_move`.

    The SR answer key is `game_positions.best_move` at
    the flaw ply. Hashes are distinct from `_seed_game_with_blunder`'s prior
    (ply-1) row (1000/2000/3000 + game_id).
    """
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    full_hash=4000 + game_id,
                    white_hash=5000 + game_id,
                    black_hash=6000 + game_id,
                    best_move=best_move,
                )
            )


async def _seed_game_with_pgn(test_engine, user_id: int, pgn: str, label: str) -> int:
    """Seed a bare Game row with a CUSTOM PGN (promotion-UCI test —
    the default `_PGN` fixture never reaches a promotable position)."""
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            game = Game(
                user_id=user_id,
                platform="lichess",
                platform_game_id=f"{label}-{uuid.uuid4().hex[:8]}",
                platform_url="https://lichess.org/test",
                pgn=pgn,
                result="1-0",
                user_color="white",
                time_control_str="600+0",
                time_control_bucket="blitz",
                time_control_seconds=600,
                base_time_seconds=600,
                increment_seconds=0.0,
                rated=True,
                is_computer_game=False,
                ply_count=10,
                full_evals_completed_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
            )
            session.add(game)
            await session.flush()
            return game.id


async def _delete_games(test_engine, game_ids: list[int]) -> None:
    if not game_ids:
        return
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            await session.execute(delete(Game).where(Game.id.in_(game_ids)))


async def _delete_sessions(test_engine, session_ids: list[int]) -> None:
    """Explicit cleanup for a directly-seeded drill_sessions row that has no
    backing `game_id` to clean up via `_delete_games` (a
    LEGACY_SHARP_FILLER-only session, `game_id` structurally None throughout).
    `drill_solves` rows cascade-delete with their `drill_sessions` parent.
    Required so a real committed LEGACY_SHARP_FILLER row (source=2) does not
    survive into an unrelated later test in the same per-worker DB clone
    that downgrades Alembic past a CHECK-widening migration.
    """
    if not session_ids:
        return
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            await session.execute(delete(DrillSession).where(DrillSession.id.in_(session_ids)))


async def _set_guest(test_engine, user_id: int) -> None:
    from app.models.user import User

    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            await session.execute(update(User).where(User.id == user_id).values(is_guest=True))


# ---------------------------------------------------------------------------
# Helpers — direct seeding of drill_items/drill_sessions/drill_solves
# gives each test full control over the pre-solve SR state (streak/fail_count/
# ever_correct) without needing to control the endpoint's real wall-clock
# `now_utc` across multiple composed sessions.
# ---------------------------------------------------------------------------


async def _seed_bare_game(test_engine, user_id: int, label: str) -> int:
    """Seed a Game row with no flaw/best-move rows attached. Returns game_id."""
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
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
                ply_count=10,
                full_evals_completed_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
            )
            session.add(game)
            await session.flush()
            return game.id


# A default 5-entry MultiPV-5 ladder (white POV, best-first) for herring_pool
# row fixtures that don't care about the exact ladder shape (mirrors
# tests/repositories/test_train_repository.py's _DEFAULT_LADDER).
_DEFAULT_HERRING_LADDER: list[dict[str, object]] = [
    {"move_uci": "e2e4", "cp": 30, "mate": None},
    {"move_uci": "d2d4", "cp": 26, "mate": None},
    {"move_uci": "g1f3", "cp": 20, "mate": None},
    {"move_uci": "c2c4", "cp": 15, "mate": None},
    {"move_uci": "b1c3", "cp": 10, "mate": None},
]


async def _seed_herring_pool_row(
    test_engine,
    user_id: int,
    game_id: int,
    ply: int,
    *,
    mover_color: str = "white",
    fen: str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    arriving_move_uci: str | None = "e2e4",
) -> int:
    """Seed one `herring_pool` row attached to `game_id` (sibling
    to tests/repositories/test_train_repository.py's `_seed_herring_pool_row`,
    duplicated here for this file's `test_engine`-based seeding style rather
    than the repository suite's rollback-scoped `db_session` fixture).
    Returns the pool row's id.
    """
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            row = HerringPool(
                user_id=user_id,
                game_id=game_id,
                ply=ply,
                mover_color=mover_color,
                fen=fen,
                arriving_move_uci=arriving_move_uci,
                phase=1,
                ladder=_DEFAULT_HERRING_LADDER,
            )
            session.add(row)
            await session.flush()
            return row.id


async def _delete_herring_pool_rows(test_engine, herring_pool_ids: list[int]) -> None:
    """Explicit cleanup for herring_pool test rows (mirrors
    tests/services/test_train_pool.py's identically-named helper).

    `_delete_games`'s FK is `ondelete="SET NULL"`, NOT `CASCADE` —
    deleting the backing game nulls out the pool row's `user_id`/`game_id`
    but does not remove it. `herring_stmt`/`get_waiting_puzzle_count` are
    deliberately identity-blind (no `HerringPool.user_id` filter), so
    an orphaned row from an earlier test leaks into every later test's
    results in this shared per-run DB. Must be called BEFORE `_delete_games`
    in a test's `finally` block.
    """
    if not herring_pool_ids:
        return
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            await session.execute(delete(HerringPool).where(HerringPool.id.in_(herring_pool_ids)))


async def _seed_drill_item(
    test_engine,
    user_id: int,
    game_id: int,
    ply: int,
    *,
    status: int = DrillStatus.ACTIVE,
    streak: int = 0,
    fail_count: int = 0,
    ever_correct: bool = False,
) -> None:
    """Seed one drill_items row with an explicit pre-solve SR state."""
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            session.add(
                DrillItem(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    status=int(status),
                    streak=streak,
                    due_date=datetime.datetime.now(datetime.timezone.utc).date(),
                    fail_count=fail_count,
                    ever_correct=ever_correct,
                )
            )


async def _seed_session(
    test_engine,
    user_id: int,
    entries: Sequence[tuple[int | None, int, int]],
    *,
    requested_count: int | None = None,
    herring_pool_ids: dict[int, int] | None = None,
) -> int:
    """Seed one open drill_sessions row plus one unsolved drill_solves row per entry.

    `entries` is a list of `(game_id, ply, source)` tuples, one per frozen
    position (0-based, in list order) — mirrors exactly what
    `compose_and_materialize_session` would have pre-inserted. `game_id` is
    `int | None` (a LEGACY_SHARP_FILLER entry passes `None`, mirroring
    the structural guarantee `_ReconstructedPuzzle` enforces).

    `requested_count` defaults to `None` (the "pre-migration row / direct
    test fixture" shape — see `DrillSession.requested_count`'s docstring),
    matching every pre-existing caller of this helper, which never seeded a
    session that should be eligible for `_discard_if_untouched_and_resized`'s
    resize check. Pass it explicitly to simulate a session that a real
    composition call would have produced under a specific
    `puzzles_per_session`.

    `herring_pool_ids` maps a 0-based `position` to the
    `herring_pool.id` that entry's `RED_HERRING` row should carry — omitted
    entirely (default `None`) for every caller that never needed a real pool link,
    which is most of them.
    """
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    async with session_maker() as session:
        async with session.begin():
            drill_session = DrillSession(
                user_id=user_id,
                session_date=today,
                status="open",
                puzzle_count=len(entries),
                requested_count=requested_count,
                expires_on=today + datetime.timedelta(days=7),
            )
            session.add(drill_session)
            await session.flush()
            for position, (game_id, ply, source) in enumerate(entries):
                herring_pool_id = herring_pool_ids.get(position) if herring_pool_ids else None
                session.add(
                    DrillSolve(
                        session_id=drill_session.id,
                        position=position,
                        user_id=user_id,
                        game_id=game_id,
                        ply=ply,
                        source=source,
                        herring_pool_id=herring_pool_id,
                        solved_at=None,
                    )
                )
            session_id = drill_session.id
    return session_id


async def _seed_position_meta(
    test_engine,
    user_id: int,
    game_id: int,
    ply: int,
    *,
    best_move: str,
    move_san: str,
    pv: str | None = None,
) -> None:
    """Seed a game_positions row carrying `best_move`/`move_san`/`pv`.

    The reveal endpoint itself only reads `move_san` now (the
    in-game move) — `best_move`/`pv` are written here purely because they are
    real, non-nullable-adjacent `game_positions` columns other features
    (gem/great detection, tactic lines) still depend on; `pv` defaults to
    None since no reveal test needs a stored line anymore.
    """
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    full_hash=7_000_000 + game_id * 100 + ply,
                    white_hash=8_000_000 + game_id * 100 + ply,
                    black_hash=9_000_000 + game_id * 100 + ply,
                    best_move=best_move,
                    move_san=move_san,
                    pv=pv,
                )
            )


async def _get_drill_item(test_engine, user_id: int, game_id: int, ply: int) -> DrillItem | None:
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        result = await session.execute(
            select(DrillItem).where(
                DrillItem.user_id == user_id, DrillItem.game_id == game_id, DrillItem.ply == ply
            )
        )
        return result.scalar_one_or_none()


async def _count_drill_items(test_engine, user_id: int) -> int:
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        result = await session.execute(
            select(func.count()).select_from(DrillItem).where(DrillItem.user_id == user_id)
        )
        return result.scalar_one()


async def _get_session_status(test_engine, session_id: int) -> str:
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        result = await session.execute(
            select(DrillSession.status).where(DrillSession.id == session_id)
        )
        return result.scalar_one()


async def _solve(
    token: str,
    session_id: int,
    position: int,
    *,
    guess: str = "several",
    played_move: str = "e2e4",
    move_quality: str = "good",
    telemetry: dict[str, object] | None = None,
    recheck: dict[str, object] | None = None,
    phone_grade: dict[str, object] | None = None,
) -> httpx.Response:
    body: dict[str, object] = {
        "position": position,
        "guess": guess,
        "played_move": played_move,
        "move_quality": move_quality,
    }
    if telemetry is not None:
        body["telemetry"] = telemetry
    if recheck is not None:
        body["recheck"] = recheck
    if phone_grade is not None:
        body["phone_grade"] = phone_grade
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(
            f"/api/train/sessions/{session_id}/solve",
            headers={"Authorization": f"Bearer {token}"},
            json=body,
        )


async def _reveal(token: str, session_id: int, position: int) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(
            f"/api/train/sessions/{session_id}/puzzles/{position}/reveal",
            headers={"Authorization": f"Bearer {token}"},
        )


async def _get_settings(token: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get("/api/train/settings", headers={"Authorization": f"Bearer {token}"})


async def _get_progress(token: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get("/api/train/progress", headers={"Authorization": f"Bearer {token}"})


async def _seed_completed_session_router(
    test_engine, user_id: int, session_date: datetime.date
) -> None:
    """Seed a bare status='completed' drill_sessions row via test_engine
    (mirrors the repository test suite's _seed_completed_session, but for
    the router test file's HTTP-registered users)."""
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            session.add(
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


# Phase 251: the pre-existing streak tests in this file pin the puzzle-only completion rule,
# which the D-02 both-modes rule reduces to when blunder check is off (size 0 = not part of the
# day). The two-mode case lives in tests/routers/test_train_two_mode_streak.py.
_PUZZLES_ONLY_BC_SIZE = 0


async def _seed_pool_eligible_since_router(
    test_engine,
    user_id: int,
    since: datetime.date,
    *,
    blunder_check_per_session: int = _PUZZLES_ONLY_BC_SIZE,
) -> None:
    """Directly stamp the eligibility watermark via test_engine
    (mirrors the repository test suite's `_seed_pool_eligible_since`, for
    the router test file's HTTP-registered users). Creates a default
    train_settings row first if one does not already exist, mirroring
    `train_repository.get_or_create_settings`'s own insert shape.

    Also writes `blunder_check_per_session` (default 0): the callers pin the pre-Phase-251
    puzzle-only completion rule."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.models.train_settings import TrainSettings
    from app.services.train_scheduler import (
        DEFAULT_PUZZLES_PER_SESSION,
        DEFAULT_TIMEZONE,
        DEFAULT_WEEKDAY_MASK,
    )

    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            stmt = pg_insert(TrainSettings).values(
                user_id=user_id,
                timezone=DEFAULT_TIMEZONE,
                weekday_mask=DEFAULT_WEEKDAY_MASK,
                puzzles_per_session=DEFAULT_PUZZLES_PER_SESSION,
                streak_count=0,
                shield_level=0,
                streak_settled_through=None,
                pool_eligible_since=since,
                blunder_check_per_session=blunder_check_per_session,
                # Phase 282: Threat Check off (the table's default of 3 would make it a required mode).
                threat_check_per_session=0,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["user_id"],
                set_={
                    "pool_eligible_since": since,
                    "blunder_check_per_session": blunder_check_per_session,
                },
            )
            await session.execute(stmt)


async def _set_blunder_check_size_router(test_engine, user_id: int, size: int) -> None:
    """Set `train_settings.blunder_check_per_session` via test_engine (same upsert shape as
    `_seed_pool_eligible_since_router`), creating the default row when absent."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.models.train_settings import TrainSettings
    from app.services.train_scheduler import (
        DEFAULT_PUZZLES_PER_SESSION,
        DEFAULT_TIMEZONE,
        DEFAULT_WEEKDAY_MASK,
    )

    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            stmt = pg_insert(TrainSettings).values(
                user_id=user_id,
                timezone=DEFAULT_TIMEZONE,
                weekday_mask=DEFAULT_WEEKDAY_MASK,
                puzzles_per_session=DEFAULT_PUZZLES_PER_SESSION,
                streak_count=0,
                shield_level=0,
                streak_settled_through=None,
                pool_eligible_since=None,
                blunder_check_per_session=size,
                threat_check_per_session=0,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["user_id"], set_={"blunder_check_per_session": size}
            )
            await session.execute(stmt)


async def _put_settings(
    token: str,
    *,
    timezone: str,
    weekday_mask: int,
    puzzles_per_session: int,
    reminder_enabled: bool = False,
    reminder_hour: int = 18,
    reminder_intent_at: str | None = None,
) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.put(
            "/api/train/settings",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "timezone": timezone,
                "weekday_mask": weekday_mask,
                "puzzles_per_session": puzzles_per_session,
                "reminder_enabled": reminder_enabled,
                "reminder_hour": reminder_hour,
                "reminder_intent_at": reminder_intent_at,
            },
        )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_compose_session_serves_own_blunder(test_engine) -> None:
    """A qualifying own blunder is served as one puzzle over real HTTP."""
    email = f"train-own-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        body = resp.json()
        assert body["puzzle_count"] == 1
        assert len(body["puzzles"]) == 1
        puzzle = body["puzzles"][0]
        assert puzzle["game_id"] == game_id
        assert puzzle["ply"] == _FLAW_PLY_WHITE
        assert puzzle["side_to_move"] == "white"
        fen_fields = puzzle["fen"].split(" ")
        assert len(fen_fields) == 6, f"Expected a full 6-field FEN, got: {puzzle['fen']!r}"
        assert body["session_id"] is not None
        # The wire response carries solved_results —
        # empty here since nothing has been solved in this freshly composed
        # session yet.
        assert body["solved_results"] == []
    finally:
        await _delete_games(test_engine, [game_id])


_SESSION_RESPONSE_KEYS = {
    "session_id",
    "session_date",
    "expires_on",
    "puzzle_count",
    "requested_count",
    "solved_count",
    "blob_pending_count",
    "puzzles",
    "solved_results",
    "own_puzzle_count",
}


@pytest.mark.asyncio
@pytest.mark.usefixtures("foreign_filler_pool")
async def test_session_response_exposes_own_puzzle_count(test_engine) -> None:
    """TrainSessionResponse.own_puzzle_count round-trips over HTTP (the session response key set
    is exactly `_SESSION_RESPONSE_KEYS`, so the retired flag is gone): 0 for a composition with no own material (all foreign
    blunders), 1 for a composition carrying the user's own qualifying blunder."""

    # --- 0: zero SR material, foreign-blunder-only session ---
    zero_email = f"train-own-count-zero-{uuid.uuid4().hex[:8]}@example.com"
    _, zero_token = await _register_and_login(zero_email)
    zero_session_id: int | None = None
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {zero_token}"})
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        body = resp.json()
        assert body["session_id"] is not None
        zero_session_id = body["session_id"]
        assert body["own_puzzle_count"] == 0
        assert set(body) == _SESSION_RESPONSE_KEYS
    finally:
        if zero_session_id is not None:
            await _delete_sessions(test_engine, [zero_session_id])

    # --- 1: one qualifying own blunder alongside whatever foreign blunders backfill ---
    ordinary_email = f"train-own-count-one-{uuid.uuid4().hex[:8]}@example.com"
    ordinary_user_id, ordinary_token = await _register_and_login(ordinary_email)
    game_id = await _seed_game_with_blunder(test_engine, ordinary_user_id)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(
                ENDPOINT, headers={"Authorization": f"Bearer {ordinary_token}"}
            )
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        body = resp.json()
        assert body["session_id"] is not None
        assert body["own_puzzle_count"] == 1
        assert set(body) == _SESSION_RESPONSE_KEYS
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_opponent_flaw_excluded(test_engine) -> None:
    """A flaw whose mover is the opponent (ply parity) never enters the pool."""
    email = f"train-opp-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    # user_color=white, ply=7 (odd) -> black mover -> opponent flaw, excluded.
    game_id = await _seed_game_with_blunder(
        test_engine, user_id, ply=_FLAW_PLY_BLACK, user_color="white"
    )

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_count"] == 0
        assert body["puzzles"] == []
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_null_blob_excluded(test_engine) -> None:
    """A blunder with no missed_pv_lines blob (no answer key) is excluded."""
    email = f"train-noblob-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, missed_pv_lines=None)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_count"] == 0
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_empty_blob_excluded(test_engine) -> None:
    """A blunder with a non-NULL EMPTY missed_pv_lines
    (`[]`, the eval pipeline's un-fillable sentinel) is excluded from the
    served pool exactly like test_null_blob_excluded's true-NULL case."""
    email = f"train-emptyblob-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, missed_pv_lines=[])

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_count"] == 0
        assert body["blob_pending_count"] == 0
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_below_winnability_floor_excluded(test_engine) -> None:
    """A blunder from an already-hopeless pre-move position is excluded."""
    email = f"train-hopeless-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, prior_eval_cp=_HOPELESS_CP)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_count"] == 0
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
@pytest.mark.usefixtures("foreign_filler_pool", "onboarding_sessions")
async def test_guest_composes_session_200(test_engine) -> None:
    """A guest account composes a session like any other
    zero-game account — no 403 gate, foreign-blunder session, 200.

    Runs with the real onboarding rule (Phase 284), which is what a new guest gets: the pool's
    blunders carry no best-move probability, so the session is filled from the best available
    and keeps its size (D-06)."""
    email = f"train-guest-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    await _set_guest(test_engine, user_id)

    session_id: int | None = None
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        body = resp.json()
        assert body["session_id"] is not None
        session_id = body["session_id"]
        assert body["own_puzzle_count"] == 0
        assert body["puzzle_count"] == DEFAULT_PUZZLES_PER_SESSION
    finally:
        if session_id is not None:
            await _delete_sessions(test_engine, [session_id])


@pytest.mark.asyncio
@pytest.mark.usefixtures("foreign_filler_pool", "onboarding_sessions")
async def test_zero_game_guest_foreign_session_end_to_end(test_engine) -> None:
    """A zero-game guest
    composes a foreign-blunder session, completes it, sees its streak advance 0 -> 1
    on /train/progress, and round-trips a weekday mask through
    /train/settings — all over HTTP, no game and no drill item seeded.

    `SolveResponse.streak` is null for every puzzle here by design (see
    `test_solve_foreign_blunder_touches_no_drill_item`): a herring or
    foreign-blunder solve carries no per-item SR bookkeeping, unlike an SR_ITEM
    solve. The account-level streak this test proves lives on
    `TrainProgressResponse.session_streak_count`, ticked by
    `apply_day_completion` the instant the session's LAST puzzle is
    solved (Finding C leg 1: a composed session stamps the eligibility floor
    after it is written, so a foreign-blunder-only session ticks the same as
    any other). Blunder check is switched off for this user, so
    the puzzle-only completion completes the day; the two-mode case lives in
    test_train_two_mode_streak.py. Every puzzle in the composed session is solved
    in a loop for exactly this reason — solving only the first of several
    would never flip `session_complete` and the streak would stay at 0.

    The guest user row itself is left behind deliberately, mirroring every
    other guest row in this module (see `_register_and_login` callers
    elsewhere — no user cleanup here or in `test_guest_composes_session_200`
    et al.).
    """
    email = f"train-guest-e2e-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    await _set_guest(test_engine, user_id)
    await _set_blunder_check_size_router(test_engine, user_id, _PUZZLES_ONLY_BC_SIZE)

    session_id: int | None = None
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
        body = resp.json()
        assert body["session_id"] is not None
        session_id = body["session_id"]
        assert body["puzzle_count"] > 0
        assert body["own_puzzle_count"] == 0

        last_solve_body: dict[str, object] = {}
        for position in range(body["puzzle_count"]):
            solve_resp = await _solve(
                token, session_id, position, guess="critical", move_quality="good"
            )
            assert solve_resp.status_code == 200, solve_resp.text
            last_solve_body = solve_resp.json()
        assert last_solve_body["session_complete"] is True

        progress_resp = await _get_progress(token)
        assert progress_resp.status_code == 200
        progress_body = progress_resp.json()
        assert progress_body["session_streak_count"] == 1

        settings_resp = await _get_settings(token)
        assert settings_resp.status_code == 200

        put_resp = await _put_settings(
            token, timezone="UTC", weekday_mask=62, puzzles_per_session=10
        )
        assert put_resp.status_code == 200
        assert put_resp.json()["weekday_mask"] == 62

        fresh_settings_resp = await _get_settings(token)
        assert fresh_settings_resp.status_code == 200
        assert fresh_settings_resp.json()["weekday_mask"] == 62
    finally:
        if session_id is not None:
            await _delete_sessions(test_engine, [session_id])


@pytest.mark.asyncio
async def test_401_unauthenticated() -> None:
    """No auth token returns 401."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(ENDPOINT)

    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_pre_attempt_payload_shape(test_engine) -> None:
    """The puzzle dict's key set is EXACTLY the six base fields plus the
    three answer-key fields plus the server-graded set.

    Equality, not membership (`set(...) == {...}`, never `in`/`assertIn`): the
    key/type/runner-up and server_graded_moves widenings are deliberate, and any
    FURTHER addition (best_move,
    pv, source) must still fail this test.
    """
    email = f"train-shape-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_count"] == 1
        puzzle = body["puzzles"][0]
        assert set(puzzle.keys()) == {
            "position",
            "game_id",
            "ply",
            "fen",
            "side_to_move",
            "last_move_uci",
            "key_move_uci",
            "puzzle_type",
            "runner_up_uci",
            "server_graded_moves",
        }
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_pre_attempt_payload_carries_server_graded_moves(test_engine) -> None:
    """A soft keyed SR puzzle arrives with its server-graded
    set [best (the key) good, su good], tier only (no ES values)."""
    email = f"train-sgm-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(
        test_engine, user_id, missed_pv_lines=_SOFT_KEYED_PV_LINES
    )
    await _seed_flaw_best_move(test_engine, user_id, game_id, _FLAW_PLY_WHITE, "b5a4")

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        puzzle = resp.json()["puzzles"][0]
        assert puzzle["key_move_uci"] == "b5a4"
        assert puzzle["server_graded_moves"] == [
            {"uci": "b5a4", "tier": "good"},
            {"uci": "b5c6", "tier": "good"},
        ]
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_pre_attempt_payload_no_key_sends_no_server_graded_moves(test_engine) -> None:
    """With NO stored best move the key is null while the blob's
    `su` b5c6 is legal and good, so ONLY the no-key rule empties the set."""
    email = f"train-sgm-nokey-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(
        test_engine, user_id, missed_pv_lines=_SOFT_KEYED_PV_LINES
    )

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        puzzle = resp.json()["puzzles"][0]
        assert puzzle["key_move_uci"] is None
        assert puzzle["server_graded_moves"] == []
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_pre_attempt_payload_carries_sr_answer_key(test_engine) -> None:
    """A sharp SR puzzle arrives with the stored
    best move as its key, puzzle_type "sharp" and the blob's `su` as runner-up."""
    email = f"train-key-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(
        test_engine, user_id, missed_pv_lines=_SHARP_KEYED_PV_LINES
    )
    await _seed_flaw_best_move(test_engine, user_id, game_id, _FLAW_PLY_WHITE, "b5a4")

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        puzzle = resp.json()["puzzles"][0]
        assert puzzle["key_move_uci"] == "b5a4"
        assert puzzle["puzzle_type"] == "sharp"
        assert puzzle["runner_up_uci"] == "b5c6"
        # A sharp node grades only its runner-up, as a mistake.
        assert puzzle["server_graded_moves"] == [{"uci": "b5c6", "tier": "wrong"}]
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_pre_attempt_payload_key_is_null_without_best_move(test_engine) -> None:
    """An SR item with no stored best move is still served,
    with a null key (the client keeps today's root-search grading)."""
    email = f"train-nokey-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_count"] == 1
        puzzle = body["puzzles"][0]
        assert puzzle["key_move_uci"] is None
        assert puzzle["puzzle_type"] == "soft"
        assert puzzle["runner_up_uci"] is None
        assert puzzle["server_graded_moves"] == []
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_pre_attempt_payload_illegal_key_and_runner_up_are_null(test_engine) -> None:
    """A stored best move / runner-up that is not legal in the
    served FEN is sent as null (the puzzle is still served, type unchanged)."""
    email = f"train-illegalkey-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    # g8f6 is a black move: illegal with white to move at _FLAW_PLY_WHITE.
    game_id = await _seed_game_with_blunder(test_engine, user_id, missed_pv_lines=_SHARP_PV_LINES)
    await _seed_flaw_best_move(test_engine, user_id, game_id, _FLAW_PLY_WHITE, "e7e5")

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        puzzle = resp.json()["puzzles"][0]
        assert puzzle["key_move_uci"] is None
        assert puzzle["puzzle_type"] == "sharp"
        assert puzzle["runner_up_uci"] is None
        assert puzzle["server_graded_moves"] == []
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_last_move_uci_matches_pgn_at_ply_minus_one(test_engine) -> None:
    """last_move_uci is the game's own PGN half-move at ply-1."""
    email = f"train-lastmove-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    # _FLAW_PLY_WHITE == 6; _PGN's half-move at index 5 (0-based) is "a6" (a7a6).
    game_id = await _seed_game_with_blunder(test_engine, user_id, ply=_FLAW_PLY_WHITE)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        puzzle = resp.json()["puzzles"][0]
        assert puzzle["last_move_uci"] == "a7a6"
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_ply_zero_puzzle_serialises_last_move_uci_as_null(test_engine) -> None:
    """A ply=0 puzzle (no prior move) carries last_move_uci: null, not "" or a fabricated move.

    pool_entry_stmt's winnability floor reads the PRE-flaw-move eval at
    ply-1, which cannot exist for ply=0 (no row -1) — a ply-0 blunder can
    never qualify through fresh composition. The resume path
    (load_session_puzzles) has no such floor, so a directly-seeded session
    entry at ply=0 exercises the same fen_and_last_move_at_ply(pgn, 0) call
    the composition path uses.

    A red herring's resume FEN/last-move now come
    EXCLUSIVELY off its `herring_pool` row, never `fen_and_last_move_at_ply`
    — so this uses an SR item (the source this call still applies to) rather
    than a RED_HERRING source.
    """
    email = f"train-ply0-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, ply=0, seed_prior_position=False)
    await _seed_session(test_engine, user_id, [(game_id, 0, int(DrillSource.SR_ITEM))])

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_count"] == 1
        puzzle = body["puzzles"][0]
        assert puzzle["ply"] == 0
        assert puzzle["last_move_uci"] is None
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_drill_items_fk_targets(test_engine) -> None:
    """drill_items' FK referenced-table set is exactly {users, games}."""
    async with test_engine.connect() as conn:
        result = await conn.execute(
            text(
                """
                SELECT DISTINCT ccu.table_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.constraint_column_usage ccu
                  ON tc.constraint_name = ccu.constraint_name
                 AND tc.constraint_schema = ccu.constraint_schema
                WHERE tc.table_name = 'drill_items'
                  AND tc.constraint_type = 'FOREIGN KEY'
                """
            )
        )
        referenced_tables = {row[0] for row in result.all()}

    assert referenced_tables == {"users", "games"}


@pytest.mark.asyncio
async def test_compose_twice_returns_same_session_id(test_engine) -> None:
    """A second POST inside an open session's window resumes it (real HTTP)."""
    email = f"train-resume-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            first = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})
            second = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json()["session_id"] is not None
        assert first.json()["session_id"] == second.json()["session_id"]
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_resume_solved_results_carry_source_item_status_due_date_no_answer_key(
    test_engine,
) -> None:
    """The resume response body carries
    source/item_status/due_date per solved_results entry, and every entry's
    key set still excludes position/game_id/ply/best_move — no new
    answer-key exposure."""
    email = f"train-resume-source-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    sr_game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, sr_game_id, _FLAW_PLY_WHITE)
    herring_game_id = await _seed_bare_game(test_engine, user_id, "resume-source-herring")
    pool_id = await _seed_herring_pool_row(test_engine, user_id, herring_game_id, 8)
    session_id = await _seed_session(
        test_engine,
        user_id,
        [
            (sr_game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM)),
            (herring_game_id, 8, int(DrillSource.RED_HERRING)),
        ],
        herring_pool_ids={1: pool_id},
    )

    try:
        solved_sr = await _solve(token, session_id, 0, guess="critical", move_quality="good")
        assert solved_sr.status_code == 200
        solved_herring = await _solve(token, session_id, 1, guess="several", move_quality="good")
        assert solved_herring.status_code == 200

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resume_resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})
        assert resume_resp.status_code == 200
        solved_results = resume_resp.json()["solved_results"]
        assert len(solved_results) == 2

        sr_entry, herring_entry = solved_results
        assert sr_entry["source"] == "sr_item"
        assert sr_entry["item_status"] == "active"
        assert sr_entry["due_date"] is not None
        assert herring_entry["source"] == "red_herring"
        assert herring_entry["item_status"] is None
        assert herring_entry["due_date"] is None

        forbidden_keys = {"position", "game_id", "ply", "best_move"}
        for entry in solved_results:
            assert set(entry.keys()).isdisjoint(forbidden_keys)
    finally:
        await _delete_herring_pool_rows(test_engine, [pool_id])
        await _delete_games(test_engine, [sr_game_id, herring_game_id])


@pytest.mark.asyncio
async def test_dev_clock_header_shifts_composition_in_development(test_engine, monkeypatch) -> None:
    """The dev clock header moves the Train calendar forward end-to-end.

    Guards the wiring, not just `dev_now_utc` in isolation: a session composed
    "today" must be replaced by a NEW one dated a week later once the request
    carries `X-Dev-Clock-Offset-Minutes`, proving the shifted instant reaches
    `compose_and_materialize_session`'s expiry/`session_date` logic rather than
    being dropped somewhere in the router.
    """
    monkeypatch.setattr(config_settings, "ENVIRONMENT", "development")
    email = f"train-devclock-dev-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    auth = {"Authorization": f"Bearer {token}"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            today_resp = await client.post(ENDPOINT, headers=auth)
            shifted_resp = await client.post(
                ENDPOINT,
                headers={**auth, DEV_CLOCK_OFFSET_HEADER: str(7 * 24 * 60)},
            )

        assert today_resp.status_code == 200
        assert shifted_resp.status_code == 200
        today_date = datetime.date.fromisoformat(today_resp.json()["session_date"])
        shifted_date = datetime.date.fromisoformat(shifted_resp.json()["session_date"])
        assert shifted_date - today_date == datetime.timedelta(days=7)
        assert shifted_resp.json()["session_id"] != today_resp.json()["session_id"]
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_dev_clock_header_ignored_outside_development(test_engine, monkeypatch) -> None:
    """A forged offset header cannot shift the calendar in a real deployment.

    The fail-closed gate matters here specifically: an honoured header would
    let a client fabricate streak weeks and due-date advances at will. With
    ENVIRONMENT != "development" the second POST must simply resume the same
    open session, exactly as an unshifted request would.
    """
    monkeypatch.setattr(config_settings, "ENVIRONMENT", "production")
    email = f"train-devclock-prod-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    auth = {"Authorization": f"Bearer {token}"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            first = await client.post(ENDPOINT, headers=auth)
            forged = await client.post(
                ENDPOINT,
                headers={**auth, DEV_CLOCK_OFFSET_HEADER: str(7 * 24 * 60)},
            )

        assert first.status_code == 200
        assert forged.status_code == 200
        assert forged.json()["session_id"] == first.json()["session_id"]
        assert forged.json()["session_date"] == first.json()["session_date"]
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_concurrent_compose_yields_one_open_session(test_engine) -> None:
    """Two simultaneous POSTs leave exactly one open drill_sessions row.

    Two independent httpx.AsyncClient instances (each request gets its own DB
    session via the FastAPI dependency) — NOT the forbidden shared-AsyncSession
    pattern.
    """
    email = f"train-concurrent-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)

    try:
        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client_a,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client_b,
        ):
            resp_a, resp_b = await asyncio.gather(
                client_a.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"}),
                client_b.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"}),
            )

        assert resp_a.status_code == 200
        assert resp_b.status_code == 200
        assert resp_a.json()["session_id"] is not None
        assert resp_a.json()["session_id"] == resp_b.json()["session_id"]

        session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with session_maker() as session:
            open_count = (
                await session.execute(
                    select(func.count())
                    .select_from(DrillSession)
                    .where(DrillSession.user_id == user_id, DrillSession.status == "open")
                )
            ).scalar_one()
        assert open_count == 1
    finally:
        await _delete_games(test_engine, [game_id])


# ---------------------------------------------------------------------------
# POST /sessions/{session_id}/solve
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_solve_records_and_advances_streak(test_engine) -> None:
    """A correct solve advances streak 0 -> 1, stays active, gets a real due_date."""
    email = f"train-solve-adv-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, missed_pv_lines=_SHARP_PV_LINES)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE, streak=0)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        today_before = datetime.datetime.now(datetime.UTC).date()
        resp = await _solve(token, session_id, 0, guess="critical", move_quality="good")
        today_after = datetime.datetime.now(datetime.UTC).date()
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["item_status"] == "active"
        assert body["streak"] == 1
        assert body["correct_move"] is True
        # Phase 244: exactly CORRECT_RETRY_DAYS after the solve day (either side
        # of a midnight crossing during the request).
        expected_dues = {
            (day + datetime.timedelta(days=CORRECT_RETRY_DAYS)).isoformat()
            for day in (today_before, today_after)
        }
        assert body["due_date"] in expected_dues

        item = await _get_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
        assert item is not None
        assert item.streak == 1
        assert item.status == DrillStatus.ACTIVE
        assert item.due_date.isoformat() == body["due_date"]
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "move_quality,expected_correct_move",
    [
        ("good", True),
        ("inaccuracy", True),
        ("wrong", False),
    ],
)
async def test_solve_move_quality_round_trips_with_derived_correct_move(
    test_engine, move_quality: str, expected_correct_move: bool
) -> None:
    """Each of the three tiers round-trips in the response, with
    correct_move derived as move_quality != "wrong" (good/inaccuracy both
    pass the SR ladder, only wrong fails it)."""
    email = f"train-tier-{move_quality}-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE, streak=0)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(token, session_id, 0, move_quality=move_quality)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["move_quality"] == move_quality
        assert body["correct_move"] is expected_correct_move
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_rejects_unrecognised_move_quality(test_engine) -> None:
    """An unrecognised move_quality string is rejected 422 (Pydantic Literal)."""
    email = f"train-tier-bad-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE, streak=0)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(token, session_id, 0, move_quality="excellent")
        assert resp.status_code == 422
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_masters_item_at_two(test_engine) -> None:
    """The second consecutive correct solve masters the item (Phase 244 D-01)."""
    email = f"train-master-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(
        test_engine,
        user_id,
        game_id,
        _FLAW_PLY_WHITE,
        streak=MASTERY_STREAK_THRESHOLD - 1,
        ever_correct=True,
    )
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(token, session_id, 0, move_quality="good")
        assert resp.status_code == 200
        body = resp.json()
        assert body["item_status"] == "mastered"
        assert body["streak"] == 2

        item = await _get_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
        assert item is not None
        assert item.status == DrillStatus.MASTERED
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_wrong_resets_streak_and_counts_fail(test_engine) -> None:
    """A wrong solve resets streak to 0 and increments the lifetime fail count
    (fail_count accrues unconditionally, not gated on ever_correct)."""
    email = f"train-wrong-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(
        test_engine, user_id, game_id, _FLAW_PLY_WHITE, streak=0, fail_count=1, ever_correct=False
    )
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        today_before = datetime.datetime.now(datetime.UTC).date()
        resp = await _solve(token, session_id, 0, move_quality="wrong")
        today_after = datetime.datetime.now(datetime.UTC).date()
        assert resp.status_code == 200
        body = resp.json()
        assert body["item_status"] == "active"
        assert body["streak"] == 0
        assert body["correct_move"] is False
        # Phase 244: exactly FAIL_RETRY_DAYS after the solve day.
        expected_dues = {
            (day + datetime.timedelta(days=FAIL_RETRY_DAYS)).isoformat()
            for day in (today_before, today_after)
        }
        assert body["due_date"] in expected_dues

        item = await _get_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
        assert item is not None
        assert item.streak == 0
        assert item.fail_count == 2
        assert item.ever_correct is False
        assert item.due_date.isoformat() == body["due_date"]
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_due_date_ignores_sparse_weekday_mask(test_engine) -> None:
    """D-02: due dates are exact offsets from the solve day, never snapped to a
    scheduled weekday. A single-weekday schedule (tomorrow's weekday only) still
    yields today+10 (correct) and today+4 (wrong), neither on a scheduled day."""
    email = f"train-solve-sparse-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    today = datetime.datetime.now(datetime.UTC).date()
    sparse_mask = 1 << (today + datetime.timedelta(days=1)).weekday()
    put_resp = await _put_settings(
        token, timezone="UTC", weekday_mask=sparse_mask, puzzles_per_session=6
    )
    assert put_resp.status_code == 200, put_resp.text

    game_a = await _seed_game_with_blunder(test_engine, user_id)
    game_b = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_a, _FLAW_PLY_WHITE, streak=0)
    await _seed_drill_item(test_engine, user_id, game_b, _FLAW_PLY_WHITE, streak=0)
    session_id = await _seed_session(
        test_engine,
        user_id,
        [
            (game_a, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM)),
            (game_b, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM)),
        ],
    )

    try:
        today_before = datetime.datetime.now(datetime.UTC).date()
        correct_resp = await _solve(token, session_id, 0, move_quality="good")
        wrong_resp = await _solve(token, session_id, 1, move_quality="wrong")
        today_after = datetime.datetime.now(datetime.UTC).date()
        assert correct_resp.status_code == 200, correct_resp.text
        assert wrong_resp.status_code == 200, wrong_resp.text

        item_a = await _get_drill_item(test_engine, user_id, game_a, _FLAW_PLY_WHITE)
        item_b = await _get_drill_item(test_engine, user_id, game_b, _FLAW_PLY_WHITE)
        assert item_a is not None and item_b is not None
        days = (today_before, today_after)
        assert item_a.due_date in {d + datetime.timedelta(days=CORRECT_RETRY_DAYS) for d in days}
        assert item_b.due_date in {d + datetime.timedelta(days=FAIL_RETRY_DAYS) for d in days}
        # Non-vacuous: neither stored date falls on the one scheduled weekday.
        assert sparse_mask & (1 << item_a.due_date.weekday()) == 0
        assert sparse_mask & (1 << item_b.due_date.weekday()) == 0
    finally:
        await _delete_games(test_engine, [game_a, game_b])


@pytest.mark.asyncio
async def test_solve_parks_item_at_three_never_correct(test_engine) -> None:
    """The third never-correct failure parks the item."""
    email = f"train-park-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(
        test_engine, user_id, game_id, _FLAW_PLY_WHITE, streak=0, fail_count=2, ever_correct=False
    )
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(token, session_id, 0, move_quality="wrong")
        assert resp.status_code == 200
        body = resp.json()
        assert body["item_status"] == "parked"

        item = await _get_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
        assert item is not None
        assert item.status == DrillStatus.PARKED
        assert item.fail_count == 3
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_herring_touches_no_drill_item(test_engine) -> None:
    """A red-herring solve writes a drill_solves row and creates/modifies no drill_items row."""
    email = f"train-herring-solve-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_bare_game(test_engine, user_id, "herring-solve")
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, 8, int(DrillSource.RED_HERRING))]
    )

    try:
        before = await _count_drill_items(test_engine, user_id)
        resp = await _solve(token, session_id, 0, guess="several", move_quality="good")
        assert resp.status_code == 200
        body = resp.json()
        assert body["item_status"] is None
        assert body["streak"] is None
        assert body["due_date"] is None
        after = await _count_drill_items(test_engine, user_id)
        assert after == before
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_foreign_blunder_touches_no_drill_item(test_engine) -> None:
    """A foreign-blunder solve returns puzzle_type "sharp" (read off the stranger's blob),
    source "foreign_blunder", null item_status/streak/due_date (mirrors a herring's SR
    bookkeeping absence exactly), and creates/modifies no drill_items row — the puzzle
    belongs to another user's game, never to the solver's own review queue."""
    email = f"train-foreign-solve-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        stranger_id = await add_stranger(session, label="train-foreign-solve")
        foreign_game_id = await add_foreign_blunder_game(
            session,
            owner_id=stranger_id,
            owner_rating=_FOREIGN_SOLVE_RATING,
            missed_pv_lines=FOREIGN_SHARP_PV_LINES,
        )
    session_id = await _seed_session(
        test_engine,
        user_id,
        [(foreign_game_id, FOREIGN_SEED_PLY, int(DrillSource.FOREIGN_BLUNDER))],
    )

    try:
        before = await _count_drill_items(test_engine, user_id)
        resp = await _solve(token, session_id, 0, guess="critical", move_quality="good")
        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_type"] == "sharp"
        assert body["source"] == "foreign_blunder"
        assert body["item_status"] is None
        assert body["streak"] is None
        assert body["due_date"] is None
        after = await _count_drill_items(test_engine, user_id)
        assert after == before
    finally:
        # Committed rows of another user's game must not outlive the test: the foreign draw is
        # global across users.
        await _delete_sessions(test_engine, [session_id])
        await _delete_games(test_engine, [foreign_game_id])
        async with maker() as session, session.begin():
            await session.execute(delete(User).where(User.id == stranger_id))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "pv_lines,expected_puzzle_type,guess,expected_correct_guess",
    [
        (_SHARP_PV_LINES, "sharp", "critical", True),
        (_SHARP_PV_LINES, "sharp", "several", False),
        (_MISSED_PV_LINES, "soft", "several", True),
        (_MISSED_PV_LINES, "soft", "critical", False),
    ],
)
async def test_correct_guess_computed_server_side(
    test_engine,
    pv_lines: list,
    expected_puzzle_type: str,
    guess: str,
    expected_correct_guess: bool,
) -> None:
    """The guess verdict is graded server-side from the live blob, never client-asserted."""
    assert "correct_guess" not in SolveRequest.model_fields
    assert "puzzle_type" not in SolveRequest.model_fields

    email = f"train-guess-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, missed_pv_lines=pv_lines)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(token, session_id, 0, guess=guess, move_quality="good")
        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_type"] == expected_puzzle_type
        assert body["correct_guess"] is expected_correct_guess
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_response_key_set_is_exactly_the_wire_contract(test_engine) -> None:
    """The solve body's key set is EXACTLY the nine base fields
    plus vetted_moves/graded_es_before/graded_es_after and `disagreement`.

    Equality, not membership (`set(...) == {...}`, never `in`) — mirroring
    test_pre_attempt_payload_shape's rationale: a future answer-key widening
    of this response must fail this test, not silently pass it.
    """
    email = f"train-solvekeys-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(token, session_id, 0, guess="several", move_quality="good")
        assert resp.status_code == 200
        assert set(resp.json().keys()) == {
            "correct_guess",
            "correct_move",
            "move_quality",
            "puzzle_type",
            "source",
            "item_status",
            "streak",
            "due_date",
            "session_complete",
            "vetted_moves",
            "graded_es_before",
            "graded_es_after",
            "disagreement",
        }
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_key_move_override_at_http_boundary(test_engine) -> None:
    """A solve POST asserting the WRONG tier for the
    certified key move (`_MISSED_PV_LINES`'s `su` "g8f6") comes back with the
    SERVER's tier, a one-entry vetted_moves, and a non-null graded-ES pair —
    the override is observable at the HTTP boundary, not just in the
    repository layer."""
    email = f"train-keyoverride-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(
            token, session_id, 0, guess="several", played_move="g8f6", move_quality="wrong"
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["move_quality"] == "good"  # the server's tier, not "wrong"
        assert body["correct_move"] is True
        assert body["vetted_moves"] == [{"uci": "g8f6", "quality": "good"}]
        assert body["graded_es_before"] is not None
        assert body["graded_es_after"] is not None
    finally:
        await _delete_games(test_engine, [game_id])


def test_vetted_move_material_absent_from_request_and_pre_attempt_schemas() -> None:
    """The request body and the
    pre-attempt payload must stay free of vetted-move material — beside the
    existing `correct_guess`/`puzzle_type` field assertions in
    test_correct_guess_computed_server_side."""
    for field in ("vetted_moves", "graded_es_before", "graded_es_after"):
        assert field not in SolveRequest.model_fields
        assert field not in TrainPuzzle.model_fields
    # The one new pre-attempt wire type is tier-only, the
    # expected scores never cross the wire.
    assert set(ServerGradedMove.model_fields) == {"uci", "tier"}


@pytest.mark.asyncio
async def test_solve_is_idempotent_per_position(test_engine) -> None:
    """Re-submitting the same (session_id, position) returns the first recorded result."""
    email = f"train-idem-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE, streak=0)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        first = await _solve(
            token, session_id, 0, guess="critical", played_move="e2e4", move_quality="good"
        )
        assert first.status_code == 200
        second = await _solve(
            token, session_id, 0, guess="several", played_move="d2d4", move_quality="wrong"
        )
        assert second.status_code == 200

        assert second.json()["correct_move"] == first.json()["correct_move"]
        assert second.json()["correct_guess"] == first.json()["correct_guess"]
        assert second.json()["streak"] == first.json()["streak"]

        item = await _get_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
        assert item is not None
        assert item.streak == 1  # advanced exactly once, never re-advanced or reset
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_concurrent_solve_advances_streak_once(test_engine) -> None:
    """Two concurrent solves of the same puzzle advance the streak exactly once."""
    email = f"train-concurrent-solve-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE, streak=0)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        payload = {
            "position": 0,
            "guess": "critical",
            "played_move": "e2e4",
            "move_quality": "good",
        }
        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client_a,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client_b,
        ):
            resp_a, resp_b = await asyncio.gather(
                client_a.post(
                    f"/api/train/sessions/{session_id}/solve",
                    headers={"Authorization": f"Bearer {token}"},
                    json=payload,
                ),
                client_b.post(
                    f"/api/train/sessions/{session_id}/solve",
                    headers={"Authorization": f"Bearer {token}"},
                    json=payload,
                ),
            )
        assert resp_a.status_code == 200
        assert resp_b.status_code == 200

        item = await _get_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
        assert item is not None
        assert item.streak == 1
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_foreign_session_404(test_engine) -> None:
    """A session_id belonging to another user returns 404, not that user's data."""
    email_a = f"train-owner-{uuid.uuid4().hex[:8]}@example.com"
    user_a, token_a = await _register_and_login(email_a)
    email_b = f"train-attacker-{uuid.uuid4().hex[:8]}@example.com"
    _user_b, token_b = await _register_and_login(email_b)

    game_id = await _seed_game_with_blunder(test_engine, user_a)
    await _seed_drill_item(test_engine, user_a, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_a, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(token_b, session_id, 0, move_quality="good")
        assert resp.status_code == 404
        body = resp.json()
        assert "correct_guess" not in body
        assert "streak" not in body
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_unknown_position_404(test_engine) -> None:
    """A position outside the session's frozen list returns 404."""
    email = f"train-badpos-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _solve(token, session_id, 5, move_quality="good")
        assert resp.status_code == 404
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_last_solve_completes_session(test_engine) -> None:
    """Recording the last outstanding puzzle sets the session to completed."""
    email = f"train-complete-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id_sr = await _seed_game_with_blunder(test_engine, user_id, ply=_FLAW_PLY_WHITE)
    game_id_herring = await _seed_bare_game(test_engine, user_id, "complete-herring")
    await _seed_drill_item(test_engine, user_id, game_id_sr, _FLAW_PLY_WHITE)
    # The herring MUST carry a real pool row, or it is unservable and
    # correctly excluded from `remaining` — the session would then complete on
    # the first solve and this test would assert nothing about the last one.
    pool_id = await _seed_herring_pool_row(test_engine, user_id, game_id_herring, 8)
    session_id = await _seed_session(
        test_engine,
        user_id,
        [
            (game_id_sr, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM)),
            (game_id_herring, 8, int(DrillSource.RED_HERRING)),
        ],
        herring_pool_ids={1: pool_id},
    )

    try:
        first = await _solve(token, session_id, 0, move_quality="good")
        assert first.status_code == 200
        assert first.json()["session_complete"] is False
        assert await _get_session_status(test_engine, session_id) == "open"

        second = await _solve(token, session_id, 1, guess="several", move_quality="good")
        assert second.status_code == 200
        assert second.json()["session_complete"] is True
        assert await _get_session_status(test_engine, session_id) == "completed"
    finally:
        await _delete_herring_pool_rows(test_engine, [pool_id])
        await _delete_games(test_engine, [game_id_sr, game_id_herring])


@pytest.mark.asyncio
async def test_session_completes_when_sr_item_flaw_row_vanishes_under_reclassification(
    test_engine,
) -> None:
    """An SR-source puzzle whose backing `game_flaws` row is
    reclassified away (lazy eviction, mirroring `load_session_puzzles`'s own
    posture) must not block session completion forever, even though its
    `drill_solves` row stays `solved_at IS NULL`. Deleting the `GameFlaw` row
    directly simulates the delete-then-insert reclassify path documented on
    `pool_entry_stmt`/`compose_and_materialize_session`.
    """
    email = f"train-complete-evicted-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id_sr = await _seed_game_with_blunder(test_engine, user_id, ply=_FLAW_PLY_WHITE)
    game_id_herring = await _seed_bare_game(test_engine, user_id, "complete-evicted-herring")
    await _seed_drill_item(test_engine, user_id, game_id_sr, _FLAW_PLY_WHITE)
    # A real pool row keeps the herring servable, so this test still
    # isolates the SR-eviction path it exists to pin (an unservable herring
    # would complete the session on its own and mask the eviction).
    pool_id = await _seed_herring_pool_row(test_engine, user_id, game_id_herring, 8)
    session_id = await _seed_session(
        test_engine,
        user_id,
        [
            (game_id_sr, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM)),
            (game_id_herring, 8, int(DrillSource.RED_HERRING)),
        ],
        herring_pool_ids={1: pool_id},
    )

    # Simulate reclassification evicting the SR item's backing flaw row —
    # its drill_solves row (position 0) now stays solved_at IS NULL forever,
    # since load_session_puzzles will never serve it again.
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        async with session.begin():
            await session.execute(
                delete(GameFlaw).where(
                    GameFlaw.user_id == user_id,
                    GameFlaw.game_id == game_id_sr,
                    GameFlaw.ply == _FLAW_PLY_WHITE,
                )
            )

    try:
        # Only the herring (position 1) is servable now — solving it must
        # complete the session, not leave it "open" forever waiting on the
        # now-unreachable SR item.
        resp = await _solve(token, session_id, 1, guess="several", move_quality="good")
        assert resp.status_code == 200
        assert resp.json()["session_complete"] is True
        assert await _get_session_status(test_engine, session_id) == "completed"
    finally:
        await _delete_herring_pool_rows(test_engine, [pool_id])
        await _delete_games(test_engine, [game_id_sr, game_id_herring])


# ---------------------------------------------------------------------------
# GET /sessions/{session_id}/puzzles/{position}/reveal
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reveal_409_before_attempt(test_engine) -> None:
    """The reveal gate returns 409 with no answer-key fields before the attempt."""
    email = f"train-reveal-409-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 409
        body = resp.json()
        assert "best_move" not in body
        assert "puzzle_type" not in body
        assert "pv" not in body  # The stored best line is no exception to the gate
        # The game move's UCI counterpart is no exception either.
        assert "played_in_game_move_uci" not in body
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_reveal_played_in_game_move_uci_normal_move(test_engine) -> None:
    """A normal (4-char) move_san reveals its 4-character UCI."""
    email = f"train-reveal-uci-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, missed_pv_lines=_SHARP_PV_LINES)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    await _seed_position_meta(
        test_engine, user_id, game_id, _FLAW_PLY_WHITE, best_move="b5a4", move_san="Ba4"
    )
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        solved = await _solve(token, session_id, 0, guess="critical", move_quality="good")
        assert solved.status_code == 200

        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 200
        body = resp.json()
        assert body["played_in_game_san"] == "Ba4"
        assert body["played_in_game_move_uci"] == "b5a4"
    finally:
        await _delete_games(test_engine, [game_id])


# A classic double-pawn-promotion race: at ply 8 (before White's 5th move),
# White's g7 pawn can only promote by capturing the still-unmoved h8 rook —
# "gxh8=Q" -> UCI "g7h8q" (5 chars), the promotion case the 4-char normal-move
# test above cannot exercise.
_PROMOTION_PGN = "1. h4 a5 2. h5 a4 3. h6 a3 4. hxg7 axb2 5. gxh8=Q bxa1=Q *"
_PROMOTION_PLY = 8


@pytest.mark.asyncio
async def test_reveal_played_in_game_move_uci_promotion(test_engine) -> None:
    """A 5-char promotion move_san reveals its 5-character UCI.

    A red herring's reveal FEN now comes EXCLUSIVELY off
    its `herring_pool` row (never `game.pgn`), so this uses an SR item — the
    source this PGN-derived-FEN path still applies to — rather than the
    RED_HERRING source. The UCI
    derivation logic under test is source-agnostic.
    """
    email = f"train-reveal-uci-promo-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_pgn(test_engine, user_id, _PROMOTION_PGN, "promo")
    await _seed_drill_item(test_engine, user_id, game_id, _PROMOTION_PLY)
    await _seed_position_meta(
        test_engine, user_id, game_id, _PROMOTION_PLY, best_move="g7h8q", move_san="gxh8=Q"
    )
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _PROMOTION_PLY, int(DrillSource.SR_ITEM))]
    )

    try:
        solved = await _solve(token, session_id, 0, guess="several", move_quality="good")
        assert solved.status_code == 200

        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 200
        body = resp.json()
        assert body["played_in_game_san"] == "gxh8=Q"
        assert body["played_in_game_move_uci"] == "g7h8q"
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_reveal_200_after_attempt(test_engine) -> None:
    """Once solved, reveal returns 200 with the correct puzzle_type/source.

    No best_move/best_move_san/pv assertions here — see
    test_reveal_key_set_excludes_stored_answer_key_fields for the standing
    exact-key-set assertion covering their removal.
    """
    email = f"train-reveal-200-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, missed_pv_lines=_SHARP_PV_LINES)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    await _seed_position_meta(
        test_engine, user_id, game_id, _FLAW_PLY_WHITE, best_move="b5a4", move_san="Ba4"
    )
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        solved = await _solve(token, session_id, 0, guess="critical", move_quality="good")
        assert solved.status_code == 200

        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_type"] == "sharp"
        assert body["source"] == "sr_item"
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_reveal_key_set_excludes_stored_answer_key_fields(test_engine) -> None:
    """The reveal response's key set is the standing assertion
    that no stored engine line/eval (best_move/best_move_san/pv) ever creeps
    back in — the client grading engine is the sole source of those numbers.

    The same equality assertion now ALSO proves the
    reveal body stays byte-identical to its pre-211 nine fields — no
    vetted-move material moves through this endpoint (the solve response is
    the only carrier), so the
    reveal GET's 409 race stays moot because there is no key material here
    to race for.
    """
    email = f"train-reveal-keyset-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, missed_pv_lines=_SHARP_PV_LINES)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    await _seed_position_meta(
        test_engine, user_id, game_id, _FLAW_PLY_WHITE, best_move="b5a4", move_san="Ba4"
    )
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        solved = await _solve(token, session_id, 0, guess="critical", move_quality="good")
        assert solved.status_code == 200

        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 200
        assert set(resp.json().keys()) == {
            "game_id",
            "ply",
            "fen",
            "played_in_game_san",
            "played_in_game_move_uci",
            "puzzle_type",
            "source",
            "has_tactic_lines",
            # The flaw block (Phase 264): the "???" flag, the type line and the gated tags, never
            # an engine line or eval. Null for a herring.
            "flaw",
            # Neutral facts of a stranger's game: null for every source but a foreign blunder.
            "game_info",
        }
        assert resp.json()["game_info"] is None
        # An unscored flaw row with no tags and no stored lines: an empty block, never null.
        assert resp.json()["flaw"] == {
            "facepalm_score": None,
            "facepalm_type": None,
            "type_line": None,
            "allowed_tactic": None,
            "missed_tactic": None,
        }
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_reveal_herring_reports_herring_type(test_engine) -> None:
    """A solved red herring reveals puzzle_type "herring", source
    "red_herring"."""
    email = f"train-reveal-herring-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_bare_game(test_engine, user_id, "reveal-herring")
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, 8, int(DrillSource.RED_HERRING))]
    )

    try:
        solved = await _solve(token, session_id, 0, guess="several", move_quality="good")
        assert solved.status_code == 200

        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_type"] == "herring"
        assert body["source"] == "red_herring"
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_reveal_legacy_filler_returns_404(test_engine) -> None:
    """A solved retired lichess filler (source 2) cannot be revealed: the set that held its FEN
    is gone, so the reveal answers 404 like an orphaned own puzzle (Phase 263 D-03)."""
    email = f"train-reveal-legacy-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    session_id = await _seed_session(
        test_engine,
        user_id,
        [(None, 0, int(DrillSource.LEGACY_SHARP_FILLER))],
    )

    try:
        solved = await _solve(token, session_id, 0, guess="critical", move_quality="good")
        assert solved.status_code == 200
        assert solved.json()["source"] == "sharp_filler"

        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 404
    finally:
        # Direct delete: there is no game_id to clean up, so only the session rows go.
        await _delete_sessions(test_engine, [session_id])


@pytest.mark.asyncio
async def test_reveal_cross_user_herring_hides_game_move_and_no_owner_scope_leak(
    test_engine,
) -> None:
    """A herring drawn from user
    B's game, solved by user A, reveals with NO in-game move. `herring_pool`
    is globally shared and identity-blind, so a herring's `game_id`
    usually points at a stranger's game; widening the `GamePosition` lookup
    to the source game's OWNER would make the reveal label a move user A never
    played "Played in game" (observed in prod as the card "Best move / Played in
    game: a3"). Ownership is the gate: B's move stays hidden from A.
    The response key set stays exactly the standing `PuzzleRevealResponse`
    contract.
    """
    email_a = f"train-herring-crossuser-a-{uuid.uuid4().hex[:8]}@example.com"
    user_a, token_a = await _register_and_login(email_a)
    email_b = f"train-herring-crossuser-b-{uuid.uuid4().hex[:8]}@example.com"
    user_b, _token_b = await _register_and_login(email_b)

    game_id_b = await _seed_bare_game(test_engine, user_b, "crossuser-herring")
    await _seed_position_meta(test_engine, user_b, game_id_b, 8, best_move="e2e4", move_san="e4")
    pool_id = await _seed_herring_pool_row(
        test_engine,
        user_b,
        game_id_b,
        8,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        arriving_move_uci="d7d5",
    )
    session_id = await _seed_session(
        test_engine,
        user_a,
        [(game_id_b, 8, int(DrillSource.RED_HERRING))],
        herring_pool_ids={0: pool_id},
    )

    try:
        solved = await _solve(token_a, session_id, 0, guess="several", move_quality="good")
        assert solved.status_code == 200

        resp = await _reveal(token_a, session_id, 0)
        assert resp.status_code == 200
        body = resp.json()
        # B's game move is NOT shown: A never played it, so there is no
        # "played in game" move to report. The seeded row exists and B's
        # game is perfectly alive — only the ownership gate suppresses it.
        assert body["played_in_game_san"] is None
        assert body["played_in_game_move_uci"] is None
        # No field beyond the standing contract — nothing about B's game leaks.
        assert set(body.keys()) == {
            "game_id",
            "ply",
            "fen",
            "played_in_game_san",
            "played_in_game_move_uci",
            "puzzle_type",
            "source",
            "has_tactic_lines",
            # The flaw block (Phase 264): the "???" flag, the type line and the gated tags, never
            # an engine line or eval. Null for a herring.
            "flaw",
            # Neutral facts of a stranger's game: null for every source but a foreign blunder.
            "game_info",
        }
        assert resp.json()["game_info"] is None
        # A herring's game move is good: no flaw block at all.
        assert resp.json()["flaw"] is None
    finally:
        await _delete_herring_pool_rows(test_engine, [pool_id])
        await _delete_games(test_engine, [game_id_b])


@pytest.mark.asyncio
async def test_reveal_own_game_herring_still_shows_game_move(test_engine) -> None:
    """Companion to the cross-user test above: the gate is
    OWNERSHIP, not "suppress the label for every herring". A herring drawn
    from the solving user's OWN game is a position they really did play, so
    the in-game move is still reported. Without this test the ownership fix
    is indistinguishable from a blanket `source != RED_HERRING` suppression.
    """
    email = f"train-herring-owngame-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)

    game_id = await _seed_bare_game(test_engine, user_id, "owngame-herring")
    await _seed_position_meta(test_engine, user_id, game_id, 8, best_move="e2e4", move_san="e4")
    pool_id = await _seed_herring_pool_row(
        test_engine,
        user_id,
        game_id,
        8,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        arriving_move_uci="d7d5",
    )
    session_id = await _seed_session(
        test_engine,
        user_id,
        [(game_id, 8, int(DrillSource.RED_HERRING))],
        herring_pool_ids={0: pool_id},
    )

    try:
        solved = await _solve(token, session_id, 0, guess="several", move_quality="good")
        assert solved.status_code == 200

        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 200
        body = resp.json()
        assert body["puzzle_type"] == "herring"
        assert body["played_in_game_san"] == "e4"
        assert body["played_in_game_move_uci"] == "e2e4"
    finally:
        await _delete_herring_pool_rows(test_engine, [pool_id])
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_reveal_survives_source_game_deletion(test_engine) -> None:
    """A herring's source game deletion nulls `game_id` (real
    `ON DELETE SET NULL`) but the reveal still succeeds — FEN comes off the
    `herring_pool` row, `game_id` reports `None`, and `played_in_game_san`
    degrades to `None` rather than the reveal 404ing.
    """
    email = f"train-reveal-orphan-herring-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_bare_game(test_engine, user_id, "reveal-orphan-herring")
    pool_id = await _seed_herring_pool_row(
        test_engine,
        user_id,
        game_id,
        8,
        fen="8/8/8/8/8/8/8/K6k w - - 0 1",
        arriving_move_uci="a1a2",
    )
    session_id = await _seed_session(
        test_engine,
        user_id,
        [(game_id, 8, int(DrillSource.RED_HERRING))],
        herring_pool_ids={0: pool_id},
    )

    try:
        solved = await _solve(token, session_id, 0, guess="several", move_quality="good")
        assert solved.status_code == 200

        # Delete the source game via the real FK policy — never null the
        # column by hand, which would prove nothing about ON DELETE SET NULL.
        await _delete_games(test_engine, [game_id])

        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 200
        body = resp.json()
        assert body["game_id"] is None
        assert body["fen"] == "8/8/8/8/8/8/8/K6k w - - 0 1"
        assert body["played_in_game_san"] is None
        assert body["played_in_game_move_uci"] is None
        assert body["puzzle_type"] == "herring"
        assert body["source"] == "red_herring"
    finally:
        await _delete_herring_pool_rows(test_engine, [pool_id])


@pytest.mark.asyncio
async def test_reveal_orphaned_sr_row_returns_not_found(test_engine) -> None:
    """An SR item solved BEFORE its source game is deleted returns
    `"not_found"` on reveal after the deletion — the same outcome as the former CASCADE
    outcome (the whole `drill_solves` row, and therefore this query's
    result, used to not exist at all). There is no "reveal an orphaned SR
    item" state; the puzzle simply cannot be re-shown once its source game
    is gone.
    """
    email = f"train-reveal-orphan-sr-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    solved = await _solve(token, session_id, 0, guess="critical", move_quality="good")
    assert solved.status_code == 200

    # Delete the source game via the real FK policy AFTER the solve is
    # already recorded — never null the column by hand.
    await _delete_games(test_engine, [game_id])

    resp = await _reveal(token, session_id, 0)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_reveal_foreign_session_404(test_engine) -> None:
    """A session id belonging to a second registered user returns 404."""
    email_a = f"train-reveal-owner-{uuid.uuid4().hex[:8]}@example.com"
    user_a, token_a = await _register_and_login(email_a)
    email_b = f"train-reveal-attacker-{uuid.uuid4().hex[:8]}@example.com"
    _user_b, token_b = await _register_and_login(email_b)

    game_id = await _seed_game_with_blunder(test_engine, user_a)
    await _seed_drill_item(test_engine, user_a, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_a, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        solved = await _solve(token_a, session_id, 0, move_quality="good")
        assert solved.status_code == 200

        resp = await _reveal(token_b, session_id, 0)
        assert resp.status_code == 404
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_reveal_unknown_position_404(test_engine) -> None:
    """A position outside the session's frozen list returns 404."""
    email = f"train-reveal-badpos-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )

    try:
        resp = await _reveal(token, session_id, 5)
        assert resp.status_code == 404
    finally:
        await _delete_games(test_engine, [game_id])


# Flaw facts scoring ~1.00 and ~0.09 at the library lambda: far from the 0.7 facepalm cut.
_FACEPALM_HIGH_FACTS: dict[str, float] = {
    "maia_played_prob": 0.02,
    "material_loss": 9.0,
    "material_missed": 0.0,
    "maia_best_prob": 0.9,
    "maia_best_reply_prob": 0.9,
}
_FACEPALM_LOW_FACTS: dict[str, float] = {
    "maia_played_prob": 0.6,
    "material_loss": 1.0,
    "material_missed": 0.0,
    "maia_best_prob": 0.1,
    "maia_best_reply_prob": 0.1,
}
_SEVERITY_MISTAKE = 1


# What the flaw block's facepalm fields should read: None (no score), or the score's side of
# the 70% cut plus the type.
_FacepalmExpectation = tuple[Literal["high", "low"], Literal["allowed_loss", "missed_win"]] | None


@pytest.mark.asyncio
async def test_reveal_game_move_facepalm_score_and_type(test_engine) -> None:
    """flaw.facepalm_score / facepalm_type (264 D-23): the library's live score and type for a
    scored blunder, either side of the 70% cut; both None for a mistake whatever its facts and
    for an unscored blunder."""
    email = f"train-reveal-facepalm-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    cases: list[tuple[dict[str, float | int | None], _FacepalmExpectation]] = [
        (dict(_FACEPALM_HIGH_FACTS), ("high", "allowed_loss")),
        (dict(_FACEPALM_LOW_FACTS), ("low", "allowed_loss")),
        (
            {**_FACEPALM_HIGH_FACTS, "material_loss": 0.0, "material_missed": 9.0},
            ("high", "missed_win"),
        ),
        ({**_FACEPALM_HIGH_FACTS, "severity": _SEVERITY_MISTAKE}, None),
        ({**_FACEPALM_HIGH_FACTS, "maia_played_prob": None}, None),
    ]
    game_ids: list[int] = []
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    try:
        for values, expected in cases:
            game_id = await _seed_game_with_blunder(test_engine, user_id)
            game_ids.append(game_id)
            async with session_maker() as session, session.begin():
                await session.execute(
                    update(GameFlaw).where(GameFlaw.game_id == game_id).values(**values)
                )
            await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
            session_id = await _seed_session(
                test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
            )
            # A single-puzzle session completes on its solve, freeing the open-session slot.
            solved = await _solve(token, session_id, 0, move_quality="good")
            assert solved.status_code == 200

            resp = await _reveal(token, session_id, 0)
            assert resp.status_code == 200
            flaw = resp.json()["flaw"]
            assert "facepalm" not in flaw
            if expected is None:
                assert (flaw["facepalm_score"], flaw["facepalm_type"]) == (None, None), values
                continue
            side, facepalm_type = expected
            score = flaw["facepalm_score"]
            assert isinstance(score, float) and 0.0 <= score <= 1.0, values
            assert (score >= FACEPALM_STATS_MIN) is (side == "high"), (values, score)
            assert flaw["facepalm_type"] == facepalm_type, values
    finally:
        await _delete_games(test_engine, game_ids)


# ---------------------------------------------------------------------------
# Phase 264: the reveal's flaw block (type line and gated tactic tags)
# ---------------------------------------------------------------------------

# Stored refutation lines after 4.Ba4 (the flaw at _FLAW_PLY_WHITE). Black wins the bishop for a
# pawn (swing 2 at the deepest settled depth), or wins a pawn only (swing 1).
_REFUTATION_SWING_TWO_PV = "b7b5 b1c3 b5a4 c3a4 g8f6 d2d3 f8e7 e1g1"
_REFUTATION_SWING_ONE_PV = "g8f6 d2d3 f6e4 e1g1 e4f6 b1c3 f8e7 h2h3"
_TAG_FORK = 1
_TAG_PIN = 3
_TAG_FORK_DEPTH = 1
_TAG_PIN_DEPTH = 2
_CONFIDENCE_FLOOR = 70
# Below -MATE_LADDER_LOPSIDED_CP for White: the pre-move position is already decided lost.
_DECIDED_LOST_CP = -900


async def _reveal_flaw_block(
    test_engine,
    *,
    label: str,
    flaw_values: dict[str, float | int | None],
    refutation_pv: str | None = None,
    prior_eval_cp: int = _WINNABLE_CP,
) -> dict[str, Any]:
    """Seed one own puzzle with the given flaw columns and stored line, solve it, reveal it."""
    email = f"train-reveal-{label}-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    game_id = await _seed_game_with_blunder(test_engine, user_id, prior_eval_cp=prior_eval_cp)
    try:
        session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with session_maker() as session, session.begin():
            if flaw_values:
                await session.execute(
                    update(GameFlaw).where(GameFlaw.game_id == game_id).values(**flaw_values)
                )
        await _seed_position_meta(
            test_engine, user_id, game_id, _FLAW_PLY_WHITE, best_move="b5a4", move_san="Ba4"
        )
        if refutation_pv is not None:
            await _seed_position_meta(
                test_engine,
                user_id,
                game_id,
                _FLAW_PLY_WHITE + 1,
                best_move=refutation_pv.split()[0],
                move_san="Nf6",
                pv=refutation_pv,
            )
        await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
        session_id = await _seed_session(
            test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
        )
        solved = await _solve(token, session_id, 0, move_quality="good")
        assert solved.status_code == 200
        resp = await _reveal(token, session_id, 0)
        assert resp.status_code == 200
        flaw: dict[str, Any] = resp.json()["flaw"]
        return flaw
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pv", "material", "expected"),
    [
        (_REFUTATION_SWING_TWO_PV, (3.0, 0.0), "allowed_material"),
        (_REFUTATION_SWING_ONE_PV, (3.0, 0.0), None),
        # A row without material_loss has no side and no line, whatever the stored line shows.
        (_REFUTATION_SWING_TWO_PV, (None, None), None),
        # No stored line at ply + 1: nothing settles.
        (None, (3.0, 0.0), None),
    ],
    ids=["swing-2", "swing-1", "no-material-loss", "no-stored-line"],
)
async def test_reveal_type_line_follows_the_swing_rule(
    test_engine, pv: str | None, material: tuple[float | None, float | None], expected: str | None
) -> None:
    """AC-5: the reveal replays the stored line. The seeded row carries no Maia columns, so it is
    unscored, and still gets its line when material_loss is known."""
    flaw = await _reveal_flaw_block(
        test_engine,
        label="type",
        flaw_values={"material_loss": material[0], "material_missed": material[1]},
        refutation_pv=pv,
    )
    assert flaw["type_line"] == expected
    # Unscored: no score and no type for the badge's popover (264 D-23).
    assert (flaw["facepalm_score"], flaw["facepalm_type"]) == (None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("confidence", "prior_eval_cp", "visible"),
    [
        (_CONFIDENCE_FLOOR - 1, _WINNABLE_CP, False),
        (_CONFIDENCE_FLOOR, _WINNABLE_CP, True),
        (_CONFIDENCE_FLOOR, _DECIDED_LOST_CP, False),
    ],
    ids=["confidence-69", "confidence-70", "decided-lost"],
)
async def test_reveal_tactic_slots_pass_the_strip_gate(
    test_engine, confidence: int, prior_eval_cp: int, visible: bool
) -> None:
    """AC-7: confidence 69 is nulled, 70 passes, a decided-lost pre-move position nulls both."""
    flaw = await _reveal_flaw_block(
        test_engine,
        label="tags",
        flaw_values={
            "allowed_tactic_motif": _TAG_FORK,
            "allowed_tactic_confidence": confidence,
            "allowed_tactic_depth": _TAG_FORK_DEPTH,
            "missed_tactic_motif": _TAG_PIN,
            "missed_tactic_confidence": confidence,
            "missed_tactic_depth": _TAG_PIN_DEPTH,
        },
        prior_eval_cp=prior_eval_cp,
    )
    if visible:
        assert flaw["allowed_tactic"] == {"motif": "fork", "depth": _TAG_FORK_DEPTH}
        assert flaw["missed_tactic"] == {"motif": "pin", "depth": _TAG_PIN_DEPTH}
    else:
        assert flaw["allowed_tactic"] is None
        assert flaw["missed_tactic"] is None


@pytest.mark.asyncio
async def test_reveal_has_tactic_lines_flag(test_engine) -> None:
    """has_tactic_lines flips True only when the flaw carries a tactic tag."""
    email = f"train-reveal-tactic-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)

    tagged_game_id = await _seed_game_with_blunder(test_engine, user_id, missed_tactic_motif=1)
    await _seed_drill_item(test_engine, user_id, tagged_game_id, _FLAW_PLY_WHITE)
    session_tagged = await _seed_session(
        test_engine, user_id, [(tagged_game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )
    solved_tagged = await _solve(token, session_tagged, 0, move_quality="good")
    assert solved_tagged.status_code == 200
    # Single-puzzle session -> immediately completed, freeing the
    # at-most-one-open-session slot before the second session is seeded.
    assert solved_tagged.json()["session_complete"] is True

    untagged_game_id = await _seed_game_with_blunder(test_engine, user_id)
    await _seed_drill_item(test_engine, user_id, untagged_game_id, _FLAW_PLY_WHITE)
    session_untagged = await _seed_session(
        test_engine, user_id, [(untagged_game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )
    solved_untagged = await _solve(token, session_untagged, 0, move_quality="good")
    assert solved_untagged.status_code == 200

    try:
        tagged_resp = await _reveal(token, session_tagged, 0)
        untagged_resp = await _reveal(token, session_untagged, 0)

        assert tagged_resp.status_code == 200
        assert untagged_resp.status_code == 200
        assert tagged_resp.json()["has_tactic_lines"] is True
        assert untagged_resp.json()["has_tactic_lines"] is False
    finally:
        await _delete_games(test_engine, [tagged_game_id, untagged_game_id])


# ---------------------------------------------------------------------------
# GET/PUT /train/settings
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_settings_creates_defaults_on_first_touch(test_engine) -> None:
    """First GET creates and returns the defaults in one call."""
    email = f"train-settings-default-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    resp = await _get_settings(token)
    assert resp.status_code == 200
    # Defaults: weekday_mask=127, puzzles_per_session=6 — see
    # app.services.train_scheduler.DEFAULT_WEEKDAY_MASK.
    # reminder_enabled/reminder_hour default to
    # False/18 — see DEFAULT_REMINDER_ENABLED/DEFAULT_REMINDER_HOUR.
    # reminder_intent_at defaults to None — a brand-new
    # user has never expressed install intent.
    # intro_seen_at/sr_explained_at default to None
    # and reveal_tour_stage defaults to 0 — a brand-new user
    # has never seen any onboarding stepper (no backfill).
    assert resp.json() == {
        "timezone": "UTC",
        "weekday_mask": 127,
        "puzzles_per_session": 6,
        "blunder_check_per_session": 6,
        "blunder_check_level": None,
        "threat_check_per_session": 0,
        "sparring_games_per_day": 0,
        "reminder_enabled": False,
        "reminder_hour": 18,
        "reminder_intent_at": None,
        "intro_seen_at": None,
        "sr_explained_at": None,
        "reveal_tour_stage": 0,
        "has_mobile_subscription": False,
    }


@pytest.mark.asyncio
async def test_get_settings_reports_mobile_subscription_from_user_agent(test_engine) -> None:
    """`has_mobile_subscription` is derived from the
    stored User-Agent of the account's push subscriptions — a desktop UA keeps
    it False, a phone UA flips it True, and the fact is account-wide (the GET
    carries no device context of its own)."""
    from app.repositories import push_repository

    email = f"train-settings-mobile-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)

    async with session_maker() as session:
        await push_repository.upsert_subscription(
            session,
            user_id=user_id,
            endpoint=f"https://push.example/{uuid.uuid4().hex}",
            p256dh="p",
            auth="a",
            user_agent="Mozilla/5.0 (X11; Linux x86_64) Chrome/140",
        )
        await session.commit()
    assert (await _get_settings(token)).json()["has_mobile_subscription"] is False

    async with session_maker() as session:
        await push_repository.upsert_subscription(
            session,
            user_id=user_id,
            endpoint=f"https://push.example/{uuid.uuid4().hex}",
            p256dh="p",
            auth="a",
            user_agent="Mozilla/5.0 (Linux; Android 15) Chrome/140 Mobile",
        )
        await session.commit()
    assert (await _get_settings(token)).json()["has_mobile_subscription"] is True


@pytest.mark.asyncio
async def test_get_settings_is_idempotent(test_engine) -> None:
    """Two GETs create exactly one train_settings row."""
    from app.models.train_settings import TrainSettings

    email = f"train-settings-idem-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)

    first = await _get_settings(token)
    second = await _get_settings(token)
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()

    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        count = (
            await session.execute(
                select(func.count())
                .select_from(TrainSettings)
                .where(TrainSettings.user_id == user_id)
            )
        ).scalar_one()
    assert count == 1


@pytest.mark.asyncio
async def test_put_settings_persists_and_round_trips(test_engine) -> None:
    """A PUT persists and a subsequent GET returns exactly what was stored."""
    email = f"train-settings-put-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    put_resp = await _put_settings(
        token,
        timezone="America/New_York",
        weekday_mask=0b0010101,
        puzzles_per_session=8,
        reminder_enabled=True,
        reminder_hour=7,
    )
    assert put_resp.status_code == 200
    assert put_resp.json() == {
        "timezone": "America/New_York",
        "weekday_mask": 0b0010101,
        "puzzles_per_session": 8,
        "blunder_check_per_session": 6,
        "blunder_check_level": None,
        "threat_check_per_session": 0,
        "sparring_games_per_day": 0,
        "reminder_enabled": True,
        "reminder_hour": 7,
        "reminder_intent_at": None,
        "intro_seen_at": None,
        "sr_explained_at": None,
        "reveal_tour_stage": 0,
        "has_mobile_subscription": False,
    }

    get_resp = await _get_settings(token)
    assert get_resp.status_code == 200
    assert get_resp.json() == put_resp.json()


@pytest.mark.asyncio
async def test_put_settings_rejects_bad_timezone_422(test_engine) -> None:
    """An unresolvable IANA timezone is rejected 422 and never persisted."""
    email = f"train-settings-badtz-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    good = await _put_settings(
        token, timezone="Europe/Zurich", weekday_mask=0, puzzles_per_session=12
    )
    assert good.status_code == 200

    bad = await _put_settings(token, timezone="Not/AZone", weekday_mask=0, puzzles_per_session=12)
    assert bad.status_code == 422

    get_resp = await _get_settings(token)
    assert get_resp.json()["timezone"] == "Europe/Zurich"


@pytest.mark.asyncio
async def test_put_settings_rejects_out_of_range_mask_422(test_engine) -> None:
    """A weekday_mask outside [0, 127] is rejected 422."""
    email = f"train-settings-badmask-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    resp = await _put_settings(token, timezone="UTC", weekday_mask=128, puzzles_per_session=12)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_put_settings_rejects_out_of_range_reminder_hour_422(test_engine) -> None:
    """A reminder_hour outside [0, 23] is rejected 422 by Pydantic
    before any SQL runs, on both boundaries."""
    email = f"train-settings-badhour-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    too_high = await _put_settings(
        token,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=True,
        reminder_hour=24,
    )
    assert too_high.status_code == 422

    too_low = await _put_settings(
        token,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_enabled=True,
        reminder_hour=-1,
    )
    assert too_low.status_code == 422


@pytest.mark.asyncio
async def test_guest_settings_round_trip_200(test_engine) -> None:
    """A guest account gets 200 on both GET and PUT
    /train/settings, and the PUT's echoed weekday_mask/puzzles_per_session
    match what was sent."""
    email = f"train-settings-guest-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    await _set_guest(test_engine, user_id)

    get_resp = await _get_settings(token)
    assert get_resp.status_code == 200

    put_resp = await _put_settings(token, timezone="UTC", weekday_mask=17, puzzles_per_session=8)
    assert put_resp.status_code == 200
    put_body = put_resp.json()
    assert put_body["weekday_mask"] == 17
    assert put_body["puzzles_per_session"] == 8


# ---------------------------------------------------------------------------
# POST /train/onboarding/{step}
# ---------------------------------------------------------------------------


async def _stamp_onboarding(token: str, step: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(
            f"/api/train/onboarding/{step}", headers={"Authorization": f"Bearer {token}"}
        )


@pytest.mark.asyncio
async def test_guest_onboarding_stamp_200(test_engine) -> None:
    """A guest gets 200 on the stamp
    endpoint, and a second GET /train/settings shows the stamped column
    non-null."""
    email = f"train-onboarding-guest-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    await _set_guest(test_engine, user_id)

    resp = await _stamp_onboarding(token, "intro")
    assert resp.status_code == 200

    get_resp = await _get_settings(token)
    assert get_resp.status_code == 200
    assert get_resp.json()["intro_seen_at"] is not None


@pytest.mark.asyncio
async def test_onboarding_unknown_step_422_no_db_write(test_engine) -> None:
    """An unknown step name is rejected 422 by FastAPI's Literal path-param
    validation before the handler body runs — no DB write, both timestamps
    stay NULL and the reveal-tour stage stays 0."""
    email = f"train-onboarding-bogus-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    resp = await _stamp_onboarding(token, "bogus")
    assert resp.status_code == 422

    get_resp = await _get_settings(token)
    assert get_resp.json()["intro_seen_at"] is None
    assert get_resp.json()["reveal_tour_stage"] == 0
    assert get_resp.json()["sr_explained_at"] is None


@pytest.mark.asyncio
async def test_onboarding_stamps_matching_column_others_stay_null(test_engine) -> None:
    """A valid POST sets the matching state and returns it on the response
    body; the timestamps stay NULL for a tour step."""
    email = f"train-onboarding-single-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    resp = await _stamp_onboarding(token, "reveal_tour_1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["reveal_tour_stage"] == 1
    assert body["intro_seen_at"] is None
    assert body["sr_explained_at"] is None


@pytest.mark.asyncio
async def test_onboarding_replay_leaves_first_timestamp_unchanged(test_engine) -> None:
    """A replayed POST for the same step leaves the first recorded timestamp
    unchanged (first-write-wins)."""
    email = f"train-onboarding-replay-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    first = await _stamp_onboarding(token, "intro")
    assert first.status_code == 200
    first_stamp = first.json()["intro_seen_at"]
    assert first_stamp is not None

    second = await _stamp_onboarding(token, "intro")
    assert second.status_code == 200
    assert second.json()["intro_seen_at"] == first_stamp


@pytest.mark.asyncio
async def test_onboarding_each_step_writes_only_its_own_column(test_engine) -> None:
    """Each step name writes its own state and no other: the timestamp steps
    leave the tour stage alone, and the tour step leaves both timestamps alone."""
    email = f"train-onboarding-allthree-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    intro_resp = await _stamp_onboarding(token, "intro")
    assert intro_resp.status_code == 200
    body = intro_resp.json()
    assert body["intro_seen_at"] is not None
    assert body["reveal_tour_stage"] == 0
    assert body["sr_explained_at"] is None

    tour_resp = await _stamp_onboarding(token, "reveal_tour_1")
    assert tour_resp.status_code == 200
    body = tour_resp.json()
    assert body["intro_seen_at"] is not None
    assert body["reveal_tour_stage"] == 1
    assert body["sr_explained_at"] is None

    sr_resp = await _stamp_onboarding(token, "sr_explained")
    assert sr_resp.status_code == 200
    body = sr_resp.json()
    assert body["intro_seen_at"] is not None
    assert body["reveal_tour_stage"] == 1
    assert body["sr_explained_at"] is not None


@pytest.mark.asyncio
async def test_onboarding_reveal_tour_advances_in_order(test_engine) -> None:
    """reveal_tour_1, _2, _3 advance the stage 0 -> 1 -> 2 -> 3."""
    email = f"train-onboarding-tour-order-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    assert (await _get_settings(token)).json()["reveal_tour_stage"] == 0
    for step, expected_stage in (
        ("reveal_tour_1", 1),
        ("reveal_tour_2", 2),
        ("reveal_tour_3", 3),
    ):
        resp = await _stamp_onboarding(token, step)
        assert resp.status_code == 200
        assert resp.json()["reveal_tour_stage"] == expected_stage

    assert (await _get_settings(token)).json()["reveal_tour_stage"] == 3


@pytest.mark.asyncio
async def test_onboarding_reveal_tour_out_of_order_is_noop(test_engine) -> None:
    """A stage advances to N only from N-1, so POSTing reveal_tour_2 or
    _3 on a stage-0 account returns 200 and leaves the stage at 0."""
    email = f"train-onboarding-tour-skip-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    for step in ("reveal_tour_2", "reveal_tour_3"):
        resp = await _stamp_onboarding(token, step)
        assert resp.status_code == 200
        assert resp.json()["reveal_tour_stage"] == 0

    assert (await _get_settings(token)).json()["reveal_tour_stage"] == 0


@pytest.mark.asyncio
async def test_onboarding_reveal_tour_replay_never_moves_backwards(test_engine) -> None:
    """A replayed reveal_tour_1 leaves stage 1; at stage 3 a stale
    reveal_tour_1 (or _2) leaves stage 3 — the stage never moves backwards."""
    email = f"train-onboarding-tour-replay-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    assert (await _stamp_onboarding(token, "reveal_tour_1")).json()["reveal_tour_stage"] == 1
    assert (await _stamp_onboarding(token, "reveal_tour_1")).json()["reveal_tour_stage"] == 1

    await _stamp_onboarding(token, "reveal_tour_2")
    await _stamp_onboarding(token, "reveal_tour_3")
    assert (await _get_settings(token)).json()["reveal_tour_stage"] == 3

    for step in ("reveal_tour_1", "reveal_tour_2", "reveal_tour_3"):
        resp = await _stamp_onboarding(token, step)
        assert resp.status_code == 200
        assert resp.json()["reveal_tour_stage"] == 3


@pytest.mark.asyncio
async def test_onboarding_retired_walkthrough_step_is_422(test_engine) -> None:
    """The retired `reveal_walkthrough` step name left the Literal on purpose
    (hard cut, no compat shim), so FastAPI 422s it and nothing is written."""
    email = f"train-onboarding-retired-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    resp = await _stamp_onboarding(token, "reveal_walkthrough")
    assert resp.status_code == 422

    body = (await _get_settings(token)).json()
    assert body["reveal_tour_stage"] == 0
    assert body["intro_seen_at"] is None
    assert body["sr_explained_at"] is None


@pytest.mark.asyncio
async def test_get_settings_exposes_onboarding_state(test_engine) -> None:
    """GET /train/settings exposes both onboarding timestamps and the
    reveal-tour stage, and no longer carries the retired walkthrough key."""
    email = f"train-onboarding-get-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    await _stamp_onboarding(token, "intro")
    await _stamp_onboarding(token, "sr_explained")
    await _stamp_onboarding(token, "reveal_tour_1")

    get_resp = await _get_settings(token)
    assert get_resp.status_code == 200
    body = get_resp.json()
    assert body["intro_seen_at"] is not None
    assert body["sr_explained_at"] is not None
    assert body["reveal_tour_stage"] == 1
    assert "reveal_walkthrough_seen_at" not in body


@pytest.mark.asyncio
async def test_put_settings_cannot_smuggle_onboarding_seen_timestamp(test_engine) -> None:
    """A PUT /train/settings body carrying intro_seen_at or
    reveal_tour_stage (fields the write schema does not even declare) does not
    change the stored values — the write schema cannot smuggle a server-owned
    field."""
    email = f"train-onboarding-smuggle-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    stamped = await _stamp_onboarding(token, "intro")
    assert stamped.status_code == 200
    stamped_at = stamped.json()["intro_seen_at"]
    assert stamped_at is not None
    assert (await _stamp_onboarding(token, "reveal_tour_1")).json()["reveal_tour_stage"] == 1

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        put_resp = await client.put(
            "/api/train/settings",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "timezone": "UTC",
                "weekday_mask": 0,
                "puzzles_per_session": 12,
                "reminder_enabled": False,
                "reminder_hour": 18,
                "reminder_intent_at": None,
                # Not declared on TrainSettingsUpdate — Pydantic silently
                # ignores an extra key by default; this proves it has no
                # effect even so.
                "intro_seen_at": None,
                "reveal_tour_stage": 3,
            },
        )
    assert put_resp.status_code == 200
    assert put_resp.json()["intro_seen_at"] == stamped_at
    assert put_resp.json()["reveal_tour_stage"] == 1

    get_resp = await _get_settings(token)
    assert get_resp.json()["intro_seen_at"] == stamped_at
    assert get_resp.json()["reveal_tour_stage"] == 1


@pytest.mark.asyncio
async def test_onboarding_stamp_scoped_to_caller(test_engine) -> None:
    """IDOR: stamping one user's onboarding step never touches a
    second registered user's row."""
    email_a = f"train-onboarding-idor-a-{uuid.uuid4().hex[:8]}@example.com"
    email_b = f"train-onboarding-idor-b-{uuid.uuid4().hex[:8]}@example.com"
    _user_id_a, token_a = await _register_and_login(email_a)
    _user_id_b, token_b = await _register_and_login(email_b)

    resp_a = await _stamp_onboarding(token_a, "intro")
    assert resp_a.status_code == 200
    assert resp_a.json()["intro_seen_at"] is not None

    get_b = await _get_settings(token_b)
    assert get_b.status_code == 200
    assert get_b.json()["intro_seen_at"] is None


# ---------------------------------------------------------------------------
# reminder_intent_at
# contract: write-and-round-trip, loud-failure-on-omission, clear-to-null.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_put_settings_writes_and_round_trips_reminder_intent_at(test_engine) -> None:
    """A PUT carrying an ISO instant persists it; the next GET echoes it exactly."""
    email = f"train-settings-intent-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)
    # Pydantic serializes a UTC-offset instant back out with a "Z" suffix
    # (RFC 3339), not "+00:00" — send "Z" so the literal string round-trips
    # byte-for-byte rather than comparing two equivalent-but-differently-
    # formatted instants.
    intent_at = "2026-08-02T12:34:56Z"

    put_resp = await _put_settings(
        token,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_intent_at=intent_at,
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["reminder_intent_at"] == intent_at

    get_resp = await _get_settings(token)
    assert get_resp.status_code == 200
    assert get_resp.json()["reminder_intent_at"] == intent_at


@pytest.mark.asyncio
async def test_put_settings_rejects_missing_reminder_intent_at_422(test_engine) -> None:
    """A PUT body that omits the reminder_intent_at key entirely returns 422 —
    the full-replace contract fails loudly rather than silently clearing a
    previously-set intent. Calls the endpoint directly rather than via
    the _put_settings helper, since the helper always supplies the key."""
    email = f"train-settings-intent-omit-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.put(
            "/api/train/settings",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "timezone": "UTC",
                "weekday_mask": 0,
                "puzzles_per_session": 12,
                "reminder_enabled": False,
                "reminder_hour": 18,
                # reminder_intent_at deliberately omitted.
            },
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_put_settings_clears_reminder_intent_at(test_engine) -> None:
    """An explicit null PUT after a non-null PUT reads back null — clearing
    the intent is a legal, deliberate write, not merely the absent-key case
    covered by the 422 test above."""
    email = f"train-settings-intent-clear-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    set_resp = await _put_settings(
        token,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_intent_at="2026-08-02T12:34:56+00:00",
    )
    assert set_resp.status_code == 200
    assert set_resp.json()["reminder_intent_at"] is not None

    clear_resp = await _put_settings(
        token,
        timezone="UTC",
        weekday_mask=0,
        puzzles_per_session=12,
        reminder_intent_at=None,
    )
    assert clear_resp.status_code == 200
    assert clear_resp.json()["reminder_intent_at"] is None

    get_resp = await _get_settings(token)
    assert get_resp.json()["reminder_intent_at"] is None


@pytest.mark.asyncio
async def test_session_size_follows_settings(test_engine) -> None:
    """Setting puzzles_per_session=4 composes a session of at most 4 puzzles."""
    email = f"train-settings-size-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)

    put_resp = await _put_settings(token, timezone="UTC", weekday_mask=0, puzzles_per_session=4)
    assert put_resp.status_code == 200

    game_ids = [
        await _seed_game_with_blunder(test_engine, user_id, ply=_FLAW_PLY_WHITE) for _ in range(6)
    ]

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["requested_count"] == 4
        assert len(body["puzzles"]) <= 4
    finally:
        await _delete_games(test_engine, game_ids)


@pytest.mark.asyncio
async def test_untouched_open_session_recomposes_after_size_change(test_engine) -> None:
    """`Train.tsx` auto-fires
    `POST /train/sessions` as a status read on page MOUNT (see
    `useTrainSession.ts`'s module docstring) — BEFORE the user has a chance
    to edit `TrainScheduleSettings` on the same visit. Pressing Start/Resume
    never calls the endpoint again, so a session materialized under the OLD
    `puzzles_per_session` stayed frozen at its original size even after the
    setting changed, as long as nothing had been solved yet.

    This seeds a fake open session directly (bypassing composition, mirroring
    what an earlier mount-time compose call under a stale setting would have
    produced), changes the setting, then calls the endpoint again exactly as
    a second real page load / "Start session" click would. An untouched
    (zero solved) session whose puzzle_count no longer matches the CURRENT
    setting must be discarded and recomposed — not resumed verbatim.
    """
    email = f"train-settings-recompose-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)

    # Ten distinct qualifying blunders — enough pool material for either a
    # 10-puzzle or a 6-puzzle composition, with no herring rows seeded (cross-
    # backfill pulls the shortfall from the SR side, precedent:
    # test_session_size_follows_settings).
    game_ids = [
        await _seed_game_with_blunder(test_engine, user_id, ply=_FLAW_PLY_WHITE) for _ in range(10)
    ]

    try:
        # Fake the "already composed at mount, under a size-10 setting"
        # session: an open drill_sessions row with 10 unsolved drill_solves,
        # entirely untouched (no solve has ever been recorded), with
        # requested_count=10 set explicitly (mirrors exactly what a real
        # `compose_and_materialize_session` call under puzzles_per_session=10
        # would have persisted).
        stale_entries = [(gid, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM)) for gid in game_ids]
        await _seed_session(test_engine, user_id, stale_entries, requested_count=10)

        # The user now edits TrainScheduleSettings on the same visit, AFTER
        # the stale session above was already materialized.
        put_resp = await _put_settings(token, timezone="UTC", weekday_mask=0, puzzles_per_session=6)
        assert put_resp.status_code == 200

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["requested_count"] == 6
        assert body["puzzle_count"] == 6
        assert len(body["puzzles"]) == 6
    finally:
        await _delete_games(test_engine, game_ids)


# ---------------------------------------------------------------------------
# GET /train/progress (per-day tick + depletable shield)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_progress_returns_200_with_every_field(test_engine) -> None:
    """An authenticated non-guest account gets 200 with every response field."""
    email = f"train-progress-ok-{uuid.uuid4().hex[:8]}@example.com"
    _user_id, token = await _register_and_login(email)

    resp = await _get_progress(token)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {
        "session_streak_count",
        "shield_level",
        "current_week_completed",
        "current_week_required",
        "streak_reset_notice",
        "mastered_count",
        "parked_count",
        "waiting_count",
        "pool_state",
        "next_due_date",
        "badge_visible",
        "modes",
        "day_complete",
        "pending_count",
        "blunder_check_notice",
        "threat_check_notice",
        "sparring_notice",
    }
    assert body["pool_state"] in ("no_material", "exhausted", "available")
    # A brand-new account: empty shield, nothing settled, no counts yet, and
    # no material at all -> the cold-start empty state.
    assert body["session_streak_count"] == 0
    assert body["shield_level"] == 0
    assert body["streak_reset_notice"] is False
    assert body["mastered_count"] == 0
    assert body["parked_count"] == 0
    # Phase 269 D-03: with no session the waiting count is the full session size, since a
    # Start composes foreign blunders even for an account without games.
    assert body["waiting_count"] == DEFAULT_PUZZLES_PER_SESSION
    assert body["pool_state"] == "no_material"
    assert body["next_due_date"] is None
    # Puzzles are waiting and the dense default mask schedules every day -> badge shown.
    assert isinstance(body["badge_visible"], bool)
    assert body["badge_visible"] is True


@pytest.mark.asyncio
async def test_put_settings_settles_elapsed_days_with_old_mask_before_get(test_engine) -> None:
    """End-to-end settle-before-mutate: an elapsed day judged under the OLD
    dense default weekday_mask settles into the streak BEFORE a PUT installs
    a stricter 3-scheduled-day mask, and a subsequent GET /train/progress
    reports that OLD-mask judgment."""
    email = f"train-settle-mutate-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)

    # A single day whose window has closed relative to real wall-clock
    # "now" (yesterday) — one judged day is sufficient to prove the
    # settle-before-mutate ordering without needing a multi-day walk.
    now_for_seed = datetime.datetime.now(datetime.timezone.utc)
    yesterday = now_for_seed.date() - datetime.timedelta(days=1)
    await _seed_completed_session_router(test_engine, user_id, yesterday)
    await _seed_pool_eligible_since_router(test_engine, user_id, yesterday)

    put_resp = await _put_settings(
        token,
        timezone="UTC",
        weekday_mask=(1 << 0) | (1 << 2) | (1 << 4),  # 3 scheduled days
        puzzles_per_session=12,
    )
    assert put_resp.status_code == 200

    progress_resp = await _get_progress(token)
    assert progress_resp.status_code == 200
    assert progress_resp.json()["session_streak_count"] == 1


@pytest.mark.asyncio
async def test_guest_progress_200(test_engine) -> None:
    """A guest account gets 200 with the documented
    progress payload key set."""
    email = f"train-progress-guest-{uuid.uuid4().hex[:8]}@example.com"
    user_id, token = await _register_and_login(email)
    await _set_guest(test_engine, user_id)

    resp = await _get_progress(token)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {
        "session_streak_count",
        "shield_level",
        "current_week_completed",
        "current_week_required",
        "streak_reset_notice",
        "mastered_count",
        "parked_count",
        "waiting_count",
        "pool_state",
        "next_due_date",
        "badge_visible",
        "modes",
        "day_complete",
        "pending_count",
        "blunder_check_notice",
        "threat_check_notice",
        "sparring_notice",
    }


# ---------------------------------------------------------------------------
# Phase 269: GET /train/sessions/current never composes; POST stamps entered_at
# ---------------------------------------------------------------------------


async def _entered_at(test_engine, session_id: int) -> datetime.datetime | None:
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        return await session.scalar(
            select(DrillSession.entered_at).where(DrillSession.id == session_id)
        )


async def _session_row_count(test_engine, user_id: int) -> int:
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        count = await session.scalar(
            select(func.count()).select_from(DrillSession).where(DrillSession.user_id == user_id)
        )
    return int(count or 0)


async def _get_current(token: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(f"{ENDPOINT}/current", headers={"Authorization": f"Bearer {token}"})


@pytest.mark.asyncio
async def test_current_session_without_session_is_null_and_composes_nothing(test_engine) -> None:
    """AC-1: no session -> null, and no drill_sessions row is written (also with settings)."""
    user_id, token = await _register_and_login(f"train-cur-none-{uuid.uuid4().hex[:8]}@example.com")
    await _get_progress(token)  # creates the settings row, as the Today page does

    resp = await _get_current(token)

    assert resp.status_code == 200
    body = resp.json()
    assert body["session"] is None
    assert body["today"] == datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    assert await _session_row_count(test_engine, user_id) == 0


@pytest.mark.asyncio
async def test_current_session_returns_open_session_without_stamping(test_engine) -> None:
    """AC-2: an open session comes back with its puzzles; the read does not stamp entered_at."""
    user_id, token = await _register_and_login(f"train-cur-open-{uuid.uuid4().hex[:8]}@example.com")
    await _get_progress(token)
    session_id = await _seed_session(
        test_engine, user_id, [(None, 0, int(DrillSource.RED_HERRING))]
    )

    resp = await _get_current(token)

    assert resp.status_code == 200
    body = resp.json()["session"]
    assert body["session_id"] == session_id
    assert body["puzzle_count"] == 1
    assert body["solved_count"] == 0
    assert await _entered_at(test_engine, session_id) is None


@pytest.mark.asyncio
async def test_current_session_returns_completed_session_in_window(test_engine) -> None:
    """AC-2: a completed session still in its window comes back for the recap."""
    user_id, token = await _register_and_login(f"train-cur-done-{uuid.uuid4().hex[:8]}@example.com")
    await _get_progress(token)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    await _seed_completed_session_router(test_engine, user_id, today)

    resp = await _get_current(token)

    assert resp.status_code == 200
    body = resp.json()["session"]
    assert body is not None
    assert body["session_id"] is not None
    assert body["puzzles"] == []


@pytest.mark.asyncio
async def test_current_session_treats_untouched_resized_session_as_absent(test_engine) -> None:
    """AC-3: an untouched session of a stale size reads as null and is NOT discarded by the read."""
    user_id, token = await _register_and_login(f"train-cur-rsz-{uuid.uuid4().hex[:8]}@example.com")
    await _get_progress(token)  # default puzzles_per_session differs from the seeded size
    session_id = await _seed_session(
        test_engine,
        user_id,
        [(None, 0, int(DrillSource.RED_HERRING))],
        requested_count=DEFAULT_PUZZLES_PER_SESSION + 1,
    )

    resp = await _get_current(token)

    assert resp.status_code == 200
    assert resp.json()["session"] is None
    assert await _session_row_count(test_engine, user_id) == 1  # the POST discards, not the read
    assert await _entered_at(test_engine, session_id) is None


@pytest.mark.asyncio
async def test_post_session_stamps_entered_at_once_on_resume(test_engine) -> None:
    """AC-4: Start/Resume (POST) stamps entered_at; a second POST never moves it."""
    user_id, token = await _register_and_login(f"train-enter-{uuid.uuid4().hex[:8]}@example.com")
    session_id = await _seed_session(
        test_engine, user_id, [(None, 0, int(DrillSource.RED_HERRING))]
    )
    assert await _entered_at(test_engine, session_id) is None

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        headers = {"Authorization": f"Bearer {token}"}
        first = await client.post(ENDPOINT, headers=headers)
        assert first.status_code == 200
        assert first.json()["session_id"] == session_id
        stamped = await _entered_at(test_engine, session_id)
        assert stamped is not None

        replay = await client.post(ENDPOINT, headers=headers)
        assert replay.status_code == 200
    assert await _entered_at(test_engine, session_id) == stamped


@pytest.mark.asyncio
async def test_post_session_never_stamps_a_completed_session(test_engine) -> None:
    """Review fix: a POST from a stale landing returns today's completed session unstamped.

    A pre-269 completed row can carry a NULL entered_at (its fire-and-forget /enter failed); the
    activity funnel keys its cohort on entered_at, so a late Start must not set it now.
    """
    user_id, token = await _register_and_login(
        f"train-done-nostamp-{uuid.uuid4().hex[:8]}@example.com"
    )
    await _get_progress(token)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    await _seed_completed_session_router(test_engine, user_id, today)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(ENDPOINT, headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    session_id = resp.json()["session_id"]
    assert session_id is not None
    assert await _entered_at(test_engine, session_id) is None


@pytest.mark.asyncio
async def test_enter_endpoint_is_gone(test_engine) -> None:
    """AC-5: the separate Start stamp endpoint was removed (Phase 269 D-04)."""
    user_id, token = await _register_and_login(
        f"train-enter-gone-{uuid.uuid4().hex[:8]}@example.com"
    )
    session_id = await _seed_session(
        test_engine, user_id, [(None, 0, int(DrillSource.RED_HERRING))]
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            f"{ENDPOINT}/{session_id}/enter", headers={"Authorization": f"Bearer {token}"}
        )
    assert resp.status_code in (404, 405)


# ---------------------------------------------------------------------------
# per-puzzle telemetry
# ---------------------------------------------------------------------------


async def _telemetry_row(
    test_engine, session_id: int, position: int
) -> tuple[object, bool, str | None]:
    """Return (telemetry, telemetry IS NULL, jsonb_typeof(telemetry)) for one row."""
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        row = (
            await session.execute(
                text(
                    "SELECT telemetry, telemetry IS NULL, jsonb_typeof(telemetry) "
                    "FROM drill_solves WHERE session_id = :sid AND position = :pos"
                ),
                {"sid": session_id, "pos": position},
            )
        ).one()
    return row[0], bool(row[1]), row[2]


async def _seed_herring_session(test_engine, label: str) -> tuple[int, str, int, int]:
    """Register a user and seed a one-puzzle herring session. Returns (user_id, token, game_id, session_id)."""
    user_id, token = await _register_and_login(
        f"train-tel-{label}-{uuid.uuid4().hex[:8]}@example.com"
    )
    game_id = await _seed_bare_game(test_engine, user_id, f"tel-{label}")
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, 8, int(DrillSource.RED_HERRING))]
    )
    return user_id, token, game_id, session_id


@pytest.mark.asyncio
async def test_telemetry_solve_without_telemetry_stays_sql_null(test_engine) -> None:
    """A solve that carries no telemetry leaves the column SQL NULL, not JSON null."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "none")
    try:
        resp = await _solve(token, session_id, 0)
        assert resp.status_code == 200, resp.text
        _, is_null, _ = await _telemetry_row(test_engine, session_id, 0)
        assert is_null is True
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_telemetry_solve_with_telemetry_stores_object(test_engine) -> None:
    """Valid telemetry is stored as exactly the sent keys, a JSON object."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "store")
    payload: dict[str, object] = {
        "v": 1,
        "client": "mobile",
        "guess_ms": 1200,
        "move_ms": 3400,
        "think_hidden_ms": 0,
        "resumed": False,
    }
    try:
        resp = await _solve(token, session_id, 0, telemetry=payload)
        assert resp.status_code == 200, resp.text
        stored, is_null, kind = await _telemetry_row(test_engine, session_id, 0)
        assert is_null is False
        assert kind == "object"
        assert stored == payload
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_telemetry_solve_clamps_and_rounds(test_engine) -> None:
    """Durations are rounded and clamped into [0, cap] server-side."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "clamp")
    try:
        resp = await _solve(
            token,
            session_id,
            0,
            telemetry={"v": 1, "guess_ms": 1234.6, "move_ms": 99_999_999, "think_hidden_ms": -5},
        )
        assert resp.status_code == 200, resp.text
        stored, _, _ = await _telemetry_row(test_engine, session_id, 0)
        assert stored == {"v": 1, "guess_ms": 1235, "move_ms": 1_800_000, "think_hidden_ms": 0}
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_telemetry",
    [
        {"v": 1, "bogus": 1},
        {"v": 1, "guess_ms": True},
        {"v": 1, "guess_ms": "12"},
        {"v": 1, "resumed": 1},
        {"v": 2},
        {"v": 1, "client": "tablet"},
    ],
)
async def test_telemetry_invalid_telemetry_still_solves(
    test_engine, bad_telemetry: dict[str, object]
) -> None:
    """Malformed telemetry never costs the solve; only the telemetry is dropped."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "bad")
    try:
        resp = await _solve(token, session_id, 0, telemetry=bad_telemetry)
        assert resp.status_code == 200, resp.text
        session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with session_maker() as session:
            solved_at = (
                await session.execute(
                    select(DrillSolve.solved_at).where(DrillSolve.session_id == session_id)
                )
            ).scalar_one()
        assert solved_at is not None
        _, is_null, _ = await _telemetry_row(test_engine, session_id, 0)
        assert is_null is True
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_telemetry_does_not_change_grading(test_engine) -> None:
    """The response and the SR ladder are identical with and without telemetry."""
    game_ids: list[int] = []
    responses: list[dict[str, object]] = []
    cases: list[tuple[str, dict[str, object] | None]] = [
        ("with", {"v": 1, "client": "desktop", "guess_ms": 900, "move_ms": 2100}),
        ("without", None),
    ]
    try:
        for label, telemetry in cases:
            user_id, token = await _register_and_login(
                f"train-tel-grade-{label}-{uuid.uuid4().hex[:8]}@example.com"
            )
            game_id = await _seed_game_with_blunder(
                test_engine, user_id, missed_pv_lines=_SHARP_PV_LINES
            )
            game_ids.append(game_id)
            await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE, streak=0)
            session_id = await _seed_session(
                test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
            )
            resp = await _solve(
                token, session_id, 0, guess="critical", move_quality="good", telemetry=telemetry
            )
            assert resp.status_code == 200, resp.text
            responses.append(resp.json())
            item = await _get_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
            assert item is not None
            assert item.streak == 1
            assert item.status == DrillStatus.ACTIVE
        assert responses[0] == responses[1]
    finally:
        await _delete_games(test_engine, game_ids)


@pytest.mark.asyncio
async def test_telemetry_resubmit_keeps_first_payload(test_engine) -> None:
    """A re-submitted solve is a lost claim: the first recorded telemetry wins."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "resubmit")
    first: dict[str, object] = {"v": 1, "guess_ms": 1000}
    second: dict[str, object] = {"v": 1, "guess_ms": 7777}
    try:
        assert (await _solve(token, session_id, 0, telemetry=first)).status_code == 200
        assert (await _solve(token, session_id, 0, telemetry=second)).status_code == 200
        stored, _, _ = await _telemetry_row(test_engine, session_id, 0)
        assert stored == first
    finally:
        await _delete_games(test_engine, [game_id])


async def _review(
    token: str, session_id: int, position: int, body: dict[str, object]
) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(
            f"{ENDPOINT}/{session_id}/solves/{position}/review",
            headers={"Authorization": f"Bearer {token}"},
            json=body,
        )


@pytest.mark.asyncio
async def test_review_flush_merges_into_solved_row(test_engine) -> None:
    """The flush adds the review keys and leaves the solve keys intact."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "rmerge")
    try:
        solve_patch: dict[str, object] = {"v": 1, "guess_ms": 1200, "client": "mobile"}
        assert (await _solve(token, session_id, 0, telemetry=solve_patch)).status_code == 200
        resp = await _review(token, session_id, 0, {"v": 1, "exit": "next", "review_ms": 5000})
        assert resp.status_code == 204, resp.text
        stored, _, kind = await _telemetry_row(test_engine, session_id, 0)
        assert kind == "object"
        assert stored == {
            "v": 1,
            "guess_ms": 1200,
            "client": "mobile",
            "exit": "next",
            "review_ms": 5000,
        }
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_v2_body_is_stored(test_engine) -> None:
    """A v2 chip/strip body is merged next to the v1-shaped solve keys."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "rv2")
    try:
        solve_patch: dict[str, object] = {"v": 1, "guess_ms": 1200, "client": "mobile"}
        assert (await _solve(token, session_id, 0, telemetry=solve_patch)).status_code == 200
        body: dict[str, object] = {
            "v": 2,
            "exit": "next",
            "review_ms": 4000,
            "review_chips_selected": 1,
            "review_chips_total": 3,
            "review_strip_expanded": True,
            "review_explored": True,
            "review_line_steps": 2,
        }
        resp = await _review(token, session_id, 0, body)
        assert resp.status_code == 204, resp.text
        stored, _, kind = await _telemetry_row(test_engine, session_id, 0)
        assert kind == "object"
        # Exactly the review keys plus the solve keys; the top-level v is the LAST patch's.
        assert stored == {"guess_ms": 1200, "client": "mobile", **body}
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_last_write_wins_per_key(test_engine) -> None:
    """A later flush overwrites per key; the solve keys are untouched."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "rlww")
    try:
        assert (
            await _solve(token, session_id, 0, telemetry={"v": 1, "guess_ms": 1200})
        ).status_code == 200
        first = await _review(token, session_id, 0, {"v": 1, "exit": "pagehide", "review_ms": 3000})
        assert first.status_code == 204
        second = await _review(
            token,
            session_id,
            0,
            {"v": 1, "exit": "next", "review_ms": 5000, "review_line_steps": 2},
        )
        assert second.status_code == 204
        stored, _, _ = await _telemetry_row(test_engine, session_id, 0)
        assert stored == {
            "v": 1,
            "guess_ms": 1200,
            "exit": "next",
            "review_ms": 5000,
            "review_line_steps": 2,
        }
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_on_row_solved_without_telemetry_creates_object(test_engine) -> None:
    """coalesce on SQL NULL yields a JSON object holding only the review keys, never an array."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "rnull")
    try:
        assert (await _solve(token, session_id, 0)).status_code == 200
        resp = await _review(token, session_id, 0, {"v": 1, "exit": "next", "review_ms": 800})
        assert resp.status_code == 204, resp.text
        stored, is_null, kind = await _telemetry_row(test_engine, session_id, 0)
        assert is_null is False
        assert kind == "object"
        assert stored == {"v": 1, "exit": "next", "review_ms": 800}
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_rejects_unsolved_row(test_engine) -> None:
    """An unsolved row is a 404 and stays SQL NULL."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "runsolved")
    try:
        resp = await _review(token, session_id, 0, {"v": 1, "exit": "next"})
        assert resp.status_code == 404
        _, is_null, _ = await _telemetry_row(test_engine, session_id, 0)
        assert is_null is True
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_rejects_other_users_row(test_engine) -> None:
    """Another user's solved row is a 404 and the owner's telemetry is unchanged."""
    _, owner_token, game_id, session_id = await _seed_herring_session(test_engine, "rowner")
    _, intruder_token = await _register_and_login(
        f"train-tel-intruder-{uuid.uuid4().hex[:8]}@example.com"
    )
    try:
        owner_patch: dict[str, object] = {"v": 1, "guess_ms": 1500}
        assert (await _solve(owner_token, session_id, 0, telemetry=owner_patch)).status_code == 200
        resp = await _review(
            intruder_token, session_id, 0, {"v": 1, "exit": "next", "review_ms": 9}
        )
        assert resp.status_code == 404
        stored, _, _ = await _telemetry_row(test_engine, session_id, 0)
        assert stored == owner_patch
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_unknown_position(test_engine) -> None:
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "rpos")
    try:
        assert (await _solve(token, session_id, 0)).status_code == 200
        resp = await _review(token, session_id, 7, {"v": 1, "exit": "next"})
        assert resp.status_code == 404
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_accepts_completed_and_expired_session(test_engine) -> None:
    """The last puzzle's flush lands after the session completed (and after it expired)."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "rdone")
    try:
        resp = await _solve(token, session_id, 0)
        assert resp.status_code == 200
        assert resp.json()["session_complete"] is True
        first = await _review(token, session_id, 0, {"v": 1, "exit": "next", "review_ms": 100})
        assert first.status_code == 204, first.text

        session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
        async with session_maker() as session:
            async with session.begin():
                await session.execute(
                    update(DrillSession)
                    .where(DrillSession.id == session_id)
                    .values(status="expired")
                )
        second = await _review(token, session_id, 0, {"v": 1, "exit": "pagehide", "review_ms": 200})
        assert second.status_code == 204, second.text
        stored, _, _ = await _telemetry_row(test_engine, session_id, 0)
        assert isinstance(stored, dict)
        assert stored["review_ms"] == 200
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_body",
    [
        {"v": 1},
        {"v": 1, "exit": "next", "bogus": 1},
        {"v": 1, "exit": "close"},
        {"v": 3, "exit": "next"},
        {"v": 1, "exit": "next", "review_explored": 1},
        # A body mixing the v1 card keys and the v2 chip keys is a 422.
        {"v": 1, "exit": "next", "review_chips_total": 2},
        {"v": 2, "exit": "next", "review_cards_opened": 1},
    ],
)
async def test_review_flush_rejects_bad_body(test_engine, bad_body: dict[str, object]) -> None:
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "rbad")
    try:
        assert (await _solve(token, session_id, 0)).status_code == 200
        resp = await _review(token, session_id, 0, bad_body)
        assert resp.status_code == 422
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_path_bounds(test_engine) -> None:
    """int2/int4 overflow in the path is a 422 before any SQL runs."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "rpath")
    try:
        body: dict[str, object] = {"v": 1, "exit": "next"}
        assert (await _review(token, session_id, 32768, body)).status_code == 422
        assert (await _review(token, 2147483648, 0, body)).status_code == 422
    finally:
        await _delete_games(test_engine, [game_id])


# ---------------------------------------------------------------------------
# server-graded sharp runner-up and phone disagreement re-check
# ---------------------------------------------------------------------------

# A confirmed re-check where the phone's own numbers rate the played
# move as good as the key at both budgets (key - played = -0.02 and 0.01, both
# below INACCURACY_DROP).
_CONFIRMED_RECHECK: dict[str, object] = {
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


async def _recheck_row(
    test_engine, session_id: int, position: int
) -> tuple[object, bool, str | None]:
    """Return (recheck, recheck IS NULL, jsonb_typeof(recheck)) for one row."""
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        row = (
            await session.execute(
                text(
                    "SELECT recheck, recheck IS NULL, jsonb_typeof(recheck) "
                    "FROM drill_solves WHERE session_id = :sid AND position = :pos"
                ),
                {"sid": session_id, "pos": position},
            )
        ).one()
    return row[0], bool(row[1]), row[2]


async def _seed_sharp_keyed_session(test_engine, label: str) -> tuple[int, str, int, int]:
    """Seed a one-puzzle session on the sharp keyed SR puzzle (key "b5a4", su "b5c6").

    Returns (user_id, token, game_id, session_id).
    """
    user_id, token = await _register_and_login(
        f"train-rck-{label}-{uuid.uuid4().hex[:8]}@example.com"
    )
    game_id = await _seed_game_with_blunder(
        test_engine, user_id, missed_pv_lines=_SHARP_KEYED_PV_LINES
    )
    await _seed_flaw_best_move(test_engine, user_id, game_id, _FLAW_PLY_WHITE, "b5a4")
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )
    return user_id, token, game_id, session_id


@pytest.mark.asyncio
@pytest.mark.parametrize("guess", ["critical", "several"])
async def test_recheck_confirmed_on_sharp_credits_either_guess(test_engine, guess: str) -> None:
    """A confirmed re-check on a live sharp puzzle earns the guess point for
    BOTH guesses, records tier good, flags disagreement, and stores the record
    with accepted true."""
    _, token, game_id, session_id = await _seed_sharp_keyed_session(test_engine, f"ok-{guess}")
    try:
        resp = await _solve(
            token,
            session_id,
            0,
            guess=guess,
            played_move="b1c3",
            move_quality="good",
            recheck=_CONFIRMED_RECHECK,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["correct_guess"] is True
        assert body["move_quality"] == "good"
        assert body["disagreement"] is True
        stored, is_null, kind = await _recheck_row(test_engine, session_id, 0)
        assert is_null is False
        assert kind == "object"
        assert stored == {**_CONFIRMED_RECHECK, "accepted": True}
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_without_recheck_stays_sql_null_and_grades_as_before(test_engine) -> None:
    """Stale bundle: no recheck -> graded as before (several is wrong on a
    sharp puzzle), no disagreement credit, and the column is SQL NULL (not a JSON
    null value)."""
    _, token, game_id, session_id = await _seed_sharp_keyed_session(test_engine, "none")
    try:
        resp = await _solve(
            token, session_id, 0, guess="several", played_move="b1c3", move_quality="good"
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["correct_guess"] is False
        assert body["disagreement"] is False
        _, is_null, _ = await _recheck_row(test_engine, session_id, 0)
        assert is_null is True
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_recheck_resolved_is_stored_unaccepted(test_engine) -> None:
    """A "resolved" re-check (the phone agreed with the key after all) is
    stored with accepted false, grants nothing, and the client tier is recorded."""
    _, token, game_id, session_id = await _seed_sharp_keyed_session(test_engine, "resolved")
    recheck = {**_CONFIRMED_RECHECK, "outcome": "resolved"}
    try:
        resp = await _solve(
            token,
            session_id,
            0,
            guess="several",
            played_move="b1c3",
            move_quality="good",
            recheck=recheck,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["correct_guess"] is False  # sharp + "several": graded as without it
        assert body["move_quality"] == "good"
        assert body["disagreement"] is False
        stored, _, kind = await _recheck_row(test_engine, session_id, 0)
        assert kind == "object"
        assert stored == {**recheck, "accepted": False}
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
@pytest.mark.parametrize("guess,expected_correct", [("several", True), ("critical", False)])
async def test_recheck_confirmed_on_soft_puzzle_grants_nothing(
    test_engine, guess: str, expected_correct: bool
) -> None:
    """The LIVE puzzle type decides. A confirmed claim on a soft
    puzzle is stored with accepted false and grades as normal (several is
    right, critical is wrong); it is never a 422."""
    user_id, token = await _register_and_login(
        f"train-rck-soft-{guess}-{uuid.uuid4().hex[:8]}@example.com"
    )
    game_id = await _seed_game_with_blunder(test_engine, user_id)
    # A stored best move gives the soft puzzle a server key, so the ONLY thing
    # keeping this claim from being accepted is the live "soft" type.
    await _seed_flaw_best_move(test_engine, user_id, game_id, _FLAW_PLY_WHITE, "d2d4")
    await _seed_drill_item(test_engine, user_id, game_id, _FLAW_PLY_WHITE)
    session_id = await _seed_session(
        test_engine, user_id, [(game_id, _FLAW_PLY_WHITE, int(DrillSource.SR_ITEM))]
    )
    try:
        resp = await _solve(
            token,
            session_id,
            0,
            guess=guess,
            played_move="e2e4",
            move_quality="good",
            recheck=_CONFIRMED_RECHECK,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["puzzle_type"] == "soft"
        assert body["correct_guess"] is expected_correct
        assert body["disagreement"] is False
        stored, _, _ = await _recheck_row(test_engine, session_id, 0)
        assert stored == {**_CONFIRMED_RECHECK, "accepted": False}
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_recheck_resubmit_keeps_first_record(test_engine) -> None:
    """The first recorded outcome wins: a re-submit of an already-solved position
    with a different re-check keeps the first stored record and returns the stored
    disagreement flag."""
    _, token, game_id, session_id = await _seed_sharp_keyed_session(test_engine, "resubmit")
    try:
        first = await _solve(
            token,
            session_id,
            0,
            guess="several",
            played_move="b1c3",
            move_quality="good",
            recheck=_CONFIRMED_RECHECK,
        )
        assert first.status_code == 200, first.text
        assert first.json()["disagreement"] is True

        second = await _solve(
            token,
            session_id,
            0,
            guess="several",
            played_move="b1c3",
            move_quality="good",
            recheck={**_CONFIRMED_RECHECK, "outcome": "resolved", "key_depth": 99},
        )
        assert second.status_code == 200, second.text
        second_body = second.json()
        assert second_body["disagreement"] is True
        assert second_body["correct_guess"] is True
        stored, _, _ = await _recheck_row(test_engine, session_id, 0)
        assert stored == {**_CONFIRMED_RECHECK, "accepted": True}
    finally:
        await _delete_games(test_engine, [game_id])


# ---------------------------------------------------------------------------
# phone grade audit record
# ---------------------------------------------------------------------------

_PHONE_GRADE: dict[str, object] = {
    "v": 1,
    "tier": "inaccuracy",
    "key_es": 0.62,
    "played_es": 0.55,
    "key_depth": 14,
    "played_depth": 13,
}


async def _phone_grade_row(
    test_engine, session_id: int, position: int
) -> tuple[object, bool, str | None]:
    """Return (phone_grade, phone_grade IS NULL, jsonb_typeof(phone_grade)) for one row."""
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_maker() as session:
        row = (
            await session.execute(
                text(
                    "SELECT phone_grade, phone_grade IS NULL, jsonb_typeof(phone_grade) "
                    "FROM drill_solves WHERE session_id = :sid AND position = :pos"
                ),
                {"sid": session_id, "pos": position},
            )
        ).one()
    return row[0], bool(row[1]), row[2]


@pytest.mark.asyncio
async def test_phone_grade_on_solve_is_stored_verbatim(test_engine) -> None:
    """A solve POST carrying phone_grade stores the record as a JSON object."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "pg-store")
    try:
        resp = await _solve(token, session_id, 0, phone_grade=_PHONE_GRADE)
        assert resp.status_code == 200, resp.text
        stored, is_null, json_type = await _phone_grade_row(test_engine, session_id, 0)
        assert is_null is False
        assert json_type == "object"
        assert stored == _PHONE_GRADE
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_solve_without_phone_grade_stays_sql_null(test_engine) -> None:
    """A solve with no record leaves the column SQL NULL, never a JSON null."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "pg-none")
    try:
        resp = await _solve(token, session_id, 0)
        assert resp.status_code == 200, resp.text
        stored, is_null, json_type = await _phone_grade_row(test_engine, session_id, 0)
        assert stored is None
        assert is_null is True
        assert json_type is None
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_phone_grade_is_never_a_grading_input(test_engine) -> None:
    """A fabricated phone_grade changes nothing about how the solve is graded;
    the stored record keeps the client's tier verbatim while move_quality stays the
    server's effective tier."""
    _, token_a, game_a, session_a = await _seed_sharp_keyed_session(test_engine, "pg-gradeA")
    _, token_b, game_b, session_b = await _seed_sharp_keyed_session(test_engine, "pg-gradeB")
    fabricated = {**_PHONE_GRADE, "tier": "good", "key_es": 0.6, "played_es": 0.6}
    try:
        with_record = await _solve(
            token_a,
            session_a,
            0,
            guess="critical",
            played_move="b5c6",
            move_quality="good",
            phone_grade=fabricated,
        )
        without_record = await _solve(
            token_b,
            session_b,
            0,
            guess="critical",
            played_move="b5c6",
            move_quality="good",
        )
        assert with_record.status_code == 200, with_record.text
        assert without_record.status_code == 200, without_record.text
        a, b = with_record.json(), without_record.json()
        for key in (
            "move_quality",
            "correct_guess",
            "disagreement",
            "graded_es_before",
            "graded_es_after",
        ):
            assert a[key] == b[key], key
        # The server tier for the graded runner-up, not the record's "good".
        assert a["move_quality"] != "good"
        stored, _, _ = await _phone_grade_row(test_engine, session_a, 0)
        assert isinstance(stored, dict)
        assert stored["tier"] == "good"
    finally:
        await _delete_games(test_engine, [game_a, game_b])


@pytest.mark.asyncio
async def test_review_flush_writes_phone_grade_column_not_telemetry(test_engine) -> None:
    """The flush's record lands in its own column and never in telemetry."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "pg-rev")
    try:
        assert (await _solve(token, session_id, 0)).status_code == 200
        resp = await _review(
            token,
            session_id,
            0,
            {"v": 1, "exit": "next", "review_ms": 5000, "phone_grade": _PHONE_GRADE},
        )
        assert resp.status_code == 204, resp.text
        stored, is_null, json_type = await _phone_grade_row(test_engine, session_id, 0)
        assert is_null is False
        assert json_type == "object"
        assert stored == _PHONE_GRADE
        telemetry, _, _ = await _telemetry_row(test_engine, session_id, 0)
        assert telemetry == {"v": 1, "exit": "next", "review_ms": 5000}
        assert isinstance(telemetry, dict)
        assert "phone_grade" not in telemetry
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_phone_grade_is_write_once(test_engine) -> None:
    """A second flush with a different record keeps the first record, still
    returns 204 and still merges its own telemetry keys."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "pg-once")
    try:
        assert (await _solve(token, session_id, 0)).status_code == 200
        first = await _review(
            token, session_id, 0, {"v": 1, "exit": "pagehide", "phone_grade": _PHONE_GRADE}
        )
        assert first.status_code == 204, first.text
        second = await _review(
            token,
            session_id,
            0,
            {
                "v": 1,
                "exit": "next",
                "review_ms": 7000,
                "phone_grade": {**_PHONE_GRADE, "tier": "wrong", "key_depth": 40},
            },
        )
        assert second.status_code == 204, second.text
        stored, _, _ = await _phone_grade_row(test_engine, session_id, 0)
        assert stored == _PHONE_GRADE
        telemetry, _, _ = await _telemetry_row(test_engine, session_id, 0)
        assert telemetry == {"v": 1, "exit": "next", "review_ms": 7000}
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_never_overwrites_solve_time_phone_grade(test_engine) -> None:
    """A record stored by the solve POST survives a later flush's record."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "pg-keep")
    try:
        assert (await _solve(token, session_id, 0, phone_grade=_PHONE_GRADE)).status_code == 200
        resp = await _review(
            token,
            session_id,
            0,
            {
                "v": 1,
                "exit": "next",
                "phone_grade": {**_PHONE_GRADE, "tier": "good", "key_es": 0.9},
            },
        )
        assert resp.status_code == 204, resp.text
        stored, _, _ = await _phone_grade_row(test_engine, session_id, 0)
        assert stored == _PHONE_GRADE
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_malformed_phone_grade_keeps_telemetry(test_engine) -> None:
    """A malformed record is dropped; the flush still 204s and merges telemetry."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "pg-bad")
    try:
        assert (await _solve(token, session_id, 0)).status_code == 200
        resp = await _review(
            token,
            session_id,
            0,
            {
                "v": 1,
                "exit": "next",
                "review_ms": 4000,
                "phone_grade": {**_PHONE_GRADE, "threads": 4},
            },
        )
        assert resp.status_code == 204, resp.text
        stored, is_null, _ = await _phone_grade_row(test_engine, session_id, 0)
        assert stored is None
        assert is_null is True
        telemetry, _, _ = await _telemetry_row(test_engine, session_id, 0)
        assert telemetry == {"v": 1, "exit": "next", "review_ms": 4000}
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_review_flush_without_phone_grade_leaves_column_null(test_engine) -> None:
    """A stale-bundle flush (no field) leaves the column NULL, as before the field existed."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "pg-stale")
    try:
        assert (await _solve(token, session_id, 0)).status_code == 200
        resp = await _review(token, session_id, 0, {"v": 1, "exit": "next"})
        assert resp.status_code == 204, resp.text
        _, is_null, json_type = await _phone_grade_row(test_engine, session_id, 0)
        assert is_null is True
        assert json_type is None
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_phone_grade_resubmit_keeps_first_record(test_engine) -> None:
    """A re-submit of an already-solved position with a different record keeps
    the first stored record."""
    _, token, game_id, session_id = await _seed_herring_session(test_engine, "pg-resub")
    try:
        first = await _solve(token, session_id, 0, phone_grade=_PHONE_GRADE)
        assert first.status_code == 200, first.text
        second = await _solve(
            token, session_id, 0, phone_grade={**_PHONE_GRADE, "tier": "wrong", "key_depth": 99}
        )
        assert second.status_code == 200, second.text
        stored, _, _ = await _phone_grade_row(test_engine, session_id, 0)
        assert stored == _PHONE_GRADE
    finally:
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_phone_grade_never_earns_disagreement_credit(test_engine) -> None:
    """A record claiming a good pair earns no disagreement credit; only a
    sanity-checked recheck can (several on a sharp puzzle is not correct)."""
    _, token, game_id, session_id = await _seed_sharp_keyed_session(test_engine, "pg-nocredit")
    try:
        resp = await _solve(
            token,
            session_id,
            0,
            guess="several",
            played_move="b1c3",
            move_quality="good",
            phone_grade={**_PHONE_GRADE, "tier": "good", "key_es": 0.6, "played_es": 0.62},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["disagreement"] is False
        assert body["correct_guess"] is False
    finally:
        await _delete_games(test_engine, [game_id])


# ---------------------------------------------------------------------------
# GET /train/archive: the mastered / parked puzzle list
# ---------------------------------------------------------------------------

ARCHIVE_ENDPOINT = "/api/train/archive"

#: The exact wire key set of one archive item: the board of the Flaw card (Phase 279),
#: with no pre-move board and no arriving move.
_ARCHIVE_ITEM_KEYS = {
    "game_id",
    "ply",
    "fen_after",
    "played_move_uci",
    "played_move_san",
    "best_move",
    "reply_move",
    "allowed_tactic_motif",
    "allowed_tactic_depth",
    "missed_tactic_motif",
    "missed_tactic_depth",
    "severity",
    "facepalm_score",
    "facepalm_type",
    "type_line",
    "user_color",
    "last_solved_at",
    "fail_count",
    "white_username",
    "black_username",
    "white_rating",
    "black_rating",
    "played_at",
    "time_control_bucket",
    "time_control_str",
}


async def _seed_archive_puzzle(
    test_engine,
    user_id: int,
    game_id: int,
    ply: int,
    *,
    status: int,
    fail_count: int,
    solved_at: datetime.datetime | None,
) -> int:
    """Seed a drill_items row plus one closed session holding one SR_ITEM solve.

    Returns the session id so the caller can clean it up.
    """
    await _seed_drill_item(test_engine, user_id, game_id, ply, status=status, fail_count=fail_count)
    session_maker = async_sessionmaker(test_engine, expire_on_commit=False)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    async with session_maker() as session:
        async with session.begin():
            drill_session = DrillSession(
                user_id=user_id,
                session_date=today,
                status="completed",
                puzzle_count=1,
                expires_on=today + datetime.timedelta(days=7),
            )
            session.add(drill_session)
            await session.flush()
            session.add(
                DrillSolve(
                    session_id=drill_session.id,
                    position=0,
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    source=int(DrillSource.SR_ITEM),
                    solved_at=solved_at,
                )
            )
            return drill_session.id


_ARCHIVE_SOLVED_AT = datetime.datetime(2026, 3, 4, 12, 0, tzinfo=datetime.timezone.utc)


async def _get_archive(token: str, query: str = "") -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(
            f"{ARCHIVE_ENDPOINT}{query}", headers={"Authorization": f"Bearer {token}"}
        )


@pytest.mark.asyncio
async def test_archive_lists_a_mastered_puzzle_end_to_end(test_engine) -> None:
    """A mastered puzzle comes back over HTTP with position, game details, solve
    date and miss count, and with exactly the documented key set."""
    user_id, token = await _register_and_login(f"train-archive-{uuid.uuid4().hex[:8]}@example.com")
    game_id = await _seed_game_with_pgn(test_engine, user_id, _PGN, "archive")
    solved_at = datetime.datetime(2026, 3, 4, 12, 0, tzinfo=datetime.timezone.utc)
    session_id = await _seed_archive_puzzle(
        test_engine,
        user_id,
        game_id,
        2,
        status=DrillStatus.MASTERED,
        fail_count=1,
        solved_at=solved_at,
    )

    try:
        resp = await _get_archive(token, "?list=mastered")

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["total"] == 1
        assert len(body["items"]) == 1
        item = body["items"][0]
        assert set(item.keys()) == _ARCHIVE_ITEM_KEYS
        assert item["game_id"] == game_id
        assert item["ply"] == 2
        assert item["fail_count"] == 1
        assert datetime.datetime.fromisoformat(item["last_solved_at"]) == solved_at
        # The puzzle sits after 1. e4 e5 (2 half-moves); the move played from it was
        # 2. Nf3, and the card shows the board after that move.
        assert item["fen_after"] == "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2"
        assert item["played_move_uci"] == "g1f3"
        assert item["played_move_san"] == "Nf3"
        # No game_flaws or game_positions rows seeded here: the puzzle reads as evicted,
        # with no engine moves and no tactic.
        assert item["severity"] is None
        assert item["best_move"] is None
        assert item["reply_move"] is None
        assert item["allowed_tactic_motif"] is None
        assert item["missed_tactic_depth"] is None
        assert item["facepalm_score"] is None
        assert item["type_line"] is None
        assert item["user_color"] == "white"
        assert item["time_control_bucket"] == "blitz"
        assert item["time_control_str"] == "600+0"
    finally:
        await _delete_sessions(test_engine, [session_id])
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_archive_requires_auth() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(ARCHIVE_ENDPOINT)

    assert resp.status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "?list=active",
        "?limit=0",
        "?limit=51",
        "?offset=-1",
        "?offset=2147483648",
    ],
)
async def test_archive_rejects_bad_params(query: str) -> None:
    """ACTIVE cannot be listed, and out-of-range paging is a 422 before any SQL runs."""
    _, token = await _register_and_login(f"train-archive-422-{uuid.uuid4().hex[:8]}@example.com")

    resp = await _get_archive(token, query)

    assert resp.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        # The largest offset the UI can send: (ARCHIVE_PAGE_MAX - 1) * 20 with
        # ARCHIVE_PAGE_MAX = 1_000_000 in TrainArchiveTab.tsx.
        "?list=mastered&offset=19999980",
        # _ARCHIVE_OFFSET_MAX itself: the accepting side of the 422 bound above.
        "?offset=2147483647",
    ],
)
async def test_archive_accepts_large_offset_with_empty_items(test_engine, query: str) -> None:
    """An offset past the end is a 200 with no items and the true total, never a 500.

    The frontend redirects an over-range page to the last page based on exactly
    this shape (items == [], total > 0), so a regression in the bound or an
    asyncpg overflow at a large offset would surface as a Sentry 500 instead.
    """
    user_id, token = await _register_and_login(
        f"train-archive-bigoff-{uuid.uuid4().hex[:8]}@example.com"
    )
    game_id = await _seed_game_with_pgn(test_engine, user_id, _PGN, "archive-bigoff")
    session_id = await _seed_archive_puzzle(
        test_engine,
        user_id,
        game_id,
        2,
        status=DrillStatus.MASTERED,
        fail_count=0,
        solved_at=_ARCHIVE_SOLVED_AT,
    )

    try:
        resp = await _get_archive(token, query)

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["items"] == []
        assert body["total"] == 1
    finally:
        await _delete_sessions(test_engine, [session_id])
        await _delete_games(test_engine, [game_id])


@pytest.mark.asyncio
async def test_archive_default_list_is_mastered(test_engine) -> None:
    """With no `list` param the response is the mastered list, never the parked one."""
    user_id, token = await _register_and_login(
        f"train-archive-default-{uuid.uuid4().hex[:8]}@example.com"
    )
    mastered_game = await _seed_game_with_pgn(test_engine, user_id, _PGN, "archive-def-m")
    parked_game = await _seed_game_with_pgn(test_engine, user_id, _PGN, "archive-def-p")
    session_ids = [
        await _seed_archive_puzzle(
            test_engine,
            user_id,
            mastered_game,
            2,
            status=DrillStatus.MASTERED,
            fail_count=0,
            solved_at=_ARCHIVE_SOLVED_AT,
        ),
        await _seed_archive_puzzle(
            test_engine,
            user_id,
            parked_game,
            2,
            status=DrillStatus.PARKED,
            fail_count=3,
            solved_at=_ARCHIVE_SOLVED_AT,
        ),
    ]

    try:
        default = await _get_archive(token)
        parked = await _get_archive(token, "?list=parked")

        assert [i["game_id"] for i in default.json()["items"]] == [mastered_game]
        assert [i["game_id"] for i in parked.json()["items"]] == [parked_game]
    finally:
        await _delete_sessions(test_engine, session_ids)
        await _delete_games(test_engine, [mastered_game, parked_game])


@pytest.mark.asyncio
async def test_archive_other_user_items_absent(test_engine) -> None:
    """Another user's mastered puzzle never shows up, and does not move `total`."""
    user_id, token = await _register_and_login(
        f"train-archive-mine-{uuid.uuid4().hex[:8]}@example.com"
    )
    other_id, _ = await _register_and_login(
        f"train-archive-other-{uuid.uuid4().hex[:8]}@example.com"
    )
    mine = await _seed_game_with_pgn(test_engine, user_id, _PGN, "archive-mine")
    theirs = await _seed_game_with_pgn(test_engine, other_id, _PGN, "archive-theirs")
    session_ids = [
        await _seed_archive_puzzle(
            test_engine,
            user_id,
            mine,
            2,
            status=DrillStatus.MASTERED,
            fail_count=0,
            solved_at=_ARCHIVE_SOLVED_AT,
        ),
        await _seed_archive_puzzle(
            test_engine,
            other_id,
            theirs,
            2,
            status=DrillStatus.MASTERED,
            fail_count=0,
            solved_at=_ARCHIVE_SOLVED_AT,
        ),
    ]

    try:
        body = (await _get_archive(token, "?list=mastered")).json()

        assert [i["game_id"] for i in body["items"]] == [mine]
        assert body["total"] == 1
    finally:
        await _delete_sessions(test_engine, session_ids)
        await _delete_games(test_engine, [mine, theirs])


@pytest.mark.asyncio
async def test_archive_total_matches_progress_counts(test_engine) -> None:
    """The unpaged total equals mastered_count / parked_count from GET /progress,
    including when the page is smaller than the list."""
    user_id, token = await _register_and_login(
        f"train-archive-total-{uuid.uuid4().hex[:8]}@example.com"
    )
    game_ids: list[int] = []
    session_ids: list[int] = []
    for index, status in enumerate(
        [DrillStatus.MASTERED, DrillStatus.MASTERED, DrillStatus.PARKED]
    ):
        game_id = await _seed_game_with_pgn(test_engine, user_id, _PGN, f"archive-total-{index}")
        game_ids.append(game_id)
        session_ids.append(
            await _seed_archive_puzzle(
                test_engine,
                user_id,
                game_id,
                2,
                status=status,
                fail_count=0,
                solved_at=_ARCHIVE_SOLVED_AT + datetime.timedelta(days=index),
            )
        )

    try:
        progress = (await _get_progress(token)).json()
        mastered = (await _get_archive(token, "?list=mastered&limit=1")).json()
        parked = (await _get_archive(token, "?list=parked&limit=1")).json()

        assert mastered["total"] == progress["mastered_count"] == 2
        assert len(mastered["items"]) == 1
        assert parked["total"] == progress["parked_count"] == 1
    finally:
        await _delete_sessions(test_engine, session_ids)
        await _delete_games(test_engine, game_ids)
