"""Flaw-detection + classification service.

Derives per-ply flaw severity and attribution tags from stored Stockfish evals.
No I/O, no DB — the module is a pure Python transform over already-loaded ORM objects.
See tests/services/test_flaws_service.py for unit tests.

Two output types:
  list[FlawRecord]   analyzed game — one entry per user mistake or blunder
  GameNotAnalyzed    game without engine evals yet (< 90% eval coverage)

Note: inaccuracies are detected internally (for flaw counts) but are
NOT emitted as FlawRecord items. Only mistakes and blunders appear in the returned
list. An inaccuracy-only analyzed game returns an empty list — distinct from
GameNotAnalyzed.
"""

from __future__ import annotations

import io
from collections.abc import Mapping
from typing import Literal, TypedDict

import chess
import chess.pgn
import sentry_sdk

from app.models.game import Game
from app.models.game_position import GamePosition
from app.services.eval_utils import eval_cp_to_expected_score
from app.services.forcing_line_gate import (
    ONLY_MOVE_WIN_PROB_MARGIN,
    PvNode,
    apply_forcing_line_filter,
    passes_winning_floor_fallback,
)
from app.services.normalization import parse_base_and_increment
from app.services.openings_service import derive_user_result
from app.services.ply_numbering import first_ply, index_by_ply
from app.services.tactic_detector import detect_tactic_motif

# ---------------------------------------------------------------------------
# Named constants — no magic numbers (CLAUDE.md)
# ---------------------------------------------------------------------------

# Lichess-aligned severity thresholds on the [0,1] ES scale.
# Lichess uses [−1, +1] winningChances with cutoffs 0.10/0.20/0.30; our scale
# is (winningChances + 1) / 2, so thresholds halve.
INACCURACY_DROP: float = 0.05
MISTAKE_DROP: float = 0.10
BLUNDER_DROP: float = 0.15

# Mate Option B: map mate eval to ±1000 cp before the sigmoid.
# Do NOT use eval_mate_to_expected_score (hard 1.0/0.0) for drop math — that
# function is for endgame span averaging and would mis-size mate transitions.
# Since the mate-ladder addition (2026-06-11) Option B only supplies the
# es_before/es_after payload values (impact tags, eval charts); SEVERITY on
# mate-involved transitions comes from _classify_mate_ladder instead.
MATE_CP_EQUIVALENT: int = 1000

# Lichess mate-ladder thresholds (lila modules/tree/src/main/Advice.scala,
# MateAdvice). Severity of a mate transition is graded by the cp eval on the
# non-mate side of the transition, mover-POV:
#   MateCreated (cp -> mate against mover): blunder, downgraded to mistake when
#     the mover was already heavily lost (prev cp < -700) and to inaccuracy when
#     the game was already decided (prev cp < -999).
#   MateLost (mover's forced mate -> cp, or -> mate against mover): blunder,
#     downgraded to mistake when still winning big (next cp > 700) and to
#     inaccuracy when still completely winning (next cp > 999); a mate that
#     flips to a mate AGAINST the mover has no cp side (treated as 0 -> blunder).
# The benchmark-DB sanity check (reports/misc/flaw-count-sanity-lichess-vs-
# game_flaws-2026-06-11.md) showed Option-B-only severity reproduces lichess
# exactly in mate-free games (100.2%) but misses ~12-25% of flaws in mate games:
# flattening every mate to ES 0.9755 makes "threw away a forced mate back to
# +5" a sub-threshold ~0.09 drop that lichess scores as a blunder.
MATE_LADDER_DECIDED_CP: int = 999  # |cp| beyond this: game already decided -> inaccuracy
MATE_LADDER_LOPSIDED_CP: int = 700  # |cp| beyond this: heavily lopsided -> mistake

# Eval coverage gate: fraction of MOVABLE plies with non-null eval required for
# "analyzed". The terminal position (after the last move) always has null eval
# (zobrist.py: no move annotated), so it is excluded from the denominator. A fully-
# analyzed N-ply game thus scores N/N = 100% regardless of length — short games are
# no longer penalized (see _compute_eval_coverage for the bug this corrected). The
# unscorable mated position before a checkmating last move is excluded the same way.
EVAL_COVERAGE_MIN: float = 0.90

# Impact ladder thresholds (flaw-tag-definitions.md §Impact).
# Outcome-independent: computed from es_before/es_after only, never the game result.
# Recalibrated 2026-06-09 to round-eval anchors (sigmoid of ±1.0/±2.0/+3.0).
FROM_WINNING_ES: float = 0.7511  # squandered entry (>= 75%: winning, near-decisive, ≈ +3.0)
WINNING_LINE_ES: float = 0.6762  # reversed entry (>= 68%: clearly winning, ≈ +2.0)
LOSING_LINE_ES: float = 0.3238  # reversed exit (<= 32%: clearly losing, ≈ −2.0)
SQUANDERED_EXIT_ES: float = 0.5910  # squandered exit (<= 59%: back to a slight edge, ≈ +1.0)

# Tempo thresholds — relative to base_time_seconds.
# Initial values; tunable once real data is available.
TIME_PRESSURE_CLOCK_FRACTION: float = 0.05  # < 5% of base = low clock
HASTY_MOVE_FRACTION: float = 0.01  # < 1% of base = fast move on comfortable clock
TIME_PRESSURE_CLOCK_ABS_SECONDS: float = 30.0  # fallback when base_time unknown
HASTY_MOVE_ABS_SECONDS: float = 5.0  # fallback when base_time unknown

# Oracle closeness tolerance for sanity test against Lichess game-level columns.
# Allows ≤2 off per color per severity (mate-handling divergence).
SANITY_TOLERANCE: int = 2

# ---------------------------------------------------------------------------
# Literal type aliases (CLAUDE.md §Type safety: Literal for fixed-value fields)
# ---------------------------------------------------------------------------

FlawSeverity = Literal["inaccuracy", "mistake", "blunder"]
FlawTag = Literal[
    "miss",
    "lucky",
    "reversed",
    "squandered",
    "low-clock",
    "hasty",
    "unrushed",
    "opening",
    "middlegame",
    "endgame",
]
TempoTag = Literal["low-clock", "hasty", "unrushed"]

# ---------------------------------------------------------------------------
# TypedDict output contract (zobrist.py PlyData style)
# ---------------------------------------------------------------------------


