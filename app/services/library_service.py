"""Library (Games-surface) service.

GET /library/games reads M+B flaws from `game_flaws` (batched per page), never
from the classification kernel.

Games card chips (curated/deduped M+B tags) and per-game M+B severity counts
come from a single batched `game_flaws` read for the whole page. Inaccuracy
counts come from the oracle columns (games.white_/black_inaccuracies) — never
from game_flaws. Analysis state ("no engine analysis") is determined by
the eval-coverage gate on game_positions (not by game_flaws row presence).

Flaw-stats returns the analyzed-game count plus a per-time-control Flaws
Timeline. analyzed_n stays on the eval-coverage gate — a game analyzed with zero M+B
flaws still counts toward it.

Chip curation: aggregate tags to the game level across all game_flaws
rows, drop any phase tag (opening/middlegame/endgame), emit one chip per
remaining tag type (game-level dedupe), in a deterministic order.
"""

import calendar
import datetime
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

import chess
import sentry_sdk
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game import Game
from app.models.game_best_move import GameBestMove
from app.models.game_flaw import GameFlaw
from app.repositories import library_repository
from app.repositories.library_repository import (
    FLAW_SEVERITY_FILTER_VALUES,
    FacepalmChipValue,
    FacepalmGameCounts,
    FlawSeverityFilter,
    RecentWindowRow,
    TacticOrientation,
    MIN_TACTIC_CHIP_CONFIDENCE,
    _TEMPO_INT_TO_TAG,
    is_decided_lost,
    tactic_slot_visible,
)
from app.repositories.query_utils import ANALYTICS_INCLUDED_PLATFORMS, mover_is_white_at_ply
from app.services.tactic_detector import _INT_TO_MOTIF as _TACTIC_INT_TO_MOTIF
from app.schemas.library import (
    FacepalmBullet,
    FacepalmComparisonResponse,
    FacepalmComparisonTc,
    FacepalmMetric,
    FlawBullet,
    FlawComparisonResponse,
    FlawComparisonTc,
    FlawStatsResponse,
    FlawTrendPoint,
    FlawTrendTc,
    GameFlawCard,
    LibraryFlawsResponse,
    LibraryGamesResponse,
    TacticBullet,
    TacticComparisonResponse,
    TacticComparisonTc,
    TEMPO_PHASE_PHASES,
    TEMPO_PHASE_TEMPOS,
    TempoPhaseCell,
    FlawPhaseMetric,
    FlawTempoMetric,
)
from app.services.best_move_candidates import classify_best_move, mover_color_for_ply
from app.services.blunder_check_feedback import (
    StoredBlunder,
    TypeLine,
    stored_type_lines,
)
from app.services.canonical_slice_sql import RECENCY_WINDOW_MONTHS, RECENT_GAMES_PER_TC_CAP
from app.services.facepalm_zones import FACEPALM_METRICS, facepalm_zone
from app.services.flaw_delta_zones import (
    FLAW_DELTA_METRICS,
    FlawDeltaMetric,
    flaw_delta_zone,
    tempo_phase_zone,
)
from app.services.score_confidence import (
    VERDICT_CI_Z_99,
    ci_excludes,
    compute_paired_difference_test,
)
from app.services.tactic_delta_zones import (
    TACTIC_FAMILIES,
    TacticFamily,
    TacticSide,
    tactic_delta_zone,
)
from app.models.game_position import GamePosition
from app.schemas.library import EvalPoint, FlawMarker, PhaseTransitions
from app.services.eval_utils import (
    derive_is_lichess_eval_game,
    eval_cp_to_expected_score,
    eval_mate_to_expected_score,
)
from app.services.flaws_service import (
    FlawSeverity,
    FlawTag,
    SeverityCounts,
    _MoveEntry,
    _build_tags,
    _resolve_increment,
    _run_all_moves_pass,
)
from app.schemas.normalization import Color, Platform, TimeControlBucket
from app.services.chesscom_to_lichess import normalize_to_lichess_blitz
from app.services.normalization import is_correspondence_time_control
from app.services.opening_lookup import find_opening_ply_count
from app.services.openings_service import (
    MIN_GAMES_FOR_TIMELINE,
    derive_user_result,
)

# ---------------------------------------------------------------------------
# Eval chart helpers
# ---------------------------------------------------------------------------

# Tags that are user-framed and must be stripped from opponent flaw markers.
_USER_FRAMED_TAGS: frozenset[FlawTag] = frozenset({"miss", "lucky"})


# Per-ply tactic chip + depth payload for FlawMarkers (gated, both orientations):
# (allowed_motif, allowed_conf, allowed_depth, missed_motif, missed_conf, missed_depth).
_TacticByPlyEntry = tuple[str | None, int | None, int | None, str | None, int | None, int | None]


def _derive_phase_transitions(positions: list[GamePosition]) -> PhaseTransitions:
    """First ply of middlegame (phase==1) and endgame (phase==2), first occurrence wins.

    Shared by _build_eval_series and _build_card so there is ONE derivation, not
    two — an unanalyzed card (no eval_series) still needs phase_transitions to
    render the board's phase markers. No ply-0 transition: ply 0 is the initial
    position, not a transition.
    """
    middlegame_ply: int | None = None
    endgame_ply: int | None = None
    for pos in positions:
        if pos.phase == 1 and middlegame_ply is None and pos.ply > 0:
            middlegame_ply = pos.ply
        elif pos.phase == 2 and endgame_ply is None and pos.ply > 0:
            endgame_ply = pos.ply
    return PhaseTransitions(middlegame_ply=middlegame_ply, endgame_ply=endgame_ply)


def _best_move_identity_plies(positions: list[GamePosition]) -> set[int]:
    """Plies where the played move identity-equals the stored engine best_move.

    Replays ONE chess.Board() over `positions` in ply
    order. For each position with a move played, parses it via
    board.parse_san(pos.move_san) on the PRE-move board and compares it by
    Move-object equality to chess.Move.from_uci(pos.best_move) — never a raw
    SAN==UCI string compare (they use different notations). Wrapped in
    try/except mirroring _same_dest_as_best_line's guard posture: a malformed
    SAN/UCI stops the replay early and returns the plies collected so far,
    since the board state can no longer be trusted past that point.
    """
    identity_plies: set[int] = set()
    board = chess.Board()
    try:
        for pos in positions:
            if pos.move_san is None:
                continue
            played_move = board.parse_san(pos.move_san)
            if pos.best_move is not None and played_move == chess.Move.from_uci(pos.best_move):
                identity_plies.add(pos.ply)
            board.push(played_move)
    except ValueError, chess.IllegalMoveError:
        return identity_plies
    return identity_plies


