"""Selection rules for the blunder-check drill (SEED-261108-dk0, Phase 249, 250).

This module is the single home of the selection math that both the app and the Phase 248
calibration report (scripts/blunder_check/) use: the facepalm threshold and its fitted
coefficients (250 D-01, D-04), the eval band and window fit (249 D-03..D-05) and the window
mix draws (250 D-12, D-16). The app must not import from scripts/, so the pure functions live
here and the report re-exports them. The 249 findability rule (Maia probability of the
refutation or best move) was retired by the facepalm score. Everything here is pure (no DB, no
Maia, no I/O).

Expected-score (ES) conventions come from the flaw pipeline's own
``_run_all_moves_pass`` output ``{ply: (mover, severity, es_before, es_after)}``, all in
the mover's point of view:
  - pre-move ES of a judged move q          = all_moves[q][2]
  - ES the user actually reached with move p = all_moves[p][3]   (``es_played``)
  - ES reference for a miss at ply p         = 1 - all_moves[p - 1][2], the user's ES
    before the opponent's previous move (what the user would have had without the gift).
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal

from app.repositories.query_utils import mover_is_white_at_ply
from app.services.eval_utils import eval_cp_to_expected_score

# Private import by design: the threshold and the per-ply entry shape must be the classifier's
# own, never re-derived (precedent: scripts/remote_eval_worker.py imports _run_all_moves_pass).
from app.services.flaws_service import INACCURACY_DROP, _MoveEntry  # noqa: PLC2701
from app.services.train_pool import (
    HERRING_MIN_OPENING_PLY,
    HERRING_MIN_PLY,
    HERRING_OPENING_PHASE,
)
from app.services.train_score import MoveTier

# ---------------------------------------------------------------------------
# Named constants (no magic numbers)
# ---------------------------------------------------------------------------

# 248 D-16 hazard model: probability that a user blunders on any given move inside a window.
HAZARD: float = 0.265
# Candidate herring window lengths (user moves) the hazard model averages over.
WINDOW_LENGTHS: tuple[int, ...] = (3, 4, 5)
# Plies of lead-in the sampler prepends before the window: just the opponent's move, so the
# first question follows one reply (UAT: the 4-ply replay was too long).
LEAD_IN_PLIES: int = 1
# Latest window position at which a blunder is modelled (matches max(WINDOW_LENGTHS)).
MAX_BLUNDER_POSITION: int = 5

# 250 D-01 / D-04 facepalm score (app/services/facepalm_score.py). A user blunder qualifies when its
# score is at least FACEPALM_SCORE_MIN. 254 D-13: 0.50 is the owner's choice of 2026-11-15,
# deliberately below the labels' meaning (label 1 = "should score above 70%", D-23) so the drill
# collects answers over a wider difficulty range. 256 D-13: at the Phase 256 refit checkpoint of
# 2026-11-16 the owner kept 0.50 (reports/blunder-check/facepalm-fit-2026-11-16.md, "Owner
# section"); the orchestrator had recommended 0.70 to cut false alarms, the owner declined.
# 259 D-15: after the first-principles refit (reports/blunder-check/facepalm-fit-2026-11-22.md) the
# owner decided on 2026-11-22 to raise the drill cut to 0.70: among the label passers 98 are fair
# and 11 unfair at 0.70 (118 / 25 at 0.50), and the prod drill pool stays about 33% of user
# blunders (median 414 usable windows per user). 262 checkpoint: after the refit with promotions as
# material and the type gate, the owner kept 0.70 on 2026-11-23.
FACEPALM_SCORE_MIN: float = 0.7
# Phase 261 seed type-line floor: the drill's type line ("loses material" / "misses a chance to win material")
# shows only for a material swing of at least this many points (piece values 1 / 3 / 3 / 5 / 9),
# so a lost pawn gets no line and a lost exchange does. Applied at read time only, never to the stored
# decaying means (game_flaws.material_loss / material_missed).
TYPE_LINE_MIN_SWING: int = 2
# Phase 261 D-06: the "hard to catch" line shows when the snapshotted score is below this, in Phase 259
# score units. Tied to the score, never to the arm. Re-checked on 2026-11-22: the caught rate drops
# clearly only below 0.5. 262 checkpoint: kept at 0.5 after the refit (owner, 2026-11-23).
HARD_TO_CATCH_SCORE_BELOW: float = 0.5
# 257 D-01: the library stats cut, the label meaning of a facepalm blunder (253 D-23: "should
# score above 70%"). Separate from the drill's FACEPALM_SCORE_MIN on purpose. It equals the
# frontend FACEPALM_HIGH_CUTOFF (70 percent, pinned by a test that reads the frontend file), so a
# stats row counts exactly the blunders the Facepalm tag lists (257 research Pitfall 7).
# 262 checkpoint: kept at 0.70 after the refit (owner, 2026-11-23), so the frontend cutoff is unchanged.
FACEPALM_STATS_MIN: float = 0.7
# Added to the played move's Maia probability inside the log, so a probability of 0 stays finite.
PLAYED_PROB_OFFSET: float = 0.01
# 262 fitted facepalm model: refit with promotions as material (D-01) and the key-move gate equal to
# the type rule (D-04), confirmed by the owner at the 262 checkpoint on 2026-11-23. The output of
# scripts/blunder_check/fit_facepalm.py, pasted as printed, never hand-adjusted:
# `fit_facepalm.py --features reports/blunder-check/facepalm-features-2026-11-23.tsv
# --labels reports/blunder-check/facepalm-labels.tsv --out reports/blunder-check/facepalm-fit-2026-11-23.md`
# (default `--gate type`, "## Constants" block);
# `--check-constants` proves they still equal the refit (tests/scripts/test_fit_facepalm.py).
# 259 history: the first-principles refit of 2026-11-22 (loss-only gate) preceded this one.
# z = intercept + played_coef * ln(played_prob + PLAYED_PROB_OFFSET) + loss_coef * loss
#     + missed_coef * lam * missed
#     + (loss > 0 and loss >= missed ? reply_prob_coef * ln(reply_prob + OFFSET)
#        : best_prob_coef * ln(best_prob + OFFSET))
# (262 D-04: the gate is the type rule)
FACEPALM_INTERCEPT: float = -1.7891
FACEPALM_PLAYED_COEF: float = -0.6193
FACEPALM_LOSS_COEF: float = 0.8879
FACEPALM_MISSED_COEF: float = 0.3993
FACEPALM_BEST_PROB_COEF: float = 1.1635
FACEPALM_REPLY_PROB_COEF: float = 0.8057
# Write-time material rule (259 D-05). These constants decide what the write-time hook and the line
# pass STORE in game_flaws.material_loss / material_missed. Changing any of them changes the stored
# numbers, so it needs a prod line pass with a new cutoff before the score reads them.
# Plies of the stored refutation line the loss reads (one depth for all ratings).
LINE_DEPTH: int = 3
# Cap of the material-loss input (pawn units).
LOSS_CAP: int = 5
# Loss value of a mate within LINE_DEPTH plies.
MATE_LOSS: int = 5
# Lower clip of the loss (None = unclipped).
FACEPALM_LOSS_FLOOR: int | None = 0
# Lower clip of the missed term (None = unclipped: a best line behind at depth 3 gives a
# negative gain), the cap, and the value of a best-line mate within LINE_DEPTH (a missed mate
# must not score as nothing missed).
FACEPALM_MISSED_FLOOR: int | None = 0
FACEPALM_MISSED_CAP: int = 5
FACEPALM_MISSED_MATE: int = 5
# Weight ratio between consecutive odd depths of the stored material inputs: the loss and the missed
# gain are the decaying mean over the odd depths 1, 3, 5, 7, 9 (259 D-03). Fixed by the owner in
# SEED-261115-agg, not fitted.
MATERIAL_DECAY_RATIO: float = 0.5
# 254 D-03 / D-04 loss-aversion knob: lambda multiplies the missed term only (0 = the loss-only
# score). Two constants so the consumers can diverge: the blunder-check drill selection (D-03,
# symmetric while GM Noel Studer's answer is pending) and the library (D-04: chip, filter,
# analysis move list, eval chart tooltip).
FACEPALM_DRILL_LAMBDA: float = 1.0
FACEPALM_LIBRARY_LAMBDA: float = 1.0
# Valid range of any lambda, enforced by both score twins.
FACEPALM_LAMBDA_MIN: float = 0.0
FACEPALM_LAMBDA_MAX: float = 1.0
# 249 D-05 eval band: every judged and herring move must have its pre-move ES inside [low, high].
ES_BAND_LOW: float = 0.10
ES_BAND_HIGH: float = 0.90
# Undecided-position rule (Phase 249 UAT): a blunder is served only if the game was not decided
# yet, a Stockfish eval between BLUNDER_MIN_PRE_EVAL_CP and BLUNDER_MAX_PRE_EVAL_CP from the
# user's side. Tested on the classifier's own ES (the ES map is monotone in cp, so this is exactly
# the cp band); a mate maps to +/- MATE_CP_EQUIVALENT and always falls outside. An allowed blunder
# is tested on the position before it. A miss is tested on the position before the opponent's gift
# (owner: keep big missed gifts), since the position right before the miss is decided by the gift
# itself. Applies to the blunder only: the moves before it and the herrings keep the wider D-05
# band.
# The band of an allowed blunder is asymmetric (owner decision 2026-11-24, after user feedback): a
# blunder is a 0.15 ES drop, so from -3 it lands near -6 and the better move was losing too, which
# is not worth finding. Of the 405 allowed blunders served in prod until then, 36 (9%) started
# below -2 and ended at -5.95 on average. Throwing away a won position stays in.
# The upper side went from +3 to +4.5 on 2026-12-20 (owner decision, with Threat Check's question
# band): a blunder is a 0.15 ES drop, so from +4.5 it lands near +2 or lower, and the win is given
# away, which is worth finding. Above +4.5 a blunder mostly leaves a won game won.
# A miss keeps the symmetric +/- 3 band on its pre-gift position: after the gift the better move is
# not losing (the 174 misses served until then stood at -1.3 or better right before the miss), so
# the "better move loses too" argument does not apply to it. Its upper side stays at +3 too: a
# missed gift in a game that was already won leaves it won, so the raise above gives it nothing.
BLUNDER_MAX_PRE_EVAL_CP: int = 450
BLUNDER_MIN_PRE_EVAL_CP: int = -200
MISS_MAX_PRE_GIFT_EVAL_CP: int = 300
# User point of view, like every ES in this module ("white" here only means "no sign flip").
BLUNDER_ES_LOW: float = eval_cp_to_expected_score(BLUNDER_MIN_PRE_EVAL_CP, "white")
BLUNDER_ES_HIGH: float = eval_cp_to_expected_score(BLUNDER_MAX_PRE_EVAL_CP, "white")
MISS_PRE_GIFT_ES_LOW: float = eval_cp_to_expected_score(-MISS_MAX_PRE_GIFT_EVAL_CP, "white")
MISS_PRE_GIFT_ES_HIGH: float = eval_cp_to_expected_score(MISS_MAX_PRE_GIFT_EVAL_CP, "white")
# Early-ply floor for a served blunder (Phase 249 UAT): the same floors personalized puzzles use
# for their sampled positions, so an opening-theory slip is never the blunder to find. An
# opening-phase position needs the stricter floor (move 10+).
BLUNDER_MIN_PLY: int = HERRING_MIN_PLY
BLUNDER_MIN_OPENING_PLY: int = HERRING_MIN_OPENING_PLY
# 250 D-12 window source mix: every slot independently draws a red herring, an own blunder or a
# foreign blunder at these shares (one third each), never a fixed 1-1-1 per three windows.
HERRING_SHARE: float = 1 / 3
OWN_BLUNDER_SHARE: float = 1 / 3
FOREIGN_BLUNDER_SHARE: float = 1 - HERRING_SHARE - OWN_BLUNDER_SHARE
# Phase 261 (seed decision 2): the share of blunder slots drawn by the exploration arm, i.e. without
# the facepalm score cut, own and foreign slots alike. The arm runs indefinitely: lowering or
# stopping it is a change of this constant.
EXPLORATION_SHARE: float = 0.2
# Phase 280 (SEED-261208-q7m): a missed blunder is served again. Days that must pass after a
# missed attempt before the next one, keyed by the attempt that was missed: a week after the first
# serve, two weeks after the second chance. Longer than the puzzles' 4 days because the answer
# here is binary, so recognising the position gives more away. The last attempt has no entry.
REPEAT_GAP_DAYS: Final[Mapping[int, int]] = MappingProxyType({1: 7, 2: 14})
# Share of a session's sequences that are repeats when enough are due: one in six, so the usual
# six-sequence session holds exactly one. Repeats only ever take blunder slots.
REPEAT_SHARE: float = 1 / 6
# A compose reads the due list in pages of this many times the largest possible quota, and at most
# REPEAT_MAX_PAGES of them. The due query already leaves out what can no longer be served for a
# known reason (deleted, re-scored, not fully evaluated, inside the puzzle cooldown). The pages
# are for the rest: a due blunder the judge no longer accepts stays in the list for good, and a
# few of them must not block the ones behind it. The cap bounds the games a compose loads for
# repeats, so this is a limit, not a cure: 12 rejected blunders at the head of a six-sequence
# session's list still block the rest. That takes a judge rule change the query cannot see; when
# one is made, add its condition to the due query.
REPEAT_CANDIDATE_FACTOR: int = 4
REPEAT_MAX_PAGES: int = 3
# P(arm) stored with a repeat window: a repeat is not a draw between arms.
REPEAT_ARM_PROBABILITY: float = 1.0
# 250 D-16: a herring's origin is own with the same own / foreign ratio as blunders, so recognising
# one's own game gives nothing away.
HERRING_OWN_SHARE: float = OWN_BLUNDER_SHARE / (OWN_BLUNDER_SHARE + FOREIGN_BLUNDER_SHARE)
# 250 D-13: half-width of the pinned-Elo band around the user's level for a foreign window's mover.
FOREIGN_RATING_BAND: int = 150
# 249 D-02 windows per session.
BLUNDER_CHECK_SESSION_WINDOWS: int = 6
# 249 D-14 points, rebalanced by quick 261123-lb8 (owner decision 2026-11-23): a correct Good call
# 1, catching the blunder 2, the better move up to 1 (ratio 1 : 2 : 1). The old 1 / 3 / 2 let the
# catch plus the better move carry 5 of about 6 points in a blunder window, so Score % was roughly
# the catch rate; replaying 86 prod sessions under the new rules gives mean 63%.
SAFE_POINTS: int = 1
BLUNDER_POINTS: int = 2
# The better move is graded like a personalized puzzle (249 D-17: good / inaccuracy / wrong), but
# worth at most 1 point here, not the puzzle's 2 / 1 / 0 (train_score.MOVE_TIER_POINTS stays for
# puzzles). An inaccuracy gets full credit to keep the points integer at a 1 : 2 : 1 ratio.
BETTER_MOVE_TIER_POINTS: Final[Mapping[MoveTier, int]] = MappingProxyType(
    {"good": 1, "inaccuracy": 1, "wrong": 0}
)
BETTER_MOVE_POINTS: int = BETTER_MOVE_TIER_POINTS["good"]

MissCase = Literal["allowed", "pure_miss", "mixed", "unclassified"]
SlotOrigin = Literal["own", "foreign"]
# Phase 261: which arm filled a blunder slot, the main arm (score cut) or the exploration arm (no cut).
SlotArm = Literal["main", "exploration"]

_FIRST_POSITION: Final[int] = 1
# Float guard of the repeat quota: 6 * (1 / 6) must read as exactly one.
_QUOTA_EPSILON: Final[float] = 1e-9


def past_early_ply_floor(ply: int, phase: int | None) -> bool:
    """Whether a blunder at `ply` is late enough to serve; an unknown phase gets the base floor."""
    floor = BLUNDER_MIN_OPENING_PLY if phase == HERRING_OPENING_PHASE else BLUNDER_MIN_PLY
    return ply >= floor


@dataclass(frozen=True)
class WindowShape:
    """A drawn window: length in user moves and the blunder position (None for a herring)."""

    length: int
    blunder_position: int | None


@dataclass(frozen=True)
class SlotPlan:
    """One session slot as drawn (250 D-12, D-16): whose game it comes from and the window shape."""

    origin: SlotOrigin
    shape: WindowShape
    # Phase 261: a default, so a two-argument construction stays a main-arm slot.
    arm: SlotArm = "main"


@dataclass(frozen=True)
class MoveJudgement:
    """One user move: Good (no severity at all, so inaccuracies are excluded) and its pre-move ES."""

    ply: int
    good: bool
    es_before: float | None


# ---------------------------------------------------------------------------
# Per-move judgement
# ---------------------------------------------------------------------------


def user_move_judgements(
    all_moves: Mapping[int, _MoveEntry],
    move_plies: Sequence[int],
    user_is_white: bool,
) -> list[MoveJudgement]:
    """Judge the user's moves among move_plies (248 D-15): Good iff classified with severity None."""
    judgements: list[MoveJudgement] = []
    for ply in move_plies:
        if mover_is_white_at_ply(ply) != user_is_white:
            continue
        entry = all_moves.get(ply)
        if entry is None:
            judgements.append(MoveJudgement(ply, False, None))
        else:
            judgements.append(MoveJudgement(ply, entry[1] is None, entry[2]))
    return judgements


