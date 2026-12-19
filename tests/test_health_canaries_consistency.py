"""Seeded-row tests of canaries k, l and m in bin/health_canaries.sql (Phase 275).

These canaries compare stored values with each other: the flaw rows with the evals they were
derived from (k), a mate tag with the mate score of the position its line starts from (l),
and the evals of a lichess-eval game with the eval comments of its PGN (m). They read the
games of the day and a daily slice of all older analysed games.

Canary k repeats the classifier's rule in SQL. The games here get their flaw rows from the
real classifier (`_run_all_moves_pass`), so a rule that drifts from the Python code fails
the agreement tests, not only the constant checks at the end of the file.

The harness (file loading, the READ ONLY run, the user rows, the game builder) is the one of
tests/test_health_canaries.py.
"""

from __future__ import annotations

import datetime
import random
import re
from typing import Any

import pytest
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.services.engine import PV_CAP_PLIES
from app.services.eval_utils import LICHESS_K
from app.services.flaws_service import (
    BLUNDER_DROP,
    MATE_LADDER_DECIDED_CP,
    MATE_LADDER_LOPSIDED_CP,
    MISTAKE_DROP,
    _run_all_moves_pass,
)
from app.services.tactic_detector import _MATE_MOTIF_INTS
from app.services.zobrist import EVAL_CP_MAX_ABS, EVAL_MATE_MAX_ABS
from tests.test_health_canaries import (
    _CANARY_SQL,
    _GUEST_ID,
    _USER_ID,
    Rows,
    _future,
    _game,
    _line,
    _run,
    _script_constants,
    _sql,
    _users,
)

_BLOCK = "consistency"
_ONLY = frozenset({_BLOCK})

K_MISSING = "k flaws the stored evals imply and no flaw row"
K_EXTRA = "k flaw rows the stored evals do not imply"
K_SEVERITY = "k flaw rows with another severity than the stored evals imply"
K_GAMES = "k games with one of the three"
L_ALLOWED = "l allowed mate tags without the mate score or the depth it gives"
L_MISSED = "l missed mate tags without the mate score or the depth it gives"
L_TAGGED = "l flaws that walk into a forced mate WITH a mate tag"
M_DIFFER = "m PGN evals that differ from the stored eval"
M_GAMES = "m   not judged: games with such an eval"
M_UNPARSED = "m games whose PGN gives no eval or another number of moves than the game has"

# (eval_cp, eval_mate) of a row: the eval after that row's move, from White's side.
Eval = tuple[int | None, int | None]

_SEVERITY_INT = {"mistake": 1, "blunder": 2}
_MATE_MOTIF = 8
_FORK_MOTIF = 1

# Sampled games sit at id = day number + a multiple of this modulus (see `_sampled_id`).
_SAMPLE_MODULUS = 1_000_003
_SAMPLE = {"CANARY_SAMPLE_MODULUS": str(_SAMPLE_MODULUS)}
_LONG_AGO = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)

# A quiet stretch: the mover gives up a few centipawns a move, nobody blunders.
_QUIET: list[Eval] = [(20, None), (35, None), (15, None), (40, None), (20, None), (30, None)]


# --------------------------------------------------------------------------------------
# Seeding
# --------------------------------------------------------------------------------------


def _classifier_flaws(evals: list[Eval]) -> dict[int, int]:
    """{ply: stored severity} of the mistakes and blunders the real classifier finds."""
    positions = [
        GamePosition(ply=ply, eval_cp=cp, eval_mate=mate) for ply, (cp, mate) in enumerate(evals)
    ]
    return {
        ply: _SEVERITY_INT[severity]
        for ply, (_mover, severity, _before, _after) in _run_all_moves_pass(positions).items()
        if severity in _SEVERITY_INT
    }


async def _consistent_game(
    session: AsyncSession,
    stamp: datetime.datetime,
    evals: list[Eval],
    *,
    lichess_eval: bool = False,
    user_id: int = _USER_ID,
    **columns: Any,
) -> tuple[int, dict[int, int]]:
    """Insert a game whose row P holds `evals[P]` and whose flaw rows are the classifier's.

    Returns the game id and the flaws ({ply: severity}). The final-position row (ply
    `len(evals)`) has no eval, as in a real game.
    """
    game_id = await _game(
        session, stamp, plies=len(evals), lichess_eval=lichess_eval, user_id=user_id, **columns
    )
    for ply, (cp, mate) in enumerate(evals):
        await _sql(
            session,
            "UPDATE game_positions SET eval_cp = :cp, eval_mate = :mate "
            "WHERE game_id = :g AND ply = :p",
            cp=cp,
            mate=mate,
            g=game_id,
            p=ply,
        )
    flaws = _classifier_flaws(evals)
    for ply, severity in flaws.items():
        await _flaw(session, game_id, ply, severity, user_id=user_id)
    return game_id, flaws


async def _flaw(
    session: AsyncSession, game_id: int, ply: int, severity: int, *, user_id: int = _USER_ID
) -> None:
    await session.execute(
        insert(GameFlaw).values(
            user_id=user_id,
            game_id=game_id,
            ply=ply,
            severity=severity,
            phase=0,
            is_miss=False,
            is_lucky=False,
            is_reversed=False,
            is_squandered=False,
            fen="8/8/8/8/8/8/8/8",
        )
    )


async def _sampled_id(session: AsyncSession, nth: int = 1) -> int:
    """An id that is in today's slice at `_SAMPLE_MODULUS` (the SQL's own day number)."""
    day = await session.scalar(text("SELECT current_date - date '2026-01-01'"))
    assert isinstance(day, int)
    return day + nth * _SAMPLE_MODULUS


def _eval_token(cp: int | None, mate: int | None) -> str:
    """The value of a lichess `[%eval ...]` comment: pawns, or `#n` for a mate."""
    if mate is not None:
        return f"#{mate}"
    assert cp is not None
    return f"{cp / 100:.2f}"


# One move per way a SAN move can start: a pawn, each piece, and castling.
_SAN_FORMS = ["e4", "Nf6", "O-O", "Bxc6+", "Rad1", "Qh5#", "Kg2", "exd8=Q", "O-O-O", "hxg6"]


def _pgn(
    evals: list[Eval],
    tokens: dict[int, str] | None = None,
    bare: frozenset[int] = frozenset(),
) -> str:
    """A lichess-style PGN with one eval comment per move.

    `tokens` overrides the value of one comment by ply; a ply in `bare` gets no comment at
    all (old lichess games have such moves mid-game). The headers hold text that looks like
    moves, so a test that passes also shows the headers are not read as movetext.
    """
    parts: list[str] = []
    for ply, (cp, mate) in enumerate(evals):
        number = f"{ply // 2 + 1}." if ply % 2 == 0 else f"{ply // 2 + 1}..."
        san = _SAN_FORMS[ply % len(_SAN_FORMS)]
        if ply in bare:
            parts.append(f"{number} {san}")
            continue
        token = (tokens or {}).get(ply) or _eval_token(cp, mate)
        parts.append(f"{number} {san} {{ [%eval {token}] [%clk 0:05:00] }}")
    headers = (
        '[Event "Rated Blitz game"]\n[White "Nf3 e4"]\n[Opening "Castling: O-O"]\n[Result "1-0"]'
    )
    return headers + "\n\n" + " ".join(parts) + " 1-0"


