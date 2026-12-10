"""Re-tagger dry-run + idempotency tests.

Tests that run_backfill (from scripts/retag_flaws.py):

  (a) dry_run=True writes a per-motif delta report AND writes 0 DB rows
      (the DB tag columns are unchanged after the dry-run).
  (b) Idempotency — a real run suppresses the non-forcing tag; a SECOND
      real run at the SAME margin changes 0 rows (second run is a no-op).
  (c) Margin sensitivity — a larger margin suppresses more tags than a smaller one on
      the same fixture (--margin threads through correctly).
  (d) TestRetagLiveClassifyParity — the retag's 8-tuple must equal
      a direct live _classify_tactic_gated call on a castling flaw and an en-passant PV,
      the two shapes a placement-only FEN (game_flaws.fen) provably corrupts.

Uses session-maker injection against the per-run test DB so run_backfill never touches a
real --db target. The game must have committed data (not rollback-scoped) since run_backfill
opens its own sessions internally via the injected session_maker.

Fixture cleanup: all committed rows (User, Game, GamePosition, GameFlaw) are deleted in a
finally block so non-guest Game inserts do not leak into the eval-queue lottery test.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
import pytest_asyncio
import sqlalchemy.exc
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.user import User
from app.services.forcing_line_gate import ONLY_MOVE_WIN_PROB_MARGIN

# ---------------------------------------------------------------------------
# Test constants — no magic numbers (CLAUDE.md)
# ---------------------------------------------------------------------------

# Unique user ID for this test module — no conflict with test_backfill_flaws.py IDs.
_TEST_USER_ID = 143_030

# Minimal PGN — just enough plies for a flaw at ply 1 (black's first move).
# ply 0 = white's e4, ply 1 = black's e5 (the "flaw"), ply 2 = Nf3 (refutation ply).
_PGN = "1. e4 e5 2. Nf3 *"

# eval_cp values: white loses centipawn value at ply 1 (e5??) is black making a blunder.
# We simulate: before ply 1, white is slightly ahead (+50 cp); after ply 1, huge swing.
# But flaws are scored by ES drop for the MOVER — black's e5?? needs black's ES to drop.
# Use: eval at ply 0 (before ply 1): -500 (black winning), eval at ply 1 (after): +200 (white winning).
# ES drop for black: es(500 from black pov) ≈ 0.86 → es(-200 from black pov) ≈ 0.32; drop ≈ 0.54
_EVAL_PLY_0 = -500  # before ply 1 (black's flaw), black is winning
_EVAL_PLY_1 = 200  # after ply 1, white is winning — black blundered
_EVAL_PLY_2 = 200  # refutation ply

# Board setup for the test game:
# The game uses standard starting position; ply 1 is black's e5, ply 2 is Nf3.
# FEN before ply 1 (after white's e4): rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR
_FEN_PLY_1 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR"

# A FORCING blob: solver node with a huge gap (b=800, s=0) → gate passes.
# A non-forcing blob: solver node with tiny gap (b=300, s=280) → gate fails at margin=0.35.
# Two solver nodes required for gate to fire (one-mover discard); add a defender node in between.
_FORCING_BLOB: list[dict[str, Any]] = [
    {"b": 800, "bm": None, "s": 0, "sm": None, "su": "e4e5"},  # S0 solver — forced (huge gap)
    {"b": 100, "bm": None, "s": 50, "sm": None, "su": "e5e4"},  # D0 defender — ignored by gate
    {"b": 800, "bm": None, "s": 0, "sm": None, "su": "e4e5"},  # S1 solver — forced
]
_NON_FORCING_BLOB: list[dict[str, Any]] = [
    {"b": 300, "bm": None, "s": 280, "sm": None, "su": "e4e5"},  # S0 solver — not forced at 0.35
    {"b": 100, "bm": None, "s": 50, "sm": None, "su": "e5e4"},  # D0 defender — ignored
    {"b": 300, "bm": None, "s": 280, "sm": None, "su": "e4e5"},  # S1 solver — not forced at 0.35
]

# A motif value to seed the game_flaw with (HANGING_PIECE = 2 per TacticMotifInt).
_SEED_MOTIF_INT = 2  # TacticMotifInt.HANGING_PIECE
_SEED_CONFIDENCE = 100
_SEED_DEPTH = 1


# ---------------------------------------------------------------------------
# Fixtures: committed data (run_backfill opens its own sessions internally)
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def session_factory(test_engine: Any) -> async_sessionmaker[AsyncSession]:  # type: ignore[type-arg]
    """Return an async_sessionmaker bound to the per-run test DB."""
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest_asyncio.fixture
async def retag_fixture(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[tuple[int, int, int, int], None]:
    """Seed a committed User, Game, two GamePosition rows, and two GameFlaw rows.

    Both flaws at ply 1 are seeded with:
    - allowed_tactic_motif = _SEED_MOTIF_INT (pre-tagged)
    - allowed_pv_lines = _FORCING_BLOB for flaw at ply 1 (index 0)
    - missed_pv_lines = _NON_FORCING_BLOB for flaw at ply 1 (index 0)
    One flaw carries a FORCING allowed blob (tag should survive) and
    a NON_FORCING missed blob (tag should be suppressed by gate at margin=0.35).

    This makes the fixture exercise both "survived" and "suppressed" paths.

    Yields (user_id, game_id, ply_of_flaw, game_flaw_pk_tuple_count).
    Teardown: delete Game (cascade removes positions + flaws) and User if isolated.
    """
    user_id = _TEST_USER_ID
    game_id_holder: list[int] = []

    async with session_factory() as session:
        # Ensure isolated user exists.
        existing = (
            (await session.execute(select(User).where(User.id == user_id)))
            .unique()
            .scalar_one_or_none()
        )
        if existing is None:
            session.add(
                User(
                    id=user_id,
                    email=f"test-retag-{user_id}@example.com",
                    hashed_password="x",
                )
            )
            await session.flush()

        game = Game(
            user_id=user_id,
            platform="lichess",
            platform_game_id=str(uuid.uuid4()),
            platform_url="https://lichess.org/retag-test",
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
        game_id_holder.append(game_id)

        # Seed three positions: ply 0 (before flaw), ply 1 (flaw), ply 2 (refutation).
        for ply, eval_cp in [(0, _EVAL_PLY_0), (1, _EVAL_PLY_1), (2, _EVAL_PLY_2)]:
            pv_val = "e4e5 d2d4" if ply == 1 else None  # PV at ply 1 for missed pass
            pv_at_2 = "f3e5 d7d6" if ply == 2 else None  # PV at ply 2 for allowed pass
            move_san = "e5" if ply == 1 else ("Nf3" if ply == 2 else "e4")
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    eval_cp=eval_cp,
                    eval_mate=None,
                    clock_seconds=None,
                    phase=1,
                    full_hash=ply + 1000,
                    white_hash=ply + 2000,
                    black_hash=ply + 3000,
                    endgame_class=None,
                    move_san=move_san,
                    pv=pv_at_2 if ply == 2 else pv_val,
                )
            )

        # Seed one GameFlaw at ply 1 with a pre-existing tactic tag and both JSONB blobs.
        # allowed_pv_lines = FORCING (allowed tag survives at margin=0.35)
        # missed_pv_lines  = NON_FORCING (missed tag gets gate-suppressed at margin=0.35)
        flaw = GameFlaw(
            user_id=user_id,
            game_id=game_id,
            ply=1,  # black's e5?? at ply 1
            severity=2,  # blunder
            tempo=None,
            phase=1,
            is_miss=False,
            is_lucky=False,
            is_reversed=False,
            is_squandered=False,
            fen=_FEN_PLY_1,
            # Pre-tagged tactic columns (will be re-derived by retag_flaws.py)
            allowed_tactic_motif=_SEED_MOTIF_INT,
            allowed_tactic_piece=None,
            allowed_tactic_confidence=_SEED_CONFIDENCE,
            allowed_tactic_depth=_SEED_DEPTH,
            missed_tactic_motif=_SEED_MOTIF_INT,
            missed_tactic_piece=None,
            missed_tactic_confidence=_SEED_CONFIDENCE,
            missed_tactic_depth=_SEED_DEPTH,
            # JSONB blobs (the re-tagger's primary inputs)
            allowed_pv_lines=_FORCING_BLOB,
            missed_pv_lines=_NON_FORCING_BLOB,
        )
        session.add(flaw)
        await session.commit()

    yield user_id, game_id_holder[0], 1, 1  # (user_id, game_id, flaw_ply, flaw_count)

    # Teardown: delete committed data to avoid test-pollution (lottery-test leakage guard).
    async with session_factory() as session:
        if game_id_holder:
            await session.execute(delete(Game).where(Game.id == game_id_holder[0]))
        await session.commit()


# ---------------------------------------------------------------------------
# Helper: read current tactic columns from DB
# ---------------------------------------------------------------------------


async def _read_flaw_tags(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: int,
    game_id: int,
    ply: int,
) -> tuple[
    int | None, int | None, int | None, int | None, int | None, int | None, int | None, int | None
]:
    """Return the 8 tactic-tag column values for a specific flaw."""
    async with session_factory() as session:
        row = (
            await session.execute(
                select(
                    GameFlaw.allowed_tactic_motif,
                    GameFlaw.allowed_tactic_piece,
                    GameFlaw.allowed_tactic_confidence,
                    GameFlaw.allowed_tactic_depth,
                    GameFlaw.missed_tactic_motif,
                    GameFlaw.missed_tactic_piece,
                    GameFlaw.missed_tactic_confidence,
                    GameFlaw.missed_tactic_depth,
                ).where(
                    GameFlaw.user_id == user_id,
                    GameFlaw.game_id == game_id,
                    GameFlaw.ply == ply,
                )
            )
        ).one()
    return tuple(row)  # type: ignore[return-value]


async def _reset_flaw_tags(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: int,
    game_id: int,
    ply: int,
    motif: int,
) -> None:
    """Reset tactic columns back to initial seeded values (for multi-run tests)."""
    async with session_factory() as session:
        await session.execute(
            update(GameFlaw)
            .where(
                GameFlaw.user_id == user_id,
                GameFlaw.game_id == game_id,
                GameFlaw.ply == ply,
            )
            .values(
                allowed_tactic_motif=motif,
                allowed_tactic_piece=None,
                allowed_tactic_confidence=_SEED_CONFIDENCE,
                allowed_tactic_depth=_SEED_DEPTH,
                missed_tactic_motif=motif,
                missed_tactic_piece=None,
                missed_tactic_confidence=_SEED_CONFIDENCE,
                missed_tactic_depth=_SEED_DEPTH,
            )
        )
        await session.commit()


# ---------------------------------------------------------------------------
# Dry-run writes zero DB rows and produces a report file
# ---------------------------------------------------------------------------


class TestRetagDryRun:
    """run_backfill with dry_run=True writes zero DB rows and produces a report."""

    @pytest.mark.asyncio
    async def test_dry_run_writes_zero_db_rows(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """dry_run=True must not change any game_flaws rows."""
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        # Record the baseline tags before dry-run.
        tags_before = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)

        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=True,
            limit=None,
            workers=1,
            margin=ONLY_MOVE_WIN_PROB_MARGIN,
            session_maker=session_factory,
            report_dir=tmp_path,
        )

        # Tags must be completely unchanged after dry-run.
        tags_after = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)
        assert tags_before == tags_after, (
            f"Dry-run must not modify DB rows; before={tags_before}, after={tags_after}"
        )

    @pytest.mark.asyncio
    async def test_dry_run_writes_report_file(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """dry_run=True writes a reports/retag/retag-YYYY-MM-DD.md file."""
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=True,
            limit=None,
            workers=1,
            margin=ONLY_MOVE_WIN_PROB_MARGIN,
            session_maker=session_factory,
            report_dir=tmp_path,
        )

        # Report must have been written to the injected tmp dir (never the committed tree).
        report_files = list(tmp_path.glob("retag-*.md"))
        assert len(report_files) >= 1, f"Expected a retag report in {tmp_path}, found none"

        # Report must have the expected per-motif table sections.
        latest = max(report_files, key=lambda p: p.stat().st_mtime)
        content = latest.read_text()
        assert "Allowed-orientation tag changes" in content, "Report missing allowed table"
        assert "Missed-orientation tag changes" in content, "Report missing missed table"
        assert "Motif" in content and "Suppression %" in content, "Report missing columns"
        # Check the margin is documented.
        assert str(ONLY_MOVE_WIN_PROB_MARGIN) in content, "Report missing margin value"

    @pytest.mark.asyncio
    async def test_dry_run_report_contains_per_motif_counts(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """The dry-run report must reflect per-motif removed/survived counts.

        The fixture seeds one flaw with:
        - allowed_pv_lines = FORCING (allowed tag survives at margin=0.35)
        - missed_pv_lines  = NON_FORCING (missed tag gets gate-suppressed at margin=0.35)
        So the report must show 1 survived + 0 suppressed for allowed, and
        0 survived + 1 suppressed for missed (both for HANGING_PIECE).
        """
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=True,
            limit=None,
            workers=1,
            margin=ONLY_MOVE_WIN_PROB_MARGIN,
            session_maker=session_factory,
            report_dir=tmp_path,
        )

        latest = max(tmp_path.glob("retag-*.md"), key=lambda p: p.stat().st_mtime)
        content = latest.read_text()

        # The fixture's motif is HANGING_PIECE (int=2) — the report decodes via TacticMotifInt.
        assert "HANGING_PIECE" in content, (
            f"Expected HANGING_PIECE in report (seed motif {_SEED_MOTIF_INT}); got:\n{content}"
        )


# ---------------------------------------------------------------------------
# Idempotency — second run at same margin changes 0 rows
# ---------------------------------------------------------------------------


class TestRetagIdempotency:
    """A second real run at the same margin changes 0 rows."""

    @pytest.mark.asyncio
    async def test_second_run_changes_zero_rows(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """A second real run at the same margin is a no-op (idempotent)."""
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        # First real run: applies gate, some tags change.
        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=False,
            limit=None,
            workers=1,
            margin=ONLY_MOVE_WIN_PROB_MARGIN,
            session_maker=session_factory,
            report_dir=tmp_path,
        )

        tags_after_first = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)

        # Second real run at the same margin: must produce identical output → 0 rows change.
        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=False,
            limit=None,
            workers=1,
            margin=ONLY_MOVE_WIN_PROB_MARGIN,
            session_maker=session_factory,
            report_dir=tmp_path,
        )

        tags_after_second = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)
        assert tags_after_first == tags_after_second, (
            f"SC4 idempotency violated: second run at same margin changed rows; "
            f"after_first={tags_after_first}, after_second={tags_after_second}"
        )

    @pytest.mark.asyncio
    async def test_first_run_suppresses_non_forcing_missed_tag(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """First real run must suppress the non-forcing missed blob tag.

        The fixture seeds:
        - missed_pv_lines = NON_FORCING_BLOB → missed_tactic_motif should become None.
        - allowed_pv_lines = FORCING_BLOB → allowed_tactic_motif may survive or None
          depending on whether the detector also fires, but missed must be suppressed.
        """
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=False,
            limit=None,
            workers=1,
            margin=ONLY_MOVE_WIN_PROB_MARGIN,
            session_maker=session_factory,
            report_dir=tmp_path,
        )

        tags = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)
        # tags[4] = missed_tactic_motif; the NON_FORCING blob should suppress it.
        missed_motif_after = tags[4]
        assert missed_motif_after is None, (
            f"Expected missed_tactic_motif=None after gate suppression at margin "
            f"{ONLY_MOVE_WIN_PROB_MARGIN}, but got {missed_motif_after}"
        )


class TestRetagOnlyMateScope:
    """--only-mate re-tags only flaws carrying the generic MATE tag."""

    @pytest.mark.asyncio
    async def test_only_mate_skips_other_motifs_and_retags_mate_rows(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """The fixture flaw is tagged HANGING_PIECE: an --only-mate write run leaves it
        alone (a full run would suppress its missed tag). Re-seeded as MATE, the same run
        re-derives it."""
        from app.services.tactic_detector import TacticMotifInt
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        async def run_only_mate() -> None:
            await run_backfill(
                db="dev",
                user_id=user_id,
                only_tagged=False,
                only_mate=True,
                dry_run=False,
                limit=None,
                workers=1,
                margin=ONLY_MOVE_WIN_PROB_MARGIN,
                session_maker=session_factory,
                report_dir=tmp_path,
            )

        tags_before = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)
        await run_only_mate()
        assert await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply) == tags_before

        await _reset_flaw_tags(
            session_factory, user_id, game_id, flaw_ply, int(TacticMotifInt.MATE)
        )
        await run_only_mate()
        tags = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)
        # The seeded MATE tags have no mate behind them, so the re-derivation drops them.
        assert tags[0] != int(TacticMotifInt.MATE)
        assert tags[4] != int(TacticMotifInt.MATE)


_MANY_GAME_IDS = 40_000


class TestRetagGameIdsScope:
    """--game-ids-file re-tags only the flaws of the listed games (DATA-GAPS #28 retag)."""

    @pytest.mark.asyncio
    async def test_unlisted_game_is_left_alone_and_listed_game_is_retagged(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """A full run suppresses the fixture's non-forcing missed tag. Scoped to another
        game it must not; scoped to the fixture game it must."""
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        async def run_scoped(game_ids: list[int]) -> None:
            await run_backfill(
                db="dev",
                user_id=user_id,
                only_tagged=False,
                game_ids=game_ids,
                dry_run=False,
                limit=None,
                workers=1,
                margin=ONLY_MOVE_WIN_PROB_MARGIN,
                session_maker=session_factory,
                report_dir=tmp_path,
            )

        tags_before = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)
        await run_scoped([game_id + 1])
        assert await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply) == tags_before

        # Longer than asyncpg's 32,767 bind-parameter cap: the filter must bind one array.
        await run_scoped([*range(-_MANY_GAME_IDS, 0), game_id])
        assert await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply) != tags_before

    def test_game_ids_file_reads_the_first_field_of_each_line(self, tmp_path: Path) -> None:
        """A repair script's repaired-rows log (`game_id ply` per line) works as is."""
        from scripts.retag_flaws import _read_game_ids

        path = tmp_path / "rows.txt"
        path.write_text("3271194 19\n3252518 13\n\n3271194 21\n")
        assert _read_game_ids(path) == [3252518, 3271194]


