"""Library (Games-surface) repository.

The Games-surface flaw filter is a direct `game_flaws` table lookup. The shared
predicate builder `build_flaw_filter_clauses` produces the family-aware WHERE
clauses (OR within family, AND across families); `flaw_exists_from_table` wraps
them in a correlated EXISTS for the Games tab. The same predicate builder is
reused by the Flaws SELECT path (`query_flaws`) so cross-tab filter unification
is enforced in code, not convention.

All user input crosses into SQL via bound parameters (user_id, severity, tag
values from `_SEVERITY_INT` / `_TEMPO_INT` dict lookups); no f-string
interpolation of user input.
"""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, NamedTuple, Protocol, cast

import chess
import sentry_sdk
from sqlalchemy import (
    ScalarSelect,
    Select,
    Subquery,
    and_,
    case,
    exists,
    func,
    not_,
    or_,
    select,
    text,
    true,
    tuple_,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased, defer
from sqlalchemy.sql.elements import ColumnElement

from app.models.eval_jobs import EvalJob
from app.models.game import Game
from app.models.game_best_move import GameBestMove
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.repositories.game_flaws_repository import (
    _PHASE_INT,
    _SEVERITY_INT,
    _TEMPO_INT,
)
from app.repositories.query_utils import (
    apply_game_filters,
    game_ids_any_predicate,
    is_opponent_expr,
    mover_is_white_at_ply,
    player_only_gate,
)
from app.services.blunder_check_feedback import StoredBlunder, TypeLine, stored_type_lines
from app.services.blunder_check_rules import FACEPALM_LIBRARY_LAMBDA, FACEPALM_STATS_MIN
from app.services.facepalm_score import (
    FacepalmType,
    facepalm_expr,
    facepalm_type_expr,
    facepalm_type_from_sql,
)
from app.schemas.normalization import Color, TimeControlBucket
from app.schemas.library import (
    TEMPO_PHASE_PHASES,
    TEMPO_PHASE_TEMPOS,
    FlawListItem,
    FlawPhaseMetric,
    FlawTempoMetric,
    TacticLinesResponse,
)
from app.services.best_move_candidates import best_move_tier_sql
from app.services.canonical_slice_sql import RECENT_GAMES_PER_TC_CAP
from app.services.flaw_board import replay_flaw_move
from app.services.flaws_service import (
    FlawSeverity,
    FlawTag,
    MATE_LADDER_LOPSIDED_CP,
)
from app.services.normalization import is_correspondence_time_control, parse_base_and_increment
from app.services.openings_service import derive_user_result
from app.services.ply_numbering import first_ply_from_fen
from app.services.tactic_detector import (
    TacticMotif,
    TacticMotifInt,
    _INT_TO_MOTIF as _TACTIC_INT_TO_MOTIF,
    _parse_pv,
)

# ---------------------------------------------------------------------------
# Tactic orientation closed enum. "either" is OR across both missed_* and
# allowed_* column sets.
# Imported by library_service; query_utils and routers/library.py restate the
# same Literal.
# ---------------------------------------------------------------------------
TacticOrientation = Literal["either", "missed", "allowed"]

# ---------------------------------------------------------------------------
# Flaws-filter severity tags (Phase 260 D-08, D-12). Deliberately NOT FlawSeverity: the
# stored severity stays inaccuracy / mistake / blunder, and a facepalm is a blunder whose
# query-time facepalm score reaches FACEPALM_STATS_MIN. The three values are the tags of the
# Flaws filter row, in D-08 order; mirrored by FlawSeverityFilter in
# frontend/src/types/library.ts. Imported by library_service and the router.
# ---------------------------------------------------------------------------
FlawSeverityFilter = Literal["facepalm", "blunder", "mistake"]
FLAW_SEVERITY_FILTER_VALUES: tuple[FlawSeverityFilter, ...] = ("facepalm", "blunder", "mistake")


def is_full_severity_selection(severity: Sequence[str]) -> bool:
    """True when every Flaws-filter severity tag is selected.

    D-08: selecting nothing and selecting all three tags both mean "no severity narrowing".
    Every consumer of the shared clause builder (the Flaws list, the Games EXISTS and every
    stats endpoint through apply_game_filters) must treat the two identically, so this is
    the one place that defines "full". Mistake plus Blunder is NOT full: Blunder excludes
    Facepalm, so that pair still narrows.
    """
    return set(FLAW_SEVERITY_FILTER_VALUES) <= set(severity)


# An unscored blunder (NULL facepalm score) sorts below any cut, so it is a Blunder, never a
# Facepalm (D-09). Used as the coalesce default of the Blunder-only branch.
_UNSCORED_FACEPALM_SCORE: float = 0.0

# ---------------------------------------------------------------------------
# Tactic chip confidence threshold.
# Imported by library_service (and, through it, the benchmark scripts) so the same
# value gates the comparison repo fn.
# Defined here because query_flaws uses it at the repository layer when building
# FlawListItem rows without going through the service layer.
# ---------------------------------------------------------------------------
MIN_TACTIC_CHIP_CONFIDENCE: int = 70  # 0-100 scale matching tactic_confidence column

# Domain constants for the tactic depth range.
# These mirror DEPTH_MIN / DEPTH_MAX in frontend/src/lib/tacticDepth.ts and are
# used by _tactic_controls_active to detect the "full-range = no depth filter" state.
_TACTIC_DEPTH_FULL_MIN: int = 0
_TACTIC_DEPTH_FULL_MAX: int = 11

# `game_positions.pv` is a space-joined UCI line.
_PV_MOVE_SEPARATOR: str = " "


def _open_ended_max(max_tactic_depth: int | None) -> int | None:
    """The slider's top value means "this deep or deeper": no upper bound.

    Bug fix: the bound used to be applied literally, so the full range [0, 11] with a
    family selected dropped every tactic deeper than 11: every truncated mate now that
    its depth comes from the engine's mate distance (2N - 2, e.g. 16 for a mate in 9).
    """
    return None if max_tactic_depth == _TACTIC_DEPTH_FULL_MAX else max_tactic_depth


# Tactic depth has ONE scale (Phase 277 D-04): missed_tactic_depth and
# allowed_tactic_depth are each the 0-based index within their own line, and the
# depth filter compares both columns as stored. The allowed line starts one ply after
# the missed one (the opponent's reply), and until Phase 277 the filter added +1 to
# allowed depths to count both from the position before the flaw. No surface shows
# that scale any more, so a filter on it disagreed with the depth numbers on screen.

# ---------------------------------------------------------------------------
# Tactic motif family → int mapping.
# Maps each family key to the TacticMotifInt values belonging to that family.
# These keys are the cross-stack contract mirrored string-for-string by the
# frontend TacticFamily union.
#
# Taxonomy:
# - Each real-geometry motif is its own standalone family (no merged pin_skewer
#   or discovery buckets); x_ray, discovered_check (25) and trapped_piece (26)
#   are first-class families.
# - Motif ints not listed under any family (self-interference 14, clearance 15,
#   suppressed, see precision_floors.SUPPRESSED_MOTIFS) are excluded from every
#   family chip/grid/EXISTS surface; their rows stay in the DB and their ints stay
#   decodable.
# - "mate" int set: ints 7-8, 18-24.
# - Move-type motifs: en-passant (27), under-promotion (29), and promotion (28)
#   are first-class families (P=1.000 on the expanded fixture; they fire at
#   TACTIC_CONFIDENCE_HIGH=100 so they pass the chip lever).
#
# game_flaws stores raw motif INTs (SmallInteger); families are a query-time
# grouping only. Re-mapping family→ints re-groups existing rows automatically.
#
# Imported by apply_game_filters() (query_utils.py) via lazy import to avoid
# a query_utils→library_repository circular import.
# ---------------------------------------------------------------------------

FAMILY_TO_MOTIF_INTS: dict[str, list[int]] = {
    "fork": [
        int(TacticMotifInt.FORK),
    ],
    "skewer": [
        int(TacticMotifInt.SKEWER),
    ],
    "pin": [
        int(TacticMotifInt.PIN),
    ],
    "x_ray": [
        int(TacticMotifInt.X_RAY),
    ],
    "double_check": [
        int(TacticMotifInt.DOUBLE_CHECK),
    ],
    "discovered_check": [
        int(TacticMotifInt.DISCOVERED_CHECK),
    ],
    "discovered_attack": [
        int(TacticMotifInt.DISCOVERED_ATTACK),
    ],
    "trapped_piece": [
        int(TacticMotifInt.TRAPPED_PIECE),
    ],
    "hanging": [
        int(TacticMotifInt.HANGING_PIECE),
    ],
    "mate": [
        int(TacticMotifInt.BACK_RANK_MATE),
        int(TacticMotifInt.MATE),
        int(TacticMotifInt.SMOTHERED_MATE),
        int(TacticMotifInt.ANASTASIA_MATE),
        int(TacticMotifInt.HOOK_MATE),
        int(TacticMotifInt.ARABIAN_MATE),
        int(TacticMotifInt.BODEN_MATE),
        int(TacticMotifInt.DOUBLE_BISHOP_MATE),
        int(TacticMotifInt.DOVETAIL_MATE),
    ],
    # Tier-3 "Advanced" families. Their detectors fire at TACTIC_CONFIDENCE_HIGH (100)
    # so they pass the MIN_TACTIC_CHIP_CONFIDENCE lever. Filterable and counted in the
    # comparison grid, mirroring the frontend "advanced" TACTIC_GROUPS section.
    "deflection": [
        int(TacticMotifInt.DEFLECTION),
    ],
    "intermezzo": [
        int(TacticMotifInt.INTERMEZZO),
    ],
    "interference": [
        int(TacticMotifInt.INTERFERENCE),
    ],
    "capturing_defender": [
        int(TacticMotifInt.CAPTURING_DEFENDER),
    ],
    "attraction": [
        int(TacticMotifInt.ATTRACTION),
    ],
    "sacrifice": [
        int(TacticMotifInt.SACRIFICE),
    ],
    # Move-type families: en-passant + under-promotion + promotion. All fire only at
    # Tier 5 (residual, when no real tactic wins) but at P=1.000 on the expanded
    # fixture. Surfaced behind the "Advanced" filter group. The "allowed" orientation
    # of promotion = "you let the opponent queen", an instructive endgame mistake.
    "en_passant": [
        int(TacticMotifInt.EN_PASSANT),
    ],
    "under_promotion": [
        int(TacticMotifInt.UNDER_PROMOTION),
    ],
    "promotion": [
        int(TacticMotifInt.PROMOTION),
    ],
}

# ---------------------------------------------------------------------------
# orientation → (motif_col, confidence_col) resolver.
# Returns the pair of ORM column attributes for the requested orientation.
# Both orientations share FAMILY_TO_MOTIF_INTS and MIN_TACTIC_CHIP_CONFIDENCE.
# The resolved columns are used at both filter sites and the chip-read path so the
# orientation switch is a single conditional, not duplicated filter / read logic.
# orientation is a closed Literal enum — never raw column-name interpolation from
# caller input.
# ---------------------------------------------------------------------------


def _tactic_cols(
    orientation: TacticOrientation,
) -> tuple[Any, Any]:
    """Return (motif_col, confidence_col) ORM attributes for *orientation*.

    allowed → (GameFlaw.allowed_tactic_motif, GameFlaw.allowed_tactic_confidence)
    missed  → (GameFlaw.missed_tactic_motif,  GameFlaw.missed_tactic_confidence)

    Callers pass the result directly to SQLAlchemy filter expressions so the
    column selection is a pure Python branch, never string interpolation.
    Used by fetch_tactic_comparison which iterates over a single orientation.
    """
    if orientation == "missed":
        return GameFlaw.missed_tactic_motif, GameFlaw.missed_tactic_confidence
    return GameFlaw.allowed_tactic_motif, GameFlaw.allowed_tactic_confidence


def _tactic_orientation_pairs(
    orientation: TacticOrientation,
) -> list[tuple[Any, Any, Any]]:
    """Return list of (motif_col, conf_col, depth_col) tuples.

    Shared resolver for depth-aware + either-aware filter sites. Returns:
      "missed"  → [(missed_tactic_motif, missed_tactic_confidence, missed_tactic_depth)]
      "allowed" → [(allowed_tactic_motif, allowed_tactic_confidence, allowed_tactic_depth)]
      "either"  → both tuples (missed first, then allowed)

    Both depth columns are compared as stored: one depth scale for both orientations
    (Phase 277 D-04).

    Column selection is a pure Python branch; caller input is a closed Literal
    enum — never string interpolation.
    """
    missed = (
        GameFlaw.missed_tactic_motif,
        GameFlaw.missed_tactic_confidence,
        GameFlaw.missed_tactic_depth,
    )
    allowed = (
        GameFlaw.allowed_tactic_motif,
        GameFlaw.allowed_tactic_confidence,
        GameFlaw.allowed_tactic_depth,
    )
    if orientation == "missed":
        return [missed]
    if orientation == "allowed":
        return [allowed]
    # "either" — OR across both column sets
    return [missed, allowed]


def _depth_in_range(
    depth_col: Any,
    min_tactic_depth: int | None,
    max_tactic_depth: int | None,
) -> Any:
    """Return a SQLAlchemy boolean clause bounding *depth_col* to an inclusive range.

    Bounds depth to an inclusive range in 0-based ply (0..11). Returns:
        (depth_col >= min_tactic_depth) AND (depth_col <= max_tactic_depth)
    with each bound optional (None on a side = unbounded that side; both None =
    literal-true, no filter). Mates obey the range like every other tactic, so a
    narrow range never leaks deep mates.

    The column is compared as stored for both orientations (Phase 277 D-04).
    """
    max_tactic_depth = _open_ended_max(max_tactic_depth)
    bounds: list[Any] = []
    if min_tactic_depth is not None:
        bounds.append(depth_col >= min_tactic_depth)
    if max_tactic_depth is not None:
        bounds.append(depth_col <= max_tactic_depth)
    if not bounds:
        return true()
    return and_(*bounds)


def _tactic_controls_active(
    tactic_families: Sequence[str],
    tactic_orientation: TacticOrientation,
    min_tactic_depth: int | None,
    max_tactic_depth: int | None,
) -> bool:
    """Return True when at least one tactic control departs from the all-inclusive default.

    "All-inclusive default" means: no families selected (no family filter), orientation
    is "either" (both slots in scope), and the depth range covers the full domain
    [_TACTIC_DEPTH_FULL_MIN, _TACTIC_DEPTH_FULL_MAX] (both bounds None or equal to the
    full-range endpoints). When all three controls are at defaults the caller should add
    NO tactic clause so non-tactic flaws are included.

    This helper is the single gating predicate: orientation and depth activate the
    filter on their own; do not gate them on a family selection.
    """
    families_active = len(tactic_families) > 0
    orientation_active = tactic_orientation != "either"
    min_active = min_tactic_depth is not None and min_tactic_depth != _TACTIC_DEPTH_FULL_MIN
    max_active = max_tactic_depth is not None and max_tactic_depth != _TACTIC_DEPTH_FULL_MAX
    depth_active = min_active or max_active
    return families_active or orientation_active or depth_active


def _severity_clause(
    severity: Sequence[FlawSeverityFilter],
    score: ColumnElement[float] | None = None,
) -> ColumnElement[bool] | None:
    """Severity-tag clause for the Flaws filter (D-08, D-09, D-12): OR across the selected tags.

    `Mistake` selects stored mistakes. `Blunder` selects stored blunders that are not
    facepalms (score below FACEPALM_STATS_MIN, or unscored). `Facepalm` selects stored
    blunders whose score reaches FACEPALM_STATS_MIN. Selecting both Blunder and Facepalm
    selects every blunder, so that branch needs no score. An empty selection and a full
    selection (all three tags, D-08) both return None (no severity filter).

    `score` is the query-time `facepalm_expr(FACEPALM_LIBRARY_LAMBDA)`. query_flaws passes
    the bound chip expression so the chip and this clause read one object; None builds a
    fresh one. It is referenced only when exactly one of Blunder / Facepalm is selected,
    and once (the Blunder branch uses coalesce so the large expression is rendered once).

    Filter values map to stored ints here and nowhere else: never index _SEVERITY_INT with a
    filter value ("facepalm" is not a stored severity).
    """
    # Bug fix (review WR-01): a full selection used to compile to mistake OR blunder, which the
    # Games EXISTS turned into "game has one of the user's own flaws" while an empty selection
    # returned the plain archive. Both mean "no narrowing" (D-08), so both return None here.
    # game_flaws stores only mistake/blunder, so the Flaws list result is unchanged.
    if not severity or is_full_severity_selection(severity):
        return None
    selected = set(severity)
    is_blunder = GameFlaw.severity == _SEVERITY_INT["blunder"]
    branches: list[ColumnElement[bool]] = []
    if "mistake" in selected:
        branches.append(GameFlaw.severity == _SEVERITY_INT["mistake"])
    if {"blunder", "facepalm"} <= selected:
        branches.append(is_blunder)
    elif selected & {"blunder", "facepalm"}:
        expr = score if score is not None else facepalm_expr(FACEPALM_LIBRARY_LAMBDA)
        if "facepalm" in selected:
            branches.append(and_(is_blunder, expr >= FACEPALM_STATS_MIN))
        else:
            branches.append(
                and_(
                    is_blunder,
                    func.coalesce(expr, _UNSCORED_FACEPALM_SCORE) < FACEPALM_STATS_MIN,
                )
            )
    return or_(*branches)


def tactic_slot_visible(
    motif: int | None,
    confidence: int | None,
    depth: int | None,
    *,
    orientation_kind: Literal["missed", "allowed"],
    tactic_families: Sequence[str],
    tactic_orientation: TacticOrientation,
    min_tactic_depth: int | None,
    max_tactic_depth: int | None,
    decided_lost: bool = False,
) -> bool:
    """Return True iff this tactic slot should be DISPLAYED for the active filter.

    A slot is visible when ALL of the following hold:
    0. The pre-move position was NOT already decisively lost for the mover
       (decided_lost=True → slot is suppressed regardless of all other checks).
       Fail-open: when decided_lost=False (default), this check is skipped.
       The decided_lost bool must stay consistent with the SQL gate in
       build_flaw_filter_clauses (which uses decided_lost_sql). If either is
       changed, update the other.
    1. The slot's orientation_kind is in scope under tactic_orientation
       (missed in scope when orientation is "either" or "missed";
        allowed in scope when orientation is "either" or "allowed").
    2. Confidence is not None and >= MIN_TACTIC_CHIP_CONFIDENCE.
    3. Motif family: no families selected OR the slot's motif int is in the
       union of FAMILY_TO_MOTIF_INTS for the selected families.
    4. Depth range: full range (= no depth filter) OR the stored depth is in
       [min_tactic_depth, max_tactic_depth] (inclusive, the same for both slots, like
       _depth_in_range).

    Used at BOTH serialization sites (_build_flaw_item and
    library_service._build_tactic_by_ply_entry) so the
    confidence/family/depth logic is never duplicated. The SQL row
    predicate in build_flaw_filter_clauses must agree with this Python predicate
    on "slot matches" — both rely on the same FAMILY_TO_MOTIF_INTS,
    MIN_TACTIC_CHIP_CONFIDENCE and _depth_in_range semantics. If either is changed, update the other.

    Args:
        motif: The raw integer motif stored in the DB column (None = no tactic).
        confidence: The raw integer confidence stored in the DB column (None = no tactic).
        depth: The raw 0-based depth stored in the DB column (None = no tactic).
        orientation_kind: "missed" or "allowed" — which slot is being tested.
        tactic_families: Active family filter (empty = no family restriction).
        tactic_orientation: Active orientation filter ("either", "missed", "allowed").
        min_tactic_depth / max_tactic_depth: Inclusive depth-range bounds (None = unbounded).
        decided_lost: True when the pre-move position was already decisively lost for the
                      mover (computed via is_decided_lost). Default False = no suppression.
    """
    # 0. Decided-lost suppression: pre-move position was already lost → tag is absent.
    if decided_lost:
        return False

    # 1. Orientation scope: the slot must be in scope for the requested orientation.
    if orientation_kind == "missed" and tactic_orientation == "allowed":
        return False
    if orientation_kind == "allowed" and tactic_orientation == "missed":
        return False

    # 2. Confidence gate (subsumes the existing confidence >= 70 gate).
    if confidence is None or confidence < MIN_TACTIC_CHIP_CONFIDENCE:
        return False

    # 3. Family match (skip when no families selected — all motifs pass).
    if tactic_families:
        if motif is None:
            return False
        allowed_ints = {m for fam in tactic_families for m in FAMILY_TO_MOTIF_INTS.get(fam, [])}
        if motif not in allowed_ints:
            return False

    # 4. Depth range (skip when full range is in effect — all depths pass).
    min_active = min_tactic_depth is not None and min_tactic_depth != _TACTIC_DEPTH_FULL_MIN
    max_active = max_tactic_depth is not None and max_tactic_depth != _TACTIC_DEPTH_FULL_MAX
    if min_active or max_active:
        if depth is None:
            return False
        # The stored depth, for both slots: the same comparison as _depth_in_range.
        upper = _open_ended_max(max_tactic_depth)
        if min_tactic_depth is not None and depth < min_tactic_depth:
            return False
        if upper is not None and depth > upper:
            return False

    return True


# ---------------------------------------------------------------------------
# Inverse encoding maps — reconstruct tags from game_flaws integer columns
# (chips are built from stored rows, not by re-running the kernel)
# ---------------------------------------------------------------------------

# int → FlawTag string (reverse of _SEVERITY_INT / _TEMPO_INT / _PHASE_INT).
# Dict comprehensions produce int→str; the ty: ignore[invalid-assignment] on
# each line suppresses the Literal narrowing mismatch (correct at runtime).
_SEVERITY_INT_TO_TAG: dict[int, FlawSeverity] = {  # ty: ignore[invalid-assignment]
    v: k for k, v in _SEVERITY_INT.items()
}
_TEMPO_INT_TO_TAG: dict[int, FlawTag] = {  # ty: ignore[invalid-assignment]
    v: k for k, v in _TEMPO_INT.items()
}
_PHASE_INT_TO_TAG: dict[int, Literal["opening", "middlegame", "endgame"]] = {  # ty: ignore[invalid-assignment]
    v: k for k, v in _PHASE_INT.items()
}


def is_decided_lost(
    eval_cp_before: int | None,
    eval_mate_before: int | None,
    *,
    mover_is_white: bool,
) -> bool:
    """Return True when the pre-move position was already decisively lost for the mover.

    Fail-open: both args None → False (tag is shown / flaw matches filter).
    eval_mate == 0 is not decisive (strict < 0 / > 0 check).

    Must stay consistent with the SQL gate in decided_lost_sql —
    both functions implement the same decided-lost predicate.

    Args:
        eval_cp_before: White-POV centipawn eval at the pre-move position (None = absent).
        eval_mate_before: White-POV mate distance at the pre-move position (None = absent).
        mover_is_white: True when the moving side is White.
    """
    if mover_is_white:
        # White is the mover — White loses when Black has mate (eval_mate < 0) or
        # the position is already lopsidedly losing (eval_cp <= -THRESHOLD).
        if eval_mate_before is not None and eval_mate_before < 0:
            return True
        if eval_cp_before is not None and eval_cp_before <= -MATE_LADDER_LOPSIDED_CP:
            return True
    else:
        # Black is the mover — Black loses when White has mate (eval_mate > 0) or
        # the position is lopsidedly winning for White (eval_cp >= +THRESHOLD).
        if eval_mate_before is not None and eval_mate_before > 0:
            return True
        if eval_cp_before is not None and eval_cp_before >= MATE_LADDER_LOPSIDED_CP:
            return True
    return False


class TacticSlotColumns(Protocol):
    """The game_flaws columns `visible_tactic_slots` reads (a GameFlaw or a selected Row)."""

    @property
    def ply(self) -> int: ...
    @property
    def allowed_tactic_motif(self) -> int | None: ...
    @property
    def allowed_tactic_confidence(self) -> int | None: ...
    @property
    def allowed_tactic_depth(self) -> int | None: ...
    @property
    def missed_tactic_motif(self) -> int | None: ...
    @property
    def missed_tactic_confidence(self) -> int | None: ...
    @property
    def missed_tactic_depth(self) -> int | None: ...


@dataclass(frozen=True)
class VisibleTacticSlot:
    """One tactic slot that passed the display gate: motif name and stored 0-based depth."""

    motif: TacticMotif
    depth: int | None


@dataclass(frozen=True)
class VisibleTacticSlots:
    """Both tactic slots of one flaw after the display gate, None where nothing is shown."""

    allowed: VisibleTacticSlot | None
    missed: VisibleTacticSlot | None


NO_TACTIC_SLOTS: Final = VisibleTacticSlots(allowed=None, missed=None)


def visible_tactic_slots(
    flaw: TacticSlotColumns,
    *,
    eval_cp_before: int | None,
    eval_mate_before: int | None,
) -> VisibleTacticSlots:
    """Both tactic slots of one flaw under the analysis move strip's gate, no filters (264 D-02).

    The gate is `tactic_slot_visible` with filter-neutral arguments, exactly as the library
    card's per-ply tactic map calls it (library_service._build_tactic_by_ply_entry): confidence
    floor plus decided-lost suppression. `eval_*_before` is the eval of the pre-move position
    (the `game_positions` row at ply - 1); both None fails open. Used by the Train reveal and the
    blunder-check solution for the avatar's "Game move:" line.
    """
    decided_lost = is_decided_lost(
        eval_cp_before, eval_mate_before, mover_is_white=mover_is_white_at_ply(flaw.ply)
    )

    def gated(
        kind: Literal["missed", "allowed"],
        motif: int | None,
        confidence: int | None,
        depth: int | None,
    ) -> VisibleTacticSlot | None:
        visible = tactic_slot_visible(
            motif,
            confidence,
            depth,
            orientation_kind=kind,
            tactic_families=(),
            tactic_orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
            decided_lost=decided_lost,
        )
        name = _TACTIC_INT_TO_MOTIF.get(motif) if visible and motif is not None else None
        return None if name is None else VisibleTacticSlot(motif=name, depth=depth)

    return VisibleTacticSlots(
        allowed=gated(
            "allowed",
            flaw.allowed_tactic_motif,
            flaw.allowed_tactic_confidence,
            flaw.allowed_tactic_depth,
        ),
        missed=gated(
            "missed",
            flaw.missed_tactic_motif,
            flaw.missed_tactic_confidence,
            flaw.missed_tactic_depth,
        ),
    )


def decided_lost_sql(
    eval_cp_col: Any,
    eval_mate_col: Any,
    user_color_col: Any,
) -> ColumnElement[bool]:
    """Return a NULL-safe SQLAlchemy boolean expression for the decided-lost predicate.

    The expression is always true/false (never SQL NULL) because each disjunct is
    wrapped in a NOT NULL guard — a NULL column simply contributes False, so the
    fail-open rule is structural.

    Mirrors is_decided_lost exactly: white mover loses when eval_mate < 0 OR
    eval_cp <= -MATE_LADDER_LOPSIDED_CP; black mover loses when eval_mate > 0 OR
    eval_cp >= +MATE_LADDER_LOPSIDED_CP. eval_mate == 0 is not decisive (strict signs).

    Must stay consistent with is_decided_lost (the Python counterpart). If either
    is changed, update the other.

    Args:
        eval_cp_col: SQLAlchemy column for white-POV eval_cp (game_positions.eval_cp alias).
        eval_mate_col: SQLAlchemy column for white-POV eval_mate (game_positions.eval_mate alias).
        user_color_col: SQLAlchemy column for game.user_color ("white" | "black").
    """
    white = user_color_col == "white"
    return or_(
        # Mate signal: Black has mate (< 0) for white mover; White has mate (> 0) for black mover.
        and_(
            eval_mate_col.isnot(None),
            or_(
                and_(white, eval_mate_col < 0),
                and_(~white, eval_mate_col > 0),
            ),
        ),
        # CP signal: lopsided loss by centipawn threshold.
        and_(
            eval_cp_col.isnot(None),
            or_(
                and_(white, eval_cp_col <= -MATE_LADDER_LOPSIDED_CP),
                and_(~white, eval_cp_col >= MATE_LADDER_LOPSIDED_CP),
            ),
        ),
    )


def _build_tactic_clause(
    tactic_families: Sequence[str],
    orientation: TacticOrientation,
    min_tactic_depth: int | None,
    max_tactic_depth: int | None,
    decided_lost: ColumnElement[bool] | None,
) -> ColumnElement[bool] | None:
    """Build the tactic-family WHERE clause for build_flaw_filter_clauses, or None.

    This is the one family block substantial enough to name on its own; the other
    five (severity/tempo/opportunity/impact/phase) stay inline in
    build_flaw_filter_clauses as 3-8 line blocks.

    Depth and orientation are independently meaningful even without a family
    selection. Don't nest the depth/orientation predicates inside
    `if tactic_families:`: they would silently do nothing unless a family chip was
    also active.

    When ANY tactic control is active (family, orientation, or depth), emit an
    OR-of-in-scope-slots row clause. Each in-scope slot (per the
    orientation parameter) contributes: (family-match, if families selected) AND
    (confidence >= threshold) AND (depth-in-range, if depth not full-range). When
    all controls are at defaults (_tactic_controls_active returns False), this
    returns None so no tactic clause is emitted and non-tactic flaws are included.

    The SQL predicate here and tactic_slot_visible (the Python display predicate
    used at serialization time) must agree: same FAMILY_TO_MOTIF_INTS, same
    MIN_TACTIC_CHIP_CONFIDENCE, same _depth_in_range semantics. See
    tactic_slot_visible's docstring for the authoritative slot-match definition.

    Args:
        tactic_families: Raw family strings from the caller (build_flaw_filter_clauses'
            tactic_families param). Unknown keys are resolved out below.
        orientation: Which tactic column set(s) to filter on ("either"/"missed"/"allowed").
        min_tactic_depth / max_tactic_depth: Inclusive depth-range bounds, or None for
            unbounded on that side.
        decided_lost: Optional SQL boolean expression; when non-None, ANDs
            NOT(decided_lost) onto the assembled tactic clause only.

    Returns:
        A single SQLAlchemy boolean column expression, or None when no tactic
        control is active (caller must not append a None clause).
    """
    # Resolve family strings to motif ints first -- unknown family keys produce
    # empty lists (they do not contribute to the filter and are silently dropped,
    # per test_unknown_tactic_family_adds_no_clause).
    motif_ints = [m for fam in tactic_families for m in FAMILY_TO_MOTIF_INTS.get(fam, [])]
    # Pass resolved (known) families as the families parameter so unknown-only
    # selections don't trigger a tactic clause when orientation and depth are
    # also at defaults. If orientation or depth are active, the clause is still
    # emitted (orientation/depth work independently).
    resolved_families: Sequence[str] = [
        fam for fam in tactic_families if fam in FAMILY_TO_MOTIF_INTS
    ]
    if not _tactic_controls_active(
        resolved_families, orientation, min_tactic_depth, max_tactic_depth
    ):
        return None

    # _tactic_orientation_pairs returns 1 tuple for missed/allowed, 2 for either.
    # Each branch: (family-match, if families) & confidence_gate & depth_ok (if active).
    pair_branches = []
    for motif_col, conf_col, depth_col in _tactic_orientation_pairs(orientation):
        branch: ColumnElement[bool] = conf_col >= MIN_TACTIC_CHIP_CONFIDENCE
        if motif_ints:
            branch = motif_col.in_(motif_ints) & branch
        branch = branch & _depth_in_range(depth_col, min_tactic_depth, max_tactic_depth)
        pair_branches.append(branch)
    tactic_clause: ColumnElement[bool] = or_(*pair_branches)

    # Decided-lost suppression: exclude flaws from positions already decisively
    # lost for the mover. Only the tactic clause is gated -- severity/tempo/
    # opportunity/impact/phase clauses are intentionally NOT gated (flaw still exists).
    if decided_lost is not None:
        tactic_clause = and_(tactic_clause, not_(decided_lost))
    return tactic_clause


def build_flaw_filter_clauses(
    severity: Sequence[FlawSeverityFilter],
    tags: Sequence[FlawTag],
    tactic_families: Sequence[str] = (),
    orientation: TacticOrientation = "either",
    min_tactic_depth: int | None = None,
    max_tactic_depth: int | None = None,
    decided_lost: ColumnElement[bool] | None = None,
    facepalm_score: ColumnElement[float] | None = None,
) -> list[ColumnElement[bool]]:
    """Return WHERE clauses filtering game_flaws rows (family-aware logic).

    OR within family, AND across families: each returned clause covers one family;
    the caller ANDs all clauses together. Phase tags (opening/middlegame/endgame)
    are a filter family too — set-membership on the denormalized
    game_flaws.phase column.

    Encoding maps (_SEVERITY_INT / _TEMPO_INT) are imported from
    game_flaws_repository — single source of truth, no duplication (CLAUDE.md
    §Shared Query Filters).

    Args:
        severity: Subset of FLAW_SEVERITY_FILTER_VALUES ("facepalm" / "blunder" /
                  "mistake"), OR-combined by _severity_clause (D-08): Facepalm = blunders
                  scoring at or above FACEPALM_STATS_MIN, Blunder = blunders below it or
                  unscored, Mistake = mistakes. Empty = no severity filter (match all
                  severities present in game_flaws).
        tags: Selected FlawTag values from FlawFilterControl. Empty = no tag
              filter. Includes the phase family (opening/middlegame/endgame).
        tactic_families: Tactic motif families to filter on. Empty = no tactic
                  filter. Expands via FAMILY_TO_MOTIF_INTS; unknown keys = no-op.
        orientation: Which tactic column set to filter on.
                  "either" (default) → OR across both column sets.
                    When all controls are at defaults, "either" + empty families + full
                    depth range produces _tactic_controls_active=False and NO clause.
                  "missed"  → missed_tactic_motif  + missed_tactic_confidence.
                  "allowed" → allowed_tactic_motif + allowed_tactic_confidence.
                  FAMILY_TO_MOTIF_INTS and MIN_TACTIC_CHIP_CONFIDENCE are shared
                  by all orientations. Orientation is a closed
                  Literal enum — never raw column-name interpolation.
                  The neutral "either" default means callers that pass no tactic
                  params (e.g. flaw_exists_from_table) emit no tactic clause.
        min_tactic_depth / max_tactic_depth: Inclusive depth-range bounds (0-based
                  ply) on the active orientation's depth column. Each side optional;
                  None = unbounded that side. Mates obey the range too.
        decided_lost: Optional SQL boolean expression (from decided_lost_sql) for
                  the pre-move decided-lost predicate. When non-None, ANDs
                  NOT(decided_lost) onto the assembled tactic clause only — severity,
                  tempo, opportunity, impact, and phase clauses are NOT gated. Callers
                  build this expression via decided_lost_sql and pass it here.
                  None (default) = no suppression (backward-compatible).
        facepalm_score: Optional bound `facepalm_expr(FACEPALM_LIBRARY_LAMBDA)` the caller also
                  selects as the chip, so the chip and the severity clause share one object
                  (D-01). None = a fresh expression is built when a lone Blunder / Facepalm
                  tag needs one.

    Returns:
        A list of SQLAlchemy column expressions. Empty list = no flaw filter
        (match all rows). The caller is responsible for ANDing the clauses.
    """
    clauses: list[ColumnElement[bool]] = []

    # Severity tags (D-08, D-12): Facepalm / Blunder / Mistake are independent toggles, OR
    # combined, so ["mistake"] matches mistakes ONLY (not "mistakes or worse"; a prior
    # MIN-threshold leaked blunders into a mistakes-only selection). Blunder excludes facepalms.
    # game_flaws stores only mistake(1)/blunder(2); the facepalm split is the query-time score.
    severity_clause = _severity_clause(severity, facepalm_score)
    if severity_clause is not None:
        clauses.append(severity_clause)

    # Tempo family: OR within {low-clock, hasty, unrushed}
    tempo_tags = [t for t in tags if t in {"low-clock", "hasty", "unrushed"}]
    if tempo_tags:
        clauses.append(GameFlaw.tempo.in_([_TEMPO_INT[t] for t in tempo_tags]))

    # Opportunity family: OR within {miss, lucky}
    opp_tags = [t for t in tags if t in {"miss", "lucky"}]
    if opp_tags:
        opp_clauses: list[ColumnElement[bool]] = []
        if "miss" in opp_tags:
            opp_clauses.append(GameFlaw.is_miss.is_(True))
        if "lucky" in opp_tags:
            opp_clauses.append(GameFlaw.is_lucky.is_(True))
        clauses.append(or_(*opp_clauses))

    # Impact family: OR within {reversed, squandered}
    imp_tags = [t for t in tags if t in {"reversed", "squandered"}]
    if imp_tags:
        imp_clauses: list[ColumnElement[bool]] = []
        if "reversed" in imp_tags:
            imp_clauses.append(GameFlaw.is_reversed.is_(True))
        if "squandered" in imp_tags:
            imp_clauses.append(GameFlaw.is_squandered.is_(True))
        clauses.append(or_(*imp_clauses))

    # Phase family: OR within {opening, middlegame, endgame}. Each flaw carries
    # exactly one phase (denormalized game_flaws.phase 0/1/2), so set-membership
    # on the typed column is the predicate. Phase is a first-class filter family,
    # not display-only.
    phase_tags = [t for t in tags if t in {"opening", "middlegame", "endgame"}]
    if phase_tags:
        clauses.append(GameFlaw.phase.in_([_PHASE_INT[t] for t in phase_tags]))

    # Tactic filter: depth and orientation are independently meaningful even
    # without a family selection. See
    # _build_tactic_clause's docstring for the full family/orientation/depth/
    # decided-lost semantics; this call site only appends its result when active.
    tactic_clause = _build_tactic_clause(
        tactic_families, orientation, min_tactic_depth, max_tactic_depth, decided_lost
    )
    if tactic_clause is not None:
        clauses.append(tactic_clause)

    return clauses


def flaw_exists_from_table(
    user_id: int,
    severity: Sequence[FlawSeverityFilter],
    tags: Sequence[FlawTag],
    tactic_families: Sequence[str] = (),
    orientation: TacticOrientation = "either",
    min_tactic_depth: int | None = None,
    max_tactic_depth: int | None = None,
) -> ColumnElement[bool]:
    """Correlated EXISTS: True iff the game has >=1 flaw row satisfying the filter.

    game_flaws-backed EXISTS. Scopes to the authenticated user and the outer
    Game.id so cross-user leaks are impossible.

    Returns true() when no filter family is active (severity, tags and tactics all
    empty/default) — no filter = match all games, so callers that
    pass no filter see no restriction added.

    All filter families (severity, context tags, tactic motif/orientation/depth)
    are ANDed onto the SAME game_flaws row via build_flaw_filter_clauses. This is the
    single-row AND semantics the Flaws list uses (query_flaws): a game matches only
    when ONE flaw satisfies every selected condition together — e.g. a flaw that is
    BOTH a depth-1-2 fork AND low-clock, not a fork flaw plus a separate low-clock
    flaw.

    Args:
        user_id: The authenticated user's ID — always included in the EXISTS
                 WHERE clause to prevent cross-user information disclosure.
        severity: Subset of FLAW_SEVERITY_FILTER_VALUES (D-08 tags). Empty = no severity filter.
        tags: Selected FlawTag values. Empty = no tag filter.
        tactic_families: Tactic motif families to filter on. Empty = no filter.
        orientation: Which tactic column set to filter on ("either"/"missed"/"allowed").
        min_tactic_depth / max_tactic_depth: Inclusive depth-range bounds on the
                 active orientation's depth column. None = unbounded that side.
    """
    # Decided-lost suppression: LEFT JOIN the pre-move position (ply N-1) inside the
    # EXISTS so the SQL gate has access to eval_cp/eval_mate. LEFT JOIN so ply 0/1
    # flaws (no prior position) keep null eval → fail open (the join is user-scoped
    # + game-correlated, so no cross-user rows can attach).
    # LATERAL rather than a plain outerjoin on `ply == GameFlaw.ply - 1` for the
    # same planner reason as query_flaws — see _flaw_position_lateral. Here the
    # bad shape cost ~7.8s on a Games-tab page load with a tactic filter active
    # (the decided-lost gate is what makes this join live; without it Postgres
    # removes the join entirely, which is why unfiltered loads looked fine).
    PositionBefore = _flaw_position_lateral("pos_before_exists", GameFlaw.ply - 1)  # noqa: N806
    dl = decided_lost_sql(PositionBefore.eval_cp, PositionBefore.eval_mate, Game.user_color)

    clauses = build_flaw_filter_clauses(
        severity,
        tags,
        tactic_families,
        orientation,
        min_tactic_depth,
        max_tactic_depth,
        decided_lost=dl,
    )
    if not clauses:
        # No filter — match all games (caller decides whether to add to statement)
        return true()
    # Player-only gate: game_flaws contains both sides, and the EXISTS filter for the
    # Games tab must only match player flaws so an opponent-only flaw does not
    # falsely flag a game into the Flaw filter.
    # Game.id is the outer correlating column (correlated EXISTS pattern).
    return exists(
        select(GameFlaw.ply)
        .outerjoin(PositionBefore, true())
        .where(
            GameFlaw.game_id == Game.id,
            GameFlaw.user_id == user_id,
            player_only_gate(GameFlaw.ply, Game.user_color),  # player gate
            *clauses,
        )
    )


def best_move_exists_from_table(tiers: Sequence[Literal["gem", "great"]]) -> ColumnElement[bool]:
    """Correlated EXISTS: True iff the game has >=1 of the USER's OWN plies
    (player-parity scoping) whose stored game_best_moves candidate row
    classifies into one of `tiers` ('gem'/'great') via the SAME
    best_move_tier_sql/classify_best_move classifier the board consumes
    — board and filter agree by construction, one retune surface.

    game_best_moves has NO user_id column (candidacy is position-scoped, not
    user-scoped — see GameBestMove's model docstring). IDOR safety therefore
    comes ENTIRELY from the `GameBestMove.game_id == Game.id` correlation to
    an already user-scoped outer query plus player_only_gate
    — never from a user_id filter here, because none exists on this
    table. Callers MUST NOT issue this EXISTS without that outer correlation.

    Mover color for the classifier is always Game.user_color: only rows that
    pass player_only_gate (the mover IS the user) can satisfy the EXISTS, and
    for those rows mover_color_for_ply(ply) always equals Game.user_color by
    construction — there is no separate mover-color column to read.

    Returns true() when `tiers` is empty (mirrors flaw_exists_from_table's
    no-filter sentinel — no filter = match all games).

    Args:
        tiers: Subset of ["gem", "great"] to match (union semantics — a game
               qualifies when ANY selected tier is found on ANY player ply).
               Empty = no filter.
    """
    if not tiers:
        return true()
    # Imported-eval divergence guard: correlate the candidate ply's game_positions
    # row (PK game_id+user_id+ply) so best_move_tier_sql can compare our best_cp
    # against lichess's authoritative post-move %eval and drop a spurious badge —
    # the SQL twin of the board's classify_best_move guard, so filter and board
    # stay consistent.
    GuardPos = aliased(GamePosition, name="best_move_guard_pos")  # noqa: N806
    tier_expr = best_move_tier_sql(
        GameBestMove.maia_prob,
        GameBestMove.best_cp,
        GameBestMove.best_mate,
        GameBestMove.second_cp,
        GameBestMove.second_mate,
        Game.user_color,
        GuardPos.eval_cp,
        GuardPos.eval_mate,
        Game.lichess_evals_at.isnot(None),
    )
    return exists(
        select(GameBestMove.ply)
        # LEFT join: a candidate ply with no game_positions row leaves the post-move
        # eval NULL, so the guard fails open (badge kept) — mirrors the Python
        # `post_es is None -> keep` path, never dropping a badge over missing data.
        .outerjoin(
            GuardPos,
            and_(
                GuardPos.game_id == GameBestMove.game_id,
                GuardPos.ply == GameBestMove.ply,
                GuardPos.user_id == Game.user_id,
            ),
        )
        .where(
            GameBestMove.game_id == Game.id,
            player_only_gate(GameBestMove.ply, Game.user_color),  # player gate
            tier_expr.in_(tiers),
        )
    )


def _reconstruct_tags(flaw: GameFlaw) -> list[FlawTag]:
    """Reconstruct FlawTag list from game_flaws typed columns in deterministic order.

    Order: opportunity (miss, lucky) → impact (reversed, squandered)
    → tempo → phase (opening/middlegame/endgame). The Flaws subtab surfaces the
    phase tag in the per-flaw tag list; the Games-card chips are curated
    separately (`_curate_chips_from_rows`) and omit phase.

    The deterministic order mirrors _CHIP_ORDER in library_service, with the phase
    tag appended last.

    Args:
        flaw: A GameFlaw ORM row with typed boolean + int columns.

    Returns:
        A list of FlawTag strings in canonical order, phase tag last.
    """
    tags: list[FlawTag] = []
    if flaw.is_miss:
        tags.append("miss")
    if flaw.is_lucky:
        tags.append("lucky")
    if flaw.is_reversed:
        tags.append("reversed")
    if flaw.is_squandered:
        tags.append("squandered")
    if flaw.tempo is not None:
        tempo_tag = _TEMPO_INT_TO_TAG.get(flaw.tempo)
        if tempo_tag is not None:
            tags.append(tempo_tag)
    phase_tag = _PHASE_INT_TO_TAG.get(flaw.phase)
    if phase_tag is not None:
        tags.append(phase_tag)
    return tags


def _compute_move_seconds(
    pos_at: GamePosition | None,
    pos_two_before: GamePosition | None,
    time_control_str: str | None,
) -> float | None:
    """Return time spent on the flawed move in seconds (1dp), or None if unavailable.

    Mirrors flaws_service._move_time (source of truth for the formula): same-side
    clock is two plies back — PositionTwoBefore (ply=N-2), not PositionBefore
    (ply=N-1) which is the opponent's clock.

    Formula: prev_same_side_clock - clock_after_move + increment
    (increment is added when the move is completed, so clock_after already
    reflects the pre-increment state; we add increment back to recover spent time).

    Returns None when:
    - either position is absent (LEFT JOIN null — ply < 2 or no clock data),
    - either clock_seconds is null (chess.com — no %clk),
    - increment cannot be parsed from time_control_str,
    - computed value is negative (corrupt/inconsistent clock data).
    """
    if pos_at is None or pos_two_before is None:
        return None
    prev = pos_two_before.clock_seconds
    curr = pos_at.clock_seconds
    if prev is None or curr is None:
        return None
    _, increment = parse_base_and_increment(time_control_str) if time_control_str else (None, None)
    if increment is None:
        return None
    move_time = prev - curr + increment
    if move_time < 0:
        return None
    return round(move_time, 1)


def _build_flaw_item(
    flaw: GameFlaw,
    game: Game,
    pos_at: GamePosition | None,
    pos_before: GamePosition | None,
    pos_two_before: GamePosition | None,
    *,
    reply_move: str | None,
    facepalm_score: float | None,
    facepalm_type: FacepalmType | None,
    type_line: TypeLine | None,
    tactic_families: Sequence[str],
    orientation: TacticOrientation,
    min_tactic_depth: int | None,
    max_tactic_depth: int | None,
) -> FlawListItem:
    """Build one FlawListItem from a query_flaws result row.

    Extracted from the query_flaws comprehension to host the per-row
    decided_lost local (computed once, passed to both tactic_slot_visible
    calls) while keeping each helper call readable (CLAUDE.md §keep functions
    shallow).

    decided_lost is computed from the pre-move position eval
    (pos_before.eval_cp / eval_mate) and the mover color (user_color == "white"
    for player flaws, since all rows are player-gated). When True the tactic tag
    + depth are suppressed (slot returns None) while severity and all other fields
    are unaffected — the flaw still exists and counts.

    `facepalm_score` is the chip value the query computed with the library-lambda expression
    (D-01): never read from the stored column, never recomputed in Python. `facepalm_type` is the
    257 D-02 type of the same row from `facepalm_type_expr`; it is nulled with the score below.
    `type_line` is the row's four-way type line (266 D-15), nulled the same way.
    """
    row_decided_lost = is_decided_lost(
        pos_before.eval_cp if pos_before else None,
        pos_before.eval_mate if pos_before else None,
        mover_is_white=(game.user_color == "white"),
    )

    # Bug fix: daily (chess.com) and correspondence (lichess) games emit %clk
    # annotations but the values are meaningless — witnessed e.g. for game id 687474
    # (user 28) where clocks jump 0.7s → 21.3s → 1008s → 90s across consecutive
    # moves. Suppress clock_seconds and move_seconds at the display layer so the
    # frontend's != null guards hide the nonsensical numbers. Storage is untouched
    # (game_positions.clock_seconds feeds time-management stats, out of scope).
    is_correspondence = is_correspondence_time_control(game.time_control_str)

    # Tactic slot emission via the shared per-slot display predicate (tactic_slot_visible).
    # A slot is non-null IFF it satisfies the full active filter (orientation ∩ confidence ∩
    # family ∩ depth-range) AND the pre-move position was not already decided-lost.
    # The tactic_slot_visible predicate must agree with the SQL row predicate in
    # build_flaw_filter_clauses. See tactic_slot_visible docstring.
    _tactic_kwargs: dict[str, Any] = dict(
        tactic_families=tactic_families,
        tactic_orientation=orientation,
        min_tactic_depth=min_tactic_depth,
        max_tactic_depth=max_tactic_depth,
        decided_lost=row_decided_lost,
    )
    allowed_visible = tactic_slot_visible(
        flaw.allowed_tactic_motif,
        flaw.allowed_tactic_confidence,
        flaw.allowed_tactic_depth,
        orientation_kind="allowed",
        **_tactic_kwargs,
    )
    missed_visible = tactic_slot_visible(
        flaw.missed_tactic_motif,
        flaw.missed_tactic_confidence,
        flaw.missed_tactic_depth,
        orientation_kind="missed",
        **_tactic_kwargs,
    )
    # The card shows the position after the flaw (Phase 277 D-01): replay the move on
    # the stored pre-move board. None (no SAN, unparseable) = the card's fallback.
    replayed = replay_flaw_move(flaw.fen, flaw.ply, pos_at.move_san if pos_at else None)
    return FlawListItem(
        game_id=flaw.game_id,
        ply=flaw.ply,
        fen=flaw.fen,
        fen_after=replayed.fen_after if replayed else None,
        move_uci=replayed.move_uci if replayed else None,
        reply_move=reply_move,
        move_san=pos_at.move_san if pos_at else None,
        severity=_SEVERITY_INT_TO_TAG[flaw.severity],
        tags=_reconstruct_tags(flaw),
        eval_cp_before=pos_before.eval_cp if pos_before else None,
        eval_mate_before=pos_before.eval_mate if pos_before else None,
        eval_cp_after=pos_at.eval_cp if pos_at else None,
        eval_mate_after=pos_at.eval_mate if pos_at else None,
        white_rating=game.white_rating,
        black_rating=game.black_rating,
        user_result=derive_user_result(game.result, game.user_color),
        played_at=game.played_at,
        time_control_bucket=game.time_control_bucket,
        time_control_str=game.time_control_str,
        ply_count=game.ply_count,
        termination=game.termination,
        platform=game.platform,
        platform_url=game.platform_url,
        first_ply=first_ply_from_fen(game.initial_fen),
        white_username=game.white_username,
        black_username=game.black_username,
        user_color=game.user_color,
        clock_seconds=(None if is_correspondence else (pos_at.clock_seconds if pos_at else None)),
        move_seconds=(
            None
            if is_correspondence
            else _compute_move_seconds(pos_at, pos_two_before, game.time_control_str)
        ),
        best_move=pos_at.best_move if pos_at else None,
        allowed_tactic_motif=(
            _TACTIC_INT_TO_MOTIF.get(flaw.allowed_tactic_motif) if allowed_visible else None
        ),
        allowed_tactic_confidence=(flaw.allowed_tactic_confidence if allowed_visible else None),
        allowed_tactic_depth=(flaw.allowed_tactic_depth if allowed_visible else None),
        missed_tactic_motif=(
            _TACTIC_INT_TO_MOTIF.get(flaw.missed_tactic_motif) if missed_visible else None
        ),
        missed_tactic_confidence=(flaw.missed_tactic_confidence if missed_visible else None),
        missed_tactic_depth=(flaw.missed_tactic_depth if missed_visible else None),
        facepalm_score=facepalm_score,
        # 257 D-08: the type is NULL only for an unknown loss, while the score is also NULL for a
        # missing played probability, spread or best-move probability (244 of 11,020 dev rows),
        # so the reader nulls the type with the score: a chip needs both, and a typed row
        # without a score would otherwise leak a type next to no score.
        facepalm_type=facepalm_type if facepalm_score is not None else None,
        type_line=type_line if facepalm_score is not None else None,
    )


async def _fetch_flaw_type_lines(
    session: AsyncSession,
    user_id: int,
    scored: Sequence[tuple[GameFlaw, GamePosition | None]],
) -> dict[tuple[int, int], TypeLine]:
    """(game_id, ply) -> type line for the scored flaws of one Flaws page (266 D-15).

    `scored` pairs each scored flaw row with its position row at the flaw ply. The page query
    defers `games.pgn` and reads only the reply move of ply + 1, so both are read here for the
    page's rows only:
    two id-list statements, then one PGN replay per game (`stored_type_lines`), the same rule as
    the game card's markers and the puzzle reveal.
    """
    wanted = [(flaw, at) for flaw, at in scored if at is not None]
    if not wanted:
        return {}
    game_ids = sorted({flaw.game_id for flaw, _ in wanted})
    pgn_by_game = {
        game_id: pgn
        for game_id, pgn in (
            await session.execute(
                select(Game.id, Game.pgn).where(Game.user_id == user_id, Game.id.in_(game_ids))
            )
        ).all()
    }
    refutation_by_key = {
        (game_id, ply - 1): pv
        for game_id, ply, pv in (
            await session.execute(
                select(GamePosition.game_id, GamePosition.ply, GamePosition.pv).where(
                    GamePosition.user_id == user_id,
                    tuple_(GamePosition.game_id, GamePosition.ply).in_(
                        [(flaw.game_id, flaw.ply + 1) for flaw, _ in wanted]
                    ),
                )
            )
        ).all()
    }
    blunders_by_game: dict[int, dict[int, StoredBlunder]] = {}
    for flaw, at in wanted:
        blunders_by_game.setdefault(flaw.game_id, {})[flaw.ply] = StoredBlunder(
            loss=flaw.material_loss,
            missed=flaw.material_missed,
            refutation_pv=refutation_by_key.get((flaw.game_id, flaw.ply)),
            best_line=at.pv or at.best_move,
        )
    lines: dict[tuple[int, int], TypeLine] = {}
    for game_id, blunders in blunders_by_game.items():
        pgn = pgn_by_game.get(game_id)
        if not pgn:
            continue
        for ply, line in stored_type_lines(pgn, blunders).items():
            lines[(game_id, ply)] = line
    return lines


def _flaw_position_lateral(
    name: str, ply_expr: InstrumentedAttribute[int] | ColumnElement[int]
) -> type[GamePosition]:
    """LEFT-JOIN-able LATERAL alias for the game_positions row at `ply_expr`.

    Perf fix (dev Library/Flaws timeout, 2026-07-29): these used to be plain
    `outerjoin(aliased(GamePosition), ...)` with the ply predicate written as
    `alias.ply == GameFlaw.ply - N`. Because `ply - N` is not a plain column
    equality, the planner could not use it as a merge key and fell back to
    `Merge Left Join` on `game_id` alone with the ply test demoted to a Join
    Filter. That degenerates into a per-game cartesian product (every flaw in a
    game x every position in that game), scanning the user's whole
    `game_positions` slice (~200k rows) once per alias — three times over. On a
    user with ~18k flaws the query never finished.

    A LATERAL with `LIMIT 1` cannot be flattened back into a mergeable join, so
    the planner is forced into a nested loop doing one `game_positions_pkey`
    lookup per output row (20 per page instead of 600k). `LIMIT 1` is
    semantically free: (user_id, game_id, ply) is the primary key.
    """
    sub = (
        select(GamePosition)
        .where(
            GamePosition.game_id == GameFlaw.game_id,
            GamePosition.user_id == GameFlaw.user_id,
            GamePosition.ply == ply_expr,
        )
        .limit(1)
        .lateral(name)
    )
    return aliased(GamePosition, sub, name=name)


def reply_move_expr(after: type[GamePosition]) -> ColumnElement[str | None]:
    """The opponent's reply to a flawed move, read off `after`, the row at ply + 1.

    `best_move` of a row is the engine's best move FROM the position its move was played
    in, so the reply to the move at ply N sits on the row at N + 1 (the recurring
    off-by-one: the row at N holds the move that should have been played instead).
    NULL without that row or without any engine move.

    Falls back to the first move of that row's `pv` (the refutation line, stored only
    after a flawed move). Some rows hold the line but no `best_move`; the allowed tactic
    was found in that line, and without the fallback the card named the tactic in its
    chip but drew no reply arrow and no depth number (Phase 277 review).

    The one definition of the reply for the Flaw card (`query_flaws`) and the Train
    Archive card (`train_repository.get_archive_page`, Phase 279 D-04).
    """
    pv_head = func.nullif(func.split_part(after.pv, _PV_MOVE_SEPARATOR, 1), "")
    # SQLAlchemy types COALESCE as non-null; this one is NULL when both columns are.
    return cast("ColumnElement[str | None]", func.coalesce(after.best_move, pv_head))


def _reply_move_subquery() -> ScalarSelect[str | None]:
    """`reply_move_expr` for the GameFlaw row of `query_flaws`, as a correlated subquery.

    (user_id, game_id, ply) is the primary key, so it is one index lookup per page row.
    """
    reply = (
        select(reply_move_expr(GamePosition))
        .where(
            GamePosition.game_id == GameFlaw.game_id,
            GamePosition.user_id == GameFlaw.user_id,
            GamePosition.ply == GameFlaw.ply + 1,
        )
        .correlate(GameFlaw)
        .scalar_subquery()
    )
    # The subquery is NULL without the row.
    return cast("ScalarSelect[str | None]", reply)


def _report_unreplayable_flaws(items: Sequence[FlawListItem]) -> None:
    """One Sentry event per page whose stored move does not replay on its stored board.

    A flaw without a SAN is the expected fallback. A flaw WITH a SAN that python-chess
    cannot play on `game_flaws.fen` means the two stored values contradict each other:
    the card silently degrades to the board before the move, so say so once (not once
    per row; the page is read on every visit).
    """
    broken = [item for item in items if item.move_san is not None and item.fen_after is None]
    if not broken:
        return
    sentry_sdk.set_tag("source", "api")
    sentry_sdk.set_context(
        "flaw_replay",
        {"rows": len(broken), "game_id": broken[0].game_id, "ply": broken[0].ply},
    )
    sentry_sdk.capture_message("Flaw move does not replay on its stored board", level="warning")


async def query_flaws(
    session: AsyncSession,
    *,
    user_id: int,
    severity: Sequence[FlawSeverityFilter],
    tags: Sequence[FlawTag],
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    color: str | None,
    tactic_families: Sequence[str] | None = None,
    orientation: TacticOrientation = "either",
    min_tactic_depth: int | None = None,
    max_tactic_depth: int | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[FlawListItem], int]:
    """Paginated SELECT f.* FROM game_flaws JOIN games for the Flaws subtab.

    Joins three game_positions LATERAL aliases (ply N, N-1, N-2; see
    _flaw_position_lateral) for move_san, eval before/after and move_seconds:
      - PositionAt  (alias for ply=N): move_san + eval-after fields
      - PositionBefore (alias for ply=N-1): eval-before fields
      - PositionTwoBefore (alias for ply=N-2): same-side clock for move_seconds
    LEFT JOIN ensures no crash when ply=0/1 has no prior position.
    The page rows also read game_positions.best_move at ply=N+1 (the opponent's
    reply, Phase 277 D-05) through a correlated scalar subquery: one column, so no
    fourth whole-row alias.

    Reuses build_flaw_filter_clauses (shared with the Games EXISTS filter) so
    cross-tab filter unification is enforced in code.

    Ordered recent-first: g.played_at DESC NULLS LAST, f.ply ASC.
    User-scoped via GameFlaw.user_id == user_id (IDOR mitigation).
    Never exposes *_hash columns (CLAUDE.md V5).

    Args:
        session: AsyncSession for DB access.
        user_id: The authenticated user's ID — always scopes the query (IDOR).
        severity: Severity tags to include (D-08: facepalm / blunder / mistake). Empty = no
          severity filter.
        tags: FlawTag values to filter on (phase tags filter on game_flaws.phase).
        time_control / platform / rated / include_bot_games / from_date / to_date /
          color: Game-metadata filters (threaded through apply_game_filters).
        offset: Pagination offset (>= 0).
        limit: Page size (1..100, default 20).

    Returns:
        (flaws, matched_count) where matched_count is the total before pagination.
    """
    # Decided-lost SQL expression uses the PositionBefore alias (ply N-1, already
    # LEFT-JOINed below) to access pre-move eval. Built here so it can be passed
    # to both build_flaw_filter_clauses (SQL gate) and the row serialization loop
    # (Python gate via is_decided_lost). Each alias carries its own join predicate
    # inside the LATERAL, so the outerjoin() calls below only need `true()`.
    PositionBefore = _flaw_position_lateral("pos_before", GameFlaw.ply - 1)  # noqa: N806
    PositionTwoBefore = _flaw_position_lateral("pos_two_before", GameFlaw.ply - 2)  # noqa: N806
    dl_sql = decided_lost_sql(PositionBefore.eval_cp, PositionBefore.eval_mate, Game.user_color)

    # One bound expression for the chip (SELECT) and the severity clause (WHERE), so a
    # card can never show a score outside the tag that selected it (D-01, D-08).
    facepalm_chip = facepalm_expr(FACEPALM_LIBRARY_LAMBDA)

    flaw_clauses = build_flaw_filter_clauses(
        severity,
        tags,
        tactic_families or (),
        orientation,
        min_tactic_depth,
        max_tactic_depth,
        decided_lost=dl_sql,
        facepalm_score=facepalm_chip,
    )

    # Three aliases for game_positions:
    # PositionAt:        ply=N   → move_san + eval-after + clock_seconds (mover's remaining clock)
    # PositionBefore:    ply=N-1 → eval-before (position BEFORE the flawed move; also used
    #                              for the decided-lost SQL gate declared above)
    # PositionTwoBefore: ply=N-2 → same-side previous clock for move_seconds computation
    #   (as in flaws_service._move_time: same-side clock is two plies back, not one)
    # User-scoped on all joins (no cross-user position rows can attach).
    # NOTE: PositionBefore and PositionTwoBefore are declared above (before flaw_clauses)
    # so dl_sql can reference the same alias objects. Only PositionAt is declared here.
    PositionAt = _flaw_position_lateral("pos_at", GameFlaw.ply)  # noqa: N806

    # Base: game_flaws JOIN games + three LATERAL LEFT JOINs on game_positions.
    # The join predicates live inside each lateral (see _flaw_position_lateral),
    # so the ON clause is a constant true.
    #
    # defer(): pgn and the two PV-line blobs are never read by
    # _build_flaw_item, but they are the widest columns in the row (~23 MB of
    # blobs + ~2 KB of PGN per game for a heavy user). Left in the select list
    # they get detoasted and carried through the ORDER BY sort for every matched
    # flaw, only to be discarded by the LIMIT — which is what pushed this query's
    # sort onto disk once the tier-4 blob backfill populated *_pv_lines.
    base_stmt = (
        select(GameFlaw, Game, PositionAt, PositionBefore, PositionTwoBefore)
        .options(
            defer(GameFlaw.allowed_pv_lines),
            defer(GameFlaw.missed_pv_lines),
            defer(Game.pgn),
        )
        .join(Game, Game.id == GameFlaw.game_id)
        .outerjoin(PositionAt, true())
        .outerjoin(PositionBefore, true())
        .outerjoin(PositionTwoBefore, true())
        .where(
            GameFlaw.user_id == user_id,
            # Player-only gate: game_flaws contains both sides, and the Flaws-subtab
            # list must only show player flaws so opponent blunders do not appear as
            # flaw cards. Game is already joined above.
            player_only_gate(GameFlaw.ply, Game.user_color),
            *flaw_clauses,
        )
    )

    # Apply game-metadata filters (time_control, platform, etc.) via shared util.
    # apply_game_filters adds conditions to a Select[T]; we feed it a select on Game
    # then apply its conditions to base_stmt via a subquery approach.
    # apply_game_filters filters only Game columns — no conflict with GamePosition aliases.
    game_filter_stmt: Select[tuple[int]] = select(Game.id).where(Game.user_id == user_id)
    game_filter_stmt = apply_game_filters(
        game_filter_stmt,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        color=color,
        user_id=user_id,
        # Pasted games (stored rated=False) stay reachable in the Flaws list under
        # the Rated default; bot games are decided by include_bot_games (Phase 278).
        pasted_games_bypass_rated=True,
        # Games from a chosen position stay in the list, with their own label (Phase 293).
        include_custom_start=True,
    )
    base_stmt = base_stmt.where(GameFlaw.game_id.in_(game_filter_stmt))

    # Count total matching rows (before pagination).
    count_stmt = select(func.count()).select_from(base_stmt.subquery())
    matched_count = (await session.execute(count_stmt)).scalar_one()

    if matched_count == 0:
        return [], 0

    # Paginate, ordered recent-first.
    # The chip column is added only here, not to base_stmt: the count above does not need it.
    paged_stmt = (
        base_stmt.add_columns(
            facepalm_chip.label("facepalm_chip"),
            # Not labelled `t`: Row.t is a deprecated SQLAlchemy Row attribute.
            facepalm_type_expr().label("facepalm_type"),
            _reply_move_subquery().label("reply_move"),
        )
        .order_by(Game.played_at.desc().nulls_last(), GameFlaw.ply.asc())
        .offset(offset)
        .limit(limit)
    )
    rows = (await session.execute(paged_stmt)).all()
    type_lines = await _fetch_flaw_type_lines(
        session,
        user_id,
        [
            (flaw, pos_at)
            for flaw, _game, pos_at, _before, _two, chip, _ftype, _reply in rows
            if chip is not None
        ],
    )

    items: list[FlawListItem] = [
        _build_flaw_item(
            flaw,
            game,
            pos_at,
            pos_before,
            pos_two_before,
            reply_move=reply,
            facepalm_score=chip,
            facepalm_type=facepalm_type_from_sql(ftype),
            type_line=type_lines.get((flaw.game_id, flaw.ply)),
            tactic_families=tactic_families or (),
            orientation=orientation,
            min_tactic_depth=min_tactic_depth,
            max_tactic_depth=max_tactic_depth,
        )
        for flaw, game, pos_at, pos_before, pos_two_before, chip, ftype, reply in rows
    ]
    _report_unreplayable_flaws(items)
    return items, matched_count


async def fetch_page_game_flaws(
    session: AsyncSession,
    user_id: int,
    game_ids: Sequence[int],
) -> dict[int, list[GameFlaw]]:
    """Batch-load all game_flaws rows for a page of games, grouped by game_id.

    Returns a dict mapping game_id -> list[GameFlaw] (may be empty for an
    analyzed-but-flawless game or a game with no game_flaws rows yet).
    User-scoped via GameFlaw.user_id == user_id.

    Single query for the whole page (no N+1 per-game call). The caller groups
    by game_id in Python, reconstructing chips and M+B counts from the rows.
    """
    if not game_ids:
        return {}
    # Player-only gate: game_flaws contains both sides, and fetch_page_game_flaws
    # feeds chip/M+B building on Games-tab cards so it must return only player
    # rows. Game JOIN is added here to bring user_color into scope for
    # player_only_gate.
    stmt = (
        select(GameFlaw)
        .join(Game, Game.id == GameFlaw.game_id)
        .where(
            GameFlaw.user_id == user_id,
            GameFlaw.game_id.in_(game_ids),
            player_only_gate(GameFlaw.ply, Game.user_color),  # player gate
        )
    )
    rows = list((await session.execute(stmt)).scalars().all())
    result: dict[int, list[GameFlaw]] = {gid: [] for gid in game_ids}
    for row in rows:
        result[row.game_id].append(row)
    return result


async def fetch_page_game_flaws_both_colors(
    session: AsyncSession,
    user_id: int,
    game_ids: Sequence[int],
) -> dict[int, list[GameFlaw]]:
    """Batch-load game_flaws rows for BOTH movers, grouped by game_id.

    WARNING: This ungated both-color variant exists SOLELY to populate eval-chart
    tactic tooltips for opponent plies. It MUST NOT feed severity counts, curated
    chips, the Games-tab EXISTS filter, or any stats — those stay on the
    player-gated fetch_page_game_flaws.

    Identical in shape/return type to fetch_page_game_flaws but omits the
    player_only_gate and the Game JOIN (the JOIN existed only to bring user_color
    into scope for that gate). User-scoped via GameFlaw.user_id == user_id (IDOR).
    """
    if not game_ids:
        return {}
    stmt = select(GameFlaw).where(
        GameFlaw.user_id == user_id,
        GameFlaw.game_id.in_(game_ids),
        # No player_only_gate here — intentionally returns both movers' rows.
    )
    rows = list((await session.execute(stmt)).scalars().all())
    result: dict[int, list[GameFlaw]] = {gid: [] for gid in game_ids}
    for row in rows:
        result[row.game_id].append(row)
    return result


class FacepalmChipValue(NamedTuple):
    """257 D-08: the marker value of one scored blunder (score plus its type).

    `loss` / `missed` are the row's stored material inputs, which the type line needs (266 D-14).
    """

    score: float
    facepalm_type: FacepalmType
    loss: float | None = None
    missed: float | None = None


async def fetch_page_facepalm_scores(
    session: AsyncSession,
    user_id: int,
    game_ids: Sequence[int],
) -> dict[int, dict[int, FacepalmChipValue]]:
    """Batch-compute the facepalm score and type of every scored flaw row for a page of games.

    Returns game_id -> {ply: FacepalmChipValue(score, facepalm_type)}; games without a scored
    row are absent. The score is the query-time `facepalm_expr(FACEPALM_LIBRARY_LAMBDA)` (D-01,
    D-04: the eval-chart tooltip and the analysis move-list markers use the library lambda,
    never a Python computation); the type is `facepalm_type_expr()` of the same row, selected in
    the same statement (257 D-08). Rows whose score expression is NULL (unscored) are skipped.
    Returns the scored plies of BOTH sides (260 D-24): the two-sided Facepalm row and the chart
    split need the opponent's score too. This reader feeds display only; the Flaws filter, the
    Games EXISTS and the drill selection stay user-only through their own player gates
    (257 D-06). Callers still gate on severity. User-scoped via GameFlaw.user_id == user_id
    (IDOR).
    """
    if not game_ids:
        return {}
    score = facepalm_expr(FACEPALM_LIBRARY_LAMBDA)
    stmt = select(
        GameFlaw.game_id,
        GameFlaw.ply,
        score.label("score"),
        facepalm_type_expr().label("ftype"),
        GameFlaw.material_loss,
        GameFlaw.material_missed,
    ).where(
        GameFlaw.user_id == user_id,
        GameFlaw.game_id.in_(game_ids),
        score.isnot(None),
    )
    result: dict[int, dict[int, FacepalmChipValue]] = {}
    for game_id, ply, value, ftype, loss, missed in (await session.execute(stmt)).all():
        narrowed = facepalm_type_from_sql(ftype)
        if narrowed is None:
            # Cannot happen while the score is non-NULL: the score needs a known loss and the
            # type is NULL only for an unknown loss. Skip rather than emit a typeless chip.
            continue
        result.setdefault(game_id, {})[ply] = FacepalmChipValue(
            float(value), narrowed, loss, missed
        )
    return result


async def fetch_page_eval_positions(
    session: AsyncSession,
    user_id: int,
    game_ids: Sequence[int],
) -> dict[int, list[GamePosition]]:
    """Batch-load GamePosition rows for the given games, grouped by game_id.

    Plain user-scoped id-list fetch — this function has NO analyzed-ness
    predicate of its own. Callers decide which game_ids to pass:
    get_library_games scopes to its analyzed subset (payload-blowup guard for the
    list endpoint), while get_library_game (single-game path) may pass an
    unanalyzed game_id so an unanalyzed game can still carry its move list.
    Selects full ORM objects so _run_all_moves_pass and _build_tags can consume
    them unchanged. Ordered by game_id, ply ASC for sequential grouping.
    User-scoped via GamePosition.user_id (IDOR mitigation, same pattern as
    fetch_page_game_flaws).
    """
    if not game_ids:
        return {}
    stmt = (
        select(GamePosition)
        .where(
            GamePosition.user_id == user_id,
            GamePosition.game_id.in_(game_ids),
        )
        .order_by(GamePosition.game_id, GamePosition.ply)
    )
    rows = list((await session.execute(stmt)).scalars().all())
    result: dict[int, list[GamePosition]] = {gid: [] for gid in game_ids}
    for row in rows:
        result[row.game_id].append(row)
    return result


async def fetch_page_best_moves(
    session: AsyncSession,
    game_ids: Sequence[int],
) -> dict[int, dict[int, GameBestMove]]:
    """Batch-load GameBestMove candidate rows for the given games, grouped by
    game_id then ply.

    NO user_id scoping — game_best_moves has no user_id column (candidacy is a
    property of the position, not the user; see app/models/game_best_move.py).
    IDOR safety comes entirely from callers passing an already-user-scoped
    game_ids list — the same list the existing fetch_page_eval_positions callers
    pass (get_library_game's IDOR guard, get_library_games's Game.user_id ==
    user_id filter in query_filtered_games). Never call this with an unscoped
    game_ids list.

    One query for the whole page (no N+1 per-game call), mirroring
    fetch_page_eval_positions's batching shape.
    """
    if not game_ids:
        return {}
    stmt = select(GameBestMove).where(GameBestMove.game_id.in_(game_ids))
    rows = list((await session.execute(stmt)).scalars().all())
    result: dict[int, dict[int, GameBestMove]] = {gid: {} for gid in game_ids}
    for row in rows:
        result[row.game_id][row.ply] = row
    return result


async def fetch_page_analyzed_set(
    session: AsyncSession,
    user_id: int,
    game_ids: Sequence[int],
) -> frozenset[int]:
    """Return the subset of game_ids where full_evals_completed_at IS NOT NULL.

    Used in _build_card to determine analysis_state for each page game without
    a per-game position load. The gate is games.full_evals_completed_at (see
    _analyzed_game_ids_subquery).
    """
    if not game_ids:
        return frozenset()
    analyzed_subq = _analyzed_game_ids_subquery(user_id)
    stmt = select(analyzed_subq.c.game_id).where(analyzed_subq.c.game_id.in_(game_ids))
    rows = (await session.execute(stmt)).scalars().all()
    return frozenset(rows)


async def fetch_page_active_eval_status(
    session: AsyncSession,
    user_id: int,
    game_ids: Sequence[int],
) -> dict[int, Literal["pending", "leased"]]:
    """Batch-fetch the active eval-job status (pending|leased) for a page of games.

    Returns a dict mapping game_id -> "pending" | "leased" for games that have an
    active eval_jobs row. Games with no active job (or only completed/failed rows)
    are absent from the result.

    The partial unique index uq_eval_jobs_game_active guarantees at most one active
    (pending or leased) row per game, so the result dict has at most one entry per
    game_id. Mirrors the shape/early-return of fetch_page_analyzed_set.

    Security: game_ids come from the already user-scoped query_filtered_games /
    owner-checked get_library_game — no cross-user game_ids reach this query.
    The IN-filter restricts to the two active statuses so
    no completed/failed job leaks.

    Args:
        session: AsyncSession for DB access.
        user_id: The authenticated user's ID (used for scoping via game_ids).
        game_ids: Page-level game IDs already scoped to the authenticated user.

    Returns:
        dict mapping game_id to its active eval-job status. Empty when no active jobs.
    """
    if not game_ids:
        return {}
    stmt = select(EvalJob.game_id, EvalJob.status).where(
        EvalJob.game_id.in_(game_ids),
        EvalJob.status.in_(("pending", "leased")),
    )
    rows = (await session.execute(stmt)).all()
    # The IN-filter guarantees only "pending" or "leased" values; cast to the Literal.
    result: dict[int, Literal["pending", "leased"]] = {}
    for game_id, status in rows:
        result[game_id] = status  # IN-filter guarantees only "pending" | "leased"
    return result


async def fetch_flaw_trend_rows(
    session: AsyncSession,
    user_id: int,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
    color: str | None,
) -> list[Any]:
    """Per-game oracle blunder/mistake/inaccuracy counts + ply_count for the trend chart.

    Each row also carries its time_control_bucket (tc) so the service can build one
    series per time control. Games with a NULL bucket cannot be placed on the TC
    switch and are excluded.

    Reads the games-table oracle columns (white_/black_blunders/mistakes/inaccuracies,
    picked by user_color) directly — NOT game_flaws. _compute_flaw_trend turns these
    into per-100-move MACRO rates over a trailing FLAW_TREND_WINDOW-game window, bucketed
    by ISO week. One row per filtered game that has oracle move-quality data
    (oracle-present gate) and a usable played_at + ply_count, ordered played_at ASC then
    game id (257 D-03: the tie-break makes the order deterministic, and game_id keys the
    facepalm counts from fetch_facepalm_counts onto these rows).

    The oracle columns are populated from lichess analysis (NULL for chess.com /
    unanalyzed games), so the oracle-present gate is what defines "analyzed" here —
    there is no game_positions eval-coverage join. This is a deliberate divergence from
    the KPI cards (kernel game_flaws for M+B): the trend is an oracle-sourced shape over
    time, so its blunder/mistake lines will not tie out exactly with the KPI cards.
    """
    base_filtered_subq = _filtered_games_base(
        user_id,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
    ).subquery("filtered_t")

    is_white = Game.user_color == "white"
    blunders = case((is_white, Game.white_blunders), else_=Game.black_blunders)
    mistakes = case((is_white, Game.white_mistakes), else_=Game.black_mistakes)
    inaccuracies = case((is_white, Game.white_inaccuracies), else_=Game.black_inaccuracies)

    stmt = (
        select(
            Game.id.label("game_id"),
            Game.played_at,
            Game.user_color,
            Game.ply_count,
            Game.time_control_bucket.label("tc"),
            blunders.label("blunders"),
            mistakes.label("mistakes"),
            inaccuracies.label("inaccuracies"),
        )
        .where(
            Game.user_id == user_id,
            Game.id.in_(select(base_filtered_subq.c.id)),
            Game.played_at.isnot(None),
            Game.ply_count.isnot(None),
            Game.ply_count > 0,
            Game.time_control_bucket.isnot(None),
            # Oracle-present gate: the user's-color move-quality columns are non-null.
            or_(
                (Game.user_color == "white") & Game.white_blunders.isnot(None),
                (Game.user_color == "black") & Game.black_blunders.isnot(None),
            ),
        )
        .order_by(Game.played_at.asc(), Game.id.asc())
    )
    rows = (await session.execute(stmt)).all()
    return list(rows)


class RecentWindowRow(NamedTuple):
    """One game of the Library Stats recent window (258 D-03).

    analyzed: full_evals_completed_at IS NOT NULL, the same gate as _analyzed_game_ids_subquery.
    tactic_ready: analyzed AND blobs_completed_at IS NOT NULL, the tactic comparison basis.
    """

    game_id: int
    tc: TimeControlBucket
    played_at: datetime.datetime
    analyzed: bool
    tactic_ready: bool


class FacepalmGameCounts(NamedTuple):
    """One game's own-blunder counts for the Flaws Timeline facepalm band (257 D-17, D-18)."""

    blunders: int
    scored: int
    facepalm: int


async def disable_jit_for_transaction(session: AsyncSession) -> None:
    """Turn PostgreSQL JIT off for the rest of the current transaction (257 D-21, 259 D-18).

    Kept after the 259 D-18 re-measure (reports/blunder-check/facepalm-jit-259.md). Phase 257's
    ~34 KB facepalm expression cost seconds of compile (prod: 4.0 s of an 11 s comparison on the
    largest account); the scalar expression is far smaller, but JIT still buys nothing. On prod
    user 95 the comparison statement took 287.2 ms warm median with JIT on against 253.1 ms off
    (ratio 1.13, about 69 ms of JIT time) and the counts statement 195.6 ms against 188.4 ms
    (ratio 1.04), so the comparison misses the 1.05 bar and the readers keep turning JIT off.
    SET LOCAL ends with the transaction, so it never leaks into other requests through the pool;
    call it right before the facepalm statements.
    """
    await session.execute(text("SET LOCAL jit = off"))


async def fetch_facepalm_counts(
    session: AsyncSession,
    user_id: int,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
    color: str | None,
) -> dict[int, FacepalmGameCounts]:
    """Per-game blunder, scored and facepalm counts of the user's own blunders (257 D-17, D-18).

    Returns {game_id: FacepalmGameCounts} over the filtered game set. `blunders` counts all of
    the user's game_flaws blunders (the coverage denominator of D-18); `scored` those whose
    `facepalm_expr(FACEPALM_LIBRARY_LAMBDA)` is non-NULL (COUNT skips NULL); `facepalm` those
    scored at or above FACEPALM_STATS_MIN (D-01). Mistakes and opponent blunders are never
    counted (`player_only_gate`). The result feeds the Flaws Timeline facepalm band only: it is
    aggregate counts, not a filter or a drill selection (D-06). User-scoped on both tables
    (IDOR), and the game set comes from `_filtered_games_base`, the one place the filters are
    composed. Reads ix_game_flaws_facepalm_inputs index-only and runs with JIT off (D-21).
    """
    await disable_jit_for_transaction(session)
    base_filtered_subq = _filtered_games_base(
        user_id,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
    ).subquery("filtered_share")

    score = facepalm_expr(FACEPALM_LIBRARY_LAMBDA)
    per_blunder = (
        select(GameFlaw.game_id.label("game_id"), score.label("s"))
        .join(Game, Game.id == GameFlaw.game_id)
        .where(
            GameFlaw.user_id == user_id,
            Game.user_id == user_id,
            GameFlaw.severity == _SEVERITY_INT["blunder"],
            player_only_gate(GameFlaw.ply, Game.user_color),
            GameFlaw.game_id.in_(select(base_filtered_subq.c.id)),
        )
        # Optimization fence: without it PostgreSQL pulls the subquery up and re-evaluates
        # the ~34 KB score expression in each aggregate below that references it.
        .offset(0)
        .subquery("per_blunder")
    )
    stmt = select(
        per_blunder.c.game_id,
        func.count().label("blunders"),
        func.count(per_blunder.c.s).label("scored"),
        func.count(per_blunder.c.s).filter(per_blunder.c.s >= FACEPALM_STATS_MIN).label("facepalm"),
    ).group_by(per_blunder.c.game_id)
    rows = (await session.execute(stmt)).all()
    return {
        int(row.game_id): FacepalmGameCounts(
            blunders=int(row.blunders), scored=int(row.scored), facepalm=int(row.facepalm)
        )
        for row in rows
    }


def _filtered_games_base(
    user_id: int,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
    color: str | None = None,
    tactic_families: Sequence[str] | None = None,
    # Default "either" is neutral: the tactic EXISTS activates on orientation alone
    # (_tactic_controls_active), so any other default would silently filter the
    # coverage/comparison denominators (count_filtered_and_analyzed) when no tactic
    # filter is set.
    tactic_orientation: TacticOrientation = "either",
) -> Select[tuple[int]]:
    """Build the filtered `SELECT Game.id` base shared by the archive + stats paths.

    The single place the Games-surface filter set (incl. the boolean
    flaw-severity EXISTS) is composed, so query_filtered_games,
    count_filtered_and_analyzed and the comparison fetches stay in lockstep on what
    "the filtered set" means. user_id is threaded into both the base WHERE and
    the EXISTS scope.

    tactic_families narrows to games containing a tactic flaw
    in one of the selected families (routed through apply_game_filters).

    tactic_orientation selects which column set the tactic_families
    narrowing matches on (default "either"). The tactic-comparison endpoint
    passes "either" so the population includes games whose only family-X tactic
    was missed-only, matching its dual-orientation grid.
    """
    base_stmt: Select[tuple[int]] = select(Game.id).where(Game.user_id == user_id)
    return apply_game_filters(
        base_stmt,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        color=color,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        flaw_severity=flaw_severity,
        tactic_families=tactic_families,
        orientation=tactic_orientation,
        user_id=user_id,
    )


async def query_filtered_games(
    session: AsyncSession,
    user_id: int,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    flaw_tags: Sequence[str] | None = None,
    tactic_families: Sequence[str] | None = None,
    tactic_orientation: TacticOrientation = "either",
    min_tactic_depth: int | None = None,
    max_tactic_depth: int | None = None,
    offset: int,
    limit: int,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
    has_gem: bool | None = None,
    has_great: bool | None = None,
) -> tuple[list[Game], int]:
    """Return paginated user Game objects, optionally flaw-severity/tag/tactic filtered.

    Mirrors endgame_repository.query_endgame_games' paginated-archive shape, but
    drops the endgame-span subquery — the base select is simply the user's games,
    with the flaw EXISTS applied via apply_game_filters when severities and/or
    tags are supplied. flaw_tags restricts to games with a
    single flaw satisfying ALL selected tag families (OR within family, AND
    across families). tactic_families restricts to games with
    ≥1 flaw whose tactic motif (in the orientation's column, within the depth
    range) is in the selected families — the same tactic EXISTS the Flaws tab
    uses, just threaded to the Games tab. has_gem / has_great restrict
    to games with >=1 of the user's OWN plies classifying as that tier via the
    SAME classifier the board uses — union semantics when both are
    set. When all of flaw_severity / flaw_tags / tactic_families / has_gem /
    has_great are None/empty/False the query is a plain filtered archive (no EXISTS).

    Returns (page_games, matched_count) where matched_count reflects ALL matching
    games before offset/limit. Ordered played_at DESC nulls last. The user_id is
    threaded into both the base WHERE and the EXISTS scope.
    """
    base_stmt = select(Game).where(Game.user_id == user_id)
    base_stmt = apply_game_filters(
        base_stmt,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        color=color,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        flaw_severity=flaw_severity,
        flaw_tags=flaw_tags,
        tactic_families=tactic_families,
        orientation=tactic_orientation,
        min_tactic_depth=min_tactic_depth,
        max_tactic_depth=max_tactic_depth,
        user_id=user_id,
        has_gem=has_gem,
        has_great=has_great,
        # Pasted games (stored rated=False) stay reachable in the Games list under
        # the Rated default; bot games are decided by include_bot_games (Phase 278).
        pasted_games_bypass_rated=True,
        # Games from a chosen position stay in the list, with their own label (Phase 293).
        include_custom_start=True,
    )

    # Count total matching games (before pagination).
    count_stmt = select(func.count()).select_from(base_stmt.subquery())
    matched_count = (await session.execute(count_stmt)).scalar_one()

    if matched_count == 0:
        return [], 0

    games_stmt = base_stmt.order_by(Game.played_at.desc().nulls_last()).offset(offset).limit(limit)
    games = list((await session.execute(games_stmt)).scalars().all())
    return games, matched_count


def _analyzed_game_ids_subquery(user_id: int, *, game_ids: Sequence[int] | None = None) -> Subquery:
    """Indexed games-table lookup: game_ids where full_evals_completed_at IS NOT NULL.

    Uses games.full_evals_completed_at, not a per-ply coverage aggregate over
    game_positions: the aggregate full-scanned the user's entire game_positions
    partition on every call (135s avg on prod under an eval-drain) and over-excluded
    short fully-analyzed games whose terminal ply has no eval (~0.17% divergence).

    The eval-drain already materializes the coverage decision into
    games.full_evals_completed_at, and sets it only when the kernel itself is
    satisfied, so this is a single indexed games lookup (PK index, no aggregate) and
    the definitive source of truth.

    game_ids restricts the subquery to a precomputed id set (258 D-06: the Library Stats
    recent window). None keeps the lifetime behaviour for every other caller.
    """
    stmt = select(Game.id.label("game_id")).where(
        Game.user_id == user_id, Game.full_evals_completed_at.isnot(None)
    )
    if game_ids is not None:
        # 258 D-06: restrict to the recent window through one bound int[] param, never
        # IN (subquery) (game_ids_any_predicate documents the planner hang).
        stmt = stmt.where(game_ids_any_predicate(Game.id, game_ids))
    return stmt.subquery("analyzed")


async def count_filtered_and_analyzed(
    session: AsyncSession,
    user_id: int,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None = None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
    tactic_families: Sequence[str] | None = None,
    # Default "either" is neutral (see _filtered_games_base): the analyzed/coverage
    # counts must not be silently tactic-filtered when no tactic control is set.
    tactic_filter_orientation: TacticOrientation = "either",
) -> tuple[int, int]:
    """Return (total_n, analyzed_n) over the filtered Games-surface set.

    total_n   = count of games matching the filter set.
    analyzed_n = subset that is all-ply eval-complete, i.e. present in
                 _analyzed_game_ids_subquery (full_evals_completed_at IS NOT NULL).

    BUGFIX (badge/denominator mismatch): analyzed_n used to be Game.is_analyzed
    (white_blunders IS NOT NULL). That column is set at IMPORT time for lichess
    games shipping a computer-analysis block, so it counted games our engine has
    never touched. Two things broke:

    1. The Stats-tab coverage badge read "2845 of 2847" while the Games/Flaws
       badges read "2848 of 2848" — those use full_evals_completed_at
       (game_repository.count_fully_analyzed_games), as do the per-game cards'
       Analyze button. Degenerate games (drain-stamped, no move-quality columns)
       were missing from is_analyzed.
    2. Worse, analyzed_n is the rate denominator in get_flaw_stats and the gate in
       get_flaw_comparison / get_tactic_comparison, but every numerator there is
       aggregated over _analyzed_game_ids_subquery. Denominator and numerator sat
       on different populations, understating flaw rates for users with lichess
       %eval games (prod user 269: 5958 vs 1800, a ~3.3x skew).

    Both counts now derive from the same subquery the aggregates join on, so they
    cannot drift again. See .planning/notes/eval-completion-columns.md for why
    is_analyzed is not an "our engine analyzed this" signal.

    flaw_severity defaults to None so the COVERAGE badge (get_flaw_stats) gets a
    true "x of y" denominator: when it is None the base spans the whole filtered
    game set, so total_n counts unanalyzed games too and analyzed_n <= total_n.
    Passing a flaw_severity (the you-vs-opponent comparison gate does) restricts
    BOTH counts to games with a matching flaw via the base EXISTS, so analyzed_n
    there matches the set the comparison bullets aggregate over — which is why the
    badge caller must NOT pass flaw_severity (the EXISTS would collapse the
    denominator onto flawed games only).

    Both are user-scoped.
    """
    base = _filtered_games_base(
        user_id,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
        tactic_families=tactic_families,
        tactic_orientation=tactic_filter_orientation,
    )
    base_subq = base.subquery("filtered")
    total_n = (await session.execute(select(func.count()).select_from(base_subq))).scalar_one()
    if total_n == 0:
        return 0, 0

    analyzed_subq = _analyzed_game_ids_subquery(user_id)
    analyzed_stmt = select(func.count()).select_from(
        select(base_subq.c.id).where(base_subq.c.id.in_(select(analyzed_subq.c.game_id))).subquery()
    )
    analyzed_n = (await session.execute(analyzed_stmt)).scalar_one()
    return total_n, analyzed_n


async def count_analyzed_by_tc(
    session: AsyncSession,
    user_id: int,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None = None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
    tactic_families: Sequence[str] | None = None,
    tactic_filter_orientation: TacticOrientation = "either",
    require_tactic_blobs: bool = False,
    analyzed_only: bool = True,
) -> dict[str, int]:
    """Return {time_control_bucket: analyzed game count} over the filtered set.

    Same population as count_filtered_and_analyzed's analyzed_n (the filtered base
    intersected with _analyzed_game_ids_subquery), split by Game.time_control_bucket.
    The sidebar time-control filter is already applied by apply_game_filters inside
    _filtered_games_base, so "TCs allowed by the filter" falls out for free.
    Games with a NULL time_control_bucket (some pasted PGNs) cannot be placed on the
    TC switch and are excluded. Only buckets with a positive count are
    returned. The tactic keywords exist so the tactic comparison can reuse this
    function unchanged. User-scoped.

    The population carries the same ply_count gate as the fetch_flaw_comparison /
    fetch_tactic_comparison anchors (NOT NULL and > 0), so analyzed_n, below_gate and the
    offered TCs agree with the rows that get aggregated.

    require_tactic_blobs additionally restricts to games whose tactic blobs are done;
    only the tactic path sets it. The flaw comparison leaves it False.

    analyzed_only=False drops the analyzed restriction and counts every filtered game of
    the TC, the coverage denominator of the "1,768 of 1,790 rapid games analyzed" line.
    Every other predicate is shared, so the analyzed count never exceeds it.
    """
    base_subq = _filtered_games_base(
        user_id,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
        tactic_families=tactic_families,
        tactic_orientation=tactic_filter_orientation,
    ).subquery("filtered_tc")
    predicates = [
        Game.user_id == user_id,
        Game.id.in_(select(base_subq.c.id)),
        Game.time_control_bucket.isnot(None),
        # Same ply_count gate as the fetch anchors. Without it a TC whose
        # analyzed games all have NULL/0 ply_count (pasted PGNs) was offered above the
        # gate while the aggregation dropped every one of its games, rendering
        # all-zero bars.
        Game.ply_count.isnot(None),
        Game.ply_count > 0,
    ]
    if analyzed_only:
        analyzed_subq = _analyzed_game_ids_subquery(user_id)
        predicates.append(Game.id.in_(select(analyzed_subq.c.game_id)))
    if require_tactic_blobs:
        # Tactic motifs are suppressed to NULL while a flaw blob is pending, so a
        # blob-pending analyzed game would count as a false zero-tactic game and dilute
        # the gap. Matches the section 5 calibration basis (chapter5.py _base_games_cte).
        predicates.append(Game.blobs_completed_at.isnot(None))
    stmt = (
        select(Game.time_control_bucket, func.count(Game.id))
        .where(*predicates)
        .group_by(Game.time_control_bucket)
    )
    rows = (await session.execute(stmt)).all()
    return {str(bucket): int(n) for bucket, n in rows if n > 0}


async def fetch_recent_window_rows(
    session: AsyncSession,
    user_id: int,
    *,
    window_start: datetime.datetime | None,
    cap: int = RECENT_GAMES_PER_TC_CAP,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None = None,
    opponent_gap_min: int | None = None,
    opponent_gap_max: int | None = None,
    color: str | None = None,
    tactic_families: Sequence[str] | None = None,
    tactic_filter_orientation: TacticOrientation = "either",
) -> list[RecentWindowRow]:
    """The Library Stats recent window: the newest `cap` games per time control (258 D-03).

    ONE ranked statement over the endpoint's filtered base. Every sidebar filter, colour
    included, is applied before the ranking (D-11), so with colour white the window is the
    newest `cap` white games. The analyzed state is an OUTPUT column, never a predicate before
    the ranking (D-05): thin analysis coverage gives a small analyzed count, never an older
    sample. window_start is the lower played_at bound (None when an explicit date range
    replaced the 36 months, D-04). User-scoped, read-only.

    Deliberately not built on the benchmark ranked-window CTE builders: they hard-code rated
    play and the +-100 equal footing, which would impose the rejected D-08 default.
    """
    base_subq = _filtered_games_base(
        user_id,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
        tactic_families=tactic_families,
        tactic_orientation=tactic_filter_orientation,
    ).subquery("filtered_window")
    predicates = [
        Game.user_id == user_id,
        Game.id.in_(select(base_subq.c.id)),
        # Same gates as count_analyzed_by_tc and the fetch anchors: a game without a TC cannot
        # sit on the TC switch, and NULL/0 ply_count games are dropped by the aggregation.
        Game.time_control_bucket.isnot(None),
        Game.ply_count.isnot(None),
        Game.ply_count > 0,
        # PostgreSQL sorts DESC with NULLS FIRST: a NULL-dated game would take a cap slot.
        Game.played_at.isnot(None),
    ]
    if window_start is not None:
        predicates.append(Game.played_at >= window_start)
    ranked = (
        select(
            Game.id.label("game_id"),
            Game.time_control_bucket.label("tc"),
            Game.played_at.label("played_at"),
            Game.full_evals_completed_at.isnot(None).label("analyzed"),
            and_(
                Game.full_evals_completed_at.isnot(None), Game.blobs_completed_at.isnot(None)
            ).label("tactic_ready"),
            func.row_number()
            .over(
                partition_by=Game.time_control_bucket,
                # The id breaks played_at ties deterministically at the cap boundary.
                order_by=(Game.played_at.desc(), Game.id.desc()),
            )
            .label("rn"),
        )
        .where(*predicates)
        .subquery("recent_window")
    )
    stmt = select(
        ranked.c.game_id,
        ranked.c.tc,
        ranked.c.played_at,
        ranked.c.analyzed,
        ranked.c.tactic_ready,
    ).where(ranked.c.rn <= cap)
    rows = (await session.execute(stmt)).all()
    return [
        RecentWindowRow(
            game_id=int(row.game_id),
            tc=row.tc,
            played_at=row.played_at,
            analyzed=bool(row.analyzed),
            tactic_ready=bool(row.tactic_ready),
        )
        for row in rows
    ]


# ---------------------------------------------------------------------------
# tempo x phase crossed COUNT FILTER columns
# ---------------------------------------------------------------------------

TempoPhaseSide = Literal["player", "opp"]

# Metric names (low_clock, endgame_phase) differ from the SQL dict keys (low-clock, endgame).
_TEMPO_METRIC_INT: dict[FlawTempoMetric, int] = {
    "low_clock": _TEMPO_INT["low-clock"],
    "hasty": _TEMPO_INT["hasty"],
    "unrushed": _TEMPO_INT["unrushed"],
}
_PHASE_METRIC_INT: dict[FlawPhaseMetric, int] = {
    "opening": _PHASE_INT["opening"],
    "middlegame": _PHASE_INT["middlegame"],
    "endgame_phase": _PHASE_INT["endgame"],
}


def tempo_phase_count_label(
    side: TempoPhaseSide, tempo: FlawTempoMetric, phase: FlawPhaseMetric
) -> str:
    """Column label of one crossed COUNT FILTER column, e.g. player_hasty_x_middlegame.

    Built only from Literal constants, never request input.
    The repository emits and the service reads labels through this one helper.
    """
    return f"{side}_{tempo}_x_{phase}"


def _tempo_phase_count_columns(user_color_col: Any) -> list[Any]:
    """The 18 crossed (side x tempo x phase) COUNT FILTER columns of fetch_flaw_comparison.

    A NULL tempo needs no handling: `tempo == X` is never true for NULL, so no-clock
    flaws are counted in no cell.
    """
    columns: list[Any] = []
    for phase in TEMPO_PHASE_PHASES:
        for tempo in TEMPO_PHASE_TEMPOS:
            for side, is_opp in (("player", False), ("opp", True)):
                side_pred = is_opponent_expr(GameFlaw.ply, user_color_col)
                columns.append(
                    func.count(GameFlaw.ply)
                    .filter(
                        side_pred if is_opp else ~side_pred,
                        GameFlaw.tempo == _TEMPO_METRIC_INT[tempo],
                        GameFlaw.phase == _PHASE_METRIC_INT[phase],
                    )
                    .label(tempo_phase_count_label(side, tempo, phase))
                )
    return columns


def _flaw_comparison_anchor(
    user_id: int,
    analyzed_game_ids_subq: Subquery,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
    color: str | None,
) -> Subquery:
    """The analyzed+filtered game set with its user move count (game_id, user_color, tc, user_moves).

    The one anchor of fetch_flaw_comparison and fetch_facepalm_comparison (257 D-12), so both
    return the same (game_id, tc, user_moves) set and the facepalm rows pair with the other
    comparison rows game for game. Divide-by-zero guard: games with ply_count NULL or 0 are
    excluded here (`_analyzed_game_ids_subquery` does not filter ply_count), and a NULL
    time_control_bucket cannot be placed on the TC switch.
    """
    base_filtered_subq = _filtered_games_base(
        user_id,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
    ).subquery("filtered_fc")

    # Anchor: analyzed+filtered games with valid ply_count (divide-by-zero guard)
    anchor_subq = (
        select(
            Game.id.label("game_id"),
            Game.user_color,
            Game.time_control_bucket.label("tc"),
            # ply_count = total half-moves and white moves first, so white plays
            # ceil(ply_count/2) moves and black floor(ply_count/2). This used to be
            # flipped (white floor, black ceil), mis-normalising every odd-length game;
            # same rule as library_service._user_moves_from_ply_count.
            case(
                (Game.user_color == "white", func.ceil(Game.ply_count / 2.0)),
                else_=func.floor(Game.ply_count / 2.0),
            ).label("user_moves"),
        )
        .where(
            Game.user_id == user_id,
            Game.id.in_(select(base_filtered_subq.c.id)),
            Game.id.in_(select(analyzed_game_ids_subq.c.game_id)),
            Game.ply_count.isnot(None),
            Game.ply_count > 0,
            # A NULL bucket cannot be placed on the TC switch.
            Game.time_control_bucket.isnot(None),
        )
        .subquery("anchor")
    )

    return anchor_subq


async def fetch_flaw_comparison(
    session: AsyncSession,
    user_id: int,
    analyzed_game_ids_subq: Subquery,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
    color: str | None,
) -> list[Any]:
    """Per-game player/opp counts for the 12 metrics over the analyzed+filtered set.

    LEFT JOIN anchor: analyzed+filtered games list → LEFT JOIN game_flaws so games
    with zero flaws contribute a zero-delta row (all-analyzed-games basis).
    Returns one row per (game_id, tc, user_moves) with 42 COUNT columns (12 player +
    12 opp marginals, plus 18 crossed tempo x phase columns). The tc column lets the
    service bucket rows per time control in Python; games with a NULL
    time_control_bucket are excluded. Python aggregates mean + CI per metric.

    Divide-by-zero guard: games with ply_count IS NULL or ply_count = 0
    are excluded at the anchor level — _analyzed_game_ids_subquery does NOT
    filter ply_count. Use func.count(GameFlaw.ply) NOT func.count() so absent
    LEFT-JOIN rows (NULL ply) are not counted. Use is_opponent_expr from
    query_utils — never inline ply % 2 math.
    """
    anchor_subq = _flaw_comparison_anchor(
        user_id,
        analyzed_game_ids_subq,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
    )

    # LEFT JOIN game_flaws — 42 COUNT(GameFlaw.ply) FILTER columns (12 metrics × 2 sides,
    # plus 18 crossed tempo × phase × side columns).
    # func.count(GameFlaw.ply) (not func.count()) ensures NULL ply from LEFT JOIN miss = 0.
    stmt = (
        select(
            anchor_subq.c.game_id,
            anchor_subq.c.tc,
            anchor_subq.c.user_moves,
            # --- Severity family ---
            # mistake
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.severity == _SEVERITY_INT["mistake"],
            )
            .label("player_mistake"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.severity == _SEVERITY_INT["mistake"],
            )
            .label("opp_mistake"),
            # blunder
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.severity == _SEVERITY_INT["blunder"],
            )
            .label("player_blunder"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.severity == _SEVERITY_INT["blunder"],
            )
            .label("opp_blunder"),
            # --- Tempo family ---
            # low_clock
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.tempo == _TEMPO_INT["low-clock"],
            )
            .label("player_low_clock"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.tempo == _TEMPO_INT["low-clock"],
            )
            .label("opp_low_clock"),
            # hasty
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.tempo == _TEMPO_INT["hasty"],
            )
            .label("player_hasty"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.tempo == _TEMPO_INT["hasty"],
            )
            .label("opp_hasty"),
            # unrushed
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.tempo == _TEMPO_INT["unrushed"],
            )
            .label("player_unrushed"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.tempo == _TEMPO_INT["unrushed"],
            )
            .label("opp_unrushed"),
            # --- Phase family ---
            # opening
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.phase == _PHASE_INT["opening"],
            )
            .label("player_opening"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.phase == _PHASE_INT["opening"],
            )
            .label("opp_opening"),
            # middlegame
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.phase == _PHASE_INT["middlegame"],
            )
            .label("player_middlegame"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.phase == _PHASE_INT["middlegame"],
            )
            .label("opp_middlegame"),
            # endgame_phase
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.phase == _PHASE_INT["endgame"],
            )
            .label("player_endgame_phase"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.phase == _PHASE_INT["endgame"],
            )
            .label("opp_endgame_phase"),
            # --- Opportunity family ---
            # miss
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.is_miss.is_(True),
            )
            .label("player_miss"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.is_miss.is_(True),
            )
            .label("opp_miss"),
            # lucky
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.is_lucky.is_(True),
            )
            .label("player_lucky"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.is_lucky.is_(True),
            )
            .label("opp_lucky"),
            # --- Impact family ---
            # reversed
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.is_reversed.is_(True),
            )
            .label("player_reversed"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.is_reversed.is_(True),
            )
            .label("opp_reversed"),
            # squandered
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.is_squandered.is_(True),
            )
            .label("player_squandered"),
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                GameFlaw.is_squandered.is_(True),
            )
            .label("opp_squandered"),
            # --- Crossed tempo x phase family ---
            *_tempo_phase_count_columns(anchor_subq.c.user_color),
        )
        .outerjoin(
            GameFlaw,
            (GameFlaw.game_id == anchor_subq.c.game_id) & (GameFlaw.user_id == user_id),
        )
        .group_by(
            anchor_subq.c.game_id,
            anchor_subq.c.tc,
            anchor_subq.c.user_moves,
            anchor_subq.c.user_color,
        )
    )
    rows = (await session.execute(stmt)).all()
    return list(rows)


