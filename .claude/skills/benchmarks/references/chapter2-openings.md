# Benchmarks, chapter 2: Openings

> Reference for the `benchmarks` skill. The workflow, verdict thresholds, display formatting, live-constant table and report layout are in `../SKILL.md`; the SQL the generator runs is in `queries.md`.

## 2. Openings

Calibrations that feed the Openings page. Currently the only Openings-page metric this skill calibrates is **middlegame-entry eval**, which drives the Openings tab's MG-entry bullet via `frontend/src/lib/openingStatsZones.ts` and powers the live z-test in `app/services/opening_insights_constants.py`.

### 2.1 Middlegame-entry eval

**Question:** At the first ply of the middlegame, how does the per-(user, color) Stockfish eval distribute *after centering on a symmetric ±BASELINE*? The output calibrates the bullet chart's neutral and domain bounds for per-(user, opening, color) cells, where the live z-test runs `delta = signed_user_pov_eval − baseline_C` (Phase 80 area).

The shared symmetric-baseline methodology in this subchapter is referenced by **3.1.2 Endgame-entry eval** — that subchapter applies the same two-pass approach with `phase = 2` substituted throughout, and does not duplicate the methodology text.

#### Phase-entry definition

Entry ply comes from `game_positions.phase` (SmallInteger, `0=opening / 1=middlegame / 2=endgame`; see `app/models/game_position.py:90-94`). The endgame-entry definition used in 3.1.2 is consistent with 3.2.1 / 3.3.1 / 3.4.1's `endgame_class IS NOT NULL` thanks to **PHASE-INV-01** (`phase=2 ⟺ endgame_class IS NOT NULL`). Future edits to either definition must preserve this invariant — if PHASE-INV-01 is ever broken, 3.1.2's endgame metric and the 3.2.1/3.3.1/3.4.1 metrics will silently drift apart.

#### Symmetric baseline — the calibration target

The baseline encodes Stockfish's structural first-move tempo for white at the entry ply. We use a **symmetric** baseline by construction: `EVAL_BASELINE_CP_WHITE = +X`, `EVAL_BASELINE_CP_BLACK = −X`, computed from a **single deduplicated game-level mean** (one row per `(platform, platform_game_id)`, white-POV).

Why dedupe: the benchmark sample stores one row per (benchmark user, game). The white-user and black-user slices are made up of almost entirely *different* physical games (typically <1% overlap), so the per-color slice means absorb the small skill edge of benchmark users vs their typical opponent and split asymmetrically (e.g. +31.5 / −18.9 in 2026-05 Lichess). Deduping to physical games cancels that skill edge and yields a single number (~+25 cp for current data). The symmetric baseline is then `+X / −X`, which:

- Folds the engine-tempo asymmetry into the baseline cleanly.
- Leaves the centered per-(user, color) distributions the **same shape** in both colors, offset by at most the benchmark skill edge (~±6 cp), which is small relative to the per-user-mean SD (~75 cp) and irrelevant to bullet-chart zone widths.
- Eliminates the need for a per-color sub-block, color-axis Cohen's d, or per-color skew/kurtosis — all degenerate under symmetry.

**Methodology change history:**
- 2026-05-04 v3 (this version): symmetric baseline from deduped game-level mean. Color-split sub-block, color-axis Cohen's d, and per-color skew/kurtosis dropped — degenerate by construction. Both color slices pool into a single calibration distribution.
- 2026-05-04 v2 (rejected): per-color asymmetric baselines (+31.5 / −18.9) computed from per-user-color slices. Rejected — the asymmetry was a sampling artefact of the single-row-per-benchmark-user data shape, not a real population effect. Per-color baselines were harder to explain and didn't improve calibration.
- 2026-05-04 v1 (rejected): per-user mean pooled across colors. Rejected — conflated color-mix variance with within-color spread.
- Pre-2026-05-04 (rejected): per-user median. Rejected for definitional consistency with the live z-test (`mean = eval_sum / n`).

#### Sign convention

User-POV: `signed_cp = CASE WHEN user_color='white' THEN eval_cp ELSE -eval_cp END`. Positive values mean the user is winning at the entry ply. Centered: `delta = signed_cp − (CASE WHEN user_color='white' THEN +X ELSE -X END)`.

#### Mate handling and outlier trim — match production exactly

The production aggregator (`app/repositories/stats_repository.py:556-560`, `has_continuous_in_domain_eval` predicate) feeds the live z-test only rows where:

