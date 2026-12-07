"""Tests for apply_game_filters' platform dispositions and bot-games predicate.

Phase 278 (SEED-261207-b7g): bot games (is_computer_game, FlawChess games
included) are governed by include_bot_games, and the Rated filter applies to
human games only. Pasted games ("pgn") stay excluded from the default population.

Data isolation: uses the rollback-scoped ``db_session`` fixture — no committed
rows leak between tests.
"""

from __future__ import annotations

import typing

import pytest
from sqlalchemy import literal, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game import Game
from app.repositories.query_utils import (
    ANALYTICS_INCLUDED_PLATFORMS,
    BOT_ONLY_PLATFORMS,
    DEFAULT_EXCLUDED_PLATFORMS,
    DEFAULT_POPULATION_PLATFORMS,
    apply_game_filters,
    mover_color_expr,
    mover_is_white_at_ply,
)
from app.schemas.normalization import Platform
from tests.conftest import ensure_test_user

_TEST_USER_ID = 92401  # unique ID for this test module


async def _seed_game(
    db_session: AsyncSession,
    *,
    platform_game_id: str,
    platform: str,
    is_computer_game: bool,
    rated: bool = False,
) -> int:
    game = Game(
        user_id=_TEST_USER_ID,
        platform=platform,
        platform_game_id=platform_game_id,
        pgn="1. e4 e5 1-0",
        result="1-0",
        user_color="white",
        rated=rated,
        is_computer_game=is_computer_game,
    )
    db_session.add(game)
    await db_session.flush()
    return game.id


class TestPlatformDispositionConstants:
    def test_pgn_is_default_excluded(self) -> None:
        assert DEFAULT_EXCLUDED_PLATFORMS == ("pgn",)

    def test_flawchess_is_bot_only_not_excluded(self) -> None:
        """Phase 278 D-09: FlawChess games are bot games, not a platform exclusion."""
        assert BOT_ONLY_PLATFORMS == ("flawchess",)
        assert "flawchess" not in DEFAULT_EXCLUDED_PLATFORMS

    def test_rated_human_platforms_unchanged(self) -> None:
        """Current strength, Train pools and the blunder check read this list."""
        assert ANALYTICS_INCLUDED_PLATFORMS == ("chess.com", "lichess")


def test_every_platform_has_an_analytics_disposition() -> None:
    """Every Platform Literal member must have exactly one analytics disposition.

    Goes red when a new platform value is added to the Platform Literal without
    also assigning it to exactly one of DEFAULT_EXCLUDED_PLATFORMS,
    BOT_ONLY_PLATFORMS or ANALYTICS_INCLUDED_PLATFORMS — the eligibility
    invariant. Prevents a future platform value from silently inheriting
    analytics eligibility by omission.
    """
    platform_members = set(typing.get_args(Platform))
    groups = [
        set(DEFAULT_EXCLUDED_PLATFORMS),
        set(BOT_ONLY_PLATFORMS),
        set(ANALYTICS_INCLUDED_PLATFORMS),
    ]
    assert sum(len(g) for g in groups) == len(set().union(*groups)), (
        "the three platform disposition tuples must be disjoint"
    )
    assert set().union(*groups) == platform_members, (
        "every Platform member must be in exactly one of DEFAULT_EXCLUDED_PLATFORMS, "
        "BOT_ONLY_PLATFORMS or ANALYTICS_INCLUDED_PLATFORMS"
    )
    assert set(DEFAULT_POPULATION_PLATFORMS) == platform_members - set(DEFAULT_EXCLUDED_PLATFORMS)


async def _ids(
    db_session: AsyncSession,
    *,
    rated: bool | None,
    include_bot_games: bool,
    platform: typing.Sequence[str] | None = None,
    pasted_games_bypass_rated: bool = False,
) -> set[int]:
    stmt = select(Game.id).where(Game.user_id == _TEST_USER_ID)
    stmt = apply_game_filters(
        stmt,
        time_control=None,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=None,
        to_date=None,
        pasted_games_bypass_rated=pasted_games_bypass_rated,
    )
    result = await db_session.execute(stmt)
    return {row[0] for row in result.fetchall()}