class FlawRecord(TypedDict):
    ply: int  # half-move number (0-indexed)
    fen: str  # board_fen() of the position BEFORE the flawed move (piece placement
    # only) — so the Flaws-tab miniboard renders the decision point and move_san
    # resolves to its from/to arrow squares. fen_map holds the
    # FULL board.fen(); this piece-placement-only value is derived by splitting it in
    # _build_flaw_record (fen_before_flaw.split(" ")[0]) — it is NOT filled directly
    # from fen_map.
    side: Literal["white", "black"]  # mover who made the flawed move
    severity: FlawSeverity
    tags: list[FlawTag]  # ordered, additive, orthogonal; filled by _build_tags
    es_before: float  # mover-POV ES before the flaw
    es_after: float  # mover-POV ES after the flaw
    move_san: str | None  # SAN from positions[N].move_san
    # Tactic family — two orientation sets, all optional.
    #
    # allowed_* — the refutation from the flaw_ply+1 PV (punishing the flaw-maker).
    #   allowed_tactic_motif_int: TacticMotifInt value; None = no detector fired.
    #   allowed_tactic_piece: python-chess PieceType (1-6), per-motif semantics; None = ambiguous.
    #   allowed_tactic_confidence: winner-confidence 0-100; None when motif is None.
    #   allowed_tactic_depth: loop index within the flaw_ply+1 PV when motif fires;
    #                         None when motif is None.
    allowed_tactic_motif_int: int | None
    allowed_tactic_piece: int | None
    allowed_tactic_confidence: int | None
    allowed_tactic_depth: int | None
    #
    # missed_* — the "instead-of" tag from the flaw_ply PV (best move the flaw-maker missed).
    #   missed_tactic_motif_int: TacticMotifInt value; None = no detector fired or no flaw_ply PV.
    #   missed_tactic_piece: python-chess PieceType (1-6); None = ambiguous or no motif.
    #   missed_tactic_confidence: winner-confidence 0-100; None when motif is None.
    #   missed_tactic_depth: loop index within the flaw_ply PV when motif fires;
    #                        None when motif is None. One ply earlier than allowed_tactic_depth's PV.
    missed_tactic_motif_int: int | None
    missed_tactic_piece: int | None
    missed_tactic_confidence: int | None
    missed_tactic_depth: int | None


class GameNotAnalyzed(TypedDict):
    reason: Literal["no_engine_analysis"]
    eval_coverage: float  # fraction 0.0–1.0


class SeverityCounts(TypedDict):
    """Per-game severity counts over the USER's moves.

    Unlike the FlawRecord list (mistakes + blunders only), this carries all
    three tiers including the inaccuracy count — which is never exposed via
    classify_game_flaws (the kernel emits M+B only). The I count must NOT be
    derived from the M+B FlawRecord set.
    """

    inaccuracy: int
    mistake: int
    blunder: int


GameFlawsResult = list[FlawRecord] | GameNotAnalyzed

# Internal type for the all-moves classification pass result per ply
_MoveEntry = tuple[Literal["white", "black"], FlawSeverity | None, float, float]

# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _ply_to_es(
    pos: GamePosition,
    mover_color: Literal["white", "black"],
) -> float | None:
    """Return mover-POV ES for this ply, or None if eval unavailable.

    Option B mate: maps mate to ±MATE_CP_EQUIVALENT cp before sigmoid.
    Do NOT call eval_mate_to_expected_score here — that returns hard 1.0/0.0
    and was built for endgame span averaging, not per-ply drop math (it mis-sizes
    mate transitions and would always flag mate-adjacent moves as blunders).
    """
    if pos.eval_mate is not None:
        cp_equiv = MATE_CP_EQUIVALENT if pos.eval_mate > 0 else -MATE_CP_EQUIVALENT
        return eval_cp_to_expected_score(cp_equiv, mover_color)
    if pos.eval_cp is not None:
        return eval_cp_to_expected_score(pos.eval_cp, mover_color)
    return None


def _pov_mate(pos: GamePosition, mover_color: Literal["white", "black"]) -> int | None:
    """Mover-POV signed mate distance for this ply, or None if no mate eval."""
    if pos.eval_mate is None:
        return None
    return pos.eval_mate if mover_color == "white" else -pos.eval_mate


def _pov_cp_or_zero(pos: GamePosition, mover_color: Literal["white", "black"]) -> int:
    """Mover-POV cp eval, defaulting to 0 when absent (lila's `cp.so(_.centipawns)`).

    The 0 default only matters on the mate side of a MateLost mate->mate flip,
    where lila grades severity from a cp that doesn't exist: 0 -> blunder.
    """
    if pos.eval_cp is None:
        return 0
    return pos.eval_cp if mover_color == "white" else -pos.eval_cp


def _classify_mate_ladder(
    prev: GamePosition,
    cur: GamePosition,
    mover_color: Literal["white", "black"],
) -> FlawSeverity | None:
    """Lichess MateAdvice severity for a transition involving a mate eval.

    Port of lila modules/tree Advice.scala (MateSequence + MateAdvice), mover-POV:

      MateCreated  prev is cp, cur is mate AGAINST the mover.
      MateLost     prev is the mover's forced mate, cur is cp or mate against.

    Everything else returns None — matching lila, where a mate-involved
    transition can never produce CpAdvice (the mate side has no cp), so e.g.
    mate-in-3 -> mate-in-8 (MateDelayed), escaping a mate-against, or walking
    deeper into one are never the mover's flaw.

    Must only be called when at least one endpoint has eval_mate set; the caller
    guarantees both endpoints carry SOME eval (Option B ES is non-None).
    """
    prev_mate = _pov_mate(prev, mover_color)
    cur_mate = _pov_mate(cur, mover_color)

    # MateCreated: had a cp position, now facing a forced mate.
    if prev_mate is None and cur_mate is not None and cur_mate < 0:
        prev_cp = _pov_cp_or_zero(prev, mover_color)
        if prev_cp < -MATE_LADDER_DECIDED_CP:
            return "inaccuracy"
        if prev_cp < -MATE_LADDER_LOPSIDED_CP:
            return "mistake"
        return "blunder"

    # MateLost: had a forced mate, now a cp position or a mate against the mover.
    if prev_mate is not None and prev_mate > 0 and (cur_mate is None or cur_mate < 0):
        cur_cp = _pov_cp_or_zero(cur, mover_color)
        if cur_cp > MATE_LADDER_DECIDED_CP:
            return "inaccuracy"
        if cur_cp > MATE_LADDER_LOPSIDED_CP:
            return "mistake"
        return "blunder"

    return None


def classify_severity(drop: float) -> FlawSeverity | None:
    """Map a mover-POV ES drop to a severity label, or None if below threshold.

    Highest band wins. All thresholds are boundary-inclusive.

    Public because `train_pool`'s vetted-move certification consumes this same
    ladder — one severity ladder server-side, never a second local band (the client twin is
    `frontend/src/lib/liveFlaw.ts`'s `classifyLiveSeverity`, CI-drift-checked
    via the generated thresholds file).
    """
    if drop >= BLUNDER_DROP:
        return "blunder"
    if drop >= MISTAKE_DROP:
        return "mistake"
    if drop >= INACCURACY_DROP:
        return "inaccuracy"
    return None


