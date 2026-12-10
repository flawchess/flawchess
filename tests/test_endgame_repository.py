"""Integration tests for the endgame repository.

All tests use a real PostgreSQL database through the db_session fixture,
which wraps each test in a rolled-back transaction for isolation.

Coverage:
- query_endgame_entry_rows: returns empty list for user with no endgame positions
- query_endgame_entry_rows: returns one row per (game_id, endgame_class) span with >= 6 plies
- query_endgame_entry_rows: ply threshold filters short spans (< 6 plies)
- query_endgame_entry_rows: multi-class per game — game counts in both rook and pawn categories
- query_endgame_entry_rows: material_imbalance from first ply of each span
- query_endgame_entry_rows: time_control filter returns only matching games
- query_endgame_entry_rows: platform filter returns only matching games
- query_endgame_games: returns paginated GameRecord-shaped rows for a given endgame class
- query_endgame_games: returns empty list for unknown endgame class
"""

import datetime
import uuid
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import event as sa_event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models.game import Game
from app.models.game_position import GamePosition

# Import the threshold constants and repository functions.
from app.repositories.endgame_repository import (
    ENDGAME_PLY_THRESHOLD,
    query_endgame_bucket_rows,
    query_endgame_entry_rows,
    query_endgame_games,
    query_clock_stats_rows,
    query_endgame_performance_rows,
)


# ---------------------------------------------------------------------------
# Seed helpers
# ---------------------------------------------------------------------------


def _unique_game_id() -> str:
    """Return a unique platform_game_id for each call."""
    return str(uuid.uuid4())


@pytest_asyncio.fixture(autouse=True)
async def _create_test_users(db_session: AsyncSession) -> None:
    """Ensure test user IDs exist in the users table (FK constraint)."""
    from tests.conftest import ensure_test_user

    for uid in [2, 99999]:
        await ensure_test_user(db_session, uid)


async def _seed_game(
    session: AsyncSession,
    *,
    user_id: int = 99999,
    platform: str = "chess.com",
    result: str = "1-0",
    user_color: str = "white",
    time_control_bucket: str | None = "blitz",
    played_at: datetime.datetime | None = None,
    rated: bool = True,
    is_computer_game: bool = False,
    white_rating: int | None = 1500,
    black_rating: int | None = 1500,
) -> Game:
    """Insert a Game row and flush to obtain an ID."""
    if played_at is None:
        played_at = datetime.datetime.now(tz=datetime.timezone.utc)

    game = Game(
        user_id=user_id,
        platform=platform,
        platform_game_id=_unique_game_id(),
        platform_url=f"https://{platform}/game/123",
        pgn="1. e4 e5 *",
        result=result,
        user_color=user_color,
        time_control_str="600+0",
        time_control_bucket=time_control_bucket,
        time_control_seconds=600,
        rated=rated,
        is_computer_game=is_computer_game,
        white_rating=white_rating,
        black_rating=black_rating,
    )
    game.played_at = played_at
    session.add(game)
    await session.flush()
    return game


async def _seed_game_position(
    session: AsyncSession,
    *,
    game: Game,
    ply: int,
    endgame_class: int | None = 1,  # Default 1 (rook) matching default material_signature KR_KR
    eval_cp: int | None = None,
    eval_mate: int | None = None,
) -> GamePosition:
    """Insert a GamePosition row with endgame-relevant metadata.

    piece_count defaults to 2 (KR_KR — rook endgame, safely below threshold of 6).
    endgame_class defaults to 1 (rook), matching the default material_signature KR_KR.
    Use endgame_class=None for non-endgame positions.
    eval_cp and eval_mate are white-perspective Stockfish eval.
    """
    pos = GamePosition(
        game_id=game.id,
        user_id=game.user_id,
        ply=ply,
        full_hash=hash(f"{game.id}-{ply}"),  # deterministic unique hash
        white_hash=hash(f"w-{game.id}-{ply}"),
        black_hash=hash(f"b-{game.id}-{ply}"),
        move_san=None,
        endgame_class=endgame_class,
        eval_cp=eval_cp,
        eval_mate=eval_mate,
    )
    session.add(pos)
    await session.flush()
    return pos


