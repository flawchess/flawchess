"""Flaw-delta zone registry: authoritative backend source for per-bullet zone constants.

Backend is the single source of truth. The endpoint embeds
zone_lo / zone_hi / has_zone in every FlawBullet response so the frontend renders
exactly what the registry stores. No TS codegen: the frontend does not commit
these constants locally.

The registry is keyed metric -> time control -> band, with its own band for each of
bullet, blitz, rapid and classical. The values are on a 0.01 grid
(the grid keeps a visible neutral band on the rare tags whose IQR is below 0.05; a
coarser grid snapped those bands to zero width).

Basis: the section 5 whole-cohort run of 2026-12-27T15:09Z (every fully analysed game of a
selected user, all four TCs, at least 20 games per user x (ELO, TC) cell, median about 110;
per 100 user moves, per-user paired delta). "Fully analysed" is full_evals_completed_at, the
gate of the app's own comparison. The bands served before 2026-12-27 were too narrow (bullet
up to 7x): their run also counted games with only the entry positions evaluated, which never
carry flaws, as zero gaps.

Each band is symmetric_band() of that TC's own Q1/Q3: +-IQR/2 around 0, the half-width
rounded up to the 0.01 grid. Per-TC everywhere is an owner decision (2026-10-14, kept
2026-12-27): the Cohen's-d verdict tests a shift of the MEAN between TCs (every flaw TC d is
below 0.5), but a band is a SPREAD, and the per-TC IQRs differ: about 5x for low_clock, 2.6x
for hasty, 1.3x to 1.6x for the rest. A thin or degenerate TC level would fall back to the
pooled band; none did. No Elo keying. The full-analysis lane is not used for flaws: it is a
capped subset of the same games without blitz and bullet;
tactic_delta_zones.py does use the lane. Bands are centred on 0 because the
significance gate tests the gap against 0. Evidence: reports/benchmark/benchmarks-latest.md
section 5.

Sign convention: negative delta = fewer flaws than the opponent = good. No sign flip
is stored; the UI draws lower (better) values on the LEFT (direction flip).

The module also holds the crossed tempo x phase registry (TEMPO_PHASE_ZONES) for the
3x3 heatmap cells, kept apart from the 12 bullets.

This module is pure Python with no DB or I/O. All functions are synchronous
and side-effect free.
"""

from collections.abc import Mapping
import math
from dataclasses import dataclass
from typing import Final, Literal

from app.schemas.normalization import TimeControlBucket

FlawDeltaMetric = Literal[
    "mistake",
    "blunder",
    "low_clock",
    "hasty",
    "unrushed",
    "opening",
    "middlegame",
    "endgame_phase",
    "miss",
    "lucky",
    "reversed",
    "squandered",
]

# Tempo x phase crossed cells. Same spellings as the FlawDeltaMetric
# tags so the frontend reuses its FLAW_GAP_META labels. Defined here (not in
# app.schemas.library) because app.schemas.library imports this module.
FlawTempoMetric = Literal["low_clock", "hasty", "unrushed"]
FlawPhaseMetric = Literal["opening", "middlegame", "endgame_phase"]

# Display / payload order of the 12 metrics: severity, tempo, phase, opportunity, impact.
FLAW_DELTA_METRICS: Final[tuple[FlawDeltaMetric, ...]] = (
    "mistake",
    "blunder",
    "low_clock",
    "hasty",
    "unrushed",
    "opening",
    "middlegame",
    "endgame_phase",
    "miss",
    "lucky",
    "reversed",
    "squandered",
)

# Time controls that own a TACTIC zone band (tactic_delta_zones.py). Blitz and bullet are
# not here: part of their full-analysis lane still carries unrepaired short lines. The flaw and
# tempo x phase registries below are keyed by all four TCs and do not use these two names.
ZoneTc = Literal["rapid", "classical"]

# Stopgap for the tactic registry only: blitz and bullet read the rapid zones.
ZONE_TC_FOR: Final[Mapping[TimeControlBucket, ZoneTc]] = {
    "bullet": "rapid",
    "blitz": "rapid",
    "rapid": "rapid",
    "classical": "classical",
}


