"""Games from a custom start position are in no statistic (Phase 293, AC-5, AC-6, AC-7, AC-14).

A missing WHERE clause is invisible to every test whose games start from the standard position,
so each query here runs three times on the same user:

1. with one standard game,
2. with a custom-start game added (same rows, opposite result): the answer must not change,
3. the same with `include_custom_start` defaulting to True: the answer must change.

The third run is what keeps the test honest. It fails for a query whose fixture would not have
noticed the custom game, and it is the proof that reverting the default breaks the second run.

The custom game is a human game or a bot game. The bot case runs with "include bot games" on,
which is how a "Play from here" game would otherwise get into the statistics.
"""

from __future__ import annotations

import ast
import datetime
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

import app.repositories.openings_repository as openings
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.repositories import (
    blunder_check_repository,
    current_strength_repository,
    endgame_ranked_repository,
    game_repository,
    query_utils,
)
from app.repositories import endgame_repository as endgames
from app.repositories import library_repository as library
from app.repositories import stats_repository as stats
from app.services.train_pool import blob_pending_stmt, pool_entry_stmt
from tests.conftest import ensure_test_user

pytestmark = pytest.mark.asyncio

_USER_ID = 293_501
_HASH = 293_000_000
_PLIES = 60
_MIDDLEGAME_PLY = 20
_ENDGAME_PLY = 40
_BLUNDER_PLY = 24
_ENTRY_PLY = 6  # inside the opening-insights window
_CUSTOM_FEN = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQ1RK1 b kq - 3 3"
_PERSONA = "test-persona-293"

Kind = Literal["human", "bot"]
_KINDS: tuple[Kind, ...] = ("human", "bot")
Query = Callable[[AsyncSession, dict[str, Any]], Awaitable[Any]]

# ─── The statistics ───────────────────────────────────────────────────────────

_RANGE: dict[str, Any] = {"from_date": None, "to_date": None}
_TCP: dict[str, Any] = {"time_control": None, "platform": None, "rated": None}


def _by_range(function: Any, **extra: Any) -> Query:
    """A query that takes the whole filter set."""

    async def query(session: AsyncSession, bots: dict[str, Any]) -> Any:
        return await function(session, _USER_ID, **extra, **_TCP, **_RANGE, **bots)

    return query


def _by_dates(function: Any, **extra: Any) -> Query:
    async def query(session: AsyncSession, bots: dict[str, Any]) -> Any:
        return await function(session, _USER_ID, **extra, **_RANGE, **bots)

    return query


def _by_analyzed(function: Any) -> Query:
    async def query(session: AsyncSession, bots: dict[str, Any]) -> Any:
        return await function(
            session,
            _USER_ID,
            library._analyzed_game_ids_subquery(_USER_ID),
            **_TCP,
            **_RANGE,
            **bots,
            **_NO_GAP,
        )

    return query


def _statement(build: Any) -> Query:
    async def query(session: AsyncSession, bots: dict[str, Any]) -> Any:
        return (await session.execute(build(bots))).all()

    return query


_NO_GAP: dict[str, Any] = {
    "flaw_severity": None,
    "opponent_gap_min": None,
    "opponent_gap_max": None,
    "color": None,
}
_GAP: dict[str, Any] = {"opponent_gap_min": None, "opponent_gap_max": None}

