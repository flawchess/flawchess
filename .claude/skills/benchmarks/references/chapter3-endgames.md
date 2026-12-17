# Benchmarks, chapter 3: Endgames

> Reference for the `benchmarks` skill. The workflow, verdict thresholds, display formatting, live-constant table and report layout are in `../SKILL.md`; the SQL the generator runs is in `queries.md`.

## 3. Endgames

Calibrations that feed the Endgames → Stats page. Subchapters match the four H2 sections on that page, in display order: **3.1 Endgame Overall Performance** → **3.2 Endgame Metrics and ELO** → **3.3 Time Pressure** → **3.4 Endgame Type Breakdown**.

### 3.1 Endgame Overall Performance

Maps to the page H2 of the same name. Subsections in the order the gauges/tiles appear on the page: Card 1 ("Games without Endgame") → Card 2 ("Eval at Endgame Entry": entry eval + Achievable Score) → Card 3 ("Games with Endgame") → "Endgame Score Differences" row.

#### 3.1.1 Non-Endgame Score (per-user)

**Question:** How does the per-user **absolute** non-endgame score (`(W + 0.5·D) / total` over games that do NOT reach the 6-ply endgame floor) distribute across the population? This calibrates Card 1 ("Games without Endgame") of the Endgame Overall Performance section, which renders a score bullet using the shared `SCORE_BULLET_*` config.

**No new query.** The 3.1.6 Endgame Score Gap query already computes `per_user.non_eg_score` for every selected user. Re-aggregate that column without re-running the SQL:

Reference SQL (QA only): `references/queries.md` → "3.1.1 Non-Endgame Score (per-user)".

**Sample floor:** inherits 3.1.6's `≥30 endgame AND ≥30 non-endgame games per user` filter.

**Recommendations:**