async def fetch_facepalm_comparison(
    session: AsyncSession,
    user_id: int,
    analyzed_game_ids_subq: Subquery,
    *,
    time_control: Sequence[TimeControlBucket] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
    color: Color | None,
) -> list[Any]:
    """Per-game facepalm blunder counts of both sides, total and per type (257 D-11 / D-12).

    One row per (game_id, tc, user_moves) of `_flaw_comparison_anchor`, the same game set as
    fetch_flaw_comparison, with six COUNT FILTER columns: player_/opp_ facepalm (a scored
    blunder at or above FACEPALM_STATS_MIN), and the same split by `facepalm_type_expr`
    (..._missed_win, ..._allowed_loss). Per game and side the total equals missed wins plus
    allowed losses. Opponent scores enter only as these aggregate counts (D-06): nothing here
    feeds a filter or a drill selection. User-scoped through the anchor and the inner scan.
    Four more columns, player_/opp_ blunders and blunders_scored, give the service the scored
    coverage of each side: an unscored blunder (NULL score) is in no facepalm count, so a side
    with few scored blunders would read as a low facepalm rate.

    The score and the type are evaluated once per blunder in the `facepalm_scored` subquery,
    fenced with .offset(0): without it PostgreSQL inlines the ~34 KB score expression into each
    of the six FILTERs. The subquery joins the anchor to its blunders, so a filtered request
    does not score the user's other blunders. A game without a blunder keeps one NULL row and
    gives zero counts (all-analyzed-games basis). The blunder lookup reads
    ix_game_flaws_facepalm_inputs index-only, and the statement runs with JIT off (257 D-21).
    """
    await disable_jit_for_transaction(session)
    anchor_subq = _flaw_comparison_anchor(
        user_id,
        analyzed_game_ids_subq,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
    )
    score = facepalm_expr(FACEPALM_LIBRARY_LAMBDA)
    # Bug fix (258 D-18): this used to be `anchor LEFT JOIN facepalm_scored`, with the scored
    # subquery restricted to the anchor's games through an IN list. On the recent window the
    # planner estimates the anchor at a handful of rows (user_id = X AND id = ANY(:ids) are
    # multiplied as independent selectivities), so it joined the two with a nested loop and a
    # join filter over the materialized subquery: games x blunders comparisons, 1.7 s on dev
    # and over 10 minutes for one prod account with a Recency period set. The anchor now
    # drives a LEFT JOIN to game_flaws INSIDE the fenced subquery. That join is an index
    # lookup per game on ix_game_flaws_facepalm_inputs whatever the row estimate, the anchor is
    # scanned once, and no second join is left to go quadratic. A game without a blunder
    # keeps one row with a NULL ply, which every COUNT below skips (zero counts).
    scored = (
        select(
            anchor_subq.c.game_id.label("game_id"),
            anchor_subq.c.tc.label("tc"),
            anchor_subq.c.user_moves.label("user_moves"),
            anchor_subq.c.user_color.label("user_color"),
            GameFlaw.ply.label("ply"),
            score.label("s"),
            # Never labelled `t`: the anchor already exposes a `tc` column.
            facepalm_type_expr().label("ftype"),
        )
        .select_from(anchor_subq)
        .outerjoin(
            GameFlaw,
            and_(
                GameFlaw.game_id == anchor_subq.c.game_id,
                GameFlaw.user_id == user_id,
                GameFlaw.severity == _SEVERITY_INT["blunder"],
            ),
        )
        # Optimization fence: see the docstring (single evaluation of the score and the type).
        .offset(0)
        .subquery("facepalm_scored")
    )

    def side_count(label: str, *, opponent: bool, facepalm_type: FacepalmType | None) -> Any:
        side_pred = is_opponent_expr(scored.c.ply, scored.c.user_color)
        conditions = [side_pred if opponent else ~side_pred, scored.c.s >= FACEPALM_STATS_MIN]
        if facepalm_type is not None:
            conditions.append(scored.c.ftype == facepalm_type)
        return func.count(scored.c.ply).filter(*conditions).label(label)

    def coverage_count(label: str, *, opponent: bool, scored_only: bool) -> Any:
        side_pred = is_opponent_expr(scored.c.ply, scored.c.user_color)
        # COUNT skips NULL: the score column counts the scored blunders, the ply column all.
        counted = scored.c.s if scored_only else scored.c.ply
        return func.count(counted).filter(side_pred if opponent else ~side_pred).label(label)

    stmt = (
        select(
            scored.c.game_id,
            scored.c.tc,
            scored.c.user_moves,
            side_count("player_facepalm", opponent=False, facepalm_type=None),
            side_count("opp_facepalm", opponent=True, facepalm_type=None),
            side_count("player_facepalm_missed_win", opponent=False, facepalm_type="missed_win"),
            side_count("opp_facepalm_missed_win", opponent=True, facepalm_type="missed_win"),
            side_count(
                "player_facepalm_allowed_loss", opponent=False, facepalm_type="allowed_loss"
            ),
            side_count("opp_facepalm_allowed_loss", opponent=True, facepalm_type="allowed_loss"),
            coverage_count("player_blunders", opponent=False, scored_only=False),
            coverage_count("player_blunders_scored", opponent=False, scored_only=True),
            coverage_count("opp_blunders", opponent=True, scored_only=False),
            coverage_count("opp_blunders_scored", opponent=True, scored_only=True),
        )
        .select_from(scored)
        .group_by(
            scored.c.game_id,
            scored.c.tc,
            scored.c.user_moves,
            scored.c.user_color,
        )
    )
    rows = (await session.execute(stmt)).all()
    return list(rows)