def _compute_eval_coverage(positions: list[GamePosition]) -> float:
    """Fraction of MOVABLE positions with non-null eval_cp or eval_mate (0.0–1.0).

    The denominator excludes the single structurally-unevaluable terminal position
    (the board after the last move): it never carries an eval because no move is
    annotated from it (zobrist.py). For an N-ply game there are N+1 positions and at
    most N can carry an eval, so a fully-analyzed game scores N/N = 1.0 at any length.

    BUG FIX: the denominator was len(positions),
    which counted the unevaluable terminal position against coverage. A fully-analyzed
    7-ply game (8 positions) capped at 7/8 = 0.875 < EVAL_COVERAGE_MIN (0.90), so short
    games were misclassified as GameNotAnalyzed, the oracle (move-quality) columns were
    never written, and the frontend "Analyze" pill never resolved. Dividing by the
    movable-position count (len(positions) - 1) fixes this without over-correcting:
    genuinely sparse games still fall below the threshold.
    """
    # A list with <= 1 position has no movable position (no move was played), so
    # coverage is undefined; return 0.0 (also guards the denominator against zero).
    if len(positions) <= 1:
        return 0.0
    n_movable = len(positions) - 1
    # BUG FIX: when the last move delivers checkmate, the
    # last movable row carries the eval of the mated position, which the engine
    # cannot score, so it is always null. Counting it capped a fully-analyzed 7-ply
    # mate at 6/7 = 0.857 < EVAL_COVERAGE_MIN: 1,014 prod games of 4-9 plies ending
    # in mate got no oracle counts and no flaws. Games of 10+ plies lose the same row
    # but still clear 0.90, which is why only short mates were affected. The row is
    # excluded from the denominator like the terminal row (it adds nothing to the
    # numerator, being null).
    last_movable = positions[-2]
    if (
        last_movable.move_san is not None
        and last_movable.move_san.endswith("#")
        and last_movable.eval_cp is None
        and last_movable.eval_mate is None
    ):
        n_movable -= 1
        if n_movable == 0:
            return 0.0
    n_with_eval = sum(1 for p in positions if p.eval_cp is not None or p.eval_mate is not None)
    return n_with_eval / n_movable


def _recompute_fen_map(pgn: str) -> dict[int, str]:
    """Return {ply: board.fen()} for every ply by replaying the PGN with python-chess.

    BUGFIX: this map used to store board_fen() (piece placement
    only), which drops side-to-move, castling rights, and the en-passant target.
    A PV replay through _detect_tactic_for_flaw would then rebuild a chess.Board
    from that incomplete string, silently corrupting castling/en-passant flaw
    positions (parse_san failures, or replaying an en-passant capture against a
    board that never recorded the ep target square).
    This is the ONE sanctioned exception to the CLAUDE.md board_fen()-only rule:
    the map is detector-internal (PV replay / parse_san only) and never touches
    Zobrist position-comparison call sites, which must keep using board_fen().
    Returns empty dict on parse failure, or a partial map if replay fails
    mid-game (callers fall back to fen="" per ply).
    """
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        return {}
    board = game.board()
    start_ply = first_ply(board)
    fens: dict[int, str] = {start_ply: board.fen()}
    try:
        for ply, node in enumerate(game.mainline(), start=start_ply + 1):
            board.push(node.move)
            fens[ply] = board.fen()
    except (ValueError, AssertionError) as exc:
        # This PGN already parsed cleanly at import time (its positions
        # and evals are stored), so a replay failure here is a genuine data
        # inconsistency, not expected user-input noise. Capture it — otherwise
        # every later flaw silently falls back to fen="" via fen_map.get(n, "").
        sentry_sdk.set_context("flaws", {"stage": "fen_recompute", "failed_at_ply": len(fens)})
        sentry_sdk.capture_exception(exc)
    return fens


def _run_all_moves_pass(
    positions: list[GamePosition],
) -> dict[int, _MoveEntry]:
    """Classify every ply for both colors — required for miss/lucky tag adjacency checks.

    Returns {ply_N: (mover_color, severity|None, es_before, es_after)} for
    N in range(1, len(positions)). Plies where either ES is None (interior null
    eval) are skipped and not included in the dict.

    ES semantics (eval-AFTER landmine):
        positions[N].eval_cp = eval AFTER move N was played.
        ES_before = _ply_to_es(positions[N-1], mover)  # board before mover plays move N
        ES_after  = _ply_to_es(positions[N],   mover)  # board after mover plays move N

    This post-move convention is uniform across ALL sources: lichess `%eval` rows
    (zobrist.py) and the engine full-eval path (eval_apply._post_move_eval) both
    store it, so no per-source branch is needed here.

    Severity routing mirrors lila's Advice dispatch: cp->cp transitions use the
    ES-drop thresholds (CpAdvice); any transition touching a mate eval uses the
    mate ladder (MateAdvice) — under Option B both endpoints of a mate stretch
    flatten to ~0.9755, so the drop math is blind there (it under-counted thrown
    mates by ~12-25% vs lichess; see MATE_LADDER_* constants). The Option B ES
    values are still recorded for the payload (impact tags, eval charts).
    """
    positions = index_by_ply(positions)
    all_moves: dict[int, _MoveEntry] = {}
    for n in range(1, len(positions)):
        mover: Literal["white", "black"] = "white" if n % 2 == 0 else "black"
        es_before = _ply_to_es(positions[n - 1], mover)
        es_after = _ply_to_es(positions[n], mover)
        if es_before is None or es_after is None:
            # Skip plies with missing eval (interior null)
            continue
        if positions[n - 1].eval_mate is not None or positions[n].eval_mate is not None:
            severity = _classify_mate_ladder(positions[n - 1], positions[n], mover)
        else:
            severity = classify_severity(es_before - es_after)
        all_moves[n] = (mover, severity, es_before, es_after)
    return all_moves


def _same_dest_as_best_line(board_before: chess.Board, flaw_san: str, pv: str) -> bool:
    """True if the flaw move and best PV first move share the same destination square.

    Wrong-recapture false-alarm guard: when the player captured
    the same piece the best line would capture — just with the wrong piece type — they
    demonstrably SAW the target.  The missed-tactic tag must be suppressed in that case.

    Dest-square equality is the only criterion (a captured-piece-value check is
    deliberately not added unless a unit fixture surfaces a false suppression).

    Returns False on any parse error so the caller falls through to normal detection
    (consistent with the existing guard posture).
    """
    try:
        flaw_move = board_before.parse_san(flaw_san)
        pv_moves = pv.split()
        if not pv_moves:
            return False
        best_first_move = chess.Move.from_uci(pv_moves[0])
        return flaw_move.to_square == best_first_move.to_square
    except ValueError, chess.IllegalMoveError:
        return False  # malformed SAN or UCI → fall through to normal detection


def _build_missed_board_with_stack(
    n: int,
    fen_map: dict[int, str],
    positions: list[GamePosition],
) -> chess.Board | None:
    """Build the missed-orientation board WITH a one-move stack.

    A bare `chess.Board(fen_map[n])` is position-correct but has an EMPTY move
    stack. Two cook-ported predicates read `board.move_stack` (or
    `boards[0].move_stack` after the detector's own PV replay):
    `detect_intermezzo`'s k=2 branch and `detect_hanging_piece`'s recapture
    exclusion. On a stackless board both silently behave as if there were no
    prior move at all, so the missed pass would under-tag them relative to the
    allowed pass, which DOES carry a stack (it pushes the flaw move).

    This builds an EQUIVALENT position with a real one-move stack instead:
    `fen_map[k]` is the board AFTER k half-moves (_recompute_fen_map), so
    `fen_map[n-1]` plus the move played FROM ply n-1 (`positions[n-1].move_san`
    — the opponent's immediately-preceding move) is byte-identical in POSITION
    to `chess.Board(fen_map[n])`, but the push leaves `board.move_stack` with
    length 1 and `board.peek()` equal to that opponent move — exactly what
    `tests/scripts/tagger/conftest.py::build_detector_board` already
    reproduces for the fixture harness (the allowed pass's parity reference).

    Returns None (never raises) when: n < 1 (a missed flaw at ply 0 has no
    prior move to carry); `fen_map` lacks the n-1 entry; `positions` lacks the
    n-1 entry; or `positions[n-1].move_san` is absent or fails to parse/push
    on the n-1 board (malformed data). The caller falls back to the existing
    stackless build in every one of these cases — this function degrades, it
    never breaks the missed pass.
    """
    if n < 1:
        return None
    prev_fen = fen_map.get(n - 1, "")
    if not prev_fen:
        return None
    if not (1 <= n < len(positions)):
        return None
    prev_san = positions[n - 1].move_san
    if not prev_san:
        return None
    try:
        board = chess.Board(prev_fen)
        board.push(board.parse_san(prev_san))
    except ValueError, chess.IllegalMoveError:
        return None  # malformed previous SAN or FEN → caller falls back to stackless
    # Same defense-in-depth turn assertion the stackless build applies (see the
    # comment at its call site): re-asserted here after the push in case the
    # push itself somehow left turn inconsistent with ply parity (it should
    # never — chess.Board.push always flips turn — but this mirrors the
    # existing guard's posture rather than silently trusting a new code path).
    board.turn = chess.WHITE if n % 2 == 0 else chess.BLACK
    return board