def blunder_es(
    all_moves: Mapping[int, _MoveEntry],
    ply: int,
) -> tuple[float | None, float | None, float | None]:
    """Return (pre-move ES, es_played, es_ref) for the user's blunder at ply, all user POV (248 D-13)."""
    entry = all_moves.get(ply)
    previous = all_moves.get(ply - 1)
    es_before = entry[2] if entry is not None else None
    es_played = entry[3] if entry is not None else None
    # previous[2] is the opponent's pre-move ES; flip to the user's point of view.
    es_ref = 1.0 - previous[2] if previous is not None else None
    return es_before, es_played, es_ref


def miss_case(is_miss: bool, es_ref: float | None, es_played: float | None) -> MissCase:
    """Classify a blunder: allowed (not a miss), pure_miss (gift only returned), mixed, or unclassified."""
    if not is_miss:
        return "allowed"
    if es_ref is None or es_played is None:
        return "unclassified"
    if es_played >= es_ref - INACCURACY_DROP:
        return "pure_miss"
    return "mixed"


# ---------------------------------------------------------------------------
# Eval band and window fit
# ---------------------------------------------------------------------------


def in_band(es: float | None, band_low: float, band_high: float) -> bool:
    """True iff es is known and band_low <= es <= band_high."""
    return es is not None and band_low <= es <= band_high


