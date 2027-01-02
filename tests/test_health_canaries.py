"""Seeded-row tests of the data canaries in bin/health_canaries.sql (Phase 272).

The canaries are read-only SQL that the daily health check runs on prod. A canary that is
wrong is silent, so each one is proven here against rows that are seeded to be healthy and
then broken in exactly one way:

- the SQL is taken from the file itself, with the named constants of bin/health_check.sh
  (thresholds as they are, floors lowered so a handful of rows is judged);
- every run happens inside a READ ONLY sub-transaction, so a statement that writes fails
  the test (the health check's own guard is `default_transaction_read_only=on`);
- everything is seeded in the rolled-back `db_session`, with timestamps ten years ahead and
  a window that starts just before them, so rows left by other tests are never in a
  population.
"""

from __future__ import annotations

import datetime
import itertools
import re
import string
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.opening_position_eval import OpeningPositionEval
from app.models.user import User
from scripts.check_pv_line_packing import load_migration

_REPO = Path(__file__).resolve().parents[1]
_CANARY_SQL = _REPO / "bin" / "health_canaries.sql"
_HEALTH_CHECK = _REPO / "bin" / "health_check.sh"

_USER_ID = 997201
_GUEST_ID = 997202
_USER_IDS = [_USER_ID, _GUEST_ID]

# Seeded rows are stamped this far ahead, and the windows open one day before that stamp.
_FUTURE_DAYS = 3650
_WINDOW_HOURS = str(-(_FUTURE_DAYS - 1) * 24)
_FLOORS = (
    "CANARY_MIN_FLAW_ROWS",
    "CANARY_MIN_GAMES",
    "CANARY_MIN_EVAL_ROWS",
    "CANARY_MIN_RESULT_GAMES",
    "CANARY_CACHE_MIN_ROWS",
    "CANARY_IMPORT_MIN_GAMES",
)
# The "older" sample of canaries k, l and m takes the games whose id equals the day number
# modulo CANARY_SAMPLE_MODULUS, whatever their stamps. With this modulus the only id that
# qualifies is the day number itself, and `_run` takes the rows of OTHER tests with that id
# out of the population. A module that runs that block must give its own old-stamped games
# an explicit id (tests/test_health_canaries_consistency.py does, and passes its own
# modulus for the games it wants sampled).
_NO_SAMPLE_MODULUS = "2147483629"
_TEST_OVERRIDES: dict[str, str] = {
    "CANARY_WINDOW_HOURS": _WINDOW_HOURS,
    "CANARY_LICHESS_WINDOW_HOURS": _WINDOW_HOURS,
    "CANARY_NOT_BEFORE": "1970-01-01 00:00:00+00",
    "CANARY_SAMPLE_MODULUS": _NO_SAMPLE_MODULUS,
    **{name: "1" for name in _FLOORS},
}

# Block keys by the start of the block's echo label.
_BLOCK_KEYS: dict[str, str] = {
    "[canary a": "a",
    "[canary b": "b",
    "[canary c": "c",
    "[canaries e": "positions",
    "[canaries d": "flaws",
    "[canaries k": "consistency",
    "[canaries n": "game_rows",
    "[canary q": "endgame_entry",
    "[canary s": "entry_layout",
    "[canaries g": "cache",
    "[canaries h": "imports",
}
_QUIET_VERDICTS = {"ok", "info", "low n", "no games"}
# The baseline of this module places flaws by hand, on evals that do not imply them, which
# is exactly what canary k reports. That block is run from its own module
# (tests/test_health_canaries_consistency.py), on games classified by the real classifier.
# The game-row block and canary s read EVERY game of the database, also the rows other
# modules left behind: they are run from tests/test_health_canaries_game_rows.py, which takes
# those rows out of its rolled-back session first.
_OWN_MODULE_BLOCKS = frozenset({"consistency", "game_rows", "entry_layout"})

_LINE = "e2e4 e7e5 g1f3 b8c6"
_SHORT_LINE = "e2e4"
_BLOB = [{"b": 10, "bm": None, "s": 0, "sm": None, "su": "d2d4"}]
_PGN_WITH_MOVES = '[Event "Live Chess"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0'
_PGN_WITHOUT_MOVES = '[Event "Live Chess"]\n[Result "0-1"]\n\n0-1'

_GAME_SEQ = itertools.count(1)

Rows = dict[str, list[dict[str, Any]]]
LineKey = tuple[str, str, str]

_D_FREE = "d short lines (<= 2 plies) among lines that can be longer"
_D_END = "d short lines (<= 2 plies) on the last three rows"


# --------------------------------------------------------------------------------------
# Loading and running the canary file
# --------------------------------------------------------------------------------------


def _script_constants() -> dict[str, str]:
    """The CANARY_* constants at the top of bin/health_check.sh, as written there."""
    constants: dict[str, str] = {}
    for line in _HEALTH_CHECK.read_text().splitlines():
        match = re.fullmatch(r"(CANARY_[A-Z0-9_]+)=(.+)", line)
        if match is None:
            continue
        name, value = match.group(1), match.group(2)
        # The one constant that can be overridden from the environment: NAME="${NAME:-default}".
        default = re.fullmatch(r'"\$\{' + name + r':-(.+)\}"', value)
        constants[name] = default.group(1) if default else value
    return constants