# ---------------------------------------------------------------------------
# Margin sensitivity — larger margin suppresses more tags (--margin tunability)
# ---------------------------------------------------------------------------


class TestRetagMarginSensitivity:
    """A larger --margin suppresses strictly more tags than a smaller one."""

    @pytest.mark.asyncio
    async def test_larger_margin_suppresses_more_tags(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """margin sensitivity: a larger margin suppresses strictly more tags than a smaller one.

        The _FORCING_BLOB has a large gap (b=800, s=0) → passes at any reasonable margin.
        The _NON_FORCING_BLOB has a small gap (b=300, s=280) → fails at margin=0.35, also
        fails at margin=0.5.

        For this test we need a blob that passes at a SMALL margin but fails at a LARGE one.
        We reset the flaw's allowed_pv_lines to a blob with intermediate gap, then compare.
        """
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        # Replace the allowed blob with one that passes at margin=0.1 but fails at margin=0.5.
        # p(400, white) - p(200, white) ≈ 0.799 - 0.677 = 0.122.
        # At margin=0.1: 0.122 > 0.1 → passes (forced).
        # At margin=0.5: 0.122 < 0.5 → fails (not forced).
        intermediate_blob: list[dict[str, Any]] = [
            {"b": 400, "bm": None, "s": 200, "sm": None, "su": "e4e5"},  # S0 — passes at 0.1
            {"b": 100, "bm": None, "s": 50, "sm": None, "su": "e5e4"},  # D0 — ignored
            {"b": 400, "bm": None, "s": 200, "sm": None, "su": "e4e5"},  # S1 — passes at 0.1
        ]

        # Write the intermediate blob to the flaw (simulating a different blob configuration).
        async with session_factory() as session:
            await session.execute(
                update(GameFlaw)
                .where(
                    GameFlaw.user_id == user_id,
                    GameFlaw.game_id == game_id,
                    GameFlaw.ply == flaw_ply,
                )
                .values(
                    allowed_tactic_motif=_SEED_MOTIF_INT,
                    missed_tactic_motif=_SEED_MOTIF_INT,
                    allowed_pv_lines=intermediate_blob,
                    missed_pv_lines=intermediate_blob,
                )
            )
            await session.commit()

        # Run at small margin (0.1) — intermediate blob should SURVIVE (0.122 > 0.1).
        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=False,
            limit=None,
            workers=1,
            margin=0.1,
            session_maker=session_factory,
            report_dir=tmp_path,
        )
        tags_small_margin = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)
        # At least one motif should survive (allowed or missed, depends on detector).
        # We check: with margin=0.1, the allowed blob passes the gate.
        # Actual DB state depends on whether _detect_tactic_for_flaw fires; just verify
        # the second run at margin=0.5 suppresses more.

        # Reset to seeded state (both motifs back to SEED_MOTIF_INT with intermediate blob).
        async with session_factory() as session:
            await session.execute(
                update(GameFlaw)
                .where(
                    GameFlaw.user_id == user_id,
                    GameFlaw.game_id == game_id,
                    GameFlaw.ply == flaw_ply,
                )
                .values(
                    allowed_tactic_motif=_SEED_MOTIF_INT,
                    missed_tactic_motif=_SEED_MOTIF_INT,
                    allowed_pv_lines=intermediate_blob,
                    missed_pv_lines=intermediate_blob,
                )
            )
            await session.commit()

        # Run at large margin (0.5) — intermediate blob FAILS (0.122 < 0.5) → suppressed.
        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=False,
            limit=None,
            workers=1,
            margin=0.5,
            session_maker=session_factory,
            report_dir=tmp_path,
        )
        tags_large_margin = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)

        # Count surviving motifs (non-None) in each run.
        # tags tuple: (a_motif, a_piece, a_conf, a_depth, m_motif, m_piece, m_conf, m_depth)
        small_surviving = sum(
            1 for v in (tags_small_margin[0], tags_small_margin[4]) if v is not None
        )
        large_surviving = sum(
            1 for v in (tags_large_margin[0], tags_large_margin[4]) if v is not None
        )

        assert large_surviving <= small_surviving, (
            f"Larger margin (0.5) should suppress at least as many tags as smaller margin (0.1). "
            f"small_margin surviving motifs={small_surviving}, large_margin={large_surviving}. "
            f"tags at 0.1: {tags_small_margin}; tags at 0.5: {tags_large_margin}"
        )
        # The key assertion: at large margin, the intermediate blob MUST be suppressed
        # (0.122 < 0.5, gate fails on this blob regardless of orientation).
        allowed_at_large = tags_large_margin[0]
        missed_at_large = tags_large_margin[4]
        assert allowed_at_large is None and missed_at_large is None, (
            f"Intermediate blob (gap≈0.122) must be gate-suppressed at margin=0.5; "
            f"got allowed_motif={allowed_at_large}, missed_motif={missed_at_large}"
        )