_STATISTICS: dict[str, Query] = {
    # Endgames
    "count_filtered_games": _by_range(endgames.count_filtered_games),
    "count_endgame_games": _by_range(endgames.count_endgame_games),
    "endgame_entry_rows": _by_range(endgames.query_endgame_entry_rows),
    "endgame_bucket_rows": _by_range(endgames.query_endgame_bucket_rows),
    "endgame_games": _by_range(
        endgames.query_endgame_games, endgame_class="rook", offset=0, limit=10
    ),
    "endgame_performance_rows": _by_range(endgames.query_endgame_performance_rows),
    "clock_stats_rows": _by_range(endgames.query_clock_stats_rows),
    # Overview and openings statistics
    "results_by_time_control": _by_dates(stats.query_results_by_time_control),
    "results_by_color": _by_dates(stats.query_results_by_color),
    "nth_recent_played_at": _by_range(stats.query_nth_recent_played_at, color="white", n=1, **_GAP),
    "top_openings": _by_range(
        stats.query_top_openings_sql_wdl, color="white", min_games=1, limit=10, min_ply=1
    ),
    "position_wdl": _by_range(stats.query_position_wdl_batch, hashes=[_HASH + _ENTRY_PLY]),
    "opening_phase_entry": _by_range(
        stats.query_opening_phase_entry_metrics_batch, hashes=[_HASH + _ENTRY_PLY]
    ),
    # Openings explorer
    "position_base": _statement(
        lambda bots: openings._build_base_query(
            select_entity=Game.id,
            user_id=_USER_ID,
            hash_column=GamePosition.full_hash,
            target_hash=_HASH + _ENTRY_PLY,
            color=None,
            **_TCP,
            **_RANGE,
            **bots,
        )
    ),
    "position_time_series": _statement(
        lambda bots: openings._build_time_series_stmt(
            _USER_ID, GamePosition.full_hash, _HASH + _ENTRY_PLY, None, **_TCP, **bots
        )
    ),
    "next_moves": _by_range(openings.query_next_moves, target_hash=_HASH + _ENTRY_PLY, color=None),
    "resulting_position_wdl": _by_range(
        openings.query_resulting_position_wdl, hash_list=[_HASH + _ENTRY_PLY], color=None
    ),
    "opening_transitions": _by_range(openings.query_opening_transitions, color="white"),
    # Library statistics
    "flaw_trend_rows": _by_range(library.fetch_flaw_trend_rows, **_NO_GAP),
    "facepalm_counts": _by_range(library.fetch_facepalm_counts, **_NO_GAP),
    "filtered_and_analyzed": _by_range(library.count_filtered_and_analyzed),
    "analyzed_by_tc": _by_range(library.count_analyzed_by_tc),
    "recent_window_rows": _by_range(library.fetch_recent_window_rows, window_start=None),
    "flaw_comparison": _by_analyzed(library.fetch_flaw_comparison),
    "facepalm_comparison": _by_analyzed(library.fetch_facepalm_comparison),
    "tactic_comparison": _by_analyzed(library.fetch_tactic_comparison),
}


async def _rating_history(session: AsyncSession, bots: dict[str, Any]) -> Any:
    """One platform per call: the bot game is a FlawChess game."""
    return [
        await stats.query_rating_history(session, _USER_ID, platform, **_RANGE, **bots)
        for platform in ("chess.com", "flawchess")
    ]


_STATISTICS["rating_history"] = _rating_history


async def _strength(session: AsyncSession, _bots: dict[str, Any]) -> Any:
    since = (_now() - datetime.timedelta(days=90)).date()
    return await current_strength_repository.fetch_recent_rungs(
        session, user_id=_USER_ID, since=since, sample_size=20
    )


async def _recent_rated(session: AsyncSession, _bots: dict[str, Any]) -> Any:
    return await blunder_check_repository.recent_rated_games(session, user_id=_USER_ID, limit=10)


async def _endgame_bot_games(session: AsyncSession, _bots: dict[str, Any]) -> Any:
    return await endgame_ranked_repository.fetch_bot_games(session, user_id=_USER_ID, tc="rapid")


# These fix the bot setting themselves, so they only read one kind of game.
_HUMAN_ONLY: dict[str, Query] = {"current_strength": _strength, "recent_rated": _recent_rated}
_BOT_ONLY: dict[str, Query] = {"endgame_bot_games": _endgame_bot_games}


# ─── Two games with the same rows ─────────────────────────────────────────────


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