- `eval_cp IS NOT NULL`
- `eval_mate IS NULL`           (mate scores excluded entirely — no sentinel)
- `abs(eval_cp) < 2000`          (D-08 outlier trim, `EVAL_OUTLIER_TRIM_CP = 2000`)

2.1 and 3.1.2 must apply the **same three filters** in both passes so per-user means are computed over the same row set the live test consumes. Mate scores are reported separately as a footnote count, but never folded into the mean (no sentinel). NULL-eval rows are dropped (not routed to 0). Outlier rows (`|eval_cp| >= 2000`) are dropped (not clipped).

#### Sample floor

≥ 20 games per user with a continuous in-domain eval at the entry ply (matches `EVAL_CONFIDENCE_MIN_N = 20` in `opening_insights_constants.py` — same gate the live z-test uses). Two notes on the MG vs EG asymmetry:
- **Middlegame entry retains ≈ all qualifying games** — almost every rated game reaches `phase = 1`.
- **Endgame entry (3.1.2) retains the games that reach `phase = 2`** — closer to the endgame-reaching subset, but *without* the `≥ 6 endgame plies` requirement (the metric only needs the entry ply itself to exist). Per-cell sample sizes for the endgame metric will therefore be slightly looser than the endgame-reaching metrics.

#### Eval coverage sanity check

Reuse the Chapter-1 "Eval coverage check" CTE pattern, parameterized over phase: substitute `WHERE phase = 1` (and drop the `HAVING count(*) >= 6`) for middlegame entry, `WHERE phase = 2` for endgame entry. Lichess analyzed games typically have eval from move 1, but partial-analysis games can be sparser at early plies — flag in the report header if **middlegame-entry coverage is materially below endgame-entry coverage** (e.g. >2 pp gap). NULL-eval and mate-eval entry plies are excluded from the per-user mean (matching production), so a coverage drop biases the mean toward whichever subset of games happens to have continuous in-domain eval. Report mate-row prevalence as a footnote.

#### Query

The query runs in **two passes**:
1. **Symmetric baseline pass (deduped, game-level)** — produces `BASELINE_CP` (one number, white-POV). Inlined into pass 2. NO equal-footing filter — calibrate against the production-realistic regime, matching what the live z-test consumes.
2. **Centered per-(user, color) pooled distribution** — the calibration target.

Reference SQL (QA only): `references/queries.md` → "2.1 Middlegame-entry eval".

For 2026-05 Lichess at MG entry the deduped baseline was **+25 cp** (n=1.25M; median +24; SD 238). Black baseline = −25 cp by construction.

**TC and ELO collapse verdicts on centered data.** `GROUP BY tc` (resp. `elo_bucket`) over `mid_centered`, then apply Cohen's d (max group mean minus min group mean, divided by sqrt(avg of group variances)). Centering is constant within a color so within-color spread is unchanged; report once for the headline summary.

#### Output

1. **Symmetric baseline table** — single row from pass 1: `n_games / baseline_cp_white / median / SD` (white-POV, deduped).
2. **Centered pooled distribution table** — single row from pass 2: `n / mean / p05 / p25 / p50 / p75 / p95 / SD`.
3. **Collapse verdict block** — TC (d_max on centered) and ELO (d_max on centered). Color collapse is automatic by construction; do not report.
4. **Recommendations**:
   - **Baseline constant**: compare pass-1 `baseline_cp_white` to live `EVAL_BASELINE_CP_WHITE` (in `app/services/opening_insights_constants.py`). Recommend update when |measured − constant| > 5 cp; round to whole cp. `EVAL_BASELINE_CP_BLACK` should always equal `-EVAL_BASELINE_CP_WHITE` — flag if violated.
   - **Neutral-zone bounds**: pooled centered `[p25, p75]`, rounded to **symmetric ±X cp** (use the larger of |p25|, |p75| rounded to nearest 5 cp). Asymmetric bounds only if `|ctr_mean| > 10 cp` (means the benchmark skill edge is large enough to bias zones).
   - **Domain bounds**: pooled centered `[p05, p95]`, rounded to symmetric ±X cp. Stretch to cover the 800-cohort tail if the bullet chart serves all ELOs.
   - **Comparison vs live constants**: grep against `EVAL_NEUTRAL_MIN/MAX_PAWNS` and `EVAL_BULLET_DOMAIN_PAWNS` in `frontend/src/lib/openingStatsZones.ts`. Recommend update when |measured − constant| > 5 cp.
   - **Mate-row footnote**: count of mate rows excluded by the `eval_mate IS NULL` filter (total across the deduped sample).