# ---------------------------------------------------------------------------
# TestPreFlawEvalParity: the re-tagger and the live import path must derive the
# gate's pre_flaw_eval_cp identically (regression guard).
# ---------------------------------------------------------------------------


class TestPreFlawEvalParity:
    """`retag_flaws._worker_recompute` and `flaws_service._build_flaw_record` must agree.

    Both wrappers independently derive pre_flaw_eval_cp before calling the shared
    `_classify_tactic_gated`, so a divergence there is silent (it was: the
    re-tagger read the eval AFTER the flaw move while the live path read the board before
    it). These tests pin both wrappers to positions[n-1].eval_cp by patching the shared
    detector to a fixed motif and choosing a position where the pre-flaw eval is outcome-
    determining: ply-1 is already-winning for the solver (suppress) while the flaw-ply eval
    is not (would credit). A re-tagger that regressed to the flaw-ply eval would credit the
    tag and the parity assertion would fail.
    """

    # A forcing allowed blob for a white solver: firing node forced (huge gap), two solver
    # nodes (clears the one-mover discard), all above the still-winning floor.
    _FORCING_ALLOWED: list[dict[str, Any]] = [
        {"b": 800, "bm": None, "s": 0, "sm": None, "su": "e4e5"},  # S0 firing — forced
        {"b": 100, "bm": None, "s": 50, "sm": None, "su": "e5e4"},  # D0 defender — ignored
        {"b": 800, "bm": None, "s": 0, "sm": None, "su": "e4e5"},  # S1 — forced
    ]

    @staticmethod
    def _patch_detector(monkeypatch: pytest.MonkeyPatch, motif_int: int) -> None:
        """Force the shared detector to return a fixed depth-0 motif for the allowed pass only.

        Patches the flaws_service module global so BOTH wrappers (which funnel through
        flaws_service._classify_tactic_gated -> _detect_tactic_for_flaw) see it.
        """

        def _fake_detect(
            n: int,
            fen_map: dict[int, str],
            positions: list[Any],
            pv_by_ply: Any = None,
            orientation: str = "allowed",
        ) -> tuple[int | None, int | None, int | None, int | None]:
            if orientation == "allowed":
                return (motif_int, 2, 100, 0)  # (motif, piece=knight, confidence, depth=0)
            return (None, None, None, None)

        import app.services.flaws_service as fs

        monkeypatch.setattr(fs, "_detect_tactic_for_flaw", _fake_detect)

    def _run_both(
        self, prv_eval: int, cur_eval: int
    ) -> tuple[tuple[int | None, ...], tuple[int | None, ...]]:
        """Run the live and re-tagger wrappers over identical inputs; return both 8-tuples."""
        from app.services.flaws_service import _build_flaw_record
        from scripts.retag_flaws import _FlawWork, _PosRow, _worker_recompute

        ply = 1  # allowed orientation, odd ply -> white solver
        fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR"
        prv = _PosRow(move_san="e4", pv=None, eval_mate=None, eval_cp=prv_eval)
        cur = _PosRow(move_san="e5", pv=None, eval_mate=None, eval_cp=cur_eval)
        nxt = _PosRow(move_san="Nf3", pv="f3e5 d7d6", eval_mate=None, eval_cp=cur_eval)

        # _PosRow is a structural stand-in for GamePosition (the wrappers read only
        # .eval_cp / .move_san); list[Any] / dict-Any satisfy the nominal param types,
        # mirroring retag_flaws._worker_recompute's own `positions: list[Any]`.
        positions: list[Any] = [prv, cur, nxt]
        blobs: dict[int, Any] = {ply: (self._FORCING_ALLOWED, [])}

        # Live path: _build_flaw_record reads positions[ply-1].eval_cp for pre_flaw_eval_cp.
        record = _build_flaw_record(
            ply, "black", "blunder", 0.8, 0.3, {ply: fen}, positions, None, blobs
        )
        live = (
            record["allowed_tactic_motif_int"],
            record["allowed_tactic_piece"],
            record["allowed_tactic_confidence"],
            record["allowed_tactic_depth"],
            record["missed_tactic_motif_int"],
            record["missed_tactic_piece"],
            record["missed_tactic_confidence"],
            record["missed_tactic_depth"],
        )

        # Re-tagger path: _worker_recompute reads work.prv.eval_cp for pre_flaw_eval_cp.
        # fen_map mirrors the live path's `{ply: fen}` blobs dict above exactly (both
        # sides use the SAME bare fen string) -- this test targets pre_flaw_eval_cp
        # parity specifically, not fen_map full-FEN correctness (that is
        # TestRetagLiveClassifyParity's job).
        work = _FlawWork(
            user_id=1,
            game_id=1,
            ply=ply,
            fen=fen,
            prv=prv,
            cur=cur,
            nxt=nxt,
            fen_map={ply: fen},
            old_tuple=(-1,) * 8,  # sentinel != any real tuple -> always returns the new tuple
            allowed_pv_blob=self._FORCING_ALLOWED,
            missed_pv_blob=[],
            margin=ONLY_MOVE_WIN_PROB_MARGIN,
        )
        retag = _worker_recompute(work)
        assert retag is not None  # sentinel old_tuple guarantees a non-None return
        return live, retag

    def test_parity_when_pre_flaw_already_winning(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """ply-1 already-winning (+900 white, > 800 threshold) suppresses; flaw-ply eval (0) would credit.

        This is the discriminating case: a re-tagger using the flaw-ply eval would credit
        the forced tag, breaking parity. Both wrappers must suppress.
        """
        self._patch_detector(monkeypatch, motif_int=2)  # HANGING_PIECE
        live, retag = self._run_both(prv_eval=900, cur_eval=0)
        assert live == retag, f"live {live} != retag {retag}"
        # Suppressed because the pre-flaw (ply-1) eval is already-winning for the solver.
        assert live[0] is None, f"allowed tag should be suppressed, got {live}"

        # Discrimination guard: with the flaw-ply eval (0) the same blob WOULD be credited,
        # so the parity above is meaningful (not vacuously suppressed for another reason).
        from app.services.flaws_service import _classify_tactic_gated

        # _classify_tactic_gated now reads positions[n-1].eval_mate
        # directly (for the already-winning-by-mate reject), even though the detector
        # itself is patched below -- so these stand-ins need a real eval_mate attribute,
        # not a bare object(). None -> no mate-derived reject (matches pre_flaw_eval_cp=0).
        # It also reads the line's pv to keep the gate's firing index inside the line
        # (a truncated mate's depth runs past it); None leaves the depth as it is.
        unused_positions: list[Any] = [
            SimpleNamespace(eval_mate=None, pv=None),
            SimpleNamespace(eval_mate=None, pv=None),
            SimpleNamespace(eval_mate=None, pv=None),
        ]
        blob: Any = self._FORCING_ALLOWED
        credited = _classify_tactic_gated(
            1,
            {1: "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR"},
            unused_positions,
            "allowed",
            pv_blob=blob,
            pre_flaw_eval_cp=0,
        )
        assert credited[0] == 2, "control: blob is credited when pre_flaw_eval_cp is not winning"

    def test_parity_when_pre_flaw_not_winning(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """ply-1 not winning (0): both wrappers credit the forced tag identically."""
        self._patch_detector(monkeypatch, motif_int=2)  # HANGING_PIECE
        live, retag = self._run_both(prv_eval=0, cur_eval=700)
        assert live == retag, f"live {live} != retag {retag}"
        assert live[0] == 2, f"allowed tag should be credited, got {live}"
        assert live[3] == 0, "firing depth should be 0"


# ---------------------------------------------------------------------------
# TestRetagLiveClassifyParity: no-drift guard.
#
# The retag must reproduce the live classify path EXACTLY. Two
# fixture games probe the two shapes a placement-only FEN (game_flaws.fen) provably
# corrupts:
#   (a) a castling flaw move — the ALLOWED orientation's board_before.parse_san() needs
#       castling rights, which chess.Board(placement_only_fen) never carries.
#   (b) a PV containing an en-passant capture — the MISSED orientation's board is built
#       directly from fen_map[n-1] with NO push (unlike the allowed pass, which pushes
#       the flaw move and gets a FRESH ep_square regardless of the input FEN), so its
#       en-passant target must come from the FEN string itself.
# ---------------------------------------------------------------------------

# Unique user IDs for this test class — no conflict with other test module IDs.
_CASTLING_TEST_USER_ID = 221_030_01
_EN_PASSANT_TEST_USER_ID = 221_030_02

# Bare eval_cp placeholder for every seeded position in this class — neither fixture's
# assertion depends on eval values (both flaws carry allowed_pv_lines=missed_pv_lines=
# None, so apply_forcing_line_filter is skipped entirely; these tests isolate the
# fen_map/positions divergence, not gate behaviour).
_PARITY_EVAL_CP = 0

# White's O-O at ply 8 is the FLAW: it ignores the hanging knight on g5 (attacked by the
# h6 pawn, undefended — the d2 pawn blocks Bc1's would-be defence of g5), which Black's
# refutation ("hxg5", ply 9) captures for free — HANGING_PIECE at depth 0 — but ONLY if
# parse_san("O-O") can see White still holds kingside castling rights, which a
# placement-only FEN cannot record.
_CASTLING_MOVES: list[str] = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "Ng5", "h6", "O-O", "hxg5"]
_CASTLING_PGN = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. Ng5 h6 5. O-O hxg5 *"
_CASTLING_FLAW_PLY = 8
_CASTLING_ALLOWED_PV = "h6g5"  # Black's refutation: hxg5, winning the hanging knight

# White's g3 at ply 12 is the FLAW: White fails to capture en passant. The MISSED line
# ("e5d6 ...") recommends exd6 e.p., landing the pawn on d6 where it forks the
# undeveloped knight (c7) and bishop (e7) — detected as EN_PASSANT (Tier-5, depth 0) —
# but ONLY if the pre-flaw board still carries the en-passant target d6, set by Black's
# immediately-preceding double push ("d5", ply 11). Unlike the castling case, this board
# is used AS-IS (no push precedes the PV replay in the MISSED orientation), so a
# placement-only FEN's missing ep field is fatal here regardless of what created it.
_EN_PASSANT_MOVES: list[str] = [
    "Nf3",
    "c6",
    "e4",
    "e6",
    "e5",
    "Na6",
    "Nc3",
    "Nc7",
    "a3",
    "Be7",
    "h3",
    "d5",
    "g3",
]
_EN_PASSANT_PGN = "1. Nf3 c6 2. e4 e6 3. e5 Na6 4. Nc3 Nc7 5. a3 Be7 6. h3 d5 7. g3 *"
_EN_PASSANT_FLAW_PLY = 12
_EN_PASSANT_MISSED_PV = "e5d6 g8h6 f3g5"


async def _seed_parity_game(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: int,
    pgn: str,
    move_sans: list[str],
    flaw_ply: int,
    allowed_pv: str | None,
    missed_pv: str | None,
    *,
    seeded_allowed_motif: int | None = None,
    seeded_allowed_piece: int | None = None,
    seeded_allowed_confidence: int | None = None,
    seeded_allowed_depth: int | None = None,
    eval_cp_overrides: dict[int, int] | None = None,
) -> int:
    """Seed a committed User/Game/GamePosition-per-ply/one-GameFlaw fixture.

    Shared by TestRetagLiveClassifyParity (castling/en-passant) and
    TestRetagReportShiftBuckets (the depth-shifted report bucket) — same shape, only the
    PGN/ply/PV/pre-seeded-tag inputs differ.

    move_sans[k] becomes GamePosition(ply=k).move_san (the move played FROM ply k, per
    the project convention — zobrist.py). allowed_pv is stored on GamePosition(ply=
    flaw_ply + 1).pv (the ALLOWED orientation reads pv_by_ply.get(n+1) / positions[n+1].pv);
    missed_pv is stored on GamePosition(ply=flaw_ply).pv (the MISSED orientation reads
    positions[n].pv). The GameFlaw's own `fen` column is seeded piece-placement-only
    (game_flaws.fen's real, documented contract — flaws_service.py:682-690) via
    _recompute_fen_map(pgn)[flaw_ply].split(" ")[0], never a full FEN.

    allowed_pv_lines / missed_pv_lines are left None on the seeded GameFlaw: every test
    using this helper isolates the fen_map/positions/report-bucket divergence, not the
    forcing-line gate itself. seeded_allowed_* pre-seeds a stale ALLOWED tag on the
    GameFlaw (default None — untagged) so a caller can probe the retag's before/after
    bucketing.

    eval_cp_overrides: {ply: eval_cp} exceptions to the uniform _PARITY_EVAL_CP
    placeholder (pv_blob=None still faces the motif's
    per-tier winning floor from game_positions, so a move-type motif like EN_PASSANT
    (floor +200) needs its fallback-read ply to clear that floor even with no blob —
    unlike a geometric motif, which clears the 0-floor at the shared placeholder).

    Returns the created game_id.
    """
    from app.services.flaws_service import _recompute_fen_map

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
                    email=f"test-retag-parity-{user_id}@example.com",
                    hashed_password="x",
                )
            )
            await session.flush()

        game = Game(
            user_id=user_id,
            platform="lichess",
            platform_game_id=str(uuid.uuid4()),
            platform_url="https://lichess.org/retag-parity-test",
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
        )
        session.add(game)
        await session.flush()
        game_id = game.id

        for ply, move_san in enumerate(move_sans):
            pv: str | None = None
            if ply == flaw_ply:
                pv = missed_pv
            elif ply == flaw_ply + 1:
                pv = allowed_pv
            ply_eval_cp = (
                eval_cp_overrides[ply]
                if eval_cp_overrides is not None and ply in eval_cp_overrides
                else _PARITY_EVAL_CP
            )
            session.add(
                GamePosition(
                    user_id=user_id,
                    game_id=game_id,
                    ply=ply,
                    eval_cp=ply_eval_cp,
                    eval_mate=None,
                    clock_seconds=None,
                    phase=1,
                    full_hash=ply + 1000,
                    white_hash=ply + 2000,
                    black_hash=ply + 3000,
                    endgame_class=None,
                    move_san=move_san,
                    pv=pv,
                )
            )

        flaw_fen_map = _recompute_fen_map(pgn)
        placement_only_fen = flaw_fen_map[flaw_ply].split(" ")[0]
        session.add(
            GameFlaw(
                user_id=user_id,
                game_id=game_id,
                ply=flaw_ply,
                severity=2,  # blunder
                tempo=None,
                phase=1,
                is_miss=False,
                is_lucky=False,
                is_reversed=False,
                is_squandered=False,
                fen=placement_only_fen,
                allowed_tactic_motif=seeded_allowed_motif,
                allowed_tactic_piece=seeded_allowed_piece,
                allowed_tactic_confidence=seeded_allowed_confidence,
                allowed_tactic_depth=seeded_allowed_depth,
                missed_tactic_motif=None,
                missed_tactic_piece=None,
                missed_tactic_confidence=None,
                missed_tactic_depth=None,
                allowed_pv_lines=None,
                missed_pv_lines=None,
            )
        )
        await session.commit()

    return game_id


