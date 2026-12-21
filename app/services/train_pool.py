"""Pool-entry SQL assembly for Train.

A user's own qualifying blunder becomes a `drill_items` candidate
when (a) the mover is the user (ply-parity via `player_only_gate` —
`app/repositories/query_utils.py` documents a prior off-by-one bug in this
exact area; NEVER hand-roll `ply % 2`), (b) it is a blunder
(`game_flaws.severity == 2`), (c) an answer key exists — a NON-EMPTY
`game_flaws.missed_pv_lines` array (see `answer_key_present`; a non-NULL but
EMPTY `[]` array is the eval pipeline's "un-fillable" sentinel and is
excluded exactly like true SQL NULL), and (d) the
PRE-flaw-move position clears the winnability floor.

Winnability floor eval source (LOAD-BEARING): `game_positions.eval_cp`
is post-move shifted — the eval AT row `ply` describes the position AFTER
move `ply`. The floor must read the PRIOR row's eval (`ply - 1`, the position
BEFORE the flaw move, which is what the puzzle actually presents), via
a correlated LATERAL lookup (`_prior_position_lateral`) — never the flaw ply's
own row. Do NOT reuse `library_repository.is_decided_lost`/`decided_lost_sql`:
that predicate is a stricter, differently-purposed "already decisively lost"
cutoff for tag suppression on the Flaws tab, not this feature's softer ~20-25%
expected-score floor.
"""

from __future__ import annotations

import datetime
import io
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal, TypeVar