def _detect_tactic_for_flaw(
    n: int,
    fen_map: dict[int, str],
    positions: list[GamePosition],
    pv_by_ply: Mapping[int, str] | None = None,
    orientation: Literal["allowed", "missed"] = "allowed",
) -> tuple[int | None, int | None, int | None, int | None]:
    """Detect tactic motif for the flaw at ply N.

    Returns (tactic_motif_int, tactic_piece, tactic_confidence, tactic_depth).
    All four are None when pv is absent, fen is missing, or (allowed only) SAN
    is malformed.

    orientation='allowed' (default):
        Detects the tactic the opponent exploits in the refutation of the flaw.
        PV source: pv_by_ply.get(n + 1) (live drain) or positions[n + 1].pv
        (backfill). Board: board_after_flaw (flaw move pushed). pov = refuting
        side (board_after_flaw.turn).

    orientation='missed':
        Detects the tactic the mover could have used but missed (the "instead-of"
        line). PV source: pv_by_ply.get(n) (live drain) or positions[n].pv
        (backfill). Board: board_before (no flaw move pushed). pov = board_before.turn
        = the mover.

    PV source rationale: the in-process eval drain has just-computed PVs
    in memory that are NOT yet written to game_positions at classify time, so it passes
    them via `pv_by_ply` (ply -> pv_string). The backfill path passes pv_by_ply=None
    and falls back to the persisted pv column.

    Guards implemented:
    - `n + 1 < len(positions)` before indexing positions[n+1].pv (allowed)
    - `0 <= n < len(positions)` before indexing positions[n].pv (missed)
    - try/except (ValueError, chess.IllegalMoveError) for SAN parse (allowed)
    - missed pass reuses the existing try/except guard in detect_tactic_motif
      (malformed PV never raises out of the detector)
    """
    fen_before_flaw = fen_map.get(n, "")
    if not fen_before_flaw:
        return None, None, None, None

    # fen_map now stores the full board.fen(), which already
    # carries the correct side-to-move parsed from the FEN string itself. This
    # explicit override is redundant (re-asserts the same value chess.Board
    # already parsed) but harmless, and is kept as a defense-in-depth guard
    # against a partial/legacy fen_map entry — not required for correctness.
    board_before = chess.Board(fen_before_flaw)
    board_before.turn = chess.WHITE if n % 2 == 0 else chess.BLACK

    if orientation == "missed":
        # Missed pass: board_before + flaw_ply PV; pov = the mover (board_before.turn).
        # No flaw move is pushed — the mover is evaluated on the decision position.
        pv = _tactic_pv(n, positions, pv_by_ply, "missed")
        if not pv:
            return None, None, None, None
        # Dest-square gate: suppress when the flaw move and the best
        # line's first move share the same destination.  This kills the wrong-recapture
        # false alarm — the player captured the SAME piece with the wrong piece type, so
        # they plainly SAW it; tagging it as "you missed a tactic" is misleading.
        # Bug-fix: false "missed tactic" chips dominated by fork/pin/discovered-attack/
        # skewer (thousands of rows) where the player simply recaptured with the wrong
        # piece.  Guard is in _same_dest_as_best_line; parse errors fall through.
        flaw_san_missed = positions[n].move_san if 0 <= n < len(positions) else None
        if flaw_san_missed and _same_dest_as_best_line(board_before, flaw_san_missed, pv):
            return None, None, None, None
        # Pov at flaw_ply is the mover (board_before.turn). A forced mate FOR the
        # mover means the mover-POV mate distance is positive — allow the mate branch even
        # when the PV is truncated.
        # Bug fix: GamePosition.eval_mate is stored
        # white-perspective-absolute (positive = white mates), so a raw `> 0` test is only
        # correct when the mover is White. For black-POV flaws (~half of all plies) it
        # inverted the sign and silently dropped real Black forced mates. Convert to the
        # mover's POV via _pov_mate/_solver_color_for before comparing, exactly like every
        # other mate-sign site in this file.
        # Bug fix (off by one): this read positions[n], the eval AFTER the flaw move
        # (positions[N] holds the eval after move N, see _run_all_moves_pass). The
        # missed line starts from the board BEFORE the flaw move, whose eval is
        # positions[n - 1]. After a blunder that throws the mate away the later row is
        # no longer a mate, so a mate line capped before the mating move never got its
        # MATE tag. Measured on one account's complete mate lines: the old row matched
        # the line's mate distance in 0 of 761 cases, positions[n - 1] in 756.
        _pos_missed = positions[n - 1] if 1 <= n <= len(positions) else None
        _pov_mate_missed = (
            _pov_mate(_pos_missed, _solver_color_for(n, "missed")) if _pos_missed else None
        )
        # Detect against a board carrying the opponent's previous
        # move on the stack — parity with the allowed pass, which always carries the
        # flaw move. Falls back to the stackless board_before (identical position,
        # empty stack) on any degradation (ply 0, partial fen_map, malformed SAN) so
        # this never changes behavior for those cases. The dest-square gate above
        # deliberately keeps reading board_before, NOT this board — pushing the
        # previous move doesn't change the position, but re-binding that gate risks a
        # subtle SAN-disambiguation difference.
        detection_board = _build_missed_board_with_stack(n, fen_map, positions) or board_before
        return detect_tactic_motif(detection_board, pv, forced_mate_in=_pov_mate_missed)

    # orientation == "allowed" (default):
    # Allowed pass: board_after_flaw + refutation PV (flaw_ply+1); pov = refuting side.
    pv_allowed = _tactic_pv(n, positions, pv_by_ply, "allowed")
    move_san_of_flaw: str | None = positions[n].move_san

    if not (pv_allowed and move_san_of_flaw):
        return None, None, None, None

    try:
        flaw_move = board_before.parse_san(move_san_of_flaw)
        board_after_flaw = board_before.copy()
        board_after_flaw.push(flaw_move)
        # Pov at flaw_ply+1 is the refuting side (board_after_flaw.turn). The
        # refuting side has a forced mate when its mover-POV mate distance is positive.
        # Bug fix: eval_mate is white-perspective-absolute,
        # so a raw `> 0` test only holds when the refuter is White; convert to the
        # refuter's POV (== _solver_color_for(n, "allowed") == board_after_flaw.turn)
        # before comparing.
        # Bug fix (off by one): this read positions[n + 1], the eval after the
        # refuter's REPLY. The refutation line starts from the board after the flaw
        # move, whose eval is positions[n] (positions[N] holds the eval after move N,
        # the same row _firing_floor_fallback_eval reads for "allowed"). With the later
        # row the flag was only true when the opponent actually kept the mate, and false
        # on the last move of a game. Measured on one account's complete mate lines: the
        # old row matched the line's mate distance in 54 of 1986 cases, positions[n] in
        # 1982.
        _pos_allowed = positions[n] if 0 <= n < len(positions) else None
        _pov_mate_allowed = (
            _pov_mate(_pos_allowed, _solver_color_for(n, "allowed")) if _pos_allowed else None
        )
        return detect_tactic_motif(board_after_flaw, pv_allowed, forced_mate_in=_pov_mate_allowed)
    except ValueError, chess.IllegalMoveError:
        # Malformed move_san or FEN — leave all four as None
        return None, None, None, None