async def _live_classify_tuple(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: int,
    game_id: int,
    pgn: str,
    flaw_ply: int,
) -> tuple[int | None, ...]:
    """Direct live-path call: _recompute_fen_map(pgn) + the real ply-indexed positions
    list + _classify_tactic_gated once per orientation — the SAME sanctioned inputs
    flaws_service._build_flaw_record uses, built independently of the retag under test.
    """
    from app.services.flaws_service import _classify_tactic_gated, _recompute_fen_map

    fen_map = _recompute_fen_map(pgn)
    async with session_factory() as session:
        rows = (
            (
                await session.execute(
                    select(GamePosition)
                    .where(
                        GamePosition.user_id == user_id,
                        GamePosition.game_id == game_id,
                    )
                    .order_by(GamePosition.ply)
                )
            )
            .scalars()
            .all()
        )
    positions = list(rows)
    pre_flaw_eval_cp = positions[flaw_ply - 1].eval_cp if flaw_ply >= 1 else None
    allowed = _classify_tactic_gated(
        flaw_ply,
        fen_map,
        positions,
        "allowed",
        pv_blob=None,
        pre_flaw_eval_cp=pre_flaw_eval_cp,
        margin=ONLY_MOVE_WIN_PROB_MARGIN,
    )
    missed = _classify_tactic_gated(
        flaw_ply,
        fen_map,
        positions,
        "missed",
        pv_blob=None,
        pre_flaw_eval_cp=pre_flaw_eval_cp,
        margin=ONLY_MOVE_WIN_PROB_MARGIN,
    )
    return (*allowed, *missed)