async def _add_game(
    session: AsyncSession, *, name: str, days_ago: int, result: str, **columns: Any
) -> int:
    """A finished, analysed rapid game with an opening, a middlegame, a rook endgame, and one
    blunder by the user (White) that could be a Train puzzle."""
    played_at = _now() - datetime.timedelta(days=days_ago)
    values: dict[str, Any] = {
        "user_id": _USER_ID,
        "platform": "chess.com",
        "platform_game_id": name,
        "pgn": "1. e4 e5 *",
        "result": result,
        "user_color": "white",
        "rated": True,
        "is_computer_game": False,
        "time_control_str": "600",
        "time_control_bucket": "rapid",
        "time_control_seconds": 600,
        "base_time_seconds": 600,
        "increment_seconds": 0,
        "white_rating": 1500,
        "black_rating": 1510,
        "ply_count": _PLIES,
        "white_blunders": 1,
        "white_mistakes": 0,
        "white_inaccuracies": 0,
        "played_at": played_at,
        "evals_completed_at": played_at,
        "full_evals_completed_at": played_at,
        "full_pv_completed_at": played_at,
        "blobs_completed_at": played_at,
    }
    game = Game(**{**values, **columns})
    session.add(game)
    await session.flush()
    for ply in range(_PLIES + 1):
        phase = 0 if ply < _MIDDLEGAME_PLY else 1 if ply < _ENDGAME_PLY else 2
        session.add(
            GamePosition(
                game_id=game.id,
                user_id=_USER_ID,
                ply=ply,
                full_hash=_HASH + ply,
                white_hash=_HASH + ply,
                black_hash=_HASH + ply,
                move_san="e4" if ply < _PLIES else None,
                clock_seconds=600 - ply,
                phase=phase,
                endgame_class=1 if phase == 2 else None,
                eval_cp=(20 if ply < _BLUNDER_PLY else -400) if ply < _PLIES else None,
            )
        )
    session.add(
        GameFlaw(
            game_id=game.id,
            user_id=_USER_ID,
            ply=_BLUNDER_PLY,
            severity=2,
            phase=1,
            is_miss=False,
            is_lucky=False,
            is_reversed=False,
            is_squandered=False,
            fen="8/8/8/8/8/8/8/8",
            allowed_tactic_motif=1,
            allowed_tactic_confidence=100,
            allowed_tactic_depth=0,
        )
    )
    await session.flush()
    return game.id


async def _add_standard_game(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> int:
    await ensure_test_user(session, _USER_ID)
    # One game per move is enough for a transition here.
    monkeypatch.setattr(openings, "OPENING_INSIGHTS_MIN_GAMES_PER_CANDIDATE", 1)
    return await _add_game(session, name="293-standard", days_ago=3, result="1-0")


async def _add_custom_game(session: AsyncSession, kind: Kind, **columns: Any) -> int:
    values: dict[str, Any] = {"result": "0-1", "initial_fen": _CUSTOM_FEN}
    if kind == "bot":
        values |= {"platform": "flawchess", "is_computer_game": True, "rated": False}
    return await _add_game(session, name=f"293-custom-{kind}", days_ago=1, **{**values, **columns})


async def _named_opening(session: AsyncSession) -> None:
    """Let the games pass through a named opening, which `top_openings` joins on."""
    row = (
        await session.execute(
            sa.text(
                "SELECT full_hash, ply_count FROM openings_dedup"
                " WHERE ply_count BETWEEN 2 AND 5 ORDER BY full_hash LIMIT 1"
            )
        )
    ).one()
    await session.execute(
        sa.update(GamePosition)
        .where(GamePosition.user_id == _USER_ID, GamePosition.ply == row.ply_count)
        .values(full_hash=row.full_hash)
    )


def _plain(value: Any) -> Any:
    """Comparable values: rows as tuples, games as their id."""
    if isinstance(value, Game):
        return value.id
    if isinstance(value, stats.PositionWDL):
        return [getattr(value, slot) for slot in value.__slots__]
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, sa.Row | list | tuple):
        return [_plain(item) for item in value]
    return value


def _cases() -> list[Any]:
    cases = [(name, query, kind) for name, query in _STATISTICS.items() for kind in _KINDS]
    cases += [(name, query, "human") for name, query in _HUMAN_ONLY.items()]
    cases += [(name, query, "bot") for name, query in _BOT_ONLY.items()]
    return [pytest.param(query, kind, id=f"{name}-{kind}") for name, query, kind in cases]


@pytest.mark.parametrize(("query", "kind"), _cases())
async def test_a_custom_start_game_changes_no_statistic(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, query: Query, kind: Kind
) -> None:
    bots = {"include_bot_games": kind == "bot"}
    await _add_standard_game(db_session, monkeypatch)
    await _named_opening(db_session)
    alone = _plain(await query(db_session, bots))

    await _add_custom_game(db_session, kind)
    await _named_opening(db_session)
    assert _plain(await query(db_session, bots)) == alone

    defaults = {
        **(query_utils.apply_game_filters.__kwdefaults__ or {}),
        "include_custom_start": True,
    }
    monkeypatch.setattr(query_utils.apply_game_filters, "__kwdefaults__", defaults)
    assert _plain(await query(db_session, bots)) != alone, "the fixture must notice the game"