def _tactic_pv(
    n: int,
    positions: list[GamePosition],
    pv_by_ply: Mapping[int, str] | None,
    orientation: Literal["allowed", "missed"],
) -> str | None:
    """The PV the tactic detector reads for this flaw and orientation.

    Missed: the line from the decision position, stored on the flaw's own row (ply n).
    Allowed: the refutation from the board after the flaw move, one row later (n + 1).
    The in-process drain passes fresh PVs via pv_by_ply; the persisted column is the
    fallback.
    """
    ply = n if orientation == "missed" else n + 1
    pv: str | None = pv_by_ply.get(ply) if pv_by_ply is not None else None
    if pv is None and 0 <= ply < len(positions):
        pv = positions[ply].pv
    return pv


def _gate_firing_depth(
    depth: int | None,
    n: int,
    positions: list[GamePosition],
    pv_by_ply: Mapping[int, str] | None,
    orientation: Literal["allowed", "missed"],
) -> int | None:
    """The firing index the forcing-line gate checks: the depth, kept inside the line.

    A mate cut off before its mating move is stored at the mating ply from the engine's
    mate distance (2N - 2), past the end of the stored line. The gate reads nodes of the
    stored line and rejects a firing index past it, so it gets the line's last ply, the
    index it always got for these mates. Every other tag fires inside its line
    (min() is a no-op). A tagged row parsed every PV token (a malformed PV gets no tag),
    so the token count is the detector's move count.
    """
    if depth is None:
        return None
    pv = _tactic_pv(n, positions, pv_by_ply, orientation)
    if not pv:
        return depth
    return min(depth, len(pv.split()) - 1)


def _solver_color_for(
    n: int,
    orientation: Literal["allowed", "missed"],
) -> Literal["white", "black"]:
    """Return the tactic-delivering side's color for the gate.

    Even ply means white moved (made the flaw). Ply parity matches the
    board_before.turn convention in _detect_tactic_for_flaw.

    "allowed": the refuter (solver) is the OPPONENT of the mover.
    "missed": the flaw-maker (solver) IS the mover.
    """
    if orientation == "allowed":
        return "black" if n % 2 == 0 else "white"
    return "white" if n % 2 == 0 else "black"


def _pre_flaw_eval_mate(n: int, positions: list[GamePosition]) -> int | None:
    """White-perspective mate-in-N eval BEFORE the flaw move, or None.

    Same index as _build_flaw_record's pre_flaw_eval_cp (positions[n - 1]) --
    see that function's "eval-AFTER landmine" note. Raw white-perspective
    value; the gate (via apply_forcing_line_filter -> _is_already_winning)
    converts it to solver perspective.
    """
    if 1 <= n < len(positions):
        return positions[n - 1].eval_mate
    return None


def _firing_floor_fallback_eval(
    n: int,
    orientation: Literal["allowed", "missed"],
    positions: list[GamePosition],
) -> tuple[int | None, int | None]:
    """Return (eval_cp, eval_mate) white-perspective raw for the blob-missing fallback.

    Which position each orientation reads is the whole content of this function
    (an off-by-one here is the exact bug class pre_flaw_eval_cp once had) —
    keeping the orientation switch
    INSIDE one function is what prevents the two indices drifting apart:
      allowed: positions[n]   -- the eval AFTER the flaw move (refuter to move).
      missed:  positions[n-1] -- the eval after move n-1, i.e. the board BEFORE
               the flaw move (mover to move).
    Both indices are bounds-guarded; an out-of-range index returns (None, None)
    rather than raising (nothing is suppressed merely for lacking data).

    Warning sign: if the allowed fallback rejects nothing while the missed
    fallback rejects everything (or the reverse), this index is off by one --
    check here first.
    """
    idx = n if orientation == "allowed" else n - 1
    if 0 <= idx < len(positions):
        return positions[idx].eval_cp, positions[idx].eval_mate
    return None, None


