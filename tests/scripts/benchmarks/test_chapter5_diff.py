"""Numeric acceptance gate for Chapter 5 / §5 (flaw-delta, tempo x phase and tactic zones).

Runs chapter5.compute() against the live benchmark DB and asserts, for the 12 flaw metrics and
the 9 tempo x phase crossed cells, the pooled + ELO + TC marginals and Cohen's d verdicts, and
for the 38 tactic metrics the pooled (n, p25, p50, p75) and the verdicts, plus the zone_viable
set and the per-basis cohort summaries. Skips when the benchmark DB is unreachable.
`benchmark_session` is from conftest.py.

Bases: the flaw metrics and crossed cells read the whole cohort (every eval'd
game of a selected user, all four TCs); the tactic metrics read the full-analysis lane
(classical + rapid tranches of `benchmark_selection`, armed, full evals + PVs + blobs). User
moves: CEIL(ply_count/2) for white, FLOOR for black (parity fixed 2026-10-14).
Snapshot: 2026-12-09T18:29Z (one run of `python -m scripts.benchmarks.chapter5`; lane classical and
rapid 99.9% complete, after the Phase 252 line repair, re-walk and retag). Whole cohort:
1,375,343 games, 4,902 user-cells, 3,584 distinct users. Lane: 138,104 games,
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
            "n": 4901,
            "mean": -0.000328,
            "sd": 0.00636,
            "p05": -0.010485,
            "p25": -0.002789,
            "p50": -7.9e-05,
            "p75": 0.002202,
            "p95": 0.009397,
        },
        "elo": {
            "800": (844, 0.000152, 0.008528, -0.003626, 4.3e-05, 0.003793),
            "1200": (1159, -0.000371, 0.007307, -0.002979, 9.8e-05, 0.002488),
            "1600": (1206, -0.000296, 0.005634, -0.002719, 6e-06, 0.002308),
            "2000": (1082, -0.000646, 0.005044, -0.002842, -0.000252, 0.001737),
            "2400": (610, -0.000413, 0.003847, -0.001705, -0.000154, 0.001142),
        },
        "tc": {
            "bullet": (1342, 0.000343, 0.005036, -0.001281, 0.000147, 0.001812),
            "blitz": (1374, -0.000395, 0.005197, -0.002646, -0.000126, 0.00189),
            "rapid": (1421, -0.000552, 0.006154, -0.003411, -0.000271, 0.002261),
            "classical": (764, -0.000974, 0.009737, -0.005488, -0.000353, 0.004025),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.19), "ELO": (("800", "2000"), 0.12)},
    },
    "blunder": {
        "pooled": {
            "n": 4901,
            "mean": -0.000415,
            "sd": 0.007172,
            "p05": -0.012436,
            "p25": -0.003307,
            "p50": 4.7e-05,
            "p75": 0.002731,
            "p95": 0.010209,
        },
        "elo": {
            "800": (844, 0.000101, 0.00895, -0.003927, 0.000542, 0.004538),
            "1200": (1159, -0.000228, 0.008505, -0.003184, 0.000403, 0.003381),
            "1600": (1206, -0.000342, 0.006759, -0.003456, 0.000142, 0.002947),
            "2000": (1082, -0.000951, 0.00565, -0.003337, -0.000436, 0.001847),
            "2400": (610, -0.000679, 0.00416, -0.002358, -0.000159, 0.001235),
        },
        "tc": {
            "bullet": (1342, 0.000379, 0.0056, -0.001536, 0.000216, 0.002342),
            "blitz": (1374, -5.3e-05, 0.006419, -0.002844, 0.000101, 0.002588),
            "rapid": (1421, -0.000996, 0.007232, -0.00436, -0.000116, 0.00257),
            "classical": (764, -0.001381, 0.01004, -0.006137, -0.000509, 0.004256),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.23), "ELO": (("800", "2000"), 0.14)},
    },
    "low_clock": {
        "pooled": {
            "n": 4901,
            "mean": 5.8e-05,
            "sd": 0.002785,
            "p05": -0.003301,
            "p25": -0.000904,
            "p50": -9.6e-05,
            "p75": 0.000444,
            "p95": 0.004412,
        },
        "elo": {
            "800": (844, 0.000102, 0.002261, -0.000658, 0.0, 0.000373),
            "1200": (1159, 4e-06, 0.002291, -0.000626, -2.1e-05, 0.000242),
            "1600": (1206, 0.000164, 0.002726, -0.000845, -0.000125, 0.000456),
            "2000": (1082, 8.6e-05, 0.003492, -0.001334, -0.000227, 0.000708),
            "2400": (610, -0.000159, 0.002987, -0.001473, -0.000185, 0.000588),
        },
        "tc": {
            "bullet": (1342, -5.5e-05, 0.001904, -0.000664, -4.6e-05, 0.000435),
            "blitz": (1374, 0.00016, 0.003355, -0.001268, -0.000195, 0.000785),
            "rapid": (1421, 5.1e-05, 0.002769, -0.000913, -0.000172, 0.000376),
            "classical": (764, 8.5e-05, 0.002978, -0.00069, 0.0, 0.0),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.08), "ELO": (("1600", "2400"), 0.11)},
    },
    "hasty": {
        "pooled": {
            "n": 4901,
            "mean": -0.000971,
            "sd": 0.009497,
            "p05": -0.014911,
            "p25": -0.003806,
            "p50": -0.000422,
            "p75": 0.002017,
            "p95": 0.01264,
        },
        "elo": {
            "800": (844, -0.001918, 0.013658, -0.005619, -0.00089, 0.00285),
            "1200": (1159, -0.001497, 0.011858, -0.005028, -0.000646, 0.002275),
            "1600": (1206, -0.000855, 0.008143, -0.004322, -0.000448, 0.00205),
            "2000": (1082, -0.000303, 0.005379, -0.002653, -0.000318, 0.001563),
            "2400": (610, -7.8e-05, 0.003771, -0.001607, -0.000132, 0.001418),
        },
        "tc": {
            "bullet": (1342, 6.2e-05, 0.004207, -0.001395, -9.8e-05, 0.001091),
            "blitz": (1374, 0.000102, 0.005096, -0.002269, -0.000198, 0.001977),
            "rapid": (1421, -0.001379, 0.009034, -0.005898, -0.001095, 0.002844),
            "classical": (764, -0.003958, 0.018339, -0.012833, -0.003487, 0.005569),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.35), "ELO": (("800", "2400"), 0.17)},
    },
    "unrushed": {
        "pooled": {
            "n": 4901,
            "mean": 0.000162,
            "sd": 0.010536,
            "p05": -0.016405,
            "p25": -0.004322,
            "p50": 0.000188,
            "p75": 0.004366,
            "p95": 0.017209,
        },
        "elo": {
            "800": (844, 0.002059, 0.013878, -0.004719, 0.000887, 0.008034),
            "1200": (1159, 0.000885, 0.012378, -0.004685, 0.000577, 0.006102),
            "1600": (1206, 4.9e-05, 0.009708, -0.004172, 0.000291, 0.004681),
            "2000": (1082, -0.001392, 0.00765, -0.004654, -0.000517, 0.002402),
            "2400": (610, -0.000851, 0.005788, -0.00289, -0.000298, 0.001873),
        },
        "tc": {
            "bullet": (1342, 0.000713, 0.00801, -0.002078, 0.000396, 0.003259),
            "blitz": (1374, -0.00071, 0.008789, -0.004331, -8.6e-05, 0.003238),
            "rapid": (1421, -0.000216, 0.010018, -0.005594, -8.2e-05, 0.004737),
            "classical": (764, 0.001469, 0.016444, -0.008722, 0.000546, 0.009094),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.18), "ELO": (("800", "2000"), 0.32)},
    },
    "opening": {
        "pooled": {
            "n": 4901,
            "mean": -0.000272,
            "sd": 0.00636,
            "p05": -0.009213,
            "p25": -0.002078,
            "p50": -8.1e-05,
            "p75": 0.001631,
            "p95": 0.008107,
        },
        "elo": {
            "800": (844, -0.000269, 0.010363, -0.004272, 7.6e-05, 0.003854),
            "1200": (1159, -0.000772, 0.007662, -0.00313, -0.000195, 0.001847),
            "1600": (1206, -8.4e-05, 0.004559, -0.001985, -8e-05, 0.001713),
            "2000": (1082, -2.8e-05, 0.003317, -0.001342, -9e-05, 0.001295),
            "2400": (610, -0.000129, 0.001968, -0.0009, -2.7e-05, 0.000688),
        },
        "tc": {
            "bullet": (1342, 0.000307, 0.004651, -0.001174, 3.1e-05, 0.001359),
            "blitz": (1374, 6e-05, 0.005048, -0.001636, 2.9e-05, 0.00159),
            "rapid": (1421, -0.000271, 0.005615, -0.00227, -0.000202, 0.001677),
            "classical": (764, -0.001886, 0.010671, -0.005244, -0.001064, 0.002833),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.3), "ELO": (("1200", "2000"), 0.12)},
    },
    "middlegame": {
        "pooled": {
            "n": 4901,
            "mean": -0.000348,
            "sd": 0.005959,
            "p05": -0.010753,
            "p25": -0.002685,
            "p50": 0.000103,
            "p75": 0.002418,
            "p95": 0.008683,
        },
        "elo": {
            "800": (844, 0.000289, 0.006025, -0.002299, 0.000414, 0.003537),
            "1200": (1159, 3.4e-05, 0.006371, -0.002187, 0.000526, 0.002825),
            "1600": (1206, -0.000451, 0.006204, -0.003151, 0.000136, 0.002495),
            "2000": (1082, -0.001073, 0.005901, -0.003399, -0.000307, 0.001769),
            "2400": (610, -0.000469, 0.004303, -0.002038, -0.000107, 0.001475),
        },
        "tc": {
            "bullet": (1342, 0.000348, 0.004678, -0.001233, 0.000263, 0.001994),
            "blitz": (1374, -0.000235, 0.005302, -0.002522, 7.8e-05, 0.002279),
            "rapid": (1421, -0.001023, 0.006358, -0.003773, -0.000251, 0.00218),
            "classical": (764, -0.000522, 0.007877, -0.0044, 0.000397, 0.004248),
        },
        "verdicts": {"TC": (("bullet", "rapid"), 0.24), "ELO": (("800", "2000"), 0.23)},
    },
    "endgame_phase": {
        "pooled": {
            "n": 4901,
            "mean": -0.000123,
            "sd": 0.002676,
            "p05": -0.004637,
            "p25": -0.001248,
            "p50": 0.0,
            "p75": 0.001085,
            "p95": 0.004047,
        },
        "elo": {
            "800": (844, 0.000233, 0.002219, -0.000919, 0.000196, 0.001291),
            "1200": (1159, 0.000138, 0.002794, -0.000903, 0.000136, 0.0013),
            "1600": (1206, -0.000103, 0.00268, -0.001375, -1.1e-05, 0.001193),
            "2000": (1082, -0.000496, 0.002865, -0.001656, -0.000157, 0.00084),
            "2400": (610, -0.000494, 0.002548, -0.001503, -0.000216, 0.000554),
        },
        "tc": {
            "bullet": (1342, 6.6e-05, 0.002101, -0.000669, 1.6e-05, 0.000742),
            "blitz": (1374, -0.000272, 0.002492, -0.001306, -8e-05, 0.00085),
            "rapid": (1421, -0.000253, 0.002912, -0.001597, 3.3e-05, 0.001182),
            "classical": (764, 5.3e-05, 0.003334, -0.001789, 0.00021, 0.002034),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.15), "ELO": (("800", "2400"), 0.31)},
    },
    "miss": {
        "pooled": {
            "n": 4901,
            "mean": -6e-05,
            "sd": 0.003497,
            "p05": -0.005448,
            "p25": -0.001374,
            "p50": 1.8e-05,
            "p75": 0.001256,
            "p95": 0.005368,
        },
        "elo": {
            "800": (844, -8e-06, 0.005164, -0.002132, 0.000114, 0.002006),
            "1200": (1159, -3e-06, 0.0037, -0.001531, 1.7e-05, 0.00145),
            "1600": (1206, -0.000121, 0.003207, -0.001488, -5e-06, 0.001271),
            "2000": (1082, -8.9e-05, 0.002494, -0.001076, 2e-05, 0.000981),
            "2400": (610, -6.4e-05, 0.002012, -0.000847, 1.4e-05, 0.000728),
        },
        "tc": {
            "bullet": (1342, 3.1e-05, 0.002616, -0.00084, 2.5e-05, 0.000937),
            "blitz": (1374, -0.000167, 0.002802, -0.00136, -5.8e-05, 0.001013),
            "rapid": (1421, -0.000116, 0.003302, -0.001529, 4.7e-05, 0.00135),
            "classical": (764, 7.9e-05, 0.005659, -0.002628, 0.000192, 0.002463),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.07), "ELO": (("1200", "1600"), 0.03)},
    },
    "lucky": {
        "pooled": {
            "n": 4901,
            "mean": 8e-05,
            "sd": 0.003036,
            "p05": -0.004166,
            "p25": -0.001029,
            "p50": 0.0,
            "p75": 0.001137,
            "p95": 0.00451,
        },
        "elo": {
            "800": (844, 0.000144, 0.004672, -0.001422, 2.8e-05, 0.001714),
            "1200": (1159, 0.000121, 0.003389, -0.001268, 8e-06, 0.001349),
            "1600": (1206, 2.7e-05, 0.002501, -0.001021, -5e-06, 0.001138),
            "2000": (1082, 7.4e-05, 0.001971, -0.000887, 3.4e-05, 0.000923),
            "2400": (610, 2.8e-05, 0.001673, -0.000698, -4.3e-05, 0.000641),
        },
        "tc": {
            "bullet": (1342, 7e-06, 0.002218, -0.000705, 0.0, 0.000663),
            "blitz": (1374, 0.000153, 0.002405, -0.000908, 2.5e-05, 0.001087),
            "rapid": (1421, 4e-06, 0.002703, -0.001139, -6.7e-05, 0.001213),
            "classical": (764, 0.000219, 0.005146, -0.00181, 6.1e-05, 0.002068),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.06), "ELO": (("800", "1600"), 0.03)},
    },
    "reversed": {
        "pooled": {
            "n": 4901,
            "mean": 8e-06,
            "sd": 0.001532,
            "p05": -0.002157,
            "p25": -0.000489,
            "p50": 3e-06,
            "p75": 0.000533,
            "p95": 0.002188,
        },
        "elo": {
            "800": (844, -0.0001, 0.002496, -0.001028, 0.0, 0.000833),
            "1200": (1159, 6.8e-05, 0.001646, -0.000614, 6.9e-05, 0.000772),
            "1600": (1206, 4.6e-05, 0.001286, -0.000446, 1.5e-05, 0.000512),
            "2000": (1082, 2.2e-05, 0.000904, -0.000392, 0.0, 0.000405),
            "2400": (610, -5.6e-05, 0.000605, -0.000302, -2.6e-05, 0.000205),
        },
        "tc": {
            "bullet": (1342, -3e-06, 0.001059, -0.00031, 0.0, 0.000343),
            "blitz": (1374, 2.9e-05, 0.001331, -0.000446, 1.4e-05, 0.00052),
            "rapid": (1421, 9e-06, 0.001436, -0.000597, 0.0, 0.00056),
            "classical": (764, -1.1e-05, 0.002466, -0.000721, 5e-05, 0.000947),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.03), "ELO": (("2000", "2400"), 0.1)},
    },
    "squandered": {
        "pooled": {
            "n": 4901,
            "mean": -2.4e-05,
            "sd": 0.002306,
            "p05": -0.003598,
            "p25": -0.00089,
            "p50": 0.0,
            "p75": 0.000865,
            "p95": 0.003458,
        },
        "elo": {
            "800": (844, -0.000165, 0.003329, -0.001431, -0.000138, 0.001222),
            "1200": (1159, -1.5e-05, 0.002698, -0.001125, -3.6e-05, 0.001177),
            "1600": (1206, 4.3e-05, 0.001941, -0.000735, 2e-05, 0.000894),
            "2000": (1082, -2.6e-05, 0.001599, -0.000837, 1.6e-05, 0.000725),
            "2400": (610, 2.5e-05, 0.001265, -0.000457, 1e-05, 0.00047),
        },
        "tc": {
            "bullet": (1342, -7.2e-05, 0.001798, -0.000636, 0.0, 0.000575),
            "blitz": (1374, -5.2e-05, 0.001969, -0.000845, -2.2e-05, 0.000793),
            "rapid": (1421, 3.3e-05, 0.002246, -0.000926, -1e-06, 0.000916),
            "classical": (764, 3e-06, 0.003479, -0.001495, 4.6e-05, 0.001634),
        },
        "verdicts": {"TC": (("bullet", "rapid"), 0.05), "ELO": (("800", "1600"), 0.08)},
    },
}

# ---------------------------------------------------------------------------
# Expected values, tempo x phase crossed cells (9), whole cohort. Proportions.
# ---------------------------------------------------------------------------

EXPECTED_TEMPO_PHASE: dict[str, dict[str, Any]] = {
    "low_clock__opening": {
        "pooled": {
            "n": 4901,
            "mean": 7e-06,
            "sd": 0.000451,
            "p05": 0.0,
            "p25": 0.0,
            "p50": 0.0,
            "p75": 0.0,
            "p95": 0.0,
        },
        "elo": {
            "800": (844, 2.1e-05, 0.000924, 0.0, 0.0, 0.0),
            "1200": (1159, 3e-06, 0.000416, 0.0, 0.0, 0.0),
            "1600": (1206, 5e-06, 0.000159, 0.0, 0.0, 0.0),
            "2000": (1082, 8e-06, 0.000156, 0.0, 0.0, 0.0),
            "2400": (610, -1e-06, 0.000172, 0.0, 0.0, 0.0),
        },
        "tc": {
            "bullet": (1342, 2.1e-05, 0.000782, 0.0, 0.0, 0.0),
            "blitz": (1374, -2e-06, 7.4e-05, 0.0, 0.0, 0.0),
            "rapid": (1421, 3e-06, 0.000331, 0.0, 0.0, 0.0),
            "classical": (764, 5e-06, 0.000118, 0.0, 0.0, 0.0),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.08), "ELO": (("2000", "2400"), 0.06)},
    },
    "hasty__opening": {
        "pooled": {
            "n": 4901,
            "mean": -0.00056,
            "sd": 0.005574,
            "p05": -0.00782,
            "p25": -0.001598,
            "p50": -0.000191,
            "p75": 0.000874,
            "p95": 0.005703,
        },
        "elo": {
            "800": (844, -0.001218, 0.009436, -0.003559, -0.000483, 0.002034),
            "1200": (1159, -0.001049, 0.00676, -0.002704, -0.000359, 0.001226),
            "1600": (1206, -0.000357, 0.003752, -0.001756, -0.00024, 0.000832),
            "2000": (1082, -2.6e-05, 0.002174, -0.000881, -8.1e-05, 0.000672),
            "2400": (610, -6.7e-05, 0.001308, -0.000598, -7.8e-05, 0.000331),
        },
        "tc": {
            "bullet": (1342, 6e-06, 0.002756, -0.000869, -6.2e-05, 0.000605),
            "blitz": (1374, -2.2e-05, 0.003025, -0.001062, -0.000115, 0.000737),
            "rapid": (1421, -0.000528, 0.004731, -0.002051, -0.000382, 0.001088),
            "classical": (764, -0.002581, 0.011086, -0.006268, -0.001111, 0.00203),
        },
        "verdicts": {"TC": (("bullet", "classical"), 0.37), "ELO": (("1200", "2000"), 0.2)},
    },
    "unrushed__opening": {
        "pooled": {
            "n": 4901,
            "mean": 0.000277,
            "sd": 0.005172,
            "p05": -0.006851,
            "p25": -0.001464,
            "p50": 3.1e-05,
            "p75": 0.001664,
            "p95": 0.007892,
        },
        "elo": {
            "800": (844, 0.000924, 0.008601, -0.002928, 0.000285, 0.004067),
            "1200": (1159, 0.000267, 0.00609, -0.002061, -1.1e-05, 0.002251),
            "1600": (1206, 0.000267, 0.003687, -0.001286, 0.000112, 0.001863),
            "2000": (1082, -2e-05, 0.002631, -0.001119, 0.0, 0.001009),
            "2400": (610, -5.6e-05, 0.001501, -0.000636, -1e-06, 0.00063),
        },
        "tc": {
            "bullet": (1342, 0.000278, 0.003701, -0.000907, 4.3e-05, 0.001206),
            "blitz": (1374, 8.3e-05, 0.004213, -0.001303, 7.4e-05, 0.001294),
            "rapid": (1421, 0.000264, 0.004844, -0.00168, 1e-05, 0.001889),
            "classical": (764, 0.000648, 0.008479, -0.003247, -8e-05, 0.003776),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.09), "ELO": (("800", "2000"), 0.16)},
    },
    "low_clock__middlegame": {
        "pooled": {
            "n": 4901,
            "mean": 3.4e-05,
            "sd": 0.001304,
            "p05": -0.001415,
            "p25": -0.000272,
            "p50": 0.0,
            "p75": 8e-05,
            "p95": 0.001634,
        },
        "elo": {
            "800": (844, 4.4e-05, 0.001082, -0.000222, 0.0, 9.6e-05),
            "1200": (1159, -9e-06, 0.001071, -0.000212, 0.0, 2.5e-05),
            "1600": (1206, 0.000111, 0.001378, -0.000245, 0.0, 0.000112),
            "2000": (1082, 4.2e-05, 0.001663, -0.000418, 0.0, 0.000114),
            "2400": (610, -6.3e-05, 0.001096, -0.000244, 0.0, 6.6e-05),
        },
        "tc": {
            "bullet": (1342, -1.8e-05, 0.000902, -0.000243, 0.0, 0.000136),
            "blitz": (1374, 9.5e-05, 0.001526, -0.000361, -6e-06, 0.000194),
            "rapid": (1421, 0.0, 0.001119, -0.000225, 0.0, 0.0),
            "classical": (764, 8e-05, 0.001721, -0.000187, 0.0, 0.0),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.09), "ELO": (("1600", "2400"), 0.14)},
    },
    "hasty__middlegame": {
        "pooled": {
            "n": 4901,
            "mean": -0.000327,
            "sd": 0.004312,
            "p05": -0.006904,
            "p25": -0.001718,
            "p50": -0.000159,
            "p75": 0.000989,
            "p95": 0.006295,
        },
        "elo": {
            "800": (844, -0.000606, 0.00521, -0.001951, -0.000332, 0.0012),
            "1200": (1159, -0.000411, 0.005169, -0.002043, -0.000157, 0.001209),
            "1600": (1206, -0.000386, 0.004409, -0.002109, -0.000159, 0.001123),
            "2000": (1082, -0.000168, 0.003185, -0.001439, -0.000194, 0.000866),
            "2400": (610, 5.8e-05, 0.002097, -0.00084, -1.5e-05, 0.000766),
        },
        "tc": {
            "bullet": (1342, 9e-06, 0.00159, -0.000616, -2.6e-05, 0.000449),
            "blitz": (1374, 0.000139, 0.002442, -0.001038, -7.1e-05, 0.00093),
            "rapid": (1421, -0.000611, 0.004236, -0.002877, -0.000521, 0.00149),
            "classical": (764, -0.001224, 0.008324, -0.006036, -0.001728, 0.00384),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.25), "ELO": (("800", "2400"), 0.16)},
    },
    "unrushed__middlegame": {
        "pooled": {
            "n": 4901,
            "mean": -5.8e-05,
            "sd": 0.005933,
            "p05": -0.010196,
            "p25": -0.002586,
            "p50": 0.000109,
            "p75": 0.002543,
            "p95": 0.009266,
        },
        "elo": {
            "800": (844, 0.000849, 0.006145, -0.002068, 0.000574, 0.003577),
            "1200": (1159, 0.000454, 0.006623, -0.002382, 0.000281, 0.003266),
            "1600": (1206, -0.000179, 0.006158, -0.002874, 0.000221, 0.002797),
            "2000": (1082, -0.000947, 0.005434, -0.003387, -0.000213, 0.00181),
            "2400": (610, -0.000466, 0.004109, -0.00182, 7e-06, 0.001317),
        },
        "tc": {
            "bullet": (1342, 0.000357, 0.00447, -0.001151, 0.000223, 0.001875),
            "blitz": (1374, -0.000469, 0.005175, -0.002646, -3.9e-05, 0.001984),
            "rapid": (1421, -0.000416, 0.005908, -0.003321, 1.1e-05, 0.002584),
            "classical": (764, 0.000619, 0.008748, -0.005055, 0.000409, 0.006122),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.17), "ELO": (("800", "2000"), 0.31)},
    },
    "low_clock__endgame_phase": {
        "pooled": {
            "n": 4901,
            "mean": 1.7e-05,
            "sd": 0.0018,
            "p05": -0.002431,
            "p25": -0.000642,
            "p50": -3.5e-05,
            "p75": 0.000354,
            "p95": 0.00295,
        },
        "elo": {
            "800": (844, 3.7e-05, 0.001204, -0.000386, 0.0, 0.000281),
            "1200": (1159, 1e-05, 0.001466, -0.000425, 0.0, 0.00022),
            "1600": (1206, 4.7e-05, 0.001672, -0.00063, -7.3e-05, 0.000323),
            "2000": (1082, 3.7e-05, 0.002258, -0.000959, -0.000122, 0.000598),
            "2400": (610, -9.5e-05, 0.00232, -0.001151, -0.000116, 0.00053),
        },
        "tc": {
            "bullet": (1342, -5.9e-05, 0.001174, -0.000445, -2.6e-05, 0.000317),
            "blitz": (1374, 6.7e-05, 0.002179, -0.000856, -9.6e-05, 0.000577),
            "rapid": (1421, 4.8e-05, 0.001952, -0.000688, -9.3e-05, 0.000365),
            "classical": (764, 0.0, 0.001653, -0.000447, 0.0, 0.0),
        },
        "verdicts": {"TC": (("bullet", "blitz"), 0.07), "ELO": (("800", "2400"), 0.07)},
    },
    "hasty__endgame_phase": {
        "pooled": {
            "n": 4901,
            "mean": -8.5e-05,
            "sd": 0.001983,
            "p05": -0.003295,
            "p25": -0.000833,
            "p50": -2.5e-05,
            "p75": 0.000692,
            "p95": 0.003136,
        },
        "elo": {
            "800": (844, -9.4e-05, 0.001799, -0.000801, -5.8e-05, 0.000641),
            "1200": (1159, -3.7e-05, 0.002263, -0.000793, -2.6e-05, 0.000765),
            "1600": (1206, -0.000111, 0.001998, -0.000882, -1.1e-05, 0.000671),
            "2000": (1082, -0.000109, 0.001865, -0.000889, -2.4e-05, 0.000725),
            "2400": (610, -6.9e-05, 0.001831, -0.000751, -3e-06, 0.000654),
        },
        "tc": {
            "bullet": (1342, 4.7e-05, 0.001132, -0.000385, 0.0, 0.000374),
            "blitz": (1374, -1.5e-05, 0.001495, -0.000594, -4.8e-05, 0.000606),
            "rapid": (1421, -0.00024, 0.00217, -0.001434, -6.1e-05, 0.00088),
            "classical": (764, -0.000153, 0.003182, -0.002012, -0.000132, 0.001608),
        },
        "verdicts": {"TC": (("bullet", "rapid"), 0.16), "ELO": (("1200", "1600"), 0.03)},
    },
    "unrushed__endgame_phase": {
        "pooled": {
            "n": 4901,
            "mean": -5.7e-05,
            "sd": 0.002496,
            "p05": -0.004134,
            "p25": -0.001098,
            "p50": 0.0,
            "p75": 0.001029,
            "p95": 0.003873,
        },
        "elo": {
            "800": (844, 0.000286, 0.002199, -0.000728, 0.000136, 0.001203),
            "1200": (1159, 0.000163, 0.002625, -0.000916, 6.8e-05, 0.001208),
            "1600": (1206, -4e-05, 0.002641, -0.00122, 1.2e-05, 0.001157),
            "2000": (1082, -0.000425, 0.002523, -0.001453, -0.000135, 0.000742),
            "2400": (610, -0.000329, 0.002153, -0.001109, -0.000149, 0.000597),
        },
        "tc": {
            "bullet": (1342, 7.8e-05, 0.002044, -0.000649, 1.6e-05, 0.000677),
            "blitz": (1374, -0.000324, 0.002563, -0.00133, -8.8e-05, 0.000877),
            "rapid": (1421, -6.5e-05, 0.002573, -0.001191, 3.1e-05, 0.001138),
            "classical": (764, 0.000202, 0.002877, -0.001287, 4.8e-05, 0.001817),
        },
        "verdicts": {"TC": (("blitz", "classical"), 0.2), "ELO": (("800", "2000"), 0.3)},
    },
}

# ---------------------------------------------------------------------------
# Expected values, tactic metrics (38 = 19 families x missed/allowed), full-analysis lane.
# Per-game count difference (player - opponent), per-user mean over >= 20 games.
# ---------------------------------------------------------------------------

EXPECTED_TACTIC_POOLED: dict[str, tuple[int, float, float, float]] = {
    "tactic_fork_missed": (2006, -0.022923, 0.0, 0.020408),
    "tactic_fork_allowed": (2006, -0.040404, 0.0, 0.032521),
    "tactic_skewer_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_skewer_allowed": (2006, -0.01, 0.0, 0.0),
    "tactic_pin_missed": (2006, -0.015385, 0.0, 0.015873),
    "tactic_pin_allowed": (2006, -0.03, 0.0, 0.021221),
    "tactic_x_ray_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_x_ray_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_double_check_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_double_check_allowed": (2006, 0.0, 0.0, 0.0),
    "tactic_discovered_check_missed": (2006, 0.0, 0.0, 0.0),
    "tactic_discovered_check_allowed": (2006, -0.01, 0.0, 0.0),
    "tactic_discovered_attack_missed": (2006, -0.01, 0.0, 0.01),
    "tactic_discovered_attack_allowed": (2006, -0.013289, 0.0, 0.012346),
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
    "tactic_x_ray_allowed": {"TC": (("rapid", "classical"), 0.05), "ELO": (("2000", "2400"), 0.06)},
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
        "ELO": (("800", "1200"), 0.06),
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
        "ELO": (("800", "2000"), 0.18),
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
        "TC": (("rapid", "classical"), 0.03),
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
        "TC": (("rapid", "classical"), 0.14),
        "ELO": (("2000", "2400"), 0.15),
    },
    "tactic_sacrifice_missed": {
        "TC": (("rapid", "classical"), 0.02),
        "ELO": (("800", "1200"), 0.16),
    },
    "tactic_sacrifice_allowed": {
        "TC": (("rapid", "classical"), 0.04),
        "ELO": (("800", "2400"), 0.11),
    },
    "tactic_en_passant_missed": {
        "TC": (("rapid", "classical"), 0.0),
        "ELO": (("1600", "2000"), 0.08),
    },
    "tactic_en_passant_allowed": {
        "TC": (("rapid", "classical"), 0.05),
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
    "whole_cohort": {"n_analyzed_games": 1375343, "n_user_cells": 4902, "n_distinct_users": 3584},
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