def _filtered_functions() -> set[str]:
    """Every repository function that builds a query on the shared filter, by name."""
    builders = {"apply_game_filters", "_filtered_games_base", "_flaw_comparison_anchor"}
    found: set[str] = set()
    for path in Path(query_utils.__file__).parent.glob("*_repository.py"):
        for node in ast.parse(path.read_text()).body:
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            called = {
                call.func.id
                for call in ast.walk(node)
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
            }
            if called & builders:
                found.add(node.name)
    return found - builders


async def test_every_filtered_query_is_covered_here() -> None:
    """A new statistic on the shared filter must be added to the lists above."""
    source = Path(__file__).read_text()
    lists = {"query_flaws", "query_filtered_games"}  # the Library lists, tested below
    assert lists < _filtered_functions(), "premise: the scan finds the functions"
    missing = {name for name in _filtered_functions() - lists if f".{name}" not in source}
    assert missing == set()


# ─── What does not go through the shared filter ───────────────────────────────


async def test_the_ranked_endgame_sample_leaves_it_out(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also the sample behind the percentiles: both use canonical_slice_sql."""
    standard = await _add_standard_game(db_session, monkeypatch)
    custom = await _add_custom_game(db_session, "human")

    async def sample() -> list[int]:
        rows = await endgame_ranked_repository.fetch_ranked_games(
            db_session, user_id=_USER_ID, tc="rapid"
        )
        return [row.game_id for row in rows]

    assert await sample() == [standard]
    await db_session.execute(sa.update(Game).where(Game.id == custom).values(initial_fen=None))
    assert await sample() == [standard, custom], "premise: only the start position keeps it out"


async def test_the_train_pool_takes_no_puzzle_from_it(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    standard = await _add_standard_game(db_session, monkeypatch)
    custom = await _add_custom_game(db_session, "human")
    answer_key = [{"b": 300, "bm": None, "s": 0, "sm": None, "su": "d2d4"}]
    for game_id in (standard, custom):
        await db_session.execute(
            sa.update(GameFlaw)
            .where(GameFlaw.game_id == game_id)
            .values(missed_pv_lines=answer_key, maia_best_prob=0.5)
        )

    async def pool() -> set[int]:
        rows = await db_session.execute(pool_entry_stmt(_USER_ID))
        return {game.id for _flaw, game in rows.all()}

    async def candidates() -> set[int]:
        games = await blunder_check_repository.load_candidate_games(db_session, [standard, custom])
        return {game.game_id for game in games}

    assert await pool() == {standard}
    assert await candidates() == {standard}
    await db_session.execute(sa.update(Game).where(Game.id == custom).values(initial_fen=None))
    assert await pool() == {standard, custom}, "premise: only the start position keeps it out"
    assert await candidates() == {standard, custom}


async def test_the_pending_puzzle_count_leaves_it_out(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _add_standard_game(db_session, monkeypatch)
    custom = await _add_custom_game(db_session, "human")
    assert await db_session.scalar(blob_pending_stmt(_USER_ID)) == 1
    await db_session.execute(sa.update(Game).where(Game.id == custom).values(initial_fen=None))
    assert await db_session.scalar(blob_pending_stmt(_USER_ID)) == 2


async def test_a_win_from_a_chosen_position_earns_no_star(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _add_standard_game(db_session, monkeypatch)
    custom = await _add_custom_game(db_session, "bot", result="1-0", persona_id=_PERSONA)
    assert await game_repository.count_wins_by_persona(db_session, _USER_ID) == {}
    await db_session.execute(sa.update(Game).where(Game.id == custom).values(initial_fen=None))
    assert await game_repository.count_wins_by_persona(db_session, _USER_ID) == {_PERSONA: 1}


# ─── The Library keeps the games ──────────────────────────────────────────────


@pytest.mark.parametrize("kind", _KINDS)
async def test_the_library_still_lists_it(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, kind: Kind
) -> None:
    standard = await _add_standard_game(db_session, monkeypatch)
    custom = await _add_custom_game(db_session, kind)
    shared: dict[str, Any] = {**_TCP, **_RANGE, "include_bot_games": kind == "bot"}
    games, matched = await library.query_filtered_games(
        db_session, _USER_ID, **shared, flaw_severity=None, offset=0, limit=10
    )
    assert ([g.id for g in games], matched) == ([custom, standard], 2)
    flaws, matched = await library.query_flaws(
        db_session, user_id=_USER_ID, **shared, severity=["blunder"], tags=[], color=None
    )
    assert ({f.game_id for f in flaws}, matched) == ({custom, standard}, 2)
    assert {f.first_ply for f in flaws if f.game_id == custom} == {1}