def _warn_lines(rows: Rows) -> set[tuple[str, str]]:
    """{(population, check)} of the lines of the block that read WARN."""
    return {(line["games"], line["check"]) for line in rows[_BLOCK] if line["verdict"] == "WARN"}


def _k_warn_lines(rows: Rows) -> set[tuple[str, str]]:
    """The WARN lines of canary k alone, for games that carry no tactic tags at all (their
    mate flaws are untagged, which the minimum share of canary l reports)."""
    return {(games, check) for games, check in _warn_lines(rows) if check.startswith("k ")}


def _counts(rows: Rows, population: str, check: str) -> tuple[int, int, str]:
    line = _line(rows, _BLOCK, population, check)
    return int(line["n"]), int(line["of"]), str(line["verdict"])


def _random_evals(rng: random.Random, plies: int) -> list[Eval]:
    """Evals drawn from values on both sides of every threshold of the rule."""
    cps = [-1500, -1050, -800, -720, -400, -250, -150, -100, -60, -20, 0, 15, 40, 90, 100, 160]
    cps += [250, 420, 720, 800, 1050, 1500]
    mates = [1, 2, 3, 7, -1, -2, -4, -9]
    return [
        (None, rng.choice(mates)) if rng.random() < 0.2 else (rng.choice(cps), None)
        for _ in range(plies)
    ]


# --------------------------------------------------------------------------------------
# Quiet cases
# --------------------------------------------------------------------------------------


async def test_no_game_prints_quiet_engine_lines(db_session: AsyncSession) -> None:
    """An empty day is neither an error nor a WARN, and the engine lines are still there."""
    rows = await _run(db_session, only=_ONLY)
    assert {line["games"] for line in rows[_BLOCK]} == {"engine"}
    assert {line["verdict"] for line in rows[_BLOCK]} == {"no games"}
    assert [line["check"] for line in rows[_BLOCK]] == [
        K_MISSING,
        K_EXTRA,
        K_SEVERITY,
        K_GAMES,
        L_ALLOWED,
        L_MISSED,
        L_TAGGED,
    ]


async def test_game_without_flaws_or_rows_is_quiet(db_session: AsyncSession) -> None:
    """Zero denominators print without a verdict that warns; a game without rows counts."""
    await _users(db_session)
    stamp = await _future(db_session)
    await _consistent_game(db_session, stamp, _QUIET)
    await _game(db_session, stamp, plies=None, result="0-1", termination="abandoned")
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "engine", K_MISSING) == (0, 0, "ok")
    assert _counts(rows, "engine", K_GAMES) == (0, 2, "info")
    assert _counts(rows, "engine", L_TAGGED) == (0, 0, "low n")


# --------------------------------------------------------------------------------------
# Canary k: the SQL rule against the classifier
# --------------------------------------------------------------------------------------


async def test_sql_rule_agrees_with_the_classifier_on_random_evals(
    db_session: AsyncSession,
) -> None:
    """Every flaw the classifier finds is implied by the SQL rule, and no other.

    The evals cross every threshold of the rule in both directions and for both colours,
    with mate scores on a fifth of the rows, so the ladder branches all occur.
    """
    await _users(db_session)
    stamp = await _future(db_session)
    rng = random.Random(275)
    total: dict[int, int] = {1: 0, 2: 0}
    for _ in range(12):
        _, flaws = await _consistent_game(db_session, stamp, _random_evals(rng, 60))
        for severity in flaws.values():
            total[severity] += 1
    # The sample is only a test if both severities occur often.
    assert total[1] > 20 and total[2] > 100, total
    flaw_count = total[1] + total[2]

    rows = await _run(db_session, only=_ONLY)
    assert not _k_warn_lines(rows)
    assert _counts(rows, "engine", K_MISSING) == (0, flaw_count, "ok")
    assert _counts(rows, "engine", K_EXTRA) == (0, flaw_count, "ok")
    assert _counts(rows, "engine", K_SEVERITY) == (0, flaw_count, "ok")
    assert _counts(rows, "engine", K_GAMES) == (0, 12, "info")


# One transition per branch of the rule: (eval before the move, eval after it, the mover is
# White). The expected severity comes from the classifier, the list makes sure each branch
# is there: both drop thresholds, mate created at the three ladder steps, mate lost at the
# three ladder steps and into a mate against, and the mate transitions that are no flaw.
_TRANSITIONS: list[tuple[Eval, Eval, bool]] = [
    ((100, None), (30, None), True),  # inaccuracy: not stored
    ((100, None), (-30, None), True),  # mistake
    ((100, None), (-150, None), True),  # blunder
    ((-100, None), (30, None), False),  # Black: mistake
    ((-100, None), (150, None), False),  # Black: blunder
    ((-100, None), (-30, None), True),  # White improves: nothing
    ((50, None), (None, -3), True),  # mate created: blunder
    ((-800, None), (None, -3), True),  # mate created when lopsided: mistake
    ((-1200, None), (None, -3), True),  # mate created when decided: not stored
    ((800, None), (None, 3), False),  # Black, mate created when lopsided: mistake
    ((None, 4), (300, None), True),  # mate lost: blunder
    ((None, 4), (800, None), True),  # mate lost, still winning big: mistake
    ((None, 4), (1200, None), True),  # mate lost, still completely winning: not stored
    ((None, 4), (None, -2), True),  # mate lost into a mate against: blunder
    ((None, -4), (-300, None), False),  # Black, mate lost: blunder
    ((None, 3), (None, 8), True),  # mate delayed: nothing
    ((None, -3), (None, -2), True),  # deeper into a mate against: nothing
    ((None, -3), (200, None), True),  # escaped a mate against: nothing
    ((None, 0), (-500, None), True),  # a mate score of zero is no mate for anyone
    # The ladder steps are strict: exactly 700 is not lopsided, exactly 999 is not decided.
    ((-700, None), (None, -3), True),
    ((-701, None), (None, -3), True),
    ((-999, None), (None, -3), True),
    ((-1000, None), (None, -3), True),
    ((700, None), (None, 3), False),
    ((1000, None), (None, 3), False),
    ((None, 4), (700, None), True),
    ((None, 4), (701, None), True),
    ((None, 4), (999, None), True),
    ((None, 4), (1000, None), True),
    ((None, -4), (-700, None), False),
    ((None, -4), (-1000, None), False),
    ((None, None), (-500, None), True),  # no eval before the move: nothing
    ((None, None), (None, -3), True),  # no eval before a mate against the mover: nothing
    ((100, None), (None, None), True),  # no eval after the move: nothing
    ((None, 4), (None, None), True),  # no eval after a mate for the mover: nothing
]