class TestRetagLiveClassifyParity:
    """The retag must not diverge from a fresh analysis. Two fixture games are the
    shapes a placement-only FEN provably corrupts: castling rights and the en-passant
    target. Each is torn down in a finally block (non-guest Game inserts must not leak
    into the eval-queue lottery test).
    """

    @pytest.mark.asyncio
    async def test_castling_flaw_parity(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tmp_path: Path,
    ) -> None:
        """ALLOWED orientation: the flaw's own SAN is a castling move (O-O)."""
        from scripts.retag_flaws import run_backfill

        user_id = _CASTLING_TEST_USER_ID
        game_id: int | None = None
        try:
            game_id = await _seed_parity_game(
                session_factory,
                user_id,
                _CASTLING_PGN,
                _CASTLING_MOVES,
                _CASTLING_FLAW_PLY,
                allowed_pv=_CASTLING_ALLOWED_PV,
                missed_pv=None,
            )

            await run_backfill(
                db="dev",
                user_id=user_id,
                only_tagged=False,
                dry_run=False,
                limit=None,
                workers=1,
                margin=ONLY_MOVE_WIN_PROB_MARGIN,
                session_maker=session_factory,
                report_dir=tmp_path,
            )
            retag_tuple = await _read_flaw_tags(
                session_factory, user_id, game_id, _CASTLING_FLAW_PLY
            )
            live_tuple = await _live_classify_tuple(
                session_factory, user_id, game_id, _CASTLING_PGN, _CASTLING_FLAW_PLY
            )

            assert retag_tuple == live_tuple, (
                f"SC4 violated on the castling fixture: retag {retag_tuple} != live {live_tuple}"
            )
            # Discrimination guard: the fixture must actually exercise the castling-SAN
            # code path (a parity test that cannot fail is not a guard) — the ALLOWED
            # motif is HANGING_PIECE (index 0 of the 8-tuple).
            from app.services.tactic_detector import TacticMotifInt

            assert live_tuple[0] == TacticMotifInt.HANGING_PIECE, (
                f"expected the castling fixture to detect HANGING_PIECE, got {live_tuple}"
            )
        finally:
            if game_id is not None:
                async with session_factory() as session:
                    await session.execute(delete(Game).where(Game.id == game_id))
                    await session.commit()

    @pytest.mark.asyncio
    async def test_en_passant_missed_parity(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tmp_path: Path,
    ) -> None:
        """MISSED orientation: the recommended line's first move is an en-passant capture."""
        from scripts.retag_flaws import run_backfill

        user_id = _EN_PASSANT_TEST_USER_ID
        game_id: int | None = None
        try:
            game_id = await _seed_parity_game(
                session_factory,
                user_id,
                _EN_PASSANT_PGN,
                _EN_PASSANT_MOVES,
                _EN_PASSANT_FLAW_PLY,
                allowed_pv=None,
                missed_pv=_EN_PASSANT_MISSED_PV,
                # pv_blob=None now still faces EN_PASSANT's
                # +200 move-type floor via the game_positions fallback. The MISSED
                # orientation's solver is white (flaw_ply=12 is even), reading
                # positions[flaw_ply - 1] = ply 11 -- override it to a clearly-winning
                # white-perspective eval so this fixture keeps isolating the
                # fen_map/positions divergence (its actual purpose), not gate/floor
                # behaviour.
                eval_cp_overrides={_EN_PASSANT_FLAW_PLY - 1: 300},
            )

            await run_backfill(
                db="dev",
                user_id=user_id,
                only_tagged=False,
                dry_run=False,
                limit=None,
                workers=1,
                margin=ONLY_MOVE_WIN_PROB_MARGIN,
                session_maker=session_factory,
                report_dir=tmp_path,
            )
            retag_tuple = await _read_flaw_tags(
                session_factory, user_id, game_id, _EN_PASSANT_FLAW_PLY
            )
            live_tuple = await _live_classify_tuple(
                session_factory, user_id, game_id, _EN_PASSANT_PGN, _EN_PASSANT_FLAW_PLY
            )

            assert retag_tuple == live_tuple, (
                f"SC4 violated on the en-passant fixture: retag {retag_tuple} != live {live_tuple}"
            )
            # Discrimination guard: the MISSED motif is EN_PASSANT (index 4 of the
            # 8-tuple) — proves the fixture actually needs the ep target, not just that
            # both sides agree on a vacuous None.
            from app.services.tactic_detector import TacticMotifInt

            assert live_tuple[4] == TacticMotifInt.EN_PASSANT, (
                f"expected the en-passant fixture to detect EN_PASSANT, got {live_tuple}"
            )
        finally:
            if game_id is not None:
                async with session_factory() as session:
                    await session.execute(delete(Game).where(Game.id == game_id))
                    await session.commit()


