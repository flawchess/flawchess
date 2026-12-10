"""Seeded-row tests of the second cut of Phase 275 in bin/health_canaries.sql.

- the lichess-eval lines of the position-row block (canaries a, e, i, j.1 and j.3 for games
  whose evals came from lichess);
- canary n: game rows whose columns cannot go together, read on every game of the database;
- canary o: a lichess game imported with an eval in its PGN and no lichess-eval stamp;
- canary p: the best-move table of the games that pass stamped (shown, not judged);
- canary q: flaws at the first row of an endgame span (shown, not judged).
- canary s: middlegame-entry evals on the entry row, the layout before Phase 281.

The harness (file loading, the READ ONLY run, the user rows, the game builder) is the one of
tests/test_health_canaries.py.
"""

from __future__ import annotations

import datetime
from typing import Any

import pytest
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game_best_move import GameBestMove
from app.services.normalization import parse_time_control
from tests.test_health_canaries import (
    _FUTURE_DAYS,
    _GUEST_ID,
    _USER_ID,
    _USER_IDS,
    Rows,
    _future,
    _game,
    _line,
    _run,
    _script_constants,
    _seed_healthy,
    _sql,
    _users,
    _warns,
)

_POSITIONS = frozenset({"positions"})
_GAME_ROWS = frozenset({"game_rows"})
_ENTRY = frozenset({"endgame_entry"})
_ENTRY_LAYOUT = frozenset({"entry_layout"})

A_BEST_MOVE = "a rows before the final position without a best move"
E_EVAL = "e rows before the final position without an eval"
I_LAST_ROW = "i eval on the final-position row"
I_BOTH = "i rows with both a cp and a mate score"
J1_GAP = "j.1 mean eval after Black's moves minus"
J3_RESIGN = "j.3 resignations"
J3_MATE = "j.3 checkmates"

N_LATER_STAMP = "n a stamp of a later pass on a game without the full-eval stamp and without"
N_ACCURACY = "n accuracy or ACPL on a game without the full-eval stamp and without evals"
N_COUNTS = "n mistake or blunder counts on a game without the full-eval stamp and without"
N_WAITING = "n   not judged: games without the full-eval stamp that keep results and have evals"
N_ENTRY_STAMP = "n the full-eval stamp without the entry-eval stamp"
N_BUCKET = "n time-control bucket the duration rule does not give"
N_PLATFORM = "n lichess-eval stamp on a game from another platform"
N_DRAWN_MATE = "n checkmate with a drawn result"
O_UNSTAMPED = "o games with an eval in the PGN and no lichess-eval stamp"
P_NO_ROWS = "p   not judged: stamped games without a best-move row"
P_IMPOSSIBLE = "p   not judged: best-move rows that cannot be"
Q_AT = "q   not judged: endgame-span entries with a flaw at the entry ply"
Q_AFTER = "q   not judged: endgame-span entries with a flaw one ply after"
Q_TWO_AFTER = "q   not judged: endgame-span entries with a flaw two plies after"

_ALL = "all games"
_IMPORTS = "lichess imports"
_BEST_MOVES = "best-move pass"
# The judged lines of canary n (N_WAITING is the one that is not).
_N_CHECKS = (
    N_LATER_STAMP,
    N_ACCURACY,
    N_COUNTS,
    N_ENTRY_STAMP,
    N_BUCKET,
    N_PLATFORM,
    N_DRAWN_MATE,
)

# The stamps of the passes that run after the full-eval pass.
_LATER_STAMPS = (
    "full_pv_completed_at",
    "best_moves_completed_at",
    "blobs_completed_at",
    "maia_flaws_completed_at",
    "facepalm_spread_completed_at",
    "facepalm_line_completed_at",
    "facepalm_pre_completed_at",
    "facepalm_reply_completed_at",
)
_ACCURACY_COLUMNS = ("white_accuracy", "black_accuracy", "white_acpl", "black_acpl")
_COUNT_COLUMNS = ("white_mistakes", "white_blunders", "black_mistakes", "black_blunders")
# A game no pass has reached: no stamp at all, and none of the values the full-eval pass
# writes.
_NOT_ANALYSED: dict[str, Any] = {
    "evals_completed_at": None,
    "full_evals_completed_at": None,
    **dict.fromkeys(_LATER_STAMPS),
    **dict.fromkeys(_ACCURACY_COLUMNS),
    **dict.fromkeys(_COUNT_COLUMNS),
}

_LONG_AGO = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)
# A window that opens one day AFTER the seeded stamps: nothing seeded is inside it.
_CLOSED_WINDOW = str(-(_FUTURE_DAYS + 1) * 24)
_PGN_WITH_EVALS = (
    '[Event "Rated blitz game"]\n[Site "https://lichess.org/abcdefgh"]\n\n'
    "1. e4 { [%eval 0.3] [%clk 0:03:00] } 1... e5 { [%eval 0.25] [%clk 0:03:00] } 1-0"
)
_PGN_WITH_CLOCKS_ONLY = (
    '[Event "Rated blitz game"]\n[Site "https://lichess.org/abcdefgh"]\n\n'
    "1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:03:00] } 1-0"
)


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


async def _game_rows(session: AsyncSession, overrides: dict[str, str] | None = None) -> Rows:
    """Run the game-row block on the seeded games only.

    Canary n reads every game of the database. Games other modules committed are taken out
    of this rolled-back session first, so the counts below are exact.
    """
    await session.execute(
        text("DELETE FROM games WHERE user_id <> ALL(:users)"), {"users": _USER_IDS}
    )
    return await _run(session, overrides, only=_GAME_ROWS)


async def _set_game(session: AsyncSession, game_id: int, **columns: Any) -> None:
    assignments = ", ".join(f"{name} = :{name}" for name in columns)
    await _sql(
        session, f"UPDATE games SET {assignments} WHERE id = :game_id", game_id=game_id, **columns
    )


async def _set_rows(session: AsyncSession, game_id: int, where: str, assignment: str) -> None:
    await _sql(
        session,
        f"UPDATE game_positions SET {assignment} WHERE game_id = :g AND {where}",
        g=game_id,
    )


def _n_counts(rows: Rows) -> dict[str, int]:
    return {check: _line(rows, "game_rows", _ALL, check)["n"] for check in _N_CHECKS}


def _check(rows: Rows, prefix: str) -> str:
    """Full text of the game-row check that starts with `prefix`."""
    return str(_line(rows, "game_rows", _ALL, prefix)["check"])


def _only(check: str, n: int = 1) -> dict[str, int]:
    """The counts of canary n when `check` alone reads `n`."""
    return {name: n if name == check else 0 for name in _N_CHECKS}


async def _blank_evals(session: AsyncSession, game_id: int, where: str = "true") -> None:
    await _set_rows(session, game_id, where, "eval_cp = NULL, eval_mate = NULL")