async def fetch_tactic_comparison(
    session: AsyncSession,
    user_id: int,
    analyzed_game_ids_subq: Subquery,
    *,
    time_control: Sequence[str] | None,
    platform: Sequence[str] | None,
    rated: bool | None,
    include_bot_games: bool,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    flaw_severity: Sequence[str] | None,
    opponent_gap_min: int | None,
    opponent_gap_max: int | None,
    color: str | None,
    tactic_families: Sequence[str] | None = None,
    tactic_confidence_min: int = MIN_TACTIC_CHIP_CONFIDENCE,
    orientation: TacticOrientation = "allowed",
    tactic_filter_orientation: TacticOrientation = "allowed",
) -> list[Any]:
    """Per-game player/opp counts for all 19 tactic families over the analyzed+filtered set.

    LEFT JOIN anchor: analyzed+filtered games list → LEFT JOIN game_flaws (orientation
    tactic_motif IS NOT NULL AND tactic_confidence >= tactic_confidence_min) so games with
    zero qualifying tactic flaws contribute a zero-count row.
    Orientation selects the column set (allowed/missed) for both the
    LEFT JOIN gate and the COUNT FILTER predicates.

    Orientation drives ONLY the COUNT column set; tactic_filter_orientation
    drives the tactic_families narrowing of the base game population. The comparison
    grid shows both orientations, so the service passes tactic_filter_orientation=
    "either" for both the missed and allowed fetches — both bullet populations then
    share one basis (games with a family-X tactic in either column) and match the
    gate's analyzed_n denominator.

    Returns one row per game_id with a `tc` column (Game.time_control_bucket; the
    service buckets one fetch per TC) and 38 COUNT columns (19 families ×
    player/opp). Python aggregates mean + CI per family in the service layer.

    Uses is_opponent_expr from query_utils — never inline ply % 2.
    """
    base_filtered_subq = _filtered_games_base(
        user_id,
        time_control=time_control,
        platform=platform,
        rated=rated,
        include_bot_games=include_bot_games,
        from_date=from_date,
        to_date=to_date,
        flaw_severity=flaw_severity,
        opponent_gap_min=opponent_gap_min,
        opponent_gap_max=opponent_gap_max,
        color=color,
        tactic_families=tactic_families,
        tactic_orientation=tactic_filter_orientation,
    ).subquery("filtered_tc")

    # Anchor: analyzed+filtered games with valid ply_count (divide-by-zero guard)
    anchor_subq = (
        select(
            Game.id.label("game_id"),
            Game.time_control_bucket.label("tc"),
            Game.user_color,
        )
        .where(
            Game.user_id == user_id,
            Game.id.in_(select(base_filtered_subq.c.id)),
            Game.id.in_(select(analyzed_game_ids_subq.c.game_id)),
            Game.ply_count.isnot(None),
            Game.ply_count > 0,
            # Games without a bucket cannot be placed on the TC switch.
            Game.time_control_bucket.isnot(None),
            # Blob-pending games have NULL tactic motifs, so they would enter as
            # false zero-tactic rows and dilute the gap toward "typical". Restrict to
            # blobs_completed_at IS NOT NULL, the basis the tactic zones were calibrated
            # on (scripts/benchmarks/chapter5.py _base_games_cte).
            Game.blobs_completed_at.isnot(None),
        )
        .subquery("anchor_tc")
    )

    # Build 38 COUNT columns (19 families × player/opp).
    # orientation_tactic_motif IS NOT NULL AND orientation_tactic_confidence >= threshold
    # gates the LEFT JOIN so only qualifying (confident enough) tactic events are counted.
    # _tactic_cols resolves the column pair from orientation (closed enum).
    # func.count(GameFlaw.ply) (not func.count()) ensures NULL ply from LEFT JOIN miss = 0.
    # is_opponent_expr — never inline ply % 2.
    motif_col, conf_col = _tactic_cols(orientation)
    count_cols = []
    for family, motif_ints in FAMILY_TO_MOTIF_INTS.items():
        count_cols.append(
            func.count(GameFlaw.ply)
            .filter(
                ~is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                motif_col.in_(motif_ints),
            )
            .label(f"player_{family}")
        )
        count_cols.append(
            func.count(GameFlaw.ply)
            .filter(
                is_opponent_expr(GameFlaw.ply, anchor_subq.c.user_color),
                motif_col.in_(motif_ints),
            )
            .label(f"opp_{family}")
        )

    stmt = (
        select(anchor_subq.c.game_id, anchor_subq.c.tc, *count_cols)
        .outerjoin(
            GameFlaw,
            (GameFlaw.game_id == anchor_subq.c.game_id)
            & (GameFlaw.user_id == user_id)
            & motif_col.isnot(None)
            & (conf_col >= tactic_confidence_min),
        )
        .group_by(anchor_subq.c.game_id, anchor_subq.c.tc, anchor_subq.c.user_color)
    )
    rows = (await session.execute(stmt)).all()
    return list(rows)