# The eval stored on an endgame row itself is the eval of the NEXT position (post-move).
# Tests that seed a span put it on every span row so a reader that took the entry row's own
# eval (the pre-Phase-281 bug) gets this value instead of the entry position's.
_NEXT_POSITION_EVAL_CP: int = 7


async def _seed_entry_eval(
    session: AsyncSession,
    *,
    game: Game,
    entry_ply: int,
    eval_cp: int | None = None,
    eval_mate: int | None = None,
) -> GamePosition:
    """Seed the row before an entry: it stores the eval of the entry position (Phase 281).

    A non-endgame row (the position before the span), so it never joins the span itself.
    """
    return await _seed_game_position(
        session,
        game=game,
        ply=entry_ply - 1,
        endgame_class=None,
        eval_cp=eval_cp,
        eval_mate=eval_mate,
    )


# ---------------------------------------------------------------------------
# TestQueryEndgameEntryRows
# ---------------------------------------------------------------------------


class TestQueryEndgameEntryRows:
    """Tests for query_endgame_entry_rows repository function."""

    @pytest.mark.asyncio
    async def test_no_games_returns_empty(self, db_session: AsyncSession) -> None:
        """User with no games returns empty list."""
        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert rows == []

    @pytest.mark.asyncio
    async def test_no_endgame_positions_returns_empty(self, db_session: AsyncSession) -> None:
        """Game with no endgame_class positions returns empty (endgame_class=None filters out)."""
        game = await _seed_game(db_session)
        # Position with no endgame class — not counted
        await _seed_game_position(
            db_session,
            game=game,
            ply=10,
            endgame_class=None,
        )

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert rows == []

    @pytest.mark.asyncio
    async def test_returns_one_row_per_game_class_span(self, db_session: AsyncSession) -> None:
        """A game with >= ENDGAME_PLY_THRESHOLD positions of one class returns exactly one row."""
        game = await _seed_game(db_session)
        # Seed exactly ENDGAME_PLY_THRESHOLD rook endgame positions
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(db_session, game=game, ply=ply, endgame_class=1)

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        # Should return exactly one row for this (game, rook) span
        assert len(rows) == 1
        row = rows[0]
        # Row has 8 columns; access by attribute for clarity.
        assert row.game_id == game.id
        assert row.endgame_class == 1  # rook
        # Terminal span (only one span in game) — next-eval columns are NULL.
        assert row.next_entry_eval_cp is None
        assert row.next_entry_eval_mate is None

    @pytest.mark.asyncio
    async def test_ply_threshold_filters_short_spans(self, db_session: AsyncSession) -> None:
        """A game with fewer than ENDGAME_PLY_THRESHOLD plies in a class is excluded."""
        game = await _seed_game(db_session)
        # Seed only ENDGAME_PLY_THRESHOLD - 2 rook positions (below threshold)
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD - 2):
            await _seed_game_position(db_session, game=game, ply=ply, endgame_class=1)

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        # Short span filtered out by HAVING clause
        assert rows == []

    @pytest.mark.asyncio
    async def test_multi_class_per_game(self, db_session: AsyncSession) -> None:
        """A game with >= threshold plies in two classes returns TWO rows (one per class)."""
        game = await _seed_game(db_session)
        # 7 rook endgame positions (endgame_class=1)
        for ply in range(20, 27):
            await _seed_game_position(db_session, game=game, ply=ply, endgame_class=1)
        # 6 pawn endgame positions (endgame_class=3)
        for ply in range(30, 36):
            await _seed_game_position(db_session, game=game, ply=ply, endgame_class=3)

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        # Should return two rows: one for rook span, one for pawn span
        assert len(rows) == 2
        classes = {r[1] for r in rows}  # endgame_class is index 1
        assert 1 in classes  # rook
        assert 3 in classes  # pawn
        # Both rows belong to the same game
        assert all(r[0] == game.id for r in rows)

    @pytest.mark.asyncio
    async def test_entry_eval_at_first_ply_of_span(self, db_session: AsyncSession) -> None:
        """The eval of the span's first POSITION decides conversion/recovery (AC-7).

        It is stored on the row before the span (post-move convention, Phase 281). The
        entry row's own eval is the eval of the next position: here it sits in another
        bucket (parity vs conversion), so a reader one move late files the span wrongly.
        """
        game = await _seed_game(db_session, user_color="white")
        await _seed_entry_eval(db_session, game=game, entry_ply=20, eval_cp=200)
        # Entry row: eval of position 21 (parity), must NOT be read as the entry eval.
        await _seed_game_position(
            db_session,
            game=game,
            ply=20,
            endgame_class=1,
            eval_cp=_NEXT_POSITION_EVAL_CP,
        )
        for ply in range(21, 26):
            await _seed_game_position(
                db_session,
                game=game,
                ply=ply,
                endgame_class=1,
                eval_cp=50,  # different from entry ply
            )

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 1
        row = rows[0]
        # eval_cp is the white-perspective eval of position 20 (row 19); no sign flip in SQL
        assert row.user_color == "white"
        assert row.eval_cp == 200  # eval of the span's first position
        assert row.eval_mate is None
        # Single-span game → terminal → next-eval NULL.
        assert row.next_entry_eval_cp is None
        assert row.next_entry_eval_mate is None

    @pytest.mark.asyncio
    async def test_time_control_filter(self, db_session: AsyncSession) -> None:
        """time_control filter returns only games with matching time_control_bucket."""
        blitz_game = await _seed_game(db_session, time_control_bucket="blitz")
        rapid_game = await _seed_game(db_session, time_control_bucket="rapid")

        for game in [blitz_game, rapid_game]:
            for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
                await _seed_game_position(db_session, game=game, ply=ply, endgame_class=1)

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=["blitz"],
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 1
        game_ids = [r[0] for r in rows]
        assert blitz_game.id in game_ids
        assert rapid_game.id not in game_ids

    @pytest.mark.asyncio
    async def test_platform_filter(self, db_session: AsyncSession) -> None:
        """platform filter returns only games from the specified platform."""
        chesscom_game = await _seed_game(db_session, platform="chess.com")
        lichess_game = await _seed_game(db_session, platform="lichess")

        for game in [chesscom_game, lichess_game]:
            for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
                await _seed_game_position(db_session, game=game, ply=ply, endgame_class=1)

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=["lichess"],
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 1
        game_ids = [r[0] for r in rows]
        assert lichess_game.id in game_ids
        assert chesscom_game.id not in game_ids