async def _never_analysed(
    session: AsyncSession, stamp: datetime.datetime, user_id: int = _USER_ID, plies: int | None = 10
) -> int:
    """A game no pass has reached: no stamp, no result and no eval on any row."""
    game_id = await _game(session, stamp, plies=plies, user_id=user_id, **_NOT_ANALYSED)
    await _blank_evals(session, game_id)
    return game_id


async def _seed_game_rows(session: AsyncSession) -> tuple[datetime.datetime, int, int]:
    """One analysed and one never-analysed game, both healthy. Returns (stamp, analysed, not)."""
    await _users(session)
    stamp = await _future(session)
    analysed = await _game(session, stamp, time_control_seconds=600)
    waiting = await _never_analysed(session, stamp)
    return stamp, analysed, waiting


def _waiting(rows: Rows) -> tuple[int, int, str]:
    line = _line(rows, "game_rows", _ALL, N_WAITING)
    return line["n"], line["of"], line["verdict"]


# --------------------------------------------------------------------------------------
# Lichess-eval lines of the position-row block
# --------------------------------------------------------------------------------------


async def test_lichess_eval_games_have_their_own_position_lines(db_session: AsyncSession) -> None:
    """The healthy baseline reads ok on every lichess-eval line, and the best-move line is
    printed for that population only (canary a reads the engine games)."""
    await _seed_healthy(db_session)
    rows = await _run(db_session, only=_POSITIONS)
    assert _warns(rows) == set()
    best_move = _line(rows, "positions", "lichess-eval", A_BEST_MOVE)
    assert (best_move["n"], best_move["of"], best_move["verdict"]) == (0, 10, "ok")
    evals = _line(rows, "positions", "lichess-eval", E_EVAL)
    assert (evals["n"], evals["of"], evals["verdict"]) == (0, 9, "ok")
    assert _line(rows, "positions", "lichess-eval", J1_GAP)["value"] == 50
    resign = _line(rows, "positions", "lichess-eval", J3_RESIGN)
    assert (resign["n"], resign["of"], resign["verdict"]) == (1, 1, "ok")
    for population in ("engine", "attempt cap"):
        assert not [
            line
            for line in rows["positions"]
            if line["games"] == population and line["check"] == A_BEST_MOVE
        ]


async def test_a_missing_best_move_in_a_lichess_eval_game_warns(db_session: AsyncSession) -> None:
    seeded = await _seed_healthy(db_session)
    await _set_rows(db_session, seeded.lichess_eval, "ply = 4", "best_move = NULL")
    rows = await _run(db_session)
    assert _warns(rows) == {("positions", A_BEST_MOVE)}
    line = _line(rows, "positions", "lichess-eval", A_BEST_MOVE)
    assert (line["n"], line["of"]) == (1, 10)
    # The line has no floor (one row of a small day is judged) and its own threshold.
    constants = _script_constants()
    floors = {name: constants[name] for name in ("CANARY_MIN_EVAL_ROWS", "CANARY_MIN_GAMES")}
    rows = await _run(db_session, floors, only=_POSITIONS)
    assert _line(rows, "positions", "lichess-eval", A_BEST_MOVE)["verdict"] == "WARN"
    rows = await _run(db_session, {"CANARY_NULL_BEST_MOVE_WARN_PCT": "20"}, only=_POSITIONS)
    assert _line(rows, "positions", "lichess-eval", A_BEST_MOVE)["verdict"] == "ok"
    rows = await _run(db_session, {"CANARY_LICHESS_MISSING_EVAL_WARN_PCT": "20"}, only=_POSITIONS)
    assert _line(rows, "positions", "lichess-eval", A_BEST_MOVE)["verdict"] == "WARN"


async def test_the_final_row_of_a_lichess_eval_game_needs_no_best_move(
    db_session: AsyncSession,
) -> None:
    """Row ply_count is the final position: its empty best move is not counted, and the
    row before it is."""
    seeded = await _seed_healthy(db_session)
    rows = await _run(db_session, only=_POSITIONS)
    assert _line(rows, "positions", "lichess-eval", A_BEST_MOVE)["n"] == 0
    await _set_rows(db_session, seeded.lichess_eval, "ply = 9", "best_move = NULL")
    rows = await _run(db_session, only=_POSITIONS)
    assert _line(rows, "positions", "lichess-eval", A_BEST_MOVE)["n"] == 1


async def test_a_missing_eval_in_a_lichess_eval_game_has_its_own_threshold(
    db_session: AsyncSession,
) -> None:
    """One row of nine is over the lichess-eval threshold; a wider threshold reads ok while
    the engine line keeps its own; under the real row floor the line is not judged."""
    seeded = await _seed_healthy(db_session)
    await _set_rows(db_session, seeded.lichess_eval, "ply = 3", "eval_cp = NULL")
    rows = await _run(db_session, only=_POSITIONS)
    line = _line(rows, "positions", "lichess-eval", E_EVAL)
    assert (line["n"], line["of"], line["verdict"]) == (1, 9, "WARN")
    assert _line(rows, "positions", "engine", E_EVAL)["verdict"] == "ok"

    wide = {"CANARY_LICHESS_MISSING_EVAL_WARN_PCT": "20"}
    rows = await _run(db_session, wide, only=_POSITIONS)
    assert _line(rows, "positions", "lichess-eval", E_EVAL)["verdict"] == "ok"

    await _set_rows(db_session, seeded.plain, "ply = 3", "eval_cp = NULL")
    rows = await _run(db_session, wide, only=_POSITIONS)
    assert _line(rows, "positions", "engine", E_EVAL)["verdict"] == "WARN"
    assert _line(rows, "positions", "lichess-eval", E_EVAL)["verdict"] == "ok"

    floor = {"CANARY_MIN_EVAL_ROWS": _script_constants()["CANARY_MIN_EVAL_ROWS"]}
    rows = await _run(db_session, floor, only=_POSITIONS)
    assert _line(rows, "positions", "lichess-eval", E_EVAL)["verdict"] == "low n"
    # The engine line has no floor: one missing eval is a finding at any size.
    assert _line(rows, "positions", "engine", E_EVAL)["verdict"] == "WARN"


@pytest.mark.parametrize(
    ("where", "assignment", "check"),
    [
        ("ply = 10", "eval_cp = 15", I_LAST_ROW),
        ("ply = 4", "eval_mate = 3", I_BOTH),
    ],
)
async def test_impossible_rows_in_a_lichess_eval_game_warn(
    db_session: AsyncSession, where: str, assignment: str, check: str
) -> None:
    seeded = await _seed_healthy(db_session)
    await _set_rows(db_session, seeded.lichess_eval, where, assignment)
    rows = await _run(db_session, only=_POSITIONS)
    line = next(
        row
        for row in rows["positions"]
        if row["games"] == "lichess-eval" and row["check"].startswith(check)
    )
    assert (line["n"], line["verdict"]) == (1, "WARN")
    assert {v for (_, population, _), v in _positions_verdicts(rows) if population == "engine"} <= {
        "ok",
        "info",
    }


