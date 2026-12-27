"""Tactic-motif delta zone registry: backend source for per-bullet tactic zone constants.

Sibling of flaw_delta_zones.py. The backend is the single source of truth:
get_tactic_comparison embeds zone_lo / zone_hi / has_zone in every TacticBullet and the
frontend renders exactly what the registry stores. No TS codegen.

Units: per 100 games (you minus opponent count per game, times 100), matching the tactic
rates the endpoint returns. Sign convention: negative delta = fewer tactics than
the opponent = good.

A registry value of None means the (family, side) has no viable benchmark zone (degenerate
IQR or too few non-zero users): the bullet gets has_zone False, zone_lo == zone_hi ==
0.0, and the UI draws no band; the cell is coloured only on its 99% significance.

Blitz and bullet have no repaired full-analysis benchmark sample (their games analysed before
2026-11-13 still carry short engine lines), so they read the rapid zones via ZONE_TC_FOR
(defined in flaw_delta_zones.py, used only by this registry) until /benchmarks section 5 is
re-run with those tranches. The stopgap is silent in the UI
and documented in reports/benchmark/benchmarks-latest.md.

Basis: each band is symmetric_band() applied to the section 5 full-analysis-lane Q1/Q3
kept in the source (reports/benchmark/benchmarks-latest.md, classical + rapid games with
full evals, PVs and blobs, at most 100 games per user per TC, per-user mean over at least
20 games, snapshot run 2026-12-09 after the Phase 252 line repair, re-walk and retag): +-IQR/2
around 0, the half-width rounded up to the 0.01 grid. The quartiles are generated from that
run's chapter5.json (per 100 games, 3 dp), never typed. One pooled band per metric (every TC
verdict collapses), identical for rapid and classical; blitz and bullet read rapid (the
stopgap above).

has_zone rule: a (family, side) gets a band only when the pooled IQR is not degenerate (p25 <
p75) AND at least 50% of user-cells are non-zero. Exactly 9 of 38 pass, the same 9 as the
2026-10-12 basis; the owner accepted the refreshed bands as generated (Phase 252, 2026-12-09).
The other 29 stay None.

TACTIC_FAMILIES is spelled out here, not derived from library_repository.FAMILY_TO_MOTIF_INTS,
because the schemas import this module and the repository imports the schemas (a derived
tuple would be an import cycle). tests/services/test_tactic_delta_zones.py pins that the two
stay identical in content and order.

This module is pure Python with no DB or I/O.
"""

from collections.abc import Mapping
from typing import Final, Literal

from app.schemas.normalization import TimeControlBucket
from app.services.flaw_delta_zones import ZONE_TC_FOR, ZoneBand, ZoneTc, symmetric_band

TacticFamily = Literal[
    "fork",
    "skewer",
    "pin",
    "x_ray",
    "double_check",
    "discovered_check",
    "discovered_attack",
    "trapped_piece",
    "hanging",
    "mate",
    "deflection",
    "intermezzo",
    "interference",
    "capturing_defender",
    "attraction",
    "sacrifice",
    "en_passant",
    "under_promotion",
    "promotion",
]

# Payload order of the 19 families (identical to FAMILY_TO_MOTIF_INTS).
TACTIC_FAMILIES: Final[tuple[TacticFamily, ...]] = (
    "fork",
    "skewer",
    "pin",
    "x_ray",
    "double_check",
    "discovered_check",
    "discovered_attack",
    "trapped_piece",
    "hanging",
    "mate",
    "deflection",
    "intermezzo",
    "interference",
    "capturing_defender",
    "attraction",
    "sacrifice",
    "en_passant",
    "under_promotion",
    "promotion",
)

# Missed: a tactic you had and did not play. Allowed: a tactic you let the opponent play.
TacticSide = Literal["missed", "allowed"]
TACTIC_SIDES: Final[tuple[TacticSide, TacticSide]] = ("missed", "allowed")


def _both_tcs(q1: float, q3: float) -> Mapping[ZoneTc, ZoneBand]:
    """One pooled symmetric band shared by both zone TCs (the TC axis collapsed)."""
    band = symmetric_band(q1, q3)
    return {"rapid": band, "classical": band}


# Accepted viable bands (per 100 games).
_VIABLE_TACTIC_ZONES: Final[Mapping[tuple[TacticFamily, TacticSide], Mapping[ZoneTc, ZoneBand]]] = {
    ("fork", "missed"): _both_tcs(-2.292, +2.041),
    ("fork", "allowed"): _both_tcs(-4.040, +3.252),
    ("pin", "missed"): _both_tcs(-1.538, +1.587),
    ("pin", "allowed"): _both_tcs(-3.000, +2.122),
    ("discovered_attack", "allowed"): _both_tcs(-1.329, +1.235),
    ("hanging", "missed"): _both_tcs(-1.149, +1.613),
    ("hanging", "allowed"): _both_tcs(-5.000, +3.061),
    ("mate", "missed"): _both_tcs(-3.000, +4.071),
    ("mate", "allowed"): _both_tcs(-12.000, +7.398),
}

# 38 entries (19 families x 2 sides). None = unviable, see module docstring.
TACTIC_DELTA_ZONES: Final[
    Mapping[tuple[TacticFamily, TacticSide], Mapping[ZoneTc, ZoneBand] | None]
] = {
    (family, side): _VIABLE_TACTIC_ZONES.get((family, side))
    for family in TACTIC_FAMILIES
    for side in TACTIC_SIDES
}


def tactic_delta_zone(
    family: TacticFamily, side: TacticSide, tc: TimeControlBucket
) -> ZoneBand | None:
    """Return the typical-range band for a (family, side) in a time control, or None.

    None means the family-side is unviable (has_zone False). The stopgap is applied:
    blitz and bullet read the rapid band.
    """
    zones = TACTIC_DELTA_ZONES[(family, side)]
    if zones is None:
        return None
    return zones[ZONE_TC_FOR[tc]]