class TestQueryEndgameEntryRowsNextSpanEval:
    """LEAD-based next-span entry eval columns.

    Verifies the 8-column row shape produced by `query_endgame_entry_rows` with
    the LEAD() window function appended over (game_id, span_min_ply ASC).
    """

    @pytest.mark.asyncio
    async def test_next_entry_eval_columns_accessible(self, db_session: AsyncSession) -> None:
        """Returned rows expose next_entry_eval_cp and next_entry_eval_mate by attribute."""
        game = await _seed_game(db_session)
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game,
                ply=ply,
                endgame_class=1,
                eval_cp=50,
            )

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 1
        row = rows[0]
        # Attributes must exist (LEAD columns aliased into the SELECT).
        assert hasattr(row, "next_entry_eval_cp")
        assert hasattr(row, "next_entry_eval_mate")

    @pytest.mark.asyncio
    async def test_lead_orders_spans_by_span_min_ply(self, db_session: AsyncSession) -> None:
        """For a game with 2 spans, first row's next_entry_eval_cp == second row's eval_cp."""
        # Game with two distinct endgame_class spans, each above the threshold,
        # ordered by ply: rook span starts at ply=20, pawn span starts at ply=40.
        # LEAD() over (game_id, span_min_ply ASC) must lift the pawn span's eval
        # onto the rook row (rook is earlier).
        game = await _seed_game(db_session, user_color="white")
        # Rook span: 6 positions, the eval of entry position 20 (row 19) is 150.
        await _seed_entry_eval(db_session, game=game, entry_ply=20, eval_cp=150)
        await _seed_game_position(
            db_session,
            game=game,
            ply=20,
            endgame_class=1,
            eval_cp=_NEXT_POSITION_EVAL_CP,
        )
        for ply in range(21, 26):
            await _seed_game_position(
                db_session,
                game=game,
                ply=ply,
                endgame_class=1,
                eval_cp=200,
            )
        # Pawn span: 6 positions, the eval of entry position 40 (row 39) is -75.
        await _seed_entry_eval(db_session, game=game, entry_ply=40, eval_cp=-75)
        await _seed_game_position(
            db_session,
            game=game,
            ply=40,
            endgame_class=3,
            eval_cp=_NEXT_POSITION_EVAL_CP,
        )
        for ply in range(41, 46):
            await _seed_game_position(
                db_session,
                game=game,
                ply=ply,
                endgame_class=3,
                eval_cp=-100,
            )

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 2

        # Order rows by endgame_class (rook=1, pawn=3) for deterministic assertions.
        by_class = {r.endgame_class: r for r in rows}
        rook_row = by_class[1]
        pawn_row = by_class[3]

        # Rook span is earlier (min_ply=20) → next_entry_eval_cp lifts the pawn
        # span's entry eval (-75).
        assert rook_row.eval_cp == 150
        assert rook_row.next_entry_eval_cp == -75
        assert rook_row.next_entry_eval_mate is None

        # Pawn span is later (min_ply=40) — terminal in this game → NULL next-eval.
        assert pawn_row.eval_cp == -75
        assert pawn_row.next_entry_eval_cp is None
        assert pawn_row.next_entry_eval_mate is None

    @pytest.mark.asyncio
    async def test_terminal_span_next_eval_is_null(self, db_session: AsyncSession) -> None:
        """A game with a single span gets NULL next_entry_eval_cp / next_entry_eval_mate."""
        game = await _seed_game(db_session, user_color="black")
        for ply in range(10, 10 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game,
                ply=ply,
                endgame_class=4,  # queen
                eval_cp=50,
            )

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 1
        row = rows[0]
        assert row.endgame_class == 4
        assert row.next_entry_eval_cp is None
        assert row.next_entry_eval_mate is None

    @pytest.mark.asyncio
    async def test_ply_zero_span_reads_null_entry_eval(self, db_session: AsyncSession) -> None:
        """Phase 281 D-03 (AC-5): a span that starts at ply 0 (custom start position) has no
        row before it, so its entry eval reads NULL (parity), never the entry row's own
        eval. The LEAD of the span before a later span still works."""
        game = await _seed_game(db_session, user_color="white")
        for ply in range(0, ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game,
                ply=ply,
                endgame_class=4,
                eval_cp=_NEXT_POSITION_EVAL_CP,
            )

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 1
        assert rows[0].eval_cp is None and rows[0].eval_mate is None

    @pytest.mark.asyncio
    async def test_legacy_attribute_access_unaffected(self, db_session: AsyncSession) -> None:
        """Existing 6-column attribute access (game_id, endgame_class, result, user_color,
        eval_cp, eval_mate) still works after the row shape grew to 8 columns.

        Guards Conv/Recov callers from row-shape regression.
        """
        game = await _seed_game(db_session, user_color="white", result="1-0")
        await _seed_entry_eval(db_session, game=game, entry_ply=30, eval_cp=120)
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game,
                ply=ply,
                endgame_class=1,
                eval_cp=_NEXT_POSITION_EVAL_CP,
            )

        rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 1
        row = rows[0]
        assert row.game_id == game.id
        assert row.endgame_class == 1
        assert row.result == "1-0"
        assert row.user_color == "white"
        assert row.eval_cp == 120
        assert row.eval_mate is None