def _blocks(overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Split the canary file into {block key: SQL}, constants substituted."""
    values = {**_script_constants(), **_TEST_OVERRIDES, **(overrides or {})}
    blocks: dict[str, str] = {}
    for part in re.split(r"^\\echo ", _CANARY_SQL.read_text(), flags=re.M)[1:]:
        label, _, sql = part.partition("\n")
        key = next(k for prefix, k in _BLOCK_KEYS.items() if label.startswith(prefix))
        assert key not in blocks, f"two blocks map to {key}"
        blocks[key] = string.Template(sql).substitute(values)
    return blocks


async def _run(
    session: AsyncSession,
    overrides: dict[str, str] | None = None,
    only: frozenset[str] | None = None,
) -> Rows:
    """Run the canary statements in a READ ONLY sub-transaction and return their rows.

    Without `only`, every block except the ones in `_OWN_MODULE_BLOCKS` is run.
    """
    # A game another test committed under the id that equals today's day number would be in
    # the "older" sample at any modulus. Inside this rolled-back session it is un-stamped.
    await session.execute(
        text(
            "UPDATE games SET full_evals_completed_at = NULL "
            "WHERE id = current_date - date '2026-01-01' AND user_id <> ALL(:users)"
        ),
        {"users": _USER_IDS},
    )
    out: Rows = {}
    async with session.begin_nested():
        await session.execute(text("SET TRANSACTION READ ONLY"))
        conn = await session.connection()
        for key, sql in _blocks(overrides).items():
            if key not in only if only is not None else key in _OWN_MODULE_BLOCKS:
                continue
            result = await conn.exec_driver_sql(sql)
            out[key] = [dict(row) for row in result.mappings()]
    return out


def _verdicts(rows: Rows) -> dict[LineKey, str]:
    """{(block, population or platform, check): verdict} for every printed line."""
    out: dict[LineKey, str] = {}
    for block, lines in rows.items():
        for line in lines:
            population = str(next(iter(line.values())))
            out[(block, population, str(line.get("check", "")))] = str(line["verdict"])
    return out


def _warns(rows: Rows) -> set[tuple[str, str]]:
    """{(block, check)} of every line that reads WARN (the population is dropped)."""
    return {(block, check) for (block, _, check), v in _verdicts(rows).items() if v == "WARN"}


def _line(rows: Rows, block: str, population: str, check_prefix: str) -> dict[str, Any]:
    """The one line of `block` for `population` whose check starts with `check_prefix`."""
    found = [
        line
        for line in rows[block]
        if str(next(iter(line.values()))) == population
        and str(line.get("check", "")).startswith(check_prefix)
    ]
    assert len(found) == 1, f"{block}/{population}/{check_prefix!r}: {len(found)} lines"
    return found[0]


def _check_name(rows: Rows, block: str, check_prefix: str) -> str:
    """Full text of the check in `block` that starts with `check_prefix`."""
    names = {str(line["check"]) for line in rows[block] if line["check"].startswith(check_prefix)}
    assert len(names) == 1, f"{block}/{check_prefix!r}: {names}"
    return names.pop()


# --------------------------------------------------------------------------------------
# Seeding
# --------------------------------------------------------------------------------------


async def _future(session: AsyncSession) -> datetime.datetime:
    stamp = await session.scalar(
        text("SELECT now() + make_interval(days => :days)"), {"days": _FUTURE_DAYS}
    )
    assert isinstance(stamp, datetime.datetime)
    return stamp


async def _users(session: AsyncSession) -> None:
    for user_id, is_guest in ((_USER_ID, False), (_GUEST_ID, True)):
        existing = await session.get(User, user_id)
        if existing is None:
            session.add(
                User(
                    id=user_id,
                    email=f"canary-{user_id}@example.com",
                    hashed_password="fakehash",
                    is_guest=is_guest,
                )
            )
        else:
            # A row another module committed with the other role would turn the guest
            # exclusion upside down without any test noticing.
            assert existing.is_guest is is_guest, f"user {user_id} exists with the other role"
    await session.flush()


async def _game(
    session: AsyncSession,
    stamp: datetime.datetime,
    *,
    plies: int | None = 10,
    flaws: dict[int, int] | None = None,
    result: str = "1-0",
    termination: str = "resignation",
    eval_shift: int = 0,
    mate_before_last: int | None = None,
    lichess_eval: bool = False,
    has_ratings: bool = True,
    user_id: int = _USER_ID,
    **columns: Any,
) -> int:
    """Insert one consistent, fully analysed game and return its id.

    `plies` moves give rows 0..plies; the last row is the final position (no move, no best
    move, no eval). Row P holds the eval after move P: +10 after White's moves, +60 after
    Black's (plus `eval_shift`), so the mover loses 25cp a move on average. With
    `mate_before_last` the row before the final-position eval holds that mate score and the
    final-position eval is NULL (a game that ended in checkmate). `flaws` maps a ply to its
    severity (1 mistake, 2 blunder): each flaw gets a stored line on its own row and on the
    next one, both blobs, both tactic tags and its Maia and material values.
    """
    flaws = flaws or {}
    is_white = {ply: ply % 2 == 0 for ply in flaws}
    counts = {
        f"{colour}_{name}": sum(
            1 for ply, sev in flaws.items() if sev == severity and is_white[ply] is white
        )
        for colour, white in (("white", True), ("black", False))
        for name, severity in (("mistakes", 1), ("blunders", 2))
    }
    has_moves = plies is not None
    values: dict[str, Any] = {
        "user_id": user_id,
        "platform": "lichess" if lichess_eval else "chess.com",
        "platform_game_id": f"canary-{next(_GAME_SEQ)}",
        "pgn": _PGN_WITH_MOVES if has_moves else _PGN_WITHOUT_MOVES,
        "result": result,
        "user_color": "white",
        "termination": termination,
        "time_control_str": "600",
        "time_control_bucket": "rapid",
        "rated": True,
        "is_computer_game": not has_ratings,
        "white_rating": 1500 if has_ratings else None,
        "black_rating": 1500,
        "opening_eco": "C20" if has_moves else None,
        "ply_count": plies,
        "played_at": stamp,
        "imported_at": stamp,
        "evals_completed_at": stamp,
        "full_evals_completed_at": stamp,
        "full_pv_completed_at": stamp,
        "lichess_evals_at": stamp if lichess_eval else None,
        "best_moves_completed_at": stamp,
        "maia_flaws_completed_at": stamp,
        "facepalm_spread_completed_at": stamp,
        "facepalm_line_completed_at": stamp,
        "facepalm_pre_completed_at": stamp,
        "facepalm_reply_completed_at": stamp,
        "blobs_completed_at": stamp,
        **(counts if has_moves else {}),
        **(
            {
                f"{c}_{m}": v
                for c in ("white", "black")
                for m, v in (("accuracy", 80.0), ("acpl", 40))
            }
            if has_moves
            else {}
        ),
        **({"white_inaccuracies": 0, "black_inaccuracies": 0} if has_moves else {}),
        **columns,
    }
    game_id = await session.scalar(insert(Game).values(**values).returning(Game.id))
    assert isinstance(game_id, int)
    if plies is None:
        return game_id

    line_rows = {ply for flaw_ply in flaws for ply in (flaw_ply, flaw_ply + 1)}
    positions: list[dict[str, Any]] = []
    for ply in range(plies + 1):
        last = ply == plies
        eval_cp: int | None = None if last else (10 if ply % 2 == 0 else 60) + eval_shift
        eval_mate: int | None = None
        if mate_before_last is not None and ply == plies - 2:
            eval_cp, eval_mate = None, mate_before_last
        if mate_before_last is not None and ply == plies - 1:
            eval_cp = None
        positions.append(
            {
                "game_id": game_id,
                "user_id": user_id,
                "ply": ply,
                "full_hash": game_id * 1000 + ply,
                "white_hash": 1,
                "black_hash": 2,
                "move_san": None if last else "e4",
                "clock_seconds": None if last else 300.0,
                "phase": 0,
                "eval_cp": eval_cp,
                "eval_mate": eval_mate,
                "best_move": None if last else "e2e4",
                "pv": _LINE if ply in line_rows else None,
            }
        )
    await session.execute(insert(GamePosition), positions)

    for ply, severity in flaws.items():
        blunder = severity == 2
        flaw: dict[str, Any] = {
            "user_id": user_id,
            "game_id": game_id,
            "ply": ply,
            "severity": severity,
            "tempo": 2,
            "phase": 0,
            "is_miss": False,
            "is_lucky": False,
            "is_reversed": False,
            "is_squandered": False,
            "fen": "8/8/8/8/8/8/8/8",
            "allowed_tactic_motif": 1,
            "allowed_tactic_confidence": 90,
            "allowed_tactic_depth": 0,
            "missed_tactic_motif": 1,
            "missed_tactic_confidence": 90,
            "missed_tactic_depth": 0,
            "allowed_pv_lines": _BLOB,
            "missed_pv_lines": _BLOB,
        }
        if has_ratings:
            flaw["maia_played_prob"] = 0.2
        if has_ratings and blunder:
            flaw |= {
                "maia_reply_spread": 2.0,
                "maia_best_prob": 0.5,
                "maia_pre_spread": 3.0,
                "maia_best_reply_prob": 0.4,
            }
        if blunder:
            flaw |= {"material_loss": 1.0, "material_missed": 0.0}
        # Core insert, absent keys stay SQL NULL (a Python None would be stored as a JSON null).
        await session.execute(insert(GameFlaw).values(**flaw))
    return game_id


async def _cache_rows(session: AsyncSession, stamp: datetime.datetime, count: int = 5) -> None:
    await session.execute(
        insert(OpeningPositionEval),
        [
            {
                "full_hash": 9_972_010_000 + i,
                "eval_cp": 20,
                "best_move": "e2e4",
                "pv": _LINE,
                "confirmed": True,
                "n_sources": 2,
                "disagreements": 0,
                "written_at": stamp,
                "confirmed_at": stamp,
            }
            for i in range(count)
        ],
    )


class Seeded:
    """Ids of the healthy baseline, for the mutations."""

    def __init__(self) -> None:
        self.plain: int = 0  # 10 plies, 1-0 by resignation, flaws at ply 2 (White) and 5 (Black)
        self.plain_two: int = 0
        self.mated_black: int = 0  # 9 plies, White mates; Black's blunder at ply 7
        self.mated_white: int = 0  # 10 plies, Black mates; White's blunder at ply 8
        self.last_move_flaw: int = 0  # 10 plies, flaw at ply 9, the game's last move
        self.last_move_flaw_white: int = 0  # 9 plies, flaw at ply 8, the game's last move
        self.unrated: int = 0  # computer opponent, no rating: no Maia values due
        self.no_moves: int = 0  # aborted game: no positions, NULL count columns
        self.lichess_eval: int = 0  # evals from lichess: the second population
        self.guest: int = 0  # a guest's game: in the import canary only


async def _seed_healthy(session: AsyncSession) -> Seeded:
    """A baseline every canary reads as healthy, with the four benign cases in it.

    Benign cases (CONTEXT, "Known benign cases"): a stored line without a best move on the
    final-position row when the last move was a flaw (`last_move_flaw`); NULL count columns
    on a game without moves (`no_moves`); NULL Maia columns in a game without a rating
    (`unrated`); a NULL eval on the final position after checkmate (`mated_*`).
    Flaws are balanced between White and Black (5 each among the engine games).
    """
    await _users(session)
    stamp = await _future(session)
    s = Seeded()
    s.plain = await _game(session, stamp, flaws={2: 2, 5: 1})
    s.plain_two = await _game(session, stamp, flaws={2: 2, 5: 1})
    s.mated_black = await _game(
        session, stamp, plies=9, flaws={7: 2}, termination="checkmate", mate_before_last=1
    )
    s.mated_white = await _game(
        session,
        stamp,
        flaws={8: 2},
        result="0-1",
        termination="checkmate",
        mate_before_last=-1,
    )
    s.last_move_flaw = await _game(session, stamp, flaws={9: 1})
    s.last_move_flaw_white = await _game(
        session, stamp, plies=9, flaws={8: 1}, result="0-1", eval_shift=-100
    )
    s.unrated = await _game(
        session, stamp, flaws={2: 2, 5: 1}, has_ratings=False, platform="lichess"
    )
    s.no_moves = await _game(session, stamp, plies=None, result="0-1", termination="abandoned")
    s.lichess_eval = await _game(session, stamp, flaws={2: 2, 5: 1}, lichess_eval=True)
    s.guest = await _game(session, stamp, flaws={2: 2, 5: 1}, user_id=_GUEST_ID)
    # The refutation of a move that allows mate in 1 is one ply long.
    for game_id, row in ((s.mated_black, 8), (s.mated_white, 9)):
        await _sql(
            session,
            "UPDATE game_positions SET pv = :pv WHERE game_id = :g AND ply = :p",
            pv=_SHORT_LINE,
            g=game_id,
            p=row,
        )
    await _cache_rows(session, stamp)
    await session.flush()
    return s


async def _sql(session: AsyncSession, statement: str, **params: Any) -> None:
    await session.execute(text(statement), params)


# --------------------------------------------------------------------------------------
# The file itself
# --------------------------------------------------------------------------------------


def test_placeholders_and_constants_are_the_same_set() -> None:
    """A placeholder without a constant aborts the health check's heredoc; a constant
    without a placeholder is a threshold that judges nothing."""
    placeholders = set(re.findall(r"\$\{(CANARY_[A-Z0-9_]+)\}", _CANARY_SQL.read_text()))
    constants = _script_constants()
    assert placeholders == set(constants)
    numeric = {name: value for name, value in constants.items() if name != "CANARY_NOT_BEFORE"}
    bad = {n: v for n, v in numeric.items() if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", v)}
    assert not bad, f"constants that are not plain numbers: {bad}"


def test_canary_file_is_safe_inside_the_health_check_heredoc() -> None:
    """The file is pasted into an unquoted shell heredoc that feeds psql: a stray dollar,
    a backtick, a second meta-command or a line `SQL` would break the whole section."""
    content = _CANARY_SQL.read_text()
    assert "`" not in content
    assert not re.findall(r"\$(?!\{CANARY_[A-Z0-9_]+\})", content), "dollar outside a placeholder"
    assert "SQL" not in [line.strip() for line in content.splitlines()]
    meta = [line for line in content.splitlines() if line.startswith("\\")]
    assert meta and all(line.startswith("\\echo [") for line in meta)
    backslashes = [
        line for line in content.splitlines() if "\\" in line and not line.startswith("\\echo ")
    ]
    assert backslashes == ["         g.pgn ~ '(^|\\n)[0-9]+\\.' AS pgn_has_moves,"]
    # Without a final newline the heredoc's end line would be glued to the last statement,
    # and a quote in an echo label is an unterminated string for psql.
    assert content.endswith(";\n")
    assert not [line for line in meta if "'" in line or '"' in line]
    blocks = _blocks()
    assert list(blocks) == [
        "a",
        "b",
        "c",
        "positions",
        "flaws",
        "consistency",
        "game_rows",
        "endgame_entry",
        "entry_layout",
        "cache",
        "imports",
    ]
    for key, sql in blocks.items():
        code = "\n".join(ln for ln in sql.splitlines() if not ln.lstrip().startswith("--"))
        assert code.count(";") == 1 and code.rstrip().endswith(";"), f"{key}: not one statement"
        assert re.match(r"\s*WITH\b", code), f"{key}: does not start with WITH"
        assert not re.search(
            r"\b(INSERT|UPDATE|DELETE|MERGE|CREATE|ALTER|DROP|TRUNCATE|COPY|GRANT|CALL|DO|INTO)\b",
            code,
        ), f"{key}: a keyword that can write"


def test_health_check_passes_every_canary_constant_to_the_server() -> None:
    """The script hands every CANARY_* variable to the remote shell by a loop and runs the
    file inside the read-only psql call."""
    script = _HEALTH_CHECK.read_text()
    assert "for name in $(compgen -v CANARY_); do" in script
    assert "cat bin/health_canaries.sql" in script
    psql = script.index('PGOPTIONS="-c default_transaction_read_only=on" psql')
    assert psql < script.index("cat bin/health_canaries.sql")
    assert script.count("default_transaction_read_only=on") == 1


async def test_a_writing_statement_fails_in_the_canary_run_mode(db_session: AsyncSession) -> None:
    """The guard `_run` relies on is real: a write inside the READ ONLY sub-transaction
    raises, and the session is writable again afterwards."""
    await _users(db_session)
    with pytest.raises(DBAPIError, match="read-only transaction"):
        async with db_session.begin_nested():
            await db_session.execute(text("SET TRANSACTION READ ONLY"))
            await _sql(db_session, "UPDATE users SET is_active = true WHERE id = :u", u=_USER_ID)
    await _sql(db_session, "UPDATE users SET is_active = true WHERE id = :u", u=_USER_ID)


# --------------------------------------------------------------------------------------
# Quiet cases (claim 3, AC-10)
# --------------------------------------------------------------------------------------


async def test_empty_window_prints_quiet_lines(db_session: AsyncSession) -> None:
    """No game in any window: no error, no WARN, and the lines are still there."""
    rows = await _run(db_session)
    assert set(_verdicts(rows).values()) <= _QUIET_VERDICTS
    assert {line["verdict"] for line in rows["positions"]} == {"no games"}
    assert {line["games"] for line in rows["positions"]} == {"engine"}
    assert {line["verdict"] for line in rows["flaws"]} == {"no games"}
    assert [(line["platform"], line["verdict"]) for line in rows["imports"]] == [
        ("chess.com", "no games"),
        ("lichess", "no games"),
    ]
    assert "WARN" not in {line["verdict"] for line in rows["cache"]}


async def test_games_without_flaws_print_zero_denominators_without_a_verdict(
    db_session: AsyncSession,
) -> None:
    """A zero denominator is a quiet line: no division error, no WARN."""
    await _users(db_session)
    await _game(db_session, await _future(db_session))
    rows = await _run(db_session)
    assert not _warns(rows)
    short = _line(rows, "flaws", "engine", _D_FREE)
    assert (short["n"], short["of"], short["value"], short["verdict"]) == (0, 0, None, "low n")
    counts = _line(rows, "flaws", "engine", "f games whose mistake")
    assert (counts["n"], counts["of"], counts["verdict"]) == (0, 1, "ok")


async def test_healthy_baseline_reads_ok_and_the_benign_cases_flag_nothing(
    db_session: AsyncSession,
) -> None:
    """AC-10 in miniature: every line of a healthy day is quiet, with the benign cases in it."""
    s = await _seed_healthy(db_session)
    rows = await _run(db_session)
    assert not _warns(rows), _warns(rows)

    # The populations: 8 engine games (the guest's is out), 1 lichess-eval game.
    assert _line(rows, "flaws", "engine", "f   not judged: games without moves")["of"] == 8
    assert _line(rows, "flaws", "lichess-eval", "f   not judged: games without moves")["of"] == 1
    assert not [line for line in rows["flaws"] if line["games"] == "attempt cap"]

    # Benign 1: the final-position row of a game whose last move was a flaw holds a line
    # and no best move. Canary a does not count it, and no line is missing.
    last_row = await db_session.execute(
        text("SELECT best_move, pv FROM game_positions WHERE game_id = :g AND ply = 10"),
        {"g": s.last_move_flaw},
    )
    assert last_row.one() == (None, _LINE)
    assert rows["a"][0]["null_best_move"] == 0
    assert _line(rows, "flaws", "engine", "i flaws without a stored line after")["n"] == 0
    # Benign 2: the game without moves has NULL count columns and is not judged.
    assert _line(rows, "flaws", "engine", "f   not judged: games without moves")["n"] == 1
    assert _line(rows, "flaws", "engine", "f games with moves whose count columns")["n"] == 0
    # Benign 3: the unrated game's flaws have no Maia values and are outside the Maia lines.
    assert _line(rows, "flaws", "engine", "i   not judged: flaws in games without")["n"] == 2
    maia = _line(rows, "flaws", "engine", "i maia_played_prob NULL")
    assert (maia["n"], maia["of"], maia["verdict"]) == (0, 8, "ok")
    # Benign 4: the final-position eval is NULL after the two checkmates, and not judged.
    final = _line(rows, "positions", "engine", "e   not judged: final-position eval missing")
    assert (final["n"], final["of"], final["verdict"]) == (2, 7, "info")
    assert _line(rows, "positions", "engine", "e rows before the final position")["n"] == 0

    # The mirror quantities of the seed.
    gap = _line(rows, "positions", "engine", "j.1 mean eval after Black's moves minus")
    assert 40 < gap["value"] < 60 and gap["verdict"] == "ok"
    white = _line(rows, "flaws", "engine", "j.2 flaws by White")
    assert (white["n"], white["of"], white["verdict"]) == (5, 10, "ok")
    resign = _line(rows, "positions", "engine", "j.3 resignations")
    assert (resign["n"], resign["of"]) == (5, 5)
    mates = _line(rows, "positions", "engine", "j.3 checkmates")
    assert (mates["n"], mates["of"]) == (2, 2)

    # The two short lines of the baseline are the refutations of the moves that allowed
    # mate in 1: excused, and counted where they are excused. 20 flaw lines in all.
    mate1 = _line(rows, "flaws", "engine", "d   not judged: short lines from a mate-in-1")
    assert (mate1["n"], mate1["of"]) == (2, 2)
    at_end = _line(rows, "flaws", "engine", _D_END)
    assert (at_end["n"], at_end["of"]) == (0, 6)
    short = _line(rows, "flaws", "engine", _D_FREE)
    assert (short["n"], short["of"], short["verdict"]) == (0, 12, "ok")

    # One line per platform, guests included in the imports (8 chess.com games, 2 lichess).
    assert [(line["platform"], line["games"], line["verdict"]) for line in rows["imports"]] == [
        ("chess.com", 8, "ok"),
        ("lichess", 2, "ok"),
    ]
    chesscom = rows["imports"][0]
    assert (chesscom["no_moves"], chesscom["positions"], chesscom["warn_on"]) == (1, "0/7", "")


# --------------------------------------------------------------------------------------
# Phase 271 AC-19: canaries a, b and c, a seeded bad row turns its line to WARN
# --------------------------------------------------------------------------------------


async def test_canary_a_warns_on_a_non_last_row_without_a_best_move(
    db_session: AsyncSession,
) -> None:
    """A position the lease skipped has no best move on its row (Phase 271, D-11)."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET best_move = NULL WHERE game_id = :g AND ply = 3",
        g=s.plain,
    )
    rows = await _run(db_session, only=frozenset({"a"}))
    assert _warns(rows) == {("a", "")}
    assert rows["a"][0]["null_best_move"] == 1