import chess
import chess.pgn
from sqlalchemy import (
    Float,
    Integer,
    Select,
    and_,
    case,
    cast,
    column,
    exists,
    func,
    literal,
    or_,
    select,
    tablesample,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import undefer
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.selectable import CTE, LateralFromClause

from app.models.drill_solve import DrillSolve, DrillSource
from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.models.herring_pool import HerringPool
from app.models.user import User
from app.repositories.query_utils import (
    ANALYTICS_INCLUDED_PLATFORMS,
    mover_color_expr,
    player_only_gate,
)
from app.services.best_move_candidates import mover_color_for_ply
from app.services.eval_utils import LICHESS_K, eval_cp_to_expected_score
from app.services.flaws_service import (
    BLUNDER_DROP,
    INACCURACY_DROP,
    MATE_CP_EQUIVALENT,
    MISTAKE_DROP,
    classify_severity,
)

# Low end of the ~20-25% expected-score band for the winnability floor.
WINNABILITY_FLOOR_ES: float = 0.20

# A puzzle is "sharp" (second-best is itself a mistake) at exactly the
# same gap best_move_candidates.classify_best_move's C2 gate uses — no new magic
# number (MISTAKE_DROP reuse).
SHARP_GAP_ES: float = MISTAKE_DROP
# Phase 284 D-07: the lowest Maia best-move probability (at the blunderer's rating) of an
# only-one-move puzzle that is still served. See `difficulty_floor_admissible`.
HARD_SHARP_BEST_PROB_MIN: float = 0.15

# A Train puzzle is only fair when failing to find the best
# move actually costs something. `dead_band_admissible` notices the best-vs-
# second GAP but not whether the runner-up STILL leaves the mover clearly
# winning ("you were +6, best is +9, runner-up is +4" — a puzzle asking the
# user to distinguish two winning moves, not to avoid a real mistake). This
# constant is the GM's framing verbatim: "+2" pawns, expressed in centipawns
# because the blob stores cp.
#
# MEASURED against prod (2026-08-08, 795,267 candidates / 266 users): the +2
# rule removes 23.9% of the pool, 90.7% of the cut is soft (avoid-the-blunder)
# material, and the sharp share rises 31.9% -> 38.9%. 14,704 of the removed
# candidates have a runner-up that is outright mating for the mover.
# Starvation is negligible (median distinct games 462 -> 403; 2 users drop to
# zero, both already effectively empty and covered by the herring / foreign-
# blunder backfill). The seed's one open question — +2 vs +3 — is
# RESOLVED by the operator in favour of +2.
#
# `forcing_line_gate.STILL_WINNING_FLOOR_CP` is numerically identical (also
# 200) but is a DIFFERENT, independently retunable knob (a PV line-extension
# cutoff, not a selection predicate) — do NOT import or reuse it here; the
# coincidence is noted so a future reader does not "deduplicate" them.
SECOND_BEST_WINNING_FLOOR_CP: int = 200

# game_flaws.severity: 1=mistake, 2=blunder (game_flaws is M+B only, see
# app/models/game_flaw.py). Train's pool is blunders-only.
_SEVERITY_BLUNDER: int = 2

# Red herrings make up 25% of every session mix.
HERRING_SHARE: float = 0.25

# A composed Train session draws at most this many
# puzzles from any single game, SESSION-WIDE across both SR sources (due
# drill_items and fresh pool_entry_stmt picks combined via a shared
# per-game count). Several blunders from one game a few plies apart (a
# hanging piece not captured for several moves) produce near-identical
# puzzles in the same sitting. MEASURED (dev, 2026-07-28): own qualifying
# blunders average 2.41/game, 32% of games have 3+, max 12; prod's worst
# (game_id, due_date) drill_items cluster is 6. Cap-1 is viable: 154/156
# non-guest prod users with any qualifying blunder have >=5 DISTINCT games
# carrying one (median 1069) — the 2-user starvation edge case is already
# covered by the existing herring cross-backfill, so the cap never needs
# relaxing.
MAX_ITEMS_PER_GAME_PER_SESSION: int = 1

# The herring_pool generation-time loose
# band. A candidate qualifies when at least HERRING_MIN_QUALIFYING_MOVES of
# its 5-move ladder are within this many points of expected score of the best
# move (inclusive at the band — generation is deliberately permissive; the
# strict qualifier gate runs at query time, so thresholds stay
# retunable with zero re-analysis).
#
# MEASURED (2026-07-28): 298-300 real MultiPV-5-searched dev
# candidates per phase (opening/middlegame/endgame), PV0-to-PV1 expected-score
# gap. The ~0.10 anchor is CONFIRMED, not moved: at 0.10 ES, 94.0% (opening),
# 93.0% (middlegame), and 83.3% (endgame) of searched candidates already have
# a second move within the band (>= HERRING_MIN_QUALIFYING_MOVES=2 satisfied
# by PV0+PV1 alone) — loosening further to 0.15 only gains another ~1-5
# points per phase (e.g. endgame 83.3% -> 87.7%), so 0.10 is not leaving a
# meaningful slice of real several-fine-moves positions on the table. It
# stays comfortably (2x) above the query-time tight gate (INACCURACY_DROP =
# 0.05), the retunability headroom the loose band needs. Retunable without
# re-analysis — the ladder is stored raw.
HERRING_LOOSE_BAND_ES: float = 0.10
# A candidate needs at least this many "several fine moves" ladder
# entries (including the best move itself) to qualify at generation time.
HERRING_MIN_QUALIFYING_MOVES: int = 2
# The generator's tally target for a comfortably-qualifying pool row (informational
# threshold consumed by scripts/gen_red_herring_pool.py's accept/reject logging).
HERRING_PREFERRED_QUALIFYING_MOVES: int = 3
# The MultiPV-5 ladder size — every stored `HerringPool.ladder` has exactly this
# many entries (see ck_herring_pool_ladder_shape).
HERRING_LADDER_SIZE: int = 5
# Positions before this ply are excluded from the sampling frame — a red
# herring is a "several fine moves" MIDDLEGAME/endgame judgment call, not an
# opening-theory pick.
HERRING_MIN_PLY: int = 12
# Opening-phase rows need this ply (move 10+) to be generated or SERVED.
# HERRING_MIN_PLY alone did not keep the opening bucket out of book territory:
# on prod (2026-11-03) 1,619 of 1,668 opening rows sat at ply <= 16, median 13
# (moves 6-8). Opening-phase positions at ply >= 20 are still plentiful (a 0.2%
# sample of prod game_positions held ~3,300 within the |eval| pre-filter).
HERRING_MIN_OPENING_PLY: int = 20
# GamePosition.phase / HerringPool.phase code for the opening (Lichess Divider).
HERRING_OPENING_PHASE: int = 0
# Upper bound on the mover's best-move expected score for a SERVED herring:
# the mirror of WINNABILITY_FLOOR_ES. Above it the mover is already winning
# outright and "several fine moves" is trivially true (prod 2026-11-03: 310 of
# 5,000 rows, mostly endgame/middlegame, before this gate existed).
HERRING_MAX_BEST_ES: float = 1.0 - WINNABILITY_FLOOR_ES
# A plain, uncorrelated pre-filter on the sampled row's OWN stored eval_cp
# (never a self-join): |eval_cp| <= this many centipawns keeps the sampled
# frame roughly balanced instead of drawing mostly-decided positions. Off-by-one
# ply noise in the stored eval costs only a noisier candidate frame, nothing
# else — the real qualifier gate is the MultiPV-5 search.
HERRING_PREFILTER_ABS_CP: int = 200

# Consumed at QUERY time: the
# minimum PV0-to-PV4 expected-score gap a stored row must have to be SERVED.
# Excludes the degenerate "every legal move is fine" tail (dead-drawn,
# totally winning) that MultiPV-5 exists to catch and boolean-count designs
# cannot.
#
# MEASURED (2026-07-28): same 298-300-candidate-per-phase
# sample, PV0-to-PV4 gap. The bottom of the distribution (gap < 0.02 ES) is
# 24.8% (opening), 17.0% (middlegame), 29.0% (endgame) of searched
# candidates — the genuinely flat, no-real-decision positions. 0.02 trims
# that tail while retaining 71-83% of the population per phase; one bucket
# down (0.01) only trims 5.0-18.3% (too thin a cut, especially opening/
# middlegame), and one bucket up (0.03) starts cutting 30.3-40.3% — deep
# enough into the body of genuine several-fine-moves positions to risk
# under-serving. Retunable without
# re-analysis — this is a query-time bound over the raw stored ladder,
# never baked into what gets stored (stored-and-excluded, not
# generation-time-filtered).
HERRING_DEGENERATE_MIN_GAP_ES: float = 0.02

# A puzzle's ground-truth classification — "sharp" when the runner-up
# at node 0 is itself a mistake (only one move is right); "soft" otherwise
# (avoid-the-blunder). Never an entry gate — see classify_puzzle_type.
PuzzleType = Literal["sharp", "soft"]

# The WIRE puzzle type on the pre-attempt payload —
# PuzzleType plus the red-herring source.
TrainPuzzleType = Literal["sharp", "soft", "herring"]


def expected_score_sql(cp_col: Any, mate_col: Any, user_color_col: Any) -> ColumnElement[float]:
    """SQL twin of `eval_cp_to_expected_score` / `eval_mate_to_expected_score`.

    Expected score of a position from the user's POV as a SQLAlchemy Core
    expression. Option-B mate mapping (mate maps to ±MATE_CP_EQUIVALENT
    centipawns BEFORE the shared LICHESS_K sigmoid, mate takes priority over
    cp when both are present) — matches
    `app.services.best_move_candidates._es_sql`'s branch order exactly, so
    Train's winnability floor and the Library's gem/great classifier can
    never silently disagree on how a mate score converts.

    Its Python twin is `expected_score_for` below (Option-B mate mapping on top
    of `eval_cp_to_expected_score`).

    Args:
        cp_col: A column/expression resolving to a white-perspective
            centipawn eval, or NULL.
        mate_col: A column/expression resolving to a white-perspective
            mate-in-N eval, or NULL. Takes priority over cp_col when present.
        user_color_col: A column/expression resolving to 'white'/'black'.

    Returns:
        A SQLAlchemy ColumnElement[float] in (0, 1), or NULL when both
        cp_col and mate_col are NULL.
    """
    sign = case((user_color_col == "white", 1.0), else_=-1.0)
    mate_cp_equiv = case(
        (mate_col > 0, float(MATE_CP_EQUIVALENT)), else_=-float(MATE_CP_EQUIVALENT)
    )
    return case(
        (mate_col.isnot(None), 1.0 / (1.0 + func.exp(-LICHESS_K * sign * mate_cp_equiv))),
        (cp_col.isnot(None), 1.0 / (1.0 + func.exp(-LICHESS_K * sign * cp_col))),
        else_=literal(None),
    )


def expected_score_for(
    eval_cp: int | None, eval_mate: int | None, mover_color: Literal["white", "black"]
) -> float | None:
    """Python twin of `expected_score_sql` — mover-POV expected score for one
    (cp, mate) eval pair, or None when both are absent.

    Option-B mate mapping, matching `app.services.best_move_candidates.
    _eval_to_expected_score`'s branch order exactly: when `eval_mate` is
    present, map it to ±`MATE_CP_EQUIVALENT` centipawns and fall through to
    the shared sigmoid (mate takes priority over cp when both are present);
    otherwise use `eval_cp` directly. The sigmoid itself is
    `eval_cp_to_expected_score` — no second sigmoid is declared here. If
    either side of this Python/SQL pair changes, update the other — the same
    sync discipline `expected_score_sql`'s docstring documents.

    Args:
        eval_cp: White-perspective centipawn eval, or None.
        eval_mate: White-perspective mate-in-N distance, or None. Takes
            priority over eval_cp when both are present.
        mover_color: "white" or "black" — the position's mover.

    Returns:
        Expected score in (0, 1), or None when both eval_cp and eval_mate
        are None.
    """
    if eval_mate is not None:
        cp_equiv = MATE_CP_EQUIVALENT if eval_mate > 0 else -MATE_CP_EQUIVALENT
        return eval_cp_to_expected_score(cp_equiv, mover_color)
    if eval_cp is not None:
        return eval_cp_to_expected_score(eval_cp, mover_color)
    return None


def classify_puzzle_type(
    missed_pv_lines: list[Any] | None, mover_color: Literal["white", "black"]
) -> PuzzleType:
    """Classify a blunder's puzzle type from its node-0 best-vs-second gap.

    A classifier, NEVER an entry gate: a "soft" blunder still qualifies
    for the pool via `pool_entry_stmt` — it just becomes an avoid-the-blunder
    puzzle instead of a sharp one (see `test_soft_blob_still_enters_pool`).

    Reads node 0 of `missed_pv_lines` by index — no re-sorting of the blob.
    Node keys (see `GameFlaw.missed_pv_lines`'s model docstring): `b`/`bm` for
    the best move's (cp, mate), `s`/`sm` for the second-best's, both
    white-perspective; `su` is the second-best move's UCI string, or the
    empty-string sentinel when there is no legal second move at all (only one
    move can be right, so that node is unconditionally "sharp").

    `SHARP_GAP_ES` aliases `MISTAKE_DROP`: a sharp puzzle is exactly
    one where the runner-up is itself a mistake relative to the best move —
    no separate numeric literal is declared for this threshold.

    Returns "soft" — the non-leaking default that never raises — for every
    degenerate blob shape: None, an empty list, a non-dict node 0, or either
    expected score resolving to None (missing cp/mate on either side).
    Otherwise returns "sharp" when `best_es - second_es >= SHARP_GAP_ES`
    (inclusive boundary), else "soft".

    Args:
        missed_pv_lines: The `GameFlaw.missed_pv_lines` blob (a list of node
            dicts), or None/empty when no answer key is stored.
        mover_color: "white" or "black" — the flaw-maker's color, i.e. the
            mover at the position node 0 describes.

    Returns:
        "sharp" or "soft" — never raises.
    """
    if not missed_pv_lines:
        return "soft"
    node = missed_pv_lines[0]
    if not isinstance(node, dict):
        return "soft"
    if node.get("su") == "":
        return "sharp"
    best_es = expected_score_for(node.get("b"), node.get("bm"), mover_color)
    second_es = expected_score_for(node.get("s"), node.get("sm"), mover_color)
    if best_es is None or second_es is None:
        return "soft"
    return "sharp" if best_es - second_es >= SHARP_GAP_ES else "soft"


@dataclass(frozen=True)
class PuzzleAnswerKey:
    """The server's answer key for one puzzle.

    The single derivation shared by session composition and the solve
    path, so the two can never derive the key two different ways.

    `key_uci` is the move the puzzle is graded against (None = no usable key);
    `puzzle_type` is the wire type; `runner_up_uci` is the blob's
    second-best move for a SHARP SR item only, else None.
    """

    key_uci: str | None
    puzzle_type: TrainPuzzleType
    runner_up_uci: str | None


def _non_empty_str(value: object) -> str | None:
    """Return `value` when it is a non-empty str, else None."""
    return value if isinstance(value, str) and value else None


def _herring_key(ladder: list[Any] | None) -> str | None:
    """The red herring's key: `ladder[0].move_uci` (a deep-best-first ladder)."""
    if not ladder:
        return None
    top = ladder[0]
    if not isinstance(top, dict):
        return None
    return _non_empty_str(top.get("move_uci"))


def _sharp_runner_up(missed_pv_lines: list[Any] | None) -> str | None:
    """Node 0's `su` (white-POV second-best UCI), or None.

    The empty-string `su` is the "no legal second move" sentinel, so it
    reads as no runner-up.
    """
    if not missed_pv_lines:
        return None
    node = missed_pv_lines[0]
    if not isinstance(node, dict):
        return None
    return _non_empty_str(node.get("su"))


def answer_key_for(
    *,
    source: int,
    ply: int,
    missed_pv_lines: list[Any] | None,
    best_move: str | None,
    ladder: list[Any] | None,
) -> PuzzleAnswerKey:
    """Derive `(key, puzzle_type, runner_up)` for one puzzle from the data the server owns.

    Pure, never raises. Per source: a red herring's key is the top of its
    stored ladder (type "herring"); an SR item's or a foreign blunder's key is
    `game_positions.best_move` at the flaw ply (a foreign blunder reads the game
    owner's rows, the caller passes them), its type is
    `classify_puzzle_type(live blob, ply-parity mover)` (never a stored color,
    matching `_classify_and_certify_solve`), and its runner-up is the blob's
    `su` only when the type is "sharp".

    Callers pass `missed_pv_lines`/`best_move` only for an SR item or a foreign blunder and
    `ladder` only for a herring. Any other source, including the retired
    lichess filler (`LEGACY_SHARP_FILLER`, never served now), takes the SR
    branch on whatever it is given. A herring row can share (user, game, ply)
    with the user's own `game_flaws` row and must not be read as an SR blob.
    """
    if source == DrillSource.RED_HERRING:
        return PuzzleAnswerKey(_herring_key(ladder), "herring", None)
    puzzle_type = classify_puzzle_type(missed_pv_lines, mover_color_for_ply(ply))
    runner_up = _sharp_runner_up(missed_pv_lines) if puzzle_type == "sharp" else None
    return PuzzleAnswerKey(_non_empty_str(best_move), puzzle_type, runner_up)


def _legal_in(board: chess.Board, uci: str | None) -> str | None:
    """`uci` when it parses and is legal on `board`, else None."""
    if uci is None:
        return None
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        return None
    return uci if move in board.legal_moves else None


def legal_answer_key(key: PuzzleAnswerKey, fen: str) -> PuzzleAnswerKey:
    """Null any key / runner-up that is not a legal move in the served `fen`.

    A key the client cannot play is sent as null and the client falls back to
    today's root-search grading. An unparseable FEN nulls both. `puzzle_type`
    is never changed.
    """
    try:
        board = chess.Board(fen)
    except ValueError:
        return replace(key, key_uci=None, runner_up_uci=None)
    return replace(
        key,
        key_uci=_legal_in(board, key.key_uci),
        runner_up_uci=_legal_in(board, key.runner_up_uci),
    )


@dataclass(frozen=True)
class VettedMove:
    """One server-certified "also fine" alternative move.

    This is the DOMAIN value; its wire twin is `app.schemas.train.VettedMove`
    (deliberately the same name in a different module, mapped field-by-field
    at the router exactly as `RecordedSolve` maps to `SolveResponse`). The
    wire twin carries only `uci`/`quality`: `es_before`/`es_after` exist
    solely so `record_solve` can emit `graded_es_before`/`graded_es_after`
    for a key-move override without recomputing the expected scores.

    `es_before` is the BEST move's mover-POV expected score (the score the
    mover could have achieved); `es_after` is this move's own — both through
    the shared sigmoid (`expected_score_for`), never a second derivation.

    Quality "best" marks the deep BEST move itself, served on a soft puzzle
    alongside the certified second-best so the "several fine moves" copy is
    always backed by at least one displayable alternative (the client filters
    entries that coincide with its own best/played arrows). For a "best" entry
    `es_before == es_after` — the best move against itself, drop 0.
    """

    uci: str
    quality: Literal["best", "good", "inaccuracy"]
    es_before: float
    es_after: float


def _vetted_move(uci: str, best_es: float, move_es: float) -> VettedMove | None:
    """Certify one candidate move against the good band, or return None.

    The band is `best_es - move_es < INACCURACY_DROP` — STRICT `<`, the exact
    direction and constant `herring_stmt`'s qualifying subquery uses at serve
    time: `classify_severity` grades a drop as an inaccuracy at
    `drop >= INACCURACY_DROP` (boundary-inclusive), so a move exactly
    `INACCURACY_DROP` below the best is already an inaccuracy and must not be
    advertised as "also fine". No numeric threshold literal is declared here —
    both the band and the quality tier flow through the shared severity
    ladder's constants.

    `quality` comes from `classify_severity(best_es - move_es)`: a None
    severity maps to `"good"`, an `"inaccuracy"` severity maps to
    `"inaccuracy"`, any other severity returns None. Under today's strict
    band only `"good"` is reachable (the band excludes the whole inaccuracy
    range); the "inaccuracy" member exists so the wire shape mirrors the
    client's `TrainFineMove` and so the band stays retunable without a wire
    change.
    """
    if best_es - move_es >= INACCURACY_DROP:
        return None
    severity = classify_severity(best_es - move_es)
    if severity is None:
        return VettedMove(uci=uci, quality="good", es_before=best_es, es_after=move_es)
    if severity == "inaccuracy":
        return VettedMove(uci=uci, quality="inaccuracy", es_before=best_es, es_after=move_es)
    return None


def vetted_moves_from_pv_node(
    node: Any, mover_color: Literal["white", "black"], best_uci: str | None = None
) -> list[VettedMove]:
    """Server-certified "also fine" moves from one `missed_pv_lines` node.

    A pure-Python reader of an ALREADY-LOADED blob node — no SQL, and in
    particular no `jsonb_typeof` shape guard paired with an array function
    (the documented live crash `answer_key_present`'s docstring describes);
    shape tolerance is handled with plain `isinstance`/`get` below.

    Asymmetry with the ladder path (`vetted_moves_from_ladder`):
    `PvNode` stores no UCI for the BEST move (only `b`/`bm` evals) — which is
    why the best entry's UCI is supplied by the CALLER, from the already-
    stored `game_positions.best_move` for the flaw's own ply (decision-keyed:
    row `ply`'s OWN best move for the pre-move position). No blob/worker-
    pipeline change. A SHARP puzzle falls out EMPTY
    through this same predicate with no `puzzle_type` branch anywhere:
    `classify_puzzle_type`'s sharp gate (`>= SHARP_GAP_ES`, which aliases
    `MISTAKE_DROP`) is strictly outside the good band, so a sharp node's `su`
    can never clear `_vetted_move` — and the lone-best fallback (see
    the fix-site comment below) re-applies that exact same sharp gate, so a
    sharp node never serves a lone best entry either.

    Returns `[]` — never raises — for every degenerate shape: a non-dict
    node, `su` absent or the empty-string sentinel (no legal second move),
    or either expected score resolving to None (missing cp/mate on either
    side).

    Args:
        node: `missed_pv_lines[0]` (a `PvNode`-shaped dict), or anything —
            degenerate shapes yield `[]`.
        mover_color: The flaw-maker's color — ply parity via
            `mover_color_for_ply(ply)` for an SR blob, NEVER a stored color
            column (see `pool_entry_stmt`'s parity rationale).
        best_uci: The deep best move's UCI (`game_positions.best_move` at the
            flaw ply), or None when unavailable (not yet backfilled, orphaned
            game link) — the list then degrades to today's su-only shape.

    Returns:
        Zero, one or two `VettedMove`s in the server's best-first order (a
        DOCUMENTED CONTRACT of the vetted list — callers must not re-sort):
        `[best, su]` when both are available, `[su]` when the best UCI is
        unknown, `[best]` when the `su` fails the good band but the node is
        still soft-shaped (gap `< SHARP_GAP_ES`) and the best UCI is known
        (a "soft" puzzle must never advertise "several fine moves"
        with zero servable alternatives), `[]` otherwise (sharp node, or an
        uncertified `su` with no known best UCI).
    """
    if not isinstance(node, dict):
        return []
    su = node.get("su")
    if not isinstance(su, str) or su == "":
        return []
    best_es = expected_score_for(node.get("b"), node.get("bm"), mover_color)
    second_es = expected_score_for(node.get("s"), node.get("sm"), mover_color)
    if best_es is None or second_es is None:
        return []
    vetted = _vetted_move(su, best_es, second_es)
    if vetted is None:
        # Bug-fix comment (2026-08-16): the best_uci
        # fallback below used to be gated behind su certification, but
        # `classify_puzzle_type`'s soft band (gap < SHARP_GAP_ES = 0.10) is
        # WIDER than `_vetted_move`'s good band (gap < INACCURACY_DROP =
        # 0.05) — a live su gap in [0.05, 0.10) (reachable when a background
        # reclassification rewrites the blob between session composition and
        # solve submission) left a puzzle still served as "soft" ("several
        # fine moves") with an EMPTY vetted list even when the deep best was
        # known. The best move is trivially certifiable (drop 0 against
        # itself), so serve it ALONE whenever the node is still soft-shaped.
        # The gate mirrors classify_puzzle_type's split exactly (strict
        # `< SHARP_GAP_ES`), keeping sharp nodes byte-identical: never a
        # lone best entry.
        if best_es - second_es < SHARP_GAP_ES and best_uci is not None and best_uci != "":
            return [VettedMove(uci=best_uci, quality="best", es_before=best_es, es_after=best_es)]
        return []
    # Bug-fix comment (2026-08-16): with only the
    # `su` served, a soft puzzle whose `su` coincided with the client's own
    # best/played move rendered an EMPTY "Also fine" row under the "several
    # fine moves" copy — the client display filter absorbed the sole entry.
    # Serving the deep best too guarantees at least one fine alternative is
    # displayable (or both fine moves are already on screen as the best and
    # played arrows). Best-first order; es_before == es_after for the best
    # move (drop 0 against itself). A stored best_move equal to `su` (data
    # inconsistency — best_move is the move whose eval is `b`) dedupes to the
    # su entry alone, today's exact behavior.
    if best_uci is not None and best_uci != "" and best_uci != su:
        best_entry = VettedMove(uci=best_uci, quality="best", es_before=best_es, es_after=best_es)
        return [best_entry, vetted]
    return [vetted]


@dataclass(frozen=True)
class ServerGradedMove:
    """A move whose grade the SERVER owns.

    Every vetted entry plus the sharp runner-up. Never displayed: the
    display list stays `SolveResponse.vetted_moves`, because a sharp runner-up
    is a mistake by construction and must not render as "Also fine".

    `es_before` is the best move's mover-POV expected score, `es_after` this
    move's own; `tier` is the recorded move quality.
    """

    uci: str
    tier: Literal["good", "inaccuracy", "wrong"]
    es_before: float
    es_after: float


def graded_moves_from_vetted(vetted: list[VettedMove]) -> list[ServerGradedMove]:
    """Map vetted entries to graded moves, order kept; "best" collapses to "good".

    "best" is the deep best move and is recorded as a plain "good" tier.
    """
    return [
        ServerGradedMove(
            uci=entry.uci,
            tier="inaccuracy" if entry.quality == "inaccuracy" else "good",
            es_before=entry.es_before,
            es_after=entry.es_after,
        )
        for entry in vetted
    ]


def sharp_runner_up_graded_move(
    node: Any, mover_color: Literal["white", "black"], *, key_uci: str | None
) -> ServerGradedMove | None:
    """Grade a sharp node's runner-up `su` from the blob's own b/s evals.

    The runner-up is graded the way a vetted move is: `classify_severity`
    of the best-vs-second gap (in practice "wrong", a sharp gap is
    `>= SHARP_GAP_ES` = MISTAKE_DROP). None for a non-dict node, an absent,
    empty or non-str `su`, a `su` equal to the key (the key is never graded as
    a mistake), or evals that do not resolve.
    """
    if not isinstance(node, dict):
        return None
    su = node.get("su")
    if not isinstance(su, str) or su == "" or su == key_uci:
        return None
    best_es = expected_score_for(node.get("b"), node.get("bm"), mover_color)
    second_es = expected_score_for(node.get("s"), node.get("sm"), mover_color)
    if best_es is None or second_es is None:
        return None
    severity = classify_severity(best_es - second_es)
    tier: Literal["good", "inaccuracy", "wrong"]
    if severity is None:
        tier = "good"
    elif severity == "inaccuracy":
        tier = "inaccuracy"
    else:
        tier = "wrong"
    return ServerGradedMove(uci=su, tier=tier, es_before=best_es, es_after=second_es)


def server_graded_moves_for(
    *,
    source: int,
    ply: int,
    missed_pv_lines: list[Any] | None,
    best_move: str | None,
    ladder: list[Any] | None,
    herring_mover_color: Literal["white", "black"] | None,
    key: PuzzleAnswerKey,
) -> list[ServerGradedMove]:
    """Every move whose grade the server owns, in first-match order.

    THE single derivation shared by session composition (the pre-attempt
    `TrainPuzzle.server_graded_moves`) and the solve path (`_resolve_grade`
    path 1), so the two lists are identical for the same blob/ladder read and
    cannot drift. Pure, never raises.

    Per source: a herring grades its stored ladder's good band (needs the
    STORED `herring_mover_color`, never ply parity; None gives `[]`); an SR item
    or a foreign blunder grades its blob's vetted entries
    (ply-parity mover) plus, for a sharp key, the runner-up appended AFTER them
    so the key wins a UCI tie. A None/empty blob gives `[]`.

    Takes the RAW (pre-legality) key from `answer_key_for` at both call sites,
    exactly as the solve path always has: it does NOT return `[]` for a null
    key (the solve path still grades a played `su` on a no-key soft puzzle).
    Legality and the no-key rule are the composition-only
    `legal_server_graded_moves`.
    """
    if source == DrillSource.RED_HERRING:
        if herring_mover_color is None:
            return []
        return graded_moves_from_vetted(vetted_moves_from_ladder(ladder, herring_mover_color))
    if not missed_pv_lines:
        return []
    mover = mover_color_for_ply(ply)
    node = missed_pv_lines[0]
    graded = graded_moves_from_vetted(vetted_moves_from_pv_node(node, mover, best_uci=best_move))
    if key.puzzle_type == "sharp":
        runner_up = sharp_runner_up_graded_move(node, mover, key_uci=key.key_uci)
        if runner_up is not None:
            graded.append(runner_up)
    return graded


def legal_server_graded_moves(
    moves: Sequence[ServerGradedMove], fen: str, *, legal_key_uci: str | None
) -> tuple[ServerGradedMove, ...]:
    """The composed set as served: legal in `fen`, empty without a legal key.

    A puzzle with no usable key sends no set (the client falls back to today's
    root-search grading), so `legal_key_uci is None` gives `()`; so does an
    unparseable FEN. Otherwise the entries playable in `fen`, order kept.
    """
    if legal_key_uci is None:
        return ()
    try:
        board = chess.Board(fen)
    except ValueError:
        return ()
    return tuple(move for move in moves if _legal_in(board, move.uci) is not None)


def answer_key_present(col: Any) -> ColumnElement[bool]:
    """True when `col` (a `missed_pv_lines`-shaped JSONB column) holds a
    genuinely usable answer key.

    Bug-fix comment (CLAUDE.md): the eval pipeline's sentinel write
    (`app/services/eval_apply.py`'s `_assemble_one_line_blob` /
    `_batch_update_flaw_pv_lines`) stores a non-NULL, EMPTY `[]` JSONB array
    for an answer-key line it could not fill (NULL prior-ply PV, or a PV walk
    shorter than 2 nodes). A bare `col.isnot(None)` test therefore admits a
    flaw with no usable answer key, though the pool requires a NON-EMPTY
    `missed_pv_lines` blob. This predicate closes that gap by requiring the
    value to be a JSON array AND not the empty-array literal.

    The `jsonb_typeof(col) == "array"` clause does double duty: it rejects
    the empty-array sentinel's siblings (a `null::jsonb` scalar, which can
    land in this column instead of true SQL NULL via the documented asyncpg
    None-binding gotcha — `project_asyncpg_jsonb_null_vs_sql_null`) as well
    as any other non-array JSONB shape.

    Every clause here is a TOTAL operator (`IS NOT NULL`, `jsonb_typeof`,
    `<>`) — deliberately NOT an array-element-count check gated by a
    preceding `jsonb_typeof` test. Verified directly against the dev DB:
    Postgres does not guarantee AND-clause evaluation order, so pairing
    `jsonb_typeof(...) = 'array'` with an array-count guard can still raise
    `cannot get array length of a scalar` when the planner evaluates the
    count function before the type guard. Do NOT "simplify"
    this back to a count-based form — it is a live crash, not a style
    preference.

    Args:
        col: A JSONB column/expression, typically `GameFlaw.missed_pv_lines`.

    Returns:
        A boolean SQLAlchemy expression: non-NULL, a JSON array, and not the
        empty-array literal.
    """
    empty_array = cast(literal("[]"), JSONB)
    return and_(col.isnot(None), func.jsonb_typeof(col) == "array", col != empty_array)


def dead_band_admissible(missed_pv_lines_col: Any, ply_col: Any) -> ColumnElement[bool]:
    """True when `missed_pv_lines_col`'s node-0 best-vs-second expected-score
    gap clears the dead band.

    The band is `[INACCURACY_DROP, BLUNDER_DROP)` — CLOSED at the lower edge,
    OPEN at the upper edge: a gap of exactly `INACCURACY_DROP` is EXCLUDED, a
    gap of exactly `BLUNDER_DROP` is KEPT and stays sharp. The 0.05 buffer
    (rather than the measured `ES_STABILITY_TOLERANCE` of 0.025) exists because
    the browser's Stockfish never clears its transposition table
    (see SEED-130), so evaluator 2's reading of a position depends on what
    that Worker slot searched before.

    BOTH degenerate node-0 shapes are excluded HERE, at the
    selection predicate, rather than in `classify_puzzle_type` — that
    function keeps its current return contract (it is a classifier, never an
    entry gate): the no-legal-second-move sentinel (`su == ""`) and an
    unreadable blob (a non-object node 0, or either expected score
    resolving to NULL).

    Callers MUST also apply `answer_key_present(missed_pv_lines_col)` in the
    same WHERE — this predicate assumes an already-validated non-NULL,
    non-empty JSON array (mirroring how `answer_key_pending`'s docstring
    cross-references its own sibling below).

    Mover color is derived from ply parity (`mover_color_expr`), never
    `Game.user_color` — every candidate row this predicate is ever applied to
    is already the user's OWN ply by construction (the player-only gate at
    pool entry), so ply parity and `Game.user_color` always agree for these
    rows. This let the SAME predicate serve a `Game`-join-free COUNT
    statement (`get_waiting_puzzle_count`'s due count, removed in Phase 269).

    The total-operator hazard `answer_key_present`'s docstring documents was
    checked and does not apply here: this predicate pairs a JSONB type test
    with plain index/field extraction, never with an array function, and
    every operator here returns NULL rather than raising on wrong-shaped
    input (verified against the dev DB during research).

    `b`/`s` are cast to a float type, not an integer type: the boundary tests
    construct `b` via the exact sigmoid inverse, which is a non-integer, and
    an integer cast of a non-integer text value raises in Postgres — exactly
    the crash `answer_key_present`'s total-operator discipline forbids.
    `bm`/`sm` (mate distances) stay integer-cast — they are whole numbers,
    only null-checked and sign-compared by `expected_score_sql`.

    Args:
        missed_pv_lines_col: A JSONB column/expression, typically
            `GameFlaw.missed_pv_lines` — already validated non-NULL/non-empty
            by `answer_key_present` in the same WHERE.
        ply_col: A column/expression resolving to the ply integer, typically
            `GameFlaw.ply`.

    Returns:
        A SQLAlchemy ColumnElement[bool]: True when node 0 is fully readable
        AND its best-vs-second gap is outside `[INACCURACY_DROP, BLUNDER_DROP)`.
    """
    node0 = missed_pv_lines_col[0]
    second_uci = node0["su"].astext
    mover_color = mover_color_expr(ply_col)
    best_es = expected_score_sql(
        cast(node0["b"].astext, Float), cast(node0["bm"].astext, Integer), mover_color
    )
    second_es = expected_score_sql(
        cast(node0["s"].astext, Float), cast(node0["sm"].astext, Integer), mover_color
    )
    gap = best_es - second_es
    return and_(
        func.jsonb_typeof(node0) == "object",
        second_uci.isnot(None),
        second_uci != "",
        best_es.isnot(None),
        second_es.isnot(None),
        or_(gap >= BLUNDER_DROP, gap < INACCURACY_DROP),
    )


def second_best_not_winning_admissible(
    missed_pv_lines_col: Any, ply_col: Any
) -> ColumnElement[bool]:
    """True when `missed_pv_lines_col`'s node-0 runner-up move does NOT leave
    the mover still clearly winning.

    Findings (derived from the code, not assumed):

    1. SIGN / COLOR. `s`/`sm` are WHITE-perspective (confirmed via
       `app/models/game_flaw.py`'s blob-shape comment: "s — second_cp
       (int | null): second-best-move eval in centipawns, WHITE-perspective"
       and `app/services/forcing_line_gate.py`'s `PvNode` TypedDict restating
       the same convention). Mover POV is derived from ply parity via
       `mover_color_expr(ply_col)`, exactly as `dead_band_admissible` does it
       — never `Game.user_color` — so this predicate also works without a
       `Game` join.
    2. PLY OFFSET. `app/services/eval_apply.py`'s `_build_line_blobs` sets
       `node0_ply = flaw_ply` for the "missed" line (`node0_ply = flaw_ply if
       line == "missed" else flaw_ply + 1`) and reads `pos_eval[node0_ply]` /
       `second_best_map[node0_ply]` directly — `pos_eval` is a
       POSITION-keyed map (the eval OF that ply's position). `_post_move_eval`
       (the SINGLE site of the eval-pipeline's +1 post-move storage shift,
       per its own docstring) is used only when writing `game_positions`
       rows, never when assembling `missed_pv_lines`/`allowed_pv_lines`
       blobs. So node 0 of `missed_pv_lines` is decision-ply-keyed: `b`/`s`
       are the MultiPV-1/MultiPV-2 scores AT the flaw's own decision
       position — exactly "if the mover plays the runner-up instead of the
       best move" — and NO offset correction is needed here.
    3. MATE. `sm` is white-perspective mate distance (positive = white is
       mating), matching `bm`'s convention. Mover-POV mate is the
       ply-parity-sign-flipped value, computed the same way `expected_score_sql`
       flips cp. A mate FOR the mover (mover-POV mate > 0) is the degenerate
       "still winning" case this predicate exists to catch and is EXCLUDED;
       a mate AGAINST the mover (mover-POV mate < 0) is KEPT. Mate takes
       priority over cp — checked as an independent OR branch, matching
       `expected_score_sql`'s branch order, so a node carrying both `sm` and
       `s` (mate takes priority even when `s` also happens to be populated)
       resolves on the mate branch regardless of `s`'s value.
    4. NULL. See the predicate contract below.

    Predicate contract — written in POSITIVE (admissible) form with explicit
    `IS NULL` guards, never a bare `NOT` over a NULL-yielding comparison (the
    seed's warning: a bare `s_mover_cp >= threshold` under a `NOT` yields NULL
    for the sentinel/unreadable rows and silently drops every one of them).
    Admissible is TRUE when:
    - `su` is the empty-string sentinel (no legal second move -> nothing can
      "still be winning" -> unconditionally admissible), OR
    - mover-POV mate is present AND is a mate AGAINST the mover, OR
    - mover-POV mate is absent AND (mover-POV `s` is NULL, i.e. unreadable
      and therefore unprovable, OR mover-POV `s` is strictly below
      `SECOND_BEST_WINNING_FLOOR_CP`).

    An unreadable node-0 (`s`/`sm` both NULL) is KEPT here, not dropped: this
    predicate is an EXCLUSION rule and cannot prove "still winning" from a
    NULL. Unreadable node-0 blobs are already excluded by
    `dead_band_admissible` running in the same WHERE (it requires
    `best_es.isnot(None)`/`second_es.isnot(None)`), so nothing leaks through
    this predicate alone — do not tighten this into a NULL-drops form.

    Callers MUST also apply `answer_key_present(missed_pv_lines_col)` (and,
    in practice, `dead_band_admissible`) in the same WHERE — this predicate
    assumes an already-validated non-NULL, non-empty JSON array, mirroring
    `dead_band_admissible`'s own cross-reference to `answer_key_present`.

    `s` is cast to Float, not Integer — same reasoning as
    `dead_band_admissible`'s `b`/`s` cast: an integer cast of a non-integer
    text value raises in Postgres. `sm` stays Integer-cast (a whole number,
    only null-checked and sign-compared).

    Args:
        missed_pv_lines_col: A JSONB column/expression, typically
            `GameFlaw.missed_pv_lines` — already validated non-NULL/non-empty
            by `answer_key_present` in the same WHERE.
        ply_col: A column/expression resolving to the ply integer, typically
            `GameFlaw.ply`.

    Returns:
        A SQLAlchemy ColumnElement[bool]: True when the node-0 runner-up does
        NOT leave the mover clearly winning (>= SECOND_BEST_WINNING_FLOOR_CP
        cp, or an outright mate for the mover).
    """
    node0 = missed_pv_lines_col[0]
    second_uci = node0["su"].astext
    mover_color = mover_color_expr(ply_col)
    second_cp = cast(node0["s"].astext, Float)
    second_mate = cast(node0["sm"].astext, Integer)
    cp_sign = case((mover_color == "white", 1.0), else_=-1.0)
    mate_sign = case((mover_color == "white", 1), else_=-1)
    second_cp_mover = cp_sign * second_cp
    second_mate_mover = mate_sign * second_mate
    return or_(
        second_uci == "",
        and_(second_mate.isnot(None), second_mate_mover < 0),
        and_(
            second_mate.is_(None),
            or_(second_cp.is_(None), second_cp_mover < SECOND_BEST_WINNING_FLOOR_CP),
        ),
    )


def difficulty_floor_admissible(
    missed_pv_lines_col: Any, ply_col: Any, best_prob_col: Any
) -> ColumnElement[bool]:
    """True unless the blunder is an only-one-move puzzle almost nobody at that level finds.

    Phase 284 D-07 (owner, 2026-12-21): an only-one-move puzzle whose best move Maia gives a
    probability below `HARD_SHARP_BEST_PROB_MIN` at the blunderer's rating is not served, at any
    level. On prod first attempts those puzzles are solved about a third of the time below 1200,
    at 1200 to 1799 and from 1800 up alike, and are about one puzzle in ten: the answer is an
    engine line, which teaches nothing. A several-moves puzzle is never dropped by this rule
    (other good moves pass, so the best move's probability understates how easy it is).

    "Only one move" is the classifier's rule (`classify_puzzle_type`, D-15): a best-vs-second
    expected-score gap of at least `SHARP_GAP_ES`, or no legal second move.

    Written in POSITIVE (admissible) form with explicit NULL guards, like
    `second_best_not_winning_admissible`. Admissible is TRUE when:
    - the probability is not stored (a floor cannot prove "hard" from a NULL: a blunder Maia has
      not scored yet, or could not score, stays servable), OR
    - the probability is at or above the floor, OR
    - the puzzle is readable as a several-moves one (a second move exists and the gap is below
      `SHARP_GAP_ES`).

    Read LIVE from the flaw row, never stored on a drill item (the `dead_band_admissible`
    precedent): an item already tracked is skipped for the session and keeps its status and due
    date, so it comes back if a re-analysis moves it over the floor.

    Callers MUST also apply `answer_key_present(missed_pv_lines_col)` in the same WHERE.

    Args:
        missed_pv_lines_col: A JSONB column/expression, typically `GameFlaw.missed_pv_lines`.
        ply_col: A column/expression resolving to the ply integer, typically `GameFlaw.ply`.
        best_prob_col: The stored Maia best-move probability, typically
            `GameFlaw.maia_best_prob`.
    """
    node0 = missed_pv_lines_col[0]
    second_uci = node0["su"].astext
    mover_color = mover_color_expr(ply_col)
    best_es = expected_score_sql(
        cast(node0["b"].astext, Float), cast(node0["bm"].astext, Integer), mover_color
    )
    second_es = expected_score_sql(
        cast(node0["s"].astext, Float), cast(node0["sm"].astext, Integer), mover_color
    )
    gap = best_es - second_es
    return or_(
        best_prob_col.is_(None),
        best_prob_col >= HARD_SHARP_BEST_PROB_MIN,
        and_(second_uci != "", gap.isnot(None), gap < SHARP_GAP_ES),
    )


def answer_key_pending(col: Any) -> ColumnElement[bool]:
    """True when `col` (a `missed_pv_lines`-shaped JSONB column) has not yet
    been processed by the eval pipeline — i.e. true SQL NULL.

    DELIBERATELY NOT the boolean negation of `answer_key_present`. A NULL
    blob has not been processed yet and self-heals through the tier-4 blob
    lottery (`app/routers/eval_remote.py`'s `allowed_pv_lines IS NULL` claim
    predicate) the next time that lane runs. The empty-array sentinel
    is the opposite: the eval pipeline writes it specifically to CLEAR the
    lottery's `IS NULL` predicate "so the game is never re-picked" — it is
    terminal, not transient, and never self-heals.

    Counting the terminal `[]` case as "pending" would pin
    `TrainSessionResponse.blob_pending_count` (the "still analyzing" signal,
    see `blob_pending_stmt`) at a permanently non-zero floor that never
    resolves — exactly the dishonest signal that field exists to prevent.
    So the terminal case is reported in NEITHER `pool_entry_stmt` NOR this
    predicate: it is excluded, uncounted, silent.

    Args:
        col: A JSONB column/expression, typically `GameFlaw.missed_pv_lines`.

    Returns:
        A boolean SQLAlchemy expression: true SQL NULL only.
    """
    return col.is_(None)


def _prior_position_lateral(
    *, name: str, user_id_col: Any, game_id_col: Any, ply_expr: Any
) -> LateralFromClause:
    """A `LEFT JOIN LATERAL` onto `game_positions` for one correlated
    `(user_id, game_id, ply)` lookup, yielding `.c.eval_cp` / `.c.eval_mate`.

    Bug fix:
    a plain `isouter`-joined self-alias of `GamePosition`, correlated on
    `(user_id, game_id, ply [- N])` inside a larger query, defeats
    Postgres's ability to push that correlation into `game_positions_pkey`
    `(user_id, game_id, ply)` as an `Index Cond` on this schema/query
    shape. Confirmed via `EXPLAIN (ANALYZE, BUFFERS)` against the dev DB
    (a real user, ~200k `game_positions` rows, ~1.1k qualifying outer
    rows): the planner used ONLY `user_id` as the `Index Cond` and pushed
    `game_id`/`ply` down to a `Join Filter` instead, re-scanning that
    user's entire index range on every outer row — 108M rows filtered,
    ~21-27s wall time. The identical predicates as a `LATERAL` subquery
    (this function) resolve the correlation BEFORE the inner scan is
    planned, so Postgres parameterizes the composite index scan on all
    three columns — same result set, ~140ms. `LIMIT 1` is a semantic no-op
    (`game_positions_pkey` is unique on these three columns) but keeps the
    per-call cost estimate honest. Do not revert to a plain self-join here.

    Args:
        name: Distinct SQL alias for the LATERAL subquery (each call site
            in this module needs its own, so `EXPLAIN` output stays
            readable).
        user_id_col: The outer query's `user_id`-equivalent column to
            correlate against (`GameFlaw.user_id` / `Game.user_id` — the
            candidate table's own user scope).
        game_id_col: The outer query's `game_id` column to correlate
            against.
        ply_expr: The outer query's ply expression to match (`X.ply - 1`
            for the PRE-flaw-move position, or `X.ply` for the flaw ply
            itself).

    Returns:
        A `Lateral` construct — `.outerjoin(this, true())` it onto the
        query's FROM clause, then read `.c.eval_cp` / `.c.eval_mate`.
    """
    return (
        select(GamePosition.eval_cp, GamePosition.eval_mate)
        .where(
            GamePosition.user_id == user_id_col,
            GamePosition.game_id == game_id_col,
            GamePosition.ply == ply_expr,
        )
        .limit(1)
        .lateral(name)
    )


def servable_blunder_predicates(
    expected_score: ColumnElement[float],
) -> tuple[ColumnElement[bool], ...]:
    """The seven predicates that make a blunder servable as a Train puzzle (Phase 263 D-06).

    Blunder severity, the mover is the game's owner (`player_only_gate`, never a hand-rolled
    `ply % 2`), a non-empty `missed_pv_lines` answer key, the dead band, second best not winning,
    the difficulty floor (Phase 284 D-07, `difficulty_floor_admissible`) and the PRE-flaw-move
    winnability floor on `expected_score`. One definition shared by the own
    pool (`pool_entry_stmt`) and the foreign draw (`foreign_band_candidates_stmt`), so a foreign
    blunder can never pass a looser test than an own one. The caller scopes the rows (the owner's
    `GameFlaw.user_id`); `GameFlaw` and `Game` must be in the FROM clause.

    Args:
        expected_score: The mover's expected score before the flaw move, from
            `expected_score_sql` over the `_prior_position_lateral` row.
    """
    return (
        GameFlaw.severity == _SEVERITY_BLUNDER,
        player_only_gate(GameFlaw.ply, Game.user_color),
        answer_key_present(GameFlaw.missed_pv_lines),
        dead_band_admissible(GameFlaw.missed_pv_lines, GameFlaw.ply),
        second_best_not_winning_admissible(GameFlaw.missed_pv_lines, GameFlaw.ply),
        difficulty_floor_admissible(
            GameFlaw.missed_pv_lines, GameFlaw.ply, GameFlaw.maia_best_prob
        ),
        expected_score >= WINNABILITY_FLOOR_ES,
    )


def pool_entry_stmt(user_id: int) -> Select[tuple[GameFlaw, Game]]:
    """Own-blunder pool-entry candidates for `user_id`.

    Selects `GameFlaw`/`Game` rows for the user's own qualifying blunders:
    ply-parity via `player_only_gate` (never hand-rolled `ply % 2`), severity
    == blunder, a non-empty `missed_pv_lines` answer-key blob, and the
    PRE-flaw-move position (a correlated LATERAL lookup,
    `_prior_position_lateral`, on `ply - 1`, LEFT-joined since a ply-0 flaw has
    no `ply - 1` row to match) clearing `WINNABILITY_FLOOR_ES`. The six
    servability predicates live in `servable_blunder_predicates`, shared with
    the foreign draw.

    `.options(undefer(GameFlaw.missed_pv_lines))` is mandatory here —
    `missed_pv_lines` is `deferred=True` by design (structural leak guard,
    see app/models/game_flaw.py) and would otherwise raise `MissingGreenlet`
    the first time async code implicitly touches it outside this query's
    session context.

    Args:
        user_id: Authenticated user's internal PK (V4: never client-supplied
            — callers must source this from `current_active_user.id`).

    Returns:
        A SQLAlchemy Select yielding `(GameFlaw, Game)` rows for every
        qualifying own blunder, unordered (callers apply their own ORDER BY).
    """
    prior_position = _prior_position_lateral(
        name="pool_entry_prior_position",
        user_id_col=GameFlaw.user_id,
        game_id_col=GameFlaw.game_id,
        ply_expr=GameFlaw.ply - 1,
    )
    expected_score = expected_score_sql(
        prior_position.c.eval_cp, prior_position.c.eval_mate, Game.user_color
    )
    return (
        select(GameFlaw, Game)
        .join(Game, Game.id == GameFlaw.game_id)
        .outerjoin(prior_position, true())
        .options(undefer(GameFlaw.missed_pv_lines))
        .where(
            GameFlaw.user_id == user_id,
            *servable_blunder_predicates(expected_score),
        )
    )


# Row shape of the foreign draw statements: game id, ply, answer-key blob, platform, time control
# bucket and string, and the game owner's raw rating.
ForeignCandidateSelect = Select[
    tuple[
        int,
        int,
        list[Any] | None,
        str,
        str | None,
        str | None,
        int | None,
        float | None,
        float | None,
        float | None,
    ]
]


def _foreign_sample_cte(
    solver_id: int,
    *,
    sample_percent: float,
    raw_low: int | None,
    raw_high: int | None,
    level: float | None,
    game_limit: int,
) -> CTE:
    """A small TABLESAMPLE of other users' games, one row per game with the owner's raw rating.

    The foreign draw's stage one (Phase 263 D-01, D-05). Only games of other, non-guest users
    qualify (`user_id != solver_id`, `users.is_guest` false), restricted to the platforms whose
    rating can be pinned (`ANALYTICS_INCLUDED_PLATFORMS`, the pinned Elo needs a chess.com or
    lichess rating; this is the foreign prefilter, not a servability predicate).

    Band mode (`raw_low` / `raw_high` set): the owner's raw rating lies in the range, rows come
    in random order and `game_limit` of them are kept. The explicit `ORDER BY random()` matters:
    without it the LIMIT keeps the first physical pages of the sample, a clustered, biased slice.
    Nearest mode (`level` set): rows with a rating, nearest to `level` first, `game_limit` kept.
    """
    sampled = tablesample(Game.__table__, func.system(sample_percent), name="foreign_sample")
    owner_rating = case(
        (sampled.c.user_color == "white", sampled.c.white_rating),
        else_=sampled.c.black_rating,
    )
    stmt = (
        select(sampled.c.id.label("id"), owner_rating.label("owner_rating"))
        .join(User, User.id == sampled.c.user_id)
        .where(
            sampled.c.user_id != solver_id,
            User.is_guest.is_(False),
            sampled.c.platform.in_(ANALYTICS_INCLUDED_PLATFORMS),
        )
    )
    if level is not None:
        stmt = stmt.where(owner_rating.isnot(None)).order_by(func.abs(owner_rating - level))
    else:
        stmt = stmt.where(owner_rating.between(raw_low, raw_high)).order_by(func.random())
    return stmt.limit(game_limit).cte("foreign_games")


def _foreign_servable_blunders_stmt(
    games: CTE,
) -> ForeignCandidateSelect:
    """Stage two of the foreign draw: servable blunders of the sampled games.

    Joins each sampled game to its OWNER's `game_flaws` rows (`GameFlaw.user_id == Game.user_id`)
    and applies `servable_blunder_predicates`, the same six predicates `pool_entry_stmt` uses
    (D-06, no extra servability predicate: no `full_evals_completed_at`, no facepalm cut, D-14).
    Selects light columns only: no PGN, no user id, no username (D-21), so nothing that
    identifies the owner leaves the statement.
    """
    prior_position = _prior_position_lateral(
        name="foreign_prior_position",
        user_id_col=GameFlaw.user_id,
        game_id_col=GameFlaw.game_id,
        ply_expr=GameFlaw.ply - 1,
    )
    expected_score = expected_score_sql(
        prior_position.c.eval_cp, prior_position.c.eval_mate, Game.user_color
    )
    return (
        select(
            GameFlaw.game_id,
            GameFlaw.ply,
            GameFlaw.missed_pv_lines,
            Game.platform,
            Game.time_control_bucket,
            Game.time_control_str,
            games.c.owner_rating,
            # Phase 284: the difficulty facts the onboarding pick reads (D-01, D-03).
            GameFlaw.maia_best_prob,
            GameFlaw.material_loss,
            GameFlaw.material_missed,
        )
        .select_from(games)
        .join(Game, Game.id == games.c.id)
        .join(
            GameFlaw,
            and_(GameFlaw.game_id == Game.id, GameFlaw.user_id == Game.user_id),
        )
        .outerjoin(prior_position, true())
        .where(*servable_blunder_predicates(expected_score))
    )


def foreign_band_candidates_stmt(
    solver_id: int, *, sample_percent: float, raw_low: int, raw_high: int, game_limit: int
) -> ForeignCandidateSelect:
    """Servable blunders from a random sample of other users' games inside a raw rating band.

    Phase 263 D-01, D-05, D-06: other users' non-guest games whose owner rating at game time is
    in `[raw_low, raw_high]` (the caller widens the band by `FOREIGN_RAW_PREFILTER_MARGIN` and
    checks the exact band on the pinned Elo in Python). See `_foreign_sample_cte` and
    `_foreign_servable_blunders_stmt`.
    """
    games = _foreign_sample_cte(
        solver_id,
        sample_percent=sample_percent,
        raw_low=raw_low,
        raw_high=raw_high,
        level=None,
        game_limit=game_limit,
    )
    return _foreign_servable_blunders_stmt(games)


def foreign_nearest_candidates_stmt(
    solver_id: int, *, sample_percent: float, level: float, game_limit: int
) -> ForeignCandidateSelect:
    """Servable blunders from the sampled games nearest to `level` (the band's thin-tail fallback).

    Same filters as `foreign_band_candidates_stmt` with no rating range: the `game_limit` sampled
    games whose owner rating is closest to `level` are kept (a very low or very high level, or a
    thin sample, where the band holds too little).
    """
    games = _foreign_sample_cte(
        solver_id,
        sample_percent=sample_percent,
        raw_low=None,
        raw_high=None,
        level=level,
        game_limit=game_limit,
    )
    return _foreign_servable_blunders_stmt(games)


# The 5-move ladder's first/last index — named rather than bare `0`/`4` so
# the query-time gate below reads as "best" and "worst-of-five", not magic
# offsets (CLAUDE.md "no magic numbers"). `_PV_WORST_INDEX` is derived from
# `HERRING_LADDER_SIZE` so it can never drift out of sync with the ladder
# shape the `ck_herring_pool_ladder_shape` CHECK enforces.
_PV_BEST_INDEX: int = 0
_PV_WORST_INDEX: int = HERRING_LADDER_SIZE - 1


def _ladder_field(ladder_element: Any, field: str) -> ColumnElement[int]:
    """Extract an integer `field` ("cp" or "mate") from a JSONB ladder element.

    `ladder_element` is either an indexed element of `HerringPool.ladder`
    (e.g. `HerringPool.ladder[_PV_BEST_INDEX]`) or a per-row element yielded
    by `jsonb_array_elements(HerringPool.ladder)` in a correlated subquery —
    both resolve to a JSONB object shaped `{"move_uci": str, "cp": int |
    null, "mate": int | null}` (see `HerringPool.ladder`'s model docstring).
    `->>` on a missing or JSON-null key resolves to SQL NULL, which is
    exactly the "absent" signal `expected_score_sql` already expects — no
    special-casing needed here.

    Args:
        ladder_element: A JSONB-typed expression for one ladder entry.
        field: "cp" or "mate".

    Returns:
        A SQLAlchemy Integer column expression, or SQL NULL when the key is
        absent or JSON-null.
    """
    return cast(ladder_element[field].astext, Integer)


def _ladder_element_es(ladder_element: Any, mover_color_col: Any) -> ColumnElement[float]:
    """Mover-POV expected score for one ladder element, via the shared sigmoid.

    Delegates entirely to `expected_score_sql` — the single shared
    `LICHESS_K` sigmoid implementation already used by `pool_entry_stmt` and
    `blob_pending_stmt`. Declaring a second sigmoid here would risk silent
    disagreement with the first at exactly the threshold boundary
    `herring_stmt`'s query-time gate lives on.

    Args:
        ladder_element: A JSONB-typed expression for one ladder entry (see
            `_ladder_field`).
        mover_color_col: A column/expression resolving to 'white'/'black'
            (`HerringPool.mover_color` — the side to move on the generator's
            own searched board).

    Returns:
        A SQLAlchemy ColumnElement[float] in (0, 1), or NULL when the
        element carries neither cp nor mate.
    """
    return expected_score_sql(
        _ladder_field(ladder_element, "cp"), _ladder_field(ladder_element, "mate"), mover_color_col
    )


def vetted_moves_from_ladder(
    ladder: list[Any] | None, mover_color: Literal["white", "black"]
) -> list[VettedMove]:
    """Server-certified "also fine" moves from a `HerringPool.ladder`.

    Reuses `herring_stmt`'s exact serve-time predicate
    (`best_es - element_es < INACCURACY_DROP`, STRICT `<`) via the shared
    `_vetted_move`, so the set of moves a herring ADVERTISES can never be
    wider than the set its serve-time qualifying count was built on.

    Index 0 (`_PV_BEST_INDEX`) is DELIBERATELY included: its gap against
    itself is 0, so it always certifies — and it is genuinely a vetted
    alternative from the client's point of view whenever the client's own
    width-1 search picked a different move (`buildTrainRevealOverlay`
    already filters out any entry equal to the client's best before drawing
    green arrows).

    A pure-Python reader of an ALREADY-LOADED ladder list — no SQL, and no
    `jsonb_typeof` shape guard: shape is enforced at write time by
    `ck_herring_pool_ladder_shape` (see `herring_stmt`'s docstring for why a
    read-time guard is a documented live crash, not defense in depth).

    Args:
        ladder: The loaded `HerringPool.ladder` value (5 best-first
            `{"move_uci", "cp", "mate"}` dicts, white POV), or None.
        mover_color: The STORED `HerringPool.mover_color` — the side to move
            on the generator's own board. NEVER ply parity for a herring
            (the generator's own board is authoritative).

    Returns:
        The qualifying entries in ladder (best-first) order — `[]` for a
        None/empty ladder, a non-dict best entry, or a best entry whose
        expected score resolves to None. Entries with an absent/empty
        `move_uci` or an unresolvable expected score are skipped.
    """
    if not ladder:
        return []
    best_entry = ladder[_PV_BEST_INDEX]
    if not isinstance(best_entry, dict):
        return []
    best_es = expected_score_for(best_entry.get("cp"), best_entry.get("mate"), mover_color)
    if best_es is None:
        return []
    vetted: list[VettedMove] = []
    for entry in ladder:
        if not isinstance(entry, dict):
            continue
        move_uci = entry.get("move_uci")
        if not isinstance(move_uci, str) or move_uci == "":
            continue
        entry_es = expected_score_for(entry.get("cp"), entry.get("mate"), mover_color)
        if entry_es is None:
            continue
        candidate = _vetted_move(move_uci, best_es, entry_es)
        if candidate is not None:
            vetted.append(candidate)
    return vetted


def herring_stmt(user_id: int, *, exclude_served: bool = True) -> Select[tuple[HerringPool]]:
    """Red-herring source candidates for `user_id`.

    The source is `herring_pool` — a global, phase-balanced pool of positions
    confirmed by a real MultiPV-5 Stockfish search
    (`scripts/gen_red_herring_pool.py`). A
    red herring is "several genuinely fine moves for whoever is to move",
    drawn across ALL signed-up users' games, not "one of the user's own
    several-fine-moves plies". Winnability is a band on the mover's
    best-move expected score, `WINNABILITY_FLOOR_ES <= best_es <=
    HERRING_MAX_BEST_ES`, enforced HERE at serve time over the stored
    ladder (and mirrored by the generator so top-ups don't waste slots).
    Before 2026-11-03 neither side checked it — only the coarse
    `HERRING_PREFILTER_ABS_CP` pre-filter on the sampled row's stored
    `eval_cp` — and the pool held 310 decided wins. Opening-phase rows are
    also gated on `ply >= HERRING_MIN_OPENING_PLY` here, for the same reason
    (the existing pool predates the generator's opening floor).
    There is no SR bookkeeping in this
    function at all (no `drill_items`, no `GameFlaw` join) — the pool is
    entirely separate material from a user's own blunders.

    Loose-generation / tight-query split, both constants named: the
    generator applies a deliberately LOOSE gate at write time
    (`HERRING_LOOSE_BAND_ES`, `HERRING_MIN_QUALIFYING_MOVES`) so a stored row
    is a superset of what could ever qualify at serve time. THIS function
    applies the real, tight, retunable-with-zero-re-analysis gate over the
    raw stored `ladder`:

    - **Qualifying count**: at least `HERRING_MIN_QUALIFYING_MOVES` of
      the 5 ladder entries must be within `INACCURACY_DROP` expected-score
      points of PV[0] (the best move). PV[0] always satisfies its own
      predicate (gap 0.0 to itself), so a count of 2 means "the best plus one
      genuinely fine alternative" — not "two alternatives besides the best".
      The comparison is STRICT (`<`, not `<=`), and that direction is
      load-bearing: `flaws_service.classify_severity` classifies a drop as
      an inaccuracy at `drop >= INACCURACY_DROP`, so a move exactly
      `INACCURACY_DROP` below the best is already an inaccuracy and must not
      count as one of the "several fine moves" this gate exists to certify.
    - **Degenerate exclusion**: PV[4]'s (the worst-of-five's) expected
      score must be at least `HERRING_DEGENERATE_MIN_GAP_ES` below PV[0]'s,
      INCLUSIVE at the bound (`>=`) — a dead-drawn or totally-winning
      position where even the fifth-best move is fine is not a judgment
      test, and MultiPV-5 exists precisely to catch it. Kept at QUERY time
      rather than baked into generation: retunable without re-analysis, and
      later auditable for over-aggressiveness, because the raw 5-move ladder
      always survives on the row (there is deliberately no pre-converted
      expected-score/gap column, so the stored `game_positions.eval_cp` can
      never leak back in as an authoritative value here).

    Both thresholds are computed from the raw stored ladder through
    `_ladder_element_es` (a thin wrapper over `expected_score_sql`, the
    single shared sigmoid) — mate is mapped via `MATE_CP_EQUIVALENT` before
    the sigmoid (Option-B), matching every other mover-POV conversion in this
    module. No second sigmoid is declared and no rounding/truncation step is
    introduced anywhere in this gate.

    No `jsonb_typeof` shape guard is added anywhere here, deliberately:
    `ck_herring_pool_ladder_shape` (a write-time CHECK on `herring_pool`)
    makes "a complete 5-element JSON array" a structural invariant of every
    stored row, so `jsonb_array_elements(HerringPool.ladder)` and indexed
    access (`HerringPool.ladder[_PV_BEST_INDEX]`,
    `HerringPool.ladder[_PV_WORST_INDEX]`) are TOTAL on this column. Pairing
    a type guard with an array function in the same WHERE clause is a
    documented live crash in this codebase — Postgres does not guarantee
    AND-clause evaluation order (see `answer_key_present`'s docstring).
    Enforce shape at write time, never re-check it at read time.

    `.options(undefer(HerringPool.ladder))` is mandatory: `ladder` is
    `deferred=True` by design (structural leak guard, mirroring
    `GameFlaw.missed_pv_lines`) and would otherwise raise `MissingGreenlet`
    on first implicit async access outside this query's session context.

    Ordering is a TOTAL order, stable across repeated executions for the
    same user — which is what makes "no repeats until the pool is exhausted"
    observable — but DIFFERENT across users:

    1. `preferred DESC` (`qualifying_count >= HERRING_PREFERRED_QUALIFYING_MOVES`,
       "preferring 3+" — a PREFERENCE, not a filter; rows with exactly
       `HERRING_MIN_QUALIFYING_MOVES` must still be reachable).
    2. `phase_rank ASC` — `row_number() OVER (PARTITION BY preferred, phase
       ORDER BY user_hash, id)`, a round-robin across opening/middlegame/
       endgame so a session's herrings honour the generator's phase-balanced
       thirds. The window runs after WHERE, so ranks are over the rows not yet
       served to this user.
    3. `user_hash ASC` — `md5(user_id || ':' || id)`, which also orders the
       phases WITHIN a round. A fixed `phase ASC` tiebreak here would starve
       one phase: a default 8-puzzle session has 2 herring slots and ranks
       are recomputed after every session, so the same two phases would win
       every round.
    4. `HerringPool.id ASC` — the final deterministic tiebreak (an md5
       collision on a 3,500-row pool is not a real concern, but the order
       must be total by construction).

    Why per-user (2026-11-03): the previous global order (`preferred DESC,
    source_played_at DESC NULLS LAST, id ASC`) served every user the
    identical sequence — on prod one row reached 479 of 485 users, only 232
    of 3,527 servable rows had ever been served, and opening herrings got
    2.4x the middlegame volume because recency happened to favour them.
    `source_played_at` is now provenance only (and `ix_herring_pool_recency`
    no longer backs any query).

    This function NEVER filters on `HerringPool.user_id` — a user may
    legitimately be served a herring drawn from their own game (own-game
    herrings are permitted; composition drops one only when it collides with
    an SR pick in the same session, `app/repositories/train_repository.py`'s
    `_ReconstructedPuzzle` assembly).

    Exhaustion contract (unchanged): when a caller's `exclude_served=True`
    query returns no rows, it re-runs with `exclude_served=False` to allow
    repeats — that fallback lives with this query's contract, not duplicated
    at call sites.

    Args:
        user_id: Authenticated user's internal PK (V4: never client-supplied
            — callers must source this from `current_active_user.id`). Used
            ONLY to scope the `exclude_served` no-repeat exclusion below —
            never as a `HerringPool` row filter.
        exclude_served: When True (default), exclude any `HerringPool.id`
            already served to this user as a red herring
            (`drill_solves.herring_pool_id`, NOT `(game_id, ply)`,
            which can no longer serve as a stable identity once the source
            game link is nullable). Set False to allow repeats once the
            source is exhausted.

    Returns:
        A SQLAlchemy Select yielding qualifying, non-degenerate `HerringPool`
        rows in the total order described above.
    """
    best_es = _ladder_element_es(HerringPool.ladder[_PV_BEST_INDEX], HerringPool.mover_color)
    worst_es = _ladder_element_es(HerringPool.ladder[_PV_WORST_INDEX], HerringPool.mover_color)

    # A correlated per-row scan of the raw ladder (jsonb_array_elements is
    # TOTAL on this column, no shape guard needed — see the docstring above).
    # `column("value", JSONB)` names the function's own builtin output
    # column so `.c.value` reads naturally.
    ladder_element = func.jsonb_array_elements(HerringPool.ladder).table_valued(
        column("value", JSONB)
    )
    element_es = _ladder_element_es(ladder_element.c.value, HerringPool.mover_color)

    qualifying_count = (
        select(func.count())
        .select_from(ladder_element)
        .where(best_es - element_es < INACCURACY_DROP)
        .scalar_subquery()
    )

    preferred = qualifying_count >= HERRING_PREFERRED_QUALIFYING_MOVES
    user_hash = func.md5(func.concat(literal(user_id, Integer), ":", HerringPool.id))
    phase_rank = func.row_number().over(
        partition_by=(preferred, HerringPool.phase),
        order_by=(user_hash, HerringPool.id),
    )

    stmt = (
        select(HerringPool)
        .options(undefer(HerringPool.ladder))
        .where(
            qualifying_count >= HERRING_MIN_QUALIFYING_MOVES,
            best_es - worst_es >= HERRING_DEGENERATE_MIN_GAP_ES,
            best_es >= WINNABILITY_FLOOR_ES,
            best_es <= HERRING_MAX_BEST_ES,
            or_(
                HerringPool.phase != HERRING_OPENING_PHASE,
                HerringPool.ply >= HERRING_MIN_OPENING_PLY,
            ),
        )
    )
    if exclude_served:
        stmt = stmt.where(
            ~exists(
                select(DrillSolve.session_id).where(
                    DrillSolve.user_id == user_id,
                    DrillSolve.herring_pool_id == HerringPool.id,
                    DrillSolve.source == DrillSource.RED_HERRING,
                )
            )
        )
    # Postgres evaluates window functions after WHERE and allows them directly
    # in ORDER BY, so phase_rank is computed over the not-yet-served rows only.
    return stmt.order_by(
        preferred.desc(),
        phase_rank.asc(),
        user_hash.asc(),
        HerringPool.id.asc(),
    )


def compose_slots(n: int) -> tuple[int, int]:
    """Split `n` requested puzzles into a (sr_slots, herring_slots) pair.

    `herring_slots = floor(n * HERRING_SHARE)`; `sr_slots = n - herring_slots`
    deliberately absorbs the rounding remainder — learnable material (a
    user's own overdue/new blunders) outranks filler (red herrings) when `n`
    doesn't divide evenly at the 75/25 ratio. The two always sum to exactly
    `n`. Pure function, no I/O.

    Args:
        n: Requested puzzles per session (`train_settings.puzzles_per_session`).

    Returns:
        `(sr_slots, herring_slots)`, summing to `n`.
    """
    herring_slots = math.floor(n * HERRING_SHARE)
    sr_slots = n - herring_slots
    return sr_slots, herring_slots


_T = TypeVar("_T")


def pick_one_per_game(
    candidates: Sequence[tuple[int, int, _T]],
    *,
    user_id: int,
    session_date: datetime.date,
) -> list[tuple[int, int, _T]]:
    """Cap `candidates` at `MAX_ITEMS_PER_GAME_PER_SESSION` per `game_id`,
    picking UNIFORM RANDOM among each game's entries —
    deliberately NOT earliest-ply. Earliest-ply skews the phase mix from a
    measured 16.2/57.6/26.2 (opening/middlegame/endgame) to 32.2/59.6/8.2 —
    doubling the opening share and cutting the endgame share to a third — so
    a uniform pick is what actually reproduces the user's natural blunder
    distribution across a game's candidate plies.

    The seed is namespaced `train-pool-pick:` so this stream is NEVER the
    same sequence as the composition shuffle in `train_repository.py`
    (which seeds `f"{user_id}:{today.isoformat()}"` with no such prefix) —
    two independently-seeded RNG streams, deliberately kept apart.
    `game_id` is baked INTO the seed (not just `user_id`/`session_date`), so
    a given game's chosen ply is a pure function of user + date + game and
    is independent of how many OTHER games are in the pool or of the pool's
    ordering — adding/removing an unrelated game never reshuffles this
    game's pick. `random.Random` seeded with a `str` is stable across
    processes (CPython hashes `str` seeds with sha512, not the
    `PYTHONHASHSEED`-randomized `hash()`) — the same property the existing
    composition shuffle already relies on. This is intentionally NOT pushed into
    SQL: `pool_rows` is already materialized in Python by the time a caller
    has a `candidates` sequence to pass here.

    Groups by `game_id` in FIRST-APPEARANCE order (a plain `dict` preserves
    insertion order), so the caller's own across-games ordering (e.g.
    `Game.played_at DESC`) survives unchanged in the concatenated output —
    only the WITHIN-game choice is randomized. Each game's drawn entries are
    sorted by ply ascending before concatenation (a no-op at cap 1,
    deterministic if the cap is ever raised above 1).

    Args:
        candidates: `(game_id, ply, payload)` tuples — `payload` is
            caller-defined (the ORM `Game` in production, `None` in tests).
        user_id: Authenticated user's internal PK (V4: never client-supplied
            — callers must source this from `current_active_user.id`).
        session_date: The composition's local calendar day (`today`).

    Returns:
        At most `MAX_ITEMS_PER_GAME_PER_SESSION` entries per `game_id`,
        concatenated in first-appearance game order. Empty input yields an
        empty list; a game with exactly one candidate always yields that
        candidate.
    """
    grouped: dict[int, list[tuple[int, int, _T]]] = {}
    for game_id, ply, payload in candidates:
        grouped.setdefault(game_id, []).append((game_id, ply, payload))

    picked: list[tuple[int, int, _T]] = []
    for game_id, group in grouped.items():
        rng = random.Random(f"train-pool-pick:{user_id}:{session_date.isoformat()}:{game_id}")
        take = min(len(group), MAX_ITEMS_PER_GAME_PER_SESSION)
        sampled = rng.sample(group, take)
        sampled.sort(key=lambda entry: entry[1])
        picked.extend(sampled)
    return picked


def blob_pending_stmt(user_id: int) -> Select[tuple[int]]:
    """Count of the user's own qualifying blunders still waiting on an answer-key blob.

    Mirrors `pool_entry_stmt`'s own-blunder eligibility gate (ply-parity,
    `severity == blunder`, PRE-flaw-move winnability floor via the same
    `_prior_position_lateral` lookup) but uses `answer_key_pending` for the
    answer-key condition — `missed_pv_lines IS NULL` (true SQL NULL only).
    This is NOT the boolean negation of `pool_entry_stmt`'s
    `answer_key_present`: the empty-array sentinel (`[]`) is excluded
    from BOTH `pool_entry_stmt` and this count (see `answer_key_pending`'s
    docstring for why). This is the
    `TrainSessionResponse.blob_pending_count` source — the signal that
    distinguishes a session that's short because opportunistic tier-4
    analysis hasn't caught up yet from a genuinely exhausted pool.

    Args:
        user_id: Authenticated user's internal PK (V4: never client-supplied
            — callers must source this from `current_active_user.id`).

    Returns:
        A SQLAlchemy Select yielding a single integer count.
    """
    prior_position = _prior_position_lateral(
        name="blob_pending_prior_position",
        user_id_col=GameFlaw.user_id,
        game_id_col=GameFlaw.game_id,
        ply_expr=GameFlaw.ply - 1,
    )
    expected_score = expected_score_sql(
        prior_position.c.eval_cp, prior_position.c.eval_mate, Game.user_color
    )
    return (
        select(func.count())
        .select_from(GameFlaw)
        .join(Game, Game.id == GameFlaw.game_id)
        .outerjoin(prior_position, true())
        .where(
            GameFlaw.user_id == user_id,
            GameFlaw.severity == _SEVERITY_BLUNDER,
            player_only_gate(GameFlaw.ply, Game.user_color),
            answer_key_pending(GameFlaw.missed_pv_lines),
            expected_score >= WINNABILITY_FLOOR_ES,
        )
    )


@dataclass(frozen=True)
class PlyReplay:
    """A game's position at one ply, plus the half-moves either side of it.

    `last_move_uci` is the move that reached the position (None at ply 0).
    `next_move_uci` and `next_move_san` are the move actually played FROM it
    (None at the end of the game), and `fen_after` the full FEN once it is played.
    For a Train puzzle that next move is the user's original mistake, so it is
    display data for the Archive only: it must never go into a puzzle served for
    solving.
    """

    fen: str
    last_move_uci: str | None
    next_move_uci: str | None
    next_move_san: str | None
    fen_after: str | None


def replay_at_ply(pgn: str, ply: int) -> PlyReplay | None:
    """Replay `pgn` to `ply`: the single PGN-replay implementation for Train.

    Wrapped in try/except per the project's PGN-parsing constraint. An unparseable
    PGN or a ply past the game's end is an EXPECTED case for old/malformed imports,
    not a bug, so it is not `sentry_sdk.capture_exception`'d.

    Args:
        pgn: The game's full PGN text.
        ply: The half-move index to reconstruct the position at (0 = the
            starting position).

    Returns:
        The replay, or None if the PGN could not be parsed or `ply` is past the
        end of the game.
    """
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
        if game is None:
            return None
        moves = list(game.mainline_moves())
        if ply > len(moves):
            return None
        board = game.board()
        for move in moves[:ply]:
            board.push(move)
        fen = board.fen()
        last_move_uci = moves[ply - 1].uci() if ply > 0 else None
        if ply == len(moves):
            return PlyReplay(fen, last_move_uci, None, None, None)
        next_move = moves[ply]
        next_move_san = board.san(next_move)
        board.push(next_move)
        return PlyReplay(
            fen=fen,
            last_move_uci=last_move_uci,
            next_move_uci=next_move.uci(),
            next_move_san=next_move_san,
            fen_after=board.fen(),
        )
    except ValueError, IndexError, AttributeError:
        return None


def fen_and_last_move_at_ply(pgn: str, ply: int) -> tuple[str, str | None] | None:
    """Reconstruct the FULL FEN and the arriving move's UCI at `ply`.

    Delegates to `replay_at_ply`, for every Train puzzle-construction site that
    needs the arriving move. `game_flaws.fen` is `board_fen()` (piece placement
    only — see its model docstring) and loses castling rights/en-passant,
    which a puzzle needs for legal-move generation.

    The returned move describes HOW the position was reached — the
    half-move immediately before `ply` (the opponent's or the user's own
    prior move) — and is deliberately NOT answer-key data: it never reveals
    what to play next, only what was just played.

    Args:
        pgn: The game's full PGN text.
        ply: The half-move index to reconstruct the position at (0 = the
            starting position).

    Returns:
        `(fen, last_move_uci)`, where `last_move_uci` is None at ply 0 (no
        prior move exists), or None if the PGN could not be parsed or `ply`
        is past the end of the game. Callers (composition) must drop a
        puzzle whose FEN cannot be reconstructed rather than serving a
        broken board.
    """
    replay = replay_at_ply(pgn, ply)
    return (replay.fen, replay.last_move_uci) if replay is not None else None


def full_fen_at_ply(pgn: str, ply: int) -> str | None:
    """Reconstruct the FULL FEN (side-to-move, castling rights, en-passant) at `ply`.

    Delegates to `fen_and_last_move_at_ply` (the single PGN-replay
    implementation) and returns only the FEN — for callers that don't need
    the arriving move (e.g. the reveal path, which already has the played
    move from `game_positions.move_san`).

    Args:
        pgn: The game's full PGN text.
        ply: The half-move index to reconstruct the position at (0 = the
            starting position).

    Returns:
        The full FEN string at `ply`, or None if the PGN could not be parsed
        or `ply` is past the end of the game. Callers (composition) must drop
        a puzzle whose FEN cannot be reconstructed rather than serving a
        broken board.
    """
    result = fen_and_last_move_at_ply(pgn, ply)
    return result[0] if result is not None else None


__all__ = [
    "HARD_SHARP_BEST_PROB_MIN",
    "HERRING_SHARE",
    "MAX_ITEMS_PER_GAME_PER_SESSION",
    "SECOND_BEST_WINNING_FLOOR_CP",
    "SHARP_GAP_ES",
    "WINNABILITY_FLOOR_ES",
    "PlyReplay",
    "PuzzleAnswerKey",
    "PuzzleType",
    "ServerGradedMove",
    "TrainPuzzleType",
    "VettedMove",
    "answer_key_for",
    "answer_key_pending",
    "answer_key_present",
    "blob_pending_stmt",
    "classify_puzzle_type",
    "compose_slots",
    "dead_band_admissible",
    "difficulty_floor_admissible",
    "expected_score_for",
    "expected_score_sql",
    "fen_and_last_move_at_ply",
    "full_fen_at_ply",
    "graded_moves_from_vetted",
    "herring_stmt",
    "legal_answer_key",
    "legal_server_graded_moves",
    "pick_one_per_game",
    "pool_entry_stmt",
    "replay_at_ply",
    "second_best_not_winning_admissible",
    "server_graded_moves_for",
    "sharp_runner_up_graded_move",
    "vetted_moves_from_ladder",
    "vetted_moves_from_pv_node",
]