def _build_eval_series(
    game: Game,
    positions: list[GamePosition],
    tactic_by_ply: dict[int, _TacticByPlyEntry] | None = None,
    best_moves_by_ply: dict[int, GameBestMove] | None = None,
    opening_ply_count: int = 0,
    facepalm_by_ply: dict[int, FacepalmChipValue] | None = None,
    type_line_by_ply: Mapping[int, TypeLine] | None = None,
) -> tuple[list[EvalPoint], list[FlawMarker], PhaseTransitions]:
    """Compute white-perspective ES line, flaw markers, and phase transitions.

    Line perspective: white-perspective (eval_mate_to_expected_score/eval_cp_to_expected_score
    called with "white"). Flaw detection perspective: mover-POV drops via
    _run_all_moves_pass. No DB access — positions are pre-fetched
    by the caller in a single batched query (no N+1).

    Args:
        game: Game row with user_color, result, base_time_seconds, increment_seconds.
        positions: All GamePosition rows for this game, ordered by ply ASC.
        tactic_by_ply: Optional dict mapping ply → (allowed_motif, allowed_conf,
                       allowed_depth, missed_motif, missed_conf, missed_depth) for
                       tactic chip + depth data on FlawMarkers.
                       Sourced from game_flaws rows, with both orientation column sets.
                       None = no tactic chip data (default, preserves backward compat).
                       Each motif/conf pair is None when below MIN_TACTIC_CHIP_CONFIDENCE
                       or when the DB column is NULL.
        best_moves_by_ply: Optional dict mapping ply -> GameBestMove candidate row
                       None/missing entry -> EvalPoint.
                       best_move_tier/maia_prob stay null (a stored row is not
                       automatically a marker: classify_best_move is
                       always called on the raw floats). maia_prob is populated
                       ONLY when the tier is not "neither".
        opening_ply_count: 1-based ply depth of the deepest opening-book match
                       computed by the caller via
                       find_opening_ply_count BEFORE calling this function.
                       Gates the best/good tiers to out-of-book plies
                       (pos.ply >= opening_ply_count) — book/theory plies never
                       get a best/good label. Defaults to 0 (no book gate).
        facepalm_by_ply: Optional dict mapping flaw ply -> FacepalmChipValue (raw 0..1
                       facepalm score plus its 257 D-02 type) from game_flaws (scored
                       rows of both sides, 260 D-24). None/missing entry ->
                       FlawMarker.facepalm_score and .facepalm_type stay null.
        type_line_by_ply: Optional dict mapping a scored flaw ply -> its four-way type line
                       (266 D-14); read under the same blunder gate as the score.

    Returns:
        (eval_series, flaw_markers, phase_transitions) tuple where:
        - eval_series: white-perspective ES per ply (es=None for missing eval)
        - flaw_markers: both-color B/M/I dots with is_user discriminator
        - phase_transitions: first ply of middlegame (phase==1) and endgame (phase==2)
    """
    all_moves = _run_all_moves_pass(positions)
    # Plies where the played move identity-equals the
    # stored engine best_move — the noise-immune basis for the 'best' tier.
    identity_plies = _best_move_identity_plies(positions)
    eval_series: list[EvalPoint] = []
    flaw_markers: list[FlawMarker] = []

    # Increment for _build_tags tempo computation (shared helper).
    increment = _resolve_increment(game)

    # Bug fix: daily (chess.com) and correspondence (lichess) games emit %clk
    # annotations but the values are meaningless — witnessed e.g. for game id 687474
    # (user 28) where clocks jump 0.7s → 21.3s → 1008s → 90s across consecutive
    # moves. Suppress clock_seconds and move_seconds at the display layer so the
    # frontend's != null guards hide the nonsensical numbers. Storage is untouched
    # (game_positions.clock_seconds feeds time-management stats, out of scope).
    is_correspondence = is_correspondence_time_control(game.time_control_str)

    # Per-color previous clock for move-time computation (the
    # tooltip shows clock remaining + time spent on the move). clock_seconds is
    # the mover's remaining time AFTER the move; even ply = White, odd = Black.
    # Seed with the base time so move 0/1 (each side's first move) get a value.
    base_time: float | None = game.base_time_seconds
    prev_clock: dict[int, float | None] = {0: base_time, 1: base_time}  # 0 = White, 1 = Black

    for pos in positions:
        # White-perspective ES for the chart line.
        # Use eval_mate_to_expected_score (hard 1.0/0.0) for the line only —
        # NOT for drop math (_ply_to_es uses MATE_CP_EQUIVALENT).
        if pos.eval_mate is not None:
            es: float | None = eval_mate_to_expected_score(pos.eval_mate, "white")
        elif pos.eval_cp is not None:
            es = eval_cp_to_expected_score(pos.eval_cp, "white")
        else:
            es = None
        # Time spent on the move = prior same-color clock − current clock + increment
        # (increment is added back after each move). Clamp negatives from rounding.
        color = pos.ply % 2  # 0 = White, 1 = Black
        # Correspondence/daily: force clock to None so both clock_seconds and the
        # derived move_seconds are None — per-move %clk values are meaningless for
        # these games (see is_correspondence comment above).
        clock = None if is_correspondence else pos.clock_seconds
        move_seconds: float | None = None
        if clock is not None:
            prior = prev_clock[color]
            if prior is not None:
                move_seconds = round(max(0.0, prior - clock + increment), 1)
            prev_clock[color] = clock

        # Pre-classified gem/great tier from the stored
        # game_best_moves row, via the SAME authoritative classify_best_move the
        # filter's SQL twin agrees with. Row presence alone is
        # NEVER the marker — classify_best_move is always called on
        # the raw floats; a [0.05, 0.10) margin row classifies "neither" here.
        best_move_tier: Literal["gem", "great", "best", "good"] | None = None
        best_move_maia_prob: float | None = None
        best_row = best_moves_by_ply.get(pos.ply) if best_moves_by_ply else None
        if best_row is not None:
            tier = classify_best_move(
                best_row.maia_prob,
                best_row.best_cp,
                best_row.best_mate,
                best_row.second_cp,
                best_row.second_mate,
                mover_color_for_ply(pos.ply),
                # Imported-eval divergence guard: pos.eval_cp is
                # lichess's authoritative post-move %eval for a lichess-eval game;
                # suppress the badge when our best_cp overrates it. Since played ==
                # best for every candidate, pos.eval_cp describes the same resulting
                # position as best_cp (both post-best-move). Routed
                # through the single derivation point -- under
                # BENCHMARK_HOMOGENIZE_EVAL_SOURCE, pos.eval_cp holds OUR engine's
                # value while lichess_evals_at deliberately stays set, so
                # the guard's "pos.eval_cp is lichess's %eval" premise no longer
                # holds and this read must follow the homogenized boolean, not the
                # raw timestamp.
                post_move_cp=pos.eval_cp,
                post_move_mate=pos.eval_mate,
                is_lichess_eval_game=derive_is_lichess_eval_game(game.lichess_evals_at),
            )
            if tier != "neither":
                best_move_tier = tier
                # maia_prob populated ONLY alongside a non-null tier.
                best_move_maia_prob = best_row.maia_prob

        # 'best'/'good' tiers, computed live (no
        # stored row involved). Precedence gem > great > best > good > null —
        # only applied when gem/great left best_move_tier unset. Gated to
        # out-of-book plies (pos.ply >= opening_ply_count) with a move played.
        # 'best': the played move identity-equals the stored engine best_move
        # (noise-immune — the identity_plies replay). 'good': the mover-POV ES
        # drop is below INACCURACY_DROP — read from the SAME all_moves dict the
        # flaw markers below use (all_moves[pos.ply] describes the quality of
        # pos.move_san per the post-move eval convention documented on
        # _run_all_moves_pass), not recomputed.
        if best_move_tier is None and pos.move_san is not None and pos.ply >= opening_ply_count:
            if pos.ply in identity_plies:
                best_move_tier = "best"
            else:
                entry_for_tier = all_moves.get(pos.ply)
                if entry_for_tier is not None and entry_for_tier[1] is None:
                    best_move_tier = "good"

        eval_series.append(
            EvalPoint(
                ply=pos.ply,
                es=round(es, 3) if es is not None else None,
                eval_cp=pos.eval_cp,
                eval_mate=pos.eval_mate,
                clock_seconds=clock,
                move_seconds=move_seconds,
                # Engine best move FROM this position (NULL for lichess-eval-only games).
                best_move=pos.best_move,
                best_move_tier=best_move_tier,
                maia_prob=best_move_maia_prob,
            )
        )

        # Flaw markers from the mover-POV kernel dict (both colors).
        # The kernel skips plies with missing eval — no entry → no marker.
        entry = all_moves.get(pos.ply)
        if entry is None:
            continue
        mover_color, severity, es_before, es_after = entry
        if severity is None:
            continue
        is_user = mover_color == game.user_color
        tags: list[FlawTag]
        if severity in ("mistake", "blunder"):
            if is_user:
                tags = _build_tags(
                    pos.ply,
                    severity,
                    es_before,
                    es_after,
                    positions,
                    all_moves,
                    derive_user_result(game.result, game.user_color),
                    increment,
                    game.base_time_seconds,
                )
            else:
                tags = _build_opponent_tags(
                    pos.ply,
                    severity,
                    es_before,
                    es_after,
                    positions,
                    all_moves,
                    game,
                    increment,
                )
        else:
            tags = []  # inaccuracy — no tags
        # Tactic chip fields from pre-fetched game_flaws data.
        # Both orientation column sets on FlawMarker (orientation-labeled).
        tac_allowed_motif: str | None = None
        tac_allowed_conf: int | None = None
        tac_allowed_depth: int | None = None
        tac_missed_motif: str | None = None
        tac_missed_conf: int | None = None
        tac_missed_depth: int | None = None
        if tactic_by_ply is not None:
            tac_entry = tactic_by_ply.get(pos.ply)
            if tac_entry is not None:
                (
                    tac_allowed_motif,
                    tac_allowed_conf,
                    tac_allowed_depth,
                    tac_missed_motif,
                    tac_missed_conf,
                    tac_missed_depth,
                ) = tac_entry
        facepalm = (facepalm_by_ply or {}).get(pos.ply) if severity == "blunder" else None
        flaw_markers.append(
            FlawMarker(
                ply=pos.ply,
                severity=severity,
                tags=tags,
                is_user=is_user,
                move_san=pos.move_san,
                allowed_tactic_motif=tac_allowed_motif,
                allowed_tactic_confidence=tac_allowed_conf,
                allowed_tactic_depth=tac_allowed_depth,
                missed_tactic_motif=tac_missed_motif,
                missed_tactic_confidence=tac_missed_conf,
                missed_tactic_depth=tac_missed_depth,
                # Bug fix (253 review WR-01): blunders only. The score is stored on the
                # flaw row but severity here comes from the live evals, so after a
                # re-evaluation a stale score could ride on a mistake marker until the
                # next Maia pass clears it. The 257 D-08 type shares this gate: it is
                # null whenever the score is null.
                facepalm_score=facepalm.score if facepalm is not None else None,
                facepalm_type=facepalm.facepalm_type if facepalm is not None else None,
                type_line=(type_line_by_ply or {}).get(pos.ply) if facepalm is not None else None,
            )
        )

    # Checkmate: lichess emits no %eval once the game is over, so the mating move's
    # resulting position has es=None, which breaks the chart line at the mate. The
    # mate is decisive on the board, so set the mating ply's es to 1.0/0.0
    # (white-perspective) from the mating side's color (ply parity: even=White) and
    # make the chart END on the mate by nulling every ply after it: the trailing
    # terminal position (move_san=None) is not a real move and would otherwise show
    # as a stray "Ply N · Eval: —" point (or carry a bogus `eval_mate=0` annotation
    # that maps to 0.0 regardless of winner). Frontend trims the nulled tail. Only
    # the final move can be mate, so there is at most one '#'. Non-checkmate
    # terminations (resignation, timeout) have no '#' and are left untouched.
    mate_idx = next(
        (i for i, pos in enumerate(positions) if (pos.move_san or "").endswith("#")),
        None,
    )
    if mate_idx is not None:
        eval_series[mate_idx].es = 1.0 if positions[mate_idx].ply % 2 == 0 else 0.0
        for point in eval_series[mate_idx + 1 :]:
            point.es = None

    return (
        eval_series,
        flaw_markers,
        _derive_phase_transitions(positions),
    )


def _build_opponent_tags(
    n: int,
    severity: FlawSeverity,
    es_before: float,
    es_after: float,
    positions: list[GamePosition],
    all_moves: dict[int, _MoveEntry],
    game: Game,
    increment: float,
) -> list[FlawTag]:
    """Tags for an opponent flaw dot — mover-framed only.

    Impact tags (reversed/squandered) are outcome-independent (mover-relative by
    definition). Flips mover_result to opponent's perspective for lucky
    (_is_unpunished). Strips 'miss' and 'lucky' which are user-framed
    and meaningless/misleading from the opponent's perspective.
    """
    opponent_color: Literal["white", "black"] = "black" if game.user_color == "white" else "white"
    opponent_result = derive_user_result(game.result, opponent_color)
    raw_tags = _build_tags(
        n,
        severity,
        es_before,
        es_after,
        positions,
        all_moves,
        opponent_result,
        increment,
        game.base_time_seconds,
    )
    return [t for t in raw_tags if t not in _USER_FRAMED_TAGS]


# ---------------------------------------------------------------------------
# Canonical chip order — a subset of flaws_service.FlawTag with all phase
# tags removed. Defines the deterministic ordering of curated card chips.
# game_flaws rows are M+B-only, so inaccuracy tags never appear here.
_CHIP_ORDER: tuple[FlawTag, ...] = (
    "miss",
    "lucky",
    "reversed",
    "squandered",
    "low-clock",
    "hasty",
    "unrushed",
)


def _curate_chips_from_rows(flaw_rows: list[GameFlaw]) -> list[FlawTag]:
    """Collect a deduped, deterministically-ordered set of card chips from game_flaws rows.

    Aggregates non-phase tags across all of a game's game_flaws rows:
    - Boolean columns: is_miss, is_lucky, is_reversed, is_squandered
    - Tempo column: _TEMPO_INT_TO_TAG lookup (None → skip)
    Phase tags are excluded (opening/middlegame/endgame per _CHIP_ORDER curation).
    One chip per remaining tag type (game-level dedupe), in _CHIP_ORDER.
    """
    present: set[FlawTag] = set()
    for row in flaw_rows:
        if row.is_miss:
            present.add("miss")
        if row.is_lucky:
            present.add("lucky")
        if row.is_reversed:
            present.add("reversed")
        if row.is_squandered:
            present.add("squandered")
        if row.tempo is not None:
            tempo_tag = _TEMPO_INT_TO_TAG.get(row.tempo)
            if tempo_tag is not None:
                present.add(tempo_tag)
    return [tag for tag in _CHIP_ORDER if tag in present]


def _build_tactic_by_ply_entry(
    fr: GameFlaw, pos_by_ply: dict[int, GamePosition]
) -> tuple[int, _TacticByPlyEntry] | None:
    """Compute one row's tactic-by-ply entry, or `None` if neither slot is visible.

    Extracted from `_build_card`'s per-row tactic-slot loop (zero
    behavior change): the decided-lost lookup, both `tactic_slot_visible`
    gates, and the motif/confidence/depth resolution for the allowed and
    missed slots are exactly as the inline code it replaces. Visibility
    gating is preserved exactly -- a slot becoming visible when it previously
    was not would be a user-visible change.
    """
    prev_pos = pos_by_ply.get(fr.ply - 1)
    fr_decided_lost = is_decided_lost(
        prev_pos.eval_cp if prev_pos else None,
        prev_pos.eval_mate if prev_pos else None,
        mover_is_white=mover_is_white_at_ply(fr.ply),
    )
    allowed_visible = tactic_slot_visible(
        fr.allowed_tactic_motif,
        fr.allowed_tactic_confidence,
        fr.allowed_tactic_depth,
        orientation_kind="allowed",
        tactic_families=(),
        tactic_orientation="either",
        min_tactic_depth=None,
        max_tactic_depth=None,
        decided_lost=fr_decided_lost,
    )
    allowed_motif_str: str | None = None
    allowed_conf_val: int | None = None
    allowed_depth_val: int | None = None
    if allowed_visible and fr.allowed_tactic_motif is not None:
        allowed_motif_str = _TACTIC_INT_TO_MOTIF.get(fr.allowed_tactic_motif)
        if allowed_motif_str is not None:
            allowed_conf_val = fr.allowed_tactic_confidence
            allowed_depth_val = fr.allowed_tactic_depth

    missed_visible = tactic_slot_visible(
        fr.missed_tactic_motif,
        fr.missed_tactic_confidence,
        fr.missed_tactic_depth,
        orientation_kind="missed",
        tactic_families=(),
        tactic_orientation="either",
        min_tactic_depth=None,
        max_tactic_depth=None,
        decided_lost=fr_decided_lost,
    )
    missed_motif_str: str | None = None
    missed_conf_val: int | None = None
    missed_depth_val: int | None = None
    if missed_visible and fr.missed_tactic_motif is not None:
        missed_motif_str = _TACTIC_INT_TO_MOTIF.get(fr.missed_tactic_motif)
        if missed_motif_str is not None:
            missed_conf_val = fr.missed_tactic_confidence
            missed_depth_val = fr.missed_tactic_depth

    if allowed_motif_str is None and missed_motif_str is None:
        return None

    return (
        fr.ply,
        (
            allowed_motif_str,
            allowed_conf_val,
            allowed_depth_val,
            missed_motif_str,
            missed_conf_val,
            missed_depth_val,
        ),
    )