- **Cohort neutral band** = pooled `[non_eg_p25, non_eg_p75]`, rounded to 2 decimal places. Compare to `[SCORE_BULLET_CENTER + SCORE_BULLET_NEUTRAL_MIN, SCORE_BULLET_CENTER + SCORE_BULLET_NEUTRAL_MAX] = [0.45, 0.55]`.
- **Recommendation routing**: `SCORE_BULLET_NEUTRAL_*` is shared with the Openings score bullet. If the non-EG `[p25, p75]` materially differs from the shared band, the right move is a dedicated non-EG zones module (mirroring the relationship between `endgameEntryEvalZones.ts` and `openingStatsZones.ts`), not retuning the shared constant.
- **Collapse verdict**: TC d_max + ELO d_max from per-user `non_eg_score` distribution (same Cohen's d recipe as every other subchapter).

#### 3.1.2 Endgame-entry eval (pawns)

**Question:** At the first ply of the endgame (`phase = 2`), how does the per-(user, color) Stockfish eval distribute across the population? Calibrates Card 2 row 1 ("Endgame Entry Eval") of the Endgame Overall Performance section, which renders a 0-centered pawn-unit bullet via `frontend/src/lib/endgameEntryEvalZones.ts`.

**Methodology — reference 2.1.** This subchapter applies the same two-pass symmetric-baseline approach defined in 2.1 (Phase-entry definition, Symmetric baseline rationale, Sign convention, Mate handling and outlier trim, Sample floor, Eval coverage sanity check). The only differences are:

- `WHERE phase = 2` (replaces `WHERE phase = 1`) in both passes.
- The MG baseline `25.0` is replaced by the EG baseline produced by pass 1 of this subchapter.
- **EG-entry tile is 0-centered in the live UI** (`ENDGAME_ENTRY_EVAL_CENTER = 0`, no baseline subtraction). The pass-1 EG baseline is computed and reported for context, but the live tile renders the **uncentered** user-POV eval — so the calibration recommendations for `endgameEntryEvalZones.ts` come from the **uncentered** per-(user, color) distribution, not the centered one. The centered distribution is still reported (for Cohen's d and methodological parity with 2.1), but the neutral-zone / domain recommendations read off the uncentered percentiles.

#### Query

Reference SQL (QA only): `references/queries.md` → "3.1.2 Endgame-entry eval (pawns)".

**TC and ELO collapse verdicts on centered data.** `GROUP BY tc` (resp. `elo_bucket`) over `eg_centered`, then apply Cohen's d per the Chapter-1 recipe.

#### Output

1. **Symmetric baseline table** — single row from pass 1: `n_games / baseline_cp_white / median / SD` (white-POV, deduped).
2. **Distribution table** — two rows from pass 2: uncentered + centered, with `n / mean / p05 / p25 / p50 / p75 / p95 / SD`.
3. **Collapse verdict block** — TC + ELO d_max on centered. Color collapse is automatic by construction.
4. **Recommendations** (feed `frontend/src/lib/endgameEntryEvalZones.ts` from the **uncentered** distribution, in pawn units = cp / 100):
   - **Neutral-zone bounds**: `ENDGAME_ENTRY_EVAL_NEUTRAL_MIN/MAX_PAWNS` = uncentered `[p25, p75]` converted to pawns, rounded sensibly. **Editorial tightening (memory `feedback_zone_band_judgement.md`)**: if pooled IQR is wide enough that meaningful effects would land in `typical`, tighten inside IQR so the tile actually paints red/green (e.g. the pawn-unit IQR of ±0.75 was tightened to ±0.50 in a prior pass).
   - **Domain bounds**: `ENDGAME_ENTRY_EVAL_DOMAIN_PAWNS` = uncentered `[p05, p95]` converted to pawns.
   - **Center**: `ENDGAME_ENTRY_EVAL_CENTER = 0` (tile is 0-centered by construction; do not change without a UI argument).
   - **Mate-row footnote**: count of mate rows excluded.

#### 3.1.3 Achievable Score (Stockfish-predicted expected score at EG entry)

**Question:** At endgame entry, what score does Stockfish predict for this player given the position they walked into? Per-user `entry_xs = avg(expected_score)` over endgame-reaching games in the user's selected TC, where `expected_score ∈ [0, 1]` is computed from the entry-ply Stockfish eval via the Lichess winning-chances sigmoid (cp) or direct 0/1 mapping (mate). Calibrates Card 2 row 2 ("Achievable Score") of the Endgame Overall Performance section.

**Why a separate subchapter from 3.1.4:** 3.1.4 measures the **final** EG-only score (where the user actually finishes after playing the endgame). 3.1.3 measures the **predicted-from-position** score at endgame entry (what an engine would expect from the position, before the user touches it). The gap between 3.1.3's pooled cohort band and the user's `entry_xs` answers "did the user walk into a worse-than-cohort position?" — separate from the "what did they do with it?" signal in 3.1.4. Both are needed for the Endgame Start vs End twin-tile section (Phase 81/83).

**Per-user metric:**
- `expected_score` per game = Lichess winning-chances sigmoid applied to `eval_cp × color_sign` (mate forces 0 or 1), at the first endgame-class ply.
- `entry_xs` = mean per game in the user's selected TC, restricted to endgame-reaching games (`game_id` in `endgame_game_ids`).
- Same `≥6 plies with endgame_class IS NOT NULL` gate as 3.1.4 / 3.1.5 / 3.2.1 / 3.3.1 / 3.4.1. The metric is uncentered (no baseline subtract); cohort band is direct.

**Sample floor:** ≥20 endgame-entry games per user per cell (matches 3.1.4's per-user floor).

##### Currently set in code

| Constant | Live value | File |
|---|---:|---|
| `entry_expected_score` ZoneSpec | `[0.45, 0.55]` (re-grep at run time) | `app/services/endgame_zones.py` |
| `ENTRY_EXPECTED_SCORE_NEUTRAL_MIN/MAX` | generated from the ZoneSpec | `frontend/src/generated/endgameZones.ts` |
| `entryExpectedScoreZoneColor()` | TBD (generated) | `frontend/src/generated/endgameZones.ts` |

The cohort band is a **dedicated EG-entry score band** — not shared with `SCORE_BULLET_NEUTRAL_*` (which drives the Openings per-position score bullet on a different population) or with `endgame_score` (which drives the 3.1.4 final-score zone). All three populations differ; do not retune one band based on another's data.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.1.3 Achievable Score (Stockfish-predicted expected score at EG entry)".

##### Output

1. **5×4 cell table** of per-user `entry_xs` (`p25 / p50 / p75 (n_users)`), sparse cell footnoted.
2. **TC marginal** (4 rows pooled across ELO): `n_users / mean / p25 / p50 / p75`.
3. **ELO marginal** (5 rows pooled across TC): same columns.
4. **Pooled overall**: 1 row — feeds the cohort-band recommendation.
5. **Recommendations:**
   - **Sanity check on equal-footing filter (game-time bucketing aware)**: under rating-at-game-time bucketing the 800–1600 game-time buckets should sit within ≈±1.5 pp of 0.50 (the chess-fairness null) with **no monotone rise** across them — that is the test the equal-footing filter must pass. Do **not** expect 2000/2400 to land at 0.50: a monotone-rising residual there (≈+2–3 pp) is the **known, documented out-of-scope confound** (rating-lag tail + `select_benchmark_users.py` D-01 no-cheat-filtering), not a filter failure. Treat a 2000/2400 residual as expected and footnote it; do **not** "fix" it by relaxing the equal-footing window or re-collecting. Only flag if 800–1600 themselves drift above ≈0.515 or show a monotone ramp (that would indicate the filter or game-time bucketing is misapplied). See "Rating-lag selection bias (game-time bucketing)" in chapter 1.
   - **Cohort neutral band** = pooled `[xs_p25, xs_p75]`, rounded to 2 decimal places. Asymmetric is OK (the cohort skill edge sits ~+1 pp above 50%).
   - **Editorial tightening (D-15, memory `feedback_zone_band_judgement.md`)**: if pooled IQR is wide enough that meaningful effects would land in `typical`, tighten inside IQR so the tile actually paints red/green. For this metric pooled IQR is already ~9 pp wide — usually no further tightening is needed (unlike `entry_eval_pawns` where the pawn-unit IQR of ±0.75 was tightened to ±0.50).
   - **Recommendation routing**: this calibration goes into a new EG-entry score-zone entry in the Python `ZONE_REGISTRY` and a regenerated `endgameZones.ts` (do **not** retune `SCORE_BULLET_NEUTRAL_*` or the 3.1.4 `endgame_score` band — different populations).
6. **Collapse verdict block**: TC d_max + ELO d_max from per-user `entry_xs` distribution, plus a 5×4 heatmap of `xs_p50`. Per the canonical thresholds (< 0.2 collapse / 0.2–0.5 review / ≥ 0.5 keep separate).

#### 3.1.4 Endgame Score (per-user, EG-only)

**Question:** How does the per-user **absolute** endgame score (`(W + 0.5·D) / total` over endgame-reaching games) distribute across the population, and does it shift across (TC × ELO) cells? This calibrates Card 3 ("Games with Endgame") of the Endgame Overall Performance section, and confirms whether the score bullet's static 0.45–0.55 / 0.25–0.75 axis remains population-honest at the EG-only subset.

**Why a separate subchapter from 3.1.6:** 3.1.6 measures the **differential** `eg_score − non_eg_score` (does the user lose ground in endgames?). 3.1.4 measures the **absolute** EG-only score (where do they actually finish?). The live UI tile reads the absolute number against a fixed 50% null; 3.1.4's pooled distribution and per-cell spread tell us whether a cohort-band overlay is needed (per-ELO or pooled) and where its `[p25, p75]` bounds sit.

**Per-user metric:**
- `eg_score = (W + 0.5·D) / total` over the user's endgame-reaching games in their selected TC.
- "Endgame-reaching" = `game_id` in `endgame_game_ids` (the shared `≥6 plies with endgame_class IS NOT NULL` building block — same gate 3.1.5 / 3.1.6 / 3.2.1 / 3.3.1 / 3.4.1 use). The metric is the simple per-user score; it is **not** centered on any baseline (the live tile's null is a fixed 50%).

**Sample floor:** ≥20 endgame games per user per cell (matches 3.2.1's per-user floor; tighter than 3.1.6's ≥30 because there is no non-endgame slice to also pass a floor on).

##### Currently set in code

| Constant | Live value | File |
|---|---:|---|
| `SCORE_BULLET_CENTER` | `0.5` | `frontend/src/lib/scoreBulletConfig.ts` |
| `SCORE_BULLET_NEUTRAL_MIN` | `-0.05` | same |
| `SCORE_BULLET_NEUTRAL_MAX` | `+0.05` | same |
| `SCORE_BULLET_DOMAIN` | `0.25` (half-width — axis 0.25–0.75) | same |

The score-bullet config is **shared** with the Openings score bullet (per-position WDL on the Moves tab). 3.1.4 calibrates the EG-only subset specifically — if the pooled EG `[p25, p75]` differs materially from the existing ±0.05 band, the right call is usually a dedicated EG-only zones module (mirroring `endgameEntryEvalZones.ts` vs `openingStatsZones.ts`), not retuning the shared constant.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.1.4 Endgame Score (per-user, EG-only)".

##### Output

1. **5×4 cell table** of per-user `eg_score` (`p25 / p50 / p75 (n_users)`), sparse cell footnoted.
2. **TC marginal** (4 rows pooled across ELO): `n_users / mean / SD / p25 / p50 / p75`.
3. **ELO marginal** (5 rows pooled across TC): same columns.
4. **Pooled overall**: 1 row — feeds the cohort-band recommendation.
5. **Recommendations:**
   - **Cohort neutral band** = pooled `[eg_p25, eg_p75]`, rounded to 2 decimal places. Compare to `[SCORE_BULLET_CENTER + SCORE_BULLET_NEUTRAL_MIN, SCORE_BULLET_CENTER + SCORE_BULLET_NEUTRAL_MAX] = [0.45, 0.55]`. **Sanity check (game-time bucketing aware)**: the 800–1600 game-time buckets should land within ≈±1.5 pp of 0.50 with no monotone rise — flag only if *those* drift above ≈0.515 or ramp monotonically. A monotone 2000/2400 residual (≈+2–3 pp) is the **known out-of-scope confound** (rating-lag tail + D-01 no-cheat-filtering), expected and footnoted, **not** a filter failure and **not** to be fixed by relaxing the equal-footing window. Do not apply the old blanket `|pooled mean − 0.50| > 0.01` test across all buckets — it false-positives at 2000/2400 by design. See "Rating-lag selection bias (game-time bucketing)" in chapter 1.
   - **Cohort domain bounds** = pooled `[eg_p05, eg_p95]`. Compare to `[0.25, 0.75]` (current bullet axis).
   - **Per-ELO stratification check**: if ELO-marginal `eg_p50` spread (max − min) exceeds the pooled IQR width, recommend a per-ELO `ENDGAME_SCORE_ZONES` registry (mirroring `ENDGAME_SKILL_ZONES`) — see SEED-013 Plan 3.
   - **Recommendation routing**: if collapse verdict says "single global zone", calibration goes into a new EG-only score-zone module (do **not** retune the shared `SCORE_BULLET_NEUTRAL_*` — that constant also drives the Openings score bullet, where the population is different).
6. **Collapse verdict block**: TC d_max + ELO d_max from per-user `eg_score` distribution, plus a 5×4 heatmap of `eg_p50`. Per the canonical thresholds (< 0.2 collapse / 0.2–0.5 review / ≥ 0.5 keep separate).

#### 3.1.5 Achievable Score Gap

**Question:** How does per-user `achievable_score_gap = mean(actual_score_i − expected_score_i)` (the **paired per-game** gap between what the user achieved and what Stockfish predicted at endgame entry) distribute across the population, and does it shift across (TC × ELO) cells? Calibrates the "Achievable Score Gap" gauge in the "Endgame Score Differences" row of the Endgame Overall Performance section.

**Why a separate subchapter from 3.1.3 and 3.1.6:** 3.1.3 measures the **predicted** score at entry (`entry_xs = avg(expected_score)`). 3.1.4 measures the **achieved** score in endgames (`eg_score`). 3.1.5 (this subchapter) measures their **paired per-game difference** — the gauge in the UI reports a single per-user number, not a difference of two pooled means, so the per-game variance matters for the CI computation. (Mathematically `mean(actual − expected) ≡ mean(actual) − mean(expected)` over the same game set, but the live `compute_paired_difference_test` consumes the per-game `d_i` array directly for its SE; calibrating from `d_i` keeps the benchmark variance comparable to the live CI.) 3.1.6 measures a different population-level gap: `eg_score − non_eg_score` (endgame vs non-endgame games), which has nothing to do with the engine prediction.

**Live-UI provenance:** mirrors `_get_endgame_performance_from_rows` in `app/services/endgame_service.py` (paired-diff accumulator). The filter for the per-game pair is: `eval_mate IS NOT NULL` (mate INCLUDED, mapped to 0/1 via `eval_mate_to_expected_score`) OR (`eval_cp IS NOT NULL` AND `|eval_cp| < EVAL_CLIP_MAX_CP = 2000`). Both-NULL games are dropped. `actual_score_i ∈ {0.0, 0.5, 1.0}` via `derive_user_result`.

**Per-user metric:**
- `expected_score_i` per game = Lichess winning-chances sigmoid on user-POV `eval_cp` (mate forces 0/1 in user-POV), at the first endgame-class ply. Same definition as 3.1.3, but with **mate INCLUDED** and `|eval_cp| >= 2000` *clipped* (i.e. those games are excluded from both accumulators identically — see live code).
- `actual_score_i` per game = 1.0 / 0.5 / 0.0 from `g.result × g.user_color`.
- `d_i = actual_score_i − expected_score_i`.
- `achievable_score_gap = mean(d_i)` per user, over their endgame-reaching games in the selected TC.

**Sample floor:** ≥20 paired games per user per cell (matches the live `PVALUE_RELIABILITY_MIN_N = 10` for p-value gating, but doubled here to align with 3.1.3 / 3.1.4 cohort-band floors).

##### Currently set in code

| Constant | Live value | File |
|---|---:|---|
| `ACHIEVABLE_SCORE_GAP_*` (gauge zones) | re-grep at run time | `app/services/endgame_zones.py` (`achievable_score_gap` ZoneSpec) → generated `frontend/src/generated/endgameZones.ts` |
| `PVALUE_RELIABILITY_MIN_N` | 10 | `app/services/endgame_service.py` |
| `EVAL_CLIP_MAX_CP` | 2000 | `app/services/endgame_service.py` (D-07 clip — same as `EVAL_OUTLIER_TRIM_CP` in MG-entry) |

The Achievable Score Gap gauge is centered at 0 (the "you scored exactly what Stockfish expected" null). Display the live neutral and domain bounds in pp (`±Npp`) when comparing to recommendations.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.1.5 Achievable Score Gap".

##### Output

1. **5×4 cell table** of per-user `achievable_gap` (`gap_p25 / gap_p50 / gap_p75 (n_users)`), all rendered as **pp** (multiply by 100, one decimal, suffix `pp`). Sparse cell footnoted.
2. **TC marginal** (4 rows pooled across ELO): `n_users / gap_mean / gap_sd / gap_p25 / gap_p50 / gap_p75` — all gap columns in pp.
3. **ELO marginal** (5 rows pooled across TC): same columns.
4. **Pooled overall**: 1 row — feeds the cohort-band recommendation.
5. **Recommendations:**
   - **Sanity check on engine alignment**: pooled mean should sit within `±1pp` of 0 (the engine-alignment null). A persistent positive gap means the cohort systematically outperforms the engine prediction at endgame entry, which would point to a model-calibration bug rather than a population effect.
   - **Cohort neutral band** = pooled `[gap_p25, gap_p75]` rendered in pp, rounded to whole pp. Symmetric `±Npp` only if `|pooled mean| < 1pp`; otherwise asymmetric (the engine-alignment null is at 0, not at the population median).
   - **Cohort domain bounds** = pooled `[gap_p05, gap_p95]` in pp, rounded to whole pp.
   - **Editorial tightening (memory `feedback_zone_band_judgement.md`)**: if pooled IQR is wide enough that meaningful effects would land in `typical`, tighten inside IQR so the tile actually paints red/green.
   - **Recommendation routing**: live constants for this gauge are the `achievable_score_gap` ZoneSpec in `app/services/endgame_zones.py` (generated as `ACHIEVABLE_SCORE_GAP_NEUTRAL_MIN/MAX`). Do **not** retune the 3.1.6 `SCORE_GAP_*` constants — that gauge measures a different gap.
6. **Collapse verdict block**: TC d_max + ELO d_max from per-user `achievable_gap` distribution, plus a 5×4 heatmap of `gap_p50` (rendered as pp). Per the canonical thresholds (< 0.2 collapse / 0.2–0.5 review / ≥ 0.5 keep separate).

#### 3.1.6 Endgame Score Gap and Timeline

**Question:** How does per-user `eg_score − non_eg_score` distribute across the population, and does the distribution shift across (TC × ELO) cells? Calibrates the "Endgame Score Gap" gauge in the "Endgame Score Differences" row of the Endgame Overall Performance section, plus the eg/non-eg timeline overlay.

**Per-user metrics:**
- `eg_score` = avg score in endgame games (within selected TC)
- `non_eg_score` = avg score in non-endgame games (within selected TC)
- `diff` = eg_score − non_eg_score

##### Query

Reference SQL (QA only): `references/queries.md` → "3.1.6 Endgame Score Gap and Timeline".

##### Output

1. **5×4 cell table** of per-user `diff` distribution (`diff_p25 / diff_p50 / diff_p75 (n)`).
2. **TC marginal** (4 rows pooled across ELO): `n_users / mean / SD / p25 / p50 / p75`.
3. **ELO marginal** (5 rows pooled across TC): same columns.
4. **Pooled overall**: 1 row (used for the score-gap gauge recommendation).
5. Recommendations:
   - **Score-gap gauge neutral zone** = pooled `[diff_p25, diff_p75]` (rendered as pp). Compare to `SCORE_GAP_NEUTRAL_MIN/MAX` (live constants quoted in native unit, e.g. `−0.10 / +0.10` ≡ `±10pp`). Use **keep symmetric ±10pp** unless `|median| ≥ 5pp` (out-of-scope guard).
   - **Score-gap gauge half-width** = pooled `max(|diff_p05|, |diff_p95|)` in pp. Compare to `SCORE_GAP_DOMAIN`.
   - **Timeline neutral zone** = intersection of pooled `[eg_p25, eg_p75]` and `[non_eg_p25, non_eg_p75]` (timeline Y-axis renders as percent). If overlap ≥ 50% of narrower interval, propose `[max(p25s), min(p75s)]` as a single unified band.
   - **Timeline Y-axis** = `[min(eg_p05, non_eg_p05), max(eg_p95, non_eg_p95)]` padded, rendered as percent.
6. **Collapse verdict block** (per `diff` distribution): `tc_d_max`, `elo_d_max`, 5×4 heatmap of `diff_p50` (rendered as pp).

---

### 3.2 Endgame Metrics and ELO

Maps to the page H2 of the same name. Hosts `EndgameMetricsByTcSection` (per-TC Conv/Par/Recov gauges in `EndgameMetricsByTcCard`) and `EndgameEloTimelineSection`.

**ELO timeline note**: no current SKILL calibration. The ELO timeline visualizes per-user rating progression in endgame games — out of scope until a UI argument warrants a population-level overlay.

#### 3.2.1 Conversion / Parity / Recovery + Endgame Skill

**Question:** How do per-user Conversion/Parity/Recovery rates and composite Endgame Skill distribute across cells? Does each metric collapse across TC and/or ELO?

##### Eval-bucket rule (REFAC-02 — mirrors `_classify_endgame_bucket`)

Per-game classification uses the Stockfish eval at the **first endgame ply** of the game. The old `material_imbalance + 4-ply persistence` proxy is gone — REFAC-02 replaced it with a single-point engine eval. With ~100% engine-eval coverage at endgame entry on the benchmark DB, NULL eval should be a rounding error; any remaining NULLs route to `parity`.

- `user_eval = sign * eval_cp` where `sign = +1` for white, `−1` for black.
- If `eval_mate IS NOT NULL`: treat as ±∞ in the user's perspective (positive `user_eval = sign * eval_mate > 0` ⇒ user has the mate ⇒ conversion; negative ⇒ recovery).
- Else if `eval_cp IS NOT NULL`: bucket on `user_eval` vs `EVAL_ADVANTAGE_THRESHOLD = 100` cp.
  - `conversion` if `user_eval >=  100`
  - `recovery`   if `user_eval <= -100`
  - `parity`     otherwise
- Else (both NULL): `parity`.

The mate-score handling matches `_classify_endgame_bucket` exactly — mate scores skip the cp threshold and force conversion/recovery.

##### Per-bucket rate definitions (mirror `_endgame_skill_from_bucket_rows`)
- conversion → `1.0` if user won else `0.0` (Win %)
- parity → user score `1.0 / 0.5 / 0.0` (Score %)
- recovery → `1.0` if user won or drew else `0.0` (Save %)

##### Population bucket prevalence (reference, 2026-05-03)

How endgame-entry games partition into the three buckets across the benchmark DB (selected users, `status='completed'`, sparse `(2400, classical)` cell excluded). Useful as a sanity check for bucketing changes — if a refactor of the eval rule moves these numbers more than ~1pp it warrants investigation.

Cell = `n (%) [avg user_eval_cp]`. The eval is `sign * eval_cp` (user-perspective), averaged across games where `eval_cp IS NOT NULL` (mate scores excluded from the average).

| Filter | n_games | conversion | parity | recovery | overall avg eval |
|---|---:|---:|---:|---:|---:|
| Base only (`rated AND NOT is_computer_game`) | 708,032 | 274,391 (38.75%) [+430 cp] | 177,987 (25.14%) [+1 cp] | 255,654 (36.11%) [−429 cp] | +12 cp |
| Base + equal-footing (`abs(opp_rating − user_rating) ≤ 100`) | 554,608 | 211,443 (38.12%) [+430 cp] | 137,133 (24.73%) [+1 cp] | 206,032 (37.15%) [−430 cp] | +4 cp |

The equal-footing filter retains ~78% of games and shrinks the conversion–recovery gap from +2.7pp to +1.0pp, consistent with higher-rated cohorts padding their conversion rate via softer matchmaking. The overall user-perspective eval also shrinks from +12 cp to +4 cp, confirming the same matchmaking confound at the eval level. Per-bucket eval magnitudes (~±430 cp) are nearly identical across filter regimes — the equal-footing filter changes which games qualify, not the within-bucket eval distribution. Buckets are roughly balanced (≈38 / 25 / 37), so eval-coverage regressions to NULL would noticeably swell the parity bucket and shift its avg-eval column toward the games-without-eval cohort's true distribution.

##### Eval distribution at endgame entry (reference, 2026-05-03)

Shape of the per-game user-perspective eval (`sign * eval_cp`) at first endgame ply, equal-footing filter applied, mate scores and NULL eval excluded. Useful when evaluating whether to surface "avg eval at endgame entry" as a user-facing metric — the per-game noise is the relevant constraint for any per-user mean displayed in the live UI.

**Summary** (n = 541,642): mean = **+4.0 cp**, **SD = 417.9 cp**, median = 0, IQR `[−300, +312]`, p05/p95 `[−681, +684]`.

**Histogram (100 cp bins, % of games):**

| bin (cp) | pct | bin (cp) | pct |
|---:|---:|---:|---:|
| ≤ −1000 | 0.45 | +0…+100 | **13.76** |
| −1000…−900 | 0.55 | +100…+200 | 6.44 |
| −900…−800 | 1.18 | +200…+300 | 5.72 |
| −800…−700 | 2.28 | +300…+400 | 5.71 |
| −700…−600 | 3.18 | +400…+500 | 7.08 |
| −600…−500 | 4.97 | +500…+600 | 5.07 |
| −500…−400 | 6.87 | +600…+700 | 3.26 |
| −400…−300 | 5.50 | +700…+800 | 2.29 |
| −300…−200 | 5.53 | +800…+900 | 1.22 |
| −200…−100 | 6.29 | +900…+1000 | 0.56 |
| −100…0 | **11.62** | ≥ +1000 | 0.48 |

**Shape:** strong central peak (~25% of games within ±100 cp), gentle dip in ±200–300, mild secondary shoulders around ±400–500 ("piece hung in the middlegame" cohort), symmetric tails decaying out past ±1000. **Trimodal-ish, not bimodal** — the central peak dominates by a wide margin. Conv-vs-recov bucket counts (38/25/37) are not a faithful split of the eval distribution: most parity-bucket games sit in the central spike, but conversion/recovery buckets have substantial mass at moderate evals (±150-300) on top of the heavy ±400-500 shoulder.

**Sample-size implications for per-user mean significance** (test against 0, α=0.05, 80% power, with σ ≈ 418 cp ⇒ n ≈ 16·σ²/Δ²):

| effect Δ (cp) | n endgame games |
|---:|---:|
| +50 | ~1,100 |
| +100 | ~280 |
| +200 | ~70 |

So a per-user sig test against 0 reliably catches users systematically entering at ≳+150 cp ("you outplay opponents into endgames") on a few-hundred-game corpus, and will say "no signal" for genuine +50 to +100 cp users. UI copy should phrase the null as "we can't tell" rather than "no advantage."

##### Eval × clock-diff cross-user correlation (reference, 2026-05-03)

Cross-user Pearson correlation between **per-user mean eval at endgame entry** (cp) and **per-user mean clock-diff %** (`(user_clk - opp_clk) / base_time_seconds * 100`). Filter floor: ≥30 endgame games/user/TC, mate scores excluded, equal-footing applied. Computed to test whether the proposed user-facing narrative *"you enter endgames at +X cp but pay for it with Y% less time"* is supported by population-level co-movement.

| TC | n users | Pearson r | avg user_mean_eval (cp) | avg user_mean_clock_diff (%) |
|---|---:|---:|---:|---:|
| bullet | 494 | **−0.43** | −2 | −0.16 |
| blitz | 494 | **−0.33** | +14 | −1.38 |
| rapid | 482 | −0.00 | +22 | −1.47 |
| classical | 212 | +0.06 | +7 | −4.52 |
| pooled | 1,682 | −0.13 | +11 | −1.44 |

**Interpretation:** the trade-off is real in **bullet/blitz** — users who systematically enter endgames at higher eval do systematically have lower relative clock. r ≈ −0.4 is moderate but unambiguous. In **rapid/classical** the correlation collapses to zero — time isn't the binding constraint, so eval differences and clock differences come from independent sources (skill vs move-pace habits). The pooled r = −0.13 is dominated by the bullet/blitz signal.

**Design implication:** a global "you paid for it with time" framing in the live UI would tell a false causal story to roughly half of users (everyone on rapid/classical). Three honest options: (a) show the two numbers as independent facts, (b) compute per-user across-game r and gate the trade-off framing on it, (c) TC-gate the framing (bullet/blitz only). Note that this is **cross-user** correlation; the within-user across-games version is what actually backs a user's own dashboard claim, but the cross-user zero in slow TCs strongly suggests the within-user effect is unlikely to be robust there either.

**Per-user-mean averaging caveat:** the user-weighted mean eval (+11 cp pooled) sits higher than the game-weighted population mean (+4 cp from the prevalence table) because each user counts equally regardless of game count. Both numbers are "right" — pick the unit that matches the framing.

##### Endgame Skill
Unweighted mean of the non-empty per-bucket rates. A user with all three buckets has `skill = (conv + par + recov) / 3`; one with only parity has `skill = parity_rate`. Sample floor: ≥20 endgame games per user per cell + ≥2 of 3 buckets non-empty (defensive — with eval coverage near 100% essentially every user has all three).

##### Query

Reference SQL (QA only): `references/queries.md` → "3.2.1 Conversion / Parity / Recovery + Endgame Skill".

##### Output (one block per metric: Conversion, Parity, Recovery, Endgame Skill)

1. **5×4 cell table** of per-user p50 (`p50 (n_users)`).
2. **TC marginal** + **ELO marginal** percentile tables.
3. **Pooled overall** — feeds the gauge neutral-zone recommendation.
4. **Recommendations** per metric:
   - `Conversion` neutral band = pooled `[conv_p25, conv_p75]` rounded, plus the per-TC IQR. Compare to the live per-TC `TC_METRIC_BANDS` in `app/services/endgame_zones.py` (re-grep at run time).
   - `Parity` neutral band = same.
   - `Recovery` neutral band = same.
   - `Endgame Skill` is informational only (composite retracted; the generator emits no verdict). Report its distribution and recommend no zone.
   - For each, if the cell-level p50 spread across cells exceeds `2 × (band width)`, the pooled band cannot center every cell — flag in the verdict.
5. **Collapse verdict block** per metric.

---

#### 3.2.2 Per-bucket ΔES Score Gap (Section 2 — Phase 87.2)

**Question:** How does the per-span ΔES Score Gap, partitioned by the **eval-entry bucket** `_classify_endgame_bucket(eval_cp, eval_mate, user_color)` (conversion / parity / recovery), distribute per user per bucket? What is the per-axis (TC × ELO) Cohen's-d collapse verdict per bucket? How do the live bands in `ZONE_REGISTRY["score_gap_{conv,parity,recov}"]` compare?

**User-facing terminology** (per CONTEXT.md D-07):
- Card row labels: **"Conversion Score Gap"** / **"Parity Score Gap"** / **"Recovery Score Gap"** / **"Skill Score Gap"**.
- Glossary umbrella: **"Section 2 Score Gap"** (disambiguates from "Endgame Score Gap", "Achievable Score Gap", and "Endgame Type Score Gap").
- Internal identifiers: `score_gap_{conv,parity,recov}` (`ZONE_REGISTRY` keys; per-TC overrides in `TC_METRIC_BANDS`). There is no skill key.

**Per-user metric definition (per bucket):**
- One row per qualifying span: `(game_id, endgame_class, span_min_ply)` with ≥ `ENDGAME_PLY_THRESHOLD` (= 6) plies.
- **Bucket assignment:** `_classify_endgame_bucket(eval_cp, eval_mate, user_color)` at the span-entry eval. `eval_cp ≥ +100 cp` (user-perspective) → conversion; `eval_cp ≤ −100 cp` → recovery; else parity. Mate scores force conversion (user-favorable mate) or recovery (user-unfavorable mate). NULL eval → parity (non-issue in practice on the benchmark DB; eval coverage is ~100%).
- **`gap_span`** = `exit_score − ES_entry` per Phase 87.1's `_compute_span_gap` formula (reused verbatim — see §3.4.2 for the full derivation). Sign convention: positive = user outperformed the Stockfish baseline across this span.
- **`per_user_per_bucket_mean`** = `mean(gap_span)` over all qualifying spans in that bucket for that user.
- **Skill aggregate (D-01):** equal-weighted mean of the three bucket means: `Skill_ΔES = (mean_conv + mean_parity + mean_recov) / 3`. Buckets with `n < CONFIDENCE_MIN_N` (= 10) are dropped from the average (denominator → 2 or 1). If all three are below the floor, Skill ΔES is null.

**Sample floor:** ≥ 20 qualifying spans per user per bucket per cell (mirrors the §3.4.2 span floor). For the Skill aggregate, require ≥ 10 spans per active bucket before including it in the equal-weighted mean, matching `CONFIDENCE_MIN_N`.

**Cohen's-d collapse verdict per axis (TC, ELO):**
Apply the same 3-level pattern as §3.4.2: `d < 0.2` collapse, `0.2 ≤ d < 0.5` review, `d ≥ 0.5` keep separate. Compute per bucket (conv, parity, recov, skill) separately — buckets may diverge.

**Sigmoid-bias expectation** (per RESEARCH §/benchmarks Cohen's-d collapse expectation):
- **Conv bucket** likely skews negative: `ES_entry ≈ 0.6`, limited upside (ceiling at 1.0), so mean gap tends below 0.
- **Recov bucket** likely skews positive: `ES_entry ≈ 0.4`, limited downside (floor at 0.0), so mean gap tends above 0.
- **Parity bucket** roughly symmetric: no strong sigmoid asymmetry near 0.5.
- **Skill** (equal-weighted mean) should partially wash out asymmetry.
- If observed verdicts match this prediction, divergent per-bucket bands are the right output — do not force a single global band.

**Decision rule for updating zone bands:**
- If both axes collapse for a bucket: recommend a single pooled [p25, p75] band for `ZONE_REGISTRY["score_gap_<bucket>"]`.
- If the ELO axis "keeps separate" for a bucket: decide whether to stratify (this phase keeps the scalar MetricId — per-ELO stratification deferred to a follow-on phase).
- Per memory `feedback_zone_band_judgement.md`: tighten the band when small effects are meaningful, even if Cohen's d straddles the collapse threshold.
- Per memory `feedback_llm_significance_signal.md`: do not add a separate sig-test signal to the LLM payload. Tighten the cohort band instead.

**Output instructions:**
1. Report the per-bucket IQR table and collapse verdict under §3.2.2.
2. Recommend `(typical_lower, typical_upper)` per bucket against the live `ZONE_REGISTRY["score_gap_{conv,parity,recov}"]` bands and the per-TC `TC_METRIC_BANDS` in `app/services/endgame_zones.py`.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.2.2 Per-bucket ΔES Score Gap (Section 2 — Phase 87.2)".

##### Output

For the §3.2.2 block in `reports/benchmark/benchmarks-latest.md`:

1. **Per-bucket per-cell table** (rows = bucket × elo_bucket × tc_bucket): `n_users | mean | sd | p05 | p25 | p50 | p75 | p95`. Sparse cell `(2400, classical)` shown with footnote if present in cell-level grid but excluded from marginals.

2. **Pooled-by-bucket summary row**: `bucket | n_users | pooled_mean | pooled_sd | p25 | p50 | p75`. This is the primary input for the [p25, p75] neutral band recommendation.

3. **Cohen's-d collapse verdict per axis per bucket** (TC and ELO): compute `d_max = max_group_mean - min_group_mean / sqrt(avg group variances)` across the TC (resp. ELO) levels, per bucket. Apply the 3-level threshold. Report the verdict per bucket in a table: `bucket | TC d_max | TC verdict | ELO d_max | ELO verdict`.

4. **Sigmoid-bias check**: compare the sign and magnitude of `pooled_mean` for conv vs recov. Note whether the expected asymmetry (conv negative, recov positive) is confirmed — if it is, divergent per-bucket bands are the right output.

5. **Recommended `ZONE_REGISTRY` updates**: per-bucket [p25, p75] rounded to nearest 1pp; note whether to keep separate per-bucket or collapse to a global band.

6. **Skill aggregate stats**: for each user with ≥ 2 active buckets (n >= 10 per bucket), compute the equal-weighted mean across active buckets and report pooled mean, sd, p25, p50, p75 for the Skill metric.

---

#### 3.2.3 Rate vs. score-gap divergence (Conversion & Recovery cross-cut)

**Derived — no new query.** This subchapter synthesizes the §3.2.1 raw rates against the §3.2.2 ΔES score gaps for the conversion and recovery buckets. Its job is to surface where the two views of the *same* endgame situation disagree about which axis carries the signal, because that disagreement is what decides whether Section 2's conversion/recovery bullets need a stratified registry.

##### What to compute

Reuse the §3.2.1 per-user `conv_p50` / `recov_p50` cell tables and marginals, and the §3.2.2 per-bucket `mean_gap` cell tables and marginals. For conversion and recovery each, build a 2×2 of `{ELO axis, TC axis} × {raw rate, score gap}` reporting the marginal sweep (min→max level) and the Cohen's `d_max` + verdict already computed upstream. No SQL re-run — pull the numbers from the §3.2.1 and §3.2.2 blocks of the same report.

##### What to report in `reports/benchmark/benchmarks-latest.md` under §3.2.3

1. **Axis-driver table** — for Conversion and Recovery, side by side:

   | metric | ELO sweep (raw rate) | ELO d / verdict | TC sweep (raw rate) | TC d / verdict | ELO sweep (score gap) | ELO d / verdict | TC sweep (score gap) | TC d / verdict |

2. **Divergence callout** — explicitly flag any bucket where the raw-rate verdict and the score-gap verdict disagree on the *same axis* (e.g. raw recovery ELO `review` at d≈0.40 vs. recovery-gap ELO `keep separate` at d≈0.85). Explain the mechanism: the raw rate is flat across that axis because the engine-expected score moves *with* the cohort, so the absolute rate masks a relative-skill signal that the gap (which subtracts ES_entry) exposes.

3. **Mirror-axis note** — state when the two buckets move *opposite* directions on an axis (raw recovery falls bullet→classical while raw conversion rises), and that the score gaps for both compress toward their off-zero null as players strengthen and games slow (closer to engine play).

4. **Implication line** — one sentence per divergent bucket: does the gap's stronger axis signal change the §3.2.2 "registry stays scalar" deferral recommendation, or is the scalar pooled band still defensible for this phase. This is advisory only; the binding band recommendation stays in §3.2.2.

##### Snapshot — 2026-05-16 dump (carry forward, refresh each run)

- **Conversion**: raw rate driven by *both* axes same direction (ELO 66.8%→74.9% d=0.82 keep; TC 65.1%→75.6% d=1.02 keep). Score gap also both axes, both compressing toward the −6pp sigmoid null (ELO −14.0pp→−0.3pp d=1.62; TC −13.1pp→−2.0pp d=1.18). **No divergence** — rate and gap agree conversion is a two-axis metric.
- **Recovery**: raw rate is a **TC-only** story (ELO 29.7%→33.0% ~flat d=0.40 review; TC 35.6%→25.0% d=1.10 keep), and runs *opposite* to conversion on TC (more time → less recovery, because the opponent also converts cleanly). The score gap **re-exposes the ELO signal** (ELO +10.7pp→+4.3pp d=0.85 keep; TC +12.8pp→+1.0pp d=1.63 keep). **Divergence on the ELO axis**: weak players over-perform the engine far more when recovering (+10.7pp) than strong players (+4.3pp); the flat raw rate hides this because engine expectation rises with the cohort.
- **Implication**: the recovery-gap ELO `keep separate` (d=0.85) is the strongest argument against §3.2.2's scalar-registry deferral. Recommendation unchanged for this phase (scalar pooled band ships), but flag recovery as the first candidate if/when per-(TC×ELO) stratification of the Section 2 buckets is revisited.

---

### 3.3 Time Pressure

Maps to the page H2 of the same name. Hosts `EndgameTimePressureSection` (per-TC `EndgameTimePressureCard` with `ScoreGapByTimePressureChart`) and `EndgameClockDiffOverTimeChart`.

#### 3.3.1 Clock pressure at endgame entry

**Question:** How do per-user clock-diff (% of base time) and net-timeout-rate distribute per cell?

**Primary metric: % of base time.** Live gauge compares `user_avg_pct − opp_avg_pct`, both = `clock_seconds / base_time_seconds * 100`.

##### SQL approximation

The backend scans ply arrays for the first non-NULL clock per parity. SQL approximates by taking clocks at `entry_ply` and `entry_ply + 1` and routing by parity + user_color. This misses NULL-clock plies; small systematic bias vs backend logic.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.3.1 Clock pressure at endgame entry".

##### Output

Two metric blocks (% diff, net timeout). Each:
1. **5×4 cell table** of per-user p50.
2. **TC + ELO marginals** with full percentiles.
3. **Recommendations**:
   - `NEUTRAL_PCT_THRESHOLD` = pooled `[pct_p25, pct_p75]` rounded. Compare to live ±10pp.
   - `NEUTRAL_TIMEOUT_THRESHOLD` = pooled `[net_p25, net_p75]`. Compare to live ±5pp.
   - If TC verdict = `keep`, recommend per-TC thresholds (one value per TC).
4. **Collapse verdict block** per metric.

#### clock-gap-%

**Shape:** per-user mean `(my_clock - opp_clock) / base_clock` at endgame entry, computed per `(user_id, TC, ELO)` cell. Single-dimension metric (no sub-bins). Each user contributes one mean value across their games in the cell. Aggregated across users for the Cohen's d and IQR band computation.

**SQL skeleton:** extend the §3.3.1 standard CTE above. Add a `per_user_gap` CTE that computes per-user mean clock gap per `(user_id, elo_bucket, tc)`, reusing the same `selected_users`, `first_endgame`, `clock_raw`, and `routed` CTEs:

Reference SQL (QA only): `references/queries.md` → "3.3.1 clock-gap-%".

Note: the gap fraction here is `(user_clk - opp_clk) / base_clock` (dimensionless, range roughly -1 to +1). Multiply by 100 for percentage display if preferred; the zone constants use the fractional form.

**Expected verdict:** collapse on both TC and ELO axes. The prod-DB distribution (88-RESEARCH.md §Q1) shows skewness approximately -0.05 to -0.09 across TCs (near-symmetric), with IQR approximately ±10–16pp. The modest TC-level difference in mean gap (bullet: -1.3pp, blitz: -4.2pp, rapid: -1.5pp) is unlikely to exceed the d >= 0.2 review threshold once per-user variance is accounted for. ELO is expected to collapse similarly (clock management correlates weakly with rating at a population level).

**Output destination:** `app/services/endgame_zones.py` `ZONE_REGISTRY["clock_gap_pct"]` as a single ZoneSpec with `direction="higher_is_better"`. The zone constants are emitted as flat constants `CLOCK_GAP_NEUTRAL_MIN` / `CLOCK_GAP_NEUTRAL_MAX` in `frontend/src/generated/endgameZones.ts`, following the same pattern as `NEUTRAL_PCT_THRESHOLD`.

#### 3.3.2 Time pressure vs performance

**Question:** Does the time-pressure-vs-performance curve collapse across (TC × ELO), or does it need stratified display?

The metric is per-time-bucket (10 buckets, 0–100% time-remaining), not a single per-user value, so the verdict is computed slightly differently.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.3.2 Time pressure vs performance".

##### Output

1. **Per-bucket curves**: 10-row × 4-column table per ELO bucket (rows = time-bucket 0–9, cols = TCs). Cell = `score (n)`. Suppress n < 100.
2. **TC marginals** (pool ELO): 10-row × 4-col table — the answer to "is TC pooling justified".
3. **ELO marginals** (pool TC): 10-row × 5-col table.
4. **Verdict (per axis)**: per time-bucket, compute marginal-pair Cohen's d on **per-game-score binary outcome** (0/0.5/1) using `n / mean / var_samp`. Take **`max |d|` across buckets where ≥3 marginal levels have n ≥ 100** as the axis verdict input.
5. Recommendation: if either axis verdict ≠ `collapse`, recommend stratified display (per-TC overlay or full per-(TC × ELO) display).
6. **Collapse verdict block**: TC and ELO axes evaluated independently using the per-bucket-pooled approach.

### §3.3.3 chess-score-per-pressure-bin

**Question:** How does per-user chess score distribute across clock-pressure quintiles per (TC, ELO) cell, and can ELO (and TC) be pooled per quintile for a calibrated neutral-zone band?

**Shape:** metric-with-sub-bins. Per-user `user_score = (W + 0.5D) / N` per `(user_id × TC × ELO × quintile)` cell, where `quintile = LEAST(4, FLOOR(user_clk_pct / 20.0)::int)` and `user_clk_pct = user_clock_at_endgame_entry / base_clock * 100`. This is a per-user metric (not game-level aggregate), matching the pattern of §3.1.4 Endgame Score.

**Collapse verdict runs per quintile independently (5 verdicts)**, one per quintile axis pair. Score distributions compress at extreme quintiles (Q0: forced-loss pressure, Q4: full clock), so a global single verdict would obscure quintile-specific stratification needs.

**Shipped band shape:** 20 entries (4 TC × 5 quintile) keyed `(tc, quintile_index)`, values = Q1/Q3 of per-user `user_score` in that cell, ELO pooled by default. Any quintile where the ELO verdict is "keep separate" (d >= 0.5) gets promoted to per-(TC × ELO × quintile) for that quintile only (adds up to 5 entries per stratified quintile).

**Output destination:** `app/services/endgame_zones.py` `PRESSURE_BIN_SCORE_NEUTRAL_ZONES`. Note: `cohort_score` is NOT in this output. It comes from the live API mirror-bucket lookup, not benchmark precomputation.

**Editorial cap:** If `(p75 - p25) / 2 > PRESSURE_BIN_NEUTRAL_CAP` (= 0.06, defined in `endgame_zones.py`), cap the half-width at 0.06 symmetrically around the median. This cap is most likely to activate at extreme quintiles (Q0, Q4) where per-user sample sizes are small.

##### Query

Reference SQL (QA only): `references/queries.md` → "§3.3.3 chess-score-per-pressure-bin".

##### Collapse verdict per quintile

Run the standard Cohen's d recipe (see §"Collapse verdict methodology") independently for each of the 5 quintiles. Each quintile produces two independent verdicts: one for the TC axis and one for the ELO axis. This yields 5 separate verdicts per axis (10 total), not a single global verdict.

For each quintile, pool the cells for the marginal computation:
- **TC marginal:** pool users across ELO buckets per TC level; exclude `NOT (elo_bucket = 2400 AND tc = 'classical')`.
- **ELO marginal:** pool users across TC levels per ELO bucket; same exclusion.

Report as a verdict table:

```
Quintile 0 (0–20% clock remaining — maximum pressure):
  TC axis:  d_max = X.XX (e.g. bullet vs classical) → collapse | review | keep
  ELO axis: d_max = Y.YY (e.g. 800 vs 2400)        → collapse | review | keep

Quintile 1 (20–40% clock remaining):
  TC axis:  d_max = X.XX → collapse | review | keep
  ELO axis: d_max = Y.YY → collapse | review | keep

Quintile 2 (40–60% clock remaining):
  TC axis:  d_max = X.XX → collapse | review | keep
  ELO axis: d_max = Y.YY → collapse | review | keep

Quintile 3 (60–80% clock remaining):
  TC axis:  d_max = X.XX → collapse | review | keep
  ELO axis: d_max = Y.YY → collapse | review | keep

Quintile 4 (80–100% clock remaining — minimum pressure):
  TC axis:  d_max = X.XX → collapse | review | keep
  ELO axis: d_max = Y.YY → collapse | review | keep
```

Thresholds: d < 0.2 = collapse, 0.2–0.5 = review, >= 0.5 = keep separate (identical to §"Collapse verdict methodology"). Each quintile's verdict is independent: Q0 may require TC stratification while Q3 and Q4 collapse cleanly.

Expected outcome from benchmark data (88-RESEARCH.md §Q4): Q0 is where TC matters most (bullet score near 0.26 vs classical near 0.41 under extreme clock pressure). Q4 is expected to collapse more cleanly across TC. ELO is expected to collapse across all quintiles (current pooled d = 0.17 per §3.3.2 data).

##### Output

For each quintile where ELO verdict = "collapse" (expected default): report `(tc, quintile)` IQR band as the shipped zone bound.

1. **5×4 per-quintile verdict table** (quintiles as rows, TC/ELO axes as columns). Format: `d_max → verdict`.
2. **20-entry band table** (4 TC × 5 quintile), ELO pooled. Columns: `tc`, `quintile`, `n_users`, `p25`, `p50`, `p75`, `band_lower` (= p25 or capped), `band_upper` (= p75 or capped).
   - `band_lower = max(p25, p50 - PRESSURE_BIN_NEUTRAL_CAP)` if cap activates.
   - `band_upper = min(p75, p50 + PRESSURE_BIN_NEUTRAL_CAP)` if cap activates.
3. **Recommendations:** paste the final 20 `PressureBinBand(lower=..., upper=...)` entries as a ready-to-copy Python dict literal for `PRESSURE_BIN_SCORE_NEUTRAL_ZONES` in `app/services/endgame_zones.py`. Mark any quintile promoted to per-(TC × ELO × quintile) with a note.
4. **Collapse verdict block** per axis (TC, ELO), one block per quintile.

---

### 3.4 Endgame Type Breakdown

Maps to the page H2 of the same name. Hosts `EndgameTypeBreakdownSection` (per-TC `EndgameTypeTcCard` → per-class `EndgameTypeCard`).

#### 3.4.1 Per-class score / conversion / recovery

**Question:** How do per-game score, conversion, and recovery vary across the 6 endgame classes (rook / minor_piece / pawn / queen / mixed / pawnless), and across (TC × ELO)?

**Multi-class semantics**: per `query_endgame_entry_rows`, each `(game, endgame_class)` span ≥6 plies contributes one row. A single game traversing queen→rook contributes once to each. This is the same convention as the live Endgame Categories tab.

**Bucketing**: per REFAC-02, conv/recov is determined by the Stockfish eval at the **first ply of each class span** (not at the game's first endgame ply). This matches `query_endgame_entry_rows`, which projects per (game, endgame_class) span the eval of the span's first position (read from the row before it, see "Entry eval"). The classification rule is identical to 3.2.1: mate scores force conv/recov; otherwise cp vs ±`EVAL_ADVANTAGE_THRESHOLD = 100`; NULL routes to parity. There is no longer a 4-ply persistence join — the old material-imbalance proxy is gone.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.4.1 Per-class score / conversion / recovery".

##### Per-user per-class score distribution (for Score bullet neutral-zone calibration)

In addition to the cell-level query above, run a second pass that computes per-user-per-class chess-score and reports the IQR per class. This calibrates the per-class neutral zones for the per-card Score bullet redesigned in Phase 87 (single chess-score bullet replacing the legacy Conv+Recov peer bullets — `EndgameTypeCard.tsx` reference). Without per-class IQR the bullets fall back to the global `SCORE_BULLET_NEUTRAL_MIN/MAX = 0.45/0.55` from `scoreBulletConfig.ts`, which the 3.4.1 pooled-by-class data already shows is approximately right (all classes within ±0.5pp of 50%) — but the IQR tells us whether the global band is also the right width per class.

Reference SQL (QA only): `references/queries.md` → "3.4.1 Per-user per-class score distribution".

##### Per-class per-axis conv/recov rate distribution (for TC / ELO collapse verdicts)

The pooled-by-class and per-cell tables above answer "does the metric vary **across class**". They do **not** answer "does conversion (resp. recovery) **within** a class vary across TC / ELO" — the question that decides whether `PER_CLASS_GAUGE_ZONES` needs to become per-(class × TC). Run two per-user passes to produce that verdict properly. Use a **per-user rate** unit (not the per-cell pooled rate): the cohort doubling (2026-05) makes per-user-per-class feasible at a ≥10-bucket-game floor for rook / minor_piece / pawn / queen / mixed across all four TCs (hundreds of users per cell). **Pawnless stays excluded** from these verdicts (n far below floor; hidden in the live UI).

Sparse-cell handling: exclude the `(elo_bucket=2400, tc='classical')` rows **at the game-row level** (`AND NOT (elo_bucket=2400 AND tc='classical')` inside `classified`) before forming per-user rates. This honors the canonical exclusion exactly while keeping the per-user units well-powered (the alternative — a 5-way `(user, elo_bucket, tc, class)` unit — is too thin per the skill's original concern; row-level exclusion sidesteps it).

**TC-axis unit** = per-`(user, tc, class)` rate (pool ELO). **ELO-axis unit** = per-`(user, elo_bucket, class)` rate (pool TC). Conversion rate = `avg(score=1.0)` over `bucket='conversion'` spans; recovery rate = `avg(score>=0.5)` over `bucket='recovery'` spans; `≥10` bucket-games per unit. Both passes share the `selected_users` / `class_span` / `bucketed` / `classified` CTEs from the cell-level query above (with the row-level sparse exclusion added to `classified`); only the final per-user grouping differs.

Reference SQL (QA only): `references/queries.md` → "3.4.1 Per-class per-axis conv/recov rate distribution".

**Cohen's d (per class, per axis, per metric)**: `d = (max_group_mean − min_group_mean) / sqrt(mean(group variances))` over the TC (resp. ELO) group means/variances from the pass above. Apply the canonical 3-level threshold (`<0.2` collapse / `0.2–0.5` review / `≥0.5` keep separate). This is the same recipe every other subchapter uses; the only difference is the per-user unit is a within-class rate rather than a score.

##### Output

For each of the three metrics (score / conversion / recovery):

1. **One sub-table per endgame class** (6 sub-tables): rows = ELO bucket (5), columns = TC (4). Cell = `metric (n)`. Suppress per sample-floor (n_games < 100 for score; n_conv < 30 for conv; n_recov < 30 for recov).
2. **Pooled-by-class summary** (collapses ELO and TC): one row per class with pooled `score / score_diff / conversion / recovery` and sample sizes.
3. **Per-class chess-score IQR table** (new — from the per-user query above): columns `endgame_class | n_users | mean | p10 | p25 | p50 | p75 | p90`. This is the row most likely to drive the Score-bullet neutral-zone calibration in `EndgameTypeCard.tsx`.
4. **Recommendations**:
   - **Per-class Score-bullet neutral zone** (currently global `SCORE_BULLET_NEUTRAL_MIN/MAX = 0.45/0.55` in `frontend/src/lib/scoreBulletConfig.ts`, applied to every per-class card):
     - Compare per-class p25 / p75 against the global `[0.45, 0.55]` band.
     - If a class's `[p25, p75]` shifts the midpoint by > 1pp from 0.50 OR widens / narrows by > 2pp, propose a per-class override. Suggested per-class shape mirrors `PER_CLASS_GAUGE_ZONES`: a new `PER_CLASS_SCORE_BULLET_ZONES: Record<EndgameClass, { neutralMin: number; neutralMax: number }>` in `endgame_zones.py`, codegen'd to TS via `scripts/gen_endgame_zones_ts.py`, consumed in `EndgameTypeCard.tsx` via a lookup analogous to `PER_CLASS_GAUGE_ZONES[class]`.
     - If all classes stay within `[0.495, 0.505]` midpoint and `± 1pp` width vs the global band, keep the global band and document the verdict.
   - **Per-class score-diff neutral zone** (legacy `NEUTRAL_ZONE_MIN/MAX = ±0.05` in the now-deleted `EndgameWDLChart.tsx`): DEPRECATED after Phase 87 — the score-diff bullet was removed in the redesign and replaced with an absolute chess-score bullet vs the 50% baseline. Score-diff zone is no longer used by any live UI surface.
   - **Per-class conv/recov gauge zones** (`PER_CLASS_GAUGE_ZONES` in `endgame_zones.py`): already per-class as of 2026-05-01, but **TC-agnostic** (one band per class, pooling all four TCs). Compare current values against fresh pooled rates — recommend a level delta when the pooled rate drifts more than ~3pp from the live midpoint. **Additionally check the TC collapse verdict below**: if conv/recov keep-separate on the TC axis within a class (they do, as of 2026-05-27, d≈1.2–1.7 every class), the single per-class band mispaints by TC — a bullet player is judged against a band centered on the much higher slow-TC conversion (and lower slow-TC recovery). Flag this as a stratification recommendation (`PER_CLASS_GAUGE_ZONES` → per-`(class × TC)`), scoped to whether the live Endgame Type cards expose a TC filter.
5. **Per-class TC marginal + ELO marginal tables** (from the per-axis passes above): for conversion and for recovery, one table per axis with rows = class (rook/minor_piece/pawn/queen/mixed), columns = axis level (TC: bullet/blitz/rapid/classical; ELO: 800–2400). Cell = `mean (p25–p75, n_users)`. These are the per-class analogues of the §3.2.1 global conv/recov marginals and the §3.4.2 per-class gap marginals; the reader must see them, not just the verdict.
6. **Collapse verdict per (metric × class × axis)**: 5 classes × 2 rate metrics × 2 axes. For each, compute the per-user Cohen's d per the recipe above and apply the 3-level threshold. Render as a table: `class | conv TC d | conv TC verdict | conv ELO d | conv ELO verdict | recov TC d | recov TC verdict | recov ELO d | recov ELO verdict`. Keep the across-class score verdict (score is flat across class → collapse) as a separate one-liner. Pawnless is excluded (n below floor) with a footnote.

#### 3.4.2 Per-span Score Gap by Endgame Type (Phase 87.1 SEED-016)

**Question:** How does `per_span_achievable_score_gap_by_class = mean(gap_span)` distribute per user per endgame class, and does it shift across (TC × ELO) cells? Calibrates `PER_CLASS_GAUGE_ZONES[cls].achievable_score_gap` bands and the global `ZONE_REGISTRY["endgame_type_achievable_score_gap"]` ZoneSpec.

**User-facing terminology** (per CONTEXT.md D-02, amended 2026-05-15):
- Concepts / glossary label: **"Endgame Type Score Gap"** (full qualifier — disambiguates from page-level "Endgame Score Gap" and "Achievable Score Gap").
- Card row label: **"Score Gap"** (short form — card title supplies endgame type context).
- Internal identifier (code, registry, schema fields, this calibration metric): `endgame_type_achievable_score_gap` / `per_span_achievable_score_gap_by_class`. Preserves grep with the page-level `achievable_score_gap` math family (Phase 85.1).

**Per-user metric (per class):**
- One row per qualifying span: `(game_id, endgame_class)` with ≥6 plies (same gate as 3.4.1).
- `ES_entry = eval_cp_to_expected_score(entry_eval_cp, user_color)` (Lichess winning-chances sigmoid; `_signed_pawns_from_mate` saturates mate scores). Computed from the span's first ply.
- `exit_score`:
  - **Transitory span** (followed by another span in the same game): `ES_sigmoid(next_entry_eval_cp, user_color)` via `LEAD()` window over `(game_id ORDER BY span_min_ply ASC)`.
  - **Terminal span** (last span in the game): game result mapped via `user_color` → `{win: 1.0, draw: 0.5, loss: 0.0}`.
- `gap_span = exit_score − ES_entry` (sign convention per CONTEXT D-07: positive = user outperformed the Stockfish baseline across this span).
- Spans with both `entry_eval_cp IS NULL AND entry_eval_mate IS NULL` are excluded from the cohort (non-issue in practice — ≥6-ply prod eval coverage is ~100%).
- `per_span_achievable_score_gap_by_class = mean(gap_span)` per user per class.

**Sample floor:** ≥20 qualifying spans per user per class per cell (mirrors the §3.1.5 game floor; per-class cohorts are smaller, so the floor matches the per-class Conv/Recov n_games gate).

**Cohen's-d collapse verdict per axis (TC, ELO):** same 3-level pattern as §3.1.5 — `d < 0.2` collapse, `0.2 ≤ d < 0.5` review, `d ≥ 0.5` keep separate.

**Decision rule for updating zone bands** (per CONTEXT D-04):
- If both axes collapse on a given class: set `PER_CLASS_GAUGE_ZONES[cls].achievable_score_gap` to the pooled [p25, p75] for that class. The 6 per-class entries may end up identical or near-identical; that is fine.
- If both axes collapse across **all 6 classes** and the pooled-by-class bands are near-identical (midpoint within ±1pp, width within ±2pp): keep only the global `ZONE_REGISTRY["endgame_type_achievable_score_gap"]` ZoneSpec and set every `PER_CLASS_GAUGE_ZONES[cls].achievable_score_gap` to the same global band.
- If "keep separate" on ELO for any class: stratify per class (per-class bands diverge); this matches the editorial precedent from §3.1.5 (`feedback_zone_band_judgement.md` — tighten the band if small effects are meaningful).
- Per memory `feedback_llm_significance_signal.md`: do not add a separate sig-test signal to the LLM payload (Plan 04). Tighten the cohort band instead.

**Output instructions:**
1. Update `PER_CLASS_GAUGE_ZONES[<class>].achievable_score_gap` in `app/services/endgame_zones.py` per the per-class calibrated band (or set all 6 entries to the same pooled band if collapse verdict justifies).
2. Optionally update `ZONE_REGISTRY["endgame_type_achievable_score_gap"]` (the global default surfaced to the LLM payload via `assign_zone`).
3. Run `uv run python scripts/gen_endgame_zones_ts.py` to regenerate `frontend/src/generated/endgameZones.ts`. CI gates drift via `git diff --exit-code` on the generated file.
4. Add the per-class IQR table and collapse verdict to `reports/benchmark/benchmarks-latest.md` under a new §3.4.2 block; archive the previous report per the "Report file layout" rotation rule in `SKILL.md`.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.4.2 Per-span Score Gap by Endgame Type (Phase 87.1 SEED-016)".

##### Output

For each class (6 sub-tables; `pawnless` is hidden in the UI per `HIDDEN_ENDGAME_CLASSES` but the bench output keeps it for completeness):

1. **5×4 cell table** (rows = ELO bucket, columns = TC). Cell = `p50 (n_users)`. Suppress where `n_users < 20`. Sparse-cell exclusion `(2400, classical)` applies per the universal report-header rule.
2. **Pooled-by-class IQR row**: `endgame_class | n_users | mean | p25 | p50 | p75`. Drives the per-class band proposal.
3. **Cohen's-d collapse verdicts**: per class × {TC, ELO}, computed against the per-cell pooled `mean_gap`. 6 × 2 = 12 verdicts; aggregate to one verdict per axis (across-class max d) when reporting.
4. **Per-class band proposal**: `PER_CLASS_GAUGE_ZONES[cls].achievable_score_gap = (p25, p75)`. Compare against the live band in `app/services/endgame_zones.py` — recommend a delta only when |p25 - live_lower| > 0.5pp or |p75 - live_upper| > 0.5pp.
5. **Global band proposal**: pooled-across-classes [p25, p75] for `ZONE_REGISTRY["endgame_type_achievable_score_gap"]`. If all 6 classes collapse together, recommend setting this band and identical per-class entries.

**Calibration caveat (mandatory in popover copy and prompt-version bump, but recorded here for the methodology audit):** The Lichess winning-chances sigmoid under-weights endgame eval advantages (~`feedback`: `lichess-sigmoid-endgame-calibration.md`). Per-class IQR-derived zones absorb the bias so zone placement is calibrated even though absolute gap magnitudes are scale-compressed.

#### 3.4.3 Endgame Type Score vs Score Gap — agreement / redundancy analysis

**Question:** On each Endgame Type card the UI currently renders **five** signals — Conversion + Recovery gauges, Score Gap bullet (3.4.2), WDL bar, and Endgame Score bullet (3.4.1). Score and Score Gap are mathematically related (both derive from game outcome) but Score Gap also subtracts the Stockfish expected score at span entry. Are the two bullets redundant enough on real cohorts to justify dropping one?

This subchapter is the **decision input for "drop Endgame Score bullet" vs "drop WDL bar" vs "keep all three"** on the per-type cards (`EndgameTypeCard.tsx`).

**Per-user joined metric (per class):**
- Reuses the §3.4.1 per-user-per-class chess-score CTE (≥10 games gate) and the §3.4.2 per-user-per-class mean Score Gap CTE (≥20 qualifying spans gate). Equal-footing filter (`abs(opp_rating - user_rating) <= 100`) applied to both as usual.
- Inner-join on `(user_id, game-time elo_bucket, tc_bucket, endgame_class)` — a user contributes to the analysis only when both metrics clear their respective floors for that class, paired within the same game-time ELO bucket. Drop-out users are reported separately (informative — tells us how often one metric is available but the other isn't).
- Per-user pair: `(score, mean_gap)` per (cell × class).

**Comparisons computed per class** (pooled across the 4×5 cell grid, sparse-cell exclusion `(2400, classical)` applied):

1. **Pearson r** between `score` and `mean_gap`. High r (>0.85) means the two metrics rank users almost identically — the bullet rows visually carry the same information.
2. **Sign-agreement rate**: fraction of users where `sign(score − score_neutral_mid)` matches `sign(mean_gap − gap_neutral_mid)`. Score neutral mid = 0.50; Gap neutral mid = 0.0 (engine-alignment null).
3. **Zone-agreement matrix (3×3)**: classify each user into `{red, neutral, green}` on each axis using **per-class IQR-derived bands** computed from the cohort itself: red = `metric < p25_class`, green = `metric > p75_class`, neutral otherwise. Both bands are computed per class per metric (so a user is "red on rook score" if they're below the rook-cohort's p25 score). This avoids the dependence on placeholder zones in `endgame_zones.py` / `scoreBulletConfig.ts` and tests redundancy at the *visual classification* layer the UI would adopt if it switched to IQR-calibrated bands. Report the 9-cell matrix as fractions. Diagonal sum = strict agreement; off-diagonal corners (red↔green) = strong disagreement.
4. **Strong-disagreement rate**: fraction of users in opposite extreme zones (one green, the other red). The headline number for the redundancy decision.
5. **Effect-size ratio**: `stdev(metric) / (cohort IQR half-width)` for each metric. Under IQR-derived bands this is the **interquartile dispersion ratio**: ≈ 1.0 is the by-construction value for a near-symmetric unimodal distribution; values much above 1.0 signal heavy tails (the gauge will routinely paint extreme outside the IQR domain even when the user is statistically typical). Computed per class.

*Note on "lights-up" rate:* under IQR-derived bands, both `score_lights_up` and `gap_lights_up` equal 50% by construction (25% red + 25% green). The column is mechanically uninformative under this design and is omitted; discriminating-power comparison shifts to the `stdev` and `effect-size ratio` columns instead.

*Note on independence baselines* (per metric, marginally 25/50/25 across red/neutral/green):

- **Strict zone-agreement under independence** (r=0): `0.25² + 0.50² + 0.25² = 37.5%`.
- **Strong disagreement under independence** (r=0): `2 × 0.25² = 12.5%`.
- **Strict zone-agreement under perfect collinearity** (r=1): 100% (zone agreement matches sign agreement exactly).
- **Strong disagreement under perfect collinearity** (r=1): 0%.

These set the floor/ceiling for the rubric thresholds below — a strict-agreement of 50% under IQR-zones is *not* the same signal as 50% under fixed bands; it's only ~12.5pp above the independence baseline of 37.5%.

**Decision rubric** (apply per class, then aggregate; IQR-zone calibrated):

| r | Zone strict-agreement | Strong-disagreement | Recommendation |
|---|---|---|---|
| > 0.85 | > 75% | < 5% | **Drop Endgame Score bullet.** Score Gap dominates: captures everything Score does plus position-difficulty adjustment; the two bullets carry near-identical rankings. Keep WDL as the glanceable anchor. |
| 0.60–0.85 | 55–75% | 5–10% | **Drop WDL bar.** Score and Score Gap carry meaningfully different information; preserve both bullets. Card already has Conv+Recov gauges as the visual anchor, so WDL becomes the redundant one. |
| < 0.60 | < 55% | > 10% | **Keep all three.** Score, Score Gap, and WDL are reading different things; cognitive load cost is justified. Revisit whether Conv+Recov gauges can be made smaller instead. |

If classes disagree on the rubric verdict (e.g. rook says "drop Score" but minor_piece says "drop WDL"), report the per-class split and treat the **mode across the 5 visible classes** as the recommendation — `EndgameTypeCard.tsx` renders the same chart set per class, no per-class branching.

**Sample floor:** ≥30 users per class after the inner join (Pearson r with n<30 is too noisy for a 3-way decision). Suppress per-cell sub-breakdowns; this subchapter is intentionally pooled-by-class because the question is "are these signals redundant *on the card*", which is a population-level question, not a cell-stratified one.

##### Query

Reference SQL (QA only): `references/queries.md` → "3.4.3 Endgame Type Score vs Score Gap — agreement / redundancy analysis".

##### Output

For the §3.4.3 block in `reports/benchmark/benchmarks-latest.md`:

1. **Per-class summary table** (5 rows — `pawnless` hidden):

   | endgame_class | n_users | pearson_r | sign_agreement | zone_strict_agreement | strong_disagreement | score_stdev | gap_stdev |
   |---|---|---|---|---|---|---|---|

   The `score_lights_up` / `gap_lights_up` columns are dropped (mechanically 50% under IQR zones).

2. **Pooled-across-classes row** appended to the same table.

3. **Per-class IQR band table** (5 rows): `class | score_p25 | score_p75 | gap_p25 | gap_p75`. Documents the actual band edges used for zone classification so the analysis is reproducible without re-running the SQL.

4. **Per-class 3×3 zone-agreement matrices** (5 small tables, rows = score_zone, cols = gap_zone, cells = fraction).

5. **Drop-out report**: for each class, count users present in §3.4.1 only, in §3.4.2 only, and in both. Indicates how often a card would show one bullet but not the other if floors were re-aligned.

6. **Effect-size ratio table** (per class): `score_stdev / ((score_p75 − score_p25) / 2)` and `gap_stdev / ((gap_p75 − gap_p25) / 2)`. Under IQR-derived bands this is the interquartile dispersion ratio — values much above 1.0 signal heavy tails.

7. **Verdict per class** using the decision rubric table above, plus the **mode verdict** as the headline recommendation. Surface this verdict in the "Recommended thresholds summary" table at the bottom of the report as an action on `EndgameTypeCard.tsx` chart inventory (no code constant — it's a layout decision, not a threshold).

**Note on IQR-derived zones:** zone bands are self-derived from the cohort, so the analysis is independent of any placeholder in `endgame_zones.py` / `scoreBulletConfig.ts`. If §3.4.2 later calibrates `PER_CLASS_GAUGE_ZONES[cls].achievable_score_gap` to the same IQR edges this query produces, the live zone classification will match this benchmark's classification exactly. If the live bands deviate (e.g. tightened editorially), strict-agreement and strong-disagreement in the live UI will differ from this benchmark; Pearson r and sign-agreement remain band-independent and stable across regimes.

**Scope note:** This subchapter exists to inform the chart-inventory decision on `EndgameTypeCard.tsx` raised during /gsd-explore on 2026-05-15. It does not calibrate any code constants directly.