# ---------------------------------------------------------------------------
# TestQueryEndgameGames
# ---------------------------------------------------------------------------


class TestQueryEndgameGames:
    """Tests for query_endgame_games repository function."""

    @pytest.mark.asyncio
    async def test_returns_games_for_rook_endgame(self, db_session: AsyncSession) -> None:
        """query_endgame_games returns Game objects for games with >= threshold rook plies."""
        game = await _seed_game(db_session)
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(db_session, game=game, ply=ply, endgame_class=1)

        games, matched_count = await query_endgame_games(
            db_session,
            user_id=99999,
            endgame_class="rook",
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            offset=0,
            limit=20,
        )
        assert matched_count == 1
        assert len(games) == 1
        # Verify it returns game objects with expected attributes
        returned_game = games[0]
        assert returned_game.id == game.id

    @pytest.mark.asyncio
    async def test_unknown_endgame_class_returns_empty(self, db_session: AsyncSession) -> None:
        """Unknown endgame class (not rook/minor_piece/pawn/queen/mixed/pawnless) returns empty."""
        game = await _seed_game(db_session)
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(db_session, game=game, ply=ply, endgame_class=1)

        games, matched_count = await query_endgame_games(
            db_session,
            user_id=99999,
            endgame_class="nonexistent_class",  # ty: ignore[invalid-argument-type]  # intentionally testing invalid class
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            offset=0,
            limit=20,
        )
        assert matched_count == 0
        assert games == []