@dataclass(frozen=True)
class ZoneBand:
    """Typical-range bounds of one zone band, in the owning registry's unit (per 100 user
    moves for flaws, per 100 games for tactics).

    zone_lo / zone_hi: -h / +h with h = IQR / 2 of the per-user paired delta, rounded up
    to the 0.01 grid (symmetric_band).
    """

    zone_lo: float
    zone_hi: float


# Grid the band half-width is rounded up to (hundredths).
_BAND_GRID_STEPS_PER_UNIT: Final[int] = 100
# Rounds away float noise such as 28.000000000000004 before the ceiling.
_BAND_GRID_FLOAT_DIGITS: Final[int] = 6


def symmetric_band(q1: float, q3: float) -> ZoneBand:
    """+-IQR/2 around 0 from the measured quartiles, half-width rounded up to 0.01."""
    half_steps = math.ceil(
        round((q3 - q1) / 2 * _BAND_GRID_STEPS_PER_UNIT, _BAND_GRID_FLOAT_DIGITS)
    )
    half = half_steps / _BAND_GRID_STEPS_PER_UNIT
    return ZoneBand(zone_lo=-half, zone_hi=half)


# Per-TC quartiles (per 100 user moves, 3 dp) from the 2026-12-27 section 5 run, made
# symmetric by symmetric_band. Generated, not hand-tuned: re-derive from a new run.
FLAW_DELTA_ZONES: Final[Mapping[FlawDeltaMetric, Mapping[TimeControlBucket, ZoneBand]]] = {
    # Severity family
    "mistake": {
        "bullet": symmetric_band(-0.488, +0.605),
        "blitz": symmetric_band(-0.439, +0.385),
        "rapid": symmetric_band(-0.488, +0.397),
        "classical": symmetric_band(-0.611, +0.466),
    },
    "blunder": {
        "bullet": symmetric_band(-0.553, +0.807),
        "blitz": symmetric_band(-0.461, +0.473),
        "rapid": symmetric_band(-0.607, +0.446),
        "classical": symmetric_band(-0.743, +0.470),
    },
    # Tempo family
    "low_clock": {
        "bullet": symmetric_band(-0.238, +0.190),
        "blitz": symmetric_band(-0.236, +0.165),
        "rapid": symmetric_band(-0.145, +0.070),
        "classical": symmetric_band(-0.082, +0.000),
    },
    "hasty": {
        "bullet": symmetric_band(-0.525, +0.451),
        "blitz": symmetric_band(-0.420, +0.384),
        "rapid": symmetric_band(-0.855, +0.463),
        "classical": symmetric_band(-1.449, +0.659),
    },
    "unrushed": {
        "bullet": symmetric_band(-0.788, +1.128),
        "blitz": symmetric_band(-0.695, +0.629),
        "rapid": symmetric_band(-0.817, +0.765),
        "classical": symmetric_band(-0.993, +1.006),
    },
    # Phase family
    "opening": {
        "bullet": symmetric_band(-0.359, +0.493),
        "blitz": symmetric_band(-0.299, +0.326),
        "rapid": symmetric_band(-0.346, +0.271),
        "classical": symmetric_band(-0.662, +0.337),
    },
    "middlegame": {
        "bullet": symmetric_band(-0.483, +0.632),
        "blitz": symmetric_band(-0.420, +0.439),
        "rapid": symmetric_band(-0.528, +0.402),
        "classical": symmetric_band(-0.508, +0.498),
    },
    "endgame_phase": {
        "bullet": symmetric_band(-0.237, +0.263),
        "blitz": symmetric_band(-0.204, +0.176),
        "rapid": symmetric_band(-0.210, +0.207),
        "classical": symmetric_band(-0.185, +0.222),
    },
    # Opportunity family
    "miss": {
        "bullet": symmetric_band(-0.303, +0.276),
        "blitz": symmetric_band(-0.245, +0.218),
        "rapid": symmetric_band(-0.245, +0.218),
        "classical": symmetric_band(-0.314, +0.275),
    },
    "lucky": {
        "bullet": symmetric_band(-0.235, +0.248),
        "blitz": symmetric_band(-0.177, +0.195),
        "rapid": symmetric_band(-0.182, +0.190),
        "classical": symmetric_band(-0.202, +0.245),
    },
    # Impact family
    "reversed": {
        "bullet": symmetric_band(-0.116, +0.119),
        "blitz": symmetric_band(-0.083, +0.094),
        "rapid": symmetric_band(-0.087, +0.088),
        "classical": symmetric_band(-0.094, +0.116),
    },
    "squandered": {
        "bullet": symmetric_band(-0.204, +0.211),
        "blitz": symmetric_band(-0.162, +0.145),
        "rapid": symmetric_band(-0.150, +0.142),
        "classical": symmetric_band(-0.177, +0.174),
    },
}