def _positions_verdicts(rows: Rows) -> list[tuple[tuple[str, str, str], str]]:
    return [
        (("positions", line["games"], line["check"]), line["verdict"]) for line in rows["positions"]
    ]


async def test_sign_flipped_lichess_evals_warn_on_the_mirror_and_the_result(
    db_session: AsyncSession,
) -> None:
    """Evals stored from the other side: the mover gains with every move, and the
    resignation's eval points at the loser."""
    seeded = await _seed_healthy(db_session)
    await _set_rows(db_session, seeded.lichess_eval, "eval_cp IS NOT NULL", "eval_cp = -eval_cp")
    rows = await _run(db_session, only=_POSITIONS)
    gap = _line(rows, "positions", "lichess-eval", J1_GAP)
    assert (gap["value"], gap["verdict"]) == (-50, "WARN")
    resign = _line(rows, "positions", "lichess-eval", J3_RESIGN)
    assert (resign["n"], resign["of"], resign["verdict"]) == (0, 1, "WARN")
    assert _line(rows, "positions", "engine", J1_GAP)["verdict"] == "ok"
    assert _line(rows, "positions", "engine", J3_RESIGN)["verdict"] == "ok"


async def test_a_lichess_eval_checkmate_without_the_mate_score_warns(
    db_session: AsyncSession,
) -> None:
    await _users(db_session)
    stamp = await _future(db_session)
    mated = await _game(
        db_session,
        stamp,
        plies=9,
        termination="checkmate",
        mate_before_last=1,
        lichess_eval=True,
    )
    rows = await _run(db_session, only=_POSITIONS)
    line = _line(rows, "positions", "lichess-eval", J3_MATE)
    assert (line["n"], line["of"], line["verdict"]) == (1, 1, "ok")
    await _set_rows(db_session, mated, "ply = 7", "eval_mate = NULL, eval_cp = 900")
    rows = await _run(db_session, only=_POSITIONS)
    line = _line(rows, "positions", "lichess-eval", J3_MATE)
    assert (line["n"], line["of"], line["verdict"]) == (0, 1, "WARN")


async def test_lichess_eval_position_lines_follow_their_own_window(
    db_session: AsyncSession,
) -> None:
    """Lichess-eval games are read from their own window and without the engine games'
    start date; guests and attempt-cap games are not in the population."""
    seeded = await _seed_healthy(db_session)
    await _set_rows(db_session, seeded.lichess_eval, "ply = 3", "eval_cp = NULL")

    rows = await _run(db_session, {"CANARY_NOT_BEFORE": "2200-01-01 00:00:00+00"}, only=_POSITIONS)
    assert _line(rows, "positions", "lichess-eval", E_EVAL)["n"] == 1
    assert _line(rows, "positions", "engine", E_EVAL)["verdict"] == "no games"

    rows = await _run(db_session, {"CANARY_LICHESS_WINDOW_HOURS": _CLOSED_WINDOW}, only=_POSITIONS)
    assert {line["games"] for line in rows["positions"]} == {"engine"}
    assert _line(rows, "positions", "engine", E_EVAL)["verdict"] == "ok"

    await _set_game(db_session, seeded.lichess_eval, full_eval_attempts=4)
    rows = await _run(db_session, only=_POSITIONS)
    assert {line["games"] for line in rows["positions"]} == {"engine", "attempt cap"}
    cap = _line(rows, "positions", "attempt cap", E_EVAL)
    assert (cap["n"], cap["verdict"]) == (1, "info")

    # The window is the one of the full-eval stamp, whatever the other stamps say.
    others = {
        "imported_at": _LONG_AGO,
        "lichess_evals_at": _LONG_AGO,
        "full_pv_completed_at": _LONG_AGO,
    }
    await _set_game(db_session, seeded.lichess_eval, **others)
    rows = await _run(db_session, only=_POSITIONS)
    assert _line(rows, "positions", "attempt cap", E_EVAL)["n"] == 1
    stale = await _game(
        db_session, await _future(db_session), lichess_eval=True, full_evals_completed_at=_LONG_AGO
    )
    await _set_rows(db_session, stale, "ply = 3", "eval_cp = NULL")
    rows = await _run(db_session, only=_POSITIONS)
    assert {line["games"] for line in rows["positions"]} == {"engine", "attempt cap"}

    # A guest's lichess-eval game with the same hole is in no population.
    stamp = await _future(db_session)
    guest_game = await _game(db_session, stamp, lichess_eval=True, user_id=_GUEST_ID)
    await _set_rows(db_session, guest_game, "ply = 3", "eval_cp = NULL")
    rows = await _run(db_session, only=_POSITIONS)
    assert {line["games"] for line in rows["positions"]} == {"engine", "attempt cap"}
    await _set_game(db_session, seeded.lichess_eval, full_eval_attempts=0)
    rows = await _run(db_session, only=_POSITIONS)
    line = _line(rows, "positions", "lichess-eval", E_EVAL)
    assert (line["n"], line["of"]) == (1, 9)


# --------------------------------------------------------------------------------------
# Canary n: game rows whose columns cannot go together
# --------------------------------------------------------------------------------------


async def test_healthy_game_rows_read_ok_with_their_denominators(
    db_session: AsyncSession,
) -> None:
    await _seed_game_rows(db_session)
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only("", 0)
    denominators = {check: _line(rows, "game_rows", _ALL, check)["of"] for check in _N_CHECKS}
    assert denominators == {
        N_LATER_STAMP: 1,
        N_ACCURACY: 1,
        N_COUNTS: 1,
        N_ENTRY_STAMP: 1,
        N_BUCKET: 1,
        N_PLATFORM: 0,
        N_DRAWN_MATE: 0,
    }
    verdicts = {check: _line(rows, "game_rows", _ALL, check)["verdict"] for check in _N_CHECKS}
    assert verdicts == {
        **dict.fromkeys(_N_CHECKS, "ok"),
        N_PLATFORM: "no games",
        N_DRAWN_MATE: "no games",
    }
    assert _waiting(rows) == (0, 1, "info")


async def test_the_whole_baseline_reads_ok_on_the_game_row_block(db_session: AsyncSession) -> None:
    """The baseline of the other canary tests, guests and a game without moves included."""
    await _seed_healthy(db_session)
    rows = await _game_rows(db_session)
    assert _warns(rows) == set()
    assert _n_counts(rows) == _only("", 0)


