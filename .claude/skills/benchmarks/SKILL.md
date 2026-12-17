---
name: benchmarks
description: Generate FlawChess population benchmarks from the benchmark DB. Computes per-user distributions for endgame metrics (score gap endgame vs non-endgame, Conversion/Parity/Recovery rates, the informational Endgame Skill composite, time pressure at endgame entry, time-pressure-vs-performance curves, per-endgame-class score and conv/recov rates), flaw-delta and tactic-motif zones (12 flaw + 9 tempo x phase metrics on the whole cohort with per-TC bands, 38 tactic metrics on the full-analysis lane; all you−opponent paired deltas), and whole-game Lichess analysis coverage per cell. Cells are 400-wide ELO buckets (800/1200/1600/2000/2400) from the cohort user's **rating at game time** (`games.white_rating`/`games.black_rating`, never the frozen selection-snapshot rating — see "Rating-lag selection bias" in chapter 1) × the 4 TC buckets (`benchmark_selected_users.tc_bucket`). Zone-calibrated metrics get a Cohen's-d collapse verdict per axis ({TC, ELO}) deciding between cell-specific zones and one global zone. Use when the user asks what's typical or baseline for a metric, about neutral zones / gauge ranges / threshold calibration, comparing time controls or rating bands, collapsing zones across TC or ELO, endgame-class breakdowns, you-vs-opponent flaw comparisons, or how many benchmark games carry Lichess analysis. Writes the latest markdown report to reports/benchmark/benchmarks-latest.md, rotating any prior latest file to reports/benchmark/benchmarks-YYYY-MM-DD.md based on its first-line date.
---

# Benchmarks

> **The production percentile chip uses a different methodology.** This skill describes the per-cohort analytical methodology used for `/benchmarks` reports — distribution exploration, neutral-zone calibration, "what's typical" breakdowns by (TC × ELO) bucket. The chip reads the cohort sliding-window registry `COHORT_PERCENTILE_CDF` in `app/services/global_percentile_cdf.py` (see §4 and the `scripts/gen_global_percentile_cdf.py` module docstring). The per-cohort stratification described in this skill remains correct for analysis; it just does not mirror what the chip computes.

Generate population-level benchmarks for FlawChess from the benchmark DB. The headline deliverable is a **per-metric collapse verdict** answering: does this metric need cell-specific zones across (TC × ELO), or can it use a single global zone?

The skill is organized into three chapters that mirror the FlawChess UI: **Chapter 1 — Stratified Sample** holds the cell-coverage methodology that every metric depends on; **Chapter 2 — Openings** holds calibrations that feed the Openings page; **Chapter 3 — Endgames** holds calibrations that feed the Endgames → Stats page, with subchapters in the same display order as the page's H2 sections (Overall Performance → Metrics and ELO → Time Pressure → Type Breakdown).

---

## Workflow (generator-driven — read this first)

> **The numbers come from a deterministic generator, not from running SQL by hand.** `scripts/gen_benchmarks.py` computes every distribution, marginal, IQR, Cohen's d, and correlation in §§1–4 directly against the benchmark DB and writes a structured artifact. Your job is to **narrate that artifact into the report**, not to re-run ~36 inline SQL blocks and hand-compute statistics. The per-subchapter SQL, building blocks, and methodology in `references/` are **reference** for *what the generator computes* (and for QA / narration) — you do not execute them by hand.

**The code/LLM seam.** Code emits numbers; you apply the fixed collapse-verdict thresholds and write the prose. The generator's output is validated against this report by `tests/scripts/benchmarks/test_chapter*_diff.py` (a numeric diff, within rounding). It does **not** apply verdict *words*, author recommendations, or assemble the final report — those are yours.

**Procedure for a full snapshot:**