@pytest.mark.parametrize(("before", "after", "white"), _TRANSITIONS)
async def test_sql_rule_agrees_with_the_classifier_branch_by_branch(
    db_session: AsyncSession, before: Eval, after: Eval, white: bool
) -> None:
    """Each branch of the rule on its own, so a wrong branch cannot hide behind the others."""
    await _users(db_session)
    stamp = await _future(db_session)
    # The move under test is at ply 4 (White) or 5 (Black). The rows before it are quiet and
    # the two rows around it are the transition, so no other row implies a flaw.
    lead = _QUIET[:3] if white else _QUIET[:4]
    evals = [*lead, before, after]
    flaw_ply = len(evals) - 1
    _, flaws = await _consistent_game(db_session, stamp, evals)
    expected = {ply: sev for ply, sev in flaws.items() if ply == flaw_ply}
    assert set(flaws) <= {flaw_ply - 1, flaw_ply}

    rows = await _run(db_session, only=_ONLY)
    assert not _k_warn_lines(rows), (expected, rows[_BLOCK][:4])
    assert _counts(rows, "engine", K_MISSING) == (0, len(flaws), "ok")
    assert _counts(rows, "engine", K_EXTRA) == (0, len(flaws), "ok")
    assert _counts(rows, "engine", K_SEVERITY) == (0, len(flaws), "ok")


def test_the_branch_list_covers_every_outcome() -> None:
    """The transitions above produce no flaw, a mistake and a blunder on the centipawn path
    and on the mate path: an edit that drops a branch from the list fails here."""
    outcomes: dict[bool, set[int | None]] = {False: set(), True: set()}
    for before, after, white in _TRANSITIONS:
        lead = _QUIET[:3] if white else _QUIET[:4]
        evals = [*lead, before, after]
        with_mate = before[1] is not None or after[1] is not None
        outcomes[with_mate].add(_classifier_flaws(evals).get(len(evals) - 1))
    assert outcomes == {False: {None, 1, 2}, True: {None, 1, 2}}


# --------------------------------------------------------------------------------------
# Canary k: what it reports
# --------------------------------------------------------------------------------------

# White's blunder at ply 4 (+40 to -260) and Black's mistake at ply 7 (-250 to -120).
_TWO_FLAWS: list[Eval] = [
    (20, None),
    (35, None),
    (15, None),
    (40, None),
    (-260, None),
    (-240, None),
    (-250, None),
    (-120, None),
    (-130, None),
    (-110, None),
]


async def _two_flaw_game(session: AsyncSession, **columns: Any) -> int:
    await _users(session)
    game_id, flaws = await _consistent_game(session, await _future(session), _TWO_FLAWS, **columns)
    assert flaws == {4: 2, 7: 1}
    return game_id


async def test_flaw_row_that_was_deleted_warns_as_implied_and_not_stored(
    db_session: AsyncSession,
) -> None:
    game_id = await _two_flaw_game(db_session)
    await _sql(db_session, "DELETE FROM game_flaws WHERE game_id = :g AND ply = 4", g=game_id)
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", K_MISSING)}
    assert _counts(rows, "engine", K_MISSING) == (1, 2, "WARN")
    assert _counts(rows, "engine", K_EXTRA) == (0, 1, "ok")
    assert _counts(rows, "engine", K_GAMES) == (1, 1, "info")


async def test_flaw_row_on_a_move_the_evals_do_not_blame_warns(db_session: AsyncSession) -> None:
    game_id = await _two_flaw_game(db_session)
    await _flaw(db_session, game_id, 2, 1)
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", K_EXTRA)}
    assert _counts(rows, "engine", K_EXTRA) == (1, 3, "WARN")
    assert _counts(rows, "engine", K_MISSING) == (0, 2, "ok")


async def test_flaw_row_with_the_other_severity_warns_on_its_own_line(
    db_session: AsyncSession,
) -> None:
    game_id = await _two_flaw_game(db_session)
    await _sql(
        db_session, "UPDATE game_flaws SET severity = 1 WHERE game_id = :g AND ply = 4", g=game_id
    )
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", K_SEVERITY)}
    assert _counts(rows, "engine", K_SEVERITY) == (1, 2, "WARN")


async def test_evals_rewritten_after_the_flaws_were_derived_warn(db_session: AsyncSession) -> None:
    """The June 2026 leftovers: the evals of a game changed and its flaw rows stayed."""
    game_id = await _two_flaw_game(db_session)
    # The blunder at ply 4 and the mistake at ply 7 are gone from the evals, and White
    # blunders at ply 8 instead.
    for ply, cp in ((4, 30), (5, 40), (6, 20), (7, 35), (8, -260), (9, -250)):
        await _sql(
            db_session,
            "UPDATE game_positions SET eval_cp = :cp WHERE game_id = :g AND ply = :p",
            cp=cp,
            g=game_id,
            p=ply,
        )
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", K_MISSING), ("engine", K_EXTRA)}
    assert _counts(rows, "engine", K_MISSING) == (1, 1, "WARN")
    assert _counts(rows, "engine", K_EXTRA) == (2, 2, "WARN")


async def test_evals_one_row_too_low_warn(db_session: AsyncSession) -> None:
    """The one-ply pattern: with every eval one row lower, the drop of a flaw sits on the
    other side's move, where it is a gain. The stored flaws lose their support and nothing
    new is implied (a writer AND a classifier that are shifted together agree with each
    other: that case is canary j.1's)."""
    game_id = await _two_flaw_game(db_session)
    # Rows are moved from the highest ply down, so no value is overwritten before it is read.
    for ply in range(len(_TWO_FLAWS) - 1, 0, -1):
        await _sql(
            db_session,
            "UPDATE game_positions SET eval_cp = :cp WHERE game_id = :g AND ply = :p",
            cp=_TWO_FLAWS[ply - 1][0],
            g=game_id,
            p=ply,
        )
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", K_EXTRA)}
    assert _counts(rows, "engine", K_MISSING) == (0, 0, "ok")
    assert _counts(rows, "engine", K_EXTRA) == (2, 2, "WARN")


async def test_sign_flipped_evals_warn(db_session: AsyncSession) -> None:
    game_id = await _two_flaw_game(db_session)
    await _sql(
        db_session, "UPDATE game_positions SET eval_cp = -eval_cp WHERE game_id = :g", g=game_id
    )
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", K_EXTRA)}
    assert _counts(rows, "engine", K_EXTRA) == (2, 2, "WARN")