def flaw_delta_zone(metric: FlawDeltaMetric, tc: TimeControlBucket) -> ZoneBand:
    """Return the typical-range band for a metric in a time control."""
    return FLAW_DELTA_ZONES[metric][tc]


# Benchmark bands for the crossed tempo x phase heatmap cells.
#
# Basis and rule: the same section 5 whole-cohort run and per-TC rule as FLAW_DELTA_ZONES,
# measured by chapter5 section 5.16. Viability
# rule from chapter5 (pooled IQR not degenerate AND at least 50% of user-cells with a player
# event): 8 of 9 cells pass. low_clock x opening (2.6% nonzero, degenerate) has no band (None).
#
# Deliberately separate from FLAW_DELTA_METRICS / FLAW_DELTA_ZONES, which drive the 12
# bullets. Keys are (tempo, phase), phase-major.
_UNBANDED: Final[Mapping[TimeControlBucket, ZoneBand | None]] = {
    "bullet": None,
    "blitz": None,
    "rapid": None,
    "classical": None,
}

TEMPO_PHASE_ZONES: Final[
    Mapping[tuple[FlawTempoMetric, FlawPhaseMetric], Mapping[TimeControlBucket, ZoneBand | None]]
] = {
    # Opening
    ("low_clock", "opening"): _UNBANDED,
    ("hasty", "opening"): {
        "bullet": symmetric_band(-0.306, +0.247),
        "blitz": symmetric_band(-0.198, +0.151),
        "rapid": symmetric_band(-0.307, +0.165),
        "classical": symmetric_band(-0.738, +0.235),
    },
    ("unrushed", "opening"): {
        "bullet": symmetric_band(-0.271, +0.408),
        "blitz": symmetric_band(-0.248, +0.239),
        "rapid": symmetric_band(-0.266, +0.283),
        "classical": symmetric_band(-0.358, +0.421),
    },
    # Middlegame
    ("low_clock", "middlegame"): {
        "bullet": symmetric_band(-0.092, +0.061),
        "blitz": symmetric_band(-0.075, +0.040),
        "rapid": symmetric_band(-0.041, +0.000),
        "classical": symmetric_band(-0.023, +0.000),
    },
    ("hasty", "middlegame"): {
        "bullet": symmetric_band(-0.209, +0.174),
        "blitz": symmetric_band(-0.187, +0.191),
        "rapid": symmetric_band(-0.414, +0.256),
        "classical": symmetric_band(-0.662, +0.401),
    },
    ("unrushed", "middlegame"): {
        "bullet": symmetric_band(-0.465, +0.606),
        "blitz": symmetric_band(-0.425, +0.417),
        "rapid": symmetric_band(-0.513, +0.438),
        "classical": symmetric_band(-0.558, +0.657),
    },
    # Endgame
    ("low_clock", "endgame_phase"): {
        "bullet": symmetric_band(-0.167, +0.137),
        "blitz": symmetric_band(-0.174, +0.130),
        "rapid": symmetric_band(-0.108, +0.064),
        "classical": symmetric_band(-0.049, +0.000),
    },
    ("hasty", "endgame_phase"): {
        "bullet": symmetric_band(-0.142, +0.127),
        "blitz": symmetric_band(-0.121, +0.119),
        "rapid": symmetric_band(-0.186, +0.148),
        "classical": symmetric_band(-0.228, +0.179),
    },
    ("unrushed", "endgame_phase"): {
        "bullet": symmetric_band(-0.234, +0.248),
        "blitz": symmetric_band(-0.219, +0.172),
        "rapid": symmetric_band(-0.182, +0.180),
        "classical": symmetric_band(-0.150, +0.211),
    },
}


def tempo_phase_zone(
    tempo: FlawTempoMetric, phase: FlawPhaseMetric, tc: TimeControlBucket
) -> ZoneBand | None:
    """Typical-range band of a crossed cell in a time control, None if unbanded."""
    return TEMPO_PHASE_ZONES[(tempo, phase)][tc]