def _facepalm_type_lines(
    game: Game,
    positions: list[GamePosition],
    facepalm_by_ply: Mapping[int, FacepalmChipValue] | None,
) -> dict[int, TypeLine]:
    """The type line of every scored flaw ply of one game, from its stored lines (266 D-14).

    The puzzle reveal's exact rule (`stored_type_line`), with one PGN replay for the whole game:
    `pv` at ply + 1 is the refutation, `pv` (else `best_move`) at the flaw ply the best line. A
    ply without a position row gets no line, as in the reveal.
    """
    if not facepalm_by_ply or not game.pgn:
        return {}
    pos_by_ply = {p.ply: p for p in positions}
    blunders: dict[int, StoredBlunder] = {}
    for ply, chip in facepalm_by_ply.items():
        at = pos_by_ply.get(ply)
        if at is None:
            continue
        after = pos_by_ply.get(ply + 1)
        blunders[ply] = StoredBlunder(
            loss=chip.loss,
            missed=chip.missed,
            refutation_pv=after.pv if after is not None else None,
            best_line=at.pv or at.best_move,
        )
    return stored_type_lines(game.pgn, blunders)


def _build_card(
    game: Game,
    flaw_rows: list[GameFlaw],
    is_analyzed: bool,
    positions: list[GamePosition],
    active_eval_status: Literal["pending", "leased"] | None = None,
    *,
    tactic_flaw_rows: list[GameFlaw] | None = None,
    best_moves_by_ply: dict[int, GameBestMove] | None = None,
    facepalm_by_ply: dict[int, FacepalmChipValue] | None = None,
) -> GameFlawCard:
    """Build one GameFlawCard from pre-fetched game_flaws rows.

    No DB access: everything is pre-fetched by the caller in page-batched queries
    (no N+1), e.g. fetch_page_game_flaws (chips + M+B counts),
    fetch_page_analyzed_set (analysis_state) and fetch_page_eval_positions (eval
    chart data). No per-game classify_game_flaws kernel re-call.

    Inaccuracy count comes from the oracle columns (games.white_/black_inaccuracies)
    — never from game_flaws. NULL oracle values default to 0.

    "No engine analysis" state is gated on the eval-coverage check (is_analyzed),
    NOT on game_flaws row count — an analyzed game with zero M+B flaws still
    returns analysis_state="analyzed".

    When is_analyzed and positions are provided, the three
    eval chart fields (eval_series, flaw_markers, phase_transitions) are
    populated via _build_eval_series. Unanalyzed games always get None for
    eval_series/flaw_markers (no evals exist to synthesize). When positions
    are provided for an unanalyzed game (single-game path only),
    moves and phase_transitions ARE populated — they derive from move_san/phase
    on game_positions, not from evals, so an unanalyzed game can still render a
    navigable board.

    The card surfaces every valid tactic slot regardless of
    the active tactic/severity filter — a selected card is a complete picture of
    that game's flaws, consistent with the context chips (which already ignore
    every filter, see _curate_chips_from_rows). Game SELECTION (which games
    appear at all) is still enforced upstream by query_filtered_games; this
    function only decides which tags render on an already-selected card. The two
    validity gates that remain are: (1) decided_lost — the pre-move position was
    not already decisively lost for the mover, and (2) the confidence floor
    (MIN_TACTIC_CHIP_CONFIDENCE, inside tactic_slot_visible). Both gate
    correctness/noise, not filter membership.

    tactic_flaw_rows is a both-color (ungated) row list used
    ONLY to populate the per-ply tactic map for eval-chart tooltips — it may
    include opponent rows. When None, falls back to flaw_rows so any other caller
    keeps exact existing behavior. severity_counts, chips, and all stats still
    iterate flaw_rows (player-gated) and are byte-for-byte unchanged.

    facepalm_by_ply maps a flaw ply to its facepalm score and type, computed by the repository
    query (fetch_page_facepalm_scores, library lambda); never derived in Python here (D-01).
    A ply without an entry (every non-blunder, every unscored blunder) gets neither. The type
    line of a scored blunder is replayed here from the game's stored lines (266 D-14).
    """
    severity_counts: SeverityCounts | None
    chips: list[FlawTag]
    analysis_state: Literal["analyzed", "no_engine_analysis"]

    if not is_analyzed:
        severity_counts = None
        chips = []
        analysis_state = "no_engine_analysis"
        # Unanalyzed games have no evals — do NOT synthesize an
        # all-None eval series — but moves come from game_positions.move_san and
        # do NOT depend on evals, so an unanalyzed game can still render a
        # navigable board (fixes the empty-board dead end for unanalyzed/pending
        # games). get_library_game now always fetches positions; get_library_games
        # keeps its analyzed-only positions gate, so positions is [] there.
        eval_series_data = None
        flaw_marker_data = None
        phase_transition_data = _derive_phase_transitions(positions) if positions else None
        moves_data = (
            [p.move_san for p in positions if p.move_san is not None] if positions else None
        )
    else:
        # M+B counts from game_flaws rows; inaccuracy from oracle.
        mistake_count = sum(1 for r in flaw_rows if r.severity == 1)
        blunder_count = sum(1 for r in flaw_rows if r.severity == 2)
        # Oracle columns come from lichess analysis or our engine pass; game_flaws is
        # M+B only, so inaccuracies are read from these columns.
        if game.user_color == "white":
            inaccuracy_count = game.white_inaccuracies or 0
        else:
            inaccuracy_count = game.black_inaccuracies or 0
        severity_counts = SeverityCounts(
            inaccuracy=inaccuracy_count,
            mistake=mistake_count,
            blunder=blunder_count,
        )
        chips = _curate_chips_from_rows(flaw_rows)
        analysis_state = "analyzed"
        # Populate eval chart fields for analyzed games.
        if positions:
            # Build tactic_by_ply via the shared per-slot predicate
            # (tactic_slot_visible), called with filter-neutral arguments so it only
            # applies the two validity gates (decided_lost + confidence floor) — no
            # filter/severity pruning. Game SELECTION is enforced upstream by
            # query_filtered_games (D-1: the severity gate that used to live here is
            # removed too, matching the context chips which never pruned by severity).
            # Build a ply → GamePosition index once for decided-lost lookups (per-row ply N-1).
            # tactic_flaw_rows may include opponent rows (both movers),
            # so mover_is_white is derived per-ply instead of assuming mover == user.
            pos_by_ply: dict[int, GamePosition] = {p.ply: p for p in positions}
            tactic_by_ply: dict[int, _TacticByPlyEntry] = {}
            rows_for_tactic = tactic_flaw_rows if tactic_flaw_rows is not None else flaw_rows
            for fr in rows_for_tactic:
                # Decided-lost: look up the pre-move position (ply N-1) and check.
                # mover_is_white derived from ply parity (single-source convention) so the
                # gate is correct for both player rows and opponent rows.
                entry = _build_tactic_by_ply_entry(fr, pos_by_ply)
                if entry is not None:
                    ply, tactic_entry = entry
                    tactic_by_ply[ply] = tactic_entry
            # SAN mainline for client-side per-ply board reconstruction on chart
            # hover. move_san is None on the terminal position only — filter it out
            # so moves[i] aligns with ply i (positions are ply-ordered). Quick
            # computed BEFORE _build_eval_series (not after, as
            # previously) so opening_ply_count is available to gate the new
            # best/good tiers to out-of-book plies.
            moves_data = [p.move_san for p in positions if p.move_san is not None]
            eval_series_val, flaw_marker_val, phase_transition_val = _build_eval_series(
                game,
                positions,
                tactic_by_ply=tactic_by_ply if tactic_by_ply else None,
                best_moves_by_ply=best_moves_by_ply,
                opening_ply_count=find_opening_ply_count(moves_data) if moves_data else 0,
                facepalm_by_ply=facepalm_by_ply or None,
                type_line_by_ply=_facepalm_type_lines(game, positions, facepalm_by_ply),
            )
            eval_series_data = eval_series_val
            flaw_marker_data = flaw_marker_val
            phase_transition_data = phase_transition_val
        else:
            eval_series_data = None
            flaw_marker_data = None
            phase_transition_data = None
            moves_data = None

    # Lichess-Blitz-normalized ratings for Maia ELO slider
    # conditioning. Correspondence check runs FIRST (chess.com Daily / lichess
    # correspondence lack a real-time-play equivalent in either ChessGoals
    # table) before dispatching by (platform, time_control_bucket).
    is_correspondence = is_correspondence_time_control(game.time_control_str)
    # BUG FIX: normalize_to_lichess_blitz has only
    # chess.com/lichess branches (if platform == "chess.com": ... else: # lichess).
    # Once Platform gained "flawchess", a flawchess game's rating
    # would silently fall into the lichess else-branch and get re-run through the
    # Table-2 inversion for non-blitz buckets — but a stored flawchess rating is
    # ALREADY lichess-blitz-equivalent by construction of anchor_rating.
    # Guard both call sites so a flawchess rating passes through unchanged instead
    # of being double-converted.
    is_flawchess = game.platform == "flawchess"
    white_rating_lichess_blitz = (
        game.white_rating
        if is_flawchess
        else (
            normalize_to_lichess_blitz(
                game.white_rating,
                cast(Platform, game.platform),
                cast(TimeControlBucket, game.time_control_bucket),
                is_correspondence=is_correspondence,
            )
            if game.white_rating is not None and game.time_control_bucket is not None
            else None
        )
    )
    black_rating_lichess_blitz = (
        game.black_rating
        if is_flawchess
        else (
            normalize_to_lichess_blitz(
                game.black_rating,
                cast(Platform, game.platform),
                cast(TimeControlBucket, game.time_control_bucket),
                is_correspondence=is_correspondence,
            )
            if game.black_rating is not None and game.time_control_bucket is not None
            else None
        )
    )

    # Computed unconditionally for every card (list
    # mode included), not just the single-game path. This is a few dozen dict
    # lookups against an already-loaded module-level trie (tens of
    # microseconds) — gating it to get_library_game alone would fork
    # _build_card's contract for no measurable gain.
    opening_ply_count = find_opening_ply_count(moves_data) if moves_data else 0

    return GameFlawCard(
        game_id=game.id,
        user_result=derive_user_result(game.result, game.user_color),
        played_at=game.played_at,
        time_control_bucket=game.time_control_bucket,
        platform=game.platform,
        platform_url=game.platform_url,
        white_username=game.white_username,
        black_username=game.black_username,
        white_rating=game.white_rating,
        black_rating=game.black_rating,
        white_rating_lichess_blitz=white_rating_lichess_blitz,
        black_rating_lichess_blitz=black_rating_lichess_blitz,
        opening_name=game.opening_name,
        opening_eco=game.opening_eco,
        user_color=game.user_color,
        ply_count=game.ply_count,
        termination=game.termination,
        time_control_str=game.time_control_str,
        result_fen=game.result_fen,
        severity_counts=severity_counts,
        # Canonical accuracy columns only —
        # deliberately never game.white_accuracy_imported / black_accuracy_imported.
        white_accuracy=game.white_accuracy,
        black_accuracy=game.black_accuracy,
        chips=chips,
        analysis_state=analysis_state,
        eval_series=eval_series_data,
        flaw_markers=flaw_marker_data,
        phase_transitions=phase_transition_data,
        moves=moves_data,
        initial_fen=game.initial_fen,
        active_eval_status=active_eval_status,
        opening_ply_count=opening_ply_count,
    )