@pytest.mark.parametrize("hole", [3, 4])
async def test_row_without_an_eval_implies_nothing(db_session: AsyncSession, hole: int) -> None:
    """A missing eval before or on the flaw's row leaves the flaw row without support: it is
    reported as not implied, and the hole itself is canary e's finding."""
    game_id = await _two_flaw_game(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = NULL WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=hole,
    )
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", K_EXTRA)}
    assert _counts(rows, "engine", K_MISSING) == (0, 1, "ok")
    assert _counts(rows, "engine", K_EXTRA) == (1, 2, "WARN")


async def test_gap_in_the_plies_does_not_borrow_the_row_before_it(
    db_session: AsyncSession,
) -> None:
    """Without row 3, row 4 has no row before it: the drop from row 2 to row 4 is not read
    as the move at ply 4."""
    game_id = await _two_flaw_game(db_session)
    await _sql(db_session, "DELETE FROM game_positions WHERE game_id = :g AND ply = 3", g=game_id)
    rows = await _run(db_session, only=_ONLY)
    assert _counts(rows, "engine", K_MISSING) == (0, 1, "ok")
    assert _counts(rows, "engine", K_EXTRA) == (1, 2, "WARN")


async def test_gap_in_the_plies_does_not_borrow_a_mate_score_either(
    db_session: AsyncSession,
) -> None:
    """White has a mate after ply 2 and Black's reply at ply 3 leaves +300. Without row 3
    the mate of row 2 is not the score before the move at ply 4: no lost mate is implied."""
    await _users(db_session)
    evals: list[Eval] = [(20, None), (35, None), (None, 3), (300, None), (280, None), (290, None)]
    game_id, flaws = await _consistent_game(db_session, await _future(db_session), evals)
    assert flaws == {}
    await _sql(db_session, "DELETE FROM game_positions WHERE game_id = :g AND ply = 3", g=game_id)
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "engine", K_MISSING) == (0, 0, "ok")


async def test_flaw_row_without_a_position_row_warns(db_session: AsyncSession) -> None:
    game_id = await _two_flaw_game(db_session)
    await _flaw(db_session, game_id, 40, 2)
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", K_EXTRA)}
    assert _counts(rows, "engine", K_EXTRA) == (1, 3, "WARN")


# --------------------------------------------------------------------------------------
# Canary l: mate tags
# --------------------------------------------------------------------------------------

# White walks into a mate in 3 at ply 4 (the allowed line starts on row 5), and Black gives
# away a mate in 2 at ply 7 (the missed line starts on row 7).
_MATE_GAME: list[Eval] = [
    (20, None),
    (35, None),
    (15, None),
    (40, None),
    (None, -3),
    (None, -2),
    (None, -2),
    (-200, None),
    (-210, None),
    (-190, None),
]
_ALLOWED_PLY = 4
_MISSED_PLY = 7


def _moves(count: int) -> str:
    return " ".join(["e2e4"] * count)


async def _mate_game(session: AsyncSession, **columns: Any) -> int:
    """The mate game with both tags as the detector writes them: depth 2 x distance - 2."""
    await _users(session)
    game_id, flaws = await _consistent_game(session, await _future(session), _MATE_GAME, **columns)
    assert flaws == {_ALLOWED_PLY: 2, _MISSED_PLY: 2}
    await _tag(session, game_id, _ALLOWED_PLY, "allowed", depth=4, line_plies=5)
    await _tag(session, game_id, _MISSED_PLY, "missed", depth=2, line_plies=3)
    return game_id


async def _tag(
    session: AsyncSession,
    game_id: int,
    flaw_ply: int,
    side: str,
    *,
    depth: int,
    line_plies: int,
    motif: int = _MATE_MOTIF,
) -> None:
    """Set one tag of a flaw and the stored line it was read from."""
    assert side in ("allowed", "missed")
    await _sql(
        session,
        f"UPDATE game_flaws SET {side}_tactic_motif = :m, {side}_tactic_depth = :d, "
        f"{side}_tactic_confidence = 90 WHERE game_id = :g AND ply = :p",
        m=motif,
        d=depth,
        g=game_id,
        p=flaw_ply,
    )
    await _sql(
        session,
        "UPDATE game_positions SET pv = :pv WHERE game_id = :g AND ply = :p",
        pv=_moves(line_plies),
        g=game_id,
        p=flaw_ply + 1 if side == "allowed" else flaw_ply,
    )


async def test_mate_tags_with_the_depth_of_the_mate_score_are_quiet(
    db_session: AsyncSession,
) -> None:
    await _mate_game(db_session)
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "engine", L_ALLOWED) == (0, 1, "ok")
    assert _counts(rows, "engine", L_MISSED) == (0, 1, "ok")
    assert _counts(rows, "engine", L_TAGGED) == (1, 1, "ok")


@pytest.mark.parametrize(
    ("side", "flaw_ply", "check"),
    [("allowed", _ALLOWED_PLY, L_ALLOWED), ("missed", _MISSED_PLY, L_MISSED)],
)
async def test_depth_taken_from_the_last_ply_of_a_line_cut_at_the_cap_warns(
    db_session: AsyncSession, side: str, flaw_ply: int, check: str
) -> None:
    """Incident 21: a mate in 9 whose 12-ply line stops before the mate got depth 11."""
    game_id = await _mate_game(db_session)
    mate_row = flaw_ply if side == "allowed" else flaw_ply - 1
    # The mover is White at the allowed flaw and Black at the missed one: the mate score is
    # against White in both cases.
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = :m WHERE game_id = :g AND ply = :p",
        m=-9,
        g=game_id,
        p=mate_row,
    )
    await _tag(db_session, game_id, flaw_ply, side, depth=PV_CAP_PLIES - 1, line_plies=PV_CAP_PLIES)
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", check)}
    assert _counts(rows, "engine", check) == (1, 1, "WARN")

    # The depth the fix writes, the mating move's index, is quiet on the same line.
    await _tag(db_session, game_id, flaw_ply, side, depth=16, line_plies=PV_CAP_PLIES)
    assert not _warn_lines(await _run(db_session, only=_ONLY))


@pytest.mark.parametrize(
    ("side", "flaw_ply", "check"),
    [("allowed", _ALLOWED_PLY, L_ALLOWED), ("missed", _MISSED_PLY, L_MISSED)],
)
async def test_whole_mate_line_shorter_than_the_score_says_is_quiet(
    db_session: AsyncSession, side: str, flaw_ply: int, check: str
) -> None:
    """A stored line that ends before the cap is a whole mate: its last ply is the depth,
    whatever distance the score of another search gives."""
    game_id = await _mate_game(db_session)
    mate_row = flaw_ply if side == "allowed" else flaw_ply - 1
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = -6 WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=mate_row,
    )
    await _tag(db_session, game_id, flaw_ply, side, depth=8, line_plies=9)
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "engine", check) == (0, 1, "ok")

    # One ply short of the line's end is neither the score's depth nor the line's.
    await _tag(db_session, game_id, flaw_ply, side, depth=7, line_plies=9)
    assert _warn_lines(await _run(db_session, only=_ONLY)) == {("engine", check)}
    # And without the stored line there is nothing to excuse the depth with.
    await _tag(db_session, game_id, flaw_ply, side, depth=8, line_plies=9)
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = NULL WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=flaw_ply + 1 if side == "allowed" else flaw_ply,
    )
    assert _warn_lines(await _run(db_session, only=_ONLY)) == {("engine", check)}