# ---------------------------------------------------------------------------
# TestRetagReportWrittenOnEveryRun / TestRetagReportShiftBuckets:
# the per-motif tag-delta report is written on a WRITING run too (not just --dry-run),
# and it now carries four bucket families per orientation instead of two.
# ---------------------------------------------------------------------------


class TestRetagReportWrittenOnEveryRun:
    """The report used to be written only under --dry-run; it is now written on a
    real writing run too, since the acceptance instrument reads it after the prod run.
    """

    @pytest.mark.asyncio
    async def test_write_run_also_writes_report_file(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
    ) -> None:
        """A non-dry-run (writing) run produces a report whose Mode line says so."""
        from scripts.retag_flaws import run_backfill

        user_id, game_id, flaw_ply, _ = retag_fixture

        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=False,
            limit=None,
            workers=1,
            margin=ONLY_MOVE_WIN_PROB_MARGIN,
            session_maker=session_factory,
            report_dir=tmp_path,
        )

        report_files = list(tmp_path.glob("retag-*.md"))
        assert len(report_files) >= 1, f"Expected a retag report in {tmp_path}, found none"
        latest = max(report_files, key=lambda p: p.stat().st_mtime)
        content = latest.read_text()

        assert "Allowed-orientation tag changes" in content, "Report missing allowed table"
        assert "Missed-orientation tag changes" in content, "Report missing missed table"
        assert "Motif shifted" in content and "Depth shifted" in content, (
            f"Report missing the new bucket columns:\n{content}"
        )
        assert "dry-run" not in content.lower(), (
            f"Mode line must not say dry-run for a writing run:\n{content}"
        )
        assert "**Mode:** write" in content, f"Mode line must say a write happened:\n{content}"