async def test_flaw_line_canaries_read_both_storage_formats(db_session: AsyncSession) -> None:
    """The file runs from the local main against prod, so it has to read the JSONB lines of the
    release before Phase 290 as well as the packed ones, with the same counts (290 AC-10)."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_flaws SET missed_pv_lines = '{}' WHERE game_id = :g AND ply = 2",
        g=s.plain,
    )
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = NULL WHERE game_id = :g AND ply = 2",
        g=s.plain,
    )
    await _sql(
        db_session,
        "UPDATE game_flaws SET allowed_pv_lines = NULL WHERE game_id = :g AND ply <> 2",
        g=s.plain,
    )
    blocks = frozenset({"b", "flaws"})
    packed = await _run(db_session, only=blocks)
    assert _warns(packed) != set()

    migration = load_migration()
    conn = await db_session.connection()
    await conn.exec_driver_sql(migration.UNPACK_FUNCTION_SQL)
    await conn.exec_driver_sql(migration.ALTER_TO_JSONB_SQL)
    assert await _run(db_session, only=blocks) == packed

    # Only JSONB can hold a JSON null, so the file keeps looking for it until prod is converted.
    await conn.exec_driver_sql("UPDATE game_flaws SET allowed_pv_lines = NULL")
    sql_null = await _run(db_session, only=blocks)
    assert sql_null != packed
    await conn.exec_driver_sql("UPDATE game_flaws SET allowed_pv_lines = 'null'::jsonb")
    assert await _run(db_session, only=blocks) == sql_null


async def test_canary_b_warns_on_an_empty_line_whose_node0_has_no_pv(
    db_session: AsyncSession,
) -> None:
    """A `[]` line on a searchable node 0 that was never searched (Phase 271, D-12)."""
    s = await _seed_healthy(db_session)
    before = await _run(db_session, only=frozenset({"b"}))
    assert _warns(before) == set()
    await _sql(
        db_session,
        "UPDATE game_flaws SET missed_pv_lines = '{}' WHERE game_id = :g AND ply = 2",
        g=s.plain,
    )
    await _sql(
        db_session, "UPDATE game_positions SET pv = NULL WHERE game_id = :g AND ply = 2", g=s.plain
    )
    rows = await _run(db_session, only=frozenset({"b"}))
    assert _warns(rows) == {("b", "")}
    assert rows["b"][0]["empty_without_pv"] == 1


async def test_canary_c_warns_when_the_entry_move_loses_its_flaws(
    db_session: AsyncSession,
) -> None:
    """Flaws booked one ply away from the middlegame entry (Phase 271 defect 2).

    The baseline games have flaws at plies 2 and 5. A middlegame from ply 5 puts the
    flaw on the entry move (healthy); from ply 3 the entry has none and the ply before
    it has one, which is the shape the lease skip left behind.
    """
    s = await _seed_healthy(db_session)
    floor = {"CANARY_MIN_ENTRY_GAMES": "1"}
    for entry, verdict in ((5, "ok"), (3, "WARN")):
        await _sql(
            db_session,
            "UPDATE game_positions SET phase = CASE WHEN ply >= :e THEN 1 ELSE 0 END "
            "WHERE game_id IN (:g1, :g2)",
            e=entry,
            g1=s.plain,
            g2=s.plain_two,
        )
        rows = await _run(db_session, overrides=floor, only=frozenset({"c"}))
        line = rows["c"][0]
        assert (line["games"], line["verdict"]) == (2, verdict), (entry, line)


# --------------------------------------------------------------------------------------
# AC-3: canary d, short lines
# --------------------------------------------------------------------------------------


async def test_short_line_on_an_ordinary_row_warns(db_session: AsyncSession) -> None:
    s = await _seed_healthy(db_session)
    before = await _run(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = :pv WHERE game_id = :g AND ply = 3",
        pv=_SHORT_LINE,
        g=s.plain,
    )
    rows = await _run(db_session)
    assert _warns(rows) == {("flaws", _check_name(rows, "flaws", _D_FREE))}
    short = _line(rows, "flaws", "engine", _D_FREE)
    assert short["n"] == 1 and short["of"] == _line(before, "flaws", "engine", _D_FREE)["of"]
    assert _line(rows, "flaws", "lichess-eval", _D_FREE)["verdict"] == "ok"


async def test_short_line_from_a_mate_in_one_position_does_not_warn(
    db_session: AsyncSession,
) -> None:
    """The line on row 3 starts at position 3, whose eval is on row 2."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = CASE ply WHEN 3 THEN :pv ELSE pv END,"
        " eval_mate = CASE ply WHEN 2 THEN -1 ELSE eval_mate END,"
        " eval_cp = CASE ply WHEN 2 THEN NULL ELSE eval_cp END"
        " WHERE game_id = :g AND ply IN (2, 3)",
        pv=_SHORT_LINE,
        g=s.plain,
    )
    rows = await _run(db_session)
    assert not _warns(rows)
    assert _line(rows, "flaws", "engine", _D_FREE)["n"] == 0
    mate1 = _line(rows, "flaws", "engine", "d   not judged: short lines from a mate-in-1")
    assert (mate1["n"], mate1["of"]) == (3, 3)