@pytest.mark.parametrize(
    ("side", "flaw_ply", "check"),
    [("allowed", _ALLOWED_PLY, L_ALLOWED), ("missed", _MISSED_PLY, L_MISSED)],
)
async def test_mate_tag_read_from_the_neighbouring_row_warns(
    db_session: AsyncSession, side: str, flaw_ply: int, check: str
) -> None:
    """Incident 19: the mate score was read one row off. A tag whose depth fits the score
    of the row after the right one, and not the right one, is reported."""
    game_id = await _mate_game(db_session)
    mate_row = flaw_ply if side == "allowed" else flaw_ply - 1
    # The right row says mate in 5, the row after it mate in 2 (the allowed baseline) or a
    # centipawn score (the missed baseline). The tag carries the depth of a mate in 2.
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = -5 WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=mate_row,
    )
    await _tag(db_session, game_id, flaw_ply, side, depth=2, line_plies=PV_CAP_PLIES)
    rows = await _run(db_session, only=_ONLY)
    assert (("engine", check)) in _warn_lines(rows)


async def test_mate_tag_without_a_mate_score_or_with_the_other_sides_warns(
    db_session: AsyncSession,
) -> None:
    game_id = await _mate_game(db_session)
    # A fork tag elsewhere is not a mate tag, whatever its depth.
    await _tag(
        db_session, game_id, _ALLOWED_PLY, "missed", depth=9, line_plies=3, motif=_FORK_MOTIF
    )
    assert not _warn_lines(await _run(db_session, only=_ONLY))

    # The mate is for the mover instead of against: the allowed tag has no mate to show.
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = 3 WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=_ALLOWED_PLY,
    )
    rows = await _run(db_session, only=_ONLY)
    assert ("engine", L_ALLOWED) in _warn_lines(rows)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = -3 WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=_ALLOWED_PLY,
    )

    # A centipawn score where the missed tag's mate should be.
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = NULL, eval_cp = -900 WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=_MISSED_PLY - 1,
    )
    rows = await _run(db_session, only=_ONLY)
    assert ("engine", L_MISSED) in _warn_lines(rows)

    # And a mate for the other side there (the mover at the missed flaw is Black).
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = 2, eval_cp = NULL WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=_MISSED_PLY - 1,
    )
    rows = await _run(db_session, only=_ONLY)
    assert ("engine", L_MISSED) in _warn_lines(rows)


async def test_allowed_line_is_not_borrowed_from_beyond_a_gap(db_session: AsyncSession) -> None:
    """The allowed line is the one of row ply + 1. When that row is missing, a whole short
    line two rows on does not excuse a depth the mate score does not give."""
    game_id = await _mate_game(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = -6 WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=_ALLOWED_PLY,
    )
    await _tag(db_session, game_id, _ALLOWED_PLY, "allowed", depth=8, line_plies=9)
    assert not _warn_lines(await _run(db_session, only=_ONLY))
    await _sql(
        db_session,
        "UPDATE game_positions SET pv = :pv WHERE game_id = :g AND ply = :p",
        pv=_moves(9),
        g=game_id,
        p=_ALLOWED_PLY + 2,
    )
    await _sql(
        db_session,
        "DELETE FROM game_positions WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=_ALLOWED_PLY + 1,
    )
    assert ("engine", L_ALLOWED) in _warn_lines(await _run(db_session, only=_ONLY))


@pytest.mark.parametrize("motif", sorted(_MATE_MOTIF_INTS))
async def test_every_mate_motif_is_held_to_the_rule(db_session: AsyncSession, motif: int) -> None:
    game_id = await _mate_game(db_session)
    await _tag(
        db_session, game_id, _ALLOWED_PLY, "allowed", depth=3, line_plies=PV_CAP_PLIES, motif=motif
    )
    assert _warn_lines(await _run(db_session, only=_ONLY)) == {("engine", L_ALLOWED)}


async def test_mate_tags_going_missing_warn_on_the_share(db_session: AsyncSession) -> None:
    """A flaw that walks into a forced mate and carries no mate tag: the minimum share."""
    game_id = await _mate_game(db_session)
    await _sql(
        db_session,
        "UPDATE game_flaws SET allowed_tactic_motif = NULL, allowed_tactic_depth = NULL "
        "WHERE game_id = :g AND ply = :p",
        g=game_id,
        p=_ALLOWED_PLY,
    )
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("engine", L_TAGGED)}
    assert _counts(rows, "engine", L_TAGGED) == (0, 1, "WARN")
    # At the real floor one flaw is not judged.
    floor = _script_constants()["CANARY_MIN_RESULT_GAMES"]
    rows = await _run(db_session, {"CANARY_MIN_RESULT_GAMES": floor}, only=_ONLY)
    assert _counts(rows, "engine", L_TAGGED) == (0, 1, "low n")


# --------------------------------------------------------------------------------------
# Canary m: lichess evals against the PGN
# --------------------------------------------------------------------------------------

# Mate scores, a negative score and values beyond the import's clamps on both sides (stored
# as the clamp value).
_LICHESS_EVALS: list[Eval] = [
    (17, None),
    (-150, None),
    (0, None),
    (EVAL_CP_MAX_ABS, None),
    (None, 3),
    (None, -2),
    (None, EVAL_MATE_MAX_ABS),
    (45, None),
    (-EVAL_CP_MAX_ABS, None),
    (None, -EVAL_MATE_MAX_ABS),
]
_LICHESS_TOKENS = {3: "152.65", 6: "#250", 8: "-152.65", 9: "#-250"}


async def _lichess_game(session: AsyncSession, **columns: Any) -> int:
    await _users(session)
    columns.setdefault("pgn", _pgn(_LICHESS_EVALS, _LICHESS_TOKENS))
    game_id, _ = await _consistent_game(
        session, await _future(session), _LICHESS_EVALS, lichess_eval=True, **columns
    )
    return game_id


async def test_lichess_evals_that_equal_the_pgn_are_quiet(db_session: AsyncSession) -> None:
    """Centipawns, mates, a zero, and both clamps: every stored eval is the PGN's."""
    await _lichess_game(db_session)
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "lichess-eval", M_DIFFER) == (0, len(_LICHESS_EVALS), "ok")
    assert _counts(rows, "lichess-eval", M_GAMES) == (0, 1, "info")
    assert _counts(rows, "lichess-eval", M_UNPARSED) == (0, 1, "ok")
    # The engine population has no such lines.
    assert not [
        line for line in rows[_BLOCK] if line["games"] == "engine" and "PGN" in line["check"]
    ]