# ---------------------------------------------------------------------------
# Tactic Line Explorer: PV→SAN helpers + fetch_tactic_lines()
# ---------------------------------------------------------------------------


def pv_to_san_list(board: chess.Board, pv: str | None) -> list[str] | None:
    """Convert a space-joined UCI PV string to a SAN list.

    Walks each UCI move from `board`, returning SAN for each position visited.
    Returns None when pv is falsy (NULL/empty) or unparseable.
    ValueError from _parse_pv (bad UCI) is an expected/graceful case — do NOT
    capture_exception (CLAUDE.md: skip expected exceptions).
    """
    if not pv:
        return None
    try:
        boards, moves = _parse_pv(board, pv)
    except ValueError:
        return None
    return [boards[i].san(moves[i]) for i in range(len(moves))]


async def fetch_tactic_lines(
    session: AsyncSession,
    *,
    game_id: int,
    ply: int,
) -> TacticLinesResponse | None:
    """Fetch and convert the PV walk data for the TacticLineExplorer.

    Returns None when there is no game_flaws row for (game_id, ply) — the caller
    raises 404.

    NOT owner-scoped. game_id is globally unique (games.id PK)
    and determines the owner, so (game_id, ply) resolves the owner's flaw without
    a requester filter — any authenticated user inspecting the game on the
    analysis page may expand its tactic lines (mirrors get_library_game).

    Queries game_flaws for the flaw metadata (FEN, tactic depths, motifs) then
    game_positions at ply and ply+1 for the two PV strings. Sequential awaits —
    NEVER asyncio.gather on one AsyncSession (CLAUDE.md constraint).

    PV anchoring:
    - Missed PV: from board_before (decision board, no flaw move pushed).
    - Allowed PV: from board_after_flaw (flaw move pushed), then prepend the
      flaw move SAN so allowed_moves[0] is the red error move.

    FEN returned as a full FEN (with side-to-move from ply parity) so chess.js
    can initialize the board without client-side ply arithmetic.

    Raw 0-based depths are returned as-is; the +1 display offset is applied
    client-side via toDisplayDepth() in frontend/src/lib/tacticDepth.ts.
    """
    # 1. Fetch the flaw row. game_id uniquely determines the owner, so no
    # user_id filter is needed (any authenticated user may open the analysis view).
    flaw_q = await session.execute(
        select(GameFlaw).where(
            GameFlaw.game_id == game_id,
            GameFlaw.ply == ply,
        )
    )
    flaw = flaw_q.scalar_one_or_none()
    if flaw is None:
        return None  # caller raises 404

    # 2. Fetch game_positions at ply-1, ply and ply+1 — sequential, not asyncio.gather.
    # ply-1 is needed for the missed (decision-position) eval: game_positions.eval_cp is
    # the POST-MOVE eval (eval of the position AFTER that ply's move, see eval_drain.py),
    # so the decision position's own eval is stored on the PREVIOUS row (ply-1).
    pos_q = await session.execute(
        select(GamePosition).where(
            GamePosition.game_id == game_id,
            GamePosition.ply.in_([ply - 1, ply, ply + 1]),
        )
    )
    positions: dict[int, GamePosition] = {p.ply: p for p in pos_q.scalars().all()}

    pos_prev = positions.get(ply - 1)
    pos_n = positions.get(ply)
    pos_n1 = positions.get(ply + 1)

    # 3. Reconstruct the decision board from board_fen() + ply parity.
    # game_flaws.fen stores board_fen() (piece-placement only, no side-to-move).
    # Same logic as flaws_service._detect_tactic_for_flaw.
    board_before = chess.Board(flaw.fen)
    board_before.turn = chess.WHITE if ply % 2 == 0 else chess.BLACK

    # 4. Convert missed PV from decision board (board_before, no flaw move pushed).
    # Full PV (no truncation) — show every move the engine returned.
    missed_pv = pos_n.pv if pos_n is not None else None
    missed_sans = pv_to_san_list(board_before.copy(), missed_pv)

    # 5. Build allowed PV: push flaw move to get board_after_flaw, convert pos[n+1].pv,
    #    then prepend the flaw move SAN so allowed_moves[0] is the red error move.
    allowed_sans: list[str] | None = None
    flaw_move_san: str | None = pos_n.move_san if pos_n is not None else None
    if flaw_move_san is not None and pos_n is not None:
        try:
            flaw_move = board_before.parse_san(flaw_move_san)
            board_after_flaw = board_before.copy()
            board_after_flaw.push(flaw_move)
            allowed_pv = pos_n1.pv if pos_n1 is not None else None
            allowed_raw = pv_to_san_list(board_after_flaw, allowed_pv)
            if allowed_raw is not None:
                allowed_sans = [flaw_move_san] + allowed_raw
        except ValueError, chess.InvalidMoveError:
            # parse_san failed on a stored move_san — graceful fallback, no Sentry capture
            allowed_sans = None

    # 6. Full FEN for the decision position (with side-to-move for chess.js).
    position_fen = board_before.fen()

    # 7. Motif strings from the _INT_TO_MOTIF lookup (None when motif int is None).
    missed_motif_int = flaw.missed_tactic_motif
    allowed_motif_int = flaw.allowed_tactic_motif
    missed_motif: str | None = (
        str(_TACTIC_INT_TO_MOTIF[missed_motif_int]) if missed_motif_int is not None else None
    )
    allowed_motif: str | None = (
        str(_TACTIC_INT_TO_MOTIF[allowed_motif_int]) if allowed_motif_int is not None else None
    )

    # allowed_moves prepends the flaw move at index 0 (the red error move), so the
    # opponent-refutation punchline sits one index DEEPER in allowed_moves than its
    # raw detector depth. Shift +1 so the SAN ladder highlights the refutation move
    # (at flaw_ply+1), not the flaw move itself. missed_moves has no
    # prepend, so missed_tactic_ply_index stays equal to the raw depth.
    allowed_ply_index: int | None = (
        flaw.allowed_tactic_depth + 1 if flaw.allowed_tactic_depth is not None else None
    )

    return TacticLinesResponse(
        missed_moves=missed_sans,
        missed_depth=flaw.missed_tactic_depth,
        missed_tactic_ply_index=flaw.missed_tactic_depth,
        missed_motif=missed_motif,
        # Decision-position eval (board_before, ply 0 of the missed line): the eval of
        # the position the flaw move was played FROM. eval_cp is post-move, so that eval
        # lives on ply-1's row. None when ply == 0 (no prior row / game start).
        missed_eval_cp=pos_prev.eval_cp if pos_prev is not None else None,
        missed_eval_mate=pos_prev.eval_mate if pos_prev is not None else None,
        allowed_moves=allowed_sans,
        allowed_depth=flaw.allowed_tactic_depth,
        allowed_tactic_ply_index=allowed_ply_index,
        allowed_motif=allowed_motif,
        # Post-flaw eval (board after the flaw move, ply 1 of the allowed line): the
        # post-move eval of the flaw move itself, stored on ply n's row.
        allowed_eval_cp=pos_n.eval_cp if pos_n is not None else None,
        allowed_eval_mate=pos_n.eval_mate if pos_n is not None else None,
        position_fen=position_fen,
        flaw_move_san=flaw_move_san,
        best_move_uci=pos_n.best_move if pos_n is not None else None,
        flaw_ply=ply,
        flaw_severity=_SEVERITY_INT_TO_TAG[flaw.severity],
    )