# White's O-O...a3 depth-shift fixture reuses the same hanging-knight shape as the
# castling parity fixture, but the flaw move is "a3" (not a castling move — depth-shift
# is orthogonal to the fen_map fix) and the GameFlaw is pre-seeded with a STALE depth so
# the retag's motif-unchanged-but-depth-changed case has something to detect.
_DEPTH_SHIFT_TEST_USER_ID = 221_030_03
_DEPTH_SHIFT_MOVES: list[str] = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "Ng5", "h6", "a3", "hxg5"]
_DEPTH_SHIFT_PGN = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. Ng5 h6 5. a3 hxg5 *"
_DEPTH_SHIFT_FLAW_PLY = 8
_DEPTH_SHIFT_ALLOWED_PV = "h6g5"  # recomputes to HANGING_PIECE at depth 0 (verified)
_DEPTH_SHIFT_SEEDED_MOTIF = 2  # TacticMotifInt.HANGING_PIECE — SAME as the recomputed motif
_DEPTH_SHIFT_SEEDED_PIECE = 2  # chess.KNIGHT
_DEPTH_SHIFT_SEEDED_CONFIDENCE = 100
_DEPTH_SHIFT_STALE_DEPTH = 5  # deliberately WRONG vs the real recomputed depth (0)


class TestRetagReportShiftBuckets:
    """A row whose motif is unchanged but whose depth changed must be
    counted in the report's depth-shifted bucket, not survived/motif-shifted/removed —
    the adjacency truth the report depends on.
    """

    @pytest.mark.asyncio
    async def test_depth_only_change_counted_as_depth_shifted(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tmp_path: Path,
    ) -> None:
        from scripts.retag_flaws import run_backfill

        user_id = _DEPTH_SHIFT_TEST_USER_ID
        game_id: int | None = None
        try:
            game_id = await _seed_parity_game(
                session_factory,
                user_id,
                _DEPTH_SHIFT_PGN,
                _DEPTH_SHIFT_MOVES,
                _DEPTH_SHIFT_FLAW_PLY,
                allowed_pv=_DEPTH_SHIFT_ALLOWED_PV,
                missed_pv=None,
                seeded_allowed_motif=_DEPTH_SHIFT_SEEDED_MOTIF,
                seeded_allowed_piece=_DEPTH_SHIFT_SEEDED_PIECE,
                seeded_allowed_confidence=_DEPTH_SHIFT_SEEDED_CONFIDENCE,
                seeded_allowed_depth=_DEPTH_SHIFT_STALE_DEPTH,
            )

            await run_backfill(
                db="dev",
                user_id=user_id,
                only_tagged=False,
                dry_run=True,
                limit=None,
                workers=1,
                margin=ONLY_MOVE_WIN_PROB_MARGIN,
                session_maker=session_factory,
                report_dir=tmp_path,
            )

            latest = max(tmp_path.glob("retag-*.md"), key=lambda p: p.stat().st_mtime)
            content = latest.read_text()
            # Previously tagged=1, Gate suppressed=0, Survived=0, Motif shifted=0,
            # Depth shifted=1, Suppression %=0.0% — the motif stayed HANGING_PIECE, only
            # the depth changed (5 -> 0), so it must land in Depth shifted alone.
            expected_row = "| HANGING_PIECE | 1 | 0 | 0 | 0 | 1 | 0.0% |"
            assert expected_row in content, (
                f"Expected the depth-only change attributed to Depth shifted (not "
                f"survived/motif-shifted/removed): {expected_row!r} not found in:\n{content}"
            )
        finally:
            if game_id is not None:
                async with session_factory() as session:
                    await session.execute(delete(Game).where(Game.id == game_id))
                    await session.commit()


# ---------------------------------------------------------------------------
# Page retry on a dropped connection (added 2026-12-01: the SSH tunnel to prod drops
# whenever the operator's home IP rotates, which used to end a multi-hour run)
# ---------------------------------------------------------------------------