@pytest.mark.parametrize(
    ("ply", "cp", "mate"),
    [
        (0, 18, None),  # another centipawn value
        (1, 150, None),  # the sign
        (4, None, -3),  # the mate's sign
        (4, 300, None),  # a centipawn score where the PGN has a mate
        (2, None, 4),  # a mate where the PGN has a centipawn score
        (5, None, None),  # nothing stored where the PGN has a mate
        (0, None, None),  # nothing stored where the PGN has a centipawn score
        (3, None, None),  # nothing stored where the PGN's score is beyond the clamp
        (6, None, None),  # nothing stored where the PGN's mate is beyond the clamp
        (0, 17, 3),  # the PGN's centipawn score with a mate beside it
        (4, 500, 3),  # the PGN's mate with a centipawn score beside it
    ],
)
async def test_one_stored_eval_that_differs_from_the_pgn_warns(
    db_session: AsyncSession, ply: int, cp: int | None, mate: int | None
) -> None:
    game_id = await _lichess_game(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = :cp, eval_mate = :mate WHERE game_id = :g AND ply = :p",
        cp=cp,
        mate=mate,
        g=game_id,
        p=ply,
    )
    rows = await _run(db_session, only=_ONLY)
    assert ("lichess-eval", M_DIFFER) in _warn_lines(rows)
    assert _counts(rows, "lichess-eval", M_DIFFER) == (1, len(_LICHESS_EVALS), "WARN")
    assert _counts(rows, "lichess-eval", M_GAMES) == (1, 1, "info")


async def test_engine_evals_written_over_a_lichess_eval_game_warn(db_session: AsyncSession) -> None:
    """Incident 16: our engine's evals in a game that still says its evals are lichess's."""
    game_id = await _lichess_game(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = coalesce(eval_cp, 0) / 2 - 23, eval_mate = NULL "
        "WHERE game_id = :g AND ply < :n",
        g=game_id,
        n=len(_LICHESS_EVALS),
    )
    rows = await _run(db_session, only=_ONLY)
    differ, of, verdict = _counts(rows, "lichess-eval", M_DIFFER)
    assert (differ, of, verdict) == (len(_LICHESS_EVALS), len(_LICHESS_EVALS), "WARN")


async def test_pgn_eval_beyond_the_position_rows_counts_as_differing(
    db_session: AsyncSession,
) -> None:
    game_id = await _lichess_game(db_session)
    await _sql(
        db_session,
        "DELETE FROM game_positions WHERE game_id = :g AND ply >= :p",
        g=game_id,
        p=len(_LICHESS_EVALS) - 1,
    )
    rows = await _run(db_session, only=_ONLY)
    assert _counts(rows, "lichess-eval", M_DIFFER) == (1, len(_LICHESS_EVALS), "WARN")


async def test_move_without_an_eval_comment_does_not_shift_the_later_ones(
    db_session: AsyncSession,
) -> None:
    """Old lichess PGNs lack a comment on some moves mid-game, and the import leaves those
    rows without an eval. The comments after the gap still belong to their own moves."""
    await _users(db_session)
    bare = frozenset({2, 5})
    evals: list[Eval] = [
        (None, None) if ply in bare else pair for ply, pair in enumerate(_LICHESS_EVALS)
    ]
    game_id, _ = await _consistent_game(
        db_session,
        await _future(db_session),
        evals,
        lichess_eval=True,
        pgn=_pgn(_LICHESS_EVALS, _LICHESS_TOKENS, bare),
    )
    judged = len(_LICHESS_EVALS) - len(bare)
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "lichess-eval", M_DIFFER) == (0, judged, "ok")
    assert _counts(rows, "lichess-eval", M_UNPARSED) == (0, 1, "ok")

    # A stored eval on a move without a comment is not judged, one after the gap is.
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = 77 WHERE game_id = :g AND ply IN (2, 7)",
        g=game_id,
    )
    rows = await _run(db_session, only=_ONLY)
    assert _counts(rows, "lichess-eval", M_DIFFER) == (1, judged, "WARN")


async def test_stored_eval_from_before_the_import_clamp_is_quiet(db_session: AsyncSession) -> None:
    """Rows imported before 2026-04-30 hold the raw value of an eval beyond the clamp."""
    game_id = await _lichess_game(db_session)
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = 15265 WHERE game_id = :g AND ply = 3",
        g=game_id,
    )
    await _sql(
        db_session,
        "UPDATE game_positions SET eval_mate = -250 WHERE game_id = :g AND ply = 9",
        g=game_id,
    )
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "lichess-eval", M_DIFFER) == (0, len(_LICHESS_EVALS), "ok")


async def test_pgn_without_an_eval_comment_warns_as_unparsed(db_session: AsyncSession) -> None:
    """A lichess-eval game has evals in its PGN by definition. When none is found, the
    comparison read nothing: that must not print as a healthy 0 of 0."""
    await _lichess_game(
        db_session, pgn=_pgn(_LICHESS_EVALS, bare=frozenset(range(len(_LICHESS_EVALS))))
    )
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("lichess-eval", M_UNPARSED)}
    assert _counts(rows, "lichess-eval", M_UNPARSED) == (1, 1, "WARN")
    assert _counts(rows, "lichess-eval", M_DIFFER) == (0, 0, "ok")


async def test_eval_comment_that_is_not_a_number_warns_as_unparsed(
    db_session: AsyncSession,
) -> None:
    """An eval the check cannot read is not skipped in silence (and is never cast)."""
    await _lichess_game(db_session, pgn=_pgn(_LICHESS_EVALS, {**_LICHESS_TOKENS, 1: "n/a"}))
    rows = await _run(db_session, only=_ONLY)
    assert _warn_lines(rows) == {("lichess-eval", M_UNPARSED)}
    assert _counts(rows, "lichess-eval", M_DIFFER) == (0, len(_LICHESS_EVALS) - 1, "ok")


async def test_pgn_with_another_number_of_moves_warns_as_unparsed(
    db_session: AsyncSession,
) -> None:
    """When the movetext does not give as many moves as the game has, the n-th move is not
    known to be row n - 1."""
    await _lichess_game(db_session, pgn=_pgn(_LICHESS_EVALS[:-2], _LICHESS_TOKENS))
    rows = await _run(db_session, only=_ONLY)
    assert ("lichess-eval", M_UNPARSED) in _warn_lines(rows)
    assert _counts(rows, "lichess-eval", M_UNPARSED) == (1, 1, "WARN")