@pytest.mark.parametrize("column", _LATER_STAMPS)
async def test_a_later_stamp_on_a_game_without_evals_warns(
    db_session: AsyncSession, column: str
) -> None:
    stamp, _, waiting = await _seed_game_rows(db_session)
    await _set_game(db_session, waiting, **{column: stamp})
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only(N_LATER_STAMP)
    assert _warns(rows) == {("game_rows", _check(rows, N_LATER_STAMP))}
    assert _waiting(rows) == (0, 1, "info")


@pytest.mark.parametrize(
    ("column", "value", "check"),
    [(column, 80, N_ACCURACY) for column in _ACCURACY_COLUMNS]
    + [(column, 0, N_COUNTS) for column in _COUNT_COLUMNS],
)
async def test_analysis_values_on_a_game_without_evals_warn(
    db_session: AsyncSession, column: str, value: int, check: str
) -> None:
    """Incident 17: the platform's accuracy landed in our columns. A count of zero is a
    value too."""
    _, analysed, waiting = await _seed_game_rows(db_session)
    await _set_game(db_session, waiting, **{column: value})
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only(check)
    assert _warns(rows) == {("game_rows", _check(rows, check))}
    # The same value on the analysed game is where it belongs.
    await _set_game(db_session, waiting, **{column: None})
    await _set_game(db_session, analysed, **{column: value})
    assert _n_counts(await _game_rows(db_session)) == _only("", 0)


async def test_a_game_waiting_for_another_round_keeps_its_results(db_session: AsyncSession) -> None:
    """Not a finding: results of an earlier round on a game without the stamp, when its
    rows hold evals. Three ways there: an analysis with holes that is retried (counts, blobs
    and the Maia stamps are written before the stamp), a game the daily resweep re-armed (it
    clears the two eval stamps and the attempts, nothing else), a lichess import that waits
    for our lines (lichess's own counts are stored at import)."""
    stamp, _, _ = await _seed_game_rows(db_session)
    re_armed: dict[str, Any] = {"full_evals_completed_at": None, "full_pv_completed_at": None}
    await _game(db_session, stamp, flaws={2: 2}, full_eval_attempts=1, **re_armed)
    await _game(db_session, stamp, flaws={2: 2}, full_eval_attempts=0, **re_armed)
    await _game(db_session, stamp, flaws={2: 2}, lichess_eval=True, **re_armed)
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only("", 0)
    assert _warns(rows) == set()
    assert _waiting(rows) == (3, 4, "info")


@pytest.mark.parametrize(
    ("evals_kept", "min_pct", "analysed_before"),
    [(3, None, True), (2, None, False), (2, "15", True), (3, "30", False), (12, None, True)],
)
async def test_a_game_counts_as_analysed_from_a_quarter_of_its_rows(
    db_session: AsyncSession, evals_kept: int, min_pct: str | None, analysed_before: bool
) -> None:
    """A 13-ply game has twelve rows before its final-position eval. With evals on three of
    them it was analysed before (a round with many holes); with two its accuracy is a leak."""
    stamp, _, _ = await _seed_game_rows(db_session)
    game_id = await _game(db_session, stamp, plies=13, full_evals_completed_at=None)
    await _blank_evals(db_session, game_id, f"ply >= {evals_kept} AND ply < 12")
    overrides = {"CANARY_ANALYSED_MIN_EVAL_PCT": min_pct} if min_pct else None
    rows = await _game_rows(db_session, overrides)
    if analysed_before:
        assert _n_counts(rows) == _only("", 0)
        assert _waiting(rows) == (1, 2, "info")
    else:
        # The builder's game holds stamps, accuracy and counts: all three lines read it.
        expected = {**_only("", 0), N_LATER_STAMP: 1, N_ACCURACY: 1, N_COUNTS: 1}
        assert _n_counts(rows) == expected
        assert _waiting(rows) == (0, 2, "info")


async def test_the_final_position_rows_are_not_evals_of_an_analysis(
    db_session: AsyncSession,
) -> None:
    """A two-ply game has one row before its final-position eval. Evals on the two rows
    after it do not make the game analysed."""
    stamp, _, _ = await _seed_game_rows(db_session)
    game_id = await _game(db_session, stamp, plies=2, full_evals_completed_at=None)
    await _blank_evals(db_session, game_id, "ply = 0")
    await _set_rows(db_session, game_id, "ply = 2", "eval_cp = 30")
    rows = await _game_rows(db_session)
    assert _n_counts(rows)[N_ACCURACY] == 1
    assert _waiting(rows) == (0, 2, "info")
    # With an eval on that one row the game was analysed before.
    await _set_rows(db_session, game_id, "ply = 0", "eval_cp = 20")
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only("", 0)
    assert _waiting(rows) == (1, 2, "info")


async def test_mate_scores_are_evals_and_a_game_without_rows_has_none(
    db_session: AsyncSession,
) -> None:
    stamp, _, _ = await _seed_game_rows(db_session)
    mates = await _game(db_session, stamp, full_evals_completed_at=None)
    await _set_rows(db_session, mates, "ply < 9", "eval_cp = NULL, eval_mate = 3")
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only("", 0)
    assert _waiting(rows) == (1, 2, "info")

    no_moves = await _never_analysed(db_session, stamp, plies=None)
    await _set_game(db_session, no_moves, white_acpl=30)
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only(N_ACCURACY)
    assert _waiting(rows) == (1, 3, "info")


async def test_the_full_eval_stamp_without_the_entry_stamp_warns(db_session: AsyncSession) -> None:
    _, analysed, waiting = await _seed_game_rows(db_session)
    await _set_game(db_session, analysed, evals_completed_at=None)
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only(N_ENTRY_STAMP)
    assert _warns(rows) == {("game_rows", N_ENTRY_STAMP)}
    # A game with the entry stamp and no full-eval stamp is a game that is waiting.
    await _set_game(db_session, analysed, evals_completed_at=_LONG_AGO)
    await _set_game(db_session, waiting, evals_completed_at=_LONG_AGO)
    assert _n_counts(await _game_rows(db_session)) == _only("", 0)


async def test_the_platform_accuracy_columns_are_not_ours(db_session: AsyncSession) -> None:
    """The imported accuracy columns are filled at import, before any analysis."""
    _, _, waiting = await _seed_game_rows(db_session)
    await _set_game(
        db_session,
        waiting,
        white_accuracy_imported=91.5,
        black_accuracy_imported=77.0,
        white_acpl_imported=20,
        black_acpl_imported=45,
    )
    assert _n_counts(await _game_rows(db_session)) == _only("", 0)