# ---------------------------------------------------------------------------
# TestQueryEndgameBucketRows
# ---------------------------------------------------------------------------


class TestQueryEndgameBucketRows:
    """Tests for query_endgame_bucket_rows — one row per endgame game meeting ENDGAME_PLY_THRESHOLD.

    This query applies the same 6-ply HAVING as
    `_any_endgame_ply_subquery`, so bucket_rows and endgame_rows (from
    `query_endgame_performance_rows`) count the same population — the
    material-bucket invariant sum(material_rows.games) == endgame_wdl.total
    holds by symmetric construction.
    """

    @pytest.mark.asyncio
    async def test_empty_user_returns_empty(self, db_session: AsyncSession) -> None:
        rows = await query_endgame_bucket_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert rows == []

    @pytest.mark.asyncio
    async def test_short_endgame_is_excluded(self, db_session: AsyncSession) -> None:
        """Game with fewer than ENDGAME_PLY_THRESHOLD endgame plies is EXCLUDED.

        The bucket query mirrors the binary "has endgame" split:
        both apply the uniform 6-ply threshold, so a game that only briefly touched an
        endgame class (tactical transition) is classified as "no endgame" for the
        entire tab.
        """
        game = await _seed_game(db_session, result="1-0", user_color="white")
        # Only 2 endgame plies — well under the 6-ply threshold
        for ply in range(30, 32):
            await _seed_game_position(
                db_session,
                game=game,
                ply=ply,
                endgame_class=1,
            )

        rows = await query_endgame_bucket_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )

        # Short-endgame games no longer appear in bucket_rows — they are routed to the
        # "no endgame" side of the split by both this query and
        # query_endgame_performance_rows.
        assert rows == []

    @pytest.mark.asyncio
    async def test_long_endgame_returns_entry_eval_cp(self, db_session: AsyncSession) -> None:
        """Game with endgame >= ENDGAME_PLY_THRESHOLD plies returns eval_cp from entry ply."""
        game = await _seed_game(db_session, result="1-0", user_color="white")
        entry_ply = 30
        # The eval of the entry position, on the row before it: conversion from white POV.
        await _seed_entry_eval(db_session, game=game, entry_ply=entry_ply, eval_cp=150)
        for offset in range(ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game,
                ply=entry_ply + offset,
                endgame_class=1,
                eval_cp=_NEXT_POSITION_EVAL_CP,
            )

        rows = await query_endgame_bucket_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )

        assert len(rows) == 1
        # Query now returns 9 columns (added time_control_bucket + LEAD next-eval).
        # Use attribute access to stay forward-compatible with future column additions.
        assert rows[0].eval_cp == 150  # entry-ply eval (white-perspective, no sign flip)
        assert rows[0].eval_mate is None

    @pytest.mark.asyncio
    async def test_eval_projects_white_perspective_no_sign_flip(
        self, db_session: AsyncSession
    ) -> None:
        """eval_cp and eval_mate are projected raw (white-perspective); service layer applies color flip."""
        game = await _seed_game(db_session, result="0-1", user_color="black")
        entry_ply = 30
        # white is behind → black (user) is ahead by 150 from white POV
        await _seed_entry_eval(db_session, game=game, entry_ply=entry_ply, eval_cp=-150)
        for offset in range(ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game,
                ply=entry_ply + offset,
                endgame_class=1,
                eval_cp=_NEXT_POSITION_EVAL_CP,
            )

        rows = await query_endgame_bucket_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )

        assert len(rows) == 1
        # Query now returns 9 columns (added time_control_bucket + LEAD next-eval).
        # Use attribute access to stay forward-compatible with future column additions.
        assert rows[0].user_color == "black"
        # eval_cp is raw white-perspective (-150): service _classify_endgame_bucket
        # applies sign=-1 for black → user_cp=150 → conversion
        assert rows[0].eval_cp == -150
        assert rows[0].eval_mate is None

    @pytest.mark.asyncio
    async def test_invariant_matches_performance_rows_count(self, db_session: AsyncSession) -> None:
        """Core invariant: bucket_rows count == endgame_rows count.

        Mix of games: one long-endgame game (qualifies), one short-endgame game (now
        EXCLUDED from both bucket_rows and endgame_rows — routed to non_endgame_rows),
        and one non-endgame game. Because the 6-ply rule is now uniform, bucket_rows
        and endgame_rows include exactly the same game_ids.
        """
        # Game A: endgame spans 7 plies (above threshold)
        game_a = await _seed_game(db_session, result="1-0", user_color="white")
        for ply in range(30, 37):
            await _seed_game_position(
                db_session,
                game=game_a,
                ply=ply,
                endgame_class=1,
            )

        # Game B: endgame only 2 plies — under the uniform 6-ply threshold.
        # Now classified as "no endgame" on both sides of the split.
        game_b = await _seed_game(db_session, result="1/2-1/2", user_color="black")
        for ply in range(30, 32):
            await _seed_game_position(
                db_session,
                game=game_b,
                ply=ply,
                endgame_class=1,
            )

        # Game C: never enters endgame (endgame_class=None)
        game_c = await _seed_game(db_session, result="0-1", user_color="white")
        await _seed_game_position(
            db_session,
            game=game_c,
            ply=10,
            endgame_class=None,
        )

        bucket_rows = await query_endgame_bucket_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        endgame_rows, non_endgame_rows = await query_endgame_performance_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )

        # Only game_a qualifies; game_b (short) and game_c (no endgame) are both "no endgame".
        assert len(bucket_rows) == len(endgame_rows) == 1
        assert len(non_endgame_rows) == 2
        bucket_game_ids = {r[0] for r in bucket_rows}
        assert bucket_game_ids == {game_a.id}

        # entry_rows (per-class 6-ply HAVING) and bucket_rows now agree — both drop game_b.
        entry_rows = await query_endgame_entry_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        entry_game_ids = {r[0] for r in entry_rows}
        assert entry_game_ids == bucket_game_ids == {game_a.id}

    @pytest.mark.asyncio
    async def test_time_control_filter(self, db_session: AsyncSession) -> None:
        game_blitz = await _seed_game(db_session, time_control_bucket="blitz")
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game_blitz,
                ply=ply,
                endgame_class=1,
            )
        game_bullet = await _seed_game(db_session, time_control_bucket="bullet")
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game_bullet,
                ply=ply,
                endgame_class=1,
            )

        rows = await query_endgame_bucket_rows(
            db_session,
            user_id=99999,
            time_control=["blitz"],
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert len(rows) == 1
        assert rows[0][0] == game_blitz.id

    @pytest.mark.asyncio
    async def test_binary_endgame_split_uses_6ply_threshold(self, db_session: AsyncSession) -> None:
        """Binary split + bucket + per-class all respect ENDGAME_PLY_THRESHOLD.

        Game A spends exactly ENDGAME_PLY_THRESHOLD plies in KR_KR → qualifies.
        Game B spends ENDGAME_PLY_THRESHOLD - 1 plies in KR_KR → does NOT qualify on
        any endgame-tab analysis (count_endgame_games, performance_rows, bucket_rows).
        """
        game_a = await _seed_game(db_session, result="1-0", user_color="white")
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
            await _seed_game_position(
                db_session,
                game=game_a,
                ply=ply,
                endgame_class=1,
            )

        game_b = await _seed_game(db_session, result="1/2-1/2", user_color="white")
        for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD - 1):
            await _seed_game_position(
                db_session,
                game=game_b,
                ply=ply,
                endgame_class=1,
            )

        bucket_rows = await query_endgame_bucket_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        endgame_rows, non_endgame_rows = await query_endgame_performance_rows(
            db_session,
            user_id=99999,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )

        # Game A in bucket + endgame, Game B only in non_endgame.
        assert {r.game_id for r in bucket_rows} == {game_a.id}
        assert len(endgame_rows) == 1
        assert len(non_endgame_rows) == 1