async def test_eval_comment_with_a_depth_is_read_by_its_value(db_session: AsyncSession) -> None:
    """`[%eval 0.17,18]` is the eval 0.17 at depth 18, and the eval is found wherever it
    stands in the comment."""
    pgn = _pgn(_LICHESS_EVALS, {**_LICHESS_TOKENS, 0: "0.17,18"})
    clock_first = "{ [%clk 0:05:00] [%eval -1.50] }"
    assert "{ [%eval -1.50] [%clk 0:05:00] }" in pgn
    pgn = pgn.replace("{ [%eval -1.50] [%clk 0:05:00] }", clock_first)
    await _lichess_game(db_session, pgn=pgn)
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "lichess-eval", M_DIFFER) == (0, len(_LICHESS_EVALS), "ok")


async def test_eval_comments_in_an_engine_game_are_not_read(db_session: AsyncSession) -> None:
    """Only a game whose evals are lichess's is held to its PGN."""
    await _users(db_session)
    evals = [(cp + 300 if cp is not None else None, mate) for cp, mate in _QUIET]
    await _consistent_game(db_session, await _future(db_session), _QUIET, pgn=_pgn(evals))
    rows = await _run(db_session, only=_ONLY)
    assert {line["games"] for line in rows[_BLOCK]} == {"engine"}
    assert not _warn_lines(rows)


# --------------------------------------------------------------------------------------
# Populations
# --------------------------------------------------------------------------------------


async def test_guest_games_are_not_read(db_session: AsyncSession) -> None:
    await _users(db_session)
    game_id, _ = await _consistent_game(
        db_session, await _future(db_session), _TWO_FLAWS, user_id=_GUEST_ID
    )
    await _sql(db_session, "DELETE FROM game_flaws WHERE game_id = :g", g=game_id)
    rows = await _run(db_session, only=_ONLY)
    assert {line["verdict"] for line in rows[_BLOCK]} == {"no games"}


async def test_mate_tags_of_lichess_eval_games_are_shown_and_not_judged(
    db_session: AsyncSession,
) -> None:
    """In a lichess-eval game the mate score is lichess's and the line is our engine's: a
    tag the rule rejects is not a defect there, so the two tag lines print info."""
    game_id = await _mate_game(db_session, lichess_eval=True, pgn=_pgn(_MATE_GAME))
    await _tag(db_session, game_id, _ALLOWED_PLY, "allowed", depth=11, line_plies=PV_CAP_PLIES)
    await _tag(db_session, game_id, _MISSED_PLY, "missed", depth=11, line_plies=PV_CAP_PLIES)
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "lichess-eval", L_ALLOWED) == (1, 1, "info")
    assert _counts(rows, "lichess-eval", L_MISSED) == (1, 1, "info")


async def test_each_population_of_the_day_has_its_own_window(db_session: AsyncSession) -> None:
    """The engine window and the lichess-eval window are two constants, and the engine
    window also starts no earlier than CANARY_NOT_BEFORE."""
    await _users(db_session)
    stamp = await _future(db_session)
    await _consistent_game(db_session, stamp, _TWO_FLAWS)
    await _consistent_game(
        db_session,
        stamp,
        _LICHESS_EVALS,
        lichess_eval=True,
        pgn=_pgn(_LICHESS_EVALS, _LICHESS_TOKENS),
    )
    closed = "-" + str(366 * 24 * 20)  # a window that opens 20 years from now

    def populations(rows: Rows) -> set[str]:
        return {line["games"] for line in rows[_BLOCK] if line["verdict"] != "no games"}

    assert populations(await _run(db_session, only=_ONLY)) == {"engine", "lichess-eval"}
    rows = await _run(db_session, {"CANARY_WINDOW_HOURS": closed}, only=_ONLY)
    assert populations(rows) == {"lichess-eval"}
    rows = await _run(db_session, {"CANARY_LICHESS_WINDOW_HOURS": closed}, only=_ONLY)
    assert populations(rows) == {"engine"}
    rows = await _run(db_session, {"CANARY_NOT_BEFORE": "2100-01-01 00:00:00+00"}, only=_ONLY)
    assert populations(rows) == {"lichess-eval"}


async def test_sampled_game_from_before_the_not_before_date_is_an_older_game(
    db_session: AsyncSession,
) -> None:
    """A game completed before CANARY_NOT_BEFORE is not one of the day's games, where one
    finding warns. In the slice it is read like any other old game."""
    await _two_flaw_game(db_session, id=await _sampled_id(db_session))
    overrides = {**_SAMPLE, "CANARY_NOT_BEFORE": "2100-01-01 00:00:00+00"}
    rows = await _run(db_session, overrides, only=_ONLY)
    assert _counts(rows, "older engine", K_GAMES) == (0, 1, "ok")
    assert _counts(rows, "engine", K_GAMES) == (0, 0, "no games")


async def test_attempt_cap_games_are_counted_apart_and_never_warn(db_session: AsyncSession) -> None:
    cap = int(_script_constants()["CANARY_CAP_ATTEMPTS"])
    game_id = await _two_flaw_game(db_session, full_eval_attempts=cap)
    await _sql(db_session, "DELETE FROM game_flaws WHERE game_id = :g AND ply = 4", g=game_id)
    rows = await _run(db_session, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "attempt cap", K_MISSING) == (1, 2, "info")
    assert _counts(rows, "engine", K_MISSING) == (0, 0, "no games")
    # One attempt below the cap it is an engine game.
    await _sql(
        db_session, "UPDATE games SET full_eval_attempts = :a WHERE id = :g", a=cap - 1, g=game_id
    )
    assert _warn_lines(await _run(db_session, only=_ONLY)) == {("engine", K_MISSING)}


async def test_old_game_outside_the_slice_is_not_read(db_session: AsyncSession) -> None:
    # An explicit id one off the slice: a sequence id could be the day number on one date.
    game_id = await _two_flaw_game(
        db_session, id=await _sampled_id(db_session) + 1, full_evals_completed_at=_LONG_AGO
    )
    await _sql(db_session, "DELETE FROM game_flaws WHERE game_id = :g", g=game_id)
    for overrides in (None, _SAMPLE):
        rows = await _run(db_session, overrides, only=_ONLY)
        assert {line["verdict"] for line in rows[_BLOCK]} == {"no games"}