async def test_short_line_from_a_longer_mate_is_not_excused(db_session: AsyncSession) -> None:
    """Claim 2: the mate carve-out covers only positions where a line cannot be longer."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = CASE ply WHEN 3 THEN :pv ELSE pv END,"
        " eval_mate = CASE ply WHEN 2 THEN 3 ELSE eval_mate END,"
        " eval_cp = CASE ply WHEN 2 THEN NULL ELSE eval_cp END"
        " WHERE game_id = :g AND ply IN (2, 3)",
        pv=_SHORT_LINE,
        g=s.plain,
    )
    rows = await _run(db_session)
    assert _warns(rows) == {("flaws", _check_name(rows, "flaws", _D_FREE))}


async def test_short_line_on_the_last_rows_warns_on_its_own_line(db_session: AsyncSession) -> None:
    """Lines that start on the game's last three rows are a stratum of their own, judged
    with a wider threshold: a short one there never moves the main line."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = :pv WHERE game_id = :g AND ply = 10",
        pv=_SHORT_LINE,
        g=s.last_move_flaw,
    )
    rows = await _run(db_session)
    assert _warns(rows) == {("flaws", _check_name(rows, "flaws", _D_END))}
    at_end = _line(rows, "flaws", "engine", _D_END)
    assert (at_end["n"], at_end["of"]) == (1, 6)
    assert _line(rows, "flaws", "engine", _D_FREE)["n"] == 0


@pytest.mark.parametrize(("flaw_ply", "stratum"), [(6, _D_FREE), (7, _D_END)])
async def test_the_last_three_rows_start_at_ply_count_minus_two(
    db_session: AsyncSession, flaw_ply: int, stratum: str
) -> None:
    """In a 10-ply game the refutation of a flaw at ply 6 starts on row 7 (an ordinary
    row), that of a flaw at ply 7 on row 8 (one of the last three)."""
    await _seed_healthy(db_session)
    game_id = await _game(db_session, await _future(db_session), flaws={flaw_ply: 2})
    before = _line(await _run(db_session), "flaws", "engine", stratum)
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = :pv WHERE game_id = :g AND ply = :p",
        pv=_SHORT_LINE,
        g=game_id,
        p=flaw_ply + 1,
    )
    rows = await _run(db_session)
    after = _line(rows, "flaws", "engine", stratum)
    assert (after["n"], after["of"], after["verdict"]) == (before["n"] + 1, before["of"], "WARN")
    other = _D_END if stratum == _D_FREE else _D_FREE
    assert _line(rows, "flaws", "engine", other)["n"] == 0


@pytest.mark.parametrize(("mate_row", "excused"), [(4, True), (3, False)])
async def test_the_mate_check_of_a_missed_line_reads_the_row_before_it(
    db_session: AsyncSession, mate_row: int, excused: bool
) -> None:
    """The missed line of the flaw at ply 5 is on row 5 and starts at position 5, whose
    eval is on row 4. A mate score one row further back says nothing about it."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = CASE ply WHEN 5 THEN :pv ELSE pv END,"
        " eval_mate = CASE ply WHEN :m THEN 1 ELSE eval_mate END,"
        " eval_cp = CASE ply WHEN :m THEN NULL ELSE eval_cp END"
        " WHERE game_id = :g AND ply IN (3, 4, 5)",
        pv=_SHORT_LINE,
        m=mate_row,
        g=s.plain,
    )
    rows = await _run(db_session)
    assert _line(rows, "flaws", "engine", _D_FREE)["n"] == (0 if excused else 1)
    mate1 = _line(rows, "flaws", "engine", "d   not judged: short lines from a mate-in-1")
    assert mate1["n"] == (3 if excused else 2)


async def test_short_line_in_a_lichess_eval_game_warns_on_its_own_line(
    db_session: AsyncSession,
) -> None:
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = :pv WHERE game_id = :g AND ply = 3",
        pv=_SHORT_LINE,
        g=s.lichess_eval,
    )
    rows = await _run(db_session)
    assert _line(rows, "flaws", "lichess-eval", _D_FREE)["verdict"] == "WARN"
    assert _line(rows, "flaws", "engine", _D_FREE)["verdict"] == "ok"


# --------------------------------------------------------------------------------------
# AC-4: canary e, missing evals
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("ply", [4, 8])
async def test_missing_eval_on_a_mid_game_row_warns(db_session: AsyncSession, ply: int) -> None:
    """Row 8 of a 10-ply game is the last searchable row: it holds the eval before the last move."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = NULL WHERE game_id = :g AND ply = :p",
        g=s.plain,
        p=ply,
    )
    rows = await _run(db_session)
    assert ("positions", "e rows before the final position without an eval") in _warns(rows)
    assert _line(rows, "positions", "engine", "e rows before the final position")["n"] == 1


