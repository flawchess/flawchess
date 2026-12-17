"""Chain and round-trip test of Phase 282's migration C: the better-move step (D-33, AC-19).

As in the test of migration B, the schema under test is the migrated head and the migration's own
statement tuples run inside the rolled-back `db_session` transaction.
"""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "20261215_180000_f6b8d0e2a4c7_phase_282_threat_check_better_move.py"
)
_ANCHOR_PLY = 20
_BLUNDER = "g1f3"
_BEST = "e2e4"


def _load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("phase_282_better_move", _MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _run(db_session: AsyncSession, statements: tuple[str, ...]) -> None:
    for statement in statements:
        await db_session.execute(sa.text(statement))


async def _scalar(db_session: AsyncSession, sql: str, **params: Any) -> Any:
    return (await db_session.execute(sa.text(sql), params)).scalar_one_or_none()


async def _user(db_session: AsyncSession) -> int:
    user = User(email=f"mig-282c-{uuid.uuid4()}@example.com", hashed_password="x")
    db_session.add(user)
    await db_session.flush()
    return user.id


async def _window(db_session: AsyncSession, user_id: int, best_move: str | None) -> int:
    """A window on a game of its own whose position row at the anchor stores `best_move`."""
    game_id = await _scalar(
        db_session,
        "INSERT INTO games (user_id, platform, platform_game_id, pgn, result, user_color, rated, "
        "is_computer_game) VALUES (:uid, 'lichess', :pid, '', '1-0', 'white', true, false) "
        "RETURNING id",
        uid=user_id,
        pid=str(uuid.uuid4()),
    )
    await db_session.execute(
        sa.text(
            "INSERT INTO game_positions (user_id, game_id, ply, full_hash, white_hash, "
            "black_hash, best_move) VALUES (:uid, :gid, :ply, 1, 1, 1, :best)"
        ),
        {"uid": user_id, "gid": game_id, "ply": _ANCHOR_PLY, "best": best_move},
    )
    window_id = await _scalar(
        db_session,
        "INSERT INTO threat_check_windows (kind, prepared_for_user_id, game_id, "
        "responder_is_white, start_fen, move_ucis, first_ply, anchor_ply, question_count) "
        "VALUES ('anchored', :uid, :gid, true, 'x', :moves, :first, :anchor, 1) RETURNING id",
        uid=user_id,
        gid=game_id,
        moves=f"e7e5 {_BLUNDER}",
        first=_ANCHOR_PLY - 1,
        anchor=_ANCHOR_PLY,
    )
    assert window_id is not None
    return window_id


async def _session(
    db_session: AsyncSession, user_id: int, status: str, window_ids: list[int]
) -> int:
    dated = status != "prepared"
    session_id = await _scalar(
        db_session,
        "INSERT INTO threat_check_sessions (user_id, status, window_count, session_date, "
        "expires_on) VALUES (:uid, :status, :n, "
        + ("'2026-12-15', '2026-12-16'" if dated else "NULL, NULL")
        + ") RETURNING id",
        uid=user_id,
        status=status,
        n=len(window_ids),
    )
    for position, window_id in enumerate(window_ids):
        await db_session.execute(
            sa.text(
                "INSERT INTO threat_check_session_windows (session_id, position, user_id, "
                "window_id, is_own, points_possible, points_scored) "
                "VALUES (:sid, :pos, :uid, :wid, true, 7, 0)"
            ),
            {"sid": session_id, "pos": position, "uid": user_id, "wid": window_id},
        )
    assert session_id is not None
    return session_id


async def _best_move(db_session: AsyncSession, window_id: int) -> str | None:
    return await _scalar(
        db_session, "SELECT best_move_uci FROM threat_check_windows WHERE id = :id", id=window_id
    )


async def _exists(db_session: AsyncSession, table: str, row_id: int) -> bool:
    return bool(
        await _scalar(db_session, f"SELECT count(*) FROM {table} WHERE id = :id", id=row_id)
    )


async def _possible(db_session: AsyncSession, session_id: int) -> list[int]:
    rows = await db_session.execute(
        sa.text(
            "SELECT points_possible FROM threat_check_session_windows WHERE session_id = :id "
            "ORDER BY position"
        ),
        {"id": session_id},
    )
    return list(rows.scalars().all())


def test_migration_chain() -> None:
    migration = _load_migration()
    assert migration.revision == "f6b8d0e2a4c7"
    assert migration.down_revision == "e4a6c8d0f2b3"


@pytest.mark.asyncio
async def test_round_trip_over_existing_rows(db_session: AsyncSession) -> None:
    migration = _load_migration()
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    added = await _scalar(
        db_session,
        "SELECT count(*) FROM information_schema.columns WHERE table_name LIKE 'threat_check%' "
        "AND column_name = ANY(:names)",
        names=["best_move_uci", "better_move_uci", "better_move_tier", "better_move_at"],
    )
    assert added == 0

    user_id = await _user(db_session)
    other_id = await _user(db_session)
    stock = await _window(db_session, user_id, _BEST)
    blunder_is_best = await _window(db_session, user_id, _BLUNDER)
    not_stored = await _window(db_session, user_id, None)
    # A prepared session holding an unusable window, and one without.
    bad_prepared_window = await _window(db_session, user_id, _BLUNDER)
    freed = await _window(db_session, user_id, _BEST)
    bad_prepared = await _session(db_session, user_id, "prepared", [freed, bad_prepared_window])
    good_prepared = await _session(
        db_session, other_id, "prepared", [await _window(db_session, other_id, _BEST)]
    )
    # A played session keeps its windows, the unusable one included.
    served_bad = await _window(db_session, user_id, _BLUNDER)
    opened = await _session(
        db_session, user_id, "open", [await _window(db_session, user_id, _BEST), served_bad]
    )
    completed = await _session(
        db_session, user_id, "completed", [await _window(db_session, user_id, _BEST)]
    )

    await _run(db_session, migration.UPGRADE_STATEMENTS)

    assert await _best_move(db_session, stock) == _BEST
    # Review point 1: unserved windows whose best move is the blunder or is missing are gone.
    for window_id in (blunder_is_best, not_stored, bad_prepared_window):
        assert not await _exists(db_session, "threat_check_windows", window_id)
    # The prepared session that held one is gone too, and its good window is back in the stock.
    assert not await _exists(db_session, "threat_check_sessions", bad_prepared)
    assert await _best_move(db_session, freed) == _BEST
    # A served one stays, without the step.
    assert await _exists(db_session, "threat_check_windows", served_bad)
    assert await _best_move(db_session, served_bad) is None
    # The point is on offer where the step will be played, and only there.
    assert await _possible(db_session, good_prepared) == [8]
    assert await _possible(db_session, opened) == [8, 7]
    assert await _possible(db_session, completed) == [7]


@pytest.mark.asyncio
async def test_a_second_upgrade_adds_the_point_once(db_session: AsyncSession) -> None:
    """Review fix: the downgrade kept the point on offer, so the next upgrade added it again."""
    migration = _load_migration()
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    user_id = await _user(db_session)
    played, waiting = [await _window(db_session, user_id, _BEST) for _ in range(2)]
    opened = await _session(db_session, user_id, "open", [played, waiting])
    await _run(db_session, migration.UPGRADE_STATEMENTS)
    # The first window's step is played for its point.
    await db_session.execute(
        sa.text(
            "UPDATE threat_check_session_windows SET outcome = 0, ended_at = now(), "
            "points_scored = 5, better_move_uci = :best, better_move_tier = 2, "
            "better_move_at = now() WHERE window_id = :wid"
        ),
        {"best": _BEST, "wid": played},
    )
    await _run(db_session, migration.DOWNGRADE_STATEMENTS)
    scored = await _scalar(
        db_session,
        "SELECT points_scored FROM threat_check_session_windows WHERE window_id = :wid",
        wid=played,
    )
    assert scored == 4
    assert await _possible(db_session, opened) == [7, 7]
    await _run(db_session, migration.UPGRADE_STATEMENTS)
    assert await _possible(db_session, opened) == [8, 8]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "values",
    [
        "better_move_uci = 'e2e4'",
        "better_move_tier = 2",
        "better_move_uci = 'e2e4', better_move_tier = 2",
        "better_move_uci = 'e2e4', better_move_tier = 3, better_move_at = now(), "
        "outcome = 0, ended_at = now()",
        # A better move on a window that has not ended.
        "better_move_uci = 'e2e4', better_move_tier = 2, better_move_at = now()",
    ],
    ids=["move-only", "tier-only", "no-time", "unknown-tier", "window-open"],
)
async def test_checks_reject_bad_rows(db_session: AsyncSession, values: str) -> None:
    user_id = await _user(db_session)
    window_id = await _window(db_session, user_id, _BEST)
    session_id = await _session(db_session, user_id, "open", [window_id])
    with pytest.raises(IntegrityError):
        await db_session.execute(
            sa.text(f"UPDATE threat_check_session_windows SET {values} WHERE session_id = :id"),
            {"id": session_id},
        )


@pytest.mark.asyncio
async def test_a_played_better_move_is_accepted(db_session: AsyncSession) -> None:
    user_id = await _user(db_session)
    window_id = await _window(db_session, user_id, _BEST)
    session_id = await _session(db_session, user_id, "open", [window_id])
    await db_session.execute(
        sa.text(
            "UPDATE threat_check_session_windows SET outcome = 1, ended_at = now(), "
            "better_move_uci = 'e2e4', better_move_tier = 0, better_move_at = now() "
            "WHERE session_id = :id"
        ),
        {"id": session_id},
    )