@pytest.mark.parametrize(
    ("seconds", "bucket", "off"),
    [
        (0, "bullet", False),
        (179, "bullet", False),
        (179, "blitz", True),
        (180, "blitz", False),
        (180, "bullet", True),
        (599, "blitz", False),
        (599, "rapid", True),
        (600, "rapid", False),
        (600, "blitz", True),
        (1800, "rapid", False),
        (1800, "classical", True),
        (1801, "classical", False),
        (1801, "rapid", True),
        (600, None, True),
        (None, "classical", False),
        (None, None, False),
    ],
)
async def test_the_time_control_bucket_follows_the_duration_rule(
    db_session: AsyncSession, seconds: int | None, bucket: str | None, off: bool
) -> None:
    _, analysed, _ = await _seed_game_rows(db_session)
    await _set_game(db_session, analysed, time_control_seconds=seconds, time_control_bucket=bucket)
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _ALL, N_BUCKET)
    assert (line["n"], line["of"]) == (int(off), 0 if seconds is None else 1)
    expected = "WARN" if off else "no games" if seconds is None else "ok"
    assert line["verdict"] == expected


@pytest.mark.parametrize(
    "time_control",
    ["60+0", "120+1", "179", "180", "180+2", "300+5", "599", "600", "900+10", "1800", "1800+1"],
)
async def test_the_bucket_rule_agrees_with_the_import(
    db_session: AsyncSession, time_control: str
) -> None:
    """What parse_time_control stores for a time control is what canary n expects."""
    _, analysed, _ = await _seed_game_rows(db_session)
    bucket, seconds = parse_time_control(time_control)
    assert bucket is not None and seconds is not None
    await _set_game(db_session, analysed, time_control_seconds=seconds, time_control_bucket=bucket)
    line = _line(await _game_rows(db_session), "game_rows", _ALL, N_BUCKET)
    assert (line["n"], line["of"], line["verdict"]) == (0, 1, "ok")


def test_the_bucket_constants_are_the_boundaries_of_the_import_rule() -> None:
    constants = _script_constants()
    bullet = int(constants["CANARY_TC_BULLET_BELOW_S"])
    blitz = int(constants["CANARY_TC_BLITZ_BELOW_S"])
    rapid = int(constants["CANARY_TC_RAPID_UP_TO_S"])
    assert [parse_time_control(str(s))[0] for s in (bullet - 1, bullet)] == ["bullet", "blitz"]
    assert [parse_time_control(str(s))[0] for s in (blitz - 1, blitz)] == ["blitz", "rapid"]
    assert [parse_time_control(str(s))[0] for s in (rapid, rapid + 1)] == ["rapid", "classical"]


async def test_a_lichess_eval_stamp_on_another_platform_warns(db_session: AsyncSession) -> None:
    stamp, analysed, _ = await _seed_game_rows(db_session)
    await _game(db_session, stamp, lichess_eval=True)
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _ALL, N_PLATFORM)
    assert (line["n"], line["of"], line["verdict"]) == (0, 1, "ok")
    await _set_game(db_session, analysed, lichess_evals_at=stamp)
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _ALL, N_PLATFORM)
    assert (line["n"], line["of"], line["verdict"]) == (1, 2, "WARN")
    assert _n_counts(rows) == _only(N_PLATFORM)


async def test_a_drawn_checkmate_warns(db_session: AsyncSession) -> None:
    stamp, _, _ = await _seed_game_rows(db_session)
    mated = await _game(db_session, stamp, plies=9, termination="checkmate", mate_before_last=1)
    await _game(db_session, stamp, result="1/2-1/2", termination="draw")
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _ALL, N_DRAWN_MATE)
    assert (line["n"], line["of"], line["verdict"]) == (0, 1, "ok")
    await _set_game(db_session, mated, result="1/2-1/2")
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _ALL, N_DRAWN_MATE)
    assert (line["n"], line["of"], line["verdict"]) == (1, 1, "WARN")
    assert _n_counts(rows) == _only(N_DRAWN_MATE)
    await _set_game(db_session, mated, platform="lichess")
    line = _line(await _game_rows(db_session), "game_rows", _ALL, N_DRAWN_MATE)
    assert (line["n"], line["of"]) == (1, 1)


async def test_a_pasted_game_is_not_held_to_its_result_header(db_session: AsyncSession) -> None:
    """A pasted PGN takes its result from the header and its termination from the board:
    a wrong header is the user's, not a defect of ours."""
    stamp, _, _ = await _seed_game_rows(db_session)
    for platform in ("pgn", "flawchess"):
        await _game(
            db_session,
            stamp,
            plies=9,
            termination="checkmate",
            mate_before_last=1,
            result="1/2-1/2",
            platform=platform,
        )
    line = _line(await _game_rows(db_session), "game_rows", _ALL, N_DRAWN_MATE)
    assert (line["n"], line["of"], line["verdict"]) == (0, 0, "no games")


async def test_game_rows_are_read_whatever_their_age_and_owner(db_session: AsyncSession) -> None:
    """Canary n has no window and no guest exclusion: an old game of a guest counts."""
    await _seed_game_rows(db_session)
    old = await _never_analysed(db_session, _LONG_AGO, user_id=_GUEST_ID)
    await _set_game(db_session, old, white_accuracy=70.0)
    rows = await _game_rows(db_session)
    assert _n_counts(rows) == _only(N_ACCURACY)
    assert _line(rows, "game_rows", _ALL, N_ACCURACY)["of"] == 2


async def test_one_case_in_many_games_still_warns(db_session: AsyncSession) -> None:
    """Zero tolerance: the share rounds to 0.00 long before the count is zero."""
    stamp, _, waiting = await _seed_game_rows(db_session)
    for _ in range(30):
        await _game(db_session, stamp, plies=None, **_NOT_ANALYSED)
    await _set_game(db_session, waiting, black_blunders=1)
    line = _line(await _game_rows(db_session), "game_rows", _ALL, N_COUNTS)
    assert (line["n"], line["of"], line["verdict"]) == (1, 31, "WARN")
    wide = {"CANARY_IMPOSSIBLE_GAME_WARN_PCT": "5"}
    line = _line(await _game_rows(db_session, wide), "game_rows", _ALL, N_COUNTS)
    assert line["verdict"] == "ok"


# --------------------------------------------------------------------------------------
# Canary o: an eval in the PGN and no lichess-eval stamp
# --------------------------------------------------------------------------------------


async def test_a_lichess_import_with_pgn_evals_and_no_stamp_warns(db_session: AsyncSession) -> None:
    await _users(db_session)
    stamp = await _future(db_session)
    stamped = await _game(db_session, stamp, lichess_eval=True, pgn=_PGN_WITH_EVALS)
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _IMPORTS, O_UNSTAMPED)
    assert (line["n"], line["of"], line["verdict"]) == (0, 1, "ok")

    await _set_game(db_session, stamped, lichess_evals_at=None)
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _IMPORTS, O_UNSTAMPED)
    assert (line["n"], line["of"], line["verdict"]) == (1, 1, "WARN")
    assert _warns(rows) == {("game_rows", O_UNSTAMPED)}