async def test_missing_eval_on_the_final_position_does_not_warn(db_session: AsyncSession) -> None:
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = NULL WHERE game_id = :g AND ply = 9",
        g=s.plain,
    )
    rows = await _run(db_session)
    assert not _warns(rows)
    final = _line(rows, "positions", "engine", "e   not judged: final-position eval missing")
    assert (final["n"], final["of"]) == (3, 7)


async def test_attempt_cap_games_are_counted_apart_and_never_warn(db_session: AsyncSession) -> None:
    """D-09: a game stamped at the attempt cap keeps its holes on its own lines."""
    s = await _seed_healthy(db_session)
    await _sql(db_session, "UPDATE games SET full_eval_attempts = 4 WHERE id = :g", g=s.plain)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = NULL, pv = NULL WHERE game_id = :g AND ply IN (2, 3, 4)",
        g=s.plain,
    )
    await _sql(
        db_session, "UPDATE game_flaws SET allowed_pv_lines = NULL WHERE game_id = :g", g=s.plain
    )
    rows = await _run(db_session)
    assert not _warns(rows)
    cap = _line(rows, "positions", "attempt cap", "e rows before the final position")
    assert (cap["n"], cap["verdict"]) == (3, "info")
    assert _line(rows, "positions", "engine", "e rows before the final position")["n"] == 0
    assert {line["verdict"] for line in rows["flaws"] if line["games"] == "attempt cap"} == {"info"}
    assert _line(rows, "flaws", "attempt cap", "i allowed-line blob NULL")["n"] == 2


# --------------------------------------------------------------------------------------
# AC-5: canary f, count columns
# --------------------------------------------------------------------------------------


async def test_count_column_that_differs_from_the_flaw_rows_warns(db_session: AsyncSession) -> None:
    s = await _seed_healthy(db_session)
    await _sql(
        db_session, "UPDATE games SET white_blunders = white_blunders + 1 WHERE id = :g", g=s.plain
    )
    rows = await _run(db_session)
    assert _warns(rows) == {("flaws", _check_name(rows, "flaws", "f games whose mistake"))}
    assert _line(rows, "flaws", "engine", "f games whose mistake")["n"] == 1


async def test_flaw_counted_for_the_wrong_colour_warns(db_session: AsyncSession) -> None:
    """The totals still match; only the per-colour comparison sees it."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE games SET white_blunders = 0, black_blunders = 1 WHERE id = :g",
        g=s.plain,
    )
    rows = await _run(db_session)
    assert _warns(rows) == {("flaws", _check_name(rows, "flaws", "f games whose mistake"))}


async def test_null_count_column_on_a_game_with_moves_warns(db_session: AsyncSession) -> None:
    s = await _seed_healthy(db_session)
    await _sql(db_session, "UPDATE games SET black_mistakes = NULL WHERE id = :g", g=s.plain)
    rows = await _run(db_session)
    assert _warns(rows) == {("flaws", _check_name(rows, "flaws", "f games with moves whose count"))}
    assert _line(rows, "flaws", "engine", "f games with moves whose count")["n"] == 1


async def test_count_mismatch_on_a_lichess_eval_game_is_shown_not_judged(
    db_session: AsyncSession,
) -> None:
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE games SET white_blunders = white_blunders + 1 WHERE id = :g",
        g=s.lichess_eval,
    )
    rows = await _run(db_session)
    assert not _warns(rows)
    mismatch = _line(rows, "flaws", "lichess-eval", "f games whose mistake")
    assert (mismatch["n"], mismatch["verdict"]) == (1, "info")


# --------------------------------------------------------------------------------------
# AC-6: canary g, opening cache
# --------------------------------------------------------------------------------------


async def test_cache_row_with_a_disagreement_warns(db_session: AsyncSession) -> None:
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE opening_position_eval SET disagreements = 1 WHERE full_hash = 9972010000",
    )
    rows = await _run(db_session)
    assert _warns(rows) == {("cache", "g rows with a disagreement")}
    line = _line(rows, "cache", "opening cache", "g rows with a disagreement")
    assert (line["n"], line["of"]) == (1, 5)


async def test_cache_row_confirmed_in_the_window_is_read_even_if_written_long_ago(
    db_session: AsyncSession,
) -> None:
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE opening_position_eval SET disagreements = 2, written_at = now() - interval '90 days'"
        " WHERE full_hash = 9972010000",
    )
    rows = await _run(db_session)
    assert _warns(rows) == {
        ("cache", "g rows with a disagreement"),
        ("cache", "g rows with two or more disagreements"),
    }
    assert _line(rows, "cache", "opening cache", "g   not judged: rows written")["n"] == 4


# --------------------------------------------------------------------------------------
# AC-7: canary h, imports
# --------------------------------------------------------------------------------------


async def test_game_with_moves_and_no_positions_warns(db_session: AsyncSession) -> None:
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "INSERT INTO games (user_id, platform, platform_game_id, pgn, result, user_color, rated,"
        " ply_count, opening_eco, time_control_str, time_control_bucket, white_rating, black_rating,"
        " imported_at) VALUES (:u, 'lichess', 'canary-no-positions', :pgn, '1-0', 'white', true, 4,"
        " 'C20', '600', 'rapid', 1500, 1500, now() + make_interval(days => :days))",
        u=_USER_ID,
        pgn=_PGN_WITH_MOVES,
        days=_FUTURE_DAYS,
    )
    rows = await _run(db_session)
    by_platform = {line["platform"]: line for line in rows["imports"]}
    assert by_platform["lichess"]["positions"] == "1/3"
    assert (by_platform["lichess"]["verdict"], by_platform["lichess"]["warn_on"]) == (
        "WARN",
        "positions",
    )
    assert by_platform["chess.com"]["verdict"] == "ok"
    assert _warns(rows) == {("imports", "")}


async def test_platform_below_its_floor_prints_numbers_without_a_verdict(
    db_session: AsyncSession,
) -> None:
    """A missing field on a platform with few games is shown and not judged; the same
    numbers warn once the floor is met."""
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE games SET opening_eco = NULL WHERE platform = 'lichess' AND user_id = ANY(:u)",
        u=_USER_IDS,
    )
    below = await _run(db_session, {"CANARY_IMPORT_MIN_GAMES": "3"})
    lichess = {line["platform"]: line for line in below["imports"]}["lichess"]
    assert (lichess["games"], lichess["eco"], lichess["verdict"], lichess["warn_on"]) == (
        2,
        "2/2",
        "low n",
        "",
    )
    at_floor = await _run(db_session, {"CANARY_IMPORT_MIN_GAMES": "2"})
    lichess = {line["platform"]: line for line in at_floor["imports"]}["lichess"]
    assert (lichess["verdict"], lichess["warn_on"]) == ("WARN", "eco")


async def test_structural_import_defect_warns_below_the_floor(db_session: AsyncSession) -> None:
    """One game whose plies have a gap is a defect at any volume."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session, "DELETE FROM game_positions WHERE game_id = :g AND ply = 4", g=s.lichess_eval
    )
    rows = await _run(db_session, {"CANARY_IMPORT_MIN_GAMES": "1000"})
    by_platform = {line["platform"]: line for line in rows["imports"]}
    assert by_platform["lichess"]["ply_gaps"] == "1/2"
    assert (by_platform["lichess"]["verdict"], by_platform["lichess"]["warn_on"]) == (
        "WARN",
        "ply_gaps",
    )
    assert by_platform["chess.com"]["verdict"] == "low n"


async def test_black_to_move_start_begins_at_ply_one(db_session: AsyncSession) -> None:
    """Phase 293 D-18: such a game has no row 0. Rows from 0 are the old numbering and warn."""
    s = await _seed_healthy(db_session)
    fen = "8/8/4k3/8/4P3/4K3/8/8 b - - 0 40"
    await _sql(
        db_session, "UPDATE games SET initial_fen = :f WHERE id = :g", f=fen, g=s.lichess_eval
    )
    rows = await _run(db_session)
    lichess = {line["platform"]: line for line in rows["imports"]}["lichess"]
    assert (lichess["ply_gaps"], lichess["warn_on"]) == ("1/2", "ply_gaps")
    # Row 0 dropped: the plies run from 1 to the last one.
    await _sql(
        db_session, "DELETE FROM game_positions WHERE game_id = :g AND ply = 0", g=s.lichess_eval
    )
    rows = await _run(db_session)
    lichess = {line["platform"]: line for line in rows["imports"]}["lichess"]
    assert (lichess["ply_gaps"], lichess["warn_on"]) == ("0/2", "")


@pytest.mark.parametrize(
    ("statement", "field"),
    [
        ("UPDATE games SET ply_count = ply_count + 1 WHERE id = :g", "ply_count"),
        ("UPDATE game_positions SET phase = NULL WHERE game_id = :g AND ply = 3", "phase"),
        ("UPDATE game_positions SET move_san = NULL WHERE game_id = :g AND ply = 3", "san"),
        ("UPDATE game_positions SET clock_seconds = NULL WHERE game_id = :g", "clocks"),
        (
            "UPDATE game_positions SET clock_seconds = NULL WHERE game_id = :g AND ply % 2 = 1",
            "clock_gaps",
        ),
        ("UPDATE games SET time_control_bucket = NULL WHERE id = :g", "tc_bucket"),
        ("UPDATE games SET black_rating = NULL WHERE id = :g", "rating"),
        ("UPDATE games SET opening_eco = NULL WHERE id = :g", "eco"),
    ],
)
async def test_each_import_field_warns_on_its_own(
    db_session: AsyncSession, statement: str, field: str
) -> None:
    s = await _seed_healthy(db_session)
    await _sql(db_session, statement, g=s.guest)
    rows = await _run(db_session)
    chesscom = {line["platform"]: line for line in rows["imports"]}["chess.com"]
    assert (chesscom["verdict"], chesscom["warn_on"]) == ("WARN", field)
    assert _warns(rows) == {("imports", "")}