def _classify_tactic_gated(
    n: int,
    fen_map: dict[int, str],
    positions: list[GamePosition],
    orientation: Literal["allowed", "missed"],
    pv_blob: list[PvNode] | None,
    pre_flaw_eval_cp: int | None,
    pv_by_ply: Mapping[int, str] | None = None,
    margin: float = ONLY_MOVE_WIN_PROB_MARGIN,
    blobs_pending: bool = False,
) -> tuple[int | None, int | None, int | None, int | None]:
    """Run tactic detection then apply the forcing-line gate (single classify path).

    Calls _detect_tactic_for_flaw, then — only when a motif was detected AND
    pv_blob is a non-empty list — applies apply_forcing_line_filter at the
    given margin. If the line is non-forcing, returns (None, None, None, None)
    to suppress the motif.

    The gate ALWAYS runs on a non-empty blob -- it is not
    skipped merely because pre_flaw_eval_cp is None. The already-winning
    reject is derived from _pre_flaw_eval_mate when cp is absent: a forced mate
    for the solver before the flaw is already winning and rejects a non-mate
    motif (mate-motif tags stay exempt via the gate's existing forced-mate
    carve-out). The rest of the gate (only-move, the per-tier winning floor,
    strips, one-mover discard) runs on the blob exactly as for cp-scored flaws.

    When pv_blob is None (rows with no stored blob, or a flaw whose
    continuation blob has not yet been computed), the gate itself is
    still skipped -- but the motif's per-tier winning floor is applied
    directly from game_positions (_firing_floor_fallback_eval +
    forcing_line_gate.passes_winning_floor_fallback): no tag is skipped or
    suppressed merely for lacking a blob, but a blobless tag still faces the
    same "solver must be winning at the firing node" bar as a blob-backed one.

    Empty-list sentinel: an empty list [] means the blob could not be assembled for
    this flaw (e.g. single-legal-move position, analysis gap). BOTH the gate and the
    fallback floor are SKIPPED for [] (no suppression, raw kernel result returned).
    Gate condition is `pv_blob is not None and len(pv_blob) > 0`; the fallback
    condition is `pv_blob is None` exactly (never for []). Don't treat [] as a
    gate-eligible blob: the one-mover discard would then reject it.
    apply_forcing_line_filter itself still rejects [] when called directly; the skip
    here is intentional and upstream of that call.

    blobs_pending: an independent, explicitly-passed signal
    (never derived from pv_blob) meaning the continuation blob for this flaw is
    deferred to a later tier-4 pass (the remote go-forward submit path). When True
    AND a motif was detected AND pv_blob is None AND pre_flaw_eval_cp is not None,
    the motif cannot yet be gate-checked, so it is suppressed to NULL rather than
    persisted raw/ungated. This self-heals when the tier-4 gated retag lands
    with the real blob. Mate-adjacent (pre_flaw_eval_cp is None) and the []
    sentinel are FINAL cases and are NEVER suppressed by this branch. The
    pre_flaw_eval_cp is not None conjunct here is DELIBERATELY independent of the
    gate-run condition above (which no longer requires it) — it is the
    "mate-adjacent is a FINAL case, never suppressed by blobs_pending" carve-out,
    not the same condition. Do not consolidate the two.
    """
    motif, piece, conf, depth = _detect_tactic_for_flaw(
        n, fen_map, positions, pv_by_ply, orientation
    )
    if motif is not None and pv_blob is not None and len(pv_blob) > 0:
        solver_color = _solver_color_for(n, orientation)
        # Pass the detected firing depth so only the solver nodes up to the
        # tactic's firing point need be forced (the conversion tail is exempt).
        if not apply_forcing_line_filter(
            pv_blob,
            solver_color,
            pre_flaw_eval_cp,
            firing_depth=_gate_firing_depth(depth, n, positions, pv_by_ply, orientation),
            margin=margin,
            motif_int=motif,
            pre_flaw_eval_mate=_pre_flaw_eval_mate(n, positions),
        ):
            return None, None, None, None
    elif motif is not None and pv_blob is None:
        # No blob -> apply the tier floor to the game_positions
        # fallback eval instead of skipping the tag entirely. [] is NOT this
        # branch (len(pv_blob) > 0 is False for [] too, but pv_blob is None is
        # also False for [] -- [] keeps its skip-everything semantics).
        solver_color = _solver_color_for(n, orientation)
        fallback_cp, fallback_mate = _firing_floor_fallback_eval(n, orientation, positions)
        if not passes_winning_floor_fallback(
            fallback_cp, fallback_mate, solver_color, motif_int=motif
        ):
            return None, None, None, None
    if blobs_pending and motif is not None and pv_blob is None and pre_flaw_eval_cp is not None:
        return None, None, None, None
    return motif, piece, conf, depth


def _build_flaw_record(
    n: int,
    mover: Literal["white", "black"],
    severity: FlawSeverity,
    es_before: float,
    es_after: float,
    fen_map: dict[int, str],
    positions: list[GamePosition],
    pv_by_ply: Mapping[int, str] | None = None,
    flaw_pv_blobs: dict[int, tuple[list[PvNode], list[PvNode]]] | None = None,
    blobs_pending: bool = False,
) -> FlawRecord:
    """Build a single FlawRecord for the mover's mistake/blunder at ply N."""
    # `n` is the 0-indexed half-move of the flawed move (positions[n].move_san is
    # the move played FROM ply n — see zobrist.py). fen_map[k] is the board AFTER
    # k half-moves (fen_map[0] = start), so the position BEFORE the flawed move is
    # fen_map[n] (n half-moves already played), NOT fen_map[n - 1]. Using n - 1
    # rendered the miniboard one ply too early (decision point off by one move).
    # This makes the miniboard show the decision point and lets the frontend
    # resolve move_san → arrow squares.
    # Extract MultiPV-2 blobs for this flaw ply (None when not in dict → gate skips).
    blob_pair = flaw_pv_blobs.get(n) if flaw_pv_blobs is not None else None
    allowed_pv_blob: list[PvNode] | None = blob_pair[0] if blob_pair is not None else None
    missed_pv_blob: list[PvNode] | None = blob_pair[1] if blob_pair is not None else None
    # pre_flaw_eval_cp: white-perspective eval_cp BEFORE the flaw move, used by the
    # gate's already-winning reject. BUG FIX: this previously read positions[n],
    # which is the eval AFTER the flaw move (see _run_all_moves_pass's docstring:
    # "positions[N].eval_cp = eval AFTER move N"). Feeding the post-blunder eval made
    # the already-winning reject fire on exactly the strongest allowed tactics — a big
    # blunder swings the solver past +300, so the gate discarded it as "already winning"
    # even when the solver was losing a move earlier. The pre-flaw board is positions[n-1]
    # (the position the flaw move was played FROM). Same value used for both orientations.
    pre_flaw_eval_cp: int | None = positions[n - 1].eval_cp if 1 <= n < len(positions) else None
    # allowed_* pass: detect tactic from flaw_ply+1 PV (the refutation of the flaw).
    # pov = the refuting side (board_after_flaw.turn).
    # Routes through _classify_tactic_gated (single classify path).
    allowed_motif_int, allowed_piece, allowed_confidence, allowed_depth = _classify_tactic_gated(
        n,
        fen_map,
        positions,
        "allowed",
        allowed_pv_blob,
        pre_flaw_eval_cp,
        pv_by_ply,
        blobs_pending=blobs_pending,
    )
    # missed_* pass: detect tactic from flaw_ply PV (the "instead-of" line).
    # pov = board_before.turn = the mover (the flaw-maker, who should have played this line).
    # Reuses the same dispatcher + relevance gate unchanged.
    missed_motif_int, missed_piece, missed_confidence, missed_depth = _classify_tactic_gated(
        n,
        fen_map,
        positions,
        "missed",
        missed_pv_blob,
        pre_flaw_eval_cp,
        pv_by_ply,
        blobs_pending=blobs_pending,
    )
    # BUGFIX: fen_map now stores the full board.fen() (side-to-move,
    # castling, en-passant) for detector-internal PV replay — but FlawRecord.fen /
    # game_flaws.fen is a persisted, API-facing column whose contract (piece-placement
    # only; downstream reconstructs side-to-move from ply parity — see
    # app/schemas/library.py TacticLinesResponse.position_fen) is explicitly OUT of
    # scope for this fix (fen_map is a detector-internal map only). Split off the
    # piece-placement field to keep that contract unchanged.
    fen_before_flaw = fen_map.get(n, "")
    board_fen_only = fen_before_flaw.split(" ")[0] if fen_before_flaw else ""
    return FlawRecord(
        ply=n,
        fen=board_fen_only,
        side=mover,
        severity=severity,
        tags=[],
        es_before=es_before,
        es_after=es_after,
        move_san=positions[n].move_san,
        allowed_tactic_motif_int=allowed_motif_int,
        allowed_tactic_piece=allowed_piece,
        allowed_tactic_confidence=allowed_confidence,
        allowed_tactic_depth=allowed_depth,
        missed_tactic_motif_int=missed_motif_int,
        missed_tactic_piece=missed_piece,
        missed_tactic_confidence=missed_confidence,
        missed_tactic_depth=missed_depth,
    )