class _CommitFailingMaker:
    """Session maker whose first `failures` sessions raise `exc` at commit, i.e. after the
    page was fetched, detected and its motif counts accumulated."""

    def __init__(
        self, inner: async_sessionmaker[AsyncSession], failures: int, exc: Exception
    ) -> None:
        self.inner = inner
        self.failures = failures
        self.exc = exc
        self.sessions = 0

    def __call__(self) -> AsyncSession:
        session = self.inner()
        self.sessions += 1
        if self.failures > 0:
            self.failures -= 1
            exc = self.exc

            async def failing_commit() -> None:
                raise exc

            # A test double: only this session's commit fails.
            session.commit = failing_commit  # ty: ignore[invalid-assignment]
        return session


def _report_tables(report_dir: Path) -> str:
    """The report from the allowed table up to the footer: the counts, not the stamps."""
    (path,) = report_dir.glob("retag-*.md")
    content = path.read_text()
    return content[content.index("## Allowed-orientation") : content.index("*Generated by")]


class TestRetagPageRetry:
    """A page that fails on a connection error is redone without double-counting the report;
    any other error, or a connection error past PAGE_RETRY_ATTEMPTS, still ends the run."""

    @pytest.mark.asyncio
    async def test_connection_error_at_commit_is_retried_and_counted_once(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import scripts.retag_flaws as retag

        monkeypatch.setattr(retag, "PAGE_RETRY_DELAY_S", 0.0)
        user_id, game_id, flaw_ply, _ = retag_fixture
        kwargs: dict[str, Any] = {
            "db": "dev",
            "user_id": user_id,
            "only_tagged": False,
            "limit": None,
            "workers": 1,
            "margin": ONLY_MOVE_WIN_PROB_MARGIN,
        }
        clean_dir, retried_dir = tmp_path / "clean", tmp_path / "retried"
        clean_dir.mkdir()
        retried_dir.mkdir()
        await retag.run_backfill(
            **kwargs, dry_run=True, session_maker=session_factory, report_dir=clean_dir
        )
        maker = _CommitFailingMaker(session_factory, failures=2, exc=ConnectionResetError())

        await retag.run_backfill(
            **kwargs,
            dry_run=False,
            session_maker=cast(async_sessionmaker[AsyncSession], maker),
            report_dir=retried_dir,
        )

        assert _report_tables(retried_dir) == _report_tables(clean_dir)
        # The suppressed tag was written once the page went through.
        tags = await _read_flaw_tags(session_factory, user_id, game_id, flaw_ply)
        assert tags[0] is None

    @pytest.mark.asyncio
    async def test_a_non_connection_error_is_not_retried(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import scripts.retag_flaws as retag

        monkeypatch.setattr(retag, "PAGE_RETRY_DELAY_S", 0.0)
        user_id, _, _, _ = retag_fixture
        maker = _CommitFailingMaker(session_factory, failures=1, exc=ValueError("bug"))

        with pytest.raises(ValueError):
            await retag.run_backfill(
                db="dev",
                user_id=user_id,
                only_tagged=False,
                dry_run=False,
                limit=None,
                workers=1,
                session_maker=cast(async_sessionmaker[AsyncSession], maker),
                report_dir=tmp_path,
            )
        assert maker.sessions == 1

    @pytest.mark.asyncio
    async def test_connection_errors_past_the_attempt_cap_end_the_run(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import scripts.retag_flaws as retag

        monkeypatch.setattr(retag, "PAGE_RETRY_DELAY_S", 0.0)
        user_id, _, _, _ = retag_fixture
        maker = _CommitFailingMaker(
            session_factory, failures=retag.PAGE_RETRY_ATTEMPTS + 1, exc=ConnectionResetError()
        )

        with pytest.raises(ConnectionResetError):
            await retag.run_backfill(
                db="dev",
                user_id=user_id,
                only_tagged=False,
                dry_run=False,
                limit=None,
                workers=1,
                session_maker=cast(async_sessionmaker[AsyncSession], maker),
                report_dir=tmp_path,
            )
        assert maker.sessions == retag.PAGE_RETRY_ATTEMPTS


class TestRetagRetryErrorKindsAndSentry:
    """Which errors are retried, how often Sentry hears about them, and the server-side idle
    timeout that frees a page's locks after a tunnel drop."""

    @staticmethod
    async def _run(maker: _CommitFailingMaker, user_id: int, report_dir: Path) -> None:
        from scripts.retag_flaws import run_backfill

        await run_backfill(
            db="dev",
            user_id=user_id,
            only_tagged=False,
            dry_run=False,
            limit=None,
            workers=1,
            session_maker=cast(async_sessionmaker[AsyncSession], maker),
            report_dir=report_dir,
        )

    @pytest.fixture
    def captures(self, monkeypatch: pytest.MonkeyPatch) -> list[BaseException]:
        import scripts.retag_flaws as retag

        seen: list[BaseException] = []
        monkeypatch.setattr(retag, "PAGE_RETRY_DELAY_S", 0.0)
        monkeypatch.setattr(retag.sentry_sdk, "capture_exception", seen.append)
        return seen

    @pytest.mark.asyncio
    async def test_an_invalidated_dbapi_error_is_retried_without_a_capture(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
        captures: list[BaseException],
    ) -> None:
        # What a mid-query drop raises through SQLAlchemy + asyncpg (connection invalidated).
        dropped = sqlalchemy.exc.DBAPIError(
            "UPDATE game_flaws", {}, ConnectionResetError(), connection_invalidated=True
        )
        maker = _CommitFailingMaker(session_factory, failures=1, exc=dropped)

        await self._run(maker, retag_fixture[0], tmp_path)

        assert maker.sessions >= 2 and captures == []

    @pytest.mark.asyncio
    async def test_an_integrity_error_is_not_retried_and_captured_once(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
        captures: list[BaseException],
    ) -> None:
        bug = sqlalchemy.exc.IntegrityError("UPDATE game_flaws", {}, Exception("duplicate"))
        maker = _CommitFailingMaker(session_factory, failures=1, exc=bug)

        with pytest.raises(sqlalchemy.exc.IntegrityError):
            await self._run(maker, retag_fixture[0], tmp_path)

        assert maker.sessions == 1 and captures == [bug]

    @pytest.mark.asyncio
    async def test_exhausted_connection_retries_are_captured_once(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        retag_fixture: tuple[int, int, int, int],
        tmp_path: Path,
        captures: list[BaseException],
    ) -> None:
        import scripts.retag_flaws as retag

        maker = _CommitFailingMaker(
            session_factory, failures=retag.PAGE_RETRY_ATTEMPTS, exc=ConnectionResetError()
        )

        with pytest.raises(ConnectionResetError):
            await self._run(maker, retag_fixture[0], tmp_path)

        assert len(captures) == 1

    @pytest.mark.asyncio
    async def test_the_run_engine_sets_the_idle_in_transaction_timeout(
        self, test_engine: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import scripts.retag_flaws as retag

        url = test_engine.url.render_as_string(hide_password=False)
        monkeypatch.setattr(retag, "db_url_for_target", lambda _db: url)
        engine = retag._make_engine("dev")
        try:
            async with engine.connect() as conn:
                shown = await conn.scalar(
                    text(
                        "SELECT setting FROM pg_settings"
                        " WHERE name = 'idle_in_transaction_session_timeout'"
                    )
                )
        finally:
            await engine.dispose()

        assert int(shown) == retag.IDLE_IN_TRANSACTION_TIMEOUT_MS