def blunder_position_undecided(
    is_miss: bool, es_before: float | None, es_ref: float | None
) -> bool:
    """Whether the game was undecided (no mate) before the blunder: an allowed blunder needs a
    user-side eval between BLUNDER_MIN_PRE_EVAL_CP and BLUNDER_MAX_PRE_EVAL_CP right before it, a
    miss an eval within +/- MISS_MAX_PRE_GIFT_EVAL_CP before the opponent's gift (es_ref)."""
    if is_miss:
        return in_band(es_ref, MISS_PRE_GIFT_ES_LOW, MISS_PRE_GIFT_ES_HIGH)
    return in_band(es_before, BLUNDER_ES_LOW, BLUNDER_ES_HIGH)


def blunder_fits_position(
    preceding: Sequence[MoveJudgement],
    blunder_es_before: float | None,
    position: int,
    band_low: float,
    band_high: float,
) -> bool:
    """248 D-16: a blunder fits window position k iff its pre-move ES is in band and the k-1 user
    moves immediately before it are all Good and in band. preceding is in game order."""
    if not in_band(blunder_es_before, band_low, band_high):
        return False
    needed = position - 1
    if needed == 0:
        return True
    if len(preceding) < needed:
        return False
    return all(j.good and in_band(j.es_before, band_low, band_high) for j in preceding[-needed:])