def _move_time(
    positions: list[GamePosition],
    n: int,
    increment: float,
) -> float | None:
    """Return move time in seconds for the mover at ply N, or None if unavailable.

    Same-side clock is two plies back (N-1 is the
    opponent's clock). Returns None for first moves (n < 2), when either
    clock is null, or when the computed time is negative (a clock anomaly).

    Formula: prev_same_side_clock - clock_after_move + increment
    (increment is added when the move is completed, so clock_after already
    reflects the pre-increment state before adding increment back).
    """
    if n < 2:
        return None
    prev_clock = positions[n - 2].clock_seconds
    curr_clock = positions[n].clock_seconds
    if prev_clock is None or curr_clock is None:
        return None
    move_time = prev_clock - curr_clock + increment
    # A negative move time is physically impossible (the player's own
    # clock cannot gain more than the increment between their moves) and signals
    # inconsistent/corrupt clock data. Treat it as unavailable rather than letting
    # it satisfy `move_time < fast_move_threshold` and mislabel the move as hasty.
    if move_time < 0:
        return None
    return move_time


def _classify_tempo(
    move_time: float | None,
    clock_after: float | None,
    base_time: int | None,
) -> TempoTag | None:
    """Return at most one tempo tag for a flaw, or None when clock data is unavailable.

    Returns one of {low-clock, hasty, unrushed}, or None when clock_after or
    move_time is unavailable (no misleading fallback — per the at-most-one rule in
    flaw-tag-definitions.md §"Structural rule: tempo is optional").

    Priority: low-clock > hasty > unrushed.

    Relative thresholds are used when base_time is available (relative-to-base-clock
    is context-aware — a 5s move is hasty in classical but normal in bullet).
    Absolute fallback values are used when base_time is absent or zero.
    All threshold values are initial defaults; tunable on-the-fly.
    """
    if clock_after is None or move_time is None:
        return None

    # Pick thresholds — relative when base_time available (guard against div-by-zero)
    if base_time and base_time > 0:
        low_clock_threshold = base_time * TIME_PRESSURE_CLOCK_FRACTION
        fast_move_threshold = base_time * HASTY_MOVE_FRACTION
    else:
        low_clock_threshold = TIME_PRESSURE_CLOCK_ABS_SECONDS
        fast_move_threshold = HASTY_MOVE_ABS_SECONDS

    if clock_after < low_clock_threshold:
        return "low-clock"
    if move_time < fast_move_threshold:
        return "hasty"
    return "unrushed"


def _is_miss(n: int, all_moves: dict[int, _MoveEntry]) -> bool:
    """Return True if opponent's move at ply N-1 was a mistake or blunder.

    Requires the all-moves classification pass covering both colors.
    A miss means the user's error followed immediately after an opponent error,
    suggesting the user may have been rattled or exploiting what they thought
    was a free recovery.
    """
    opponent_n = n - 1
    if opponent_n < 1:
        return False
    entry = all_moves.get(opponent_n)
    if entry is None:
        return False
    opp_severity = entry[1]
    return opp_severity in ("mistake", "blunder")


def _is_unpunished(
    n: int,
    all_moves: dict[int, _MoveEntry],
    severity: FlawSeverity,
    mover_result: Literal["win", "draw", "loss"],
) -> bool:
    """Return True when a user BLUNDER at ply N went UNPUNISHED by the opponent.

    lucky = user's blunder that the opponent did NOT capitalize on, so the
    user got away with it. Only applies to blunders (applying to inaccuracies and
    mistakes would produce a noise-heavy flood).

    A blunder is "unpunished" (tagged lucky) when the opponent's immediate reply at N+1 was itself
    a mistake or blunder: the user's expected score dropped on their blunder, then
    recovered because the opponent failed to find the punishing line. (ES is
    zero-sum across colors, so an opponent error == the user's eval bouncing back.)

    Bug fix (2026-06-07): this previously returned the INVERSE — it tagged a
    blunder whenever the opponent did NOT err, i.e. when the opponent played a fine
    move and *capitalized*. That fired on the common case (opponents usually reply
    sensibly), tagging ~42% of all blunders as "lucky escapes" and, worst of all,
    flagging fatal blunders where the opponent calmly played the winning/mating
    continuation (e.g. lichess 19BMxZnj: blunder into mate, opponent plays the
    mate move, user resigns). A lucky escape is the opposite: the opponent slipped.

    End-of-game (no opponent move at N+1) counts as a lucky escape only when the
    user did NOT lose — a blunder followed by the user resigning or flagging is a
    loss, not an escape (the opponent never had to punish because the user
    conceded). mover_result != "loss" keeps the genuine end-of-game escapes (the
    blunder was actually mate, the game drew, or the opponent resigned anyway).
    """
    if severity != "blunder":
        return False
    opp_n = n + 1
    entry = all_moves.get(opp_n)
    if entry is None:
        # End of game — a lucky escape only if the user didn't lose (a loss here
        # means the user resigned/flagged right after blundering, not an escape).
        return mover_result != "loss"
    opp_severity = entry[1]
    # Unpunished == the opponent erred in reply, letting the user's eval recover.
    return opp_severity in ("mistake", "blunder")


def _classify_impact(es_before: float, es_after: float) -> Literal["reversed", "squandered"] | None:
    """Most-severe-wins outcome-independent impact ladder (flaw-tag-definitions.md §Impact).

    At most one tag; most-severe is checked first so a 0.90→0.25 swing returns only
    "reversed" (not "squandered"). Outcome-independent: computed entirely from
    es_before/es_after.

    Boundary convention: >= entry / <= exit (inclusive on both ends, per the doc prose
    "or below").

    Rungs:
      reversed   — es_before >= WINNING_LINE_ES (0.6762) AND es_after <= LOSING_LINE_ES (0.3238)
                   Full reversal: winning game turned into a losing one.
      squandered — es_before >= FROM_WINNING_ES (0.7511) AND es_after <= SQUANDERED_EXIT_ES (0.5910)
                   AND not reversed. Winning, near-decisive advantage erased back to a slight edge.
    """
    if es_before >= WINNING_LINE_ES and es_after <= LOSING_LINE_ES:
        return "reversed"
    if es_before >= FROM_WINNING_ES and es_after <= SQUANDERED_EXIT_ES:
        return "squandered"
    return None


def _phase_tag(phase: int | None) -> FlawTag:
    """Map the GamePosition.phase integer (0/1/2) to a phase FlawTag.

    Defaults to middlegame for unknown/null phase values (most positions
    are middlegame; this avoids spurious opening or endgame tags).
    """
    if phase == 0:
        return "opening"
    if phase == 2:
        return "endgame"
    return "middlegame"