async def get_library_game(
    session: AsyncSession,
    game_id: int,
) -> GameFlawCard | None:
    """Return a single GameFlawCard for any game, by id.

    This is the analysis-page game-view path
    (GET /library/games/{game_id}, used only by the Analysis board). It is
    intentionally NOT owner-scoped — any authenticated user may inspect any
    game by url (e.g. /analysis?game_id=640125) for opponent scouting and game
    sharing. The requester's identity is irrelevant to WHAT is returned; the
    only gate is "logged in", enforced by the router's current_active_user
    dependency. Returns None only when the game does not exist (router → 404).

    Data is scoped to the game's OWNER (game.user_id), not the requester: the
    flaws, positions and evals for a game live under the owner's user_id, so
    every downstream batch query is passed owner_id (a different requester would
    otherwise get empty rows).

    Reuses _build_card with the same page-batched fetches as get_library_games
    (fetch_page_analyzed_set, fetch_page_game_flaws, fetch_page_eval_positions and
    others), called with [game_id]. Queries run sequentially on the one AsyncSession
    (no asyncio.gather — CLAUDE.md §"Never use asyncio.gather on the same AsyncSession").
    """
    game = await session.get(Game, game_id)
    if game is None:
        return None

    owner_id = game.user_id  # scope data to the owner; any logged-in user may view
    game_ids = [game_id]

    is_analyzed = game_id in await library_repository.fetch_page_analyzed_set(
        session, owner_id, game_ids
    )
    flaw_rows = (await library_repository.fetch_page_game_flaws(session, owner_id, game_ids)).get(
        game_id, []
    )
    # Both-color rows for tactic tooltip population (opponent plies included).
    # WARNING: must not replace flaw_rows — counts/chips stay player-gated.
    tactic_flaw_rows = (
        await library_repository.fetch_page_game_flaws_both_colors(session, owner_id, game_ids)
    ).get(game_id, [])

    # Facepalm score per flaw ply, computed in SQL with the library lambda (D-01, D-04).
    facepalm_by_ply = (
        await library_repository.fetch_page_facepalm_scores(session, owner_id, game_ids)
    ).get(game_id, {})

    # Fetch active eval-job status for the pending→leased pill transition.
    # Sequential call on the same AsyncSession (no asyncio.gather per CLAUDE.md).
    active_map = await library_repository.fetch_page_active_eval_status(session, owner_id, game_ids)

    # Always fetch positions on the single-game path (not
    # gated on is_analyzed) — moves come from game_positions.move_san, which
    # does not depend on evals, so an unanalyzed game can still render a
    # navigable board. fetch_page_eval_positions has no analyzed-ness predicate
    # of its own; positions are scoped to owner_id (the game's owner).
    positions: list[GamePosition] = (
        await library_repository.fetch_page_eval_positions(session, owner_id, game_ids)
    ).get(game_id, [])

    # Batch-fetch stored best-move candidate rows for this
    # game, same already-user-scoped game_ids list as fetch_page_eval_positions
    # (fetch_page_best_moves has no user_id column of its own — IDOR safety comes
    # from this caller-side scoping).
    best_moves_by_ply = (await library_repository.fetch_page_best_moves(session, game_ids)).get(
        game_id, {}
    )

    return _build_card(
        game,
        flaw_rows,
        is_analyzed,
        positions,
        active_map.get(game_id),
        tactic_flaw_rows=tactic_flaw_rows,
        best_moves_by_ply=best_moves_by_ply,
        facepalm_by_ply=facepalm_by_ply,
    )


# ---------------------------------------------------------------------------
# Library-scoped "Pasted" opt-in
# ---------------------------------------------------------------------------

# The Games tab's default platform population.
# `flawchess` is in this list because bot games are opted back INTO
# the Library (the opposite of the default-exclusion the rest of the app
# applies to them). `"pgn"` is deliberately NOT in it: pasted games are
# opt-in, the OPPOSITE of how bot games are handled — a user pastes games
# that are frequently NOT their own, so they must stay hidden until the
# Library's explicit "Pasted" chip asks for them. This list must NEVER gain
# "pgn".
LIBRARY_GAMES_BASE_PLATFORMS: tuple[str, ...] = ("chess.com", "lichess", "flawchess")


def resolve_library_platforms(
    platform: Sequence[str] | None,
    *,
    include_pasted: bool,
    surface: Literal["games", "analytics"],
) -> list[str]:
    """Resolve the platform list a Library surface should query.

    Each Library surface has its own correct default population, so a single
    shared base would silently change one of them:
    - surface="games" (GET /library/games): the Games tab shows flawchess
      bot-practice games, so its base is
      LIBRARY_GAMES_BASE_PLATFORMS (chess.com/lichess/flawchess).
    - surface="analytics" (flaw-stats/flaws/flaw-comparison/tactic-comparison):
      these surfaces do NOT show bot games — their base is
      ANALYTICS_INCLUDED_PLATFORMS (chess.com/lichess), the explicit-list
      equivalent of the `platform=None` default through apply_game_filters
      (test_analytics_included_platforms_list_equals_default keeps
      the two readings equal).

    When `platform` is already explicit (caller passed a list), that list is
    the starting point instead of either base — an explicit caller selection
    is preserved, only extended.

    `include_pasted` is purely additive: when True and "pgn" is not already
    present, it is appended. It never removes or replaces anything, and it
    never mutates the input list.
    """
    if platform is not None:
        base = list(platform)
    elif surface == "games":
        base = list(LIBRARY_GAMES_BASE_PLATFORMS)
    else:
        base = list(ANALYTICS_INCLUDED_PLATFORMS)
    if include_pasted and "pgn" not in base:
        base.append("pgn")
    return base