async def test_canary_o_reads_lichess_imports_of_the_window_only(db_session: AsyncSession) -> None:
    """Not counted: a PGN without an eval comment, a game from chess.com, a game imported
    before the window (the incident-16 repair took the stamp off old games on purpose).
    Counted: a guest's game, and a game that is not analysed yet."""
    await _users(db_session)
    stamp = await _future(db_session)
    await _game(db_session, stamp, platform="lichess", pgn=_PGN_WITH_CLOCKS_ONLY)
    await _game(db_session, stamp, pgn=_PGN_WITH_EVALS)
    await _game(db_session, stamp, platform="lichess", pgn=_PGN_WITH_EVALS, imported_at=_LONG_AGO)
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _IMPORTS, O_UNSTAMPED)
    assert (line["n"], line["of"], line["verdict"]) == (0, 0, "no games")

    await _game(db_session, stamp, platform="lichess", pgn=_PGN_WITH_EVALS, user_id=_GUEST_ID)
    await _game(db_session, stamp, platform="lichess", pgn=_PGN_WITH_EVALS, **_NOT_ANALYSED)
    await _game(db_session, stamp, lichess_eval=True, pgn=_PGN_WITH_EVALS)
    rows = await _game_rows(db_session)
    line = _line(rows, "game_rows", _IMPORTS, O_UNSTAMPED)
    assert (line["n"], line["of"], line["verdict"]) == (2, 3, "WARN")

    rows = await _game_rows(db_session, {"CANARY_WINDOW_HOURS": _CLOSED_WINDOW})
    line = _line(rows, "game_rows", _IMPORTS, O_UNSTAMPED)
    assert (line["n"], line["of"], line["verdict"]) == (0, 0, "no games")


async def test_canaries_n_and_o_have_their_own_thresholds(db_session: AsyncSession) -> None:
    """One case on every judged line of n and on o. Widening o's threshold leaves every n
    line a WARN, and the other way round."""
    stamp, analysed, waiting = await _seed_game_rows(db_session)
    await _set_game(db_session, waiting, blobs_completed_at=stamp, white_acpl=20, white_blunders=1)
    await _set_game(db_session, analysed, time_control_bucket="blitz", lichess_evals_at=stamp)
    await _game(db_session, stamp, evals_completed_at=None)
    await _game(
        db_session, stamp, plies=9, termination="checkmate", mate_before_last=1, result="1/2-1/2"
    )
    await _game(db_session, stamp, platform="lichess", pgn=_PGN_WITH_EVALS)
    n_lines = {("game_rows", _check(await _game_rows(db_session), check)) for check in _N_CHECKS}
    o_line = {("game_rows", O_UNSTAMPED)}

    assert _warns(await _game_rows(db_session)) == n_lines | o_line
    wide_o = {"CANARY_PGN_EVAL_UNSTAMPED_WARN_PCT": "100"}
    assert _warns(await _game_rows(db_session, wide_o)) == n_lines
    wide_n = {"CANARY_IMPOSSIBLE_GAME_WARN_PCT": "100"}
    assert _warns(await _game_rows(db_session, wide_n)) == o_line


# --------------------------------------------------------------------------------------
# Canary p: the best-move table
# --------------------------------------------------------------------------------------


async def _best_move(session: AsyncSession, game_id: int, ply: int, **values: Any) -> None:
    row = {"game_id": game_id, "ply": ply, "maia_prob": 0.3, "best_cp": 80, "second_cp": 10}
    await session.execute(insert(GameBestMove).values(**{**row, **values}))


async def test_best_move_rows_are_counted_and_never_judged(db_session: AsyncSession) -> None:
    await _users(db_session)
    stamp = await _future(db_session)
    with_rows = await _game(db_session, stamp)
    await _game(db_session, stamp)
    await _game(db_session, stamp)
    await _game(db_session, stamp, best_moves_completed_at=None)
    old = await _game(db_session, stamp, best_moves_completed_at=_LONG_AGO)
    await _game(db_session, stamp, user_id=_GUEST_ID)
    await _best_move(db_session, with_rows, 3)
    await _best_move(db_session, with_rows, 6, best_cp=None, best_mate=2)
    await _best_move(db_session, old, 3, best_cp=None)

    rows = await _game_rows(db_session)
    no_rows = _line(rows, "game_rows", _BEST_MOVES, P_NO_ROWS)
    # Guests are counted: the pass stamps their games too.
    assert (no_rows["n"], no_rows["of"], no_rows["verdict"]) == (3, 4, "info")
    assert no_rows["value"] == 75
    impossible = _line(rows, "game_rows", _BEST_MOVES, P_IMPOSSIBLE)
    assert (impossible["n"], impossible["of"], impossible["verdict"]) == (0, 2, "info")

    rows = await _game_rows(db_session, {"CANARY_WINDOW_HOURS": _CLOSED_WINDOW})
    no_rows = _line(rows, "game_rows", _BEST_MOVES, P_NO_ROWS)
    assert (no_rows["n"], no_rows["of"], no_rows["verdict"]) == (0, 0, "no games")


@pytest.mark.parametrize(
    "values",
    [
        {"best_cp": None},
        {"best_mate": 3},
        {"ply": 10},
        {"ply": 11},
        {"maia_prob": 1.5},
        {"maia_prob": -0.1},
    ],
)
async def test_a_best_move_row_that_cannot_be_is_counted(
    db_session: AsyncSession, values: dict[str, Any]
) -> None:
    await _users(db_session)
    stamp = await _future(db_session)
    game_id = await _game(db_session, stamp)
    await _best_move(db_session, game_id, 2)
    await _best_move(db_session, game_id, 9, maia_prob=1.0, second_cp=None)
    await _best_move(db_session, game_id, 4, maia_prob=0.0, best_cp=None, best_mate=-2)
    line = _line(await _game_rows(db_session), "game_rows", _BEST_MOVES, P_IMPOSSIBLE)
    assert (line["n"], line["of"]) == (0, 3)
    await _best_move(db_session, game_id, **{"ply": 5, **values})
    line = _line(await _game_rows(db_session), "game_rows", _BEST_MOVES, P_IMPOSSIBLE)
    assert (line["n"], line["of"], line["verdict"]) == (1, 4, "info")


# --------------------------------------------------------------------------------------
# Canary q: flaws at the first row of an endgame span
# --------------------------------------------------------------------------------------


async def _endgame_game(
    session: AsyncSession, stamp: datetime.datetime, classes: dict[int, int], **kwargs: Any
) -> int:
    """A 12-ply game whose row P has endgame class `classes[P]` (no class when absent)."""
    game_id = await _game(session, stamp, plies=12, **kwargs)
    user_id = kwargs.get("user_id", _USER_ID)
    for ply, endgame_class in classes.items():
        await _sql(
            session,
            "UPDATE game_positions SET endgame_class = :c, phase = 2 "
            "WHERE user_id = :u AND game_id = :g AND ply = :p",
            c=endgame_class,
            u=user_id,
            g=game_id,
            p=ply,
        )
    return game_id


