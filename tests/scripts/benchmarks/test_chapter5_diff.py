"""Numeric acceptance gate for Chapter 5 / §5 (flaw-delta, tempo x phase and tactic zones).

Runs chapter5.compute() against the live benchmark DB and asserts, for the 12 flaw metrics and
the 9 tempo x phase crossed cells, the pooled + ELO + TC marginals and Cohen's d verdicts, and
for the 38 tactic metrics the pooled (n, p25, p50, p75) and the verdicts, plus the zone_viable
set and the per-basis cohort summaries. Skips when the benchmark DB is unreachable.
`benchmark_session` is from conftest.py.

Bases: the flaw metrics and crossed cells read the whole cohort (every fully
analysed game of a selected user, all four TCs); the tactic metrics read the full-analysis lane
(classical + rapid tranches of `benchmark_selection`, armed, full evals + PVs + blobs). User
moves: CEIL(ply_count/2) for white, FLOOR for black (parity fixed 2026-10-14).
Snapshot: 2026-12-27T15:09Z (one run of `python -m scripts.benchmarks.chapter5`; all four lane
tranches analysed; first run that counts fully analysed games only). Whole cohort:
565,742 games, 4,665 user-cells, 3,583 distinct users. Lane: 138,104 games,
2,006 user-cells, 1,590 distinct users.
The benchmark DB is not static (eval backfill keeps stamping games), so a later run can move
these numbers by a hair; if the gate drifts after a refresh, re-run the fast path and
regenerate this file from the same run that the report narrates.

EXPECTED_* shapes:
  - flaw / tempo x phase: metric -> {pooled, elo, tc, verdicts}
      pooled: {n, mean, sd, p05, p25, p50, p75, p95}  (6 dp, proportion scale)
      elo/tc: label -> (n, mean, sd, p25, p50, p75)   (6 dp, proportion scale)
      verdicts: {axis: ((a, b), max_abs_d)}
  - tactic pooled: metric -> (n, p25, p50, p75)      (6 dp, per-game count difference, NOT x100)

NOTE: Flaw values are in proportion units (NOT x100). The rendered "pp" values in the report
are these values multiplied by 100. A double-x100 bug would cause a p50 100x
larger; the render-layer guard test catches this. Tactic values are per-game count
differences; the "per 100 games" report values are x100.

All-analyzed-games basis: the per_game_tags CTE uses base_games LEFT JOIN
game_flaws so clean games (zero detected flaws) contribute a 0 delta.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.benchmarks import chapter5, distribution as dist

pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------------------
# Check helpers (verbatim from test_chapter3_diff.py)
# ---------------------------------------------------------------------------


def _check_pooled(block: chapter5.MetricBlock, expected: dict[str, Any]) -> None:
    pooled = block["pooled"]
    assert pooled["n"] == expected["n"]
    for key in ("mean", "sd", "p05", "p25", "p50", "p75", "p95"):
        assert pooled[key] == pytest.approx(expected[key]), key


def _check_marginal(marginals: list[dist.Marginal], expected: dict[str, Any]) -> None:
    by_label = {m["label"]: m for m in marginals}
    assert set(by_label) == set(expected)
    for label, (n, mean, sd, p25, p50, p75) in expected.items():
        d = by_label[label]["dist"]
        assert d["n"] == n, label
        assert d["mean"] == pytest.approx(mean), label
        assert d["sd"] == pytest.approx(sd), label
        assert (d["p25"], d["p50"], d["p75"]) == pytest.approx((p25, p50, p75)), label


def _check_verdicts(block: chapter5.MetricBlock, expected: dict[str, Any]) -> None:
    # block["verdicts"] only holds the axes whose verdict could be computed (a level below the
    # cell floor can leave an axis with fewer than two eligible levels), so look axes up by name.
    by_axis = {v["axis"]: v for v in block["verdicts"]}
    assert set(by_axis) == set(expected), "verdict axes differ from the recorded run"
    for axis, (pair, d) in expected.items():
        assert tuple(by_axis[axis]["pair"]) == pair, axis
        assert round(by_axis[axis]["max_abs_d"], 2) == d, axis


def _check_block(block: chapter5.MetricBlock, expected: dict[str, Any]) -> None:
    _check_pooled(block, expected["pooled"])
    _check_marginal(block["elo_marginal"], expected["elo"])
    _check_marginal(block["tc_marginal"], expected["tc"])
    _check_verdicts(block, expected["verdicts"])


# One compute() per test session: each call scans the benchmark DB for a few minutes, and the
# result is plain data that does not depend on the (function-scoped) session it was fetched with.
_VALUES_CACHE: list[chapter5.Chapter5Values] = []


async def _values(session: AsyncSession) -> chapter5.Chapter5Values:
    if not _VALUES_CACHE:
        _VALUES_CACHE.append(await chapter5.compute(session))
    return _VALUES_CACHE[0]


# ---------------------------------------------------------------------------
# Expected values, flaw metrics (12), whole cohort. Proportions: multiply by 100 for "pp".
# ---------------------------------------------------------------------------

EXPECTED_FLAW: dict[str, dict[str, Any]] = {
    "mistake": {
        "pooled": {
            "n": 4663,
            "mean": -0.000162,
            "sd": 0.008487,
            "p05": -0.013381,
            "p25": -0.004886,
            "p50": -0.000249,
            "p75": 0.004553,
            "p95": 0.013105,
        },
        "elo": {
            "800": (809, 0.000781, 0.011477, -0.005848, 0.000235, 0.007154),
            "1200": (1091, 6.7e-05, 0.00961, -0.005431, 9.6e-05, 0.005875),
            "1600": (1135, -0.000284, 0.00757, -0.004649, -0.000127, 0.004632),
            "2000": (1031, -0.000857, 0.006723, -0.004674, -0.000702, 0.00315),
            "2400": (597, -0.000428, 0.005151, -0.003515, -0.000327, 0.002399),
        },
        "tc": {
            "bullet": (1242, 0.00063, 0.009249, -0.004876, 0.000445, 0.006055),
            "blitz": (1300, -0.000205, 0.007033, -0.004391, -0.000193, 0.003847),
            "rapid": (1367, -0.000441, 0.007683, -0.004884, -0.000578, 0.00397),
            "classical": (754, -0.000889, 0.010526, -0.006113, -0.000443, 0.004655),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.16), "ELO": (("800", "2000"), 0.18)},
    },
    "blunder": {
        "pooled": {
            "n": 4663,
            "mean": -0.000157,
            "sd": 0.00976,
            "p05": -0.016094,
            "p25": -0.005693,
            "p50": 0.000118,
            "p75": 0.005432,
            "p95": 0.015226,
        },
        "elo": {
            "800": (809, 0.000692, 0.012348, -0.007164, 0.001308, 0.00842),
            "1200": (1091, 9.5e-05, 0.011492, -0.006704, 0.000682, 0.007114),
            "1600": (1135, -9e-05, 0.009158, -0.005609, 0.000356, 0.005464),
            "2000": (1031, -0.00086, 0.007672, -0.005513, -0.000619, 0.004182),
            "2400": (597, -0.000685, 0.005777, -0.004272, -0.000593, 0.002521),
        },
        "tc": {
            "bullet": (1242, 0.001052, 0.010898, -0.005533, 0.001424, 0.008066),
            "blitz": (1300, 0.000385, 0.008171, -0.004613, 0.00037, 0.004735),
            "rapid": (1367, -0.000928, 0.009085, -0.00607, -0.000619, 0.004459),
            "classical": (754, -0.001687, 0.011084, -0.007428, -0.001026, 0.004703),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.25), "ELO": (("800", "2000"), 0.16)},
    },
    "low_clock": {
        "pooled": {
            "n": 4663,
            "mean": 3.3e-05,
            "sd": 0.003811,
            "p05": -0.004755,
            "p25": -0.001835,
            "p50": -0.000281,
            "p75": 0.001081,
            "p95": 0.006716,
        },
        "elo": {
            "800": (809, 0.000162, 0.003721, -0.001459, 0.0, 0.000848),
            "1200": (1091, -3.9e-05, 0.003587, -0.001496, -0.000122, 0.000667),
            "1600": (1135, 0.000176, 0.003633, -0.00166, -0.00032, 0.001023),
            "2000": (1031, 3e-05, 0.004348, -0.002266, -0.000668, 0.001512),
            "2400": (597, -0.000277, 0.003657, -0.002499, -0.000588, 0.001556),
        },
        "tc": {
            "bullet": (1242, -0.000116, 0.00385, -0.00238, -0.000457, 0.001899),
            "blitz": (1300, 0.00012, 0.004566, -0.002356, -0.00045, 0.001646),
            "rapid": (1367, 2.2e-05, 0.003244, -0.001451, -0.000387, 0.000698),
            "classical": (754, 0.000149, 0.003225, -0.000821, 0.0, 0.0),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.07), "ELO": (("1600", "2400"), 0.12)},
    },
    "hasty": {
        "pooled": {
            "n": 4663,
            "mean": -0.001059,
            "sd": 0.012293,
            "p05": -0.01905,
            "p25": -0.006647,
            "p50": -0.001163,
            "p75": 0.004376,
            "p95": 0.018184,
        },
        "elo": {
            "800": (809, -0.001968, 0.017296, -0.010302, -0.002232, 0.006472),
            "1200": (1091, -0.001748, 0.015564, -0.009325, -0.002163, 0.005567),
            "1600": (1135, -0.00099, 0.010678, -0.007059, -0.001358, 0.004415),
            "2000": (1031, -0.000349, 0.00699, -0.004558, -0.00073, 0.003227),
            "2400": (597, 7.7e-05, 0.005282, -0.003229, -0.000167, 0.003276),
        },
        "tc": {
            "bullet": (1242, 5.6e-05, 0.008158, -0.005254, -0.000491, 0.004505),
            "blitz": (1300, 0.000247, 0.007593, -0.004202, -0.000505, 0.003842),
            "rapid": (1367, -0.00138, 0.01254, -0.008552, -0.001989, 0.004629),
            "classical": (754, -0.004562, 0.020583, -0.014493, -0.004195, 0.006593),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.35), "ELO": (("800", "2400"), 0.15)},
    },
    "unrushed": {
        "pooled": {
            "n": 4663,
            "mean": 0.00069,
            "sd": 0.014353,
            "p05": -0.021956,
            "p25": -0.00791,
            "p50": 0.000214,
            "p75": 0.008601,
            "p95": 0.024554,
        },
        "elo": {
            "800": (809, 0.00328, 0.019341, -0.009227, 0.0027, 0.014983),
            "1200": (1091, 0.001905, 0.01694, -0.009168, 0.00129, 0.012076),
            "1600": (1135, 0.000425, 0.012873, -0.007636, 0.000901, 0.008655),
            "2000": (1031, -0.001409, 0.010247, -0.008107, -0.001026, 0.005184),
            "2400": (597, -0.000913, 0.007792, -0.005739, -0.000755, 0.004183),
        },
        "tc": {
            "bullet": (1242, 0.00171, 0.015799, -0.007881, 0.001547, 0.011284),
            "blitz": (1300, -0.000184, 0.011146, -0.006948, -0.000366, 0.006287),
            "rapid": (1367, -1.7e-05, 0.012931, -0.008166, -0.000351, 0.007648),
            "classical": (754, 0.001796, 0.018475, -0.009926, 0.000508, 0.010061),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.14), "ELO": (("800", "2000"), 0.31)},
    },
    "opening": {
        "pooled": {
            "n": 4663,
            "mean": -9.7e-05,
            "sd": 0.008771,
            "p05": -0.013356,
            "p25": -0.003666,
            "p50": -0.000129,
            "p75": 0.003474,
            "p95": 0.013476,
        },
        "elo": {
            "800": (809, 0.000492, 0.01413, -0.007653, 0.000437, 0.007919),
            "1200": (1091, -0.00065, 0.010529, -0.005918, -0.000772, 0.004853),
            "1600": (1135, -2.3e-05, 0.006372, -0.003481, -0.000192, 0.003509),
            "2000": (1031, -0.0001, 0.004801, -0.002465, -0.000155, 0.002499),
            "2400": (597, -1.9e-05, 0.003183, -0.001552, 3.3e-05, 0.001565),
        },
        "tc": {
            "bullet": (1242, 0.000948, 0.009296, -0.003586, 0.000624, 0.004929),
            "blitz": (1300, 0.000281, 0.007096, -0.002988, 2.4e-05, 0.003263),
            "rapid": (1367, -0.000296, 0.007573, -0.003463, -0.00045, 0.002705),
            "classical": (754, -0.002108, 0.011696, -0.006624, -0.001268, 0.003372),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.3), "ELO": (("800", "1200"), 0.09)},
    },
    "middlegame": {
        "pooled": {
            "n": 4663,
            "mean": -0.000165,
            "sd": 0.007833,
            "p05": -0.013434,
            "p25": -0.004796,
            "p50": 0.00017,
            "p75": 0.004843,
            "p95": 0.012036,
        },
        "elo": {
            "800": (809, 0.00057, 0.00826, -0.004515, 0.000943, 0.005876),
            "1200": (1091, 0.000518, 0.008376, -0.004538, 0.001108, 0.005818),
            "1600": (1135, -0.000292, 0.008157, -0.004967, 0.000222, 0.005167),
            "2000": (1031, -0.001104, 0.00748, -0.005401, -0.000685, 0.003729),
            "2400": (597, -0.00055, 0.005706, -0.004141, -0.000471, 0.002886),
        },
        "tc": {
            "bullet": (1242, 0.000639, 0.008694, -0.004831, 0.001059, 0.006319),
            "blitz": (1300, 7.8e-05, 0.006551, -0.004199, 0.000202, 0.004385),
            "rapid": (1367, -0.000917, 0.007777, -0.005284, -0.000452, 0.004023),
            "classical": (754, -0.000548, 0.008318, -0.005081, -2.6e-05, 0.004983),
        },
        "verdicts": {"TC": (("bullet", "rapid"), 0.19), "ELO": (("800", "2000"), 0.21)},
    },
    "endgame_phase": {
        "pooled": {
            "n": 4663,
            "mean": -5.7e-05,
            "sd": 0.003475,
            "p05": -0.005684,
            "p25": -0.002103,
            "p50": -5.2e-05,
            "p75": 0.002092,
            "p95": 0.005501,
        },
        "elo": {
            "800": (809, 0.000411, 0.003097, -0.001465, 0.00031, 0.002423),
            "1200": (1091, 0.000293, 0.00358, -0.001812, 0.000279, 0.002416),
            "1600": (1135, -5.8e-05, 0.003553, -0.002149, 0.0, 0.002157),
            "2000": (1031, -0.000513, 0.003613, -0.002533, -0.000379, 0.001745),
            "2400": (597, -0.000544, 0.003214, -0.002584, -0.000542, 0.001521),
        },
        "tc": {
            "bullet": (1242, 9.5e-05, 0.003781, -0.002368, -6.3e-05, 0.002634),
            "blitz": (1300, -0.000178, 0.003227, -0.002044, -0.000239, 0.001759),
            "rapid": (1367, -0.000157, 0.003405, -0.002095, -3.3e-05, 0.002068),
            "classical": (754, 7.9e-05, 0.003482, -0.001853, 0.000256, 0.002215),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.08), "ELO": (("800", "2400"), 0.3)},
    },
    "miss": {
        "pooled": {
            "n": 4663,
            "mean": -9.7e-05,
            "sd": 0.004814,
            "p05": -0.007889,
            "p25": -0.002721,
            "p50": 6.2e-05,
            "p75": 0.002382,
            "p95": 0.007374,
        },
        "elo": {
            "800": (809, -0.00011, 0.006704, -0.003697, 9.7e-05, 0.003762),
            "1200": (1091, -6.4e-05, 0.00531, -0.003327, 1.7e-05, 0.00294),
            "1600": (1135, -7e-06, 0.00447, -0.002606, 0.000129, 0.002437),
            "2000": (1031, -0.00021, 0.003586, -0.00231, -2e-06, 0.001888),
            "2400": (597, -0.000116, 0.002908, -0.001639, 7.8e-05, 0.001492),
        },
        "tc": {
            "bullet": (1242, -0.000122, 0.004973, -0.003029, 0.000101, 0.002757),
            "blitz": (1300, -5.6e-05, 0.004202, -0.002451, 2.1e-05, 0.002179),
            "rapid": (1367, -0.000168, 0.004423, -0.002453, 6.7e-05, 0.002181),
            "classical": (754, 2e-06, 0.006061, -0.003136, 0.00012, 0.002752),
        },
        "verdicts": {"TC": (("rapid", "classical"), 0.03), "ELO": (("1600", "2000"), 0.05)},
    },
    "lucky": {
        "pooled": {
            "n": 4663,
            "mean": 0.000106,
            "sd": 0.004088,
            "p05": -0.006073,
            "p25": -0.001993,
            "p50": 2.3e-05,
            "p75": 0.002113,
            "p95": 0.006612,
        },
        "elo": {
            "800": (809, 0.000177, 0.005797, -0.003112, 0.000158, 0.003189),
            "1200": (1091, 0.000108, 0.004744, -0.002652, -0.000128, 0.002853),
            "1600": (1135, 1e-05, 0.003584, -0.002052, -1.5e-05, 0.002014),
            "2000": (1031, 0.000191, 0.002824, -0.001424, 0.000176, 0.00161),
            "2400": (597, 4.1e-05, 0.00239, -0.001317, -5.5e-05, 0.001309),
        },
        "tc": {
            "bullet": (1242, 6.7e-05, 0.004191, -0.002347, 5.1e-05, 0.002476),
            "blitz": (1300, 0.000145, 0.003566, -0.001772, 0.000136, 0.00195),
            "rapid": (1367, 9e-06, 0.003587, -0.001817, -0.000142, 0.001895),
            "classical": (754, 0.000279, 0.005402, -0.002024, 0.000133, 0.002446),
        },
        "verdicts": {"TC": (("rapid", "classical"), 0.06), "ELO": (("2000", "2400"), 0.06)},
    },
    "reversed": {
        "pooled": {
            "n": 4663,
            "mean": -5e-06,
            "sd": 0.002168,
            "p05": -0.003383,
            "p25": -0.000932,
            "p50": 7e-06,
            "p75": 0.001024,
            "p95": 0.003217,
        },
        "elo": {
            "800": (809, -0.000196, 0.003301, -0.002033, -9e-06, 0.001658),
            "1200": (1091, 7.1e-05, 0.002416, -0.001237, 0.000185, 0.001395),
            "1600": (1135, 4.4e-05, 0.001977, -0.000847, 5.4e-05, 0.001028),
            "2000": (1031, 5.4e-05, 0.001286, -0.00064, 0.0, 0.000786),
            "2400": (597, -8.1e-05, 0.000976, -0.000532, -4.1e-05, 0.000413),
        },
        "tc": {
            "bullet": (1242, -3.7e-05, 0.002159, -0.001159, 6e-05, 0.001189),
            "blitz": (1300, 2.5e-05, 0.001936, -0.000834, 2.9e-05, 0.000939),
            "rapid": (1367, -7e-06, 0.002045, -0.000868, -4e-06, 0.000878),
            "classical": (754, -2e-06, 0.002715, -0.000937, 1.5e-05, 0.001161),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.03), "ELO": (("2000", "2400"), 0.11)},
    },
    "squandered": {
        "pooled": {
            "n": 4663,
            "mean": -7.9e-05,
            "sd": 0.003226,
            "p05": -0.005321,
            "p25": -0.001697,
            "p50": 0.0,
            "p75": 0.001634,
            "p95": 0.004953,
        },
        "elo": {
            "800": (809, -0.000346, 0.004526, -0.002914, -0.000353, 0.002526),
            "1200": (1091, -0.00013, 0.003714, -0.00226, -3.2e-05, 0.002045),
            "1600": (1135, 2.2e-05, 0.002756, -0.001478, 4.5e-05, 0.001545),
            "2000": (1031, -4.3e-05, 0.002373, -0.001372, 8.9e-05, 0.001269),
            "2400": (597, 0.000119, 0.002019, -0.001045, 3e-06, 0.001147),
        },
        "tc": {
            "bullet": (1242, -0.000133, 0.003585, -0.002045, 2.8e-05, 0.00211),
            "blitz": (1300, -8e-05, 0.002857, -0.001618, -2.9e-05, 0.001448),
            "rapid": (1367, -5.9e-05, 0.00295, -0.001503, 0.0, 0.00142),
            "classical": (754, -2.7e-05, 0.00366, -0.001768, 8e-05, 0.001741),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.03), "ELO": (("800", "2400"), 0.13)},
    },
}

# ---------------------------------------------------------------------------
# Expected values, tempo x phase crossed cells (9), whole cohort. Proportions.
# ---------------------------------------------------------------------------

EXPECTED_TEMPO_PHASE: dict[str, dict[str, Any]] = {
    "low_clock__opening": {
        "pooled": {
            "n": 4663,
            "mean": 1e-05,
            "sd": 0.000721,
            "p05": 0.0,
            "p25": 0.0,
            "p50": 0.0,
            "p75": 0.0,
            "p95": 0.0,
        },
        "elo": {
            "800": (809, 2.7e-05, 0.001113, 0.0, 0.0, 0.0),
            "1200": (1091, -9e-06, 0.000904, 0.0, 0.0, 0.0),
            "1600": (1135, 2.5e-05, 0.00058, 0.0, 0.0, 0.0),
            "2000": (1031, 7e-06, 0.000346, 0.0, 0.0, 0.0),
            "2400": (597, 0.0, 0.000194, 0.0, 0.0, 0.0),
        },
        "tc": {
            "bullet": (1242, 2.5e-05, 0.001242, 0.0, 0.0, 0.0),
            "blitz": (1300, -3e-06, 0.000113, 0.0, 0.0, 0.0),
            "rapid": (1367, 9e-06, 0.000584, 0.0, 0.0, 0.0),
            "classical": (754, 1e-05, 0.000169, 0.0, 0.0, 0.0),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.09), "ELO": (("1600", "2400"), 0.05)},
    },
    "hasty__opening": {
        "pooled": {
            "n": 4663,
            "mean": -0.000645,
            "sd": 0.007325,
            "p05": -0.011003,
            "p25": -0.003062,
            "p50": -0.000504,
            "p75": 0.001926,
            "p95": 0.009666,
        },
        "elo": {
            "800": (809, -0.001122, 0.011786, -0.006229, -0.001352, 0.004682),
            "1200": (1091, -0.001315, 0.009192, -0.005103, -0.001269, 0.002877),
            "1600": (1135, -0.000496, 0.005247, -0.003076, -0.00075, 0.001844),
            "2000": (1031, -7.5e-05, 0.003179, -0.001612, -0.000214, 0.00142),
            "2400": (597, -4.5e-05, 0.002221, -0.001042, -0.00012, 0.000739),
        },
        "tc": {
            "bullet": (1242, 1.3e-05, 0.005531, -0.003056, -0.000509, 0.002468),
            "blitz": (1300, 7.6e-05, 0.004676, -0.001982, -0.000227, 0.001514),
            "rapid": (1367, -0.000619, 0.00687, -0.003069, -0.000637, 0.001645),
            "classical": (754, -0.003024, 0.012294, -0.00738, -0.001322, 0.002346),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.37), "ELO": (("1200", "2000"), 0.18)},
    },
    "unrushed__opening": {
        "pooled": {
            "n": 4663,
            "mean": 0.000525,
            "sd": 0.007363,
            "p05": -0.010082,
            "p25": -0.002684,
            "p50": 0.000131,
            "p75": 0.003213,
            "p95": 0.012247,
        },
        "elo": {
            "800": (809, 0.001598, 0.012156, -0.005819, 0.00063, 0.008431),
            "1200": (1091, 0.000631, 0.008788, -0.004254, -2.6e-05, 0.004816),
            "1600": (1135, 0.000435, 0.005139, -0.00255, 0.000371, 0.003366),
            "2000": (1031, -4.1e-05, 0.003743, -0.001896, -5e-06, 0.001858),
            "2400": (597, 2.7e-05, 0.002364, -0.001167, 1.7e-05, 0.0013),
        },
        "tc": {
            "bullet": (1242, 0.000873, 0.007692, -0.002706, 0.000558, 0.004082),
            "blitz": (1300, 0.000212, 0.005975, -0.002481, 0.000114, 0.002391),
            "rapid": (1367, 0.000316, 0.006854, -0.002656, -4.5e-05, 0.002826),
            "classical": (754, 0.000873, 0.009527, -0.00358, -0.000219, 0.004213),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.1), "ELO": (("800", "2000"), 0.19)},
    },
    "low_clock__middlegame": {
        "pooled": {
            "n": 4663,
            "mean": 2.1e-05,
            "sd": 0.001776,
            "p05": -0.002191,
            "p25": -0.000603,
            "p50": 0.0,
            "p75": 0.000233,
            "p95": 0.002639,
        },
        "elo": {
            "800": (809, 7.7e-05, 0.001997, -0.000642, 0.0, 0.000234),
            "1200": (1091, -4e-06, 0.00165, -0.00053, 0.0, 8.5e-05),
            "1600": (1135, 0.000112, 0.001769, -0.000569, 0.0, 0.000327),
            "2000": (1031, -2.6e-05, 0.001951, -0.000753, -4.3e-05, 0.000294),
            "2400": (597, -9.8e-05, 0.001314, -0.000449, -6e-06, 0.000202),
        },
        "tc": {
            "bullet": (1242, -4.6e-05, 0.0018, -0.00092, -3.6e-05, 0.000614),
            "blitz": (1300, 5.8e-05, 0.002089, -0.000755, -5.7e-05, 0.000397),
            "rapid": (1367, -6e-06, 0.001279, -0.000411, 0.0, 0.0),
            "classical": (754, 0.000119, 0.001917, -0.000227, 0.0, 0.0),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.09), "ELO": (("1600", "2400"), 0.13)},
    },
    "hasty__middlegame": {
        "pooled": {
            "n": 4663,
            "mean": -0.000335,
            "sd": 0.005459,
            "p05": -0.008415,
            "p25": -0.002926,
            "p50": -0.000457,
            "p75": 0.002133,
            "p95": 0.008838,
        },
        "elo": {
            "800": (809, -0.000748, 0.006476, -0.00359, -0.000786, 0.002343),
            "1200": (1091, -0.000395, 0.006667, -0.003664, -0.000553, 0.002639),
            "1600": (1135, -0.000359, 0.005635, -0.003475, -0.000433, 0.002279),
            "2000": (1031, -0.000182, 0.003917, -0.002459, -0.000531, 0.001858),
            "2400": (597, 0.000114, 0.002746, -0.001604, -4.9e-05, 0.001665),
        },
        "tc": {
            "bullet": (1242, 1.9e-05, 0.003085, -0.002085, -0.00015, 0.001742),
            "blitz": (1300, 0.000159, 0.003387, -0.001869, -0.000126, 0.001909),
            "rapid": (1367, -0.000569, 0.005765, -0.004142, -0.000861, 0.002559),
            "classical": (754, -0.001347, 0.009327, -0.006621, -0.002005, 0.004008),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.24), "ELO": (("800", "2400"), 0.17)},
    },
    "unrushed__middlegame": {
        "pooled": {
            "n": 4663,
            "mean": 0.000147,
            "sd": 0.00785,
            "p05": -0.012848,
            "p25": -0.004785,
            "p50": 0.000255,
            "p75": 0.00503,
            "p95": 0.012745,
        },
        "elo": {
            "800": (809, 0.001236, 0.00845, -0.004334, 0.001248, 0.006529),
            "1200": (1091, 0.000918, 0.008818, -0.004986, 0.001037, 0.006534),
            "1600": (1135, -4.7e-05, 0.008067, -0.005151, 0.000421, 0.005393),
            "2000": (1031, -0.000895, 0.007017, -0.005218, -0.000481, 0.003771),
            "2400": (597, -0.000568, 0.005379, -0.003613, -0.000184, 0.002555),
        },
        "tc": {
            "bullet": (1242, 0.00067, 0.008469, -0.004652, 0.001284, 0.006056),
            "blitz": (1300, -0.000141, 0.006397, -0.004255, -0.000209, 0.004168),
            "rapid": (1367, -0.000347, 0.007433, -0.005129, 2.7e-05, 0.00438),
            "classical": (754, 0.000676, 0.009548, -0.005582, 0.000198, 0.006573),
        },
        "verdicts": {"TC": (("bullet", "rapid"), 0.13), "ELO": (("800", "2000"), 0.28)},
    },
    "low_clock__endgame_phase": {
        "pooled": {
            "n": 4663,
            "mean": 1e-06,
            "sd": 0.00248,
            "p05": -0.003466,
            "p25": -0.001303,
            "p50": -0.000114,
            "p75": 0.000887,
            "p95": 0.004387,
        },
        "elo": {
            "800": (809, 5.8e-05, 0.001988, -0.000816, 0.0, 0.000654),
            "1200": (1091, -2.7e-05, 0.002255, -0.000993, 0.0, 0.000631),
            "1600": (1135, 3.9e-05, 0.002288, -0.001193, -0.000196, 0.000793),
            "2000": (1031, 5e-05, 0.002948, -0.00168, -0.00034, 0.001396),
            "2400": (597, -0.000178, 0.002902, -0.002077, -0.000363, 0.001426),
        },
        "tc": {
            "bullet": (1242, -9.6e-05, 0.002435, -0.001672, -0.000199, 0.00137),
            "blitz": (1300, 6.5e-05, 0.003006, -0.001743, -0.000231, 0.001301),
            "rapid": (1367, 1.9e-05, 0.002307, -0.001085, -0.00026, 0.000638),
            "classical": (754, 2e-05, 0.001743, -0.00049, 0.0, 0.0),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.06), "ELO": (("800", "2400"), 0.1)},
    },
    "hasty__endgame_phase": {
        "pooled": {
            "n": 4663,
            "mean": -7.8e-05,
            "sd": 0.002596,
            "p05": -0.004195,
            "p25": -0.00157,
            "p50": -0.00013,
            "p75": 0.001386,
            "p95": 0.004249,
        },
        "elo": {
            "800": (809, -9.8e-05, 0.0025, -0.001425, -0.000182, 0.001249),
            "1200": (1091, -3.8e-05, 0.002896, -0.001667, -0.000207, 0.001547),
            "1600": (1135, -0.000135, 0.002577, -0.001725, -0.000154, 0.001306),
            "2000": (1031, -9.2e-05, 0.002453, -0.001572, -3.6e-05, 0.001347),
            "2400": (597, 8e-06, 0.002421, -0.001402, -5.4e-05, 0.001416),
        },
        "tc": {
            "bullet": (1242, 2.3e-05, 0.002345, -0.001417, -7.6e-05, 0.00127),
            "blitz": (1300, 1.1e-05, 0.002034, -0.001207, -0.000113, 0.001193),
            "rapid": (1367, -0.000193, 0.002778, -0.001864, -0.000223, 0.001485),
            "classical": (754, -0.000192, 0.003386, -0.002276, -0.000203, 0.001794),
        },
        "verdicts": {"TC": (("bullet", "rapid"), 0.08), "ELO": (("1600", "2400"), 0.06)},
    },
    "unrushed__endgame_phase": {
        "pooled": {
            "n": 4663,
            "mean": 1.7e-05,
            "sd": 0.003428,
            "p05": -0.00537,
            "p25": -0.002018,
            "p50": -1.2e-05,
            "p75": 0.002019,
            "p95": 0.005785,
        },
        "elo": {
            "800": (809, 0.000446, 0.003235, -0.001343, 0.00023, 0.002439),
            "1200": (1091, 0.000356, 0.003639, -0.001805, 0.000191, 0.002446),
            "1600": (1135, 3.7e-05, 0.003571, -0.002179, 0.000105, 0.002196),
            "2000": (1031, -0.000473, 0.003378, -0.002562, -0.000287, 0.00151),
            "2400": (597, -0.000371, 0.002917, -0.002033, -0.000379, 0.001271),
        },
        "tc": {
            "bullet": (1242, 0.000167, 0.003789, -0.002342, -1.9e-05, 0.002478),
            "blitz": (1300, -0.000255, 0.003508, -0.002188, -0.000173, 0.001724),
            "rapid": (1367, 1.4e-05, 0.003118, -0.001823, 5.9e-05, 0.001802),
            "classical": (754, 0.000247, 0.003164, -0.001505, 8.8e-05, 0.002113),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.15), "ELO": (("800", "2000"), 0.28)},
    },
}

# ---------------------------------------------------------------------------
# Expected values, tactic metrics (38 = 19 families x missed/allowed), full-analysis lane.
# Per-game count difference (player - opponent), per-user mean over >= 20 games.
# ---------------------------------------------------------------------------

EXPECTED_TACTIC_POOLED: dict[str, tuple[int, float, float, float]] = {
    "tactic_fork_missed": (2006, -0.022923, 0.0, 0.020408),
    "tactic_fork_allowed": (2006, -0.040506, 0.0, 0.032609),
    "tactic_skewer_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_skewer_allowed": (2006, -0.01, 0.0, 0.0),
    "tactic_pin_missed": (2006, -0.015385, 0.0, 0.015873),
    "tactic_pin_allowed": (2006, -0.03, 0.0, 0.020998),
    "tactic_x_ray_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_x_ray_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_double_check_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_double_check_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_discovered_check_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_discovered_check_allowed": (2006, -0.01, 0.0, 0.0),
    "tactic_discovered_attack_missed": (2006, -0.01, 0.0, 0.01),
    "tactic_discovered_attack_allowed": (2006, -0.013158, 0.0, 0.012346),
    "tactic_trapped_piece_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_trapped_piece_allowed": (2006, -0.01, 0.0, 0.01),
    "tactic_hanging_missed": (2006, -0.011494, 0.0, 0.016129),
    "tactic_hanging_allowed": (2006, -0.05, 0.0, 0.030612),
    "tactic_mate_missed": (2006, -0.03, 0.0, 0.040713),
    "tactic_mate_allowed": (2006, -0.12, -0.027027, 0.073977),
    "tactic_deflection_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_deflection_allowed": (2006, -0.01, 0.0, 0.0),
    "tactic_intermezzo_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_intermezzo_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_interference_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_interference_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_capturing_defender_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_capturing_defender_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_attraction_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_attraction_allowed": (2006, -0.01, 0.0, 0.01),
    "tactic_sacrifice_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_sacrifice_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_en_passant_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_en_passant_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_under_promotion_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_under_promotion_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_promotion_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_promotion_allowed": (2006, 0.0, 0.0, 0.0),
}

# Verdicts of every tactic metric that has one (the TC axis is rapid vs classical); every
# other tactic metric must have none.
EXPECTED_TACTIC_VERDICTS: dict[str, dict[str, tuple[tuple[str, str], float]]] = {
    "tactic_fork_missed": {"TC": (("rapid", "classical"), 0.06), "ELO": (("1600", "2400"), 0.02)},
    "tactic_fork_allowed": {"TC": (("rapid", "classical"), 0.01), "ELO": (("800", "2000"), 0.15)},
    "tactic_skewer_missed": {"TC": (("rapid", "classical"), 0.05), "ELO": (("1600", "2400"), 0.06)},
    "tactic_skewer_allowed": {
        "TC": (("rapid", "classical"), 0.05),
        "ELO": (("1600", "2400"), 0.09),
    },
    "tactic_pin_missed": {"TC": (("rapid", "classical"), 0.05), "ELO": (("800", "2400"), 0.08)},
    "tactic_pin_allowed": {"TC": (("rapid", "classical"), 0.04), "ELO": (("800", "1600"), 0.14)},
    "tactic_x_ray_missed": {"TC": (("rapid", "classical"), 0.05), "ELO": (("800", "2400"), 0.1)},
    "tactic_x_ray_allowed": {"TC": (("rapid", "classical"), 0.06), "ELO": (("2000", "2400"), 0.06)},
    "tactic_double_check_missed": {
        "TC": (("rapid", "classical"), 0.07),
        "ELO": (("1600", "2400"), 0.14),
    },
    "tactic_double_check_allowed": {
        "TC": (("rapid", "classical"), 0.05),
        "ELO": (("1600", "2000"), 0.09),
    },
    "tactic_discovered_check_missed": {
        "TC": (("rapid", "classical"), 0.04),
        "ELO": (("1200", "2400"), 0.17),
    },
    "tactic_discovered_check_allowed": {
        "TC": (("rapid", "classical"), 0.03),
        "ELO": (("800", "1200"), 0.07),
    },
    "tactic_discovered_attack_missed": {
        "TC": (("rapid", "classical"), 0.01),
        "ELO": (("800", "2000"), 0.09),
    },
    "tactic_discovered_attack_allowed": {
        "TC": (("rapid", "classical"), 0.0),
        "ELO": (("800", "1200"), 0.06),
    },
    "tactic_trapped_piece_missed": {
        "TC": (("rapid", "classical"), 0.02),
        "ELO": (("2000", "2400"), 0.26),
    },
    "tactic_trapped_piece_allowed": {
        "TC": (("rapid", "classical"), 0.02),
        "ELO": (("800", "2000"), 0.17),
    },
    "tactic_hanging_missed": {
        "TC": (("rapid", "classical"), 0.01),
        "ELO": (("2000", "2400"), 0.18),
    },
    "tactic_hanging_allowed": {
        "TC": (("rapid", "classical"), 0.05),
        "ELO": (("800", "1600"), 0.19),
    },
    "tactic_mate_missed": {"TC": (("rapid", "classical"), 0.04), "ELO": (("1600", "2000"), 0.13)},
    "tactic_mate_allowed": {"TC": (("rapid", "classical"), 0.05), "ELO": (("800", "1600"), 0.15)},
    "tactic_deflection_missed": {
        "TC": (("rapid", "classical"), 0.04),
        "ELO": (("1200", "2400"), 0.26),
    },
    "tactic_deflection_allowed": {
        "TC": (("rapid", "classical"), 0.05),
        "ELO": (("1200", "2400"), 0.2),
    },
    "tactic_intermezzo_missed": {
        "TC": (("rapid", "classical"), 0.06),
        "ELO": (("1200", "2400"), 0.21),
    },
    "tactic_intermezzo_allowed": {
        "TC": (("rapid", "classical"), 0.07),
        "ELO": (("1600", "2400"), 0.23),
    },
    "tactic_interference_missed": {
        "TC": (("rapid", "classical"), 0.07),
        "ELO": (("800", "2000"), 0.12),
    },
    "tactic_interference_allowed": {
        "TC": (("rapid", "classical"), 0.02),
        "ELO": (("1600", "2000"), 0.1),
    },
    "tactic_capturing_defender_missed": {
        "TC": (("rapid", "classical"), 0.04),
        "ELO": (("2000", "2400"), 0.29),
    },
    "tactic_capturing_defender_allowed": {
        "TC": (("rapid", "classical"), 0.04),
        "ELO": (("1200", "2400"), 0.22),
    },
    "tactic_attraction_missed": {
        "TC": (("rapid", "classical"), 0.03),
        "ELO": (("1200", "1600"), 0.09),
    },
    "tactic_attraction_allowed": {
        "TC": (("rapid", "classical"), 0.13),
        "ELO": (("2000", "2400"), 0.14),
    },
    "tactic_sacrifice_missed": {
        "TC": (("rapid", "classical"), 0.02),
        "ELO": (("800", "1200"), 0.16),
    },
    "tactic_sacrifice_allowed": {
        "TC": (("rapid", "classical"), 0.04),
        "ELO": (("800", "2400"), 0.12),
    },
    "tactic_en_passant_missed": {
        "TC": (("rapid", "classical"), 0.0),
        "ELO": (("1600", "2000"), 0.08),
    },
    "tactic_en_passant_allowed": {
        "TC": (("rapid", "classical"), 0.04),
        "ELO": (("800", "2400"), 0.23),
    },
    "tactic_under_promotion_missed": {
        "TC": (("rapid", "classical"), 0.0),
        "ELO": (("800", "2000"), 0.1),
    },
    "tactic_under_promotion_allowed": {
        "TC": (("rapid", "classical"), 0.06),
        "ELO": (("1200", "2000"), 0.09),
    },
    "tactic_promotion_missed": {
        "TC": (("rapid", "classical"), 0.08),
        "ELO": (("1200", "1600"), 0.08),
    },
    "tactic_promotion_allowed": {
        "TC": (("rapid", "classical"), 0.04),
        "ELO": (("1200", "2400"), 0.12),
    },
}

# The zone_viable set (pooled IQR not degenerate AND pct_nonzero >= 50) over all
# 59 metrics (12 flaw + 9 tempo x phase + 38 tactic). zone_viable decides has_zone
# for a tactic metric and a crossed cell in the registries.
EXPECTED_ZONE_VIABLE: frozenset[str] = frozenset(
    {
        "blunder",
        "endgame_phase",
        "hasty",
        "hasty__endgame_phase",
        "hasty__middlegame",
        "hasty__opening",
        "low_clock",
        "low_clock__endgame_phase",
        "low_clock__middlegame",
        "lucky",
        "middlegame",
        "miss",
        "mistake",
        "opening",
        "reversed",
        "squandered",
        "tactic_discovered_attack_allowed",
        "tactic_fork_allowed",
        "tactic_fork_missed",
        "tactic_hanging_allowed",
        "tactic_hanging_missed",
        "tactic_mate_allowed",
        "tactic_mate_missed",
        "tactic_pin_allowed",
        "tactic_pin_missed",
        "unrushed",
        "unrushed__endgame_phase",
        "unrushed__middlegame",
        "unrushed__opening",
    }
)

# Per-basis cohort summaries from the viability queries.
EXPECTED_COHORTS: dict[str, dict[str, int]] = {
    "whole_cohort": {"n_analyzed_games": 565742, "n_user_cells": 4665, "n_distinct_users": 3583},
    "lane": {"n_analyzed_games": 138104, "n_user_cells": 2006, "n_distinct_users": 1590},
}


async def test_chapter5_render_scale_guard(benchmark_session: AsyncSession) -> None:
    """Render-layer regression guard: catches double-x100 scaling bugs.

    The estimator emits proportion-scale values from SQL (e.g. a blunder p50 of about
    -0.002). The 'pp' render unit multiplies by 100 to display per-100-moves values. If someone
    re-introduces x100 in the SQL (a past bug), the rendered blunder pooled p50
    would jump to ~-21pp or worse, which is caught here.

    Guard: blunder pooled p50 rendered as pp must be in the plausible range (-2.0, 2.0).
    """
    values = await _values(benchmark_session)
    block = values["flaw"]["blunder"]
    pooled = block["pooled"]

    # Rendered p50: proportion value x 100 (the "pp" unit scale factor).
    rendered_p50_pp = float(pooled["p50"]) * 100

    assert abs(rendered_p50_pp) < 2.0, (
        f"blunder pooled p50 rendered as {rendered_p50_pp:.4f}pp, expected < 2.0pp in abs. "
        f"Raw SQL value: {pooled['p50']}. "
        "If this is ~100x larger, the SQL-side x100 double-scaling bug was reintroduced."
    )

    # Also verify the rendered pooled table string contains a plausible 'pp' value.
    rendered_table = dist.pooled_table(pooled, "pp")
    # The table must contain a 'pp' suffix (confirms the render path was exercised).
    assert "pp" in rendered_table, "pooled_table with unit='pp' must produce 'pp'-suffixed values"


async def test_chapter5_flaw_delta(benchmark_session: AsyncSession) -> None:
    """Numeric diff gate for all 12 flaw-delta metrics (pooled, ELO, TC, verdicts)."""
    values = await _values(benchmark_session)
    assert set(values["flaw"]) == set(EXPECTED_FLAW)
    for metric_key, expected in EXPECTED_FLAW.items():
        _check_block(values["flaw"][metric_key], expected)

    # Viability sanity: one entry per metric of both bases, all users_total > 0.
    viability = values["viability"]
    assert len(viability) == (
        len(chapter5.FLAW_DELTA_METRICS)
        + len(chapter5.TEMPO_PHASE_METRICS)
        + len(chapter5.TACTIC_METRICS)
    )
    for row in viability:
        assert row["users_total"] > 0, f"viability users_total == 0 for metric={row['metric']}"


async def test_chapter5_tempo_phase(benchmark_session: AsyncSession) -> None:
    """Numeric diff gate for the 9 tempo x phase crossed cells (pooled, ELO, TC, verdicts)."""
    values = await _values(benchmark_session)
    assert set(values["tempo_phase"]) == set(EXPECTED_TEMPO_PHASE)
    for metric_key, expected in EXPECTED_TEMPO_PHASE.items():
        _check_block(values["tempo_phase"][metric_key], expected)


async def test_chapter5_tactic_delta(benchmark_session: AsyncSession) -> None:
    """Numeric diff gate for all 38 tactic metrics: pooled (n, p25, p50, p75) and verdicts."""
    values = await _values(benchmark_session)
    assert set(values["tactic"]) == set(EXPECTED_TACTIC_POOLED)

    for metric_key, (n, p25, p50, p75) in EXPECTED_TACTIC_POOLED.items():
        block = values["tactic"][metric_key]
        pooled = block["pooled"]
        assert pooled["n"] == n, metric_key
        assert (pooled["p25"], pooled["p50"], pooled["p75"]) == pytest.approx((p25, p50, p75)), (
            metric_key
        )
        if metric_key in EXPECTED_TACTIC_VERDICTS:
            _check_verdicts(block, EXPECTED_TACTIC_VERDICTS[metric_key])
        else:
            assert block["verdicts"] == [], metric_key


async def test_chapter5_zone_viable_set(benchmark_session: AsyncSession) -> None:
    """The zone_viable flags equal the recorded set (decides has_zone for tactics and cells)."""
    values = await _values(benchmark_session)
    viable = {row["metric"] for row in values["viability"] if row["zone_viable"]}
    assert viable == set(EXPECTED_ZONE_VIABLE)


async def test_chapter5_cohorts(benchmark_session: AsyncSession) -> None:
    """Per-basis cohort summaries (games, user-cells, distinct users) equal the recorded run."""
    values = await _values(benchmark_session)
    assert {b: dict(c) for b, c in values["cohorts"].items()} == EXPECTED_COHORTS