def max_fit_position(
    preceding: Sequence[MoveJudgement],
    es_before: float | None,
    band_low: float = ES_BAND_LOW,
    band_high: float = ES_BAND_HIGH,
) -> int:
    """Largest window position k in 1..MAX_BLUNDER_POSITION the blunder fits, 0 when none (249 D-03).

    Fit is monotone in k: position k checks a superset of the moves position k-1 checks, so the
    scan stops at the first k that fails.
    """
    best = 0
    for position in range(_FIRST_POSITION, MAX_BLUNDER_POSITION + 1):
        if not blunder_fits_position(preceding, es_before, position, band_low, band_high):
            break
        best = position
    return best


def blunder_position_weights(length: int, hazard: float = HAZARD) -> dict[int, float]:
    """P(blunder at position k | the hazard fires within `length` moves), k in 1..length.

    Proportional to h * (1 - h)^(k - 1) and normalised to sum to 1. This is the 249 D-03 anti-leak
    rule: the position is conditional on the blunder existing, so a late position stays as likely
    as the hazard model says and the window length alone never reveals whether a blunder follows.
    """
    raw = {k: hazard * (1.0 - hazard) ** (k - 1) for k in range(1, length + 1)}
    total = sum(raw.values())
    return {k: value / total for k, value in raw.items()}