async def test_old_game_in_the_slice_is_read_as_an_older_game(db_session: AsyncSession) -> None:
    """The sample reads a game whatever its stamps say, which no other canary does. Its k
    lines are shown and the share of games is judged."""
    game_id = await _two_flaw_game(
        db_session, id=await _sampled_id(db_session), full_evals_completed_at=_LONG_AGO
    )
    rows = await _run(db_session, _SAMPLE, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "older engine", K_MISSING) == (0, 2, "info")
    assert _counts(rows, "older engine", K_GAMES) == (0, 1, "ok")
    assert _counts(rows, "engine", K_GAMES) == (0, 0, "no games")

    await _sql(db_session, "DELETE FROM game_flaws WHERE game_id = :g AND ply = 4", g=game_id)
    rows = await _run(db_session, _SAMPLE, only=_ONLY)
    assert _warn_lines(rows) == {("older engine", K_GAMES)}
    assert _counts(rows, "older engine", K_MISSING) == (1, 2, "info")
    assert _counts(rows, "older engine", K_GAMES) == (1, 1, "WARN")
    # At the real floor one game is not judged.
    floor = _script_constants()["CANARY_MIN_GAMES"]
    rows = await _run(db_session, {**_SAMPLE, "CANARY_MIN_GAMES": floor}, only=_ONLY)
    assert _counts(rows, "older engine", K_GAMES) == (1, 1, "low n")


async def test_share_of_older_games_is_judged_against_its_threshold(
    db_session: AsyncSession,
) -> None:
    """One inconsistent game among 120 is 0.83%: quiet at the threshold of 1%, a WARN
    once a second one makes it 1.67%."""
    assert _script_constants()["CANARY_SAMPLE_FLAW_EVAL_GAMES_WARN_PCT"] == "1"
    await _users(db_session)
    stamp = await _future(db_session)
    ids: list[int] = []
    for nth in range(1, 121):
        game_id, _ = await _consistent_game(
            db_session,
            stamp,
            _TWO_FLAWS,
            id=await _sampled_id(db_session, nth),
            full_evals_completed_at=_LONG_AGO,
        )
        ids.append(game_id)
    await _sql(db_session, "DELETE FROM game_flaws WHERE game_id = :g AND ply = 4", g=ids[0])
    rows = await _run(db_session, _SAMPLE, only=_ONLY)
    assert _counts(rows, "older engine", K_GAMES) == (1, 120, "ok")
    await _sql(db_session, "DELETE FROM game_flaws WHERE game_id = :g AND ply = 4", g=ids[1])
    rows = await _run(db_session, _SAMPLE, only=_ONLY)
    assert _counts(rows, "older engine", K_GAMES) == (2, 120, "WARN")


async def test_game_of_the_day_that_is_also_in_the_slice_is_counted_once(
    db_session: AsyncSession,
) -> None:
    await _two_flaw_game(db_session, id=await _sampled_id(db_session))
    rows = await _run(db_session, _SAMPLE, only=_ONLY)
    assert {line["games"] for line in rows[_BLOCK]} == {"engine"}
    assert _counts(rows, "engine", K_GAMES) == (0, 1, "info")


async def test_older_lichess_eval_game_is_held_to_its_pgn(
    db_session: AsyncSession,
) -> None:
    game_id = await _lichess_game(
        db_session, id=await _sampled_id(db_session), full_evals_completed_at=_LONG_AGO
    )
    rows = await _run(db_session, _SAMPLE, only=_ONLY)
    assert not _warn_lines(rows)
    assert _counts(rows, "older lichess-eval", M_DIFFER) == (0, len(_LICHESS_EVALS), "ok")
    assert not [line for line in rows[_BLOCK] if line["games"] == "lichess-eval"]

    await _sql(
        db_session,
        "UPDATE game_positions SET eval_cp = 99 WHERE game_id = :g AND ply = 0",
        g=game_id,
    )
    rows = await _run(db_session, _SAMPLE, only=_ONLY)
    assert ("older lichess-eval", M_DIFFER) in _warn_lines(rows)


async def test_older_game_with_a_mate_tag_off_warns_above_its_tolerance(
    db_session: AsyncSession,
) -> None:
    """The older sample is judged against its own threshold (1%, DATA-GAPS #27): one tag off
    among one is 100%, quiet only when the threshold is raised to 100."""
    assert _script_constants()["CANARY_SAMPLE_MATE_TAG_MISMATCH_WARN_PCT"] == "1"
    game_id = await _mate_game(
        db_session, id=await _sampled_id(db_session), full_evals_completed_at=_LONG_AGO
    )
    assert not _warn_lines(await _run(db_session, _SAMPLE, only=_ONLY))
    await _tag(db_session, game_id, _ALLOWED_PLY, "allowed", depth=11, line_plies=PV_CAP_PLIES)
    rows = await _run(db_session, _SAMPLE, only=_ONLY)
    assert _warn_lines(rows) == {("older engine", L_ALLOWED)}
    tolerant = {**_SAMPLE, "CANARY_SAMPLE_MATE_TAG_MISMATCH_WARN_PCT": "100"}
    rows = await _run(db_session, tolerant, only=_ONLY)
    assert _counts(rows, "older engine", L_ALLOWED) == (1, 1, "ok")


async def test_games_of_the_day_keep_zero_tolerance_on_mate_tags(
    db_session: AsyncSession,
) -> None:
    """The older sample's tolerance does not reach the games of the day."""
    game_id = await _mate_game(db_session)
    await _tag(db_session, game_id, _ALLOWED_PLY, "allowed", depth=11, line_plies=PV_CAP_PLIES)
    tolerant = {**_SAMPLE, "CANARY_SAMPLE_MATE_TAG_MISMATCH_WARN_PCT": "100"}
    rows = await _run(db_session, tolerant, only=_ONLY)
    assert _warn_lines(rows) == {("engine", L_ALLOWED)}


# --------------------------------------------------------------------------------------
# The constants the SQL repeats
# --------------------------------------------------------------------------------------


def test_classifier_constants_in_the_script_equal_the_python_ones() -> None:
    """These constants are the rule, not thresholds: a change in the code must reach them."""
    constants = _script_constants()
    assert float(constants["CANARY_FLAW_ES_K"]) == LICHESS_K
    assert float(constants["CANARY_FLAW_MISTAKE_DROP"]) == MISTAKE_DROP
    assert float(constants["CANARY_FLAW_BLUNDER_DROP"]) == BLUNDER_DROP
    assert int(constants["CANARY_FLAW_MATE_LOPSIDED_CP"]) == MATE_LADDER_LOPSIDED_CP
    assert int(constants["CANARY_FLAW_MATE_DECIDED_CP"]) == MATE_LADDER_DECIDED_CP
    assert int(constants["CANARY_PGN_EVAL_CP_CLAMP"]) == EVAL_CP_MAX_ABS
    assert int(constants["CANARY_PGN_EVAL_MATE_CLAMP"]) == EVAL_MATE_MAX_ABS
    assert int(constants["CANARY_LINE_CAP_PLIES"]) == PV_CAP_PLIES


def test_mate_motif_ids_in_the_sql_are_the_detectors_mate_family() -> None:
    lists = re.findall(r"_tactic_motif IN \(([0-9, ]+)\)", _CANARY_SQL.read_text())
    assert len(lists) == 2, "one list for the allowed tag and one for the missed tag"
    for found in lists:
        assert {int(value) for value in found.split(",")} == set(_MATE_MOTIF_INTS)