1. **Start the benchmark DB.** `bin/benchmark_db.sh start`; wait for `(healthy)`. (Never run two heavy benchmark-DB scans concurrently — it can stop the container.)
2. **Run the generator.** `uv run python scripts/gen_benchmarks.py --db benchmark`. It writes the **gitignored intermediate** artifact pair `reports/benchmark/benchmarks-generated.json` (numbers) + `reports/benchmark/benchmarks-generated.md` (numeric chapter tables, in report order). This takes several minutes (heavy span scans in §3.2/§3.4); run it without a short timeout.
3. **Read the artifact.** The `.md` carries every per-subchapter table (pooled distribution, ELO/TC marginals, IQRs, per-axis Cohen's d **values**) already rendered per the Display-formatting rules. The `.json` is the same data machine-readable (chapter → `values_*`), including the `max_abs_d` per (metric, axis) you need for verdicts.
4. **Grep the live constants.** For each subchapter, grep the gauge constants per the **Live-threshold grep table** (below) into a "Currently set in code" block, so recommendations compare data-driven proposals against the live values. (The generator does not read frontend/zone code.)
5. **Apply the verdict thresholds.** For each metric/axis, map the emitted `max |d|` to a word via **Collapse verdict methodology → Verdict thresholds** (< 0.2 collapse / 0.2–0.5 review / ≥ 0.5 keep). This is the one place arithmetic becomes a word — it is deterministic; do not eyeball.
6. **Assemble `benchmarks-latest.md`.** For each chapter, open its file under `references/` (see **Chapter references**) for what its recommendations must cover. Build the header block (provenance + methodology notes), splice the generator's chapter tables in order, then author the per-subchapter **Recommendations** and the two headline summary tables (**Top-axis collapse summary**, **Recommended thresholds summary**) — the verdict words from step 5, the live values from step 4, the `Implication`/`Action` columns from your judgment. Follow **Report file layout** for the exact structure and **Display formatting** + the markdown-tables-not-prose hard rule for rendering.
7. **Rotate, then write.** Per **Report file layout**: if `reports/benchmark/benchmarks-latest.md` exists, rename it to `benchmarks-YYYY-MM-DD.md` (date from its first line; never overwrite an existing dated archive — overwrite latest in place if the dated file exists), then write the new snapshot to `benchmarks-latest.md`.

**QA the artifact (optional but cheap).** To confirm a chapter's numbers reproduce this report, run its diff gate — e.g. `uv run --active pytest tests/scripts/benchmarks/test_chapter3_4_diff.py -q` (DB up; one job at a time). A green gate means the generator's numbers match; a red gate is a port regression to fix in `scripts/benchmarks/`, not a number to transcribe around. Note: `tests/scripts/benchmarks/` is **excluded from normal `uv run pytest` runs** (`--ignore` in `pyproject.toml`) because the gates hit the heavy benchmark DB; run them on demand by passing an explicit path — `uv run pytest tests/scripts/benchmarks` for the whole gate, or a single file as above.

**Subchapter subset / re-narration.** If the artifact is fresh and the user wants only some subchapters re-narrated, you do not need to re-run the generator — splice the relevant tables from the existing `benchmarks-generated.md` and rebuild the two summary tables from whatever subchapters are present (see **Re-running**).

**§4 is a separate deliverable.** The percentile CDF (`COHORT_PERCENTILE_CDF`) is NOT part of `benchmarks-latest.md`. The generator's §4 chapter is reference-only (`status: "REFERENCE"`, no report body); the CDF has its own generator (`scripts/gen_global_percentile_cdf.py`), artifact (`app/services/global_percentile_cdf.py`), report (`reports/percentile/cohort-percentile-cdf-latest.md`), and gates. See §4 (in `references/chapter5-flaw-delta-zones.md`) for the (now-historical) prose and the current-reality callout.

---

## Chapter references

The chapters live in `references/`, one file each. Open the one you are narrating, or checking a definition in, when you get to it; a subset run needs only its own chapter. Code comments that cite `SKILL.md §N` mean these files.

| § | File | Holds |
|---|---|---|
| 1 | `references/chapter1-stratified-sample.md` | Cohort selection, rating-lag bias, cell rules, Standard CTE, sample-size and eval-coverage checks, full-game analysis share, sparse-cell exclusion, equal-footing opponent filter, shared SQL building blocks, sample floors |
| 2 | `references/chapter2-openings.md` | 2.1 Middlegame-entry eval |
| 3 | `references/chapter3-endgames.md` | 3.1 Overall, 3.2 Metrics and ELO, 3.3 Time Pressure, 3.4 Type Breakdown |
| 4, 5 | `references/chapter5-flaw-delta-zones.md` | Where the percentile CDF lives; flaw, tempo x phase and tactic zones, the §5 fast path |
| SQL | `references/queries.md` | Per-subchapter reference SQL |

Two rules hold in every chapter: the sparse cell `(2400, classical)` is left out of every marginal, pooled total and Cohen's d, and the equal-footing filter `abs(opp_rating - user_rating) <= 100` applies to every per-game CTE in chapters 2 and 3 (except the symmetric engine baseline of 2.1). Both are explained in chapter 1.

---

## Verdicts, formatting and live constants

### Collapse verdict methodology (Cohen's d)

Per metric, answer: does this metric collapse across TC? across ELO? both? neither?

#### Computation

For each per-user metric:

1. Compute one value per **`(user_id, game-time elo_bucket, tc_bucket)`** — a user with games across 2–3 game-time ELO buckets contributes a separate value in each bucket they clear the subchapter's per-user game floor in (they are independent observations: different games, different rating regime). The unit of analysis is the per-(user, elo_bucket, tc) value, not the user. Floor: ≥10 such values per cell for inclusion (footnote cells below floor; the per-user game floor already gates thin (user, bucket) slices out).
2. **TC marginal**: 4 levels (bullet/blitz/rapid/classical) — pool the per-(user, elo_bucket, tc) values across ELO within each TC. **Exclude `(elo_bucket=2400, tc='classical')` values from the classical pool** (see "Sparse-cell exclusion").
3. **ELO marginal**: 5 levels (800/1200/1600/2000/2400, game-time) — pool values across TC within each ELO. **Exclude `(elo_bucket=2400, tc='classical')` values from the 2400 pool** for the same reason. Because a user can appear in adjacent ELO marginals (different games), ELO-axis `d` now measures a genuine rating-at-game-time contrast rather than a frozen-snapshot-cohort contrast — this is the corrected core verdict.
4. Compute pairwise Cohen's d on user-level distributions:
   - TC axis: 4 levels → 6 pairs → take **`max |d|`** (`tc_d_max`).
   - ELO axis: 5 levels → 10 pairs → take **`max |d|`** (`elo_d_max`).
5. Cohen's d formula: `d = (mean_a - mean_b) / pooled_sd`, where `pooled_sd = sqrt(((n_a - 1) * var_a + (n_b - 1) * var_b) / (n_a + n_b - 2))`.

#### Verdict thresholds (hard-coded)

| `max |d|` | Verdict | Meaning |
|---|---|---|
| < 0.2 | **collapse** | Negligible. Single global zone is fine. |
| 0.2 ≤ d < 0.5 | **review** | Small but noticeable. Default to single zone unless a UI argument warrants splitting. |
| ≥ 0.5 | **keep separate** | Meaningful. Stratify zones along this axis. |

Each axis is evaluated independently; a metric can land at "collapse on TC, keep ELO" or vice versa.

#### Why marginals not all-cell pairwise

Pairwise on all 20 cells over-rejects collapse on outlier cells. Marginal-pair max d directly answers "does this dimension matter?".

#### Why Cohen's d not gauge-range relative

Gauge ranges in `theme.ts` were chosen with varying degrees of arbitrariness. Cohen's d is standardized in within-group SD units and gauge-range-independent.

#### Computing Cohen's d in SQL

For a per-user value column `x` over a marginal axis (e.g. TC), produce per-level `(n, mean, var)` then compute pairwise d in post-processing. SQL fragment:

```sql
SELECT axis_level, count(*) AS n, avg(x) AS mean_x, var_samp(x) AS var_x
FROM per_user_values
GROUP BY axis_level
HAVING count(*) >= 10;
```

Then for each pair `(a, b)`: `pooled_sd = sqrt(((n_a-1)*var_a + (n_b-1)*var_b) / (n_a+n_b-2))`; `d = (mean_a - mean_b) / pooled_sd`. Take `max(|d|)` across pairs as the axis verdict input.

#### Per-metric output block (every subchapter)

**Mandatory tables per metric (where applicable):** every per-user metric subchapter MUST emit three tables in this order:

1. **p50 cell table** — 5×4 grid (rows = ELO bucket, cols = TC). Cell = per-user `p50 (n_users)`. Sparse `(2400, classical)` cell shown with footnote. This is the headline visual.
2. **ELO marginal** — 5 rows (800/1200/1600/2000/2400) pooled across TC, excluding the sparse cell. Columns: `n_users / mean / SD / p25 / p50 / p75` (plus `p05 / p95` for distributions with wide tails).
3. **TC marginal** — 4 rows (bullet/blitz/rapid/classical) pooled across ELO, excluding the sparse cell. Same columns.

Plus a **pooled distribution table** (single row: `n / mean / SD / p05 / p25 / p50 / p75 / p95`) — the one that feeds the cohort-band recommendation. This is the fourth mandatory table for every per-user metric.

Then the collapse verdict block:

```
### Collapse verdict
- TC axis: max |d| = X.XX (between {pair}) → {collapse | review | keep}
- ELO axis: max |d| = Y.YY (between {pair}) → {collapse | review | keep}
```

Score heatmaps render as percent; eval heatmaps render as integer cp (e.g. `+25 / −10 / +18 / +4`); score-gap heatmaps render as `pp` per the display-formatting rules above.

**"Where applicable" exceptions:** subchapters with intrinsically different structure (e.g. 3.4.1 / 3.4.2 / 3.4.3 partition by endgame class; 3.3.2 partitions by time-pressure bucket; 3.2.2 partitions by entry bucket) emit the per-partition equivalent — one p50 cell table + ELO marginal + TC marginal **per partition** (class / bucket / time-bin). The principle is unconditional: the reader must always see the cell-level p50 grid plus both marginals for every metric, just sliced by the subchapter's natural partition. Sub-table suppression for cells below `n_users` floor is fine; skipping marginals entirely is not.

##### Rendering rule — MARKDOWN TABLES, NOT PROSE LISTS (hard rule)

The p50 cell grid, ELO marginal, TC marginal, and pooled distribution MUST be rendered as **GitHub-flavored markdown tables** (pipe-delimited, header + `---` separator row). Do **NOT** collapse them into single-line prose summaries like `ELO marginal (cp): 800 n764 m0 SD88 · 1200 n1093 m+7 SD70 · …`. The middle-dot bullet form is unscannable, defeats column alignment, and silently drops most of the per-level statistics (p25/p75/p05/p95). Every numeric breakdown that has a row/column structure goes into a markdown table — there is no token-budget exception. If the recommendation prose still fits, the tables fit too.

**Copy tables verbatim from the intermediate — never retype them, and self-check the separator row.** When splicing a table out of `benchmarks-generated.md` (step 6), copy the header row, the `|---:|...|` separator row, and every body row byte-for-byte. A recurring failure mode is silently dropping one `---:` cell from the separator, leaving it one column short of the header — which breaks GitHub markdown rendering for the whole table. After assembling the report, verify every table: the separator must have exactly as many `---`/`---:` cells as the header has columns. For an N-column header (N+1 pipes), the separator is `|` + `---:|`×N. Fix any short separator before writing the file.

**Canonical templates** (use as drop-in skeletons — copy the column set verbatim, fill in the values):

Pooled distribution (1 row):

```markdown
| n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 2,025 | 52.1% | 7.5% | 38.4% | 46.4% | 51.9% | 57.2% | 66.9% |
```

ELO marginal (5 rows, sparse-excluded):

```markdown
| ELO | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 800 | 342 | 51.7% | 6.8% | 40.1% | 47.2% | 51.8% | 56.5% | 64.4% |
| 1200 | 484 | 51.9% | 7.2% | … | 46.4% | 51.9% | 56.8% | … |
| 1600 | 501 | 51.7% | 7.0% | … | 45.4% | 51.5% | 56.8% | … |
| 2000 | 414 | 52.8% | 7.4% | … | 47.1% | 52.3% | 58.4% | … |
| 2400 | 262 | 52.3% | 7.3% | … | 46.8% | 52.3% | 57.9% | … |
```

TC marginal (4 rows, sparse-excluded):

```markdown
| TC | n | mean | SD | p05 | p25 | p50 | p75 | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bullet | 614 | 51.2% | … | … | 46.3% | 51.2% | 56.1% | … |
| blitz | 611 | 51.7% | … | … | 46.0% | 51.8% | 56.8% | … |
| rapid | 584 | 52.6% | … | … | 46.7% | 52.2% | 58.1% | … |
| classical | 194 | 54.4% | … | … | 47.8% | 53.9% | 61.5% | … |
```

p50 cell grid (5×4 with `p50 (n_users)`):

```markdown
| ELO \ TC | bullet | blitz | rapid | classical |
|---:|---:|---:|---:|---:|
| 800 | 51.0 (137) | 51.5 (126) | 52.1 (162) | 53.0 (140) |
| 1200 | … | … | … | … |
| 1600 | … | … | … | … |
| 2000 | … | … | … | … |
| 2400 | … | … | … | 53.0 (6)* |
```

`p05/p95` columns can be omitted from marginal tables for tight-distribution metrics (Cohen's d / score) but MUST be included for wide-tail distributions (eval cp, score gaps in pp). When in doubt, include them.

For multi-metric subchapters (e.g. 3.2.1 Conv/Parity/Recovery — 4 metrics × 3 tables = 12 tables), emit all 12. Prose summaries can accompany the tables, but never replace them. The headline collapse-verdict summary table (chapter end) is a separate deliverable and does NOT substitute for per-subchapter marginals.

**Prose is reserved for** narrative interpretation (what the numbers mean, recommendations, caveats), not for transmitting the numbers themselves. If you find yourself writing `metric (unit): level1 statA · level2 statA · …`, stop and emit a markdown table instead.

### Score-gap re-centering — out of scope

Score-gap gauge currently uses symmetric `±0.10` (i.e. ±10pp). **Do not propose re-centering for sub-5pp population median offsets** — round bounds beat data-fitted asymmetry below that threshold. (2026-04-30 design decision.)

### Display formatting (universal — all report tables and recommendations)

The benchmark SQL is internally consistent — score columns return proportions in `[0, 1]` (e.g. `0.4873`), score-diff columns return signed proportions (e.g. `-0.0231`), eval columns return centipawns with sub-integer precision (e.g. `25.42`). These are **internal units**; the report's *rendered* tables and recommendation prose MUST apply the following display rules:

- **Score values** (per-user `eg_score`, `non_eg_score`, `entry_xs`, per-class score, per-bucket conv/par/recov rates, all percentile columns derived from a score) → render as **percent with one decimal** (e.g. `48.7%`, not `0.487`). Multiply by 100 in post-processing; never edit the SQL just to bake in the unit.
- **Score gaps / differences** (per-user `eg_score − non_eg_score`, `achievable_score_gap = actual − expected`, per-class `score_diff = 2·score − 1`, etc.) → render in **percentage points with one decimal** (e.g. `−2.3pp`, `+1.0pp`). Use `pp` not `%` so the reader doesn't confuse a 5pp gap with a 5% relative effect.
- **Cohen's d** → render to **2 decimals** (e.g. `0.42`). Already unit-free.
- **Eval values** (centipawns at MG entry / EG entry, including baselines, means, SDs, and all percentile columns derived from eval) → render as **integer cp**, signed for delta/diff values (e.g. `+25 cp`, `−418 cp`, `SD = 238 cp`). Round-half-to-even.
- **Pawn-unit eval bullets** (live constants in `endgameEntryEvalZones.ts` are in pawns) — when comparing to live constants, render both in their native unit: live constant in pawns (e.g. `±0.75 pawns`), measured value in pawns derived from `cp / 100` rounded to 2 decimals (e.g. `±0.42 pawns`). This is the one exception to "evals as integer cp" — keep the pawn unit when comparing to a pawn-unit constant.
- **Sample sizes (`n`)** → integer with thousands separators at **≥ 1,000** (e.g. `3,655`, `187,177`, `1,060,245`). This reconciles an earlier "no separators unless ≥ 100,000" wording with the actual report convention: every count ≥ 1,000 is grouped (the generator's `scripts/benchmarks/render.py::fmt_int` is authoritative — `_GROUP_FLOOR = 1000` — and the committed `benchmarks-latest.md` groups every such count).
- **Clock-diff %, time-pressure curves, net-timeout rate** → already in percent units in the SQL (multiplied by 100 inside the query). Render with one decimal, append `%` for absolute and `pp` for diffs (e.g. `−1.5%`, `+4.2pp` net timeout).

**Why not bake into SQL.** Scaling `score * 100` inside the SQL changes the variance returned by `var_samp(...)` by a factor of 10,000, which would silently break Cohen's d computations that pass the raw `var_samp` column. Keeping SQL in proportion-units preserves drop-in compatibility with the Cohen's d recipe in "Computing Cohen's d in SQL" (d is unit-invariant under linear scaling — both numerator and `pooled_sd` scale together — but only if the formatter is consistent). Apply formatting at the rendering layer.

**Code constants are quoted in their native unit.** Live constants such as `SCORE_BULLET_NEUTRAL_MIN = -0.05` are literal codebase values — when documenting them in "Currently set in code" tables, quote the literal (`−0.05`). In adjacent narrative prose, the same value can be paraphrased as `−5pp` to match the rendering rule. When recommending a *new* value, use display units (e.g. "widen `SCORE_GAP_DOMAIN` from `0.20` to `0.23` (= ±23pp)") and let the implementer convert back to the native unit during the code edit.

### Live-threshold grep table

Before running each subchapter, grep the code for the constants the subchapter's gauge depends on. Record literal values in a "Currently set in code" subsection so recommendations compare data-driven proposals against the live values.

| Subchapter | Metric | File | Constants |
|---|---|---|---|
| 2.1 | Middlegame-entry eval | `frontend/src/lib/openingStatsZones.ts` (MG-entry bullet). For the **symmetric engine-asymmetry baseline** (live z-test, MG only), `app/services/opening_insights_constants.py`. `EVAL_BASELINE_PAWNS_BLACK` must equal `-EVAL_BASELINE_PAWNS_WHITE` (symmetric by construction — flag if violated). | `EVAL_NEUTRAL_MIN_PAWNS = -0.30`, `EVAL_NEUTRAL_MAX_PAWNS = +0.30`, `EVAL_BULLET_DOMAIN_PAWNS = 1.5`. Baseline: `EVAL_BASELINE_PAWNS_WHITE = 0.25`, `EVAL_BASELINE_PAWNS_BLACK = -0.25`, `EVAL_CONFIDENCE_MIN_N = 20` (re-grep at run time). |
| 3.1.2 | Endgame-entry eval (pawns, EG-entry "Where you start" tile) | `frontend/src/lib/endgameEntryEvalZones.ts` | `ENDGAME_ENTRY_EVAL_NEUTRAL_MIN_PAWNS = -0.60`, `ENDGAME_ENTRY_EVAL_NEUTRAL_MAX_PAWNS = +0.60`, `ENDGAME_ENTRY_EVAL_DOMAIN_PAWNS = 2.25`, `ENDGAME_ENTRY_EVAL_CENTER = 0`. **EG-entry tile is 0-centered** (null = 0, no baseline subtraction) — unlike the MG-entry tile which centers on the symmetric ±baseline. Calibration recommendations feed `endgameEntryEvalZones.ts` directly from the **uncentered** distribution; do not center against the EG pass-1 baseline when calibrating the EG bullet. |
| 3.1.3 | Achievable Score (Stockfish-predicted expected score at EG entry) | `app/services/endgame_zones.py` → generated `frontend/src/generated/endgameZones.ts` | `entry_expected_score` ZoneSpec; `ENTRY_EXPECTED_SCORE_NEUTRAL_MIN/MAX`, `entryExpectedScoreZoneColor()` (generated). |
| 3.1.4 | Endgame score (per-user, EG-only) | `frontend/src/lib/scoreBulletConfig.ts` (shared with Openings score bullet) | `SCORE_BULLET_CENTER = 0.5`, `SCORE_BULLET_NEUTRAL_MIN = -0.05`, `SCORE_BULLET_NEUTRAL_MAX = +0.05`, `SCORE_BULLET_DOMAIN = 0.25`. The score bullet config is shared across surfaces; 3.1.4 calibrates the **endgame-only** subset of users that the "What you do with it" tile reads. |
| 3.1.5 | Achievable Score Gap (per-user `actual − expected`) | `app/services/endgame_zones.py` (`achievable_score_gap` ZoneSpec) → generated `frontend/src/generated/endgameZones.ts`; rendered in `frontend/src/components/charts/EndgameOverallPerformanceSection.tsx` | `ACHIEVABLE_SCORE_GAP_NEUTRAL_MIN/MAX` |
| 3.1.6 | Endgame Score Gap and Timeline (per-user `eg − non_eg`) | `app/services/endgame_zones.py` → generated `endgameZones.ts` (`SCORE_GAP_NEUTRAL_MIN/MAX`); `frontend/src/components/charts/EndgameOverallShared.ts`, `EndgameScoreOverTimeChart.tsx` | `SCORE_GAP_NEUTRAL_MIN/MAX`, `SCORE_GAP_DOMAIN`, `SCORE_TIMELINE_Y_DOMAIN` |
| 3.2.1 | Conv / Par / Recov | `app/services/endgame_zones.py` → generated `endgameZones.ts`; rendered per TC by `frontend/src/components/charts/EndgameMetricsByTcCard.tsx` | `TC_METRIC_BANDS` (per-TC gauge bands), `FIXED_GAUGE_ZONES`. Endgame Skill is retracted: no zone. |
| 3.3.1 | Clock-diff + net timeout | `app/services/endgame_zones.py` → generated `endgameZones.ts` | `NEUTRAL_PCT_THRESHOLD`, `NEUTRAL_TIMEOUT_THRESHOLD` |
| 3.3.2 | Time-pressure chart | `frontend/src/components/charts/ScoreGapByTimePressureChart.tsx`, `EndgameTimePressureCard.tsx`; `app/schemas/endgames.py` | `PRESSURE_SCORE_GAP_NEUTRAL_MIN/MAX`, `CLOCK_GAP_DOMAIN` (`frontend/src/lib/pressureBulletConfig.ts`), `MIN_GAMES_FOR_CLOCK_STATS` |
| 3.3.1 clock-gap-% | Clock gap fraction at endgame entry | `app/services/endgame_zones.py` → generated `frontend/src/generated/endgameZones.ts` | `CLOCK_GAP_NEUTRAL_MIN`, `CLOCK_GAP_NEUTRAL_MAX`; `ZONE_REGISTRY["clock_gap_pct"]` ZoneSpec (calibrated). |
| §3.3.3 | Chess score per pressure bin | `app/services/endgame_zones.py` → generated `frontend/src/generated/endgameZones.ts` | `PRESSURE_BIN_SCORE_NEUTRAL_ZONES` (nested dict by tc/quintile); `PRESSURE_BIN_NEUTRAL_CAP = 0.06` (bands calibrated per tc/quintile). |
| 3.4.1 | Per-class chess-score bullet + conv/recov gauges | `frontend/src/components/charts/EndgameTypeCard.tsx`, `EndgameTypeBreakdownSection.tsx`, `frontend/src/generated/endgameZones.ts`, `frontend/src/lib/scoreBulletConfig.ts` | Score bullet uses GLOBAL `SCORE_BULLET_NEUTRAL_MIN/MAX` (0.45/0.55) + `SCORE_BULLET_CENTER` (no per-class zones yet — see 3.4.1 recommendations); gauges use per-class IQR-derived `PER_CLASS_GAUGE_ZONES.{class}.{conversion,recovery}` |
| 3.4.2 | Per-span Score Gap by endgame type (per-type card "Score Gap" bullet) | `app/services/endgame_zones.py` → generated `frontend/src/generated/endgameZones.ts`; consumed by `frontend/src/components/charts/EndgameTypeCard.tsx` | `endgame_type_achievable_score_gap` ZoneSpec; `ENDGAME_TYPE_SCORE_GAP_NEUTRAL_MIN/MAX`; `PER_CLASS_GAUGE_ZONES.{class}.achievable_score_gap` (calibrated). |
| 5.1-5.13, 5.16 | Flaw-delta, tempo x phase and tactic-delta bands (Library Stats gap bars, heatmap) | `app/services/flaw_delta_zones.py`, `app/services/tactic_delta_zones.py` | `FLAW_DELTA_ZONES` and `TEMPO_PHASE_ZONES` (per TC), `TACTIC_DELTA_ZONES` + `ZONE_TC_FOR`. Bands are `symmetric_band(q1, q3)` (D-15): record the effective ±half-width the app serves, not the Q1/Q3 arguments. |

Use the Grep tool, not bash. Record literal values.

---

## Report file layout

Write to `reports/benchmark/benchmarks-latest.md`. Before writing, if that file already exists, read the date from its first line (`# FlawChess Benchmarks — YYYY-MM-DD`) and rename it to `reports/benchmark/benchmarks-YYYY-MM-DD.md`. Don't overwrite an existing dated archive — if `benchmarks-YYYY-MM-DD.md` already exists for that date, leave the archive alone and overwrite `benchmarks-latest.md` in place. Layout:

```markdown
# FlawChess Benchmarks — <DATE>

- **DB**: benchmark (Docker on localhost:5433, flawchess_benchmark)
- **Snapshot taken**: <ISO timestamp>
- **Population**: <N_users> users / <N_games> games / <N_positions> positions
- **Cell anchoring**: 400-wide ELO buckets via the cohort user's **rating at game time** (`games.white_rating`/`games.black_rating`, sub-800 dropped) — NOT `benchmark_selected_users.rating_bucket`; tc_bucket from `benchmark_selected_users`; per-user TC restricted to selected tc_bucket. State the **"Methodology change (2026-05-19): rating-at-game-time bucketing"** note in the report header.
- **Selection provenance**: <dump_month> Lichess monthly dump, <N_selected> selected-user rows, <N_ingested> ingested users
- **Per-user history caveat**: each user contributes up to 1000 games per TC over a 36-month window at varying ratings, so a user spans 2–3 game-time ELO buckets; "ELO bucket effect" is now a genuine rating-at-game-time effect. `benchmark_selected_users.rating_bucket` / `median_elo` are retained as longitudinal/trajectory columns only. Any whole-career per-user scalar (e.g. composite Endgame Skill) is now per-bucket/trajectory, not one number — flag for the live-UI comparator.
- **Base filters**: g.rated AND NOT g.is_computer_game; per-user filter g.time_control_bucket = bsu.tc_bucket; benchmark_ingest_checkpoints.status = 'completed' (mandatory canonical-CTE filter)
- **Equal-footing filter (universal — all subchapters)**: `abs(opp_rating - user_rating) <= 100`. Applied to every per-game CTE in Chapters 2 and 3 to remove the matchmaking confound. Live UI uses unfiltered games — the gap above the equal-footing baseline is the intended skill signal. Scope changed to universal on 2026-05-03; pre-2026-05-03 score-gap / clock / time-pressure numbers are not directly comparable. If a non-sparse cell drops below sample floor after filtering, escalate by re-selecting/re-ingesting more users/games rather than relaxing the filter. See `.planning/notes/benchmark-equal-footing-framing.md` for rationale.
- **Conv/Parity/Recovery bucketing**: Stockfish eval at the first endgame ply (or first ply of each class span in 3.4.1). Mirrors `_classify_endgame_bucket` (`EVAL_ADVANTAGE_THRESHOLD = 100` cp; mate scores force conv/recov; NULL → parity). REFAC-02 — the old `material_imbalance + 4-ply persistence` proxy is gone; 3.1.2 / 3.1.3 / 3.2.1 / 3.4.1 read `eval_cp` / `eval_mate` directly.
- **Eval coverage**: <pct>% of qualifying endgame entries have non-NULL eval (`eval_cp IS NOT NULL OR eval_mate IS NOT NULL`). Expected ~100% on the benchmark DB after the Stockfish backfill — flag if < 99%.
- **Sparse-cell exclusion**: `(2400, classical)` is excluded from TC marginals, ELO marginals, pooled overall, and Cohen's d on both axes (n=12 completed users, ~55 games/user, pool exhausted). It is still shown in cell-level 5×4 tables with an `n=12*` footnote.
- **Verdict thresholds**: Cohen's d < 0.2 collapse / 0.2–0.5 review / ≥ 0.5 keep separate
- **Sample floors**: <floors used per subchapter>
- **Cell coverage** (status='completed' users per cell): <inline 5×4 table, sparse cell flagged>

## 1. Stratified Sample
- Cell coverage table
- Equal-footing retention table
- Eval coverage check
- Full-game analysis share (share grid + analyzed/total counts + cohort-vs-equal-footing) — no verdict, no recommendations
(This chapter is the report's methodology preamble — short, mostly tables, no per-metric blocks.)

## 2. Openings

### 2.1 Middlegame-entry eval
(Symmetric baseline table, centered pooled distribution, collapse verdict, recommendations)

## 3. Endgames

### 3.1 Endgame Overall Performance
#### 3.1.1 Non-Endgame Score (per-user)
#### 3.1.2 Endgame-entry eval (pawns)
#### 3.1.3 Achievable Score
#### 3.1.4 Endgame Score (per-user, EG-only)
#### 3.1.5 Achievable Score Gap
#### 3.1.6 Endgame Score Gap and Timeline

### 3.2 Endgame Metrics and ELO
#### 3.2.1 Conversion / Parity / Recovery + Endgame Skill
#### 3.2.2 Per-bucket ΔES Score Gap (Section 2 — Phase 87.2)
#### 3.2.3 Rate vs. score-gap divergence (Conversion & Recovery cross-cut)

### 3.3 Time Pressure
#### 3.3.1 Clock pressure at endgame entry
#### 3.3.2 Time pressure vs performance
#### §3.3.3 chess-score-per-pressure-bin

### 3.4 Endgame Type Breakdown
#### 3.4.1 Per-class score / conversion / recovery
#### 3.4.2 Per-span Score Gap by Endgame Type
#### 3.4.3 Endgame Type Score vs Score Gap — agreement / redundancy analysis

## 5. Flaw-Delta Zones

### 5.1 Mistakes
### 5.2 Blunders
### 5.3 Low-Clock Flaws
### 5.4 Hasty Flaws
### 5.5 Unrushed Flaws
### 5.6 Opening-Phase Flaws
### 5.7 Middlegame Flaws
### 5.8 Endgame-Phase Flaws
### 5.9 Missed-Win Flaws
### 5.10 Lucky-Escape Flaws
### 5.11 Reversed Advantage Flaws
### 5.12 Squandered Win Flaws
(5.1-5.12 each carry a "Noise-only IQR" line next to the pooled table)
### 5.13 Tactic Missed/Allowed Zones (D-06)
(One compact table: 19 families x missed/allowed, per 100 games, zone_viable column)
### 5.14 Viability Diagnostic (D-06)
(Whole-cohort flaw + crossed tables and lane tactic table: users_contributing / users_total / pct_nonzero / median_events_per_user / degenerate_iqr / zone_viable)
### 5.15 Noise-only IQR Summary
(Per-metric observed IQR vs noise-only IQR and noise share, one table per basis)
### 5.16 Tempo x Phase Crossed Cells
(One compact table: 9 cells, per 100 moves, bullet/blitz/rapid/classical bands, zone_viable)

## Top-axis collapse summary (HEADLINE DELIVERABLE)

| Metric | Subchapter | TC verdict (d_max) | ELO verdict (d_max) | Implication |
|---|---|---|---|---|
| Non-Endgame Score (per-user) | 3.1.1 | ... | ... | ... |
| Endgame-entry eval (pawns) | 3.1.2 | ... | ... | ... |
| Achievable Score | 3.1.3 | ... | ... | ... |
| Endgame Score (per-user, EG-only) | 3.1.4 | ... | ... | ... |
| Achievable Score Gap (actual − expected) | 3.1.5 | ... | ... | ... |
| Endgame Score Gap (eg − non_eg) | 3.1.6 | ... | ... | ... |
| Middlegame-entry eval (per-user median) | 2.1 | ... | ... | ... |
| Conversion (per-user) | 3.2.1 | ... | ... | ... |
| Parity (per-user) | 3.2.1 | ... | ... | ... |
| Recovery (per-user) | 3.2.1 | ... | ... | ... |
| Endgame Skill (per-user) | 3.2.1 | ... | ... | ... |
| Clock pressure %-of-base | 3.3.1 | ... | ... | ... |
| Net timeout rate | 3.3.1 | ... | ... | ... |
| Time-pressure curve (per-bucket) | 3.3.2 | ... | ... | ... |
| Clock gap % at endgame entry (per-user) | 3.3.1 clock-gap-% | ... | ... | ... |
| Chess score per pressure bin Q0 (per-user) | §3.3.3 | ... (per quintile) | ... (per quintile) | ... |
| Chess score per pressure bin Q1 (per-user) | §3.3.3 | ... | ... | ... |
| Chess score per pressure bin Q2 (per-user) | §3.3.3 | ... | ... | ... |
| Chess score per pressure bin Q3 (per-user) | §3.3.3 | ... | ... | ... |
| Chess score per pressure bin Q4 (per-user) | §3.3.3 | ... | ... | ... |
| Per-class score | 3.4.1 | ... | ... | ... |
| Per-class conversion | 3.4.1 | ... | ... | ... |
| Per-class recovery | 3.4.1 | ... | ... | ... |
| Per-class per-span Score Gap | 3.4.2 | ... | ... | ... |
| Per-bucket Score Gap — Conversion (Section 2) | 3.2.2 | ... | ... | ... |
| Per-bucket Score Gap — Parity (Section 2) | 3.2.2 | ... | ... | ... |
| Per-bucket Score Gap — Recovery (Section 2) | 3.2.2 | ... | ... | ... |
| Per-bucket Score Gap — Skill (Section 2) | 3.2.2 | ... | ... | ... |
| Mistake delta (severity=1) | 5.1 | ... | ... | ... |
| Blunder delta (severity=2) | 5.2 | ... | ... | ... |
| Low-Clock Flaws delta | 5.3 | ... | ... | ... |
| Hasty Flaws delta | 5.4 | ... | ... | ... |
| Unrushed Flaws delta | 5.5 | ... | ... | ... |
| Opening-Phase Flaws delta | 5.6 | ... | ... | ... |
| Middlegame Flaws delta | 5.7 | ... | ... | ... |
| Endgame-Phase Flaws delta | 5.8 | ... | ... | ... |
| Miss (missed-win) delta | 5.9 | ... | ... | ... |
| Lucky-escape delta | 5.10 | ... | ... | ... |
| Reversed-advantage delta | 5.11 | ... | ... | ... |
| Squandered-win delta | 5.12 | ... | ... | ... |
| Tactic Missed/Allowed deltas (38 rows, one per family x orientation, per 100 games) | 5.13 | ... | ... | ... |

Every cell states `max |d|` and a verdict.

## Recommended thresholds summary

| Metric | Subchapter | Code constant | Currently set | Recommended | Collapse verdict | Action |
|---|---|---|---|---|---|---|

One row per gauge constant. Recommended value comes from the pooled or per-cell distribution depending on the collapse verdict. Action is one of `keep` / `widen to X` / `narrow to Y` / `stratify per TC` / `stratify per ELO` / `stratify fully`.
```

**No cross-snapshot diff section (SEED-029).** Earlier reports appended a "Cross-snapshot diff (DATE → DATE)" section hand-authored by diffing the prior `benchmarks-latest.md`. Do **not** reproduce it: the report ends at "Recommended thresholds summary". Cross-snapshot drift is recoverable by diffing the rotated dated archives directly (`git diff` / file diff between `benchmarks-YYYY-MM-DD.md` snapshots), so it does not belong in the generated report body.

## Re-running

For a **fresh snapshot**, follow **Workflow (generator-driven)** end to end: re-run `scripts/gen_benchmarks.py --db benchmark`, then narrate the new artifact into a rotated `benchmarks-latest.md` (archive the current one to its dated filename based on its first-line date, then write the new snapshot; never mutate an existing dated archive).

For a **subchapter subset**, you do not need to re-run the generator if `benchmarks-generated.{json,md}` is already fresh: splice the relevant subchapter tables from the artifact into `benchmarks-latest.md` in place, preserve the header, and **always rebuild the two summary tables** (Top-axis collapse, Recommended thresholds) from whatever subchapters are present. If the artifact is stale, re-run the generator first (it computes all chapters in one pass — there is no per-subchapter generator flag). **Exception, §5 only**: `uv run python -m scripts.benchmarks.chapter5 --db benchmark --out <dir>` refreshes just the Flaw-Delta/Tactic zones in about a minute (see "Fast path" in §5).