def _q(rows: Rows) -> dict[str, tuple[int, int, str]]:
    return {
        check: (line["n"], line["of"], line["verdict"])
        for check in (Q_AT, Q_AFTER, Q_TWO_AFTER)
        for line in [_line(rows, "endgame_entry", "engine", check)]
    }


async def test_flaws_at_an_endgame_entry_are_counted_per_ply(db_session: AsyncSession) -> None:
    """Two spans in one game (rows 5 to 7 and 8 to 12): the entries are rows 5 and 8.
    Flaws at 5, 6, 7 and 10: at the entry 1 of 2, one ply after 1, two plies after 2."""
    await _users(db_session)
    stamp = await _future(db_session)
    classes = {5: 1, 6: 1, 7: 1, 8: 3, 9: 3, 10: 3, 11: 3, 12: 3}
    await _endgame_game(db_session, stamp, classes, flaws={5: 2, 6: 1, 7: 1, 10: 2})
    rows = await _run(db_session, only=_ENTRY)
    assert _q(rows) == {Q_AT: (1, 2, "info"), Q_AFTER: (1, 2, "info"), Q_TWO_AFTER: (2, 2, "info")}


async def test_a_flaw_before_the_entry_is_not_counted(db_session: AsyncSession) -> None:
    await _users(db_session)
    stamp = await _future(db_session)
    await _endgame_game(db_session, stamp, {6: 2, 7: 2, 8: 2}, flaws={4: 2, 5: 1, 9: 1})
    # Another game of the same user with flaws on the entry's plies, and no endgame.
    await _game(db_session, stamp, plies=12, flaws={6: 2, 7: 1, 8: 1})
    rows = await _run(db_session, only=_ENTRY)
    assert _q(rows) == {Q_AT: (0, 1, "info"), Q_AFTER: (0, 1, "info"), Q_TWO_AFTER: (0, 1, "info")}


async def test_an_endgame_from_the_first_row_is_not_an_entry(db_session: AsyncSession) -> None:
    """A game that starts inside an endgame class has no move that entered it; a class that
    comes back after a gap is a new span."""
    await _users(db_session)
    stamp = await _future(db_session)
    await _endgame_game(db_session, stamp, {0: 4, 1: 4, 2: 4, 9: 4, 10: 4}, flaws={0: 2, 9: 2})
    rows = await _run(db_session, only=_ENTRY)
    assert _q(rows) == {Q_AT: (1, 1, "info"), Q_AFTER: (0, 1, "info"), Q_TWO_AFTER: (0, 1, "info")}


async def test_an_entry_needs_two_moves_after_it(db_session: AsyncSession) -> None:
    """In a 12-ply game the last move is ply 11: an entry at ply 9 has two moves after it,
    one at ply 10 has not."""
    await _users(db_session)
    stamp = await _future(db_session)
    await _endgame_game(db_session, stamp, {10: 1, 11: 1, 12: 1}, flaws={10: 2, 11: 1})
    rows = await _run(db_session, only=_ENTRY)
    assert _q(rows)[Q_AT] == (0, 0, "no games")
    await _endgame_game(db_session, stamp, {9: 1, 10: 1, 11: 1, 12: 1}, flaws={9: 2, 11: 1})
    rows = await _run(db_session, only=_ENTRY)
    assert _q(rows) == {Q_AT: (1, 1, "info"), Q_AFTER: (0, 1, "info"), Q_TWO_AFTER: (1, 1, "info")}


async def test_canary_q_reads_normal_engine_games_of_the_window(db_session: AsyncSession) -> None:
    await _users(db_session)
    stamp = await _future(db_session)
    classes = {5: 1, 6: 1}
    await _endgame_game(db_session, stamp, classes, flaws={5: 2}, lichess_eval=True)
    await _endgame_game(db_session, stamp, classes, flaws={5: 2}, user_id=_GUEST_ID)
    await _endgame_game(db_session, stamp, classes, flaws={5: 2}, full_eval_attempts=4)
    await _endgame_game(db_session, stamp, classes, flaws={5: 2}, full_evals_completed_at=_LONG_AGO)
    rows = await _run(db_session, only=_ENTRY)
    assert _q(rows) == dict.fromkeys((Q_AT, Q_AFTER, Q_TWO_AFTER), (0, 0, "no games"))

    await _endgame_game(db_session, stamp, classes, flaws={5: 2})
    rows = await _run(db_session, only=_ENTRY)
    assert _q(rows)[Q_AT] == (1, 1, "info")
    rows = await _run(db_session, {"CANARY_NOT_BEFORE": "2200-01-01 00:00:00+00"}, only=_ENTRY)
    assert _q(rows)[Q_AT] == (0, 0, "no games")
    rows = await _run(db_session, {"CANARY_WINDOW_HOURS": _CLOSED_WINDOW}, only=_ENTRY)
    assert _q(rows)[Q_AT] == (0, 0, "no games")


# --------------------------------------------------------------------------------------
# Canary r: the blob pass has stopped
# --------------------------------------------------------------------------------------

R_STALL = "r games waiting for line blobs for more than"
R_PROGRESS = "r   not judged: games stamped in the last"
_BLOB_PASS = "blob pass"
_R_MIN_STAMPS = {"CANARY_BLOB_STALL_MIN_STAMPS": "2"}


async def _hours_ago(session: AsyncSession, hours: float) -> datetime.datetime:
    """A stamp relative to the transaction's now(), the clock the canary reads."""
    stamp = await session.scalar(
        text("SELECT now() - make_interval(secs => :s)"), {"s": hours * 3600}
    )
    assert isinstance(stamp, datetime.datetime)
    return stamp


async def _blob_waiting(
    session: AsyncSession, evals_hours_ago: float, user_id: int = _USER_ID
) -> int:
    """A game whose full evals are done and whose line blobs are not."""
    stamp = await _hours_ago(session, evals_hours_ago)
    return await _game(session, stamp, plies=2, user_id=user_id, blobs_completed_at=None)


async def _blob_stamped(session: AsyncSession, blobs_hours_ago: float) -> int:
    """A game the blob pass stamped `blobs_hours_ago` hours ago."""
    stamp = await _hours_ago(session, blobs_hours_ago + 1)
    blobs = await _hours_ago(session, blobs_hours_ago)
    return await _game(session, stamp, plies=2, blobs_completed_at=blobs)


def _r(rows: Rows) -> dict[str, tuple[int, int, str]]:
    return {
        check: (line["n"], line["of"], line["verdict"])
        for check in (R_STALL, R_PROGRESS)
        for line in [_line(rows, "game_rows", _BLOB_PASS, check)]
    }