def draw_herring_shape(rng: random.Random) -> WindowShape:
    """A herring window: length uniform over WINDOW_LENGTHS, no blunder (250 D-12)."""
    return WindowShape(rng.choice(WINDOW_LENGTHS), None)


def draw_blunder_shape(rng: random.Random) -> WindowShape:
    """A blunder window (250 D-12): length uniform over WINDOW_LENGTHS, as for a herring, and the
    position drawn from `blunder_position_weights(length)`. Composition choice with the 249 hazard
    model: the length draw is shared by both kinds so length carries no information (249 D-03)."""
    length = rng.choice(WINDOW_LENGTHS)
    weights = blunder_position_weights(length)
    positions = sorted(weights)
    position = rng.choices(positions, weights=[weights[k] for k in positions])[0]
    return WindowShape(length, position)


def max_repeat_quota(count: int) -> int:
    """The most repeats a compose of `count` sequences can hold (the quota's upper bound)."""
    return math.ceil(count * REPEAT_SHARE)


def draw_repeat_quota(count: int, rng: random.Random) -> int:
    """Repeats for a compose of `count` sequences: `count * REPEAT_SHARE`, rounded at random.

    The whole part is always granted and the fraction is one draw, so the share holds for every
    session size and for the extension of an open session by a few sequences. A whole number
    (the default six-sequence session) draws nothing.
    """
    exact = count * REPEAT_SHARE
    whole = math.floor(exact + _QUOTA_EPSILON)
    fraction = exact - whole
    if fraction <= _QUOTA_EPSILON:
        return whole
    return whole + (1 if rng.random() < fraction else 0)