@pytest.mark.parametrize(
    ("unrated_side", "named_in_pgn", "rating", "verdict"),
    [
        ("black", "black", "0/0", "ok"),
        ("white", "white", "0/0", "ok"),
        ("black", None, "1/1", "WARN"),  # a player with an account lost the rating
        ("black", "white", "1/1", "WARN"),  # the anonymous side is the other one
    ],
)
async def test_only_an_anonymous_lichess_player_may_lack_a_rating(
    db_session: AsyncSession,
    unrated_side: str,
    named_in_pgn: str | None,
    rating: str,
    verdict: str,
) -> None:
    """2026-12-16: 378 casual games of one trainer against anonymous players warned."""
    s = await _seed_healthy(db_session)
    header = f'[{named_in_pgn.capitalize()} "Anonymous"]\n' if named_in_pgn else ""
    await _sql(
        db_session,
        f"UPDATE games SET {unrated_side}_rating = NULL, {unrated_side}_username = '',"
        " pgn = :header || pgn WHERE id = :g",
        header=header,
        g=s.lichess_eval,
    )
    lichess = {r["platform"]: r for r in (await _run(db_session))["imports"]}["lichess"]
    assert (lichess["rating"], lichess["verdict"]) == (rating, verdict)


async def test_unlimited_correspondence_and_computer_games_are_not_missing_fields(
    db_session: AsyncSession,
) -> None:
    """What prod showed on 2026-12-04: no clocks on unlimited and correspondence games,
    no rating against a computer. Neither is an import defect, and a flaw without a clock
    has no tempo to miss."""
    s = await _seed_healthy(db_session)
    clockless = [s.plain, s.plain_two]
    await _sql(
        db_session,
        "UPDATE game_positions SET clock_seconds = NULL WHERE game_id = ANY(:g)",
        g=clockless,
    )
    await _sql(
        db_session, "UPDATE game_flaws SET tempo = NULL WHERE game_id = ANY(:g)", g=clockless
    )
    await _sql(db_session, "UPDATE games SET time_control_str = NULL WHERE id = :g", g=s.plain)
    await _sql(
        db_session, "UPDATE games SET time_control_str = '1/86400' WHERE id = :g", g=s.plain_two
    )
    rows = await _run(db_session)
    assert not _warns(rows)
    chesscom = {line["platform"]: line for line in rows["imports"]}["chess.com"]
    assert chesscom["clocks"] == "0/5"
    # The unrated game of the baseline is a computer game: 1 of 2 lichess games is "human".
    assert {line["platform"]: line for line in rows["imports"]}["lichess"]["rating"] == "0/1"
    tempo = _line(rows, "flaws", "engine", "i tempo NULL on a flaw whose move has a clock")
    assert (tempo["n"], tempo["of"]) == (0, 6)


# --------------------------------------------------------------------------------------
# AC-8: canary i, one line per column
# --------------------------------------------------------------------------------------

_FLAWS_OF_MINE = "user_id = ANY(:u)"
_FILL_MUTATIONS: list[tuple[str, str, str]] = [
    (
        "UPDATE game_flaws SET missed_pv_lines = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i missed-line blob NULL",
    ),
    (
        "UPDATE game_flaws SET allowed_pv_lines = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i allowed-line blob NULL",
    ),
    (
        "UPDATE game_flaws SET missed_pv_lines = '{}' WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i missed-line blob empty",
    ),
    (
        "UPDATE game_flaws SET allowed_pv_lines = '{}' WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i allowed-line blob empty",
    ),
    (
        "UPDATE game_flaws SET missed_tactic_motif = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i walkable missed lines WITH",
    ),
    (
        "UPDATE game_flaws SET allowed_tactic_motif = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i walkable allowed lines WITH",
    ),
    ("UPDATE game_flaws SET tempo = NULL WHERE " + _FLAWS_OF_MINE, "flaws", "i tempo NULL"),
    (
        "UPDATE game_flaws SET maia_played_prob = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i maia_played_prob NULL",
    ),
    (
        "UPDATE game_flaws SET maia_reply_spread = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i maia_reply_spread NULL",
    ),
    (
        "UPDATE game_flaws SET maia_best_prob = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i maia_best_prob or maia_pre_spread",
    ),
    (
        "UPDATE game_flaws SET maia_pre_spread = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i maia_best_prob or maia_pre_spread",
    ),
    (
        "UPDATE game_flaws SET maia_best_reply_prob = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i maia_best_reply_prob NULL",
    ),
    (
        # ck_game_flaws_material_pair: the two columns are NULL together or not at all.
        "UPDATE game_flaws SET material_loss = NULL, material_missed = NULL WHERE "
        + _FLAWS_OF_MINE,
        "flaws",
        "i material_loss and material_missed NULL",
    ),
    (
        "UPDATE game_positions gp SET pv = NULL FROM game_flaws f WHERE f.user_id = ANY(:u)"
        " AND gp.user_id = f.user_id AND gp.game_id = f.game_id AND gp.ply = f.ply",
        "flaws",
        "i flaws without a stored line at the flaw position",
    ),
    (
        "UPDATE game_positions gp SET pv = NULL FROM game_flaws f WHERE f.user_id = ANY(:u)"
        " AND gp.user_id = f.user_id AND gp.game_id = f.game_id AND gp.ply = f.ply + 1",
        "flaws",
        "i flaws without a stored line after the flawed move",
    ),
    (
        "UPDATE games SET white_acpl = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i games with moves without accuracy",
    ),
    (
        "UPDATE games SET black_accuracy = NULL WHERE " + _FLAWS_OF_MINE,
        "flaws",
        "i games with moves without accuracy",
    ),
    (
        "UPDATE game_positions gp SET eval_cp = 5 FROM games g WHERE g.user_id = ANY(:u)"
        " AND gp.user_id = g.user_id AND gp.game_id = g.id AND gp.ply = g.ply_count",
        "positions",
        "i eval on the final-position row",
    ),
    (
        "UPDATE game_positions SET eval_mate = 3 WHERE user_id = ANY(:u) AND ply = 0",
        "positions",
        "i rows with both a cp and a mate score",
    ),
    (
        "UPDATE opening_position_eval SET eval_cp = NULL WHERE full_hash >= 9972010000",
        "cache",
        "i rows without an eval",
    ),
    (
        "UPDATE opening_position_eval SET best_move = NULL WHERE full_hash >= 9972010000",
        "cache",
        "i rows without a best move",
    ),
    (
        "UPDATE opening_position_eval SET pv = NULL WHERE full_hash >= 9972010000",
        "cache",
        "i rows without a stored line",
    ),
    (
        "UPDATE opening_position_eval SET pv = 'e2e4 e7e5' WHERE full_hash >= 9972010000",
        "cache",
        "d short lines",
    ),
]


@pytest.mark.parametrize(
    ("statement", "block", "check_prefix"),
    _FILL_MUTATIONS,
    ids=[f"{m[2]} / {m[0].split(' SET ')[1].split(' ')[0]}" for m in _FILL_MUTATIONS],
)
async def test_a_column_that_goes_empty_warns_on_its_line_and_no_other(
    db_session: AsyncSession, statement: str, block: str, check_prefix: str
) -> None:
    await _seed_healthy(db_session)
    await _sql(db_session, statement, **({"u": _USER_IDS} if ":u" in statement else {}))
    rows = await _run(db_session)
    assert _warns(rows) == {(block, _check_name(rows, block, check_prefix))}


async def test_tag_shares_of_lichess_eval_games_have_their_own_minimums(
    db_session: AsyncSession,
) -> None:
    """Lichess-eval games carry fewer tags than engine games (Phase 272 AC-12): their lines
    read their own two minimums, and the engine lines keep theirs."""
    s = await _seed_healthy(db_session)
    untag = (
        "UPDATE game_flaws SET missed_tactic_motif = NULL, allowed_tactic_motif = NULL"
        " WHERE game_id = ANY(:ids)"
    )
    checks = ("i walkable missed lines WITH", "i walkable allowed lines WITH")

    async def verdicts(games: str, overrides: dict[str, str] | None = None) -> list[str]:
        rows = await _run(db_session, overrides, only=frozenset({"flaws"}))
        return [_line(rows, "flaws", games, check)["verdict"] for check in checks]

    await _sql(db_session, untag, ids=[s.lichess_eval])
    assert await verdicts("lichess-eval") == ["WARN", "WARN"]
    assert await verdicts("engine") == ["ok", "ok"]
    no_minimum = {
        "CANARY_LICHESS_MISSED_TAGGED_MIN_PCT": "0",
        "CANARY_LICHESS_ALLOWED_TAGGED_MIN_PCT": "0",
    }
    assert await verdicts("lichess-eval", no_minimum) == ["ok", "ok"]
    await _sql(
        db_session, untag.replace("game_id = ANY(:ids)", "user_id = ANY(:ids)"), ids=_USER_IDS
    )
    assert await verdicts("engine", no_minimum) == ["WARN", "WARN"]