async def test_a_blob_pass_that_stamps_nothing_warns(db_session: AsyncSession) -> None:
    """Games waiting for more than the stall window, and no stamp in it: tier 4 has stopped."""
    await _users(db_session)
    await _blob_waiting(db_session, evals_hours_ago=3)
    await _blob_waiting(db_session, evals_hours_ago=5)
    await _blob_stamped(db_session, blobs_hours_ago=3)  # stamped before the window
    rows = await _game_rows(db_session, _R_MIN_STAMPS)
    assert _r(rows) == {R_STALL: (2, 2, "WARN"), R_PROGRESS: (0, 2, "info")}
    assert _warns(rows) == {("game_rows", _check_r(rows))}


async def test_a_blob_pass_that_moves_does_not_warn_however_long_the_queue(
    db_session: AsyncSession,
) -> None:
    """The burst of 2026-12-09: many games wait for hours, the pass stamps steadily."""
    await _users(db_session)
    for hours in (3, 6, 9):
        await _blob_waiting(db_session, evals_hours_ago=hours)
    await _blob_stamped(db_session, blobs_hours_ago=1)
    rows = await _game_rows(db_session, _R_MIN_STAMPS)
    assert _r(rows)[R_STALL] == (3, 3, "WARN")  # one stamp is below the minimum of two
    await _blob_stamped(db_session, blobs_hours_ago=0.5)
    rows = await _game_rows(db_session, _R_MIN_STAMPS)
    assert _r(rows) == {R_STALL: (0, 3, "ok"), R_PROGRESS: (2, 3, "info")}
    assert not _warns(rows)


async def test_games_that_wait_less_than_the_stall_window_are_not_judged(
    db_session: AsyncSession,
) -> None:
    """A game analysed an hour ago may simply not have been drawn yet."""
    await _users(db_session)
    await _blob_waiting(db_session, evals_hours_ago=1)
    rows = await _game_rows(db_session, _R_MIN_STAMPS)
    assert _r(rows) == {R_STALL: (0, 0, "no games"), R_PROGRESS: (0, 1, "info")}


async def test_guest_games_never_count_as_waiting_for_blobs(db_session: AsyncSession) -> None:
    """The pass never draws a guest's game, so a guest's game waiting is no stall."""
    await _users(db_session)
    await _blob_waiting(db_session, evals_hours_ago=5, user_id=_GUEST_ID)
    rows = await _game_rows(db_session, _R_MIN_STAMPS)
    assert _r(rows) == {R_STALL: (0, 0, "no games"), R_PROGRESS: (0, 0, "no games")}


async def test_the_stall_window_comes_from_its_constant(db_session: AsyncSession) -> None:
    await _users(db_session)
    await _blob_waiting(db_session, evals_hours_ago=3)
    rows = await _game_rows(db_session, {**_R_MIN_STAMPS, "CANARY_BLOB_STALL_HOURS": "4"})
    assert _r(rows)[R_STALL] == (0, 0, "no games")
    assert _script_constants()["CANARY_BLOB_STALL_HOURS"] == "2"


def _check_r(rows: Rows) -> str:
    return str(_line(rows, "game_rows", _BLOB_PASS, R_STALL)["check"])


# --------------------------------------------------------------------------------------
# Canary s: the entry-eval layout before Phase 281
# --------------------------------------------------------------------------------------

_S_ENTRY = 5


async def _entry_only_game(
    session: AsyncSession,
    stamp: datetime.datetime,
    filled: dict[int, str],
    *,
    entry: int = _S_ENTRY,
) -> int:
    """A game only the entry pass reached: middlegame from `entry`, no best move, evals on
    the rows of `filled` (ply -> 'cp' or 'mate')."""
    game_id = await _never_analysed(session, stamp)
    await _set_rows(session, game_id, "true", "best_move = NULL")
    await _sql(
        session,
        "UPDATE game_positions SET phase = CASE WHEN ply >= :e THEN 1 ELSE 0 END WHERE game_id = :g",
        e=entry,
        g=game_id,
    )
    for ply, kind in filled.items():
        assignment = "eval_cp = 40" if kind == "cp" else "eval_mate = 3"
        await _set_rows(session, game_id, f"ply = {ply}", assignment)
    return game_id


async def _entry_layout(session: AsyncSession) -> dict[str, Any]:
    await session.execute(
        text("DELETE FROM games WHERE user_id <> ALL(:users)"), {"users": _USER_IDS}
    )
    rows = await _run(session, only=_ENTRY_LAYOUT)
    assert len(rows["entry_layout"]) == 1
    return rows["entry_layout"][0]


async def test_canary_s_warns_on_an_entry_eval_on_the_entry_row(db_session: AsyncSession) -> None:
    await _users(db_session)
    stamp = await _future(db_session)
    await _entry_only_game(db_session, stamp, {_S_ENTRY - 1: "cp"})
    await _entry_only_game(db_session, stamp, {_S_ENTRY - 1: "mate"})
    line = await _entry_layout(db_session)
    assert (line["n"], line["of"], line["verdict"]) == (0, 2, "ok")

    await _entry_only_game(db_session, stamp, {_S_ENTRY: "mate"})
    line = await _entry_layout(db_session)
    assert (line["n"], line["of"], line["verdict"]) == (1, 3, "WARN")


async def test_canary_s_leaves_out_a_full_pass_round_with_a_hole(db_session: AsyncSession) -> None:
    """The full pass resolved position P+1 (best move on row P+1, its eval on row P) and
    not P: row P holds an eval and row P-1 none, legitimately."""
    await _users(db_session)
    stamp = await _future(db_session)
    game_id = await _entry_only_game(db_session, stamp, {_S_ENTRY: "cp"})
    await _set_rows(db_session, game_id, f"ply = {_S_ENTRY + 1}", "best_move = 'e2e4'")
    line = await _entry_layout(db_session)
    assert (line["n"], line["verdict"]) == (0, "ok")


async def test_canary_s_reads_engine_games_without_the_full_eval_stamp_only(
    db_session: AsyncSession,
) -> None:
    await _users(db_session)
    stamp = await _future(db_session)
    stamped = await _entry_only_game(db_session, stamp, {_S_ENTRY: "cp"})
    await _set_game(db_session, stamped, full_evals_completed_at=stamp)
    lichess = await _entry_only_game(db_session, stamp, {_S_ENTRY: "cp"})
    await _set_game(db_session, lichess, lichess_evals_at=stamp, platform="lichess")
    await _entry_only_game(db_session, stamp, {0: "cp"}, entry=0)
    line = await _entry_layout(db_session)
    assert (line["n"], line["of"], line["verdict"]) == (0, 0, "no games")


def test_canary_s_threshold_comes_from_its_constant() -> None:
    assert _script_constants()["CANARY_OLD_ENTRY_LAYOUT_WARN_COUNT"] == "0"