def _build_tags(
    n: int,
    severity: FlawSeverity,
    es_before: float,
    es_after: float,
    positions: list[GamePosition],
    all_moves: dict[int, _MoveEntry],
    mover_result: Literal["win", "draw", "loss"],
    increment: float,
    base_time: int | None,
) -> list[FlawTag]:
    """Assemble the ordered attribution tags list for one user flaw at ply N.

    Tag order: impact (reversed/squandered), miss, lucky, phase, tempo.
    Tags are additive and orthogonal. At most one impact tag and at most one tempo
    tag are present (tempo absent when clock data is unavailable).

    NOTE: mover_result is required here: _is_unpunished (lucky end-of-game rule)
    reads it.
    """
    tags: list[FlawTag] = []

    impact = _classify_impact(es_before, es_after)
    if impact is not None:
        tags.append(impact)

    if _is_miss(n, all_moves):
        tags.append("miss")

    if _is_unpunished(n, all_moves, severity, mover_result):
        tags.append("lucky")

    tags.append(_phase_tag(positions[n].phase))

    clock_after = positions[n].clock_seconds
    move_time = _move_time(positions, n, increment)
    tempo = _classify_tempo(move_time, clock_after, base_time)
    if tempo is not None:
        tags.append(tempo)

    return tags


def _resolve_increment(game: Game) -> float:
    """Return the increment in seconds for this game.

    Single source of truth for increment resolution (shared with the eval chart
    builder in library_service.py).

    Priority:
    1. game.increment_seconds when explicitly stored (already parsed at import time).
    2. Parsed from game.time_control_str via parse_base_and_increment.
    3. 0.0 fallback (no increment info available).
    """
    if game.increment_seconds is not None:
        return game.increment_seconds
    if game.time_control_str:
        _, parsed_inc = parse_base_and_increment(game.time_control_str)
        if parsed_inc is not None:
            return parsed_inc
    return 0.0


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def classify_game_flaws(
    game: Game,
    positions: list[GamePosition],
    pv_by_ply: Mapping[int, str] | None = None,
    flaw_pv_blobs: dict[int, tuple[list[PvNode], list[PvNode]]] | None = None,
    blobs_pending: bool = False,
) -> GameFlawsResult:
    """Derive all user flaws from stored per-ply evals.

    Args:
        game: Game row with result, user_color, base_time_seconds,
              increment_seconds, pgn.
        positions: All GamePosition rows for this game, ordered by ply ASC.
            Load via flaws_repository.fetch_game_positions_ordered.
        pv_by_ply: optional {ply -> pv_string} override for tactic detection
            The in-process eval drain passes freshly-computed PVs
            here because they are not yet written to game_positions at classify
            time; without it the live drain would tag every flaw NULL. The
            backfill path omits it and reads PVs from positions[n+1].pv.
        flaw_pv_blobs: optional {flaw_ply -> (allowed_blob, missed_blob)} mapping
            of MultiPV-2 PvNode blobs built in memory by the eval drain.
            When a flaw has a blob, the forcing-line gate is applied to its tactic.
            None (default) means no blobs: the gate is skipped and only the
            game_positions fallback winning floor applies.
        blobs_pending: independent signal, defaulting to
            False and NEVER derived from flaw_pv_blobs, meaning the continuation
            blob for every flaw in this game is deferred to a later tier-4 pass
            (the remote go-forward submit path). When True, cp-based flaws that
            cannot yet be gate-checked (no blob, pre_flaw_eval_cp not None) are
            suppressed to NULL instead of persisted raw/ungated; mate-adjacent and
            []-sentinel flaws are FINAL cases and keep their raw tag.

    Returns:
        list[FlawRecord] for analyzed games — one entry per user mistake or
        blunder (inaccuracies are count-only, NOT emitted). An inaccuracy-only
        analyzed game returns an empty list, distinct from GameNotAnalyzed.

        GameNotAnalyzed when eval coverage < EVAL_COVERAGE_MIN (no engine or lichess
        evals yet). Never returns a false zero-flaw game.
    """
    # Coverage gate: return early for games without evals.
    coverage = _compute_eval_coverage(positions)
    if coverage < EVAL_COVERAGE_MIN:
        return GameNotAnalyzed(reason="no_engine_analysis", eval_coverage=coverage)

    # From here on list index == ply. After the coverage gate, which counts the real rows.
    positions = index_by_ply(positions)

    # Build FEN map once and reuse for all flaw records
    fen_map = _recompute_fen_map(game.pgn)

    # All-moves pass: classify both colors (needed for miss/lucky adjacency)
    all_moves = _run_all_moves_pass(positions)

    # Resolve increment once via shared helper (single source of truth).
    increment = _resolve_increment(game)

    # Emit FlawRecords for BOTH movers (player and opponent) at no extra engine cost (the
    # all-moves pass already evaluates both colors). Player-only readers filter with
    # is_opponent_expr() at query time; do not scatter parity math across query sites.
    #
    # Per-mover subject_result: the lucky end-of-game rule (_is_unpunished) checks
    # `subject_result != "loss"`. For opponent flaws this must be the opponent's result,
    # not the player's. Passing game.user_color here would mark any opponent end-of-game
    # blunder in a game the player won as "lucky" — a logic error.
    # Fix: call derive_user_result(game.result, mover) once per flaw instead of once
    # globally at the top of classify_game_flaws.
    flaws: list[FlawRecord] = []
    for n, (mover, severity, es_before, es_after) in all_moves.items():
        if severity not in ("mistake", "blunder"):
            # Inaccuracies are count-only
            continue
        flaw = _build_flaw_record(
            n,
            mover,
            severity,
            es_before,
            es_after,
            fen_map,
            positions,
            pv_by_ply,
            flaw_pv_blobs,
            blobs_pending=blobs_pending,
        )
        # Per-mover subject_result drives the lucky tag correctly for both sides.
        subject_result = derive_user_result(game.result, mover)
        flaw["tags"] = _build_tags(
            n,
            severity,
            es_before,
            es_after,
            positions,
            all_moves,
            subject_result,
            increment,
            game.base_time_seconds,
        )
        flaws.append(flaw)

    return flaws


def count_game_severities(
    game: Game,
    positions: list[GamePosition],
) -> SeverityCounts | GameNotAnalyzed:
    """Count per-game inaccuracy/mistake/blunder over the USER's moves.

    The count-only sibling of classify_game_flaws. It exposes the inaccuracy
    count that the FlawRecord path deliberately omits (the kernel emits M+B only),
    so the Games-list card can show full B/M/I per game. No tags, no
    FEN recompute — pure tally.

    Args:
        game: Game row (only user_color is read here).
        positions: All GamePosition rows for this game, ordered by ply ASC.

    Returns:
        SeverityCounts {inaccuracy, mistake, blunder} restricted to the user's
        moves (mover == game.user_color, parity per _run_all_moves_pass) for an
        analyzed game.

        GameNotAnalyzed when eval coverage < EVAL_COVERAGE_MIN — the IDENTICAL
        gate as classify_game_flaws, so analyzed/unanalyzed classification is
        consistent across the two entry points (games without evals surface
        "no engine analysis" rather than a false 0/0/0).
    """
    # Coverage gate: identical to classify_game_flaws (same shape on miss).
    coverage = _compute_eval_coverage(positions)
    if coverage < EVAL_COVERAGE_MIN:
        return GameNotAnalyzed(reason="no_engine_analysis", eval_coverage=coverage)

    # Reuse the kernel's per-ply classification pass — no severity-math fork.
    all_moves = _run_all_moves_pass(positions)

    user_color = game.user_color
    counts = SeverityCounts(inaccuracy=0, mistake=0, blunder=0)
    for mover, severity, _es_before, _es_after in all_moves.values():
        if mover != user_color:
            continue
        if severity is None:
            continue
        counts[severity] += 1
    return counts