_STAMPS_OFF = (
    "UPDATE games SET blobs_completed_at = NULL, maia_flaws_completed_at = NULL,"
    " facepalm_spread_completed_at = NULL, facepalm_pre_completed_at = NULL,"
    " facepalm_reply_completed_at = NULL, facepalm_line_completed_at = NULL"
)
_VALUES_OFF = (
    "UPDATE game_flaws SET allowed_pv_lines = NULL, missed_pv_lines = NULL, maia_played_prob = NULL,"
    " maia_reply_spread = NULL, maia_best_prob = NULL, maia_pre_spread = NULL,"
    " maia_best_reply_prob = NULL, material_loss = NULL, material_missed = NULL"
)
_WAITING_BLOBS = "i   not judged: games still waiting for their line blobs"
_WAITING_MAIA = "i games still waiting for a Maia or facepalm pass"


async def test_fill_rates_are_read_only_where_the_pass_is_done(db_session: AsyncSession) -> None:
    """A game whose blob or Maia pass has not run yet is pending, not broken: its empty
    values stay out of the fill rates and it is counted on the two "waiting" lines. The
    blob line is shown, not judged (canary r judges a stalled blob pass)."""
    s = await _seed_healthy(db_session)
    await _sql(db_session, _STAMPS_OFF + " WHERE id = :g", g=s.plain)
    await _sql(db_session, _VALUES_OFF + " WHERE game_id = :g", g=s.plain)
    rows = await _run(db_session, {"CANARY_PENDING_PASS_WARN_PCT": "50"})
    assert not _warns(rows)
    for check, verdict in ((_WAITING_BLOBS, "info"), (_WAITING_MAIA, "ok")):
        waiting = _line(rows, "flaws", "engine", check)
        assert (waiting["n"], waiting["of"], waiting["verdict"]) == (1, 8, verdict)
    assert _line(rows, "flaws", "engine", "i allowed-line blob NULL")["of"] == 8


async def test_a_pass_that_stops_running_warns_on_the_waiting_lines(
    db_session: AsyncSession,
) -> None:
    """With no stamp at all (Maia absent on the backend, tier 4 stalled) every fill rate
    has an empty denominator and reads `low n`. The Maia waiting line is what warns; the
    blob waiting line is shown only, since a burst also fills it (canary r, in
    tests/test_health_canaries_game_rows.py, judges the blob pass)."""
    await _seed_healthy(db_session)
    await _sql(db_session, _STAMPS_OFF + " WHERE user_id = ANY(:u)", u=_USER_IDS)
    await _sql(db_session, _VALUES_OFF + " WHERE user_id = ANY(:u)", u=_USER_IDS)
    rows = await _run(db_session)
    assert _warns(rows) == {("flaws", _WAITING_MAIA)}
    assert _line(rows, "flaws", "engine", _WAITING_BLOBS)["verdict"] == "info"
    assert _line(rows, "flaws", "engine", "i maia_played_prob NULL")["verdict"] == "low n"
    waiting = _line(rows, "flaws", "engine", _WAITING_MAIA)
    assert (waiting["n"], waiting["of"]) == (8, 8)


async def test_one_missing_stamp_of_the_maia_passes_counts_as_waiting(
    db_session: AsyncSession,
) -> None:
    s = await _seed_healthy(db_session)
    await _sql(
        db_session, "UPDATE games SET facepalm_reply_completed_at = NULL WHERE id = :g", g=s.plain
    )
    rows = await _run(db_session, {"CANARY_PENDING_PASS_WARN_PCT": "50"})
    assert _line(rows, "flaws", "engine", _WAITING_MAIA)["n"] == 1
    assert _line(rows, "flaws", "engine", _WAITING_BLOBS)["n"] == 0


async def test_maia_values_are_due_only_with_a_rating_on_both_sides(
    db_session: AsyncSession,
) -> None:
    """The baseline's unrated game lacks White's rating; here it lacks Black's instead."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE games SET white_rating = 1500, black_rating = NULL WHERE id = :g",
        g=s.unrated,
    )
    rows = await _run(db_session)
    assert not _warns(rows)
    assert _line(rows, "flaws", "engine", "i   not judged: flaws in games without")["n"] == 2
    assert _line(rows, "flaws", "engine", "i maia_played_prob NULL")["of"] == 8


# --------------------------------------------------------------------------------------
# AC-9: canary j, mirror checks
# --------------------------------------------------------------------------------------


async def test_evals_shifted_by_one_row_flip_the_even_odd_check(db_session: AsyncSession) -> None:
    """Every row takes the eval of the row before it: the eval of position P instead of
    P + 1. The gap between the two means changes sign, and the final-position row, which
    never has an eval, now holds one."""
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions gp SET eval_cp = prev.eval_cp, eval_mate = prev.eval_mate"
        " FROM game_positions gp0 LEFT JOIN game_positions prev"
        "   ON prev.user_id = gp0.user_id AND prev.game_id = gp0.game_id AND prev.ply = gp0.ply - 1"
        " WHERE gp0.user_id = :u AND gp.user_id = gp0.user_id AND gp.game_id = gp0.game_id"
        "   AND gp.ply = gp0.ply",
        u=_USER_ID,
    )
    rows = await _run(db_session)
    gap = _line(rows, "positions", "engine", "j.1 mean eval after Black's moves minus")
    assert gap["value"] < -40 and gap["verdict"] == "WARN"
    assert (
        _line(rows, "positions", "engine", "i eval on the final-position row")["verdict"] == "WARN"
    )


async def test_sign_flipped_evals_flip_the_even_odd_check_and_the_result_checks(
    db_session: AsyncSession,
) -> None:
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = -eval_cp, eval_mate = -eval_mate WHERE user_id = :u",
        u=_USER_ID,
    )
    rows = await _run(db_session)
    assert _warns(rows) == {
        ("positions", _check_name(rows, "positions", "j.1 mean eval after Black's moves minus")),
        ("positions", _check_name(rows, "positions", "j.3 resignations")),
        ("positions", _check_name(rows, "positions", "j.3 checkmates")),
    }


@pytest.mark.parametrize(
    ("deleted_parity", "colour", "white_flaws"), [(1, "black", 5), (0, "white", 0)]
)
async def test_flaws_of_one_colour_only_warn_on_the_flaw_share(
    db_session: AsyncSession, deleted_parity: int, colour: str, white_flaws: int
) -> None:
    """All flaws by White, then all by Black: the share leaves its band on either side."""
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "DELETE FROM game_flaws WHERE user_id = ANY(:u) AND ply % 2 = :parity",
        u=_USER_IDS,
        parity=deleted_parity,
    )
    await _sql(
        db_session,
        f"UPDATE games SET {colour}_mistakes = 0, {colour}_blunders = 0 WHERE user_id = ANY(:u)"
        " AND ply_count IS NOT NULL",
        u=_USER_IDS,
    )
    rows = await _run(db_session)
    assert ("flaws", "j.2 flaws by White among all flaws") in _warns(rows)
    assert not {check for _, check in _warns(rows) if check.startswith("f ")}
    white = _line(rows, "flaws", "engine", "j.2 flaws by White")
    assert (white["n"], white["of"], white["verdict"]) == (white_flaws, 5, "WARN")


@pytest.mark.parametrize(("row", "agreeing"), [(8, 4), (9, 5)])
async def test_the_result_check_reads_the_row_before_the_final_position_eval(
    db_session: AsyncSession, row: int, agreeing: int
) -> None:
    """In a 10-ply game row 8 holds the eval of the position before the last move. A
    losing eval there disagrees with the win; the same eval on row 9 is not looked at."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = -300 WHERE game_id = :g AND ply = :p",
        g=s.plain,
        p=row,
    )
    resign = _line(await _run(db_session), "positions", "engine", "j.3 resignations")
    assert (resign["n"], resign["of"]) == (agreeing, 5)


async def test_gap_that_cannot_be_computed_warns(db_session: AsyncSession) -> None:
    """No cp eval at all after Black's moves: the gap has no value. That is a finding,
    not a quiet line, and the line must not fall back to printing a share."""
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = NULL, eval_mate = 1 WHERE user_id = :u AND ply % 2 = 1"
        " AND eval_cp IS NOT NULL",
        u=_USER_ID,
    )
    rows = await _run(db_session)
    gap = _line(rows, "positions", "engine", "j.1 mean eval after Black's moves minus")
    assert (gap["value"], gap["verdict"]) == (None, "WARN")
    black = _line(rows, "positions", "engine", "j.1 not judged: mean eval after Black's")
    assert (black["n"], black["value"], black["verdict"]) == (0, None, "info")


async def test_floors_at_their_real_values_leave_a_small_day_unjudged(
    db_session: AsyncSession,
) -> None:
    """Every other test lowers the floors to 1. With the script's own floors a handful of
    broken games is shown without a verdict on every floor-gated line."""
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = -eval_cp, eval_mate = -eval_mate, pv = :pv"
        " WHERE user_id = ANY(:u) AND pv IS NOT NULL OR user_id = ANY(:u) AND eval_cp IS NOT NULL",
        u=_USER_IDS,
        pv=_SHORT_LINE,
    )
    real_floors = {name: value for name, value in _script_constants().items() if name in _FLOORS}
    rows = await _run(db_session, real_floors)
    assert not _warns(rows)
    for block, check in (
        ("positions", "j.1 mean eval after Black's moves minus"),
        ("positions", "j.3 resignations"),
        ("positions", "j.3 checkmates"),
        ("flaws", _D_FREE),
        ("flaws", _D_END),
    ):
        assert _line(rows, block, "engine", check)["verdict"] == "low n", check
    lowered = await _run(db_session)
    assert len(_warns(lowered)) >= 4