async def get_library_games(
    session: AsyncSession,
    user_id: int,
    *,
    time_control: list[str] | None,
    platform: list[str] | None,
    rated: bool | None,
    opponent_type: str,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: list[str] | None,
    flaw_tags: list[str] | None = None,
    tactic_families: list[str] | None = None,
    tactic_orientation: Literal["either", "missed", "allowed"] = "either",
    min_tactic_depth: int | None = None,
    max_tactic_depth: int | None = None,
    offset: int,
    limit: int,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
    has_gem: bool | None = None,
    has_great: bool | None = None,
    include_pasted: bool = False,
) -> LibraryGamesResponse:
    """Return the flaw-filtered paginated games archive.

    No per-game kernel re-call; page-batched queries cover the page (game_flaws,
    analyzed set, eval positions, eval status, best moves). The two that decide
    chips, counts and analysis state:
    1. fetch_page_game_flaws — one query for all game_flaws rows (chips + M+B counts)
    2. fetch_page_analyzed_set — one query for the eval-coverage-analyzed subset

    Inaccuracy count comes from oracle columns (games.white_/black_inaccuracies),
    never from game_flaws. Analysis state is gated on eval coverage, not
    on game_flaws row presence (never a false 0/0/0).

    apply_game_filters excludes platform='flawchess' by default. The Library
    Games tab is the one surface that SHOULD show flawchess bot-practice games,
    so when the caller passes no explicit platform filter, substitute an explicit
    list covering all three platforms to opt back in. NOTE: this alone is not
    sufficient for a bot game to actually surface here — the router's
    `opponent_type` query param defaults to "human", which independently
    excludes is_computer_game=True rows, so the caller must also send
    opponent_type="bot" or "all".

    `include_pasted` is the Library-only
    opt-in that reveals `platform='pgn'` games, off by default, additive to
    whatever population this tab already shows — resolved through
    resolve_library_platforms (surface="games") so pasted games join the
    existing chess.com/lichess/flawchess default rather than replacing it.

    has_gem / has_great: threaded straight through to
    query_filtered_games -> apply_game_filters -> best_move_exists_from_table,
    no transformation at this layer.
    """
    library_platform = resolve_library_platforms(
        platform, include_pasted=include_pasted, surface="games"
    )
    try:
        games, matched_count = await library_repository.query_filtered_games(
            session,
            user_id=user_id,
            time_control=time_control,
            platform=library_platform,
            rated=rated,
            opponent_type=opponent_type,
            from_date=from_date,
            to_date=to_date,
            flaw_severity=flaw_severity,
            flaw_tags=flaw_tags,
            tactic_families=tactic_families,
            tactic_orientation=tactic_orientation,
            min_tactic_depth=min_tactic_depth,
            max_tactic_depth=max_tactic_depth,
            offset=offset,
            limit=limit,
            opponent_gap_min=opponent_gap_min,
            opponent_gap_max=opponent_gap_max,
            color=color,
            has_gem=has_gem,
            has_great=has_great,
        )

        if not games:
            return LibraryGamesResponse(
                games=[],
                matched_count=matched_count,
                offset=offset,
                limit=limit,
            )

        page_game_ids = [g.id for g in games]

        # Batch fetch game_flaws for the whole page (one query, grouped by game_id).
        page_flaws = await library_repository.fetch_page_game_flaws(session, user_id, page_game_ids)

        # Both-color rows for tactic tooltip population (opponent plies included).
        # WARNING: must not replace page_flaws — counts/chips stay player-gated.
        page_tactic_flaws = await library_repository.fetch_page_game_flaws_both_colors(
            session, user_id, page_game_ids
        )

        # Facepalm score per (game, flaw ply) from the library-lambda expression (D-01, D-04).
        page_facepalm = await library_repository.fetch_page_facepalm_scores(
            session, user_id, page_game_ids
        )

        # Batch fetch the analyzed subset (eval-coverage gate — not game_flaws presence).
        analyzed_set = await library_repository.fetch_page_analyzed_set(
            session, user_id, page_game_ids
        )

        # Batch-load positions for analyzed games only (no N+1).
        # Scoped to analyzed_set so unanalyzed games incur zero position rows.
        analyzed_game_ids = [gid for gid in page_game_ids if gid in analyzed_set]
        page_positions = await library_repository.fetch_page_eval_positions(
            session, user_id, analyzed_game_ids
        )

        # Batch-fetch active eval-job status (pending|leased) for the page.
        # Sequential call on the same AsyncSession (no asyncio.gather per CLAUDE.md).
        active_status_map = await library_repository.fetch_page_active_eval_status(
            session, user_id, page_game_ids
        )

        # Batch-fetch stored best-move candidate rows,
        # scoped to the same analyzed_game_ids as page_positions (unanalyzed
        # games have no eval_series to attach tiers to). No user_id scoping of
        # its own — IDOR safety comes from this already-user-scoped id list.
        page_best_moves = await library_repository.fetch_page_best_moves(session, analyzed_game_ids)

        cards = [
            _build_card(
                game,
                page_flaws.get(game.id, []),
                game.id in analyzed_set,
                page_positions.get(game.id, []),
                active_status_map.get(game.id),
                tactic_flaw_rows=page_tactic_flaws.get(game.id, []),
                best_moves_by_ply=page_best_moves.get(game.id, {}),
                facepalm_by_ply=page_facepalm.get(game.id, {}),
            )
            for game in games
        ]
    except Exception as exc:  # noqa: BLE001 — capture before re-raise for Sentry
        sentry_sdk.set_context("library_games", {"user_id": user_id})
        sentry_sdk.capture_exception(exc)
        raise

    return LibraryGamesResponse(
        games=cards,
        matched_count=matched_count,
        offset=offset,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# Stats panel — GET /api/library/flaw-stats
# ---------------------------------------------------------------------------

_PER_100 = 100.0
# Trailing rolling window (games) for the flaw trend chart. Matches the Endgame ELO
# Timeline window (endgame_service.ENDGAME_ELO_TIMELINE_WINDOW = 100) so the two
# time-series charts read consistently.
FLAW_TREND_WINDOW = 100
# 257 D-18: a window shows the facepalm band only when at least this fraction of its game_flaws
# blunders are scored. Prod (2026-11-20): about 93% of users' blunders are scored, flat across
# years, so a full window clears it; freshly imported games that Maia has not scored yet would
# otherwise read as a sudden drop in facepalm blunders.
FACEPALM_MIN_SCORED_COVERAGE: float = 0.8
# A game without own blunders in game_flaws (absent from fetch_facepalm_counts).
_NO_FACEPALM_COUNTS = FacepalmGameCounts(blunders=0, scored=0, facepalm=0)


def _user_moves_from_ply_count(user_color: str, ply_count: int) -> int:
    """User move count from total half-moves (ply_count). White moves first.

    ply_count is the total number of half-moves (== max game_positions.ply). White
    plays the odd-indexed half-moves -> ceil(ply_count/2); black the even ones ->
    floor(ply_count/2). (game_flaws.ply is a 0-indexed from-position 0..ply_count-1,
    a separate numbering — irrelevant here since the trend reads oracle counts.)
    """
    if user_color == "white":
        return (ply_count + 1) // 2  # ceil
    return ply_count // 2  # floor


def _window_facepalm(
    counts: Sequence[FacepalmGameCounts], facepalm_rates: Sequence[float]
) -> tuple[float | None, float | None]:
    """(facepalm_rate, facepalm_share) of one trend window (257 D-17 to D-19).

    facepalm_rate is the macro mean of the per-game facepalm rates (per 100 user moves), like
    blunder_rate, scaled up by blunders / scored; facepalm_share pools facepalm / scored
    blunders (sum over sum). Both are null below FACEPALM_MIN_SCORED_COVERAGE scored blunders;
    a window without any blunder has a zero band and no share.
    """
    blunders = sum(c.blunders for c in counts)
    if blunders == 0:
        return 0.0, None
    scored = sum(c.scored for c in counts)
    if scored / blunders < FACEPALM_MIN_SCORED_COVERAGE:
        return None, None
    facepalm = sum(c.facepalm for c in counts)
    # Bug fix (PR #495 review): an unscored blunder used to count as "not a facepalm" in the
    # rate while the share divided by scored blunders only, so a window at 80% coverage drew
    # the band 20% too low and it dipped as unscored games entered. Scaling by blunders /
    # scored assumes the unscored blunders are facepalms at the scored blunders' rate; the
    # coverage gate above caps the factor at 1 / FACEPALM_MIN_SCORED_COVERAGE.
    rate = round(sum(facepalm_rates) / len(facepalm_rates) * blunders / scored, 4)
    return rate, round(facepalm / scored, 4)


def _compute_flaw_trend(
    rows: list[Any], facepalm_by_game: Mapping[int, FacepalmGameCounts] | None = None
) -> list[FlawTrendPoint]:
    """ISO-week per-100-move MACRO flaw trend over a trailing FLAW_TREND_WINDOW window.

    Mirrors the Endgame ELO Timeline windowing (endgame_service.compute_score_gap_timeline):
    walk games chronologically, keep a trailing FLAW_TREND_WINDOW-game window of per-game
    rates, and emit ONE point per ISO week — the window state at that week's last game.
    Each rate is the macro mean over the window of (oracle_count / user_moves * 100), the
    same per-game-then-mean aggregation the KPI cards use. per_week_games is the games
    that ISO week (drives the volume bars). Weeks whose window has fewer than
    MIN_GAMES_FOR_TIMELINE games are dropped (partial-window floor).

    257 D-17: the same walk also builds the facepalm band. facepalm_by_game maps game id to
    its own-blunder counts from fetch_facepalm_counts (a game absent from it has none); the
    facepalm rate is averaged per game like blunder_rate, so the band sits under the Blunders
    line on the same basis, and _window_facepalm applies the D-18 coverage gate. With
    facepalm_by_game None (the counts are unavailable) every point has a null band and share.

    rows come from fetch_flaw_trend_rows: (game_id, played_at, user_color, ply_count,
    blunders, mistakes, inaccuracies), oracle move-quality counts picked by color,
    played_at ASC.
    """
    facepalm_available = facepalm_by_game is not None
    facepalm_counts = facepalm_by_game or {}
    b_rates: list[float] = []
    m_rates: list[float] = []
    i_rates: list[float] = []
    f_rates: list[float] = []
    game_counts: list[FacepalmGameCounts] = []
    per_week_games: dict[tuple[int, int], int] = {}
    point_by_week: dict[tuple[int, int], FlawTrendPoint] = {}

    for row in rows:
        moves = _user_moves_from_ply_count(row.user_color, int(row.ply_count))
        if moves <= 0:
            continue
        b_rates.append(int(row.blunders or 0) / moves * _PER_100)
        m_rates.append(int(row.mistakes or 0) / moves * _PER_100)
        i_rates.append(int(row.inaccuracies or 0) / moves * _PER_100)
        counts = facepalm_counts.get(int(row.game_id), _NO_FACEPALM_COUNTS)
        game_counts.append(counts)
        f_rates.append(counts.facepalm / moves * _PER_100)

        iso = row.played_at.isocalendar()
        week_key = (iso.year, iso.week)
        per_week_games[week_key] = per_week_games.get(week_key, 0) + 1

        window_b = b_rates[-FLAW_TREND_WINDOW:]
        n = len(window_b)
        if n < MIN_GAMES_FOR_TIMELINE:
            continue
        window_m = m_rates[-FLAW_TREND_WINDOW:]
        window_i = i_rates[-FLAW_TREND_WINDOW:]
        facepalm_rate, facepalm_share = (
            _window_facepalm(game_counts[-FLAW_TREND_WINDOW:], f_rates[-FLAW_TREND_WINDOW:])
            if facepalm_available
            else (None, None)
        )
        # Last-write-wins per ISO week -> the point reflects the week's final game,
        # so per_week_games (accumulated above) is the full week count at emit time.
        monday = datetime.date.fromisocalendar(iso.year, iso.week, 1)
        point_by_week[week_key] = FlawTrendPoint(
            date=monday.isoformat(),
            blunder_rate=round(sum(window_b) / n, 4),
            mistake_rate=round(sum(window_m) / n, 4),
            inaccuracy_rate=round(sum(window_i) / n, 4),
            games_in_window=n,
            per_week_games=per_week_games[week_key],
            facepalm_rate=facepalm_rate,
            facepalm_share=facepalm_share,
        )
    return [point_by_week[key] for key in sorted(point_by_week)]


def _compute_flaw_trend_by_tc(
    rows: Sequence[Any], facepalm_by_game: Mapping[int, FacepalmGameCounts] | None = None
) -> list[FlawTrendTc]:
    """One Flaws Timeline series per time control.

    Buckets the trend rows by their tc column and runs the unchanged
    _compute_flaw_trend per TC in LIBRARY_TC_ORDER (facepalm_by_game passes through, 257 D-17).
    A TC is emitted only when it has at least one trend point (the partial-window floor
    can leave a TC with none).
    """
    rows_by_tc = _bucket_rows_by_tc(rows)
    series: list[FlawTrendTc] = []
    for tc in LIBRARY_TC_ORDER:
        points = _compute_flaw_trend(rows_by_tc.get(tc, []), facepalm_by_game)
        if points:
            series.append(FlawTrendTc(tc=tc, points=points))
    return series


def _empty_stats() -> FlawStatsResponse:
    """Zero-valued stats for an empty analyzed set (never raises)."""
    return FlawStatsResponse(
        trend_by_tc=[],
        trend_window=FLAW_TREND_WINDOW,
        analyzed_n=0,
    )


async def _fetch_trend_facepalm_counts(
    session: AsyncSession,
    user_id: int,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    opponent_type: str,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
    color: str | None,
) -> dict[int, FacepalmGameCounts] | None:
    """The timeline's per-game facepalm counts, or None when the facepalm scan fails.

    Bug fix (PR #495 review): the facepalm scan is the heavy statement of /library/flaw-stats,
    and it used to share the trend's try block, so a timeout on it failed the whole Flaws
    Timeline. It now runs in a savepoint: a failure is captured, the savepoint rolls back (the
    session stays usable) and the trend is served with a null facepalm band.
    Sequential on the same session (never gather): the counts key by game id.
    """
    try:
        async with session.begin_nested():
            return await library_repository.fetch_facepalm_counts(
                session,
                user_id,
                time_control=time_control,
                platform=platform,
                rated=rated,
                opponent_type=opponent_type,
                from_date=from_date,
                to_date=to_date,
                flaw_severity=flaw_severity,
                opponent_gap_min=opponent_gap_min,
                opponent_gap_max=opponent_gap_max,
                color=color,
            )
    except Exception as exc:  # noqa: BLE001 — the trend must survive a facepalm failure
        sentry_sdk.set_tag("source", "api")
        sentry_sdk.set_context("flaw_stats_facepalm", {"user_id": user_id})
        sentry_sdk.capture_exception(exc)
        return None


async def get_flaw_stats(
    session: AsyncSession,
    user_id: int,
    *,
    time_control: list[str] | None,
    platform: list[str] | None,
    rated: bool | None,
    opponent_type: str,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: list[str] | None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
    include_pasted: bool = False,
) -> FlawStatsResponse:
    """Analyzed-game count + per-TC Flaws Timeline over the filtered set.

    Pipeline:
    1. count_filtered_and_analyzed — analyzed_n (eval-coverage gate). An empty
       analyzed set returns zeros + empty trend_by_tc, never raises.
    2. fetch_flaw_trend_rows — oracle per-game rows (with their tc), bucketed per time
       control by _compute_flaw_trend_by_tc.
    3. fetch_facepalm_counts — per-game (blunders, scored, facepalm) counts of the user's own
       blunders (257 D-17), averaged over the same window walk as the trend.

    analyzed_n derives from the eval-coverage subquery — NOT from game_flaws
    row counts. An analyzed game with zero M+B flaws counts toward
    analyzed_n. This endpoint returns no severity counts, rates or tag distribution:
    the tiles read the flaw-comparison bullets.

    `include_pasted` opts pasted games into
    this analytics surface's own default population (resolve_library_platforms,
    surface="analytics" — chess.com/lichess, NOT flawchess), off by default.
    """
    platform = resolve_library_platforms(
        platform, include_pasted=include_pasted, surface="analytics"
    )
    try:
        # Omit flaw_severity so analyzed_n spans the WHOLE filtered game set (a flaw
        # EXISTS would drop analyzed games without a matching flaw).
        _total_n, analyzed_n = await library_repository.count_filtered_and_analyzed(
            session,
            user_id=user_id,
            time_control=time_control,
            platform=platform,
            rated=rated,
            opponent_type=opponent_type,
            from_date=from_date,
            to_date=to_date,
            opponent_gap_min=opponent_gap_min,
            opponent_gap_max=opponent_gap_max,
            color=color,
        )
        if analyzed_n == 0:
            return _empty_stats()

        # Trend reads the games-table oracle columns directly (no analyzed_subq /
        # game_flaws) — its own oracle-present gate defines "analyzed" for the chart.
        trend_rows = await library_repository.fetch_flaw_trend_rows(
            session,
            user_id,
            time_control=time_control,
            platform=platform,
            rated=rated,
            opponent_type=opponent_type,
            from_date=from_date,
            to_date=to_date,
            flaw_severity=flaw_severity,
            opponent_gap_min=opponent_gap_min,
            opponent_gap_max=opponent_gap_max,
            color=color,
        )
    except Exception as exc:  # noqa: BLE001 — capture before re-raise for Sentry
        sentry_sdk.set_context("flaw_stats", {"user_id": user_id})
        sentry_sdk.capture_exception(exc)
        raise

    facepalm_by_game: dict[int, FacepalmGameCounts] | None = None
    if trend_rows:
        facepalm_by_game = await _fetch_trend_facepalm_counts(
            session,
            user_id,
            time_control=time_control,
            platform=platform,
            rated=rated,
            opponent_type=opponent_type,
            from_date=from_date,
            to_date=to_date,
            flaw_severity=flaw_severity,
            opponent_gap_min=opponent_gap_min,
            opponent_gap_max=opponent_gap_max,
            color=color,
        )

    return FlawStatsResponse(
        trend_by_tc=_compute_flaw_trend_by_tc(trend_rows, facepalm_by_game),
        trend_window=FLAW_TREND_WINDOW,
        analyzed_n=analyzed_n,
    )


# ---------------------------------------------------------------------------
# Flaws subtab — GET /api/library/flaws
# ---------------------------------------------------------------------------

# Default severity tags when none are specified: all three tags, which is the full mistake +
# blunder set. Two tags (mistake + blunder) would now drop facepalm blunders, because Blunder
# means "not a facepalm" in the Flaws filter (260 D-08, research Pitfall 2).
_DEFAULT_SEVERITY: list[FlawSeverityFilter] = list(FLAW_SEVERITY_FILTER_VALUES)


async def get_library_flaws(
    session: AsyncSession,
    user_id: int,
    *,
    severity: list[FlawSeverityFilter],
    tags: list[FlawTag],
    time_control: list[str] | None,
    platform: list[str] | None,
    rated: bool | None,
    opponent_type: str,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    color: str | None,
    tactic_families: list[str] | None = None,
    tactic_orientation: TacticOrientation = "either",
    min_tactic_depth: int | None = None,
    max_tactic_depth: int | None = None,
    offset: int,
    limit: int,
    include_pasted: bool = False,
) -> LibraryFlawsResponse:
    """Paginated per-flaw list for the Flaws subtab.

    Each row is one flawed position from game_flaws, ordered recent-first
    (g.played_at DESC, f.ply ASC), with page size 20.

    Severity defaults to all three tags (facepalm / blunder / mistake, the full mistake +
    blunder set) when unset. User-scoped (IDOR: user_id
    comes from the authenticated user only — the caller must never derive it
    from a request parameter). Predicate shared with the Games EXISTS filter
    (build_flaw_filter_clauses) to enforce cross-tab unification.

    Args:
        session: AsyncSession for DB access.
        user_id: Authenticated user's ID — always scopes the query (IDOR).
        severity: Severity tags from the request (260 D-08). Empty defaults to all
                  three tags here.
        tags: FlawTag values to filter on (phase tags excluded at HTTP layer).
        time_control / platform / rated / opponent_type / from_date / to_date /
          color: Game-metadata filters.
        offset: Pagination offset (>= 0).
        limit: Page size (1..100, default 20).
        include_pasted: the Library-only
          opt-in that reveals `platform='pgn'` games on the Flaws tab, off by
          default, resolved through resolve_library_platforms(surface="analytics")
          so it never admits flawchess bot games (this surface's own default
          population excludes them, unlike the Games tab).
    """
    effective_severity = severity if severity else _DEFAULT_SEVERITY
    platform = resolve_library_platforms(
        platform, include_pasted=include_pasted, surface="analytics"
    )
    try:
        flaws, matched_count = await library_repository.query_flaws(
            session,
            user_id=user_id,
            severity=effective_severity,
            tags=tags,
            time_control=time_control,
            platform=platform,
            rated=rated,
            opponent_type=opponent_type,
            from_date=from_date,
            to_date=to_date,
            color=color,
            tactic_families=tactic_families,
            orientation=tactic_orientation,
            min_tactic_depth=min_tactic_depth,
            max_tactic_depth=max_tactic_depth,
            offset=offset,
            limit=limit,
        )
    except Exception as exc:  # noqa: BLE001 — capture before re-raise for Sentry
        sentry_sdk.set_context("library_flaws", {"user_id": user_id})
        sentry_sdk.capture_exception(exc)
        raise

    return LibraryFlawsResponse(
        flaws=flaws,
        matched_count=matched_count,
        offset=offset,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# You-vs-Opponent flaw comparison
# ---------------------------------------------------------------------------

# Named constant — no magic number (CLAUDE.md no-magic-numbers rule).
# Matches §5 cohort inclusion basis: only users with >= 20 analyzed games
# were included in the benchmark pool, so the user's delta and the zone
# rest on comparable sample sizes.
FLAW_COMPARISON_GATE: int = 20

# A cell gets a red/green verdict only when the 99% CI on its mean
# per-game gap excludes 0. The test is score_confidence.compute_paired_difference_test
# (shared with the endgame pages). The frontend checks the band position separately: a
# gap outside the band whose CI still covers 0 renders neutral, like a typical one.
# One game has no variance, so its CI is None and ci_excludes() returns False.


def _paired_gap_test(
    deltas: Sequence[float],
) -> tuple[float, float | None, float | None, float | None, bool]:
    """Return (mean, p_value, ci_low, ci_high, significant) for per-game gaps.

    p_value is None below the helper's n-gate and the CI is None below two games
    (compute_paired_difference_test semantics); significant is the 99% CI excluding 0.
    """
    mean, p_value, ci_low, ci_high = compute_paired_difference_test(deltas, z=VERDICT_CI_Z_99)
    return mean, p_value, ci_low, ci_high, ci_excludes(0.0, ci_low, ci_high)


# TC order of the per-TC payloads (fast to slow, same as the TC switch).
LIBRARY_TC_ORDER: Final[tuple[TimeControlBucket, ...]] = ("bullet", "blitz", "rapid", "classical")


def _bucket_rows_by_tc(rows: Sequence[Any]) -> dict[str, list[Any]]:
    """Group per-game rows by their tc column.

    One fetched row set serves every TC, so the switch never costs an extra query.
    """
    by_tc: dict[str, list[Any]] = {}
    for row in rows:
        by_tc.setdefault(str(row.tc), []).append(row)
    return by_tc


def _build_flaw_bullet(
    metric: FlawDeltaMetric,
    tc: TimeControlBucket,
    deltas: list[float],
    player_rates: list[float],
    opp_rates: list[float],
    player_total: int,
    opp_total: int,
) -> FlawBullet:
    """Build one FlawBullet from the per-game accumulators of one metric in one TC."""
    band = flaw_delta_zone(metric, tc)
    if player_total == 0 and opp_total == 0:
        # Zero-event: no events on either side, render muted placeholder
        return FlawBullet(
            tag=metric,
            delta=None,
            ci_low=None,
            ci_high=None,
            player_rate=None,
            opp_rate=None,
            p_value=None,
            player_events=0,
            opp_events=0,
            zone_lo=band.zone_lo,
            zone_hi=band.zone_hi,
            has_zone=True,
            significant=False,
        )
    mean, p_value, ci_low, ci_high, significant = _paired_gap_test(deltas)
    return FlawBullet(
        tag=metric,
        delta=mean,
        ci_low=ci_low,
        ci_high=ci_high,
        player_rate=sum(player_rates) / len(player_rates) if player_rates else 0.0,
        opp_rate=sum(opp_rates) / len(opp_rates) if opp_rates else 0.0,
        p_value=p_value,
        player_events=player_total,
        opp_events=opp_total,
        zone_lo=band.zone_lo,
        zone_hi=band.zone_hi,
        has_zone=True,
        significant=significant,
    )


@dataclass(frozen=True)
class _PairedSeries:
    """Per-game paired series of one (player column, opponent column) pair in one TC."""

    deltas: list[float]
    player_rates: list[float]
    opp_rates: list[float]
    player_total: int
    opp_total: int


def _paired_series(rows: Sequence[Any], player_col: str, opp_col: str) -> _PairedSeries:
    """Collect the paired per-game rates of one player/opponent column pair.

    The single owner of the denominator rule for the 12 bullets and the crossed cells:
    both sides are divided by the USER's move count * 100, so the comparison stays
    paired and player_rate - opp_rate == delta exactly. Rows with a degenerate
    denominator are skipped (should be excluded by the anchor).
    """
    deltas: list[float] = []
    player_rates: list[float] = []
    opp_rates: list[float] = []
    player_total = 0
    opp_total = 0
    for row in rows:
        user_moves = int(row.user_moves) if row.user_moves else 0
        if user_moves <= 0:
            continue
        player_count = int(getattr(row, player_col, 0) or 0)
        opp_count = int(getattr(row, opp_col, 0) or 0)
        player_total += player_count
        opp_total += opp_count
        player_rate = player_count / user_moves * 100.0
        opp_rate = opp_count / user_moves * 100.0
        player_rates.append(player_rate)
        opp_rates.append(opp_rate)
        deltas.append(player_rate - opp_rate)
    return _PairedSeries(deltas, player_rates, opp_rates, player_total, opp_total)


def _compute_bullets(rows: Sequence[Any], tc: TimeControlBucket) -> list[FlawBullet]:
    """Aggregate one TC's per-game rows into the 12 FlawBullet objects (FLAW_DELTA_METRICS order).

    Each row has: game_id, tc, user_moves, player_<tag>, opp_<tag> for all 12 tags.
    For each metric: _paired_series collects per-game deltas (player - opp) /
    user_moves * 100, the per-game player and opponent rates, and total event counts.
    Zero-event bullet: both sides = 0 across all games → delta=None (not 0.0).
    Zone bounds come from the per-TC registry via flaw_delta_zone(metric, tc).
    """
    bullets: list[FlawBullet] = []
    for tag in FLAW_DELTA_METRICS:
        series = _paired_series(rows, f"player_{tag}", f"opp_{tag}")
        bullets.append(
            _build_flaw_bullet(
                tag,
                tc,
                series.deltas,
                series.player_rates,
                series.opp_rates,
                series.player_total,
                series.opp_total,
            )
        )
    return bullets


def _build_tempo_phase_cell(
    tempo: FlawTempoMetric,
    phase: FlawPhaseMetric,
    series: _PairedSeries,
    tc: TimeControlBucket,
) -> TempoPhaseCell:
    """Build one crossed TempoPhaseCell; mirrors _build_flaw_bullet.

    The band comes from tempo_phase_zone: None for the degenerate
    low_clock x opening cell (has_zone False, zones 0.0), set on both return paths.
    """
    band = tempo_phase_zone(tempo, phase, tc)
    zone_lo = band.zone_lo if band is not None else 0.0
    zone_hi = band.zone_hi if band is not None else 0.0
    has_zone = band is not None
    if series.player_total == 0 and series.opp_total == 0:
        # Zero-event cell: no flaw carries this tempo AND phase on either side.
        return TempoPhaseCell(
            tempo=tempo,
            phase=phase,
            delta=None,
            ci_low=None,
            ci_high=None,
            player_rate=None,
            opp_rate=None,
            p_value=None,
            player_events=0,
            opp_events=0,
            zone_lo=zone_lo,
            zone_hi=zone_hi,
            has_zone=has_zone,
            significant=False,
        )
    mean, p_value, ci_low, ci_high, significant = _paired_gap_test(series.deltas)
    n_games = len(series.player_rates)
    return TempoPhaseCell(
        tempo=tempo,
        phase=phase,
        delta=mean,
        ci_low=ci_low,
        ci_high=ci_high,
        player_rate=sum(series.player_rates) / n_games if n_games else 0.0,
        opp_rate=sum(series.opp_rates) / n_games if n_games else 0.0,
        p_value=p_value,
        player_events=series.player_total,
        opp_events=series.opp_total,
        zone_lo=zone_lo,
        zone_hi=zone_hi,
        has_zone=has_zone,
        significant=significant,
    )


def _compute_tempo_phase_cells(rows: Sequence[Any], tc: TimeControlBucket) -> list[TempoPhaseCell]:
    """The 9 crossed tempo x phase cells of one TC, phase-major.

    Same paired per-100-user-moves machinery as the bullets, over the crossed COUNT
    FILTER columns. Flaws with NULL tempo are counted in no cell. Each cell carries its
    benchmark band for this TC.
    """
    cells: list[TempoPhaseCell] = []
    for phase in TEMPO_PHASE_PHASES:
        for tempo in TEMPO_PHASE_TEMPOS:
            series = _paired_series(
                rows,
                library_repository.tempo_phase_count_label("player", tempo, phase),
                library_repository.tempo_phase_count_label("opp", tempo, phase),
            )
            cells.append(_build_tempo_phase_cell(tempo, phase, series, tc))
    return cells


def _build_facepalm_bullet(
    metric: FacepalmMetric, tc: TimeControlBucket, series: _PairedSeries
) -> FacepalmBullet:
    """Build one FacepalmBullet; mirrors _build_flaw_bullet with the provisional per-TC band.

    The band comes from FACEPALM_ZONES (quick 261121-ha7, prod-derived, replaced by
    SEED-261120-bzq) and is set on both return paths with has_zone True. Significance is
    unchanged; the frontend applies the standard verdict (significant AND outside the band).
    """
    band = facepalm_zone(metric, tc)
    if series.player_total == 0 and series.opp_total == 0:
        # Zero-event row: no facepalm on either side, render a muted placeholder.
        return FacepalmBullet(
            tag=metric,
            delta=None,
            ci_low=None,
            ci_high=None,
            player_rate=None,
            opp_rate=None,
            p_value=None,
            player_events=0,
            opp_events=0,
            zone_lo=band.zone_lo,
            zone_hi=band.zone_hi,
            has_zone=True,
            significant=False,
        )
    mean, p_value, ci_low, ci_high, significant = _paired_gap_test(series.deltas)
    n_games = len(series.player_rates)
    return FacepalmBullet(
        tag=metric,
        delta=mean,
        ci_low=ci_low,
        ci_high=ci_high,
        player_rate=sum(series.player_rates) / n_games if n_games else 0.0,
        opp_rate=sum(series.opp_rates) / n_games if n_games else 0.0,
        p_value=p_value,
        player_events=series.player_total,
        opp_events=series.opp_total,
        zone_lo=band.zone_lo,
        zone_hi=band.zone_hi,
        has_zone=True,
        significant=significant,
    )


def _compute_facepalm_bullets(tc: TimeControlBucket, rows: Sequence[Any]) -> list[FacepalmBullet]:
    """The three facepalm rows of one TC in FACEPALM_METRICS order (257 D-12).

    Rows carry player_/opp_ facepalm, facepalm_missed_win and facepalm_allowed_loss counts;
    _paired_series owns the per-100-user-moves denominator, so each row stays paired per game
    and a type is only ever set against the same type of the opponents (D-04).
    """
    return [
        _build_facepalm_bullet(
            metric, tc, _paired_series(rows, f"player_{metric}", f"opp_{metric}")
        )
        for metric in FACEPALM_METRICS
    ]


def _facepalm_low_coverage(rows: Sequence[Any]) -> bool:
    """True when either side has too few scored blunders in these games (257 D-18 basis).

    Bug fix (PR #495 review): an unscored blunder is in no facepalm count, so a side whose
    blunders are mostly unscored read as a near-zero facepalm rate. Opponent blunders were
    scored by a later backfill than the user's own, and on prod some accounts have nearly all
    own blunders scored against a small share of their opponents', which showed as a large,
    "significant" gap. The comparison now needs FACEPALM_MIN_SCORED_COVERAGE on both sides,
    the gate the Flaws Timeline band already uses. A side without blunders is covered.
    """
    for side in ("player", "opp"):
        blunders = sum(int(getattr(row, f"{side}_blunders") or 0) for row in rows)
        scored = sum(int(getattr(row, f"{side}_blunders_scored") or 0) for row in rows)
        if blunders > 0 and scored / blunders < FACEPALM_MIN_SCORED_COVERAGE:
            return True
    return False


def _facepalm_comparison_tc(tc: TimeControlBucket, rows: Sequence[Any]) -> FacepalmComparisonTc:
    """One TC's facepalm entry: the three rows, or none when the scored coverage is too low."""
    if _facepalm_low_coverage(rows):
        return FacepalmComparisonTc(tc=tc, bullets=[], low_coverage=True)
    return FacepalmComparisonTc(tc=tc, bullets=_compute_facepalm_bullets(tc, rows))


# ---------------------------------------------------------------------------
# Recent window (258): the snapshot charts describe the player's recent play
# ---------------------------------------------------------------------------


def months_before(moment: datetime.datetime, months: int) -> datetime.datetime:
    """Calendar-month subtraction with month-end clamping, tzinfo kept.

    The same arithmetic as PostgreSQL `ts - INTERVAL 'N months'` (Feb 29 minus 36 months is
    Feb 28; Mar 31 minus 1 month is Feb 28/29). The project has no dateutil dependency.
    """
    total = moment.year * 12 + (moment.month - 1) - months
    year, month0 = divmod(total, 12)
    day = min(moment.day, calendar.monthrange(year, month0 + 1)[1])
    return moment.replace(year=year, month=month0 + 1, day=day)


def recent_window_start(
    now_utc: datetime.datetime, from_date: datetime.date | None, to_date: datetime.date | None
) -> datetime.datetime | None:
    """Lower played_at bound of the recent window; None when an explicit date range replaces it.

    258 D-04: any explicit date bound (a preset sends both, a custom range may send one)
    replaces the 36 months; the per-TC games cap still applies.
    """
    if from_date is not None or to_date is not None:
        return None
    return months_before(now_utc, RECENCY_WINDOW_MONTHS)


@dataclass(frozen=True)
class TcWindowSummary:
    """One time control's slice of the recent window (the numbers the basis line states)."""

    total_n: int
    analyzed_n: int
    tactic_analyzed_n: int
    sample_since: datetime.date | None
    cap_reached: bool
    analyzed_ids: tuple[int, ...]
    tactic_ids: tuple[int, ...]


def summarize_window(
    rows: Sequence[RecentWindowRow], cap: int
) -> dict[TimeControlBucket, TcWindowSummary]:
    """Group the window rows by TC: counts, oldest game date, cap flag and the id sets.

    Pure, so the basis line, the tiles and the cards (all fed from these ids) cannot drift.
    """
    by_tc: dict[TimeControlBucket, list[RecentWindowRow]] = {}
    for row in rows:
        by_tc.setdefault(row.tc, []).append(row)
    summaries: dict[TimeControlBucket, TcWindowSummary] = {}
    for tc, tc_rows in by_tc.items():
        analyzed_ids = tuple(r.game_id for r in tc_rows if r.analyzed)
        tactic_ids = tuple(r.game_id for r in tc_rows if r.tactic_ready)
        summaries[tc] = TcWindowSummary(
            total_n=len(tc_rows),
            analyzed_n=len(analyzed_ids),
            tactic_analyzed_n=len(tactic_ids),
            sample_since=min(r.played_at for r in tc_rows).date(),
            cap_reached=len(tc_rows) >= cap,
            analyzed_ids=analyzed_ids,
            tactic_ids=tactic_ids,
        )
    return summaries


async def _fetch_recent_window(
    session: AsyncSession,
    user_id: int,
    *,
    now_utc: datetime.datetime,
    filter_kwargs: Mapping[str, Any],
) -> dict[TimeControlBucket, TcWindowSummary]:
    """The recent window of one request, summarized per TC.

    Shared by the three comparison endpoints so they all use one window definition (258 D-06).
    """
    window_start = recent_window_start(
        now_utc, filter_kwargs["from_date"], filter_kwargs["to_date"]
    )
    rows = await library_repository.fetch_recent_window_rows(
        session, user_id, window_start=window_start, **filter_kwargs
    )
    return summarize_window(rows, RECENT_GAMES_PER_TC_CAP)


@dataclass(frozen=True)
class _FlawComparisonInputs:
    """Everything get_flaw_comparison reads from the DB, before any pure computation."""

    counts: dict[str, int]
    total_n: int
    window: dict[TimeControlBucket, TcWindowSummary]
    rows: list[Any]


async def _fetch_flaw_comparison_inputs(
    session: AsyncSession,
    user_id: int,
    *,
    now_utc: datetime.datetime,
    filter_kwargs: Mapping[str, Any],
) -> _FlawComparisonInputs:
    """The DB half of get_flaw_comparison. Sequential awaits: one AsyncSession, never gather."""
    # Unwindowed analyzed-game counts per TC for the filtered set (passes flaw_severity).
    # They decide which TCs are offered (258 D-15: a TC whose games are all older than the
    # window stays on the switch) and give history_analyzed_n.
    counts = await library_repository.count_analyzed_by_tc(
        session, user_id=user_id, **filter_kwargs
    )
    # The page total over the same filtered set without the analyzed restriction. Computed
    # before the empty check: a fresh import with nothing analyzed yet needs "0 of N analyzed"
    # rather than reading as if the filters matched no games.
    totals = await library_repository.count_analyzed_by_tc(
        session, user_id=user_id, analyzed_only=False, **filter_kwargs
    )
    total_n = sum(totals.values())
    if not counts:
        return _FlawComparisonInputs(counts={}, total_n=total_n, window={}, rows=[])

    window = await _fetch_recent_window(
        session, user_id, now_utc=now_utc, filter_kwargs=filter_kwargs
    )
    analyzed_ids = [gid for summary in window.values() for gid in summary.analyzed_ids]
    rows: list[Any] = []
    if analyzed_ids:
        # 258 D-06: aggregate exactly the analyzed games of the window.
        analyzed_subq = library_repository._analyzed_game_ids_subquery(
            user_id, game_ids=analyzed_ids
        )
        rows = await library_repository.fetch_flaw_comparison(
            session, user_id, analyzed_subq, **filter_kwargs
        )
    return _FlawComparisonInputs(counts=counts, total_n=total_n, window=window, rows=rows)


def _build_flaw_comparison_tcs(inputs: _FlawComparisonInputs) -> list[FlawComparisonTc]:
    """One FlawComparisonTc per offered TC, the numbers taken from the recent window."""
    rows_by_tc = _bucket_rows_by_tc(inputs.rows)
    tcs: list[FlawComparisonTc] = []
    for tc in LIBRARY_TC_ORDER:
        if not inputs.counts.get(tc):
            continue
        summary = inputs.window.get(tc)
        # A TC with analyzed games but none in the window is the quiet TC (258 D-15): it
        # stays offered with zero window counts.
        analyzed_n = summary.analyzed_n if summary else 0
        tc_rows = rows_by_tc.get(tc, [])
        tcs.append(
            FlawComparisonTc(
                tc=tc,
                analyzed_n=analyzed_n,
                total_n=summary.total_n if summary else 0,
                below_gate=analyzed_n < FLAW_COMPARISON_GATE,
                sample_since=summary.sample_since if summary else None,
                cap_reached=summary.cap_reached if summary else False,
                history_analyzed_n=inputs.counts[tc],
                bullets=_compute_bullets(tc_rows, tc),
                tempo_phase_cells=_compute_tempo_phase_cells(tc_rows, tc),
            )
        )
    return tcs


async def get_flaw_comparison(
    session: AsyncSession,
    user_id: int,
    *,
    now_utc: datetime.datetime,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    opponent_type: str,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
    include_pasted: bool = False,
) -> FlawComparisonResponse:
    """Per-TC you-vs-opponent flaw comparison over the recent window of the filtered set.

    Pipeline (258):
    1. count_analyzed_by_tc, unwindowed: decides which TCs are offered (a TC with analyzed
       games stays offered even when none of them is recent, D-15) and gives
       history_analyzed_n. No analyzed games at all -> tcs=[].
    2. fetch_recent_window_rows: the newest RECENT_GAMES_PER_TC_CAP games per TC within
       RECENCY_WINDOW_MONTHS of now_utc (or within the selected period, D-04), ranked over
       every filtered game, analyzed or not (D-05). summarize_window gives the per-TC counts
       the basis line states; analyzed_n, total_n and below_gate are windowed (D-06, D-10).
    3. fetch_flaw_comparison: ONE per-game LEFT JOIN aggregation (42 COUNT FILTER columns plus
       the tc column) over exactly the analyzed window ids; sequential awaits only.
    4. _bucket_rows_by_tc + _compute_bullets: mean + Wald-z CI per metric per TC, zone bounds
       from the per-TC registry, plus the 9 crossed tempo x phase cells. Bullets are ALWAYS
       computed, also for below-gate TCs, so tiles can show rates; below_gate is flagged.
    The three facepalm rows are served by get_facepalm_comparison on their own endpoint
    (257 D-21), so this response never waits on the facepalm score.

    IDOR guard: user_id is from current_active_user, never a request param.

    `include_pasted` opts pasted games into
    this analytics surface's own default population (resolve_library_platforms,
    surface="analytics"), off by default.
    """
    platform = resolve_library_platforms(
        platform, include_pasted=include_pasted, surface="analytics"
    )
    try:
        _filter_kwargs: dict[str, Any] = dict(
            time_control=time_control,
            platform=platform,
            rated=rated,
            opponent_type=opponent_type,
            from_date=from_date,
            to_date=to_date,
            flaw_severity=flaw_severity,
            opponent_gap_min=opponent_gap_min,
            opponent_gap_max=opponent_gap_max,
            color=color,
        )
        inputs = await _fetch_flaw_comparison_inputs(
            session, user_id, now_utc=now_utc, filter_kwargs=_filter_kwargs
        )
        return FlawComparisonResponse(
            tcs=_build_flaw_comparison_tcs(inputs),
            analyzed_gate=FLAW_COMPARISON_GATE,
            total_n=inputs.total_n,
            recency_filtered=from_date is not None or to_date is not None,
            window_months=RECENCY_WINDOW_MONTHS,
            games_cap=RECENT_GAMES_PER_TC_CAP,
        )

    except Exception as exc:  # noqa: BLE001 — capture before re-raise for Sentry
        sentry_sdk.set_context("flaw_comparison", {"user_id": user_id})
        sentry_sdk.capture_exception(exc)
        raise


async def get_facepalm_comparison(
    session: AsyncSession,
    user_id: int,
    *,
    now_utc: datetime.datetime,
    time_control: Sequence[TimeControlBucket] | None,
    platform: Sequence[Platform] | None,
    rated: bool | None,
    opponent_type: Literal["human", "bot", "both", "all"],
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: Color | None = None,
    include_pasted: bool = False,
) -> FacepalmComparisonResponse:
    """Per-TC facepalm rows of "You vs. your opponents" (257 D-11 to D-13, own endpoint D-21).

    258: computed on the same recent window as get_flaw_comparison (D-06). The window comes from
    _fetch_recent_window with the same filters, and fetch_facepalm_comparison aggregates exactly
    the analyzed games of that window, so the facepalm rows pair with the flaw rows game for
    game. _compute_facepalm_bullets turns each TC's rows into the three banded rows, withheld
    (low_coverage) when too few of either side's blunders are scored (D-10, evaluated on the
    window rows). A TC is listed when the window has at least one game of it, analyzed or not
    (D-15): the TC switch reads the flaw list, so a TC it offers with recent games must never
    wait on a missing facepalm entry. A TC with no window game is absent. Ordered
    bullet..classical. The analyzed-games gate stays with /flaw-comparison.

    JIT is switched off for the whole request transaction, the window statement included: it
    shares the transaction with the ~34 KB facepalm expression (257 D-21).

    IDOR guard: user_id is from current_active_user, never a request param.
    """
    resolved_platforms = resolve_library_platforms(
        platform, include_pasted=include_pasted, surface="analytics"
    )
    try:
        _filter_kwargs: dict[str, Any] = dict(
            time_control=time_control,
            platform=resolved_platforms,
            rated=rated,
            opponent_type=opponent_type,
            from_date=from_date,
            to_date=to_date,
            flaw_severity=flaw_severity,
            opponent_gap_min=opponent_gap_min,
            opponent_gap_max=opponent_gap_max,
            color=color,
        )
        # 258 (research Pitfall 4): the window statement runs in the same transaction as the
        # facepalm expression and can cross jit_above_cost on large accounts. SET LOCAL is
        # idempotent, so the repository's own call stays.
        await library_repository.disable_jit_for_transaction(session)
        window = await _fetch_recent_window(
            session, user_id, now_utc=now_utc, filter_kwargs=_filter_kwargs
        )
        analyzed_ids = [gid for summary in window.values() for gid in summary.analyzed_ids]
        rows: list[Any] = []
        if analyzed_ids:
            rows = await library_repository.fetch_facepalm_comparison(
                session,
                user_id,
                library_repository._analyzed_game_ids_subquery(user_id, game_ids=analyzed_ids),
                **_filter_kwargs,
            )
        rows_by_tc = _bucket_rows_by_tc(rows)
        tcs = [
            _facepalm_comparison_tc(tc, rows_by_tc.get(tc, []))
            for tc in LIBRARY_TC_ORDER
            if tc in window
        ]
        return FacepalmComparisonResponse(tcs=tcs)

    except Exception as exc:  # noqa: BLE001 — capture before re-raise for Sentry
        sentry_sdk.set_context("facepalm_comparison", {"user_id": user_id})
        sentry_sdk.capture_exception(exc)
        raise


# ---------------------------------------------------------------------------
# Tactic comparison
# ---------------------------------------------------------------------------

# Named constant — no magic number (CLAUDE.md no-magic-numbers rule).
# Mirrors FLAW_COMPARISON_GATE: same minimum analyzed-game floor so the section
# gate is consistent with the flaw comparison section.
TACTIC_COMPARISON_GATE: int = 20

# Tactic gaps read per 100 games. The per-game counts are multiplied once,
# in _compute_tactic_bullets; the mean and CI scale linearly and the p-value is
# scale-invariant, so nothing downstream rescales.
PER_100_GAMES: float = 100.0


def _build_tactic_bullet(
    family: TacticFamily,
    orientation: TacticSide,
    tc: TimeControlBucket,
    you_rates: list[float],
    opp_rates: list[float],
    you_total: int,
    opp_total: int,
) -> TacticBullet:
    """Build one TacticBullet from the per-game accumulators of one family-side in one TC."""
    band = tactic_delta_zone(family, orientation, tc)
    zone_lo = band.zone_lo if band is not None else 0.0
    zone_hi = band.zone_hi if band is not None else 0.0
    if you_total == 0 and opp_total == 0:
        # Zero-event family-side: delta=None (mirrors the FlawBullet zero-event pattern).
        return TacticBullet(
            family=family,
            orientation=orientation,
            you_rate=None,
            opp_rate=None,
            delta=None,
            ci_low=None,
            ci_high=None,
            p_value=None,
            you_events=0,
            opp_events=0,
            zone_lo=zone_lo,
            zone_hi=zone_hi,
            has_zone=band is not None,
            significant=False,
        )
    deltas = [y - o for y, o in zip(you_rates, opp_rates, strict=True)]
    mean, p_value, ci_low, ci_high, significant = _paired_gap_test(deltas)
    return TacticBullet(
        family=family,
        orientation=orientation,
        you_rate=sum(you_rates) / len(you_rates) if you_rates else 0.0,
        opp_rate=sum(opp_rates) / len(opp_rates) if opp_rates else 0.0,
        delta=mean,
        ci_low=ci_low,
        ci_high=ci_high,
        p_value=p_value,
        you_events=you_total,
        opp_events=opp_total,
        zone_lo=zone_lo,
        zone_hi=zone_hi,
        has_zone=band is not None,
        significant=significant,
    )


def _compute_tactic_bullets(
    rows: Sequence[Any],
    orientation: TacticSide,
    tc: TimeControlBucket,
) -> list[TacticBullet]:
    """Aggregate one TC's per-game rows into the 19 TacticBullets of one orientation.

    Each row has: game_id, tc, player_{family}, opp_{family} for every family in
    TACTIC_FAMILIES. Per game, the rate is the count times PER_100_GAMES, so a
    single game with one missed fork reads 100.0. Bullets come back in
    TACTIC_FAMILIES order with no ranking or selection; get_tactic_comparison interleaves
    the two orientations. Zone bounds come from the tactic registry via
    tactic_delta_zone(family, orientation, tc); zero-event family: delta=None.
    """
    bullets: list[TacticBullet] = []
    for family in TACTIC_FAMILIES:
        you_counts = [int(getattr(row, f"player_{family}", 0) or 0) for row in rows]
        opp_counts = [int(getattr(row, f"opp_{family}", 0) or 0) for row in rows]
        bullets.append(
            _build_tactic_bullet(
                family,
                orientation,
                tc,
                [c * PER_100_GAMES for c in you_counts],
                [c * PER_100_GAMES for c in opp_counts],
                sum(you_counts),
                sum(opp_counts),
            )
        )
    return bullets


def _interleave_tactic_bullets(
    missed: Sequence[TacticBullet], allowed: Sequence[TacticBullet]
) -> list[TacticBullet]:
    """Fixed payload order: per family, missed bullet then allowed bullet."""
    return [bullet for pair in zip(missed, allowed, strict=True) for bullet in pair]


async def get_tactic_comparison(
    session: AsyncSession,
    user_id: int,
    *,
    now_utc: datetime.datetime,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    opponent_type: str,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
    tactic_families: Sequence[str] | None = None,
    include_pasted: bool = False,
) -> TacticComparisonResponse:
    """Per-TC tactic motif you-vs-opponent comparison, per 100 games, on the recent window.

    Returns one TacticComparisonTc per time control that has at least one tactic-ready game
    (analyzed and blobs done) in the recent window, ordered bullet..classical; a TC without
    one is absent (258 D-15, the TC switch reads the flaw list). Each carries all 19
    families x missed/allowed in fixed FAMILY_TO_MOTIF_INTS order (missed before allowed),
    also when the TC is below the 20-game gate. No ranking, no top-N.

    Pipeline (258):
    1. _fetch_recent_window: the same window as /flaw-comparison (D-06), ranked on the same
       filters with tactic_filter_orientation="either" so it matches both fetches. Its
       tactic_analyzed_n is the analyzed-and-blobs-done count of the window, the same gate
       as the fetch anchor (the section 5 calibration basis), so no separate count runs.
       No tactic-ready window game at all -> tcs=[].
    2. fetch_tactic_comparison called TWICE (once per orientation) over exactly the
       tactic-ready window ids, sequential awaits only, never gather on the session.
    3. _bucket_rows_by_tc + _compute_tactic_bullets: mean + Wald-z CI per family per
       orientation per TC, zone bounds from the tactic registry. below_gate reads the
       windowed count (D-10).

    IDOR guard: user_id is from current_active_user, never a request param.

    `include_pasted` opts pasted games into
    this analytics surface's own default population (resolve_library_platforms,
    surface="analytics"), off by default.
    """
    platform = resolve_library_platforms(
        platform, include_pasted=include_pasted, surface="analytics"
    )
    try:
        _filter_kwargs: dict[str, Any] = dict(
            time_control=time_control,
            platform=platform,
            rated=rated,
            opponent_type=opponent_type,
            from_date=from_date,
            to_date=to_date,
            flaw_severity=flaw_severity,
            opponent_gap_min=opponent_gap_min,
            opponent_gap_max=opponent_gap_max,
            color=color,
            # Thread the tactic-family filter into BOTH the count and the per-game
            # fetches so analyzed_n matches the set the bullets aggregate over.
            tactic_families=tactic_families,
            # The grid shows BOTH orientations, so narrow the game
            # population on "either" (not the apply_game_filters "allowed" default).
            tactic_filter_orientation="either",
        )

        window = await _fetch_recent_window(
            session, user_id, now_utc=now_utc, filter_kwargs=_filter_kwargs
        )
        tactic_ids = [gid for summary in window.values() for gid in summary.tactic_ids]
        if not tactic_ids:
            return TacticComparisonResponse(tcs=[], analyzed_gate=TACTIC_COMPARISON_GATE)

        # 258 D-06: aggregate exactly the tactic-ready games of the window.
        analyzed_subq = library_repository._analyzed_game_ids_subquery(user_id, game_ids=tactic_ids)
        # Two fetches (one per orientation), each bucketed per TC in Python.
        missed_rows = await library_repository.fetch_tactic_comparison(
            session,
            user_id,
            analyzed_subq,
            tactic_confidence_min=MIN_TACTIC_CHIP_CONFIDENCE,
            orientation="missed",
            **_filter_kwargs,
        )
        allowed_rows = await library_repository.fetch_tactic_comparison(
            session,
            user_id,
            analyzed_subq,
            tactic_confidence_min=MIN_TACTIC_CHIP_CONFIDENCE,
            orientation="allowed",
            **_filter_kwargs,
        )
        missed_by_tc = _bucket_rows_by_tc(missed_rows)
        allowed_by_tc = _bucket_rows_by_tc(allowed_rows)

        tcs = [
            TacticComparisonTc(
                tc=tc,
                analyzed_n=window[tc].tactic_analyzed_n,
                below_gate=window[tc].tactic_analyzed_n < TACTIC_COMPARISON_GATE,
                bullets=_interleave_tactic_bullets(
                    _compute_tactic_bullets(missed_by_tc.get(tc, []), "missed", tc),
                    _compute_tactic_bullets(allowed_by_tc.get(tc, []), "allowed", tc),
                ),
            )
            for tc in LIBRARY_TC_ORDER
            if tc in window and window[tc].tactic_analyzed_n > 0
        ]
        return TacticComparisonResponse(tcs=tcs, analyzed_gate=TACTIC_COMPARISON_GATE)

    except Exception as exc:  # noqa: BLE001 — capture before re-raise for Sentry
        sentry_sdk.set_context("tactic_comparison", {"user_id": user_id})
        sentry_sdk.capture_exception(exc)
        raise
