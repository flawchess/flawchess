# FlawChess Benchmarks — 2026-12-10

- **DB**: benchmark (Docker on localhost:5433, flawchess_benchmark)
- **Benchmark DB dump**: https://drive.google.com/file/d/1JWGPIvjAPIXsRowOy4IaHcDwSngnjxcC/view?usp=sharing
- **Snapshot taken**: **§1 to §3 regenerated on 2026-12-10 (generator run 07:57 to 09:29 UTC, Phase 281 AC-12)** after the Phase 281 entry-eval move on this DB (DATA-GAPS #29/#30: 1,791,151 entry-only games shifted to the post-move convention, 29,730 lichess games fixed, second run 0 rows). Readers now take the eval of an entry position from the row before it, so lichess and fully analysed games read the eval of the entry position itself instead of the eval one move later; entry-only games read the same value as before. **Only the entry-eval sections move** (§2.1, §3.1.2, §3.1.3, §3.1.5, §3.2, §3.4); §3.1.1, §3.1.4, §3.1.6 and §3.3 are row-for-row identical to 2026-12-09 (the archived `benchmarks-2026-12-09.md` is the pre-move baseline). Largest shifts: MG-entry baseline +25.35 → +24.51 cp, per-TC conv/recov/parity band edges ≤0.8pp. Two verdict words change at the thresholds (§3.2.1 conversion ELO 0.49 → 0.502 keep, §3.2.2 parity ΔES TC 0.16 → 0.21 review); **no live constant changes**. §1's analysis-share tables moved by ≤0.1pp from lane progress (unrelated). **§5 was recomputed on 2026-12-09T18:29Z** (Phase 252) and is kept as it was (no §5 metric reads entry evals): the 12 flaw metrics and the 9 tempo x phase cells on the whole cohort (every eval'd game of a selected user, all four TCs, 1,375,343 games), the 38 tactic metrics on the Phase 212 full-analysis lane (classical + rapid, 138,104 games).
- **Population**: 4,697 users / 2,767,158 games / 190,934,222 positions (candidate pool: 9,523 selected-user rows)
- **Generator**: `scripts/gen_benchmarks.py --db benchmark` (deterministic; numeric tables spliced from `benchmarks-generated.md`, verdict words + recommendations authored here)
- **Cell anchoring**: 400-wide ELO buckets via the cohort user's **rating at game time** (`games.white_rating`/`games.black_rating`, sub-800 dropped) — NOT the frozen `benchmark_selected_users.rating_bucket`. **Methodology change (2026-05-19): rating-at-game-time bucketing.** `rating_bucket`/`median_elo` retained as longitudinal/trajectory columns only. `tc_bucket` from `benchmark_selected_users`; per-user TC restricted to selected `tc_bucket`.
- **Per-user history caveat**: each user contributes up to 1000 games per TC over a 36-month window at varying ratings, so a user spans 2–3 game-time ELO buckets; "ELO bucket effect" is a genuine rating-at-game-time effect. Any whole-career per-user scalar (e.g. composite Endgame Skill) is now per-bucket/trajectory, not one number.
- **Base filters**: `g.rated AND NOT g.is_computer_game`; `g.time_control_bucket::text = bsu.tc_bucket`; `benchmark_ingest_checkpoints.status = 'completed'` (mandatory canonical-CTE filter).
- **Equal-footing filter (universal — all subchapters)**: `abs(opp_rating − user_rating) ≤ 100`, both ratings NOT NULL. Live UI uses unfiltered games; the gap above the equal-footing baseline is the intended skill signal.
- **Conv/Parity/Recovery bucketing**: Stockfish eval at the first endgame ply (or first ply of each class span in 3.4.1). Mirrors `_classify_endgame_bucket` (`EVAL_ADVANTAGE_THRESHOLD = 100` cp; mate forces conv/recov; NULL → parity).
- **Eval coverage**: **100.00%** at endgame entry (1,538,582 / 1,538,585 endgame-reaching games have non-NULL eval).
- **Full-game analysis share (§1)**: **30.6%** of cohort games carry whole-game move-quality analysis from Lichess **or our full-analysis lane** (773,463 / 2,528,031; 22.3% Lichess-only on 2026-08-18). Strongly TC-dependent (bullet 14.6%, classical 64.7%). **The Lichess-analyzed subset is loss-tilted in every TC** (paired within-user score Δ on 2026-08-18: bullet −3.5pp, blitz −3.4pp, rapid −5.3pp, classical −13.5pp), so no outcome rate computed on it is a population rate. Diagnostic only: no zone, no collapse verdict.
- **Sparse-cell exclusion**: `(2400, classical)` (12 completed users, ~47 games, pool-exhausted) excluded from TC marginals, ELO marginals, pooled overall, and Cohen's d on both axes; kept in cell grids with `*` footnote.
- **Deleted calibration targets** (retracted Phase 87.4): `endgame_skill` and `section2_score_gap_skill` composites — §3.2.1 / §3.2.2 report distributions for completeness only, no band.
- **Verdict thresholds**: Cohen's d **< 0.2 collapse** / **0.2–0.5 review** / **≥ 0.5 keep separate** (per axis, independently).
- **§4 (Global Percentile CDF)**: separate deliverable, NOT part of this report — generator chapter is `REFERENCE`-only. See `app/services/global_percentile_cdf.py` / `reports/percentile/`.
- **§5 (Flaw-Delta and Tactic-Delta Zones)**: recomputed 2026-12-09T18:29Z (Phase 252, after the line repair, re-walk and the 2026-12-07 retag). Flaw metrics and tempo x phase cells: whole cohort, all four TCs (1,375,343 games, 4,902 user-cells, 3,584 distinct users, up to 1000 games per user per TC); each TC keeps its own flaw band (owner rule B, 2026-10-14), served as fitted on 2026-10-14 (not refreshed in Phase 252). Tactic metrics: full-analysis lane, classical + rapid (138,104 games, 2,006 user-cells); **the 9 viable tactic bands are refit on this run (owner decision 2026-12-09)**, the mate bands widen most; blitz and bullet tactics read the rapid band. Bands are noise-dominated on both bases (§5.15). Negative delta = fewer flaws than equally rated opponents. Nothing is Elo keyed.

---

## 1. Stratified Sample

_Population: 4,697 users / 2,767,158 games / 190,934,222 positions._

### Selection-pool coverage (`status='completed'` users per cell)

| ELO \ TC | bullet | blitz | rapid | classical |
|---:|---:|---:|---:|---:|
| 800 | 200 | 200 | 200 | 151 |
| 1200 | 200 | 200 | 200 | 200 |
| 1600 | 200 | 200 | 200 | 200 |
| 2000 | 200 | 200 | 200 | 200 |
| 2400 | 200 | 200 | 200 | 12* |

### Selection-pool status breakdown (audit trail)

| ELO \ TC | bullet C / S / F / U | blitz | rapid | classical |
|---|---|---|---|---|
| 800 | 200 / 14 / 2 / 284 | 200 / 18 / 3 / 279 | 200 / 47 / 10 / 243 | 151 / 340 / 9 / 0 |
| 1200 | 200 / 3 / 2 / 295 | 200 / 21 / 4 / 275 | 200 / 29 / 8 / 263 | 200 / 248 / 10 / 42 |
| 1600 | 200 / 3 / 1 / 296 | 200 / 5 / 8 / 287 | 200 / 30 / 11 / 259 | 200 / 156 / 16 / 128 |
| 2000 | 200 / 2 / 3 / 295 | 200 / 5 / 4 / 291 | 200 / 31 / 17 / 252 | 200 / 211 / 29 / 60 |
| 2400 | 200 / 4 / 14 / 282 | 200 / 4 / 16 / 280 | 200 / 52 / 23 / 225 | 12 / 8 / 3 / 0 |

### Eval coverage at endgame entry

| metric | value |
|---|---:|
| Endgame-reaching games (≥6 plies, `endgame_class IS NOT NULL`) | 1,538,585 |
| With non-NULL Stockfish eval at entry ply | 1,538,582 |
| Coverage | **100.00%** |

### Game-time cell sizes (post equal-footing filter)

| ELO \ TC | bullet | blitz | rapid | classical |
|---:|---:|---:|---:|---:|
| 800 | 268 / 114,933 | 260 / 115,661 | 317 / 95,792 | 222 / 11,609 |
| 1200 | 404 / 165,994 | 423 / 162,443 | 545 / 132,196 | 452 / 39,705 |
| 1600 | 363 / 165,589 | 419 / 164,380 | 502 / 134,570 | 423 / 48,763 |
| 2000 | 334 / 147,313 | 364 / 140,587 | 399 / 97,751 | 222 / 17,766 |
| 2400 | 240 / 113,012 | 223 / 89,885 | 208 / 31,627 | 10 / 47* |

`*` Sparse cell: pool-exhausted (12 completed / 23 candidate / 0 unattempted). Excluded from all marginals and Cohen's d. `(800, classical)` is also pool-limited (151) but stays in marginals. Every non-sparse game-time cell clears the ≥10-users floor comfortably. Eval coverage at endgame entry is above the 99% floor, no NULL-eval bias flag needed.


### Full-game analysis share

#### Share of games with whole-game analysis (cohort filter, no equal-footing)

| ELO \ TC | bullet | blitz | rapid | classical | **all TC** |
|---:|---:|---:|---:|---:|---:|
| 800 | 18.1% | 26.5% | 31.6% | 49.5% | **26.4%** |
| 1200 | 15.2% | 23.8% | 32.1% | 57.7% | **26.4%** |
| 1600 | 12.5% | 24.0% | 35.0% | 67.8% | **28.2%** |
| 2000 | 12.9% | 29.3% | 51.2% | 79.0% | **32.3%** |
| 2400 | 15.5% | 60.1% | 73.6% | 78.2%* | **42.5%** |
| **all ELO** | **14.6%** | **31.8%** | **41.5%** | **64.7%** | **30.6%** |

#### Analyzed / total games

| ELO \ TC | bullet | blitz | rapid | classical | **all TC** |
|---:|---:|---:|---:|---:|---:|
| 800 | 25,084 / 138,400 | 35,867 / 135,447 | 36,490 / 115,483 | 11,129 / 22,494 | **108,570 / 411,824** |
| 1200 | 28,013 / 184,122 | 43,226 / 181,336 | 47,737 / 148,778 | 31,341 / 54,337 | **150,317 / 568,573** |
| 1600 | 24,125 / 193,294 | 45,418 / 189,074 | 55,456 / 158,664 | 47,281 / 69,725 | **172,280 / 610,757** |
| 2000 | 24,511 / 190,624 | 53,792 / 183,668 | 70,171 / 136,965 | 28,329 / 35,864 | **176,803 / 547,121** |
| 2400 | 27,284 / 175,462 | 86,699 / 144,349 | 51,510 / 69,945 | 476 / 609* | **165,493 / 389,756** |
| **all ELO** | **129,017 / 881,902** | **265,002 / 833,874** | **261,364 / 629,835** | **118,080 / 182,420** | **773,463 / 2,528,031** |

#### Cohort vs equal-footing subset

| level | cohort share | equal-footing share | Δ |
|---|---:|---:|---:|
| TC = bullet | 14.6% | 15.4% | +0.7pp |
| TC = blitz | 31.8% | 31.5% | −0.3pp |
| TC = rapid | 41.5% | 41.3% | −0.2pp |
| TC = classical | 64.7% | 71.3% | +6.6pp |
| ELO = 800 | 26.4% | 28.1% | +1.7pp |
| ELO = 1200 | 26.4% | 26.9% | +0.5pp |
| ELO = 1600 | 28.2% | 28.4% | +0.2pp |
| ELO = 2000 | 32.3% | 32.3% | +0.0pp |
| ELO = 2400 | 42.5% | 43.7% | +1.2pp |
| **pooled** | 30.6% | 30.6% | +0.0pp |

**Changed meaning since 2026-08-18.** The predicate is `games.white_blunders IS NOT NULL` (the app's `Game.is_analyzed`). In August that was exactly Lichess analysis. Since then the Phase 212 full-analysis lane has analysed games of the cohort with our own engine (classical and rapid finished, blitz and bullet tranches running) and writes the same count columns, so these shares now count **either source** (30.6% of cohort games, against 22.3% Lichess-only in August): bullet 8.6% → 14.6%, blitz 22.9% → 31.8%, rapid 32.0% → 41.5%, classical 51.8% → 64.7%. On 2026-12-09 about 212,000 of the 830,000 rated human games with counts on this DB carry ours, not Lichess's (bullet 53,110, blitz 74,454, rapid 60,654, classical 23,588). The Lichess-only reading below, including the loss tilt of the analysed subset, is the 2026-08-18 analysis and was not recomputed; it describes Lichess analysis, not the lane.

### Lichess-only analysis share and loss tilt (2026-08-18, not recomputed)


What fraction of each cell's games carry **whole-game move-quality analysis** — Lichess's
server-side Stockfish pass (per-ply evals + per-color inaccuracy/mistake/blunder counts).
Distinct from the eval-coverage check above, which asks only whether the *first endgame ply*
has an eval and sits at ~100% because our own backfill fills it.

Definition: `games.white_blunders IS NOT NULL`, the same predicate as the app's
`Game.is_analyzed`. On this DB it is exactly Lichess analysis — all 641,855 flagged rows also
have `lichess_evals_at` set and none is engine-written. It agrees with the ≥90%-of-plies-have-an-eval
definition used by the ad-hoc coverage reports to within 0.05pp of cohort (563,226 vs 561,950
games before the sub-800 drop; 1,276 flagged games have sparser per-ply coverage, and zero
games clear 90% coverage without the flag).

Basis: the cohort filter alone (rated, human opponent, TC-anchored), **without** the
equal-footing filter — analysis availability is a property of the ingested data, not of an
analysis design. The equal-footing subset is shown below as a sensitivity check.

#### Share of games with whole-game analysis

| ELO \ TC | bullet | blitz | rapid | classical | **all TC** |
|---:|---:|---:|---:|---:|---:|
| 800 | 11.5% | 15.5% | 18.5% | 27.1% | **15.6%** |
| 1200 | 9.1% | 14.0% | 21.3% | 40.3% | **16.8%** |
| 1600 | 6.6% | 14.6% | 25.1% | 57.5% | **19.7%** |
| 2000 | 7.0% | 20.4% | 43.3% | 73.7% | **25.0%** |
| 2400 | 9.8% | 55.2% | 70.2% | 77.7%* | **37.4%** |
| **all ELO** | **8.6%** | **22.9%** | **32.0%** | **51.8%** | **22.3%** |

#### Analyzed / total games

| ELO \ TC | bullet | blitz | rapid | classical | **all TC** |
|---:|---:|---:|---:|---:|---:|
| 800 | 15,914 / 138,400 | 20,991 / 135,447 | 21,355 / 115,483 | 6,105 / 22,494 | **64,365 / 411,824** |
| 1200 | 16,774 / 184,122 | 25,380 / 181,336 | 31,735 / 148,778 | 21,913 / 54,337 | **95,802 / 568,573** |
| 1600 | 12,666 / 193,294 | 27,636 / 189,074 | 39,772 / 158,664 | 40,060 / 69,725 | **120,134 / 610,757** |
| 2000 | 13,284 / 190,624 | 37,527 / 183,668 | 59,357 / 136,965 | 26,427 / 35,864 | **136,595 / 547,121** |
| 2400 | 17,180 / 175,462 | 79,609 / 144,349 | 49,068 / 69,945 | 473 / 609* | **145,857 / 389,756** |
| **all ELO** | **75,818 / 881,902** | **191,143 / 833,874** | **201,287 / 629,835** | **94,505 / 182,420** | **562,753 / 2,528,031** |

`*` sparse cell — kept in the grids, excluded from every marginal and the pooled total.

#### Cohort vs equal-footing subset

| level | cohort share | equal-footing share | Δ |
|---|---:|---:|---:|
| TC = bullet | 8.6% | 7.9% | −0.7pp |
| TC = blitz | 22.9% | 20.5% | −2.4pp |
| TC = rapid | 32.0% | 29.1% | −2.9pp |
| TC = classical | 51.8% | 51.3% | −0.5pp |
| ELO = 800 | 15.6% | 15.0% | −0.6pp |
| ELO = 1200 | 16.8% | 16.0% | −0.9pp |
| ELO = 1600 | 19.7% | 18.2% | −1.5pp |
| ELO = 2000 | 25.0% | 22.4% | −2.6pp |
| ELO = 2400 | 37.4% | 35.3% | −2.1pp |
| **pooled** | 22.3% | 20.0% | −2.3pp |

#### Reading

**Time control is the dominant axis, not rating.** The TC marginal spans 6× (bullet 8.6% →
classical 51.8%); the ELO marginal spans 2.4× (15.6% → 37.4%), and most of that comes from two
cells. Anyone sizing an all-ply study on this DB should budget by TC first.

**The two axes interact, so the marginals mislead on their own.** Within bullet the rating
gradient is flat-to-inverted (11.5% at 800, bottoming at 6.6% at 1600, back to 9.8% at 2400) —
Lichess bullet games rarely get analyzed at any strength. Within classical it is steep and
monotone (27.1% → 77.7%). The pooled ELO gradient is therefore mostly a TC-mix effect plus the
2400 blitz/rapid cells (55.2% / 70.2%), which are the only fast-TC cells that clear half.

**Usable cells.** Above 50%: 2400 rapid (49,068 analyzed games), 2000 classical (26,427),
2400 blitz (79,609), 1600 classical (40,060). Bullet cells sit at 6.6–11.5% but still carry
12,666–17,180 analyzed games each off ~180k, so absolute volume is rarely the constraint.
`(2400, classical)` has 473 analyzed games and stays excluded from marginals.

**The analyzed subset is tilted toward the cohort user's losses in every time control.**
A share below 100% means someone chose these games, so the question is whether the chosen ones
differ in outcome. Two limits on how far this can be answered:

- **Requester attribution is not available.** Lichess attaches analysis to the *game*, not to a
  player — the export exposes only whether `%eval` annotations exist (`lichess_client.py`,
  `"evals": True`), and neither the API nor our schema records who asked for it. So "the loser
  requested it" is not something this data can confirm; only the association is measurable.
- **The pooled comparison is confounded and must not be used.** Users differ enormously in how
  much they analyze, so pooling compares partly different users. Paired within (user, TC) —
  restricted to users with ≥20 analyzed and ≥20 unanalyzed games — gives a different and in one
  case opposite answer. Score = win + ½ draw, from the cohort user's POV:

| TC | pooled Δ (confounded) | **paired Δ** | paired users | users scoring worse when analyzed |
|---|---:|---:|---:|---:|
| bullet | −0.4pp | **−3.5pp** | 959 | 62.4% |
| blitz | **+2.3pp** | **−3.4pp** | 922 | 66.8% |
| rapid | −0.8pp | **−5.3pp** | 923 | 65.8% |
| classical | −9.7pp | **−13.5pp** | 485 | 78.4% |

Blitz flips sign between the two estimators — a Simpson's paradox, and the reason the pooled
row is shown only as a warning. On the paired estimator the effect is **negative in all four
time controls**, and it is a majority-of-individuals effect, not a few outliers: 62–78% of users
score worse in their own analyzed games than in their own unanalyzed ones.

Reading: classical is the extreme (−13.5pp, and its 51.8% coverage means this tilt applies to
half the cell), but no TC is exempt — bullet's low 8.6% share does not make it a clean random
sample. The direction is consistent with cohort users requesting analysis after losses, which
Stage-1 selection would amplify (the pool requires ≥10 eval-bearing games, i.e. it selects
people who request analysis). But it is equally consistent with opponents requesting, or with
longer/sharper games being both more analysis-worthy and more often lost. **Treat the analyzed
subset as loss-tilted, and do not read any outcome-rate computed on it as a population rate.**

Two scope notes. The paired estimator excludes users at either coverage extreme (485 of the
classical cell's users qualify), so it describes users who analyze *some* of their games. And
§5's tactic zones (recomputed 2026-12-09) are built on the full-analysis lane instead: classical and rapid
games of `benchmark_selection` whose evals, PVs and tactic blobs were all computed by our engine (both the
lichess-analyzed and the never-analyzed arm are re-evaluated), capped at 100 games per user per TC. §5's flaw
zones use every eval'd cohort game (all four TCs, mixed eval provenance), so they include the analyzed
subset; their paired you-minus-opponent delta compares both players of the same game, which the loss tilt
above does not bias in an obvious direction, but it has not been checked separately.

**The equal-footing filter does not distort availability.** Every level moves by less than 3pp
and always in the same direction (analyzed games are marginally more often rating-mismatched).
The §2–§5 denominators need no coverage caveat beyond what is already in this chapter.

---

## 2. Openings

### 2.1 Middlegame-entry eval

#### Pass 1 — symmetric engine baseline (deduped to physical games)

| n_games | baseline_cp_white | median_white_pov | sd_white_pov |
|---:|---:|---:|---:|
| 2,505,882 | **+24.51** | +24.0 | 234.9 |

#### Pass 2 — centered per-(user, color) pooled distribution

##### Pooled centered distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 9,107 | +3.4 cp | 57.7 cp | −90 cp | −23 cp | +6 cp | +34 cp | +88 cp |

##### ELO marginal (centered)

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 1,538 | −1.2 | 87.2 | −145 | −46 | +7 | +56 | +125 |
| 1200 | 2,141 | +5.5 | 68.2 | −104 | −31 | +10 | +47 | +103 |
| 1600 | 2,290 | +4.6 | 48.6 | −76 | −21 | +6 | +33 | +77 |
| 2000 | 1,988 | +4.2 | 34.6 | −53 | −14 | +5 | +25 | +58 |
| 2400 | 1,150 | +1.8 | 26.7 | −45 | −13 | +3 | +18 | +44 |

##### TC marginal (centered)

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 2,674 | −2.6 | 71.3 | −125 | −31 | +4 | +37 | +95 |
| blitz | 2,665 | +2.6 | 44.9 | −75 | −19 | +4 | +27 | +73 |
| rapid | 2,628 | +8.1 | 49.3 | −75 | −17 | +9 | +34 | +87 |
| classical | 1,140 | +8.5 | 64.6 | −93 | −23 | +9 | +42 | +106 |

#### Collapse verdict

- **TC axis**: max |d| = **0.17** (bullet vs rapid)
- **ELO axis**: max |d| = **0.09** (800 vs 1200)

**Verdict:** TC max |d| = **0.17** (bullet vs rapid) → **collapse**. ELO max |d| = **0.09** (800 vs 1200) → **collapse**. Color collapse automatic by construction.

**Recommendations:**
- **Baseline**: Black baseline = −25 cp by construction. Live `EVAL_BASELINE_PAWNS_WHITE = 0.25` (+25 cp) matches the measured **+24.51 cp** within 0.5 cp (+25.35 before the Phase 281 move) → **keep**; `EVAL_BASELINE_PAWNS_BLACK = -0.25` is symmetric.
- **Neutral zone** (`openingStatsZones.ts` `EVAL_NEUTRAL_*_PAWNS = ±0.30`): pooled centered IQR `[−23, +34]` cp ≈ ±0.34 pawns → **keep ±0.30**. Both axes collapse; single global band justified.
- **Domain** (`EVAL_BULLET_DOMAIN_PAWNS = 1.5`): pooled `[p05, p95] = [−90, +88]` cp, well inside ±1.5 pawns → keep.


## 3. Endgames

### 3.1 Endgame Overall Performance

#### 3.1.1 Non-Endgame Score (per-user)

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,020 | 51.9% | 8.8% | 38.1% | 46.1% | 51.6% | 57.3% | 67.1% |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 697 | 51.9% | 7.5% | 40.4% | 46.8% | 51.8% | 56.6% | 64.3% |
| 1200 | 968 | 52.0% | 8.5% | 39.1% | 46.4% | 51.3% | 56.9% | 66.9% |
| 1600 | 1,016 | 51.4% | 9.2% | 37.5% | 45.3% | 51.2% | 56.8% | 67.7% |
| 2000 | 839 | 52.4% | 9.1% | 37.4% | 46.2% | 52.0% | 58.1% | 67.8% |
| 2400 | 500 | 52.2% | 9.4% | 36.0% | 46.4% | 52.1% | 58.0% | 67.5% |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,238 | 50.7% | 8.4% | 36.7% | 45.5% | 50.8% | 55.6% | 64.4% |
| blitz | 1,228 | 51.2% | 8.0% | 38.3% | 45.6% | 51.0% | 56.3% | 65.0% |
| rapid | 1,156 | 53.1% | 9.1% | 39.5% | 46.7% | 52.4% | 58.5% | 69.4% |
| classical | 398 | 54.8% | 9.9% | 39.3% | 48.4% | 54.5% | 61.9% | 70.3% |

#### Collapse verdict

- **TC axis**: max |d| = **0.46** (bullet vs classical)
- **ELO axis**: max |d| = **0.10** (1600 vs 2000)

**Verdict:** TC max |d| = **0.46** (bullet vs classical) → **review**. ELO max |d| = **0.10** → **collapse**.

**Recommendation:** pooled IQR `[46.1%, 57.3%]`. Shared `SCORE_BULLET_NEUTRAL_* = ±0.05` (→ [0.45, 0.55]) sits slightly low at the top edge. TC review is classical-driven (54.8% mean) but stays under 0.5 → **keep the shared band**; a dedicated non-EG module isn't warranted for a ~2pp top-edge drift.


---

#### 3.1.2 Endgame-entry eval (pawns)

##### Pass 1 — symmetric EG-entry baseline (deduped game-level)

| n_games | baseline_cp_white | median_white_pov | sd_white_pov |
|---:|---:|---:|---:|
| 1,606,844 | **+10.30** | +1.0 | 444.2 |

##### Pass 2 — pooled distribution (uncentered drives the live tile recommendation)

| variant | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **uncentered** | 8,320 | +9.0 cp | 119.3 cp | −185 | −57 | +9 | +78 | +199 |
| centered | 8,320 | +9.0 cp | 118.7 cp | −185 | −57 | +10 | +77 | +199 |

##### ELO marginal (centered)

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 1,354 | +0.2 | 163.6 | −263 | −102 | +0 | +101 | +271 |
| 1200 | 1,940 | +2.6 | 137.8 | −224 | −80 | +3 | +90 | +229 |
| 1600 | 2,099 | +14.9 | 109.3 | −163 | −54 | +16 | +82 | +192 |
| 2000 | 1,822 | +15.9 | 87.0 | −124 | −41 | +15 | +69 | +157 |
| 2400 | 1,105 | +8.1 | 67.1 | −95 | −35 | +6 | +49 | +119 |

##### TC marginal (centered)

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 2,564 | +0.5 | 144.5 | −243 | −81 | +3 | +83 | +235 |
| blitz | 2,518 | +12.0 | 99.6 | −148 | −46 | +11 | +72 | +174 |
| rapid | 2,399 | +17.0 | 104.3 | −152 | −43 | +14 | +78 | +192 |
| classical | 839 | +2.8 | 120.8 | −203 | −65 | +5 | +74 | +200 |

#### Collapse verdict

- **TC axis**: max |d| = **0.13** (bullet vs rapid)
- **ELO axis**: max |d| = **0.13** (800 vs 2000)

**Verdict:** TC max |d| = **0.13** → **collapse**. ELO max |d| = **0.13** → **collapse**.

**Recommendation:** uncentered IQR `[−57, +78]` cp = `[−0.57, +0.78]` pawns; live `entry_eval_pawns = ±0.60` (editorially tightened so the 0-centered tile actually paints) brackets the IQR → **keep ±0.60**. Domain `[p05, p95] = [−185, +199]` cp; live `ENDGAME_ENTRY_EVAL_DOMAIN_PAWNS = 2.25` covers it → keep. This subchapter reads the entry evals the lease-skip repair rewrote (DATA-GAPS #20, #28): pooled numbers move by at most 3 cp from the 2026-08-18 snapshot.


---

#### 3.1.3 Achievable Score (entry_xs)

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,616 | 50.9% | 8.0% | 38.0% | 46.2% | 50.9% | 55.7% | 64.0% |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 756 | 50.5% | 10.5% | 33.2% | 43.8% | 50.5% | 57.2% | 67.9% |
| 1200 | 1,068 | 50.6% | 9.2% | 36.1% | 44.8% | 50.6% | 56.6% | 65.8% |
| 1600 | 1,166 | 51.4% | 7.5% | 39.3% | 46.6% | 51.6% | 56.1% | 63.6% |
| 2000 | 1,028 | 51.3% | 6.1% | 41.4% | 47.4% | 51.3% | 55.1% | 61.2% |
| 2400 | 598 | 50.6% | 4.9% | 43.2% | 47.5% | 50.3% | 53.3% | 58.8% |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,350 | 50.4% | 9.4% | 35.1% | 44.7% | 50.3% | 56.2% | 65.9% |
| blitz | 1,353 | 51.0% | 6.8% | 40.3% | 47.0% | 51.1% | 55.1% | 61.9% |
| rapid | 1,334 | 51.4% | 7.2% | 39.7% | 46.9% | 51.2% | 55.8% | 63.5% |
| classical | 579 | 50.9% | 8.5% | 37.4% | 45.8% | 50.8% | 56.0% | 65.3% |

#### Collapse verdict

- **TC axis**: max |d| = **0.12** (bullet vs rapid)
- **ELO axis**: max |d| = **0.12** (1600 vs 2400)

**Verdict:** TC max |d| = **0.12** → **collapse**. ELO max |d| = **0.12** (1600 vs 2400) → **collapse**.

**Sanity check (game-time-bucketed):** 800 to 1600 sit at 50.5–51.4% mean (within ±1.5pp of 0.50, no monotone ramp), the equal-footing filter passes; 2000/2400 stay flat (51.3% / 50.6%). Pooled IQR `[46.2%, 55.7%]` ≈ [0.46, 0.56]; live `entry_expected_score = [0.45, 0.55]` within tolerance → **keep [0.45, 0.55]**.


---

#### 3.1.4 Endgame Score (per-user, EG-only)

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,616 | 51.4% | 8.7% | 38.3% | 46.1% | 51.0% | 56.5% | 66.5% |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 756 | 49.9% | 9.4% | 36.1% | 44.0% | 49.3% | 54.9% | 66.5% |
| 1200 | 1,068 | 50.2% | 9.0% | 36.4% | 44.5% | 49.6% | 55.3% | 65.3% |
| 1600 | 1,166 | 51.6% | 8.6% | 38.6% | 46.0% | 50.8% | 56.8% | 67.1% |
| 2000 | 1,028 | 52.9% | 8.3% | 41.1% | 47.3% | 52.5% | 57.7% | 67.5% |
| 2400 | 598 | 52.8% | 7.0% | 41.5% | 48.7% | 52.7% | 56.6% | 63.6% |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,350 | 50.6% | 7.6% | 39.0% | 46.0% | 50.0% | 54.7% | 63.3% |
| blitz | 1,353 | 51.7% | 8.2% | 39.5% | 46.2% | 51.6% | 56.5% | 66.0% |
| rapid | 1,334 | 52.3% | 9.0% | 38.5% | 46.6% | 51.9% | 57.4% | 68.0% |
| classical | 579 | 50.9% | 11.0% | 33.7% | 43.9% | 50.2% | 57.9% | 68.4% |

#### Collapse verdict

- **TC axis**: max |d| = **0.21** (bullet vs rapid)
- **ELO axis**: max |d| = **0.35** (800 vs 2400)

**Verdict:** TC max |d| = **0.21** (bullet vs rapid) → **review**. ELO max |d| = **0.35** (800 vs 2400) → **review**.

**Recommendation:** pooled IQR `[46.1%, 56.5%]`; live `endgame_score = [0.45, 0.55]`. The ELO sweep (49.3% → 52.7% p50, 3.4pp) is the known rating residual (D-01 confound), under the 0.5 keep threshold → **keep [0.45, 0.55]**; per-ELO stratification not yet warranted.


---

#### 3.1.5 Achievable Score Gap (paired actual − expected)

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,616 | +0.5pp | 8.2pp | −12.8pp | −3.8pp | +0.7pp | +5.1pp | +13.2pp |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 756 | −0.6pp | 9.3pp | −15.9pp | −5.8pp | −0.4pp | +4.4pp | +14.0pp |
| 1200 | 1,068 | −0.5pp | 8.6pp | −13.9pp | −4.7pp | −0.4pp | +4.3pp | +12.7pp |
| 1600 | 1,166 | +0.2pp | 7.9pp | −12.8pp | −3.8pp | +0.4pp | +4.7pp | +12.6pp |
| 2000 | 1,028 | +1.7pp | 7.7pp | −11.2pp | −2.9pp | +1.6pp | +6.0pp | +14.0pp |
| 2400 | 598 | +2.2pp | 7.0pp | −8.7pp | −2.1pp | +2.4pp | +6.5pp | +12.6pp |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,350 | +0.2pp | 11.0pp | −18.8pp | −6.1pp | +0.8pp | +7.2pp | +16.4pp |
| blitz | 1,353 | +0.7pp | 7.0pp | −11.2pp | −3.4pp | +1.0pp | +5.0pp | +11.5pp |
| rapid | 1,334 | +0.9pp | 6.3pp | −9.0pp | −2.8pp | +0.7pp | +4.5pp | +11.6pp |
| classical | 579 | +0.0pp | 6.7pp | −11.3pp | −4.1pp | +0.0pp | +4.0pp | +11.2pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.14** (rapid vs classical)
- **ELO axis**: max |d| = **0.34** (800 vs 2400)

**Verdict:** TC max |d| = **0.14** → **collapse**. ELO max |d| = **0.34** (800 vs 2400) → **review**.

**Recommendation:** pooled mean +0.5pp (within the ±1pp engine-alignment null, healthy). Pooled IQR `[−3.8pp, +5.1pp]`; live `achievable_score_gap = ±0.05` → **keep ±0.05**. ELO review (800 median −0.4pp → 2400 +2.4pp); per-ELO stratification deferred.


---

#### 3.1.6 Endgame Score Gap and Timeline

##### Pooled distribution (per-user `eg_score − non_eg_score`)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,020 | −1.0pp | 13.2pp | −21.8pp | −9.9pp | −1.0pp | +8.0pp | +20.7pp |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 697 | −2.4pp | 13.6pp | −23.7pp | −11.7pp | −3.0pp | +6.4pp | +20.9pp |
| 1200 | 968 | −1.7pp | 13.6pp | −22.4pp | −11.0pp | −2.1pp | +7.7pp | +21.1pp |
| 1600 | 1,016 | −0.3pp | 13.9pp | −22.0pp | −9.0pp | −0.3pp | +9.0pp | +22.1pp |
| 2000 | 839 | −0.4pp | 12.4pp | −20.4pp | −8.5pp | −0.4pp | +8.2pp | +19.9pp |
| 2400 | 500 | +0.3pp | 11.3pp | −18.9pp | −7.1pp | +0.6pp | +7.8pp | +18.0pp |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,238 | −0.4pp | 12.3pp | −19.1pp | −9.0pp | −1.2pp | +7.8pp | +21.6pp |
| blitz | 1,228 | +0.2pp | 12.5pp | −19.2pp | −8.4pp | +0.1pp | +8.5pp | +20.8pp |
| rapid | 1,156 | −1.4pp | 13.6pp | −24.2pp | −10.5pp | −1.0pp | +7.9pp | +19.8pp |
| classical | 398 | −4.8pp | 15.8pp | −31.0pp | −15.9pp | −4.7pp | +7.0pp | +20.0pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.37** (blitz vs classical)
- **ELO axis**: max |d| = **0.21** (800 vs 2400)

**Verdict:** TC max |d| = **0.37** (blitz vs classical) → **review**. ELO max |d| = **0.21** (800 vs 2400) → **review**.

**Recommendation:** pooled IQR `[−9.9pp, +8.0pp]`; live `score_gap = ±0.10`. **Keep ±0.10**: pooled median −1.0pp is under the 5pp re-centering guard. Classical drags the TC marginal (−4.8pp mean) but stays review.


### 3.2 Endgame Metrics and ELO

#### 3.2.1 Conversion / Parity / Recovery (+ retracted Endgame Skill)

##### Conversion (per-user)

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,615 | 70.9% | 10.8% | 52.6% | 64.8% | 71.4% | 77.5% | 87.5% |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 756 | 67.7% | 11.2% | 48.5% | 61.2% | 68.9% | 75.0% | 84.2% |
| 1200 | 1,067 | 69.9% | 11.0% | 51.0% | 63.6% | 71.1% | 76.8% | 85.7% |
| 1600 | 1,166 | 71.6% | 10.3% | 54.3% | 65.6% | 71.8% | 78.1% | 87.5% |
| 2000 | 1,028 | 72.5% | 10.5% | 53.8% | 66.7% | 72.6% | 79.4% | 89.1% |
| 2400 | 598 | 73.0% | 9.8% | 58.1% | 67.8% | 72.9% | 78.0% | 88.9% |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,349 | 65.2% | 10.6% | 48.0% | 58.9% | 65.5% | 71.8% | 81.2% |
| blitz | 1,353 | 71.6% | 9.0% | 57.3% | 66.7% | 71.8% | 76.8% | 85.1% |
| rapid | 1,334 | 74.3% | 9.4% | 59.4% | 69.1% | 74.4% | 79.7% | 89.4% |
| classical | 579 | 75.2% | 12.0% | 53.9% | 67.7% | 76.0% | 83.3% | 92.6% |

#### Collapse verdict

- **TC axis**: max |d| = **0.90** (bullet vs classical)
- **ELO axis**: max |d| = **0.50** (800 vs 2400)

##### Parity (per-user)

###### Parity

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,615 | 50.7% | 12.7% | 31.3% | 44.1% | 50.0% | 57.3% | 71.4% |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 756 | 49.5% | 16.9% | 23.1% | 40.0% | 50.0% | 58.7% | 75.2% |
| 1200 | 1,067 | 49.6% | 13.5% | 28.7% | 42.3% | 50.0% | 56.4% | 71.3% |
| 1600 | 1,166 | 50.6% | 11.8% | 32.0% | 44.0% | 50.0% | 56.9% | 70.8% |
| 2000 | 1,028 | 52.1% | 10.7% | 35.3% | 46.0% | 51.7% | 57.9% | 70.6% |
| 2400 | 598 | 52.2% | 9.2% | 38.3% | 47.0% | 51.8% | 57.3% | 67.1% |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,349 | 50.5% | 13.1% | 30.0% | 43.5% | 50.0% | 57.3% | 71.4% |
| blitz | 1,353 | 50.7% | 11.2% | 32.8% | 44.8% | 50.9% | 56.5% | 68.0% |
| rapid | 1,334 | 51.4% | 11.9% | 33.3% | 45.0% | 50.5% | 57.7% | 71.4% |
| classical | 579 | 49.6% | 16.2% | 25.0% | 40.0% | 50.0% | 58.3% | 75.0% |

#### Collapse verdict

- **TC axis**: max |d| = **0.13** (rapid vs classical)
- **ELO axis**: max |d| = **0.21** (1200 vs 2400)

##### Recovery (per-user)

###### Recovery

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,615 | 31.0% | 11.3% | 14.3% | 24.2% | 30.2% | 37.1% | 50.0% |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 756 | 31.4% | 11.2% | 15.8% | 24.0% | 30.4% | 37.5% | 50.0% |
| 1200 | 1,067 | 30.0% | 10.7% | 13.1% | 23.4% | 29.3% | 36.0% | 47.8% |
| 1600 | 1,166 | 30.5% | 11.3% | 14.3% | 23.4% | 30.0% | 36.7% | 50.0% |
| 2000 | 1,028 | 31.3% | 12.2% | 13.3% | 24.4% | 30.4% | 38.0% | 50.0% |
| 2400 | 598 | 32.8% | 10.5% | 18.2% | 26.7% | 31.7% | 37.5% | 50.0% |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,349 | 35.7% | 10.0% | 21.1% | 29.5% | 35.3% | 40.9% | 51.5% |
| blitz | 1,353 | 31.1% | 10.0% | 17.1% | 25.3% | 30.3% | 35.9% | 48.5% |
| rapid | 1,334 | 28.3% | 10.4% | 14.1% | 22.2% | 27.7% | 33.3% | 45.5% |
| classical | 579 | 26.1% | 14.3% | 7.1% | 18.2% | 24.0% | 31.9% | 50.0% |

#### Collapse verdict

- **TC axis**: max |d| = **0.84** (bullet vs classical)
- **ELO axis**: max |d| = **0.26** (1200 vs 2400)

##### Endgame Skill (per-user) — informational only (composite retracted Phase 87.4)

###### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,615 | 50.9% | 8.0% | 38.0% | 46.4% | 50.8% | 55.3% | 63.7% |

###### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 756 | 49.5% | 8.8% | 35.1% | 44.8% | 50.1% | 54.6% | 62.5% |
| 1200 | 1,067 | 49.8% | 7.8% | 36.9% | 45.3% | 49.7% | 54.0% | 62.6% |
| 1600 | 1,166 | 50.9% | 7.8% | 38.3% | 46.5% | 50.8% | 55.2% | 63.8% |
| 2000 | 1,028 | 51.9% | 8.0% | 39.2% | 47.4% | 51.6% | 56.5% | 65.0% |
| 2400 | 598 | 52.6% | 7.3% | 41.9% | 48.4% | 52.5% | 56.5% | 63.9% |

###### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,349 | 50.4% | 8.6% | 36.4% | 45.4% | 50.3% | 55.5% | 63.9% |
| blitz | 1,353 | 51.1% | 7.4% | 39.3% | 47.0% | 51.1% | 55.2% | 63.0% |
| rapid | 1,334 | 51.3% | 7.4% | 40.5% | 47.4% | 51.2% | 55.0% | 63.3% |
| classical | 579 | 50.3% | 9.2% | 35.6% | 44.9% | 50.0% | 55.3% | 64.8% |

**Verdicts:** Conversion TC **0.90** (bullet vs classical) → **keep separate**, ELO **0.50** (800 vs 2400, exactly 0.502) → **keep separate** (0.51 keep on 2026-08-18, 0.49 review on 2026-12-09; it sits on the threshold, and the word flips with noise). Parity TC **0.13** → **collapse**, ELO **0.21** (1200 vs 2400) → **review**. Recovery TC **0.84** (bullet vs classical) → **keep separate**, ELO **0.26** (1200 vs 2400) → **review**.

**Recommendations:** Conversion and Recovery both **keep separate on TC** (d ≈ 0.9). The live per-TC `TC_METRIC_BANDS` reproduce these per-TC IQRs within 1pp (largest gap 0.8pp, classical: conversion measured `[0.677, 0.833]` against live `[0.685, 0.833]`, recovery `[0.182, 0.319]` against `[0.174, 0.316]`) → **keep per-TC**. Parity collapses on TC; the live per-TC parity bands (near-identical bullet/blitz/rapid, classical wider) match → keep. Conversion's ELO axis reads 0.502, on the keep threshold (it has crossed it both ways across the last three snapshots); per-(TC×ELO) conversion stratification stays deferred, as it was at 0.51 on 2026-08-18. The Endgame Skill composite is informational only (retracted, no band).


---

#### 3.2.2 Section-2 ΔES Score Gap (per entry-eval bucket)

##### Conversion-bucket ΔES (per-user)

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,146 | −6.3pp | 9.6pp | −24.8pp | −11.1pp | −4.9pp | +0.2pp | +6.9pp |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 682 | −13.1pp | 9.8pp | −32.2pp | −17.6pp | −10.8pp | −6.6pp | −0.8pp |
| 1200 | 973 | −8.7pp | 9.3pp | −27.3pp | −12.8pp | −6.7pp | −2.6pp | +3.0pp |
| 1600 | 1,048 | −5.3pp | 8.6pp | −22.2pp | −10.0pp | −3.9pp | +0.6pp | +6.3pp |
| 2000 | 906 | −2.6pp | 8.4pp | −18.6pp | −6.8pp | −1.4pp | +3.3pp | +9.4pp |
| 2400 | 537 | −1.2pp | 6.7pp | −12.9pp | −5.5pp | −1.0pp | +3.6pp | +9.6pp |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,269 | −13.2pp | 10.3pp | −31.3pp | −19.7pp | −11.7pp | −5.7pp | +0.8pp |
| blitz | 1,257 | −4.6pp | 7.6pp | −17.5pp | −8.7pp | −4.2pp | +0.3pp | +6.5pp |
| rapid | 1,204 | −2.4pp | 6.9pp | −14.2pp | −6.3pp | −2.1pp | +2.1pp | +8.4pp |
| classical | 416 | −1.0pp | 7.4pp | −13.9pp | −5.4pp | +0.0pp | +3.9pp | +9.6pp |

#### Collapse verdict

- **TC axis**: max |d| = **1.27** (bullet vs classical)
- **ELO axis**: max |d| = **1.38** (800 vs 2400)


##### Parity-bucket ΔES (per-user)

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3,637 | +0.1pp | 6.6pp | −11.1pp | −3.8pp | +0.3pp | +4.2pp | +10.4pp |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 457 | −0.8pp | 7.6pp | −13.4pp | −5.7pp | −0.1pp | +4.6pp | +10.5pp |
| 1200 | 785 | −0.5pp | 6.9pp | −11.7pp | −4.5pp | −0.4pp | +3.6pp | +10.2pp |
| 1600 | 952 | −0.2pp | 6.6pp | −11.0pp | −4.2pp | −0.2pp | +3.6pp | +10.5pp |
| 2000 | 887 | +0.7pp | 6.1pp | −9.3pp | −2.8pp | +0.6pp | +4.5pp | +10.5pp |
| 2400 | 556 | +1.3pp | 5.5pp | −7.0pp | −2.1pp | +1.2pp | +4.6pp | +9.9pp |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,102 | −0.1pp | 6.9pp | −11.8pp | −3.9pp | +0.2pp | +4.4pp | +10.3pp |
| blitz | 1,168 | +0.3pp | 6.3pp | −10.2pp | −3.3pp | +0.3pp | +4.1pp | +10.2pp |
| rapid | 1,051 | +0.4pp | 6.5pp | −10.6pp | −3.6pp | +0.6pp | +4.5pp | +10.5pp |
| classical | 316 | −1.0pp | 6.6pp | −12.2pp | −5.0pp | −0.9pp | +2.9pp | +9.7pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.21** (rapid vs classical)
- **ELO axis**: max |d| = **0.32** (800 vs 2400)


##### Recovery-bucket ΔES (per-user)

##### Pooled distribution

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3,971 | +6.5pp | 8.0pp | −5.0pp | +1.1pp | +5.5pp | +11.0pp | +21.1pp |

##### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 669 | +11.4pp | 8.4pp | +0.6pp | +5.7pp | +9.8pp | +15.7pp | +27.8pp |
| 1200 | 938 | +7.8pp | 7.8pp | −2.7pp | +2.8pp | +6.6pp | +11.9pp | +23.0pp |
| 1600 | 988 | +5.3pp | 7.5pp | −4.8pp | +0.1pp | +3.8pp | +9.6pp | +19.3pp |
| 2000 | 853 | +4.3pp | 7.5pp | −7.0pp | −0.8pp | +3.6pp | +9.3pp | +17.5pp |
| 2400 | 523 | +4.0pp | 6.4pp | −5.8pp | −0.7pp | +3.9pp | +8.3pp | +14.9pp |

##### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,241 | +13.0pp | 8.1pp | +0.8pp | +7.5pp | +12.4pp | +17.7pp | +27.1pp |
| blitz | 1,217 | +5.3pp | 6.1pp | −4.0pp | +1.3pp | +4.9pp | +8.7pp | +15.9pp |
| rapid | 1,123 | +2.9pp | 5.6pp | −6.1pp | −0.9pp | +2.8pp | +6.3pp | +11.9pp |
| classical | 390 | +0.4pp | 5.6pp | −7.9pp | −3.7pp | +0.4pp | +3.9pp | +9.5pp |

#### Collapse verdict

- **TC axis**: max |d| = **1.67** (bullet vs classical)
- **ELO axis**: max |d| = **0.96** (800 vs 2400)

**Pooled:** Conv n=4,146 · mean −6.3pp · IQR `[−11.1, +0.2]`. Parity n=3,637 · mean +0.1pp · IQR `[−3.8, +4.2]`. Recovery n=3,971 · mean +6.5pp · IQR `[+1.1, +11.0]` (pp).

**Verdicts:** Conv ΔES TC **1.27** keep / ELO **1.38** keep · Parity ΔES TC **0.21** review (0.16 collapse before the move; review defaults to one zone) / ELO **0.32** review · Recovery ΔES TC **1.67** keep / ELO **0.96** keep.

**Sigmoid-bias check confirmed:** conv skews negative (−6.3pp, ceiling at 1.0), recov positive (+6.5pp, floor at 0.0), parity ~symmetric (+0.1pp). Off-zero bands correct. Live `score_gap_conv = [−0.11, 0.00]`, `score_gap_parity = ±0.04`, `score_gap_recov = [0.01, 0.11]` match the pooled IQRs → **keep all three** scalar bands; the per-TC gap bands in `TC_METRIC_BANDS` match the TC marginals within 0.4pp.


---

#### 3.2.3 Rate vs Score-Gap divergence (Conv & Recov cross-cut — derived)

Derived from the §3.2.1 raw rates and §3.2.2 ΔES gaps (no new query). Sweep =
first → last marginal mean in display order; d = max |Cohen's d| over the axis.

| Bucket | Raw rate ELO sweep | Raw ELO d | Raw rate TC sweep | Raw TC d | Gap ELO sweep | Gap ELO d | Gap TC sweep | Gap TC d |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Conversion | 67.7% → 73.0% | 0.50 | 65.2% → 75.2% | 0.90 | −13.1pp → −1.2pp | 1.38 | −13.2pp → −1.0pp | 1.27 |
| Recovery | 31.4% → 32.8% | 0.26 | 35.7% → 26.1% | 0.84 | +11.4pp → +4.0pp | 0.96 | +13.0pp → +0.4pp | 1.67 |

**Divergence (recovery, ELO axis):** raw recovery rate is ELO-flat (d=0.26 review) but the recovery **gap** re-exposes a strong ELO signal (d=0.96 keep): weak players over-perform the engine far more when recovering (+11.4pp) than strong players (+4.0pp); the flat raw rate hides it because engine expectation rises with the cohort. **Recommendation unchanged** (scalar pooled bands ship); recovery is the first candidate if per-(TC×ELO) Section-2 stratification is revisited.


### 3.3 Time Pressure

#### 3.3.1 Clock pressure at endgame entry (+ clock-gap-%)

##### Clock-diff % per-user mean

| slice | n | mean | p25 | p50 | p75 |
|---|---:|---:|---:|---:|---:|
| **POOLED** | 4,604 | −1.12% | −6.35% | −0.50% | +4.83% |
| 800 | 752 | −1.00% | −6.10% | −0.36% | +5.05% |
| 1200 | 1,067 | −1.28% | −6.83% | −0.47% | +5.20% |
| 1600 | 1,164 | −1.82% | −7.44% | −1.06% | +4.71% |
| 2000 | 1,025 | −0.86% | −6.18% | −0.56% | +4.49% |
| 2400 | 596 | −0.09% | −4.56% | −0.04% | +4.15% |
| bullet | 1,343 | −0.17% | −3.96% | −0.29% | +3.29% |
| blitz | 1,353 | −0.77% | −6.68% | −0.29% | +5.27% |
| rapid | 1,334 | −1.81% | −8.14% | −0.94% | +5.21% |
| classical | 574 | −2.60% | −11.29% | −1.21% | +8.19% |

#### Collapse verdict

- **TC axis**: max |d| = **0.24** (bullet vs classical)
- **ELO axis**: max |d| = **0.17** (1600 vs 2400)

##### Clock-gap fraction (per-user mean of `(user_clk − opp_clk) / base_clock`)

| slice | n | p25 | p50 | p75 |
|---|---:|---:|---:|---:|
| **POOLED** | 4,604 | −0.0635 | −0.0050 | +0.0483 |
| bullet | 1,343 | −0.0396 | −0.0029 | +0.0329 |
| blitz | 1,353 | −0.0668 | −0.0029 | +0.0527 |
| rapid | 1,334 | −0.0814 | −0.0094 | +0.0521 |
| classical | 574 | −0.1129 | −0.0121 | +0.0819 |

##### Net-timeout rate (pp; positive = more flag wins than losses)

| slice | n | mean | p25 | p50 | p75 |
|---|---:|---:|---:|---:|---:|
| **POOLED** | 4,604 | +0.45pp | −4.46pp | +1.13pp | +6.09pp |
| 800 | 752 | −0.93pp | −5.89pp | +0.00pp | +4.81pp |
| 1200 | 1,067 | −0.58pp | −4.49pp | +0.43pp | +4.45pp |
| 1600 | 1,164 | +0.30pp | −3.81pp | +1.01pp | +5.39pp |
| 2000 | 1,025 | +1.62pp | −4.26pp | +2.00pp | +8.54pp |
| 2400 | 596 | +2.33pp | −3.80pp | +2.85pp | +9.29pp |
| bullet | 1,343 | +0.45pp | −10.95pp | +0.53pp | +11.86pp |
| blitz | 1,353 | +0.85pp | −5.35pp | +2.07pp | +8.64pp |
| rapid | 1,334 | +0.27pp | −2.14pp | +1.53pp | +3.96pp |
| classical | 574 | −0.05pp | +0.00pp | +0.00pp | +1.80pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.09** (blitz vs classical)
- **ELO axis**: max |d| = **0.28** (800 vs 2400)

**Verdicts:** clock-diff% TC **0.24** review / ELO **0.17** collapse · net-timeout TC **0.09** collapse / ELO **0.28** review · clock-gap ELO collapse.

**Recommendations:**
- `NEUTRAL_PCT_THRESHOLD = ±5.0%`: pooled clock-diff IQR `[−6.35%, +4.83%]` → **keep ±5** (TC review under 0.5).
- `NEUTRAL_TIMEOUT_THRESHOLD = ±5.0pp`: pooled net-timeout IQR `[−4.46pp, +6.09pp]` → **keep ±5**.
- `clock_gap_pct = [−0.065, +0.047]`: pooled IQR `[−0.0635, +0.0483]` → matches within 0.2pp; **keep**.


---

#### 3.3.2 Time pressure vs performance curve

##### Pooled curve (10 time-buckets, 0–9 = 0–100% clock remaining)

| tb | n_games | pooled score |
|---:|---:|---:|
| 0 | 74,569 | 31.0% |
| 1 | 97,328 | 41.8% |
| 2 | 106,008 | 49.0% |
| 3 | 125,531 | 52.2% |
| 4 | 140,322 | 54.0% |
| 5 | 150,007 | 54.7% |
| 6 | 148,644 | 54.3% |
| 7 | 128,236 | 53.7% |
| 8 | 84,609 | 52.7% |
| 9 | 52,117 | 51.5% |

##### TC marginal (per time-bucket score)

| tb | bullet | blitz | rapid | classical |
|---:|---:|---:|---:|---:|
| 0 | 25.6% | 34.2% | 34.7% | 42.5% |
| 1 | 39.7% | 44.0% | 44.0% | 47.4% |
| 2 | 49.3% | 49.3% | 47.5% | 47.6% |
| 3 | 53.2% | 51.7% | 50.2% | 48.6% |
| 4 | 55.2% | 53.6% | 52.6% | 49.2% |
| 5 | 56.3% | 54.6% | 52.7% | 49.6% |
| 6 | 56.5% | 54.3% | 52.4% | 50.7% |
| 7 | 55.8% | 54.2% | 52.3% | 50.6% |
| 8 | 54.3% | 53.6% | 52.1% | 50.3% |
| 9 | 50.3% | 52.6% | 52.3% | 50.6% |

##### ELO marginal (per time-bucket score)

| tb | 800 | 1200 | 1600 | 2000 | 2400 |
|---:|---:|---:|---:|---:|---:|
| 0 | 26.8% | 28.5% | 31.1% | 33.8% | 33.7% |
| 1 | 39.4% | 40.0% | 40.8% | 43.4% | 44.9% |
| 2 | 48.5% | 47.7% | 48.6% | 49.5% | 50.5% |
| 3 | 52.4% | 51.4% | 51.9% | 52.4% | 52.9% |
| 4 | 53.8% | 53.4% | 53.5% | 54.3% | 55.2% |
| 5 | 53.8% | 53.9% | 53.9% | 55.7% | 56.4% |
| 6 | 52.9% | 53.3% | 53.7% | 55.8% | 56.3% |
| 7 | 52.1% | 52.6% | 53.3% | 55.1% | 56.7% |
| 8 | 51.2% | 51.7% | 52.5% | 54.4% | 56.0% |
| 9 | 50.6% | 50.4% | 52.5% | 53.0% | 56.2% |

##### Collapse verdict (per time-bucket, max |d| on per-game score)

| tb | TC max |d| | ELO max |d| |
|---:|---:|---:|
| 0 | 0.39 (bullet vs classical) | 0.16 (800 vs 2000) |
| 1 | 0.16 (bullet vs classical) | 0.11 (800 vs 2400) |
| 2 | 0.04 (blitz vs rapid) | 0.06 (1200 vs 2400) |
| 3 | 0.10 (bullet vs classical) | 0.03 (1200 vs 2400) |
| 4 | 0.12 (bullet vs classical) | 0.04 (1200 vs 2400) |
| 5 | 0.14 (bullet vs classical) | 0.06 (800 vs 2400) |
| 6 | 0.12 (bullet vs classical) | 0.07 (800 vs 2400) |
| 7 | 0.11 (bullet vs classical) | 0.10 (800 vs 2400) |
| 8 | 0.08 (bullet vs classical) | 0.10 (800 vs 2400) |
| 9 | 0.05 (bullet vs blitz) | 0.12 (1200 vs 2400) |

**Recommendation:** universal "pressure crushes score" shape (31.0% at 0–10% clock → 54.7% peak at mid-clock). Only **time-bucket 0 shows a TC effect** (0.39 review; classical 42.5% vs bullet 25.6%) → **stratify the TC overlay at extreme pressure only**, pool elsewhere. ELO collapses across all buckets.


---

#### 3.3.3 Chess score per pressure bin (per-(TC × quintile))

##### Per-(TC × quintile) p25/p50/p75 and delta bands (ELO pooled)

| TC | Q | n_users | p25 | p50 | p75 | delta IQR | band Δ (cap 0.06) |
|---|---:|---:|---:|---:|---:|---:|---:|
| bullet | 0 | 1,304 | 0.275 | 0.343 | 0.419 | (−0.069, +0.076) | (−0.060, +0.060) |
| bullet | 1 | 1,362 | 0.463 | 0.516 | 0.579 | (−0.053, +0.063) | (−0.053, +0.060) |
| bullet | 2 | 1,356 | 0.507 | 0.562 | 0.619 | (−0.055, +0.057) | (−0.055, +0.057) |
| bullet | 3 | 1,274 | 0.500 | 0.569 | 0.633 | (−0.069, +0.065) | (−0.060, +0.060) |
| bullet | 4 | 679 | 0.449 | 0.543 | 0.643 | (−0.094, +0.100) | (−0.060, +0.060) |
| blitz | 0 | 1,218 | 0.307 | 0.389 | 0.476 | (−0.082, +0.087) | (−0.060, +0.060) |
| blitz | 1 | 1,296 | 0.450 | 0.511 | 0.586 | (−0.061, +0.075) | (−0.060, +0.060) |
| blitz | 2 | 1,341 | 0.491 | 0.548 | 0.615 | (−0.057, +0.067) | (−0.057, +0.060) |
| blitz | 3 | 1,340 | 0.492 | 0.553 | 0.619 | (−0.061, +0.066) | (−0.060, +0.060) |
| blitz | 4 | 1,057 | 0.455 | 0.544 | 0.625 | (−0.090, +0.081) | (−0.060, +0.060) |
| rapid | 0 | 830 | 0.297 | 0.400 | 0.500 | (−0.103, +0.100) | (−0.060, +0.060) |
| rapid | 1 | 1,110 | 0.417 | 0.500 | 0.583 | (−0.083, +0.083) | (−0.060, +0.060) |
| rapid | 2 | 1,297 | 0.460 | 0.539 | 0.620 | (−0.078, +0.082) | (−0.060, +0.060) |
| rapid | 3 | 1,358 | 0.472 | 0.540 | 0.614 | (−0.068, +0.074) | (−0.060, +0.060) |
| rapid | 4 | 1,158 | 0.457 | 0.529 | 0.615 | (−0.073, +0.086) | (−0.060, +0.060) |
| classical | 0 | 187 | 0.340 | 0.433 | 0.571 | (−0.093, +0.138) | (−0.060, +0.060) |
| classical | 1 | 263 | 0.400 | 0.500 | 0.583 | (−0.100, +0.083) | (−0.060, +0.060) |
| classical | 2 | 357 | 0.400 | 0.500 | 0.605 | (−0.100, +0.105) | (−0.060, +0.060) |
| classical | 3 | 489 | 0.400 | 0.500 | 0.611 | (−0.100, +0.111) | (−0.060, +0.060) |
| classical | 4 | 727 | 0.420 | 0.506 | 0.615 | (−0.086, +0.109) | (−0.060, +0.060) |

##### Collapse verdict (per quintile, deterministic per-user Cohen's d)

| Q | TC max |d| | ELO max |d| |
|---:|---:|---:|
| 0 | 0.75 (bullet vs classical) | 0.56 (800 vs 2400) |
| 1 | 0.32 (bullet vs classical) | 0.15 (1200 vs 2400) |
| 2 | 0.46 (bullet vs classical) | 0.25 (1200 vs 2400) |
| 3 | 0.40 (bullet vs classical) | 0.34 (1200 vs 2000) |
| 4 | 0.19 (bullet vs classical) | 0.31 (800 vs 2400) |

**Recommendation:** Q0 is the strongest stratifier on **both** axes (TC 0.75, ELO 0.56, both keep). The live `PRESSURE_BIN_SCORE_NEUTRAL_ZONES` already ships per-(TC × quintile) bands with the ±0.06 editorial cap; the regenerated p25/p50/p75 (e.g. bullet-Q0 `0.275/0.343/0.419`) reproduce the committed bands within rounding → **keep per-(TC×Q)**. The cap activates in the extreme quintiles, as documented.


### 3.4 Endgame Type Breakdown

#### 3.4.1 Per-class score / conversion / recovery

##### Pooled-by-class summary (sparse cell excluded)

| class | games | users | pooled score | pooled conv | conv_n | pooled recov | recov_n |
|---|---:|---:|---:|---:|---:|---:|---:|
| rook | 187,177 | 3,655 | 50.7% | 71.1% | 64,188 | 29.9% | 61,979 |
| minor_piece | 139,393 | 3,611 | 50.9% | 69.3% | 47,529 | 32.6% | 46,253 |
| pawn | 74,055 | 3,487 | 50.8% | 73.8% | 28,664 | 27.6% | 27,703 |
| queen | 68,196 | 3,495 | 50.8% | 77.5% | 28,424 | 23.5% | 27,385 |
| mixed | 1,060,245 | 3,735 | 50.6% | 69.5% | 407,871 | 31.2% | 399,844 |
| pawnless | 11,690 | 2,723 | 50.8% | 79.3% | 5,058 | 19.5% | 4,716 |

##### Per-class chess-score IQR (per-user, ≥10 games/user/class)

| class | n_users | mean | p10 | p25 | p50 | p75 | p90 |
|---|---:|---:|---:|---:|---:|---:|---:|
| rook | 3,075 | 50.5% | 37.4% | 43.9% | 50.0% | 57.1% | 63.9% |
| minor_piece | 2,841 | 50.4% | 35.1% | 43.0% | 50.8% | 57.8% | 64.8% |
| pawn | 2,353 | 50.2% | 33.3% | 41.9% | 50.0% | 58.6% | 66.4% |
| queen | 2,303 | 51.8% | 32.2% | 41.2% | 52.1% | 62.5% | 70.8% |
| mixed | 3,599 | 51.4% | 41.8% | 46.2% | 51.0% | 56.0% | 61.5% |
| pawnless | 243 | 44.6% | 21.1% | 30.0% | 41.7% | 58.6% | 68.6% |

##### Per-class conversion — TC marginal (per-user, ≥10 bucket-games/user, sparse excluded)

| class | bullet | blitz | rapid | classical |
|---|---|---|---|---|
| rook | 65.0% (57–75, n835) | 73.3% (67–81, n800) | 75.8% (69–84, n598) | 79.1% (73–86, n109) |
| minor_piece | 61.5% (52–73, n702) | 71.2% (64–80, n698) | 75.4% (69–83, n464) | 81.2% (74–88, n85) |
| pawn | 66.9% (56–80, n473) | 76.7% (69–87, n423) | 81.8% (75–91, n258) | 85.8% (80–91, n47) |
| queen | 74.0% (64–83, n513) | 78.9% (70–89, n435) | 82.5% (75–92, n267) | 91.5% (88–100, n30) |
| mixed | 65.6% (60–72, n990) | 71.7% (68–76, n985) | 74.6% (70–79, n961) | 76.1% (70–83, n476) |

##### Per-class recovery — TC marginal

| class | bullet | blitz | rapid | classical |
|---|---|---|---|---|
| rook | 34.4% (27–43, n770) | 28.9% (20–37, n738) | 23.9% (17–31, n534) | 20.1% (13–27, n109) |
| minor_piece | 39.9% (29–50, n656) | 30.9% (21–40, n657) | 25.4% (17–33, n417) | 20.0% (11–25, n88) |
| pawn | 35.6% (25–46, n440) | 25.9% (17–36, n381) | 19.7% (10–29, n264) | 16.9% (9–22, n44) |
| queen | 27.8% (19–36, n417) | 23.6% (14–31, n349) | 18.0% (8–25, n215) | 7.5% (0–9, n35) |
| mixed | 35.3% (30–40, n989) | 30.3% (26–35, n977) | 27.7% (23–32, n927) | 25.0% (18–30, n435) |

##### Per-class conversion — ELO marginal (per-user, ≥10 bucket-games/user, pooling TC)

| class | 800 | 1200 | 1600 | 2000 | 2400 |
|---|---|---|---|---|---|
| rook | 67.8% (342) | 71.1% (568) | 72.3% (598) | 70.8% (512) | 71.8% (352) |
| minor_piece | 64.0% (154) | 68.1% (372) | 70.4% (509) | 69.4% (482) | 69.2% (356) |
| pawn | 72.4% (50) | 73.8% (200) | 76.3% (330) | 72.7% (254) | 72.9% (199) |
| queen | 78.9% (113) | 80.4% (223) | 77.8% (282) | 76.3% (254) | 77.1% (216) |
| mixed | 68.1% (741) | 70.3% (1046) | 71.6% (1128) | 72.4% (958) | 73.0% (559) |

##### Per-class recovery — ELO marginal

| class | 800 | 1200 | 1600 | 2000 | 2400 |
|---|---|---|---|---|---|
| rook | 30.2% (321) | 27.7% (534) | 28.5% (550) | 30.1% (457) | 30.7% (314) |
| minor_piece | 35.8% (168) | 31.1% (356) | 30.9% (470) | 33.6% (443) | 34.0% (313) |
| pawn | 36.6% (59) | 27.8% (215) | 25.7% (289) | 27.8% (264) | 30.7% (169) |
| queen | 25.6% (116) | 21.2% (201) | 23.6% (228) | 24.6% (201) | 25.3% (179) |
| mixed | 31.3% (724) | 29.5% (1010) | 29.8% (1061) | 30.9% (906) | 31.7% (547) |

##### Collapse verdict — TC and ELO axes (per-user Cohen's d; LLM applies the threshold word)

| class | conv TC d | conv ELO d | recov TC d | recov ELO d |
|---|---:|---:|---:|---:|
| rook | 1.15 | 0.33 | 1.29 | 0.23 |
| minor_piece | 1.55 | 0.42 | 1.49 | 0.31 |
| pawn | 1.39 | 0.25 | 1.36 | 0.70 |
| queen | 1.40 | 0.31 | 1.67 | 0.31 |
| mixed | 1.19 | 0.49 | 1.20 | 0.23 |

**Verdicts (per class):** conversion and recovery TC d 1.15–1.67 → **keep separate** for every class. ELO: pawn recovery **0.70** keep; minor-piece conversion 0.42, mixed conversion 0.49 and the rest 0.23–0.33 → review.

**Recommendations:**
- **Score is flat across class** (pooled scores 50.6–50.9% for every class) → **keep the global `SCORE_BULLET_NEUTRAL_* = ±0.05`** for the per-class score bullet (queen's wider IQR is the only outlier but stays near-symmetric).
- **Conversion & recovery keep separate on TC for every class.** Live `PER_CLASS_GAUGE_ZONES` are TC-agnostic, so they mispaint by TC. **Flag: stratify `PER_CLASS_GAUGE_ZONES` → per-(class × TC)**, scoped to whether the Endgame Type cards expose a TC filter (same standing flag as prior snapshots).
- Pawn-recovery ELO keep (0.70) is the only per-class ELO signal above threshold.


---

#### 3.4.2 Per-span ΔES Score Gap by endgame type

##### Per-class pooled distribution (per-user `mean(gap_span)`, sparse cell excluded)

| class | n_users | mean | p25 | p50 | p75 |
|---|---:|---:|---:|---:|---:|
| rook | 2,841 | −0.4pp | −5.1pp | +0.0pp | +4.8pp |
| minor_piece | 2,332 | +0.3pp | −4.8pp | +0.4pp | +5.7pp |
| pawn | 1,417 | +0.4pp | −3.9pp | +0.6pp | +5.0pp |
| queen | 1,307 | +0.4pp | −4.3pp | +0.5pp | +5.3pp |
| mixed | 4,587 | +0.3pp | −3.1pp | +0.5pp | +3.8pp |
| pawnless | 12 | +0.7pp | −2.4pp | +0.3pp | +3.9pp |

##### Per-class ELO marginal (mean per cell + collapse d)

| class | 800 | 1200 | 1600 | 2000 | 2400 | ELO d |
|---|---:|---:|---:|---:|---:|---:|
| rook | −1.0pp | −0.7pp | −0.6pp | +0.1pp | +0.5pp | 0.17 |
| minor_piece | −0.8pp | −0.6pp | −0.1pp | +0.7pp | +1.7pp | 0.30 |
| pawn | +0.1pp | +0.1pp | +0.4pp | +0.4pp | +1.0pp | 0.14 |
| queen | +1.4pp | +0.1pp | +0.4pp | +0.2pp | +0.2pp | 0.18 |
| mixed | −0.4pp | −0.4pp | +0.0pp | +1.1pp | +1.6pp | 0.31 |

##### Per-class TC marginal (mean per cell + collapse d)

| class | bullet | blitz | rapid | classical | TC d |
|---|---:|---:|---:|---:|---:|
| rook | −0.7pp | −0.1pp | −0.2pp | −0.7pp | 0.09 |
| minor_piece | +0.0pp | +0.6pp | +0.3pp | −0.2pp | 0.10 |
| pawn | +0.6pp | +0.5pp | +0.1pp | +0.8pp | 0.13 |
| queen | +0.7pp | +0.2pp | +0.2pp | −0.8pp | 0.19 |
| mixed | +0.1pp | +0.5pp | +0.5pp | −0.3pp | 0.16 |

**Verdicts (per class):** TC d 0.09–0.19 → **all collapse**. ELO d 0.14–0.31 → collapse/review (minor_piece 0.30, mixed 0.31 highest, both review).

**Recommendation:** per-class IQRs near-symmetric around 0, widths 6.9pp (mixed) → 10.5pp (minor_piece). Live per-class `achievable_score_gap` bands (rook ±0.05, minor_piece [−0.04, +0.06], pawn/queen [−0.04, +0.05], mixed [−0.03, +0.04]) match within ~1pp → **keep per-class bands**; the global default `endgame_type_achievable_score_gap = ±0.04` stays valid.


---

#### 3.4.3 Endgame Type Score vs Score Gap — agreement / redundancy

##### Per-class summary (classes clearing the ≥30 joined-user floor; IQR-derived zones)

| class | n_users | Pearson r | sign_agree | strict zone-agree | strong disagree | score SD | gap SD |
|---|---:|---:|---:|---:|---:|---:|---:|
| mixed | 5,274 | +0.107 | 46.5% | 42.4% | 9.0% | 0.149 | 0.049 |

##### Independence baselines (per metric, 25/50/25 red/neutral/green under IQR zones)

- Strict zone-agreement under independence (r=0): 37.5%
- Strong disagreement under independence (r=0): 12.5%

---

## 5. Flaw-Delta Zones

> **Basis, flaw metrics (5.1 to 5.12) and tempo x phase cells (5.16)**: the whole
> cohort, every eval'd game (`evals_completed_at`) of a selected user in all four TCs,
> up to 1000 games per user per TC. Severity and context tags are game_flaws columns set
> at classification, so every eval'd game carries them. Eval provenance is mixed
> (Lichess-imported and our engine), disclosed, not excluded (Phase 212 D-06).
>
> **Basis, tactic metrics (5.13)**: the full-analysis lane (classical + rapid tranches of
> `benchmark_selection`: armed games with full evals, full PVs and tactic blobs done).
> Tactic motifs only exist where the flaw blob ran. Blitz and bullet tactic zones read
> the rapid ones in the app (ZONE_TC_FOR) until their lane tranches finish.
>
> **D-01 unified estimator**: per game, delta = (player_tag_count − opp_tag_count)
> / user_moves_in_game (proportion); displayed as per-100-moves via ×100 at the
> render layer ("pp" unit). user_moves derived from `games.ply_count` (Phase 114.1):
> CEIL(ply_count/2) for white, FLOOR(ply_count/2) for black (white moves first; runs
> before 2026-10-14 had the two swapped). Per-cohort-user delta = mean
> over ≥20 analyzed games. Negative delta means cohort
> users commit fewer flaws of this type than equally-rated opponents.
>
> **Cell floor**: marginal levels with <30 contributing
> user-cells are removed from the marginals and verdicts (listed as thin levels);
> a registry author falls back to the pooled band for them (D-10).
> **Sparse cell**: (2400, classical) excluded from marginals and verdicts (see §1).

> **Snapshot**: 2026-12-09T18:29Z (one run of `uv run python -m scripts.benchmarks.chapter5 --db benchmark`; lane classical 99.9% and rapid 99.9% complete in `benchmark_selection`, bullet still filling). Whole cohort: 1,375,343 analyzed games, 4,902 user×(ELO,TC) cells, 3,584 distinct users. Lane: 138,104 games, 2,006 user-cells, 1,590 distinct users.
>
> **Basis change (Phase 252, 2026-12-09)**: the lane's stored engine lines were repaired (short lines re-searched, line blobs re-walked, opening lines given their second-best move), the engine lane got the lease-skip repair (flaws on the middlegame and endgame entry moves restored, DATA-GAPS #20), and the whole benchmark DB was retagged on 2026-12-07. Tactic bands were refit on this run (owner decision 2026-12-09, 5.13). The flaw metrics read the whole cohort, which grew from 1,338,092 to 1,375,343 games because the bullet tranche is still being analysed (bullet user-cells 1,269 to 1,342; the other TCs unchanged), and the retag and the lease-skip repair moved the flaw data of the existing games a little. The flaw registry is not refreshed in Phase 252, so each flaw section shows the served bands next to what this run would give: blitz, rapid and classical stay within 0.03 per 100 moves, while every bullet band would widen, by up to 0.10 (a follow-up for the next flaw-zone refresh, once bullet is complete).
>
> **Rule B (quick 261014-rux, owner decision 2026-10-14)**: the flaw metrics are measured on the whole cohort with all four TCs, and the app serves each TC its own band. The D-10 Cohen's-d TC verdict tests a shift of the per-user MEAN between TCs; every flaw metric stays below 0.5 (largest 0.35, hasty), but the band is an IQR, a SPREAD, and the per-TC IQRs differ 2.6x to 7.4x (bullet narrowest, classical widest, low_clock aside). Under the verdict rule every TC would get the pooled band, 1.2x to 2.3x too wide for bullet and (low_clock aside) 1.6x to 3.2x too narrow for classical.
>
> **Parity**: user moves are CEIL(ply_count/2) for white and FLOOR for black (fixed 2026-10-14).

### 5.1 Mistakes (severity = 1)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.6pp | −1.049pp | −0.279pp | −0.008pp | +0.220pp | +0.940pp |

Noise-only IQR: 0.637pp (observed IQR: 0.499pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.9pp | −1.226pp | −0.363pp | +0.004pp | +0.379pp | +1.317pp |
| 1200 | 1,159 | +0.0pp | 0.7pp | −1.253pp | −0.298pp | +0.010pp | +0.249pp | +1.126pp |
| 1600 | 1,206 | +0.0pp | 0.6pp | −0.979pp | −0.272pp | +0.001pp | +0.231pp | +0.846pp |
| 2000 | 1,082 | −0.1pp | 0.5pp | −0.959pp | −0.284pp | −0.025pp | +0.174pp | +0.756pp |
| 2400 | 610 | +0.0pp | 0.4pp | −0.690pp | −0.170pp | −0.015pp | +0.114pp | +0.553pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.5pp | −0.684pp | −0.128pp | +0.015pp | +0.181pp | +0.844pp |
| blitz | 1,374 | +0.0pp | 0.5pp | −0.935pp | −0.265pp | −0.013pp | +0.189pp | +0.769pp |
| rapid | 1,421 | −0.1pp | 0.6pp | −1.076pp | −0.341pp | −0.027pp | +0.226pp | +0.966pp |
| classical | 764 | −0.1pp | 1.0pp | −1.606pp | −0.549pp | −0.035pp | +0.402pp | +1.289pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.19** (bullet vs classical)
- **ELO axis**: max |d| = **0.12** (800 vs 2000)


#### Verdicts and recommendation

- **TC verdict**: collapse (max |d| = 0.19, bullet vs classical)
- **ELO verdict**: collapse (max |d| = 0.12, 800 vs 2000)
- ELO mean by level (pp): 800 +0.02, 1200 −0.04, 1600 −0.03, 2000 −0.06, 2400 −0.04
- **Per-TC IQR** (pp): bullet 0.309, blitz 0.454, rapid 0.567, classical 0.951 (widest / narrowest = 3.1x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.637pp against an observed pooled IQR of 0.499pp (128%; conservative, see 5.15). Simulated noise share per TC: bullet 67%, blitz 67%, rapid 70%, classical 72%.
- **This run under rule B**: bullet ±0.16, blitz ±0.23, rapid ±0.29, classical ±0.48 per 100 moves (largest change against the served band 0.06).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.10, blitz ±0.21, rapid ±0.29, classical ±0.48 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.2 Blunders (severity = 2)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.7pp | −1.244pp | −0.331pp | +0.005pp | +0.273pp | +1.021pp |

Noise-only IQR: 0.676pp (observed IQR: 0.604pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.9pp | −1.537pp | −0.393pp | +0.054pp | +0.454pp | +1.344pp |
| 1200 | 1,159 | +0.0pp | 0.9pp | −1.526pp | −0.318pp | +0.040pp | +0.338pp | +1.196pp |
| 1600 | 1,206 | +0.0pp | 0.7pp | −1.164pp | −0.346pp | +0.014pp | +0.295pp | +1.018pp |
| 2000 | 1,082 | −0.1pp | 0.6pp | −1.103pp | −0.334pp | −0.044pp | +0.185pp | +0.749pp |
| 2400 | 610 | −0.1pp | 0.4pp | −0.814pp | −0.236pp | −0.016pp | +0.124pp | +0.520pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.6pp | −0.900pp | −0.154pp | +0.022pp | +0.234pp | +0.970pp |
| blitz | 1,374 | +0.0pp | 0.6pp | −1.044pp | −0.284pp | +0.010pp | +0.259pp | +0.974pp |
| rapid | 1,421 | −0.1pp | 0.7pp | −1.344pp | −0.436pp | −0.012pp | +0.257pp | +0.910pp |
| classical | 764 | −0.1pp | 1.0pp | −1.922pp | −0.614pp | −0.051pp | +0.426pp | +1.444pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.23** (bullet vs classical)
- **ELO axis**: max |d| = **0.14** (800 vs 2000)


#### Verdicts and recommendation

- **TC verdict**: review (max |d| = 0.23, bullet vs classical)
- **ELO verdict**: collapse (max |d| = 0.14, 800 vs 2000)
- ELO mean by level (pp): 800 +0.01, 1200 −0.02, 1600 −0.03, 2000 −0.10, 2400 −0.07
- **Per-TC IQR** (pp): bullet 0.388, blitz 0.543, rapid 0.693, classical 1.039 (widest / narrowest = 2.7x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.676pp against an observed pooled IQR of 0.604pp (112%; conservative, see 5.15). Simulated noise share per TC: bullet 56%, blitz 58%, rapid 59%, classical 69%.
- **This run under rule B**: bullet ±0.20, blitz ±0.28, rapid ±0.35, classical ±0.52 per 100 moves (largest change against the served band 0.07).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.13, blitz ±0.25, rapid ±0.34, classical ±0.53 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.3 Low-Clock Flaws (tempo = 0)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.3pp | −0.330pp | −0.090pp | −0.010pp | +0.044pp | +0.441pp |

Noise-only IQR: 0.185pp (observed IQR: 0.135pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.2pp | −0.254pp | −0.066pp | +0.000pp | +0.037pp | +0.331pp |
| 1200 | 1,159 | +0.0pp | 0.2pp | −0.270pp | −0.063pp | −0.002pp | +0.024pp | +0.298pp |
| 1600 | 1,206 | +0.0pp | 0.3pp | −0.264pp | −0.085pp | −0.013pp | +0.046pp | +0.443pp |
| 2000 | 1,082 | +0.0pp | 0.3pp | −0.436pp | −0.133pp | −0.023pp | +0.071pp | +0.630pp |
| 2400 | 610 | +0.0pp | 0.3pp | −0.465pp | −0.147pp | −0.019pp | +0.059pp | +0.560pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.2pp | −0.278pp | −0.066pp | −0.005pp | +0.044pp | +0.266pp |
| blitz | 1,374 | +0.0pp | 0.3pp | −0.397pp | −0.127pp | −0.020pp | +0.079pp | +0.595pp |
| rapid | 1,421 | +0.0pp | 0.3pp | −0.325pp | −0.091pp | −0.017pp | +0.038pp | +0.473pp |
| classical | 764 | +0.0pp | 0.3pp | −0.302pp | −0.069pp | +0.000pp | +0.000pp | +0.445pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.08** (bullet vs blitz)
- **ELO axis**: max |d| = **0.11** (1600 vs 2400)


#### Verdicts and recommendation

- **TC verdict**: collapse (max |d| = 0.08, bullet vs blitz)
- **ELO verdict**: collapse (max |d| = 0.11, 1600 vs 2400)
- ELO mean by level (pp): 800 +0.01, 1200 +0.00, 1600 +0.02, 2000 +0.01, 2400 −0.02
- **Per-TC IQR** (pp): bullet 0.110, blitz 0.205, rapid 0.129, classical 0.069 (widest / narrowest = 3.0x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.185pp against an observed pooled IQR of 0.135pp (137%; conservative, see 5.15). Simulated noise share per TC: bullet 62%, blitz 48%, rapid 58%, classical 54%.
- **This run under rule B**: bullet ±0.06, blitz ±0.11, rapid ±0.07, classical ±0.04 per 100 moves (largest change against the served band 0.03).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.03, blitz ±0.10, rapid ±0.07, classical ±0.04 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

**Numerator**: 80.0% of user-cells have at least one player low-clock flaw (median 8 events per user; 76.3% on 2026-10-14), at the 80% flag threshold, so it is no longer flagged as thin. Unlike every other metric, the low-clock spread peaks in blitz and is narrowest in classical, where clock trouble is rare.

---

### 5.4 Hasty Flaws (tempo = 1)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | −0.1pp | 0.9pp | −1.491pp | −0.381pp | −0.042pp | +0.202pp | +1.264pp |

Noise-only IQR: 0.644pp (observed IQR: 0.582pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | −0.2pp | 1.4pp | −2.664pp | −0.562pp | −0.089pp | +0.285pp | +1.616pp |
| 1200 | 1,159 | −0.1pp | 1.2pp | −2.226pp | −0.503pp | −0.065pp | +0.228pp | +1.760pp |
| 1600 | 1,206 | −0.1pp | 0.8pp | −1.413pp | −0.432pp | −0.045pp | +0.205pp | +1.256pp |
| 2000 | 1,082 | +0.0pp | 0.5pp | −0.940pp | −0.265pp | −0.032pp | +0.156pp | +0.870pp |
| 2400 | 610 | +0.0pp | 0.4pp | −0.649pp | −0.161pp | −0.013pp | +0.142pp | +0.649pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.4pp | −0.625pp | −0.139pp | −0.010pp | +0.109pp | +0.677pp |
| blitz | 1,374 | +0.0pp | 0.5pp | −0.742pp | −0.227pp | −0.020pp | +0.198pp | +0.876pp |
| rapid | 1,421 | −0.1pp | 0.9pp | −1.540pp | −0.590pp | −0.110pp | +0.284pp | +1.327pp |
| classical | 764 | −0.4pp | 1.8pp | −3.699pp | −1.283pp | −0.349pp | +0.557pp | +2.524pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.35** (bullet vs classical)
- **ELO axis**: max |d| = **0.17** (800 vs 2400)


#### Verdicts and recommendation

- **TC verdict**: review (max |d| = 0.35, bullet vs classical)
- **ELO verdict**: collapse (max |d| = 0.17, 800 vs 2400)
- ELO mean by level (pp): 800 −0.19, 1200 −0.15, 1600 −0.09, 2000 −0.03, 2400 −0.01
- **Per-TC IQR** (pp): bullet 0.249, blitz 0.425, rapid 0.874, classical 1.840 (widest / narrowest = 7.4x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.644pp against an observed pooled IQR of 0.582pp (111%; conservative, see 5.15). Simulated noise share per TC: bullet 56%, blitz 49%, rapid 41%, classical 39%.
- **This run under rule B**: bullet ±0.13, blitz ±0.22, rapid ±0.44, classical ±0.92 per 100 moves (largest change against the served band 0.05).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.08, blitz ±0.19, rapid ±0.43, classical ±0.91 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.5 Unrushed Flaws (tempo = 2)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 1.1pp | −1.640pp | −0.432pp | +0.019pp | +0.437pp | +1.721pp |

Noise-only IQR: 0.749pp (observed IQR: 0.869pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.2pp | 1.4pp | −1.760pp | −0.472pp | +0.089pp | +0.803pp | +2.606pp |
| 1200 | 1,159 | +0.1pp | 1.2pp | −1.895pp | −0.468pp | +0.058pp | +0.610pp | +2.191pp |
| 1600 | 1,206 | +0.0pp | 1.0pp | −1.629pp | −0.417pp | +0.029pp | +0.468pp | +1.587pp |
| 2000 | 1,082 | −0.1pp | 0.8pp | −1.510pp | −0.465pp | −0.052pp | +0.240pp | +0.981pp |
| 2400 | 610 | −0.1pp | 0.6pp | −1.166pp | −0.289pp | −0.030pp | +0.187pp | +0.698pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.1pp | 0.8pp | −1.176pp | −0.208pp | +0.040pp | +0.326pp | +1.429pp |
| blitz | 1,374 | −0.1pp | 0.9pp | −1.505pp | −0.433pp | −0.009pp | +0.324pp | +1.238pp |
| rapid | 1,421 | +0.0pp | 1.0pp | −1.595pp | −0.559pp | −0.008pp | +0.474pp | +1.650pp |
| classical | 764 | +0.1pp | 1.6pp | −2.222pp | −0.872pp | +0.055pp | +0.909pp | +3.209pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.18** (blitz vs classical)
- **ELO axis**: max |d| = **0.32** (800 vs 2000)


#### Verdicts and recommendation

- **TC verdict**: collapse (max |d| = 0.18, blitz vs classical)
- **ELO verdict**: review (max |d| = 0.32, 800 vs 2000)
- ELO mean by level (pp): 800 +0.21, 1200 +0.09, 1600 +0.00, 2000 −0.14, 2400 −0.09
- **Per-TC IQR** (pp): bullet 0.534, blitz 0.757, rapid 1.033, classical 1.782 (widest / narrowest = 3.3x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.749pp against an observed pooled IQR of 0.869pp (86%; conservative, see 5.15). Simulated noise share per TC: bullet 50%, blitz 52%, rapid 47%, classical 42%.
- **This run under rule B**: bullet ±0.27, blitz ±0.38, rapid ±0.52, classical ±0.90 per 100 moves (largest change against the served band 0.10).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.17, blitz ±0.36, rapid ±0.52, classical ±0.89 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: review). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.6 Opening-Phase Flaws (phase = 0)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.6pp | −0.921pp | −0.208pp | −0.008pp | +0.163pp | +0.811pp |

Noise-only IQR: 0.626pp (observed IQR: 0.371pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 1.0pp | −1.552pp | −0.427pp | +0.008pp | +0.385pp | +1.509pp |
| 1200 | 1,159 | −0.1pp | 0.8pp | −1.326pp | −0.313pp | −0.020pp | +0.185pp | +1.015pp |
| 1600 | 1,206 | +0.0pp | 0.5pp | −0.689pp | −0.198pp | −0.008pp | +0.171pp | +0.672pp |
| 2000 | 1,082 | +0.0pp | 0.3pp | −0.532pp | −0.134pp | −0.009pp | +0.130pp | +0.531pp |
| 2400 | 610 | +0.0pp | 0.2pp | −0.337pp | −0.090pp | −0.003pp | +0.069pp | +0.276pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.5pp | −0.618pp | −0.117pp | +0.003pp | +0.136pp | +0.728pp |
| blitz | 1,374 | +0.0pp | 0.5pp | −0.677pp | −0.164pp | +0.003pp | +0.159pp | +0.694pp |
| rapid | 1,421 | +0.0pp | 0.6pp | −0.855pp | −0.227pp | −0.020pp | +0.168pp | +0.826pp |
| classical | 764 | −0.2pp | 1.1pp | −2.010pp | −0.524pp | −0.106pp | +0.283pp | +1.379pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.30** (bullet vs classical)
- **ELO axis**: max |d| = **0.12** (1200 vs 2000)


#### Verdicts and recommendation

- **TC verdict**: review (max |d| = 0.30, bullet vs classical)
- **ELO verdict**: collapse (max |d| = 0.12, 1200 vs 2000)
- ELO mean by level (pp): 800 −0.03, 1200 −0.08, 1600 −0.01, 2000 −0.00, 2400 −0.01
- **Per-TC IQR** (pp): bullet 0.253, blitz 0.323, rapid 0.395, classical 0.808 (widest / narrowest = 3.2x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.626pp against an observed pooled IQR of 0.371pp (169%; conservative, see 5.15). Simulated noise share per TC: bullet 63%, blitz 67%, rapid 74%, classical 72%.
- **This run under rule B**: bullet ±0.13, blitz ±0.17, rapid ±0.20, classical ±0.41 per 100 moves (largest change against the served band 0.06).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.07, blitz ±0.15, rapid ±0.20, classical ±0.41 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.7 Middlegame Flaws (phase = 1)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.6pp | −1.075pp | −0.268pp | +0.010pp | +0.242pp | +0.868pp |

Noise-only IQR: 0.567pp (observed IQR: 0.510pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.6pp | −0.965pp | −0.230pp | +0.041pp | +0.354pp | +1.026pp |
| 1200 | 1,159 | +0.0pp | 0.6pp | −1.076pp | −0.219pp | +0.053pp | +0.283pp | +0.918pp |
| 1600 | 1,206 | +0.0pp | 0.6pp | −1.172pp | −0.315pp | +0.014pp | +0.249pp | +0.892pp |
| 2000 | 1,082 | −0.1pp | 0.6pp | −1.178pp | −0.340pp | −0.031pp | +0.177pp | +0.771pp |
| 2400 | 610 | +0.0pp | 0.4pp | −0.752pp | −0.204pp | −0.011pp | +0.148pp | +0.599pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.5pp | −0.746pp | −0.123pp | +0.026pp | +0.199pp | +0.832pp |
| blitz | 1,374 | +0.0pp | 0.5pp | −0.928pp | −0.252pp | +0.008pp | +0.228pp | +0.796pp |
| rapid | 1,421 | −0.1pp | 0.6pp | −1.153pp | −0.377pp | −0.025pp | +0.218pp | +0.781pp |
| classical | 764 | −0.1pp | 0.8pp | −1.499pp | −0.440pp | +0.040pp | +0.425pp | +1.095pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.24** (bullet vs rapid)
- **ELO axis**: max |d| = **0.23** (800 vs 2000)


#### Verdicts and recommendation

- **TC verdict**: review (max |d| = 0.24, bullet vs rapid)
- **ELO verdict**: review (max |d| = 0.23, 800 vs 2000)
- ELO mean by level (pp): 800 +0.03, 1200 +0.00, 1600 −0.05, 2000 −0.11, 2400 −0.05
- **Per-TC IQR** (pp): bullet 0.323, blitz 0.480, rapid 0.595, classical 0.865 (widest / narrowest = 2.7x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.567pp against an observed pooled IQR of 0.510pp (111%; conservative, see 5.15). Simulated noise share per TC: bullet 62%, blitz 63%, rapid 65%, classical 72%.
- **This run under rule B**: bullet ±0.17, blitz ±0.24, rapid ±0.30, classical ±0.44 per 100 moves (largest change against the served band 0.05).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.12, blitz ±0.23, rapid ±0.30, classical ±0.42 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: review). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.8 Endgame-Phase Flaws (phase = 2)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.3pp | −0.464pp | −0.125pp | +0.000pp | +0.109pp | +0.405pp |

Noise-only IQR: 0.282pp (observed IQR: 0.233pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.2pp | −0.333pp | −0.092pp | +0.020pp | +0.129pp | +0.405pp |
| 1200 | 1,159 | +0.0pp | 0.3pp | −0.426pp | −0.090pp | +0.014pp | +0.130pp | +0.430pp |
| 1600 | 1,206 | +0.0pp | 0.3pp | −0.471pp | −0.137pp | −0.001pp | +0.119pp | +0.421pp |
| 2000 | 1,082 | +0.0pp | 0.3pp | −0.570pp | −0.166pp | −0.016pp | +0.084pp | +0.394pp |
| 2400 | 610 | +0.0pp | 0.3pp | −0.482pp | −0.150pp | −0.022pp | +0.055pp | +0.316pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.2pp | −0.336pp | −0.067pp | +0.002pp | +0.074pp | +0.353pp |
| blitz | 1,374 | +0.0pp | 0.2pp | −0.449pp | −0.131pp | −0.008pp | +0.085pp | +0.368pp |
| rapid | 1,421 | +0.0pp | 0.3pp | −0.516pp | −0.160pp | +0.003pp | +0.118pp | +0.417pp |
| classical | 764 | +0.0pp | 0.3pp | −0.584pp | −0.179pp | +0.021pp | +0.203pp | +0.501pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.15** (bullet vs blitz)
- **ELO axis**: max |d| = **0.31** (800 vs 2400)


#### Verdicts and recommendation

- **TC verdict**: collapse (max |d| = 0.15, bullet vs blitz)
- **ELO verdict**: review (max |d| = 0.31, 800 vs 2400)
- ELO mean by level (pp): 800 +0.02, 1200 +0.01, 1600 −0.01, 2000 −0.05, 2400 −0.05
- **Per-TC IQR** (pp): bullet 0.141, blitz 0.216, rapid 0.278, classical 0.382 (widest / narrowest = 2.7x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.282pp against an observed pooled IQR of 0.233pp (121%; conservative, see 5.15). Simulated noise share per TC: bullet 71%, blitz 70%, rapid 70%, classical 73%.
- **This run under rule B**: bullet ±0.08, blitz ±0.11, rapid ±0.14, classical ±0.20 per 100 moves (largest change against the served band 0.03).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.05, blitz ±0.11, rapid ±0.14, classical ±0.19 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: review). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.9 Missed-Win Flaws (is_miss)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.3pp | −0.545pp | −0.137pp | +0.002pp | +0.126pp | +0.537pp |

Noise-only IQR: 0.415pp (observed IQR: 0.263pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.5pp | −0.763pp | −0.213pp | +0.011pp | +0.201pp | +0.736pp |
| 1200 | 1,159 | +0.0pp | 0.4pp | −0.605pp | −0.153pp | +0.002pp | +0.145pp | +0.633pp |
| 1600 | 1,206 | +0.0pp | 0.3pp | −0.511pp | −0.149pp | −0.001pp | +0.127pp | +0.517pp |
| 2000 | 1,082 | +0.0pp | 0.2pp | −0.428pp | −0.108pp | +0.002pp | +0.098pp | +0.369pp |
| 2400 | 610 | +0.0pp | 0.2pp | −0.314pp | −0.085pp | +0.001pp | +0.073pp | +0.323pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.3pp | −0.447pp | −0.084pp | +0.003pp | +0.094pp | +0.419pp |
| blitz | 1,374 | +0.0pp | 0.3pp | −0.479pp | −0.136pp | −0.006pp | +0.101pp | +0.436pp |
| rapid | 1,421 | +0.0pp | 0.3pp | −0.566pp | −0.153pp | +0.005pp | +0.135pp | +0.501pp |
| classical | 764 | +0.0pp | 0.6pp | −0.804pp | −0.263pp | +0.019pp | +0.246pp | +0.885pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.07** (bullet vs blitz)
- **ELO axis**: max |d| = **0.03** (1200 vs 1600)


#### Verdicts and recommendation

- **TC verdict**: collapse (max |d| = 0.07, bullet vs blitz)
- **ELO verdict**: collapse (max |d| = 0.03, 1200 vs 1600)
- ELO mean by level (pp): 800 −0.00, 1200 −0.00, 1600 −0.01, 2000 −0.01, 2400 −0.01
- **Per-TC IQR** (pp): bullet 0.178, blitz 0.237, rapid 0.288, classical 0.509 (widest / narrowest = 2.9x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.415pp against an observed pooled IQR of 0.263pp (158%; conservative, see 5.15). Simulated noise share per TC: bullet 83%, blitz 82%, rapid 84%, classical 80%.
- **This run under rule B**: bullet ±0.09, blitz ±0.12, rapid ±0.15, classical ±0.26 per 100 moves (largest change against the served band 0.03).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.06, blitz ±0.12, rapid ±0.15, classical ±0.25 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.10 Lucky-Escape Flaws (is_lucky)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.3pp | −0.417pp | −0.103pp | +0.000pp | +0.114pp | +0.451pp |

Noise-only IQR: 0.358pp (observed IQR: 0.217pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.5pp | −0.586pp | −0.142pp | +0.003pp | +0.171pp | +0.708pp |
| 1200 | 1,159 | +0.0pp | 0.3pp | −0.491pp | −0.127pp | +0.001pp | +0.135pp | +0.561pp |
| 1600 | 1,206 | +0.0pp | 0.3pp | −0.396pp | −0.102pp | −0.001pp | +0.114pp | +0.396pp |
| 2000 | 1,082 | +0.0pp | 0.2pp | −0.288pp | −0.089pp | +0.003pp | +0.092pp | +0.315pp |
| 2400 | 610 | +0.0pp | 0.2pp | −0.245pp | −0.070pp | −0.004pp | +0.064pp | +0.264pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.2pp | −0.353pp | −0.071pp | +0.000pp | +0.066pp | +0.341pp |
| blitz | 1,374 | +0.0pp | 0.2pp | −0.373pp | −0.091pp | +0.003pp | +0.109pp | +0.413pp |
| rapid | 1,421 | +0.0pp | 0.3pp | −0.403pp | −0.114pp | −0.007pp | +0.121pp | +0.420pp |
| classical | 764 | +0.0pp | 0.5pp | −0.711pp | −0.181pp | +0.006pp | +0.207pp | +0.770pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.06** (bullet vs blitz)
- **ELO axis**: max |d| = **0.03** (800 vs 1600)


#### Verdicts and recommendation

- **TC verdict**: collapse (max |d| = 0.06, bullet vs blitz)
- **ELO verdict**: collapse (max |d| = 0.03, 800 vs 1600)
- ELO mean by level (pp): 800 +0.01, 1200 +0.01, 1600 +0.00, 2000 +0.01, 2400 +0.00
- **Per-TC IQR** (pp): bullet 0.137, blitz 0.200, rapid 0.235, classical 0.388 (widest / narrowest = 2.8x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.358pp against an observed pooled IQR of 0.217pp (165%; conservative, see 5.15). Simulated noise share per TC: bullet 94%, blitz 82%, rapid 85%, classical 86%.
- **This run under rule B**: bullet ±0.07, blitz ±0.10, rapid ±0.12, classical ±0.20 per 100 moves (largest change against the served band 0.02).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.05, blitz ±0.10, rapid ±0.12, classical ±0.20 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

State-conditional (D-03): under ELO-matched pairing this reads partly as 'how often the situation arose', not purely luck.

---

### 5.11 Reversed Advantage Flaws (is_reversed)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.2pp | −0.216pp | −0.049pp | +0.000pp | +0.053pp | +0.219pp |

Noise-only IQR: 0.187pp (observed IQR: 0.102pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.2pp | −0.365pp | −0.103pp | +0.000pp | +0.083pp | +0.353pp |
| 1200 | 1,159 | +0.0pp | 0.2pp | −0.251pp | −0.061pp | +0.007pp | +0.077pp | +0.255pp |
| 1600 | 1,206 | +0.0pp | 0.1pp | −0.175pp | −0.045pp | +0.002pp | +0.051pp | +0.199pp |
| 2000 | 1,082 | +0.0pp | 0.1pp | −0.130pp | −0.039pp | +0.000pp | +0.040pp | +0.137pp |
| 2400 | 610 | +0.0pp | 0.1pp | −0.105pp | −0.030pp | −0.003pp | +0.021pp | +0.082pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.1pp | −0.158pp | −0.031pp | +0.000pp | +0.034pp | +0.158pp |
| blitz | 1,374 | +0.0pp | 0.1pp | −0.197pp | −0.045pp | +0.001pp | +0.052pp | +0.198pp |
| rapid | 1,421 | +0.0pp | 0.1pp | −0.210pp | −0.060pp | +0.000pp | +0.056pp | +0.231pp |
| classical | 764 | +0.0pp | 0.2pp | −0.387pp | −0.072pp | +0.005pp | +0.095pp | +0.328pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.03** (bullet vs blitz)
- **ELO axis**: max |d| = **0.10** (2000 vs 2400)


#### Verdicts and recommendation

- **TC verdict**: collapse (max |d| = 0.03, bullet vs blitz)
- **ELO verdict**: collapse (max |d| = 0.10, 2000 vs 2400)
- ELO mean by level (pp): 800 −0.01, 1200 +0.01, 1600 +0.00, 2000 +0.00, 2400 −0.01
- **Per-TC IQR** (pp): bullet 0.065, blitz 0.097, rapid 0.116, classical 0.167 (widest / narrowest = 2.6x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.187pp against an observed pooled IQR of 0.102pp (183%; conservative, see 5.15). Simulated noise share per TC: bullet 87%, blitz 75%, rapid 76%, classical 86%.
- **This run under rule B**: bullet ±0.04, blitz ±0.05, rapid ±0.06, classical ±0.09 per 100 moves (largest change against the served band 0.01).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.03, blitz ±0.05, rapid ±0.06, classical ±0.09 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

---

### 5.12 Squandered Win Flaws (is_squandered)

#### Pooled distribution (you − opponent delta, per 100 moves)

| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,901 | +0.0pp | 0.2pp | −0.360pp | −0.089pp | +0.000pp | +0.087pp | +0.346pp |

Noise-only IQR: 0.267pp (observed IQR: 0.176pp)

#### ELO marginal

| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 844 | +0.0pp | 0.3pp | −0.529pp | −0.143pp | −0.014pp | +0.122pp | +0.475pp |
| 1200 | 1,159 | +0.0pp | 0.3pp | −0.450pp | −0.112pp | −0.004pp | +0.118pp | +0.399pp |
| 1600 | 1,206 | +0.0pp | 0.2pp | −0.322pp | −0.074pp | +0.002pp | +0.089pp | +0.317pp |
| 2000 | 1,082 | +0.0pp | 0.2pp | −0.270pp | −0.084pp | +0.002pp | +0.073pp | +0.239pp |
| 2400 | 610 | +0.0pp | 0.1pp | −0.194pp | −0.046pp | +0.001pp | +0.047pp | +0.231pp |

#### TC marginal

| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 1,342 | +0.0pp | 0.2pp | −0.306pp | −0.064pp | +0.000pp | +0.057pp | +0.278pp |
| blitz | 1,374 | +0.0pp | 0.2pp | −0.329pp | −0.085pp | −0.002pp | +0.079pp | +0.310pp |
| rapid | 1,421 | +0.0pp | 0.2pp | −0.331pp | −0.093pp | +0.000pp | +0.092pp | +0.340pp |
| classical | 764 | +0.0pp | 0.3pp | −0.527pp | −0.150pp | +0.005pp | +0.163pp | +0.503pp |

#### Collapse verdict

- **TC axis**: max |d| = **0.05** (bullet vs rapid)
- **ELO axis**: max |d| = **0.08** (800 vs 1600)


#### Verdicts and recommendation

- **TC verdict**: collapse (max |d| = 0.05, bullet vs rapid)
- **ELO verdict**: collapse (max |d| = 0.08, 800 vs 1600)
- ELO mean by level (pp): 800 −0.02, 1200 −0.00, 1600 +0.00, 2000 −0.00, 2400 +0.00
- **Per-TC IQR** (pp): bullet 0.121, blitz 0.164, rapid 0.184, classical 0.313 (widest / narrowest = 2.6x). The TC verdict tests the mean, not this spread.
- **Noise**: closed-form noise-only IQR 0.267pp against an observed pooled IQR of 0.176pp (152%; conservative, see 5.15). Simulated noise share per TC: bullet 80%, blitz 76%, rapid 83%, classical 78%.
- **This run under rule B**: bullet ±0.07, blitz ±0.09, rapid ±0.10, classical ±0.16 per 100 moves (largest change against the served band 0.03).

**Served (owner rule B, per-TC, fitted 2026-10-14, not refreshed in Phase 252)**: bullet ±0.04, blitz ±0.08, rapid ±0.10, classical ±0.16 per 100 moves (symmetric_band of each TC's own Q1/Q3, D-15). Elo keying: none (ELO verdict: collapse). Negative delta = fewer flaws than equally rated opponents = good.

State-conditional (D-03): under ELO-matched pairing this reads partly as 'how often the situation arose', not purely conversion skill.

---

### 5.13 Tactic Missed/Allowed Zones (D-06)

> Full-analysis lane basis. One row per tactic family and orientation. Value =
> per-user mean over ≥20 analyzed games of the per-game count
> difference (your tactic flaws − opponent's) whose motif is in the family's
> `FAMILY_TO_MOTIF_INTS` ints and whose confidence is ≥ 70;
> shown per 100 games ("per100g" unit). Negative = you commit/allow fewer than
> equally-rated opponents. `n/a` = a thin TC level (<30 user-cells) or a verdict that could not be computed.

| family | orientation | n | p25 | p50 | p75 | rapid p25 to p75 | classical p25 to p75 | TC max abs d | ELO max abs d | pct_nonzero | noise-only IQR | zone_viable |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fork | missed | 2,006 | −2.29 | +0.00 | +2.04 | −2.50 to +2.02 | −2.00 to +2.06 | 0.06 | 0.02 | 78.5% | 5.35 | yes |
| fork | allowed | 2,006 | −4.04 | +0.00 | +3.25 | −4.04 to +3.23 | −4.08 to +3.28 | 0.01 | 0.15 | 94.0% | 8.03 | yes |
| skewer | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.05 | 0.06 | 21.4% | 1.71 | no |
| skewer | allowed | 2,006 | −1.00 | +0.00 | +0.00 | −1.00 to +1.00 | +0.00 to +0.00 | 0.05 | 0.09 | 35.2% | 2.37 | no |
| pin | missed | 2,006 | −1.54 | +0.00 | +1.59 | −1.61 to +1.56 | −1.33 to +1.61 | 0.05 | 0.08 | 66.1% | 3.95 | yes |
| pin | allowed | 2,006 | −3.00 | +0.00 | +2.12 | −2.94 to +2.06 | −3.03 to +2.22 | 0.04 | 0.14 | 80.2% | 5.22 | yes |
| x_ray | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.05 | 0.10 | 1.0% | 0.34 | no |
| x_ray | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.05 | 0.06 | 1.5% | 0.32 | no |
| double_check | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.07 | 0.14 | 3.0% | 0.62 | no |
| double_check | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.05 | 0.09 | 6.8% | 0.92 | no |
| discovered_check | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.04 | 0.17 | 21.6% | 1.72 | no |
| discovered_check | allowed | 2,006 | −1.00 | +0.00 | +0.00 | −1.00 to +1.00 | −1.00 to +0.00 | 0.03 | 0.06 | 39.1% | 2.51 | no |
| discovered_attack | missed | 2,006 | −1.00 | +0.00 | +1.00 | −1.00 to +1.00 | +0.00 to +1.00 | 0.01 | 0.09 | 41.5% | 2.63 | no |
| discovered_attack | allowed | 2,006 | −1.33 | +0.00 | +1.23 | −1.33 to +1.25 | −1.23 to +1.12 | 0.00 | 0.06 | 58.3% | 3.36 | yes |
| trapped_piece | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.02 | 0.26 | 26.3% | 1.88 | no |
| trapped_piece | allowed | 2,006 | −1.00 | +0.00 | +1.00 | −1.00 to +1.00 | +0.00 to +0.00 | 0.02 | 0.18 | 40.6% | 2.42 | no |
| hanging | missed | 2,006 | −1.15 | +0.00 | +1.61 | −1.20 to +1.67 | −1.09 to +1.61 | 0.01 | 0.18 | 61.2% | 4.43 | yes |
| hanging | allowed | 2,006 | −5.00 | +0.00 | +3.06 | −4.94 to +3.08 | −5.00 to +3.03 | 0.05 | 0.19 | 92.8% | 9.06 | yes |
| mate | missed | 2,006 | −3.00 | +0.00 | +4.07 | −3.00 to +4.00 | −3.00 to +4.29 | 0.04 | 0.13 | 87.1% | 8.42 | yes |
| mate | allowed | 2,006 | −12.00 | −2.70 | +7.40 | −12.12 to +6.94 | −11.67 to +8.70 | 0.05 | 0.15 | 98.3% | 15.45 | yes |
| deflection | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.04 | 0.26 | 22.9% | 1.74 | no |
| deflection | allowed | 2,006 | −1.00 | +0.00 | +0.00 | −1.00 to +1.00 | +0.00 to +0.00 | 0.05 | 0.20 | 36.7% | 2.33 | no |
| intermezzo | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.06 | 0.21 | 12.1% | 1.18 | no |
| intermezzo | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.07 | 0.23 | 18.5% | 1.43 | no |
| interference | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.07 | 0.12 | 5.0% | 0.74 | no |
| interference | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.03 | 0.10 | 7.5% | 0.91 | no |
| capturing_defender | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.04 | 0.29 | 8.2% | 0.90 | no |
| capturing_defender | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.04 | 0.22 | 13.6% | 1.32 | no |
| attraction | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.03 | 0.09 | 30.0% | 2.03 | no |
| attraction | allowed | 2,006 | −1.00 | +0.00 | +1.00 | −1.03 to +1.00 | +0.00 to +1.00 | 0.14 | 0.15 | 41.7% | 2.44 | no |
| sacrifice | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.02 | 0.16 | 33.1% | 2.15 | no |
| sacrifice | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.04 | 0.11 | 32.6% | 2.14 | no |
| en_passant | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.00 | 0.08 | 6.8% | 0.76 | no |
| en_passant | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.05 | 0.23 | 10.4% | 0.99 | no |
| under_promotion | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.00 | 0.10 | 0.2% | 0.18 | no |
| under_promotion | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.06 | 0.09 | 0.4% | 0.22 | no |
| promotion | missed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.08 | 0.08 | 11.9% | 1.12 | no |
| promotion | allowed | 2,006 | +0.00 | +0.00 | +0.00 | +0.00 to +0.00 | +0.00 to +0.00 | 0.04 | 0.12 | 23.6% | 1.72 | no |

#### Tactic verdicts and served bands

The lane game set is unchanged from the 2026-10-14 run (138,104 games, 2,006 user-cells in the pooled distribution), but its lines and tags are not: Phase 252 re-searched the short stored engine lines, re-walked every affected line blob, and the full retag of 2026-12-07 re-derived the tactic tags (it also carries the forced-mate row fix and the truncated-mate depth fix, DATA-GAPS #19 and #21). Largest TC d = 0.14 (rapid vs classical), largest ELO d = 0.29: nothing reaches keep-separate, so each viable metric keeps one pooled band. 9 of 38 metrics are `zone_viable`, the same set as before (fork, pin and mate both ways, hanging both ways, discovered attack allowed); the other 29 stay band-less (D-11, D-16).

**Owner decision (2026-12-09, plan 252-09 Task 2): adopt the generated bands.** The served bands below are `tactic_delta_zones.py` as of this refresh, generated from this run's quartiles (never typed):

| family | orientation | served now (both zone TCs) | served before (2026-10-12) | pooled Q1, Q3 | % non-zero (2026-10-14 run) | TC verdict | ELO verdict | closed-form noise share |
|---|---|---:|---:|---|---|---|---|---:|
| fork | missed | ±2.17 | ±2.17 | −2.292, +2.041 | 78.5% (79.2%) | collapse (0.06) | collapse (0.02) | 124% |
| fork | allowed | ±3.65 | ±3.68 | −4.040, +3.252 | 94.0% (93.8%) | collapse (0.01) | collapse (0.15) | 110% |
| pin | missed | ±1.57 | ±1.66 | −1.538, +1.587 | 66.1% (66.1%) | collapse (0.05) | collapse (0.08) | 127% |
| pin | allowed | ±2.57 | ±2.46 | −3.000, +2.122 | 80.2% (80.0%) | collapse (0.04) | collapse (0.14) | 102% |
| discovered attack | allowed | ±1.29 | ±1.15 | −1.329, +1.235 | 58.3% (55.3%) | collapse (0.00) | collapse (0.06) | 131% |
| hanging | missed | ±1.39 | ±1.31 | −1.149, +1.613 | 61.2% (61.4%) | collapse (0.01) | collapse (0.18) | 160% |
| hanging | allowed | ±4.04 | ±4.08 | −5.000, +3.061 | 92.8% (92.8%) | collapse (0.05) | collapse (0.19) | 112% |
| mate | missed | ±3.54 | ±2.54 | −3.000, +4.071 | 87.1% (78.9%) | collapse (0.04) | collapse (0.13) | 119% |
| mate | allowed | ±9.70 | ±5.55 | −12.000, +7.398 | 98.3% (95.8%) | collapse (0.05) | collapse (0.15) | 80% |

**Mate moves most.** The median allowed-mate count per user rises from 7 to 13 (non-zero 95.8% to 98.3%) and the missed-mate count from 2 to 3 (non-zero 78.9% to 87.1%), so both mate bands widen. Most likely cause: the mate-tag fixes in the retag (the forced-mate flag read the wrong eval row and mate in 1 was stripped, #19), not the line repair itself; not checked separately. Every other band moves by at most 0.14 per 100 games, inside the noise.

Blitz and bullet tactic bullets still read the rapid band (ZONE_TC_FOR) until their lane tranches finish.

### 5.14 Viability Diagnostic (D-06)

> All analyzed games count (clean games = a 0 delta); the per-cell `users_total` =
> user×(ELO,TC) rows of that basis, not distinct users.
> Flags rare numerators so the registry author can assess CI-width adequacy.
> Non-zero = user has ≥1 player event of this tag over their ≥20 analyzed games.
> `zone_viable` = pooled IQR not degenerate (p25 < p75) AND pct_nonzero ≥ 50%.
> `median_events_per_user` is a RAW, unscaled count (player events of this tag
> totalled over the user's analyzed games) — NOT a per-100-moves rate, unlike the
> §5.1–5.12 zone columns. It gauges raw event volume for CI-width adequacy.
> Tactic rows count player events of that family and orientation over the user's games.

#### Whole-cohort basis

**Cohort**: 1,375,343 analyzed games across 4,902 user×(ELO,TC) cells (3,584 distinct users).

Flaw metrics:

| metric | users_contributing | users_total | pct_nonzero | median_events_per_user | degenerate_iqr | zone_viable |
|---|---:|---:|---:|---:|---:|---:|
| mistake | 4897 | 4902 | 99.9% | 136.0 | no | yes |
| blunder | 4899 | 4902 | 99.9% | 197.0 | no | yes |
| low_clock | 3924 | 4902 | 80.0% | 8.0 | no | yes |
| hasty | 4880 | 4902 | 99.6% | 66.0 | no | yes |
| unrushed | 4899 | 4902 | 99.9% | 237.0 | no | yes |
| opening | 4886 | 4902 | 99.7% | 55.0 | no | yes |
| middlegame | 4901 | 4902 | 100.0% | 165.0 | no | yes |
| endgame_phase | 4885 | 4902 | 99.7% | 94.0 | no | yes |
| miss | 4896 | 4902 | 99.9% | 106.0 | no | yes |
| lucky | 4885 | 4902 | 99.7% | 69.0 | no | yes |
| reversed | 4758 | 4902 | 97.1% | 14.0 | no | yes |
| squandered | 4851 | 4902 | 99.0% | 24.0 | no | yes |

Tempo x phase cells:

| metric | users_contributing | users_total | pct_nonzero | median_events_per_user | degenerate_iqr | zone_viable |
|---|---:|---:|---:|---:|---:|---:|
| low_clock__opening | 107 | 4902 | 2.2% | 0.0 | yes | no |
| hasty__opening | 4708 | 4902 | 96.0% | 14.0 | no | yes |
| unrushed__opening | 4870 | 4902 | 99.3% | 36.0 | no | yes |
| low_clock__middlegame | 2524 | 4902 | 51.5% | 1.0 | no | yes |
| hasty__middlegame | 4808 | 4902 | 98.1% | 22.0 | no | yes |
| unrushed__middlegame | 4891 | 4902 | 99.8% | 133.0 | no | yes |
| low_clock__endgame_phase | 3827 | 4902 | 78.1% | 6.0 | no | yes |
| hasty__endgame_phase | 4799 | 4902 | 97.9% | 25.0 | no | yes |
| unrushed__endgame_phase | 4851 | 4902 | 99.0% | 52.0 | no | yes |

#### Full-analysis lane

**Cohort**: 138,104 analyzed games across 2,006 user×(ELO,TC) cells (1,590 distinct users).

Tactic metrics:

| metric | users_contributing | users_total | pct_nonzero | median_events_per_user | degenerate_iqr | zone_viable |
|---|---:|---:|---:|---:|---:|---:|
| tactic_fork_missed | 1575 | 2006 | 78.5% | 2.0 | no | yes |
| tactic_fork_allowed | 1886 | 2006 | 94.0% | 5.0 | no | yes |
| tactic_skewer_missed | 429 | 2006 | 21.4% | 0.0 | yes | no |
| tactic_skewer_allowed | 706 | 2006 | 35.2% | 0.0 | no | no |
| tactic_pin_missed | 1325 | 2006 | 66.1% | 1.0 | no | yes |
| tactic_pin_allowed | 1608 | 2006 | 80.2% | 2.0 | no | yes |
| tactic_x_ray_missed | 21 | 2006 | 1.0% | 0.0 | yes | no |
| tactic_x_ray_allowed | 31 | 2006 | 1.5% | 0.0 | yes | no |
| tactic_double_check_missed | 60 | 2006 | 3.0% | 0.0 | yes | no |
| tactic_double_check_allowed | 136 | 2006 | 6.8% | 0.0 | yes | no |
| tactic_discovered_check_missed | 433 | 2006 | 21.6% | 0.0 | yes | no |
| tactic_discovered_check_allowed | 785 | 2006 | 39.1% | 0.0 | no | no |
| tactic_discovered_attack_missed | 833 | 2006 | 41.5% | 0.0 | no | no |
| tactic_discovered_attack_allowed | 1169 | 2006 | 58.3% | 1.0 | no | yes |
| tactic_trapped_piece_missed | 527 | 2006 | 26.3% | 0.0 | yes | no |
| tactic_trapped_piece_allowed | 815 | 2006 | 40.6% | 0.0 | no | no |
| tactic_hanging_missed | 1227 | 2006 | 61.2% | 1.0 | no | yes |
| tactic_hanging_allowed | 1861 | 2006 | 92.8% | 6.0 | no | yes |
| tactic_mate_missed | 1747 | 2006 | 87.1% | 3.0 | no | yes |
| tactic_mate_allowed | 1972 | 2006 | 98.3% | 13.0 | no | yes |
| tactic_deflection_missed | 460 | 2006 | 22.9% | 0.0 | yes | no |
| tactic_deflection_allowed | 737 | 2006 | 36.7% | 0.0 | no | no |
| tactic_intermezzo_missed | 243 | 2006 | 12.1% | 0.0 | yes | no |
| tactic_intermezzo_allowed | 371 | 2006 | 18.5% | 0.0 | yes | no |
| tactic_interference_missed | 101 | 2006 | 5.0% | 0.0 | yes | no |
| tactic_interference_allowed | 151 | 2006 | 7.5% | 0.0 | yes | no |
| tactic_capturing_defender_missed | 164 | 2006 | 8.2% | 0.0 | yes | no |
| tactic_capturing_defender_allowed | 273 | 2006 | 13.6% | 0.0 | yes | no |
| tactic_attraction_missed | 602 | 2006 | 30.0% | 0.0 | yes | no |
| tactic_attraction_allowed | 836 | 2006 | 41.7% | 0.0 | no | no |
| tactic_sacrifice_missed | 664 | 2006 | 33.1% | 0.0 | yes | no |
| tactic_sacrifice_allowed | 653 | 2006 | 32.6% | 0.0 | yes | no |
| tactic_en_passant_missed | 137 | 2006 | 6.8% | 0.0 | yes | no |
| tactic_en_passant_allowed | 209 | 2006 | 10.4% | 0.0 | yes | no |
| tactic_under_promotion_missed | 4 | 2006 | 0.2% | 0.0 | yes | no |
| tactic_under_promotion_allowed | 9 | 2006 | 0.4% | 0.0 | yes | no |
| tactic_promotion_missed | 238 | 2006 | 11.9% | 0.0 | yes | no |
| tactic_promotion_allowed | 473 | 2006 | 23.6% | 0.0 | yes | no |

#### Viability reading

Whole cohort: 12 of 12 flaw metrics are viable; the thinnest is low_clock at 80.0% non-zero. 8 of the 9 tempo x phase cells are viable; low_clock x opening (2.2%, degenerate IQR) is not. Lane: 9 of 38 tactic metrics are viable, as in the 2026-10-14 run.

### 5.15 Noise-only IQR Summary

> Noise-only IQR = `1.349 * sqrt(mean over user-cells of var(per-game delta) / n_games)`:
> the IQR per-user values would show if every user had the same true gap. A share near
> or above 100% means the band is mostly sampling noise. Reported, not applied.

#### Whole-cohort basis (flaw metrics and tempo x phase cells, per 100 moves)

| metric | observed IQR | noise-only IQR | noise share |
|---|---:|---:|---:|
| mistake | 0.499pp | 0.637pp | 128% |
| blunder | 0.604pp | 0.676pp | 112% |
| low_clock | 0.135pp | 0.185pp | 137% |
| hasty | 0.582pp | 0.644pp | 111% |
| unrushed | 0.869pp | 0.749pp | 86% |
| opening | 0.371pp | 0.626pp | 169% |
| middlegame | 0.510pp | 0.567pp | 111% |
| endgame_phase | 0.233pp | 0.282pp | 121% |
| miss | 0.263pp | 0.415pp | 158% |
| lucky | 0.217pp | 0.358pp | 165% |
| reversed | 0.102pp | 0.187pp | 183% |
| squandered | 0.176pp | 0.267pp | 152% |
| low_clock__opening | 0.000pp | 0.038pp | n/a |
| hasty__opening | 0.247pp | 0.491pp | 199% |
| unrushed__opening | 0.313pp | 0.474pp | 152% |
| low_clock__middlegame | 0.035pp | 0.108pp | 307% |
| hasty__middlegame | 0.271pp | 0.345pp | 128% |
| unrushed__middlegame | 0.513pp | 0.512pp | 100% |
| low_clock__endgame_phase | 0.100pp | 0.140pp | 140% |
| hasty__endgame_phase | 0.153pp | 0.198pp | 130% |
| unrushed__endgame_phase | 0.213pp | 0.244pp | 115% |

#### Full-analysis lane (tactic metrics, per 100 games)

| metric | observed IQR | noise-only IQR | noise share |
|---|---:|---:|---:|
| tactic_fork_missed | 4.33 | 5.35 | 124% |
| tactic_fork_allowed | 7.29 | 8.03 | 110% |
| tactic_skewer_missed | 0.00 | 1.71 | n/a |
| tactic_skewer_allowed | 1.00 | 2.37 | 237% |
| tactic_pin_missed | 3.13 | 3.95 | 127% |
| tactic_pin_allowed | 5.12 | 5.22 | 102% |
| tactic_x_ray_missed | 0.00 | 0.34 | n/a |
| tactic_x_ray_allowed | 0.00 | 0.32 | n/a |
| tactic_double_check_missed | 0.00 | 0.62 | n/a |
| tactic_double_check_allowed | 0.00 | 0.92 | n/a |
| tactic_discovered_check_missed | 0.00 | 1.72 | n/a |
| tactic_discovered_check_allowed | 1.00 | 2.51 | 251% |
| tactic_discovered_attack_missed | 2.00 | 2.63 | 131% |
| tactic_discovered_attack_allowed | 2.56 | 3.36 | 131% |
| tactic_trapped_piece_missed | 0.00 | 1.88 | n/a |
| tactic_trapped_piece_allowed | 2.00 | 2.42 | 121% |
| tactic_hanging_missed | 2.76 | 4.43 | 160% |
| tactic_hanging_allowed | 8.06 | 9.06 | 112% |
| tactic_mate_missed | 7.07 | 8.42 | 119% |
| tactic_mate_allowed | 19.40 | 15.45 | 80% |
| tactic_deflection_missed | 0.00 | 1.74 | n/a |
| tactic_deflection_allowed | 1.00 | 2.33 | 233% |
| tactic_intermezzo_missed | 0.00 | 1.18 | n/a |
| tactic_intermezzo_allowed | 0.00 | 1.43 | n/a |
| tactic_interference_missed | 0.00 | 0.74 | n/a |
| tactic_interference_allowed | 0.00 | 0.91 | n/a |
| tactic_capturing_defender_missed | 0.00 | 0.90 | n/a |
| tactic_capturing_defender_allowed | 0.00 | 1.32 | n/a |
| tactic_attraction_missed | 0.00 | 2.03 | n/a |
| tactic_attraction_allowed | 2.00 | 2.44 | 122% |
| tactic_sacrifice_missed | 0.00 | 2.15 | n/a |
| tactic_sacrifice_allowed | 0.00 | 2.14 | n/a |
| tactic_en_passant_missed | 0.00 | 0.76 | n/a |
| tactic_en_passant_allowed | 0.00 | 0.99 | n/a |
| tactic_under_promotion_missed | 0.00 | 0.18 | n/a |
| tactic_under_promotion_allowed | 0.00 | 0.22 | n/a |
| tactic_promotion_missed | 0.00 | 1.12 | n/a |
| tactic_promotion_allowed | 0.00 | 1.72 | n/a |

#### Noise reading

The closed-form noise-only IQR assumes every user-cell has the same sampling variance. On the whole cohort per-cell game counts range from 20 to 1000, so a few small cells dominate the mean variance and the closed form overstates the noise (shares of 86% to 183% for the flaw metrics). A like-for-like check that draws each user-cell's noise from its own variance (`temp/261014-rux/noise_compare.py`, 200 draws, re-run 2026-12-09 on this snapshot) gives these simulated noise shares of the observed IQR per TC, on both bases:

| metric | whole cohort (bullet / blitz / rapid / classical) | lane (rapid / classical) |
|---|---|---|
| mistake | 67% / 67% / 70% / 72% | 79% / 82% |
| blunder | 56% / 58% / 59% / 69% | 78% / 77% |
| low_clock | 62% / 48% / 58% / 54% | 63% / 57% |
| hasty | 56% / 49% / 41% / 39% | 52% / 46% |
| unrushed | 50% / 52% / 47% / 42% | 65% / 49% |
| opening | 63% / 67% / 74% / 72% | 85% / 73% |
| middlegame | 62% / 63% / 65% / 72% | 80% / 80% |
| endgame_phase | 71% / 70% / 70% / 73% | 84% / 85% |
| miss | 83% / 82% / 84% / 80% | 91% / 84% |
| lucky | 94% / 82% / 85% / 86% | 92% / 86% |
| reversed | 87% / 75% / 76% / 86% | 86% / 85% |
| squandered | 80% / 76% / 83% / 78% | 88% / 82% |

Both bases are mostly noise for most metrics; the whole cohort is less noisy (median about 70% against about 81% on the lane), and it is the only basis with bullet and blitz. On the whole cohort, hasty and unrushed carry the most real between-user spread (39% to 56% noise). The IQR share is not a variance share: a 70% IQR share means about half of the variance is noise. Reported, not applied: no band is shrunk.

### 5.16 Tempo x Phase Crossed Cells

> Whole-cohort basis. One row per crossed cell (a flaw counts when it carries both
> the tempo tag and the phase tag). Same D-01 estimator as 5.1 to 5.12, per 100 moves.
> `n/a` = a thin TC level (<30 user-cells) or a verdict that could not be computed.

| tempo | phase | n | p25 | p50 | p75 | bullet p25 to p75 | blitz p25 to p75 | rapid p25 to p75 | classical p25 to p75 | TC max abs d | ELO max abs d | pct_nonzero | noise-only IQR | zone_viable |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| low_clock | opening | 4,901 | +0.000pp | +0.000pp | +0.000pp | +0.000pp to +0.000pp | +0.000pp to +0.000pp | +0.000pp to +0.000pp | +0.000pp to +0.000pp | 0.08 | 0.06 | 2.2% | 0.038pp | no |
| hasty | opening | 4,901 | −0.160pp | −0.019pp | +0.087pp | −0.087pp to +0.061pp | −0.106pp to +0.074pp | −0.205pp to +0.109pp | −0.627pp to +0.203pp | 0.37 | 0.20 | 96.0% | 0.491pp | yes |
| unrushed | opening | 4,901 | −0.146pp | +0.003pp | +0.166pp | −0.091pp to +0.121pp | −0.130pp to +0.129pp | −0.168pp to +0.189pp | −0.325pp to +0.378pp | 0.09 | 0.16 | 99.3% | 0.474pp | yes |
| low_clock | middlegame | 4,901 | −0.027pp | +0.000pp | +0.008pp | −0.024pp to +0.014pp | −0.036pp to +0.019pp | −0.023pp to +0.000pp | −0.019pp to +0.000pp | 0.09 | 0.14 | 51.5% | 0.108pp | yes |
| hasty | middlegame | 4,901 | −0.172pp | −0.016pp | +0.099pp | −0.062pp to +0.045pp | −0.104pp to +0.093pp | −0.288pp to +0.149pp | −0.604pp to +0.384pp | 0.25 | 0.16 | 98.1% | 0.345pp | yes |
| unrushed | middlegame | 4,901 | −0.259pp | +0.011pp | +0.254pp | −0.115pp to +0.188pp | −0.265pp to +0.198pp | −0.332pp to +0.258pp | −0.506pp to +0.612pp | 0.17 | 0.31 | 99.8% | 0.512pp | yes |
| low_clock | endgame_phase | 4,901 | −0.064pp | −0.003pp | +0.035pp | −0.045pp to +0.032pp | −0.086pp to +0.058pp | −0.069pp to +0.037pp | −0.045pp to +0.000pp | 0.07 | 0.07 | 78.1% | 0.140pp | yes |
| hasty | endgame_phase | 4,901 | −0.083pp | −0.003pp | +0.069pp | −0.039pp to +0.037pp | −0.059pp to +0.061pp | −0.143pp to +0.088pp | −0.201pp to +0.161pp | 0.16 | 0.03 | 97.9% | 0.198pp | yes |
| unrushed | endgame_phase | 4,901 | −0.110pp | +0.000pp | +0.103pp | −0.065pp to +0.068pp | −0.133pp to +0.088pp | −0.119pp to +0.114pp | −0.129pp to +0.182pp | 0.20 | 0.30 | 99.0% | 0.244pp | yes |

#### Served tempo x phase bands (per 100 moves, owner rule B)

Same rule as 5.1 to 5.12: each TC gets symmetric_band of its own Q1/Q3; a non-viable cell has no band in any TC (judged on the 99% CI alone, D-16). Served bands are the 2026-10-14 fit (`TEMPO_PHASE_ZONES`, not refreshed in Phase 252); the next column is what this run would give.

| cell | served (2026-10-14): bullet / blitz / rapid / classical | this run under rule B | viable now |
|---|---|---|---|
| low_clock x opening | none / none / none / none | none | no |
| hasty x opening | ±0.04 / ±0.08 / ±0.16 / ±0.42 | ±0.08 / ±0.09 / ±0.16 / ±0.42 | yes |
| unrushed x opening | ±0.06 / ±0.12 / ±0.18 / ±0.36 | ±0.11 / ±0.13 / ±0.18 / ±0.36 | yes |
| low_clock x middlegame | none / none / none / none | ±0.02 / ±0.03 / ±0.02 / ±0.01 | yes |
| hasty x middlegame | ±0.04 / ±0.10 / ±0.22 / ±0.48 | ±0.06 / ±0.10 / ±0.22 / ±0.50 | yes |
| unrushed x middlegame | ±0.11 / ±0.22 / ±0.30 / ±0.55 | ±0.16 / ±0.24 / ±0.30 / ±0.56 | yes |
| low_clock x endgame_phase | ±0.02 / ±0.07 / ±0.06 / ±0.03 | ±0.04 / ±0.08 / ±0.06 / ±0.03 | yes |
| hasty x endgame_phase | ±0.03 / ±0.06 / ±0.12 / ±0.17 | ±0.04 / ±0.06 / ±0.12 / ±0.19 | yes |
| unrushed x endgame_phase | ±0.05 / ±0.10 / ±0.12 / ±0.16 | ±0.07 / ±0.12 / ±0.12 / ±0.16 | yes |

**Viability change**: low_clock x middlegame (51.5% non-zero) would change band status under this run; the registry is not refreshed here, so this is a follow-up for the flaw-zone refresh.

---

## Top-axis collapse summary (HEADLINE DELIVERABLE)

| Metric | Subchapter | TC verdict (d_max) | ELO verdict (d_max) | Implication |
|---|---|---|---|---|
| MG-entry eval (centered) | 2.1 | collapse (0.17) | collapse (0.09) | Single symmetric ±30 cp band fits all cells |
| Non-Endgame Score | 3.1.1 | review (0.46) | collapse (0.10) | Classical tail; keep shared ±5pp band |
| EG-entry eval (uncentered) | 3.1.2 | collapse (0.13) | collapse (0.13) | Single 0-centered ±0.60 pawn band fits |
| Achievable Score (entry_xs) | 3.1.3 | collapse (0.12) | collapse (0.12) | Single [0.45, 0.55] band fits |
| EG Score (per-user, EG-only) | 3.1.4 | review (0.21) | review (0.35) | ELO tail residual — known D-01 confound; keep |
| Achievable Score Gap (paired) | 3.1.5 | collapse (0.14) | review (0.34) | Keep ±5pp |
| EG Score Gap (eg − non_eg) | 3.1.6 | review (0.37) | review (0.21) | Classical tail; keep ±10pp |
| Conversion (per-user rate) | 3.2.1 | **keep (0.90)** | **keep (0.50)** | Per-TC bands live; ELO on the keep threshold (0.502; 0.51 on 2026-08-18, 0.49 on 2026-12-09), ELO split stays deferred |
| Parity (per-user rate) | 3.2.1 | collapse (0.13) | review (0.21) | Per-TC bands (near-identical) |
| Recovery (per-user rate) | 3.2.1 | **keep (0.84)** | review (0.26) | Per-TC bands live |
| Endgame Skill (composite) | 3.2.1 | — | — | **Retracted Phase 87.4** — no band |
| Section-2 Conversion ΔES | 3.2.2 | **keep (1.27)** | **keep (1.38)** | Off-zero scalar (pooled); per-axis deferred |
| Section-2 Parity ΔES | 3.2.2 | review (0.21) | review (0.32) | Keep scalar ±0.04 (TC was collapse 0.16 before the move) |
| Section-2 Recovery ΔES | 3.2.2 | **keep (1.67)** | **keep (0.96)** | Off-zero scalar; per-axis deferred |
| Section-2 Skill ΔES | 3.2.2 | — | — | **Retracted Phase 87.4** — no band |
| Clock-diff % at EG entry | 3.3.1 | review (0.24) | collapse (0.17) | Keep ±5% |
| Clock-gap fraction | 3.3.1 | review | collapse (0.17) | Live (−0.065, +0.047) matches |
| Net-timeout rate | 3.3.1 | collapse (0.09) | review (0.28) | Keep ±5pp |
| Time-pressure curve (per-bucket) | 3.3.2 | review @tb0 (0.39) → collapse | collapse | TC overlay at extreme pressure |
| Score per pressure quintile Q0 | 3.3.3 | **keep (0.75)** | **keep (0.56)** | Per-(TC×Q) bands; Q0 strongest |
| Score per pressure quintile Q1 | 3.3.3 | review (0.32) | collapse (0.15) | Per-(TC×Q) band |
| Score per pressure quintile Q2 | 3.3.3 | review (0.46) | review (0.25) | Per-(TC×Q) band |
| Score per pressure quintile Q3 | 3.3.3 | review (0.40) | review (0.34) | Per-(TC×Q) band |
| Score per pressure quintile Q4 | 3.3.3 | collapse (0.19) | review (0.31) | Per-(TC×Q) band |
| Per-class score (pooled) | 3.4.1 | collapse (across class) | — | Class-effect on score is flat |
| Per-class conversion | 3.4.1 | **keep (1.15–1.55)** | review | **Flag: stratify per-(class×TC)** |
| Per-class recovery | 3.4.1 | **keep (1.20–1.67)** | review (pawn keep 0.70) | **Flag: stratify per-(class×TC)** |
| Per-class per-span ΔES Score Gap | 3.4.2 | collapse (≤0.19) | review (≤0.31) | Keep per-class bands |
| Endgame Type redundancy | 3.4.3 | r=0.107 | — | Keep all three signals |
| **Mistakes** | **5.1** | **collapse (0.19)** | **collapse (0.12)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.10, blitz ±0.21, rapid ±0.29, classical ±0.48; this run bullet ±0.16, blitz ±0.23, rapid ±0.29, classical ±0.48; per-TC IQR ratio 3.1x** |
| **Blunders** | **5.2** | **review (0.23)** | **collapse (0.14)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.13, blitz ±0.25, rapid ±0.34, classical ±0.53; this run bullet ±0.20, blitz ±0.28, rapid ±0.35, classical ±0.52; per-TC IQR ratio 2.7x** |
| **Low-Clock Flaws** | **5.3** | **collapse (0.08)** | **collapse (0.11)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.03, blitz ±0.10, rapid ±0.07, classical ±0.04; this run bullet ±0.06, blitz ±0.11, rapid ±0.07, classical ±0.04; per-TC IQR ratio 3.0x** |
| **Hasty Flaws** | **5.4** | **review (0.35)** | **collapse (0.17)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.08, blitz ±0.19, rapid ±0.43, classical ±0.91; this run bullet ±0.13, blitz ±0.22, rapid ±0.44, classical ±0.92; per-TC IQR ratio 7.4x** |
| **Unrushed Flaws** | **5.5** | **collapse (0.18)** | **review (0.32)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.17, blitz ±0.36, rapid ±0.52, classical ±0.89; this run bullet ±0.27, blitz ±0.38, rapid ±0.52, classical ±0.90; per-TC IQR ratio 3.3x** |
| **Opening-Phase Flaws** | **5.6** | **review (0.30)** | **collapse (0.12)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.07, blitz ±0.15, rapid ±0.20, classical ±0.41; this run bullet ±0.13, blitz ±0.17, rapid ±0.20, classical ±0.41; per-TC IQR ratio 3.2x** |
| **Middlegame Flaws** | **5.7** | **review (0.24)** | **review (0.23)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.12, blitz ±0.23, rapid ±0.30, classical ±0.42; this run bullet ±0.17, blitz ±0.24, rapid ±0.30, classical ±0.44; per-TC IQR ratio 2.7x** |
| **Endgame-Phase Flaws** | **5.8** | **collapse (0.15)** | **review (0.31)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.05, blitz ±0.11, rapid ±0.14, classical ±0.19; this run bullet ±0.08, blitz ±0.11, rapid ±0.14, classical ±0.20; per-TC IQR ratio 2.7x** |
| **Missed-Win Flaws** | **5.9** | **collapse (0.07)** | **collapse (0.03)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.06, blitz ±0.12, rapid ±0.15, classical ±0.25; this run bullet ±0.09, blitz ±0.12, rapid ±0.15, classical ±0.26; per-TC IQR ratio 2.9x** |
| **Lucky-Escape Flaws** | **5.10** | **collapse (0.06)** | **collapse (0.03)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.05, blitz ±0.10, rapid ±0.12, classical ±0.20; this run bullet ±0.07, blitz ±0.10, rapid ±0.12, classical ±0.20; per-TC IQR ratio 2.8x** |
| **Reversed Advantage Flaws** | **5.11** | **collapse (0.03)** | **collapse (0.10)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.03, blitz ±0.05, rapid ±0.06, classical ±0.09; this run bullet ±0.04, blitz ±0.05, rapid ±0.06, classical ±0.09; per-TC IQR ratio 2.6x** |
| **Squandered Win Flaws** | **5.12** | **collapse (0.05)** | **collapse (0.08)** | **Per-TC bands (rule B, served since 2026-10-14): bullet ±0.04, blitz ±0.08, rapid ±0.10, classical ±0.16; this run bullet ±0.07, blitz ±0.09, rapid ±0.10, classical ±0.16; per-TC IQR ratio 2.6x** |
| **Tempo x phase cells** | **5.16** | **collapse/review (<= 0.37)** | **collapse/review (<= 0.31)** | **8 cells viable in this run; served per-TC bands for 7 (low_clock x opening and low_clock x middlegame band-less in the served registry, low_clock x middlegame newly viable: follow-up)** |
| **Tactic fork (missed)** | **5.13** | **collapse (0.06)** | **collapse (0.02)** | **Pooled band [−2.29, +2.04] per 100 games, served ±2.17; noise share 124%** |
| **Tactic fork (allowed)** | **5.13** | **collapse (0.01)** | **collapse (0.15)** | **Pooled band [−4.04, +3.25] per 100 games, served ±3.65; noise share 110%** |
| **Tactic pin (missed)** | **5.13** | **collapse (0.05)** | **collapse (0.08)** | **Pooled band [−1.54, +1.59] per 100 games, served ±1.57; noise share 127%** |
| **Tactic pin (allowed)** | **5.13** | **collapse (0.04)** | **collapse (0.14)** | **Pooled band [−3.00, +2.12] per 100 games, served ±2.57; noise share 102%** |
| **Tactic discovered attack (allowed)** | **5.13** | **collapse (0.00)** | **collapse (0.06)** | **Pooled band [−1.33, +1.24] per 100 games, served ±1.29; noise share 131%** |
| **Tactic hanging (missed)** | **5.13** | **collapse (0.01)** | **collapse (0.18)** | **Pooled band [−1.15, +1.61] per 100 games, served ±1.39; noise share 160%** |
| **Tactic hanging (allowed)** | **5.13** | **collapse (0.05)** | **collapse (0.19)** | **Pooled band [−5.00, +3.06] per 100 games, served ±4.04; noise share 112%** |
| **Tactic mate (missed)** | **5.13** | **collapse (0.04)** | **collapse (0.13)** | **Pooled band [−3.00, +4.07] per 100 games, served ±3.54; noise share 119%** |
| **Tactic mate (allowed)** | **5.13** | **collapse (0.05)** | **collapse (0.15)** | **Pooled band [−12.00, +7.40] per 100 games, served ±9.70; noise share 80%** |
| **Tactic, other 29 metrics** | **5.13** | **collapse (<= 0.14)** | **collapse/review (<= 0.29)** | **`has_zone = false`: degenerate IQR or under 50% non-zero; band-less** |

---

## Recommended thresholds summary

| Metric | Subchapter | Code constant | Currently set | Recommended | Collapse verdict | Action |
|---|---|---|---|---|---|---|
| MG-entry baseline | 2.1 | `EVAL_BASELINE_PAWNS_WHITE` | `+0.25` | `+0.25` (meas. +24.51 cp; +25.35 before the move) | — | **keep** |
| MG-entry neutral | 2.1 | `EVAL_NEUTRAL_MIN/MAX_PAWNS` | `±0.30` | `±0.30` | TC+ELO collapse | **keep** |
| MG-entry domain | 2.1 | `EVAL_BULLET_DOMAIN_PAWNS` | `1.5` | `1.5` | — | **keep** |
| Non-EG score band | 3.1.1 | `SCORE_BULLET_NEUTRAL_*` (shared) | `±0.05` | `±0.05` | TC review / ELO collapse | **keep** |
| EG-entry eval neutral | 3.1.2 | `entry_eval_pawns` (ENDGAME_ENTRY_EVAL) | `±0.60` | `±0.60` (IQR [−0.57,+0.78]) | TC+ELO collapse | **keep** |
| EG-entry eval domain | 3.1.2 | `ENDGAME_ENTRY_EVAL_DOMAIN_PAWNS` | `2.25` | `2.25` | — | **keep** |
| Achievable Score band | 3.1.3 | `entry_expected_score` | `(0.45, 0.55)` | `(0.45, 0.55)` | TC+ELO collapse | **keep** |
| EG Score band | 3.1.4 | `endgame_score` | `(0.45, 0.55)` | `(0.45, 0.55)` | TC+ELO review | **keep** |
| Achievable Score Gap | 3.1.5 | `achievable_score_gap` | `(−0.05, +0.05)` | `(−0.05, +0.05)` | TC collapse / ELO review | **keep** |
| EG Score Gap | 3.1.6 | `score_gap` | `(−0.10, +0.10)` | `(−0.10, +0.10)` | TC+ELO review | **keep** |
| Conversion rate band | 3.2.1 | `TC_METRIC_BANDS[*].conv_rate` | per-TC | per-TC (within 0.8pp of IQR) | TC keep / ELO keep (0.50, deferred) | **keep per-TC** |
| Parity rate band | 3.2.1 | `TC_METRIC_BANDS[*].parity_rate` | per-TC | per-TC (matches IQR) | TC collapse / ELO review | **keep per-TC** |
| Recovery rate band | 3.2.1 | `TC_METRIC_BANDS[*].recov_rate` | per-TC | per-TC (matches IQR) | TC keep / ELO review | **keep per-TC** |
| Section-2 Conv ΔES | 3.2.2 | `score_gap_conv` | `(−0.11, 0.00)` | `(−0.11, 0.00)` | TC+ELO keep | **keep** (off-zero, scalar) |
| Section-2 Parity ΔES | 3.2.2 | `score_gap_parity` | `(−0.04, +0.04)` | `(−0.04, +0.04)` | TC review / ELO review | **keep** |
| Section-2 Recov ΔES | 3.2.2 | `score_gap_recov` | `(+0.01, +0.11)` | `(+0.01, +0.11)` | TC+ELO keep | **keep** (off-zero, scalar) |
| Clock-diff % band | 3.3.1 | `NEUTRAL_PCT_THRESHOLD` | `5.0` | `5.0` | TC review / ELO collapse | **keep** |
| Clock-gap-fraction band | 3.3.1 | `clock_gap_pct` | `(−0.065, +0.047)` | `(−0.0635, +0.0483)` | review/collapse | **keep** (matches ≤0.2pp) |
| Net-timeout band | 3.3.1 | `NEUTRAL_TIMEOUT_THRESHOLD` | `5.0` | `5.0` | TC collapse / ELO review | **keep** |
| Time-pressure curve | 3.3.2 | display-only | n/a | n/a | TC keep @tb0 / ELO collapse | **stratify TC at extreme pressure** |
| Pressure-bin score | 3.3.3 | `PRESSURE_BIN_SCORE_NEUTRAL_ZONES` | per-(TC×Q), ±0.06 cap | per-(TC×Q) (reproduces) | Q0 TC+ELO keep | **keep per-(TC×Q)** |
| Per-class score-bullet | 3.4.1 | `SCORE_BULLET_NEUTRAL_*` (global) | `±0.05` | `±0.05` global | collapse across class | **keep global** |
| Per-class conversion | 3.4.1 | `PER_CLASS_GAUGE_ZONES[*].conversion` | per-class | per-(class×TC) | TC keep / ELO review | **flag: stratify per-TC** |
| Per-class recovery | 3.4.1 | `PER_CLASS_GAUGE_ZONES[*].recovery` | per-class | per-(class×TC) | TC keep / ELO review/keep | **flag: stratify per-TC** |
| Per-class achievable_score_gap | 3.4.2 | `PER_CLASS_GAUGE_ZONES[*].achievable_score_gap` | per-class | within ~1pp of measured | TC collapse / ELO review | **keep all 6** |
| Global type-gap default | 3.4.2 | `endgame_type_achievable_score_gap` | `(−0.04, +0.04)` | `(−0.04, +0.04)` | TC collapse / ELO review | **keep** |
| EG Type chart inventory | 3.4.3 | `EndgameTypeCard.tsx` layout | Score + Gap + WDL (+Conv/Recov) | keep all 3 (r=0.107) | n/a | **keep layout** (no constant) |
| Flaw delta mistake | 5.1 | `FLAW_DELTA_ZONES['mistake']` (per TC) | bullet ±0.10, blitz ±0.21, rapid ±0.29, classical ±0.48 | bullet ±0.16, blitz ±0.23, rapid ±0.29, classical ±0.48 | TC collapse / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta blunder | 5.2 | `FLAW_DELTA_ZONES['blunder']` (per TC) | bullet ±0.13, blitz ±0.25, rapid ±0.34, classical ±0.53 | bullet ±0.20, blitz ±0.28, rapid ±0.35, classical ±0.52 | TC review / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta low_clock | 5.3 | `FLAW_DELTA_ZONES['low_clock']` (per TC) | bullet ±0.03, blitz ±0.10, rapid ±0.07, classical ±0.04 | bullet ±0.06, blitz ±0.11, rapid ±0.07, classical ±0.04 | TC collapse / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta hasty | 5.4 | `FLAW_DELTA_ZONES['hasty']` (per TC) | bullet ±0.08, blitz ±0.19, rapid ±0.43, classical ±0.91 | bullet ±0.13, blitz ±0.22, rapid ±0.44, classical ±0.92 | TC review / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta unrushed | 5.5 | `FLAW_DELTA_ZONES['unrushed']` (per TC) | bullet ±0.17, blitz ±0.36, rapid ±0.52, classical ±0.89 | bullet ±0.27, blitz ±0.38, rapid ±0.52, classical ±0.90 | TC collapse / ELO review | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta opening | 5.6 | `FLAW_DELTA_ZONES['opening']` (per TC) | bullet ±0.07, blitz ±0.15, rapid ±0.20, classical ±0.41 | bullet ±0.13, blitz ±0.17, rapid ±0.20, classical ±0.41 | TC review / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta middlegame | 5.7 | `FLAW_DELTA_ZONES['middlegame']` (per TC) | bullet ±0.12, blitz ±0.23, rapid ±0.30, classical ±0.42 | bullet ±0.17, blitz ±0.24, rapid ±0.30, classical ±0.44 | TC review / ELO review | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta endgame_phase | 5.8 | `FLAW_DELTA_ZONES['endgame_phase']` (per TC) | bullet ±0.05, blitz ±0.11, rapid ±0.14, classical ±0.19 | bullet ±0.08, blitz ±0.11, rapid ±0.14, classical ±0.20 | TC collapse / ELO review | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta miss | 5.9 | `FLAW_DELTA_ZONES['miss']` (per TC) | bullet ±0.06, blitz ±0.12, rapid ±0.15, classical ±0.25 | bullet ±0.09, blitz ±0.12, rapid ±0.15, classical ±0.26 | TC collapse / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta lucky | 5.10 | `FLAW_DELTA_ZONES['lucky']` (per TC) | bullet ±0.05, blitz ±0.10, rapid ±0.12, classical ±0.20 | bullet ±0.07, blitz ±0.10, rapid ±0.12, classical ±0.20 | TC collapse / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta reversed | 5.11 | `FLAW_DELTA_ZONES['reversed']` (per TC) | bullet ±0.03, blitz ±0.05, rapid ±0.06, classical ±0.09 | bullet ±0.04, blitz ±0.05, rapid ±0.06, classical ±0.09 | TC collapse / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Flaw delta squandered | 5.12 | `FLAW_DELTA_ZONES['squandered']` (per TC) | bullet ±0.04, blitz ±0.08, rapid ±0.10, classical ±0.16 | bullet ±0.07, blitz ±0.09, rapid ±0.10, classical ±0.16 | TC collapse / ELO collapse | **keep served** (flaw zones not refreshed in Phase 252) |
| Tempo x phase low_clock x opening | 5.16 | `TEMPO_PHASE_ZONES[('low_clock', 'opening')]` | none | `None` | n/a | **keep served** (not refreshed in Phase 252) |
| Tempo x phase hasty x opening | 5.16 | `TEMPO_PHASE_ZONES[('hasty', 'opening')]` | bullet ±0.04, blitz ±0.08, rapid ±0.16, classical ±0.42 | bullet ±0.08, blitz ±0.09, rapid ±0.16, classical ±0.42 | n/a | **keep served** (not refreshed in Phase 252) |
| Tempo x phase unrushed x opening | 5.16 | `TEMPO_PHASE_ZONES[('unrushed', 'opening')]` | bullet ±0.06, blitz ±0.12, rapid ±0.18, classical ±0.36 | bullet ±0.11, blitz ±0.13, rapid ±0.18, classical ±0.36 | n/a | **keep served** (not refreshed in Phase 252) |
| Tempo x phase low_clock x middlegame | 5.16 | `TEMPO_PHASE_ZONES[('low_clock', 'middlegame')]` | none | bullet ±0.02, blitz ±0.03, rapid ±0.02, classical ±0.01 | n/a | **keep served** (not refreshed in Phase 252) |
| Tempo x phase hasty x middlegame | 5.16 | `TEMPO_PHASE_ZONES[('hasty', 'middlegame')]` | bullet ±0.04, blitz ±0.10, rapid ±0.22, classical ±0.48 | bullet ±0.06, blitz ±0.10, rapid ±0.22, classical ±0.50 | n/a | **keep served** (not refreshed in Phase 252) |
| Tempo x phase unrushed x middlegame | 5.16 | `TEMPO_PHASE_ZONES[('unrushed', 'middlegame')]` | bullet ±0.11, blitz ±0.22, rapid ±0.30, classical ±0.55 | bullet ±0.16, blitz ±0.24, rapid ±0.30, classical ±0.56 | n/a | **keep served** (not refreshed in Phase 252) |
| Tempo x phase low_clock x endgame_phase | 5.16 | `TEMPO_PHASE_ZONES[('low_clock', 'endgame_phase')]` | bullet ±0.02, blitz ±0.07, rapid ±0.06, classical ±0.03 | bullet ±0.04, blitz ±0.08, rapid ±0.06, classical ±0.03 | n/a | **keep served** (not refreshed in Phase 252) |
| Tempo x phase hasty x endgame_phase | 5.16 | `TEMPO_PHASE_ZONES[('hasty', 'endgame_phase')]` | bullet ±0.03, blitz ±0.06, rapid ±0.12, classical ±0.17 | bullet ±0.04, blitz ±0.06, rapid ±0.12, classical ±0.19 | n/a | **keep served** (not refreshed in Phase 252) |
| Tempo x phase unrushed x endgame_phase | 5.16 | `TEMPO_PHASE_ZONES[('unrushed', 'endgame_phase')]` | bullet ±0.05, blitz ±0.10, rapid ±0.12, classical ±0.16 | bullet ±0.07, blitz ±0.12, rapid ±0.12, classical ±0.16 | n/a | **keep served** (not refreshed in Phase 252) |
| Tactic delta fork missed | 5.13 | `TACTIC_DELTA_ZONES` (fork_missed) | ±2.17 both zone TCs | ±2.17 both zone TCs (Q1, Q3 −2.292, +2.041) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta fork allowed | 5.13 | `TACTIC_DELTA_ZONES` (fork_allowed) | ±3.68 both zone TCs | ±3.65 both zone TCs (Q1, Q3 −4.040, +3.252) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta pin missed | 5.13 | `TACTIC_DELTA_ZONES` (pin_missed) | ±1.66 both zone TCs | ±1.57 both zone TCs (Q1, Q3 −1.538, +1.587) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta pin allowed | 5.13 | `TACTIC_DELTA_ZONES` (pin_allowed) | ±2.46 both zone TCs | ±2.57 both zone TCs (Q1, Q3 −3.000, +2.122) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta discovered attack allowed | 5.13 | `TACTIC_DELTA_ZONES` (discovered_attack_allowed) | ±1.15 both zone TCs | ±1.29 both zone TCs (Q1, Q3 −1.329, +1.235) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta hanging missed | 5.13 | `TACTIC_DELTA_ZONES` (hanging_missed) | ±1.31 both zone TCs | ±1.39 both zone TCs (Q1, Q3 −1.149, +1.613) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta hanging allowed | 5.13 | `TACTIC_DELTA_ZONES` (hanging_allowed) | ±4.08 both zone TCs | ±4.04 both zone TCs (Q1, Q3 −5.000, +3.061) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta mate missed | 5.13 | `TACTIC_DELTA_ZONES` (mate_missed) | ±2.54 both zone TCs | ±3.54 both zone TCs (Q1, Q3 −3.000, +4.071) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta mate allowed | 5.13 | `TACTIC_DELTA_ZONES` (mate_allowed) | ±5.55 both zone TCs | ±9.70 both zone TCs (Q1, Q3 −12.000, +7.398) | TC collapse / ELO collapse | **refit** (owner accepts, Phase 252) |
| Tactic delta, other 29 metrics | 5.13 | `TACTIC_DELTA_ZONES` | none (band-less) | `None` (`has_zone = false`) | n/a | **keep band-less** |

[verdict thresholds: Cohen's d < 0.2 collapse, 0.2–0.5 review, ≥ 0.5 keep separate]