async def test_result_that_contradicts_the_last_eval_warns_in_resignations(
    db_session: AsyncSession,
) -> None:
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE games SET result = CASE result::text WHEN '1-0' THEN '0-1' ELSE '1-0' END::gameresult"
        " WHERE user_id = :u AND termination::text = 'resignation'",
        u=_USER_ID,
    )
    rows = await _run(db_session)
    assert _warns(rows) == {("positions", _check_name(rows, "positions", "j.3 resignations"))}
    resign = _line(rows, "positions", "engine", "j.3 resignations")
    assert (resign["n"], resign["of"]) == (0, 5)


async def test_missing_mate_score_before_a_checkmate_warns(db_session: AsyncSession) -> None:
    """A cp eval where the mating move is one ply away: the eval belongs to another position."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = NULL, eval_cp = 300 WHERE game_id = :g AND ply = 7",
        g=s.mated_black,
    )
    rows = await _run(db_session)
    # Without the mate score the 1-ply refutation on row 8 is no longer a mate-in-1 line:
    # it is a short line on the game's last rows, and that line warns as well.
    assert _warns(rows) == {
        ("positions", _check_name(rows, "positions", "j.3 checkmates")),
        ("flaws", _check_name(rows, "flaws", _D_END)),
    }
    mates = _line(rows, "positions", "engine", "j.3 checkmates")
    assert (mates["n"], mates["of"]) == (1, 2)


# --------------------------------------------------------------------------------------
# Populations
# --------------------------------------------------------------------------------------


async def test_guest_games_and_older_games_are_outside_the_analysis_canaries(
    db_session: AsyncSession,
) -> None:
    """A broken guest game, and a broken game completed before the window, change nothing
    in the engine lines; the guest game is still read by the import canary."""
    s = await _seed_healthy(db_session)
    before = await _run(db_session)
    await _sql(
        db_session,
        "UPDATE games SET full_evals_completed_at = now(), imported_at = now() WHERE id = :g",
        g=s.plain_two,
    )
    for game_id in (s.guest, s.plain_two):
        await _sql(
            db_session,
            "UPDATE game_positions SET eval_cp = NULL, pv = NULL WHERE game_id = :g AND ply = 3",
            g=game_id,
        )
    rows = await _run(db_session)
    assert not _warns(rows)
    assert _line(rows, "flaws", "engine", "f   not judged: games without moves")["of"] == 7
    assert _line(rows, "positions", "engine", "e rows before the final position")["n"] == 0
    assert _line(rows, "flaws", "engine", "i flaws without a stored line after")["n"] == 0
    assert [line["games"] for line in rows["imports"]] == [
        line["games"] - (line["platform"] == "chess.com") for line in before["imports"]
    ]


# --------------------------------------------------------------------------------------
# Review findings (Phase 272, two independent reviews)
# --------------------------------------------------------------------------------------


async def test_lichess_eval_game_at_the_attempt_cap_is_an_attempt_cap_game(
    db_session: AsyncSession,
) -> None:
    """Its leftovers are expected like those of an engine game at the cap: never judged."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session, "UPDATE games SET full_eval_attempts = 4 WHERE id = :g", g=s.lichess_eval
    )
    await _sql(
        db_session, "UPDATE game_positions SET pv = NULL WHERE game_id = :g", g=s.lichess_eval
    )
    rows = await _run(db_session)
    assert not _warns(rows)
    assert not [line for line in rows["flaws"] if line["games"] == "lichess-eval"]
    cap = _line(rows, "flaws", "attempt cap", "i flaws without a stored line at the flaw position")
    assert (cap["n"], cap["of"], cap["verdict"]) == (2, 2, "info")


async def test_position_rows_of_a_game_without_a_ply_count_warn(db_session: AsyncSession) -> None:
    """e and j.3 find their rows through ply_count, so a game that has positions and no
    ply count would be skipped by both. The precondition has a line of its own."""
    s = await _seed_healthy(db_session)
    await _sql(db_session, "UPDATE games SET ply_count = NULL WHERE id = :g", g=s.plain)
    rows = await _run(db_session)
    assert ("positions", "i position rows of a game without a ply count") in _warns(rows)
    line = _line(rows, "positions", "engine", "i position rows of a game without a ply count")
    assert line["n"] == 11
    chesscom = {line["platform"]: line for line in rows["imports"]}["chess.com"]
    assert chesscom["warn_on"] == "ply_count"


@pytest.mark.parametrize(("mate", "excused"), [(1, True), (3, False)])
async def test_cache_short_line_is_excused_only_in_a_mate_in_one_position(
    db_session: AsyncSession, mate: int, excused: bool
) -> None:
    """A cache row holds the eval of its own position, so the mate check reads the row itself."""
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE opening_position_eval SET pv = :pv, eval_cp = NULL, eval_mate = :m"
        " WHERE full_hash = 9972010000",
        pv=_SHORT_LINE,
        m=mate,
    )
    rows = await _run(db_session)
    assert _warns(rows) == (
        set() if excused else {("cache", _check_name(rows, "cache", "d short lines"))}
    )
    mate1 = _line(rows, "cache", "opening cache", "d   not judged: short lines from a mate-in-1")
    assert mate1["n"] == (1 if excused else 0)


async def test_import_line_that_warns_ends_in_the_verdict(db_session: AsyncSession) -> None:
    """The morning check looks for lines ending in WARN: the verdict is the last column."""
    await _seed_healthy(db_session)
    rows = await _run(db_session)
    assert list(rows["imports"][0])[-2:] == ["warn_on", "verdict"]
    for block in ("positions", "flaws", "cache"):
        assert list(rows[block][0])[-1] == "verdict"


async def test_pasted_games_are_never_judged_on_fields_they_do_not_have(
    db_session: AsyncSession,
) -> None:
    """A pasted PGN has no time control, clocks or ratings. Its structure is still judged."""
    stamp = await _future(db_session)
    await _users(db_session)
    pasted = [
        await _game(
            db_session,
            stamp,
            platform="pgn",
            time_control_str=None,
            time_control_bucket=None,
            white_rating=None,
            black_rating=None,
            opening_eco=None,
            full_evals_completed_at=None,
        )
        for _ in range(3)
    ]
    await _sql(
        db_session,
        "UPDATE game_positions SET clock_seconds = NULL WHERE game_id = ANY(:g)",
        g=pasted,
    )
    rows = await _run(db_session)
    line = {line["platform"]: line for line in rows["imports"]}["pgn"]
    assert (line["rating"], line["eco"], line["tc_bucket"]) == ("3/3", "3/3", "0/0")
    assert (line["warn_on"], line["verdict"]) == ("", "ok")
    await _sql(db_session, "DELETE FROM game_positions WHERE game_id = :g AND ply = 2", g=pasted[0])
    line = {line["platform"]: line for line in (await _run(db_session))["imports"]}["pgn"]
    assert (line["warn_on"], line["verdict"]) == ("ply_gaps", "WARN")


async def test_old_games_without_clocks_and_games_without_a_time_control_are_not_judged(
    db_session: AsyncSession,
) -> None:
    """Lichess games from before April 2017 carry no clocks; a game without a time control
    has no bucket to miss."""
    s = await _seed_healthy(db_session)
    await _sql(
        db_session,
        "UPDATE games SET played_at = now() - interval '9 years' WHERE id = ANY(:g)",
        g=[s.plain, s.plain_two],
    )
    await _sql(
        db_session,
        "UPDATE game_positions SET clock_seconds = NULL WHERE game_id = ANY(:g)",
        g=[s.plain, s.plain_two],
    )
    await _sql(
        db_session,
        "UPDATE game_flaws SET tempo = NULL WHERE game_id = ANY(:g)",
        g=[s.plain, s.plain_two],
    )
    await _sql(
        db_session,
        "UPDATE games SET time_control_str = NULL, time_control_bucket = NULL WHERE id = :g",
        g=s.mated_black,
    )
    rows = await _run(db_session)
    assert not _warns(rows)
    chesscom = {line["platform"]: line for line in rows["imports"]}["chess.com"]
    assert (chesscom["clocks"], chesscom["tc_bucket"]) == ("0/4", "0/7")


async def test_game_that_starts_after_move_one_counts_as_having_moves(
    db_session: AsyncSession,
) -> None:
    """Thematic chess.com games start from a set position: the movetext begins at move 4."""
    await _seed_healthy(db_session)
    await _sql(
        db_session,
        "INSERT INTO games (user_id, platform, platform_game_id, pgn, result, user_color, rated,"
        " ply_count, white_rating, black_rating, imported_at) VALUES (:u, 'chess.com',"
        " 'canary-thematic', :pgn, '1-0', 'white', true, 2, 1500, 1500,"
        " now() + make_interval(days => :days))",
        u=_USER_ID,
        pgn='[Event "Thematic"]\n[SetUp "1"]\n\n4. cxb5 a6 1-0',
        days=_FUTURE_DAYS,
    )
    rows = await _run(db_session)
    chesscom = {line["platform"]: line for line in rows["imports"]}["chess.com"]
    assert (chesscom["no_moves"], chesscom["positions"]) == (1, "1/8")
    assert (chesscom["warn_on"], chesscom["verdict"]) == ("positions", "WARN")