def draw_repeat_shape(
    max_position: int, missed_position: int | None, rng: random.Random
) -> WindowShape:
    """The shape of a repeat: a blunder shape the blunder fits, at another position if possible.

    One draw over the (length, position) pairs of an ordinary blunder shape, at their ordinary
    probabilities (length uniform, position by the hazard model), limited to the positions up to
    `max_position` and, when another one fits, without `missed_position`: the repeat then starts
    at another move than the attempt the user remembers. A blunder that only fits the missed
    position is served there again; position 1 always fits.
    """
    pairs = [
        (length, position, weight)
        for length in WINDOW_LENGTHS
        for position, weight in sorted(blunder_position_weights(length).items())
        if position <= max(max_position, _FIRST_POSITION)
    ]
    elsewhere = [pair for pair in pairs if pair[1] != missed_position]
    options = elsewhere or pairs
    length, position, _ = rng.choices(options, weights=[weight for _, _, weight in options])[0]
    return WindowShape(length, position)


def arm_probability(arm: SlotArm) -> float:
    """P(arm) among blunder slots at serve time (Phase 261): the value stored with a window."""
    return EXPLORATION_SHARE if arm == "exploration" else 1 - EXPLORATION_SHARE


def draw_slot_arm(rng: random.Random) -> SlotArm:
    """The arm of one blunder slot (Phase 261): one coin flip, exploration with probability
    EXPLORATION_SHARE, else main. Drawn per window, never per user."""
    return "exploration" if rng.random() < EXPLORATION_SHARE else "main"


def draw_slot_plan(rng: random.Random) -> SlotPlan:
    """Draw one slot independently (250 D-12, D-16): one uniform picks herring / own blunder /
    foreign blunder at the D-12 shares; a herring then draws its origin at HERRING_OWN_SHARE.

    Phase 261: a blunder slot then flips one coin for its arm (`draw_slot_arm`), own and foreign
    alike, after its shape. A herring keeps the default main arm and never flips.
    """
    roll = rng.random()
    if roll < HERRING_SHARE:
        origin: SlotOrigin = "own" if rng.random() < HERRING_OWN_SHARE else "foreign"
        return SlotPlan(origin, draw_herring_shape(rng))
    blunder_origin: SlotOrigin = "own" if roll < HERRING_SHARE + OWN_BLUNDER_SHARE else "foreign"
    shape = draw_blunder_shape(rng)
    return SlotPlan(blunder_origin, shape, draw_slot_arm(rng))


# ---------------------------------------------------------------------------
# Herring windows (248 D-16, D-23)
# ---------------------------------------------------------------------------


def herring_flags(
    judgements: Sequence[MoveJudgement],
    band_low: float,
    band_high: float,
) -> list[bool]:
    """Per user move: Good and in the eval band."""
    return [j.good and in_band(j.es_before, band_low, band_high) for j in judgements]


def count_herring_windows(flags: Sequence[bool], length: int) -> int:
    """Disjoint windows of `length`: sum over maximal runs of True of floor(run / length)."""
    windows = 0
    run = 0
    for flag in flags:
        if flag:
            run += 1
            continue
        windows += run // length
        run = 0
    return windows + run // length
