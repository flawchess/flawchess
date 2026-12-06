"""Backfill dry-run + batched-insert test.

Tests that run_backfill (from scripts/backfill_flaws.py):
  (a) dry_run=True writes zero game_flaws rows
  (b) A real run materializes the expected rows for an analyzed game
  (c) Re-running is idempotent (same row set, no PK duplicates)

TestBackfillTacticColumns adds:
  (d) After run_backfill, the blunder row has allowed_tactic_motif IS NOT NULL when a
      PV is present at flaw_ply+1 and the detector fires (PV-fires path).
  (e) The no-PV control (existing committed_analyzed_game fixture) produces
      allowed_tactic_motif IS NULL for all rows (no-PV NULL bucket = honest).

Renamed tactic_* → allowed_tactic_* columns.

Uses session-maker injection against the per-run test DB so run_backfill
never touches a real --db target. The game must have committed data (not
just a rollback-scoped db_session) since run_backfill opens its own sessions
internally via the injected session_maker.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from typing import Any
from datetime import date, datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import undefer

from app.models.drill_item import DrillItem
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.opening_cache_audit import OpeningCacheRepairGame, OpeningCacheRepairProgress
from app.models.user import User
from app.repositories.flaws_repository import fetch_game_positions_ordered
from app.repositories.game_flaws_repository import flaw_record_to_row
from app.services.flaws_service import classify_game_flaws
from app.services.tactic_detector import TACTIC_CONFIDENCE_HIGH, TacticMotifInt

# A real PGN that classify_game_flaws can replay for FEN computation.
# 10 half-moves = plies 0-9; ply 9 is the final position (no eval).
_PGN = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O *"

# These cp values produce known mover-POV ES drops for white:
#   eval_cp_to_expected_score(200, "white")  ≈ 0.685
#   eval_cp_to_expected_score(-500, "white") ≈ 0.160  → drop ≈ 0.525 (blunder)
#   eval_cp_to_expected_score(100, "white")  ≈ 0.591
#   eval_cp_to_expected_score(-50, "white")  ≈ 0.488  → drop ≈ 0.103 (mistake)
_CP_BLUNDER_BEFORE = 200
_CP_BLUNDER_AFTER = -500
_CP_MISTAKE_BEFORE = 100
_CP_MISTAKE_AFTER = -50

# Shared test user ID — unique enough to avoid FK conflicts with other test files
_TEST_USER_ID = 108060

# ---------------------------------------------------------------------------
# Tactic-column test constants
# ---------------------------------------------------------------------------

# Separate user ID for the tactic test so its committed data never interferes
# with the main fixture.
_TACTIC_TEST_USER_ID = 125010

# FEN-header PGN for the tactic fixture:
#   - White king on e3, black rook on e2.
#   - ply 0 (white, even): Kf4 — white king moves to f4.
#   - ply 1 (black, odd): Re4?? — black rook moves to e4 (hanging piece BLUNDER).
# FEN at ply 0 (fen_map[0]): 8/6p1/5k2/2p5/8/P1P1K3/1P2r3/8
# FEN at ply 1 (fen_map[1], fen_before_flaw): 8/6p1/5k2/2p5/5K2/P1P5/1P2r3/8
# FEN at ply 2 (fen_after_flaw): 8/6p1/5k2/2p5/4rK2/P1P5/1P6/8
# White king captures on e4 = refutation confirming hanging-piece (prod fixture).
_TACTIC_PGN = '[FEN "8/6p1/5k2/2p5/8/P1P1K3/1P2r3/8 w - - 0 1"]\n\n1. Kf4 Re4 *'

# Blunder ply for the tactic game (black's Re4?? is at ply 1).
_TACTIC_BLUNDER_PLY = 1

# eval_cp values for the tactic game:
#   positions[0]: black winning (−500) → es_before_for_black ≈ 0.86
#   positions[1]: white winning (+200) → es_after_for_black  ≈ 0.32
#   drop ≈ 0.54 ≥ BLUNDER_DROP (0.15) — classifies as blunder ✓
#   positions[2]: None (final position, no eval).
_TACTIC_CP_BEFORE_BLUNDER = -500  # eval at positions[0], black winning
_TACTIC_CP_AFTER_BLUNDER = 200  # eval at positions[1], white winning after Re4??

# Refutation PV at flaw_ply+1 = positions[2].pv:
# Kxe4 captures the hanging rook.  This PV is a prod-confirmed fixture
# from tests/services/test_tactic_detector.py (_HANGING_PIECE_FIXTURES entry 3):
#   FEN after Re4??: 8/6p1/5k2/2p5/4rK2/P1P5/1P6/8 w - - 0 2
#   PV: f4e4 f6e6 c3c4 ... → hanging-piece fires (motif=2, confidence=100).
_TACTIC_REFUTATION_PV = "f4e4 f6e6 c3c4 e6f6 b2b3 f6e6 e4f4 e6f6 a3a4 f6e6 f4g5 e6e5"


# ---------------------------------------------------------------------------
# Fixtures: committed data (run_backfill opens its own sessions internally)
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def session_factory(test_engine) -> async_sessionmaker[AsyncSession]:  # type: ignore[type-arg]
    """Return an async_sessionmaker bound to the per-run test DB."""
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def committed_analyzed_game(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[tuple[Game, int, int], None]:
    """Seed a committed user, game, and analyzed positions into the test DB.

    Committed (not rollback-scoped) so run_backfill's internal sessions can
    see the data. Yields (game, blunder_ply, mistake_ply).
    Teardown: deletes the game and user (cascade removes positions + flaws).
    """
    user_id = _TEST_USER_ID
    async with session_factory() as session:
        # Ensure user exists
        existing = (
            (await session.execute(select(User).where(User.id == user_id)))
            .unique()
            .scalar_one_or_none()
        )
        if existing is None:
            session.add(
                User(id=user_id, email=f"test-backfill-{user_id}@example.com", hashed_password="x")
            )
            await session.flush()

        game = Game(
            user_id=user_id,
            platform="lichess",
            platform_game_id=str(uuid.uuid4()),
            platform_url="https://lichess.org/bf-test",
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
        )
        session.add(game)
        await session.flush()
        game_id = game.id

        # Seed 10 positions (plies 0-9); ply 9 has no eval (coverage = 9/10 = 0.90).
        # Blunder at white's ply 2, mistake at white's ply 4.
        cp_values = [20] * 10
        cp_values[1] = _CP_BLUNDER_BEFORE  # baseline before ply 2
        cp_values[2] = _CP_BLUNDER_AFTER  # blunder at ply 2
        cp_values[3] = _CP_MISTAKE_BEFORE  # baseline before ply 4
        cp_values[4] = _CP_MISTAKE_AFTER  # mistake at ply 4

        for ply in range(10):
            eval_cp = cp_values[ply] if ply < 9 else None  # final ply: no eval
            pos = GamePosition(
                user_id=user_id,
                game_id=game_id,
                ply=ply,
                eval_cp=eval_cp,
                eval_mate=None,
                clock_seconds=None,
                phase=1,  # middlegame
                full_hash=ply,
                white_hash=ply,
                black_hash=ply,
                endgame_class=None,
                move_san=None,
            )
            session.add(pos)

        await session.commit()

    yield game, 2, 4

    # Teardown: delete committed data to avoid test pollution
    async with session_factory() as session:
        await session.execute(delete(Game).where(Game.id == game_id))
        await session.commit()


# ---------------------------------------------------------------------------
# Verify the test game produces flaws (sanity guard)
# ---------------------------------------------------------------------------


class TestBackfillFlawsFixture:
    """Sanity check that the committed_analyzed_game fixture yields analyzable data."""

    @pytest.mark.asyncio
    async def test_fixture_game_is_analyzable(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        """The seeded game should produce at least 1 flaw from classify_game_flaws."""
        game, blunder_ply, mistake_ply = committed_analyzed_game
        async with session_factory() as session:
            from app.repositories.flaws_repository import fetch_game_positions_ordered

            positions = await fetch_game_positions_ordered(
                session, game_id=game.id, user_id=game.user_id
            )
            result = classify_game_flaws(game, positions)
        assert isinstance(result, list), "Expected analyzed game (list[FlawRecord])"
        assert len(result) >= 1, "Expected at least one flaw"


# ---------------------------------------------------------------------------
# TestBackfillDryRun
# ---------------------------------------------------------------------------


class TestBackfillDryRun:
    """run_backfill with dry_run=True writes zero game_flaws rows."""

    @pytest.mark.asyncio
    async def test_dry_run_writes_no_rows(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        """Dry-run must not insert any game_flaws rows into the DB."""
        from scripts.backfill_flaws import run_backfill

        game, _blunder_ply, _mistake_ply = committed_analyzed_game

        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=True,
            limit=None,
            session_maker=session_factory,
        )

        async with session_factory() as session:
            count = (
                await session.execute(
                    select(func.count())
                    .select_from(GameFlaw)
                    .where(
                        GameFlaw.game_id == game.id,
                        GameFlaw.user_id == game.user_id,
                    )
                )
            ).scalar_one()

        assert count == 0, f"Expected 0 rows after dry-run, got {count}"

    @pytest.mark.asyncio
    async def test_dry_run_on_empty_user_does_nothing(
        self,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """Dry-run on a user with no games returns without error."""
        from scripts.backfill_flaws import run_backfill

        # User ID that does not exist in DB — run_backfill must handle gracefully
        await run_backfill(
            db="dev",
            user_id=999_888_777,
            dry_run=True,
            limit=None,
            session_maker=session_factory,
        )
        # No exception = pass


# ---------------------------------------------------------------------------
# TestBackfillRealRun
# ---------------------------------------------------------------------------


class TestBackfillRealRun:
    """run_backfill (real) populates game_flaws and re-running is idempotent."""

    @pytest.mark.asyncio
    async def test_real_run_materializes_expected_rows(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        """A real run materializes the M+B rows expected by classify_game_flaws."""
        from scripts.backfill_flaws import run_backfill
        from app.repositories.flaws_repository import fetch_game_positions_ordered

        game, _blunder_ply, _mistake_ply = committed_analyzed_game

        # Get ground truth from classifier
        async with session_factory() as session:
            positions = await fetch_game_positions_ordered(
                session, game_id=game.id, user_id=game.user_id
            )
        expected = classify_game_flaws(game, positions)
        assert isinstance(expected, list), "Expected analyzed game"
        assert len(expected) >= 1, "Test game must have at least 1 flaw"

        # Run the backfill
        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=False,
            limit=None,
            session_maker=session_factory,
        )

        # Verify the materialized rows
        async with session_factory() as session:
            result = await session.execute(
                select(GameFlaw).where(
                    GameFlaw.game_id == game.id,
                    GameFlaw.user_id == game.user_id,
                )
            )
            stored = result.scalars().all()

        assert len(stored) == len(expected), (
            f"Expected {len(expected)} rows (M+B only), got {len(stored)}"
        )

        # (ply, severity_int) set matches exactly
        expected_pairs = {(r["ply"], 1 if r["severity"] == "mistake" else 2) for r in expected}
        stored_pairs = {(row.ply, row.severity) for row in stored}
        assert expected_pairs == stored_pairs, (
            f"Materialized rows differ from classifier: "
            f"expected={expected_pairs}, got={stored_pairs}"
        )

    @pytest.mark.asyncio
    async def test_rerun_is_idempotent(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        """Re-running run_backfill produces the same row set, no PK duplicates."""
        from scripts.backfill_flaws import run_backfill

        game, _blunder_ply, _mistake_ply = committed_analyzed_game

        # First run
        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=False,
            limit=None,
            session_maker=session_factory,
        )

        async with session_factory() as session:
            count_after_first = (
                await session.execute(
                    select(func.count())
                    .select_from(GameFlaw)
                    .where(
                        GameFlaw.game_id == game.id,
                        GameFlaw.user_id == game.user_id,
                    )
                )
            ).scalar_one()

        # Second run
        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=False,
            limit=None,
            session_maker=session_factory,
        )

        async with session_factory() as session:
            count_after_second = (
                await session.execute(
                    select(func.count())
                    .select_from(GameFlaw)
                    .where(
                        GameFlaw.game_id == game.id,
                        GameFlaw.user_id == game.user_id,
                    )
                )
            ).scalar_one()

        assert count_after_first > 0, "Expected rows after first run"
        assert count_after_first == count_after_second, (
            f"Re-run not idempotent: first={count_after_first}, second={count_after_second}"
        )


# ---------------------------------------------------------------------------
# TestBackfillTacticColumns
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def committed_tactic_game(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[tuple[Game, int], None]:
    """Seed a committed game with a hanging-piece blunder PV for tactic detection.

    The fixture creates:
    - A 3-position game (plies 0-2) whose PGN starts from a custom FEN.
    - positions[0].move_san = 'Kf4' (white's move, ply 0).
    - positions[1].move_san = 'Re4' (black's blunder, ply 1 = _TACTIC_BLUNDER_PLY).
    - positions[2].pv = _TACTIC_REFUTATION_PV (the refutation at flaw_ply+1).
    - eval_cp triggers a blunder at ply 1 from black's perspective.

    run_backfill with this game must produce a GameFlaw row at ply 1 with
    allowed_tactic_motif IS NOT NULL (hanging-piece detector fires on the PV).
    Renamed tactic_* → allowed_tactic_*.

    Yields (game, blunder_ply). Teardown: deletes committed data.
    """
    user_id = _TACTIC_TEST_USER_ID
    async with session_factory() as session:
        existing = (
            (await session.execute(select(User).where(User.id == user_id)))
            .unique()
            .scalar_one_or_none()
        )
        if existing is None:
            session.add(
                User(
                    id=user_id,
                    email=f"test-backfill-tactic-{user_id}@example.com",
                    hashed_password="x",
                )
            )
            await session.flush()

        game = Game(
            user_id=user_id,
            platform="lichess",
            platform_game_id=str(uuid.uuid4()),
            platform_url="https://lichess.org/tactic-test",
            pgn=_TACTIC_PGN,
            result="0-1",
            user_color="white",
            time_control_str="600+0",
            time_control_bucket="blitz",
            time_control_seconds=600,
            base_time_seconds=600,
            increment_seconds=0.0,
            rated=True,
            is_computer_game=False,
        )
        session.add(game)
        await session.flush()
        game_id = game.id

        # 3 positions: plies 0-2.
        # Ply 2 is the final position (no move_san, no eval, but carries the PV
        # that the tactic detector reads as positions[blunder_ply + 1].pv).
        cp_values: list[int | None] = [
            _TACTIC_CP_BEFORE_BLUNDER,  # ply 0: before white's Kf4, black winning
            _TACTIC_CP_AFTER_BLUNDER,  # ply 1: after black's Re4??, white winning
            None,  # ply 2: final position, no eval
        ]
        move_sans: list[str | None] = [
            "Kf4",  # ply 0: white's move
            "Re4",  # ply 1: black's blunder (flaw move)
            None,  # ply 2: final position (no move played from here)
        ]
        pvs: list[str | None] = [
            None,  # ply 0: no PV
            None,  # ply 1: no PV (PV is at flaw_ply+1 = ply 2)
            _TACTIC_REFUTATION_PV,  # ply 2: PV at flaw_ply+1, consumed by detector
        ]

        for ply in range(3):
            pos = GamePosition(
                user_id=user_id,
                game_id=game_id,
                ply=ply,
                eval_cp=cp_values[ply],
                eval_mate=None,
                clock_seconds=None,
                phase=1,  # middlegame
                full_hash=ply + 1000,  # offset from the main fixture to avoid collisions
                white_hash=ply + 1000,
                black_hash=ply + 1000,
                endgame_class=1,  # rook endgame
                move_san=move_sans[ply],
                pv=pvs[ply],
            )
            session.add(pos)

        await session.commit()

    yield game, _TACTIC_BLUNDER_PLY

    # Teardown: delete committed data to avoid test pollution.
    async with session_factory() as session:
        await session.execute(delete(Game).where(Game.id == game_id))
        await session.commit()


class TestBackfillTacticColumns:
    """Verify tactic columns are written by run_backfill.

    Two paths:
    - PV-fires path (Test B): a game seeded with positions[blunder_ply+1].pv AND
      move_san at blunder_ply produces a GameFlaw row with tactic_motif IS NOT NULL.
    - No-PV NULL path (Test A): the existing committed_analyzed_game fixture
      (move_san=None, no pv) produces allowed_tactic_motif IS NULL for all rows.
    Renamed tactic_* → allowed_tactic_*.
    """

    @pytest.mark.asyncio
    async def test_tactic_motif_is_null_when_no_pv(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        """No-PV NULL bucket: no pv seeded → every GameFlaw row has allowed_tactic_motif IS NULL.

        The existing committed_analyzed_game fixture has move_san=None and pv=None on
        all positions. The _detect_tactic_for_flaw guard (pv is None → short-circuit)
        must leave allowed_tactic_motif, allowed_tactic_piece, and allowed_tactic_confidence all NULL.
        This confirms the no-PV NULL bucket is honest, not an error.
        """
        from scripts.backfill_flaws import run_backfill

        game, _blunder_ply, _mistake_ply = committed_analyzed_game

        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=False,
            limit=None,
            session_maker=session_factory,
        )

        async with session_factory() as session:
            result = await session.execute(
                select(GameFlaw).where(
                    GameFlaw.game_id == game.id,
                    GameFlaw.user_id == game.user_id,
                )
            )
            stored = result.scalars().all()

        assert len(stored) >= 1, "Expected at least one flaw row"
        for row in stored:
            # Renamed tactic_* → allowed_tactic_*.
            assert row.allowed_tactic_motif is None, (
                f"Expected allowed_tactic_motif IS NULL (no pv), got {row.allowed_tactic_motif} at ply {row.ply}"
            )
            assert row.allowed_tactic_piece is None, (
                f"Expected allowed_tactic_piece IS NULL (no pv), got {row.allowed_tactic_piece} at ply {row.ply}"
            )
            assert row.allowed_tactic_confidence is None, (
                f"Expected allowed_tactic_confidence IS NULL (no pv), got {row.allowed_tactic_confidence} at ply {row.ply}"
            )

    @pytest.mark.asyncio
    async def test_tactic_motif_is_not_null_when_pv_fires(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_tactic_game: tuple[Game, int],
    ) -> None:
        """PV-fires path: pv + move_san seeded → blunder row has allowed_tactic_motif IS NOT NULL.

        The committed_tactic_game fixture seeds a hanging-piece blunder at ply 1:
        black plays Re4?? (rook to e4, hanging to white's king on f4).
        positions[2].pv = the prod-confirmed refutation PV (f4e4 ...).
        After run_backfill, the GameFlaw at ply 1 must carry a non-NULL allowed_tactic_motif
        and allowed_tactic_confidence, confirming the detect path was exercised.

        The control: flaw rows at other plies (if any) keep allowed_tactic_motif NULL if
        their pv is absent, which preserves the honest NULL semantics.

        Renamed tactic_* → allowed_tactic_*.
        """
        from scripts.backfill_flaws import run_backfill

        game, blunder_ply = committed_tactic_game

        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=False,
            limit=None,
            session_maker=session_factory,
        )

        async with session_factory() as session:
            result = await session.execute(
                select(GameFlaw).where(
                    GameFlaw.game_id == game.id,
                    GameFlaw.user_id == game.user_id,
                )
            )
            stored = result.scalars().all()

        assert len(stored) >= 1, "Expected at least one flaw row (blunder at ply 1)"

        # Find the blunder row at the tactic blunder ply.
        blunder_rows = [r for r in stored if r.ply == blunder_ply]
        assert len(blunder_rows) == 1, (
            f"Expected exactly one flaw row at ply {blunder_ply}, "
            f"got {len(blunder_rows)}. All rows: {[(r.ply, r.severity) for r in stored]}"
        )
        blunder_row = blunder_rows[0]

        # Strong assertion: pin the exact motif + confidence the known
        # hanging-piece fixture must produce, so a detector regression that fires
        # the WRONG motif fails loudly instead of passing on a bare not-None check.
        # Renamed tactic_* → allowed_tactic_*.
        assert blunder_row.allowed_tactic_motif == TacticMotifInt.HANGING_PIECE, (
            f"Expected allowed_tactic_motif == HANGING_PIECE ({TacticMotifInt.HANGING_PIECE}) "
            f"at ply {blunder_ply} (PV-fires path), got {blunder_row.allowed_tactic_motif}. "
            f"Verify positions[{blunder_ply + 1}].pv and move_san at ply {blunder_ply}."
        )
        assert blunder_row.allowed_tactic_confidence == TACTIC_CONFIDENCE_HIGH, (
            f"Expected allowed_tactic_confidence == {TACTIC_CONFIDENCE_HIGH} at ply "
            f"{blunder_ply}, got {blunder_row.allowed_tactic_confidence}."
        )


# ---------------------------------------------------------------------------
# TestFromRepairTable
# ---------------------------------------------------------------------------


class TestFromRepairTable:
    """--from-repair-table delegates entirely to
    scripts.opening_cache_repair.run_rederive -- it must NEVER enter this
    script's own delete-then-insert branch, which would wipe blob/tactic-tag
    columns for a repaired game."""

    @pytest.mark.asyncio
    async def test_from_repair_table_delegates(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        """--from-repair-table reclassifies exactly the one 'pending'
        opening_cache_repair_games row and leaves a surviving flaw's blob
        columns intact (proving the diff/upsert path ran, not delete-then-insert)."""
        from scripts.backfill_flaws import run_backfill

        game, blunder_ply, _mistake_ply = committed_analyzed_game

        async with session_factory() as session:
            positions = await fetch_game_positions_ordered(
                session, game_id=game.id, user_id=game.user_id
            )
            flaw_result = classify_game_flaws(game, positions)
        assert isinstance(flaw_result, list) and flaw_result, "fixture must produce flaws"

        async with session_factory() as session:
            for flaw in flaw_result:
                row = flaw_record_to_row(user_id=game.user_id, game_id=game.id, flaw=flaw)
                if flaw["ply"] == blunder_ply:
                    # A pre-existing blob on the ply that must SURVIVE rederive
                    # -- the tell for "diff/upsert ran", not delete-then-insert.
                    row["allowed_pv_lines"] = [
                        {"b": 1, "bm": None, "s": None, "sm": None, "su": ""}
                    ]
                    row["allowed_tactic_motif"] = 5
                session.add(GameFlaw(**row))
            session.add(
                OpeningCacheRepairGame(game_id=game.id, user_id=game.user_id, status="pending")
            )
            # Satisfy run_rederive's stage gate: propagate_finished_at must be
            # non-NULL. This progress row is a genuinely global singleton
            # (id=1), so it is torn down in the finally block below.
            now = datetime.now(timezone.utc)
            session.add(
                OpeningCacheRepairProgress(
                    id=1,
                    seed_finished_at=now,
                    calibrate_finished_at=now,
                    screen_finished_at=now,
                    confirm_finished_at=now,
                    propagate_finished_at=now,
                )
            )
            await session.commit()

        try:
            await run_backfill(
                db="dev",
                user_id=None,
                dry_run=False,
                limit=None,
                session_maker=session_factory,
                from_repair_table=True,
            )

            async with session_factory() as session:
                blunder_row = (
                    await session.execute(
                        select(GameFlaw)
                        .where(GameFlaw.game_id == game.id, GameFlaw.ply == blunder_ply)
                        .options(undefer(GameFlaw.allowed_pv_lines))
                    )
                ).scalar_one_or_none()
                assert blunder_row is not None, "the blunder ply must survive rederive"
                assert blunder_row.allowed_pv_lines == [
                    {"b": 1, "bm": None, "s": None, "sm": None, "su": ""}
                ], "a surviving flaw's blob must be preserved by omission, not wiped"
                assert blunder_row.allowed_tactic_motif == 5

                repair_game = await session.get(OpeningCacheRepairGame, game.id)
                assert repair_game is not None
                assert repair_game.status == "reclassified"
        finally:
            async with session_factory() as session:
                await session.execute(delete(OpeningCacheRepairProgress))
                await session.commit()


# ---------------------------------------------------------------------------
# --oracle-gap re-derive (short checkmates)
# ---------------------------------------------------------------------------

_ORACLE_GAP_USER_ID = 260927

# Scholar's mate, laid out as the drain stores it (post-move evals): the row of the
# mating move holds the mated position's eval, which the engine cannot score.
_MATE_PGN = "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0"
_MATE_SANS = ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#", None]
_MATE_EVALS: list[tuple[int | None, int | None]] = [
    (30, None),
    (25, None),
    (20, None),
    (40, None),
    (35, None),
    (None, 1),  # 3...Nf6?? allows mate in 1
    (None, None),  # mated position
    (None, None),  # terminal row
]


async def _seed_oracle_gap_game(
    session: AsyncSession, user_id: int, evals: list[tuple[int | None, int | None]]
) -> int:
    game = Game(
        user_id=user_id,
        platform="chess.com",
        platform_game_id=str(uuid.uuid4()),
        pgn=_MATE_PGN,
        result="1-0",
        user_color="black",
        time_control_str="600",
        time_control_bucket="rapid",
        time_control_seconds=600,
        base_time_seconds=600,
        increment_seconds=0.0,
        rated=True,
        is_computer_game=False,
        ply_count=7,
        # evals_completed_at too, as on every drained game: left NULL, the game is
        # entry-lane work and the global LIFO lease tests running in parallel
        # (test_eval_worker_endpoints.py::test_lease_lifo) claim it.
        evals_completed_at=datetime.now(timezone.utc),
        full_evals_completed_at=datetime.now(timezone.utc),
        best_moves_completed_at=datetime.now(timezone.utc),
        blobs_completed_at=datetime.now(timezone.utc),
    )
    session.add(game)
    await session.flush()
    for ply, (san, (cp, mate)) in enumerate(zip(_MATE_SANS, evals, strict=True)):
        session.add(
            GamePosition(
                user_id=user_id,
                game_id=game.id,
                ply=ply,
                eval_cp=cp,
                eval_mate=mate,
                phase=0,
                full_hash=ply,
                white_hash=ply,
                black_hash=ply,
                move_san=san,
            )
        )
    return game.id


class TestOracleGapRederive:
    """`--oracle-gap` fills oracle columns + flaws for games the coverage gate
    wrongly rejected at drain time, and leaves genuinely sparse games alone."""

    @pytest.mark.asyncio
    async def test_fills_short_checkmate_and_skips_sparse(
        self, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        from scripts.backfill_flaws import run_backfill

        user_id = _ORACLE_GAP_USER_ID
        sparse_evals = list(_MATE_EVALS)
        sparse_evals[2] = (None, None)  # interior hole: stays GameNotAnalyzed
        try:
            async with session_factory() as session:
                session.add(
                    User(
                        id=user_id,
                        email=f"test-oracle-gap-{user_id}@example.com",
                        hashed_password="x",
                    )
                )
                await session.flush()
                mate_id = await _seed_oracle_gap_game(session, user_id, _MATE_EVALS)
                sparse_id = await _seed_oracle_gap_game(session, user_id, sparse_evals)
                await session.commit()

            await run_backfill(
                db="dev",
                user_id=user_id,
                dry_run=True,
                limit=None,
                oracle_gap=True,
                session_maker=session_factory,
            )
            async with session_factory() as session:
                games = {
                    g.id: g
                    for g in (
                        await session.execute(select(Game).where(Game.user_id == user_id))
                    ).scalars()
                }
                assert games[mate_id].white_blunders is None, "dry run must not write"

            await run_backfill(
                db="dev",
                user_id=user_id,
                dry_run=False,
                limit=None,
                oracle_gap=True,
                session_maker=session_factory,
            )
            async with session_factory() as session:
                games = {
                    g.id: g
                    for g in (
                        await session.execute(select(Game).where(Game.user_id == user_id))
                    ).scalars()
                }
                flaw_plies = (
                    (await session.execute(select(GameFlaw.ply).where(GameFlaw.game_id == mate_id)))
                    .scalars()
                    .all()
                )
            mate_game = games[mate_id]
            assert mate_game.white_blunders is not None
            assert mate_game.black_blunders is not None
            assert mate_game.black_blunders >= 1, "3...Nf6?? allowing mate is a blunder"
            assert 5 in flaw_plies
            assert games[sparse_id].white_blunders is None
        finally:
            async with session_factory() as session:
                await session.execute(delete(Game).where(Game.user_id == user_id))
                await session.execute(delete(User).where(User.id == user_id))
                await session.commit()


# ---------------------------------------------------------------------------
# --stale-flaws re-derive (flaw rows that do not follow from the stored evals)
# ---------------------------------------------------------------------------

_STALE_COMPLETED_AT = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
# A ply of the fixture game whose evals imply no flaw.
_STALE_EXTRA_PLY = 6
_STALE_BLOB = [{"b": 1, "bm": None, "s": None, "sm": None, "su": ""}]
_STALE_TACTIC_MOTIF = 5


async def _stamp_analysed(
    session_factory: async_sessionmaker[AsyncSession], game_id: int, when: datetime
) -> None:
    """Stamp the fixture game like a drained game (the --stale-flaws scope)."""
    async with session_factory() as session:
        await session.execute(
            update(Game)
            .where(Game.id == game_id)
            .values(
                evals_completed_at=when,
                full_evals_completed_at=when,
                best_moves_completed_at=when,
                blobs_completed_at=when,
            )
        )
        await session.commit()


async def _desired_flaw_rows(
    session_factory: async_sessionmaker[AsyncSession], game: Game
) -> dict[int, dict[str, Any]]:
    """{ply: game_flaws row} as the classifier derives it from the stored evals."""
    async with session_factory() as session:
        positions = await fetch_game_positions_ordered(
            session, game_id=game.id, user_id=game.user_id
        )
    flaws = classify_game_flaws(game, positions)
    assert isinstance(flaws, list)
    return {
        flaw["ply"]: flaw_record_to_row(user_id=game.user_id, game_id=game.id, flaw=flaw)
        for flaw in flaws
    }


async def _read_flaw_severities(
    session_factory: async_sessionmaker[AsyncSession], game: Game
) -> dict[int, int]:
    async with session_factory() as session:
        rows = await session.execute(
            select(GameFlaw.ply, GameFlaw.severity).where(
                GameFlaw.game_id == game.id, GameFlaw.user_id == game.user_id
            )
        )
        return {ply: severity for ply, severity in rows.all()}


async def _seed_stale_flaw_rows(
    session_factory: async_sessionmaker[AsyncSession],
    game: Game,
    blunder_ply: int,
    mistake_ply: int,
) -> tuple[dict[int, int], int]:
    """Store the flaw rows of an earlier analysis: the state the June-2026 games are in.

    Against what the evals imply: the blunder is stored as a mistake, the mistake as a
    blunder (with a line blob and a tactic tag that must survive), one implied flaw has
    no row, and one row sits on a ply the evals do not imply. Drill items point at the
    row to delete and at the blunder that is a mistake.

    Returns ({ply: severity} the evals imply, the ply without a row).
    """
    desired = await _desired_flaw_rows(session_factory, game)
    assert _STALE_EXTRA_PLY not in desired
    missing_ply = next(ply for ply in sorted(desired) if ply not in (blunder_ply, mistake_ply))
    rows = {ply: dict(row) for ply, row in desired.items() if ply != missing_ply}
    rows[blunder_ply]["severity"] = 1
    rows[mistake_ply]["severity"] = 2
    rows[mistake_ply]["allowed_pv_lines"] = _STALE_BLOB
    rows[mistake_ply]["allowed_tactic_motif"] = _STALE_TACTIC_MOTIF
    rows[_STALE_EXTRA_PLY] = {**desired[mistake_ply], "ply": _STALE_EXTRA_PLY}
    async with session_factory() as session:
        for row in rows.values():
            session.add(GameFlaw(**row))
        for ply in (_STALE_EXTRA_PLY, mistake_ply):
            session.add(
                DrillItem(
                    user_id=game.user_id, game_id=game.id, ply=ply, due_date=date(2026, 12, 6)
                )
            )
        await session.commit()
    return {ply: row["severity"] for ply, row in desired.items()}, missing_ply


class TestStaleFlawsRederive:
    """`--stale-flaws` finds the games whose flaw rows do not follow from their stored
    evals and re-derives them through the blob-preserving diff/upsert."""

    @pytest.mark.asyncio
    async def test_implied_severities_match_the_classifier(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        """The scan's per-ply rule is the classifier's: same flaws, same severities, and
        None exactly where the classifier says the game is not analysed."""
        from scripts.backfill_flaws import _implied_flaw_severities

        game, blunder_ply, mistake_ply = committed_analyzed_game
        desired = await _desired_flaw_rows(session_factory, game)
        async with session_factory() as session:
            positions = await fetch_game_positions_ordered(
                session, game_id=game.id, user_id=game.user_id
            )

        implied = _implied_flaw_severities(positions)
        assert implied == {ply: row["severity"] for ply, row in desired.items()}
        assert implied is not None
        assert implied[blunder_ply] == 2
        assert implied[mistake_ply] == 1

        for position in positions[2:6]:
            position.eval_cp = None  # interior holes: below the coverage gate
        assert "reason" in classify_game_flaws(game, positions)
        assert _implied_flaw_severities(positions) is None

    @pytest.mark.asyncio
    async def test_dry_run_reports_and_write_rederives(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        from scripts.backfill_flaws import run_backfill, run_stale_flaws

        game, blunder_ply, mistake_ply = committed_analyzed_game
        await _stamp_analysed(session_factory, game.id, _STALE_COMPLETED_AT)
        await _stamp_game(session_factory, game.id)
        desired, missing_ply = await _seed_stale_flaw_rows(
            session_factory, game, blunder_ply, mistake_ply
        )
        stale_rows = await _read_flaw_severities(session_factory, game)

        totals = await run_stale_flaws(
            session_maker=session_factory, user_id=game.user_id, dry_run=True, limit=None, db="dev"
        )

        assert (totals.scanned, totals.not_analyzed, totals.stale_games) == (1, 0, 1)
        assert (totals.missing, totals.extra, totals.other_severity) == (1, 1, 2)
        assert (totals.drill_items_on_extra, totals.drill_items_on_downgraded) == (1, 1)
        assert totals.rederived == 0
        out = capsys.readouterr().out
        assert (
            f"stale game_id={game.id} user_id={game.user_id} missing=[{missing_ply}] "
            f"extra=[{_STALE_EXTRA_PLY}] severity=[{blunder_ply}, {mistake_ply}]"
        ) in out
        assert await _read_flaw_severities(session_factory, game) == stale_rows, "dry run wrote"
        assert await _read_stamp(session_factory, game.id) is not None, "dry run cleared a stamp"

        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=False,
            limit=None,
            stale_flaws=True,
            session_maker=session_factory,
        )

        assert await _read_flaw_severities(session_factory, game) == desired
        assert await _read_stamp(session_factory, game.id) is None
        assert len(_reminder_lines(capsys.readouterr().out)) == 1
        async with session_factory() as session:
            kept = (
                await session.execute(
                    select(GameFlaw)
                    .where(GameFlaw.game_id == game.id, GameFlaw.ply == mistake_ply)
                    .options(undefer(GameFlaw.allowed_pv_lines))
                )
            ).scalar_one()
            assert kept.allowed_pv_lines == _STALE_BLOB, "a surviving row's blob was wiped"
            assert kept.allowed_tactic_motif == _STALE_TACTIC_MOTIF
            stored_game = (
                await session.execute(select(Game).where(Game.id == game.id))
            ).scalar_one()
            assert stored_game.white_blunders == 1
            assert stored_game.white_mistakes == 1
            # drill_items is never written: an item on a deleted flaw drops out at serve time.
            drill_items = await session.scalar(
                select(func.count()).select_from(DrillItem).where(DrillItem.game_id == game.id)
            )
            assert drill_items == 2

        again = await run_stale_flaws(
            session_maker=session_factory, user_id=game.user_id, dry_run=False, limit=None, db="dev"
        )
        assert (again.scanned, again.stale_games, again.rederived) == (1, 0, 0)

    @pytest.mark.asyncio
    async def test_game_in_step_with_its_evals_is_left_alone(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        from scripts.backfill_flaws import run_stale_flaws

        game, _blunder_ply, _mistake_ply = committed_analyzed_game
        await _stamp_analysed(session_factory, game.id, _STALE_COMPLETED_AT)
        desired = await _desired_flaw_rows(session_factory, game)
        async with session_factory() as session:
            for row in desired.values():
                session.add(GameFlaw(**row))
            await session.commit()
        await _stamp_game(session_factory, game.id)

        totals = await run_stale_flaws(
            session_maker=session_factory, user_id=game.user_id, dry_run=False, limit=None, db="dev"
        )

        assert (totals.scanned, totals.stale_games, totals.rederived) == (1, 0, 0)
        assert await _read_stamp(session_factory, game.id) is not None, "a clean game was rewritten"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("completed_from", "completed_to", "expected_scanned"),
        [
            (date(2026, 6, 15), date(2026, 6, 16), 1),
            (date(2026, 6, 16), None, 0),  # the lower bound is inclusive, the game is older
            (None, date(2026, 6, 15), 0),  # the upper bound is exclusive
            (None, None, 1),
        ],
    )
    async def test_completed_window_scopes_the_scan(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
        completed_from: date | None,
        completed_to: date | None,
        expected_scanned: int,
    ) -> None:
        from scripts.backfill_flaws import run_stale_flaws

        game, _blunder_ply, _mistake_ply = committed_analyzed_game
        await _stamp_analysed(session_factory, game.id, _STALE_COMPLETED_AT)

        totals = await run_stale_flaws(
            session_maker=session_factory,
            user_id=game.user_id,
            dry_run=True,
            limit=None,
            db="dev",
            completed_from=completed_from,
            completed_to=completed_to,
        )

        assert totals.scanned == expected_scanned

    @pytest.mark.asyncio
    async def test_game_without_the_full_eval_stamp_is_not_scanned(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
    ) -> None:
        from scripts.backfill_flaws import run_stale_flaws

        game, _blunder_ply, _mistake_ply = committed_analyzed_game

        totals = await run_stale_flaws(
            session_maker=session_factory, user_id=game.user_id, dry_run=True, limit=None, db="dev"
        )

        assert totals.scanned == 0


# ---------------------------------------------------------------------------
# Maia stamp handling (Phase 247 D-09 / D-11)
# ---------------------------------------------------------------------------

_MAIA_REMINDER_FRAGMENT = "backfill_maia_flaws.py --db dev"


async def _stamp_game(session_factory: async_sessionmaker[AsyncSession], game_id: int) -> None:
    async with session_factory() as session:
        await session.execute(
            update(Game).where(Game.id == game_id).values(maia_flaws_completed_at=func.now())
        )
        await session.commit()


async def _read_stamp(
    session_factory: async_sessionmaker[AsyncSession], game_id: int
) -> datetime | None:
    async with session_factory() as session:
        return (
            await session.execute(select(Game.maia_flaws_completed_at).where(Game.id == game_id))
        ).scalar_one()


def _reminder_lines(captured: str) -> list[str]:
    return [line for line in captured.splitlines() if _MAIA_REMINDER_FRAGMENT in line]


class TestMaiaStampHandling:
    """The no-Maia reclassify paths clear the stamp and print the D-11 reminder."""

    @pytest.mark.asyncio
    async def test_backfill_default_branch_maia_unstamps_and_reminds(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        from scripts.backfill_flaws import run_backfill

        game, _blunder_ply, _mistake_ply = committed_analyzed_game
        await _stamp_game(session_factory, game.id)

        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=False,
            limit=None,
            session_maker=session_factory,
        )

        assert await _read_stamp(session_factory, game.id) is None
        lines = _reminder_lines(capsys.readouterr().out)
        assert len(lines) == 1
        assert lines[0].count("1 games") == 1

    @pytest.mark.asyncio
    async def test_backfill_dry_run_maia_keeps_stamp(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        committed_analyzed_game: tuple[Game, int, int],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        from scripts.backfill_flaws import run_backfill

        game, _blunder_ply, _mistake_ply = committed_analyzed_game
        await _stamp_game(session_factory, game.id)

        await run_backfill(
            db="dev",
            user_id=game.user_id,
            dry_run=True,
            limit=None,
            session_maker=session_factory,
        )

        assert await _read_stamp(session_factory, game.id) is not None
        assert _reminder_lines(capsys.readouterr().out) == []

    @pytest.mark.asyncio
    async def test_oracle_gap_maia_unstamps_and_reminds(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        from scripts.backfill_flaws import run_backfill

        user_id = _ORACLE_GAP_USER_ID
        try:
            async with session_factory() as session:
                session.add(
                    User(
                        id=user_id,
                        email=f"test-oracle-gap-maia-{user_id}@example.com",
                        hashed_password="x",
                    )
                )
                await session.flush()
                game_id = await _seed_oracle_gap_game(session, user_id, _MATE_EVALS)
                await session.commit()
            await _stamp_game(session_factory, game_id)

            await run_backfill(
                db="dev",
                user_id=user_id,
                dry_run=False,
                limit=None,
                oracle_gap=True,
                session_maker=session_factory,
            )

            assert await _read_stamp(session_factory, game_id) is None
            lines = _reminder_lines(capsys.readouterr().out)
            assert len(lines) == 1
            assert lines[0].count("1 games") == 1
        finally:
            async with session_factory() as session:
                await session.execute(delete(Game).where(Game.user_id == user_id))
                await session.execute(delete(User).where(User.id == user_id))
                await session.commit()