# ---------------------------------------------------------------------------
# Ranked-sample game_ids restriction (quick 261120-li5)
# ---------------------------------------------------------------------------

_OUTER_ANY = "games.id = ANY"


class TestRankedGameIdsRestriction:
    """game_ids restricts every endgame row query to the ranked sample, with the
    restriction applied inside the game_positions aggregation only.

    The outer `games.id = ANY(:ids)` copy used to be applied too. It is redundant for
    the join/IN queries and made the planner re-run the grouped aggregate once per
    ranked game (prod: 14.5 s vs 30 ms for one user). The shape test pins its absence.
    """

    async def _seed_sample(self, db_session: AsyncSession) -> tuple[Game, Game, Game, Game]:
        # A: endgame, ranked. B: endgame, not ranked. C: no endgame, ranked. D: neither.
        game_a = await _seed_game(db_session)
        game_b = await _seed_game(db_session)
        for game in (game_a, game_b):
            for ply in range(30, 30 + ENDGAME_PLY_THRESHOLD):
                await _seed_game_position(db_session, game=game, ply=ply, endgame_class=1)
        game_c = await _seed_game(db_session)
        game_d = await _seed_game(db_session)
        for game in (game_c, game_d):
            await _seed_game_position(db_session, game=game, ply=10, endgame_class=None)
        return game_a, game_b, game_c, game_d

    async def _run_all(self, db_session: AsyncSession, game_ids: list[int]) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "user_id": 99999,
            "time_control": None,
            "platform": None,
            "rated": None,
            "include_bot_games": True,
            "from_date": None,
            "to_date": None,
            "game_ids": game_ids,
        }
        endgame_rows, non_endgame_rows = await query_endgame_performance_rows(db_session, **kwargs)
        return {
            "entry": await query_endgame_entry_rows(db_session, **kwargs),
            "bucket": await query_endgame_bucket_rows(db_session, **kwargs),
            "clock": await query_clock_stats_rows(db_session, **kwargs),
            "endgame": endgame_rows,
            "non_endgame": non_endgame_rows,
        }

    @pytest.mark.asyncio
    async def test_rows_restricted_to_ranked_ids(self, db_session: AsyncSession) -> None:
        game_a, _game_b, game_c, _game_d = await self._seed_sample(db_session)

        rows = await self._run_all(db_session, [game_a.id, game_c.id])

        assert {r.game_id for r in rows["entry"]} == {game_a.id}
        assert {r.game_id for r in rows["bucket"]} == {game_a.id}
        assert {r.game_id for r in rows["clock"]} == {game_a.id}
        # Performance rows carry no game_id; the counts prove B and D are excluded.
        assert len(rows["endgame"]) == 1
        assert len(rows["non_endgame"]) == 1

    @pytest.mark.asyncio
    async def test_outer_any_only_on_non_endgame_half(
        self, db_session: AsyncSession, test_engine: AsyncEngine
    ) -> None:
        game_a, _game_b, game_c, _game_d = await self._seed_sample(db_session)
        statements: list[str] = []

        def _on_exec(
            conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: Any
        ) -> None:  # noqa: ANN401
            if "game_positions" in statement:
                statements.append(" ".join(statement.split()))

        sa_event.listen(test_engine.sync_engine, "before_cursor_execute", _on_exec)
        try:
            await self._run_all(db_session, [game_a.id, game_c.id])
        finally:
            sa_event.remove(test_engine.sync_engine, "before_cursor_execute", _on_exec)

        assert len(statements) == 5
        for stmt in statements:
            # Every statement keeps the inner (selective) restriction.
            assert "game_positions.game_id = ANY" in stmt
            if "games.id NOT IN" in stmt:
                # NOT IN: the outer predicate is the only ranked-id restriction.
                assert stmt.count(_OUTER_ANY) == 1
            else:
                assert _OUTER_ANY not in stmt, stmt[:200]