class TestBotGamesPredicate:
    """AC-3 / AC-4: the bot-games toggle and the Rated-for-humans-only rule."""

    pytestmark = pytest.mark.asyncio

    async def _seed_population(self, db_session: AsyncSession) -> dict[str, int]:
        await ensure_test_user(db_session, _TEST_USER_ID)
        return {
            "human_rated": await _seed_game(
                db_session,
                platform_game_id="p-hr",
                platform="lichess",
                is_computer_game=False,
                rated=True,
            ),
            "human_casual": await _seed_game(
                db_session,
                platform_game_id="p-hc",
                platform="chess.com",
                is_computer_game=False,
                rated=False,
            ),
            "bot_casual": await _seed_game(
                db_session,
                platform_game_id="p-bc",
                platform="lichess",
                is_computer_game=True,
                rated=False,
            ),
            # A lichess BOT account game: rated, but a bot game (D-04).
            "bot_rated": await _seed_game(
                db_session,
                platform_game_id="p-br",
                platform="lichess",
                is_computer_game=True,
                rated=True,
            ),
            "flawchess": await _seed_game(
                db_session,
                platform_game_id="p-fc",
                platform="flawchess",
                is_computer_game=True,
                rated=False,
            ),
            "pasted": await _seed_game(
                db_session,
                platform_game_id="p-pgn",
                platform="pgn",
                is_computer_game=False,
                rated=False,
            ),
        }

    @pytest.mark.parametrize(
        ("rated", "expected"),
        [
            (True, {"human_rated"}),
            (False, {"human_casual"}),
            (None, {"human_rated", "human_casual"}),
        ],
    )
    async def test_without_bot_games_only_humans_with_rated_filter(
        self, db_session: AsyncSession, rated: bool | None, expected: set[str]
    ) -> None:
        g = await self._seed_population(db_session)
        ids = await _ids(db_session, rated=rated, include_bot_games=False)
        assert ids == {g[k] for k in expected}

    @pytest.mark.parametrize(
        ("rated", "humans"),
        [
            (True, {"human_rated"}),
            (False, {"human_casual"}),
            (None, {"human_rated", "human_casual"}),
        ],
    )
    async def test_with_bot_games_every_bot_game_passes_every_rated_value(
        self, db_session: AsyncSession, rated: bool | None, humans: set[str]
    ) -> None:
        g = await self._seed_population(db_session)
        ids = await _ids(db_session, rated=rated, include_bot_games=True)
        bots = {"bot_casual", "bot_rated", "flawchess"}
        assert ids == {g[k] for k in humans | bots}

    async def test_pasted_games_stay_out_of_the_default_population(
        self, db_session: AsyncSession
    ) -> None:
        g = await self._seed_population(db_session)
        ids = await _ids(db_session, rated=None, include_bot_games=True)
        assert g["pasted"] not in ids

    async def test_default_population_list_equals_default(self, db_session: AsyncSession) -> None:
        """platform=None and the explicit DEFAULT_POPULATION_PLATFORMS list agree."""
        await self._seed_population(db_session)
        for include_bot_games in (True, False):
            for rated in (True, False, None):
                assert await _ids(
                    db_session, rated=rated, include_bot_games=include_bot_games
                ) == await _ids(
                    db_session,
                    rated=rated,
                    include_bot_games=include_bot_games,
                    platform=list(DEFAULT_POPULATION_PLATFORMS),
                )

    async def test_pasted_bypass_keeps_pasted_games_under_rated(
        self, db_session: AsyncSession
    ) -> None:
        """AC-6: with the Pasted chip on, a pasted game passes Rated = Rated in the lists."""
        g = await self._seed_population(db_session)
        platform = [*DEFAULT_POPULATION_PLATFORMS, "pgn"]
        with_bypass = await _ids(
            db_session,
            rated=True,
            include_bot_games=False,
            platform=platform,
            pasted_games_bypass_rated=True,
        )
        without_bypass = await _ids(
            db_session, rated=True, include_bot_games=False, platform=platform
        )
        assert g["pasted"] in with_bypass
        assert g["pasted"] not in without_bypass
        # The bypass is for pasted games only: bot games still follow the toggle.
        assert g["flawchess"] not in with_bypass
        assert g["bot_casual"] not in with_bypass

    async def test_explicit_single_platform_hides_flawchess(self, db_session: AsyncSession) -> None:
        """D-05: a single platform chip shows that platform's bot games, not FlawChess ones."""
        g = await self._seed_population(db_session)
        ids = await _ids(db_session, rated=None, include_bot_games=True, platform=["lichess"])
        assert ids == {g["human_rated"], g["bot_casual"], g["bot_rated"]}


class TestMoverColorExpr:
    """mover_color_expr — the SQL twin of mover_is_white_at_ply/mover_color_for_ply.

    Evaluated against a real DB query for
    both ply parities, compared through the Python helper (not a hardcoded
    string) so the two sources cannot drift independently.
    """

    pytestmark = pytest.mark.asyncio

    async def _eval_mover_color(self, db_session: AsyncSession, ply: int) -> str:
        expr = mover_color_expr(literal(ply))
        result = await db_session.execute(select(expr))
        return str(result.scalar_one())

    async def test_even_ply_agrees_with_python_helper(self, db_session: AsyncSession) -> None:
        ply = 10
        expected = "white" if mover_is_white_at_ply(ply) else "black"
        assert await self._eval_mover_color(db_session, ply) == expected == "white"

    async def test_odd_ply_agrees_with_python_helper(self, db_session: AsyncSession) -> None:
        ply = 11
        expected = "white" if mover_is_white_at_ply(ply) else "black"
        assert await self._eval_mover_color(db_session, ply) == expected == "black"


class TestGameIdsKeyword:
    """apply_game_filters(game_ids=...) restricts to the ranked-sample ids."""

    @staticmethod
    def _filtered(game_ids: list[int] | None) -> typing.Any:
        return apply_game_filters(
            select(Game.id),
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            game_ids=game_ids,
        )

    @staticmethod
    def _sql(stmt: typing.Any) -> str:
        return str(stmt.compile(dialect=postgresql.dialect()))

    def test_game_ids_none_leaves_sql_unchanged(self) -> None:
        unfiltered = apply_game_filters(
            select(Game.id),
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
        )
        assert self._sql(unfiltered) == self._sql(self._filtered(None))

    def test_game_ids_adds_any_predicate(self) -> None:
        plain = self._sql(self._filtered(None))
        restricted = self._filtered([11, 22, 33])
        sql = self._sql(restricted)
        # One bound int[] parameter compared with = ANY(...), never an expanded IN list.
        assert sql.count("= ANY") == 1
        assert plain.count("= ANY") == 0
        assert sql.count("%(ranked_game_ids") == 1
        params = restricted.compile(dialect=postgresql.dialect()).params
        assert [11, 22, 33] in [v for v in params.values() if isinstance(v, list)]
