# Benchmarks, chapter 1: Stratified Sample, filters and shared SQL

> Reference for the `benchmarks` skill. The workflow, verdict thresholds, display formatting, live-constant table and report layout are in `../SKILL.md`; the SQL the generator runs is in `queries.md`.

## 1. Stratified Sample

### Methodology — how the benchmark sample was built

The benchmark DB is a two-stage stratified sample of Lichess players, designed so every (ELO bucket × TC bucket) cell is independently representative. Source-of-truth scripts: `scripts/select_benchmark_users.py` (selection) and `scripts/import_benchmark_users.py` (ingest). Both scripts persist their state to the benchmark DB, so the pipeline is resumable and the final dataset is fully reconstructible from the two tables `benchmark_selected_users` (candidate pool) and `benchmark_ingest_checkpoints` (per-(user, TC) ingest outcome).

#### Stage 1 — selection from a Lichess monthly PGN dump

`select_benchmark_users.py` produces a stratified **candidate pool**, not the final dataset. The pool is intentionally larger than the per-cell target (default `--per-cell 500`) so Stage 2 can keep pulling replacements when individual candidates fail or yield too few games.

1. **Input** — one Lichess monthly dump (`lichess_db_standard_rated_YYYY-MM.pgn.zst`). For the current DB this is `2026-03` (one `dump_month` value across all rows).
2. **Header-only PGN scan** — the dump is decompressed and streamed line-by-line without python-chess game-tree parsing. For each game, the script extracts only the seven PGN headers it needs (`White`, `Black`, `WhiteElo`, `BlackElo`, `TimeControl`, `Variant`) plus a substring check for `[%eval` on the moves line to mark the game as "analyzed by Lichess's server-side Stockfish". Game-tree parsing would 10×+ the runtime and is not needed at this stage.
3. **Variant filter** — Standard only. Chess960, crazyhouse, atomic, etc. are dropped.
4. **TC bucketing** — `estimated_seconds = base + 40 × increment` (canonical FlawChess rule). `< 180s = bullet`, `< 600s = blitz`, `≤ 1800s = rapid`, else `classical`. Correspondence games (`TimeControl = "-"`) are dropped entirely — Lichess's `perfType=classical` excludes correspondence at ingest time anyway, and per-position-quality / time-pressure metrics are meaningless when players have days to think.
5. **Per-(player, TC) aggregation** — both colors of every accepted game contribute one entry on each side. For each (username, TC) pair the script keeps a list of game-time Elos and a count of eval-bearing games.
6. **Eligibility floor** — a (user, TC) pair qualifies only if `eval_count_by_tc[tc] ≥ --eval-threshold` (default K=10 for bullet/blitz/rapid). Classical has a separate override `--eval-threshold-classical` (typically K=3 or lower) — classical games are rare in a single monthly dump, but classical players analyze a high fraction of their games and the 36-month ingest window in Stage 2 will pull plenty of analyzed games regardless of the selection-time threshold. Without the classical override, classical-2400 would cap out at 30–60 users vs ~1000 for the bullet/blitz/rapid 2400 cells.
7. **Per-TC ELO bucketing** — the user's ELO bucket *within a TC* is derived from the **per-TC median Elo** of their snapshot-month games in that TC, not a global median across all their TCs. This prevents misbucketing of multi-TC specialists (e.g. a 1900-blitz / 2200-classical player ends up at `1600-blitz` AND `2000-classical`, not a single conflated row). Players with per-TC median Elo `< 800` in a TC are excluded from that TC. Rating buckets are 400-wide: `800 (800–1199)`, `1200 (1200–1599)`, `1600 (1600–1999)`, `2000 (2000–2399)`, `2400 (2400+)`.
8. **Per-cell capping** — up to `--per-cell N` usernames per (rating_bucket, tc_bucket) cell (default 500). When more usernames qualify than the cap allows, the script shuffles with a fixed `random.Random(42)` seed for reproducibility before truncating.
9. **Persistence** — one row per (lichess_username, tc_bucket) into `benchmark_selected_users`, with the compound unique key matching the keying convention. The same lichess username can occupy multiple cells (one per TC where they qualified). Each row also stores `median_elo` (precise rating at snapshot), `eval_game_count` (sample-quality indicator, capped at the `SmallInteger` max), `selected_at`, and `dump_month`. Re-runs are idempotent at the (username, tc_bucket) level.

The output of Stage 1 is the *candidate pool*. It is never queried as a benchmark in its own right — many of these candidates will fail ingest in Stage 2 (404s, low yield, etc.) and only `status='completed'` rows from Stage 2 belong in any benchmark query (see the canonical CTE filter under "Standard CTE — `selected_users`" below).

#### Stage 2 — ingest via the Lichess API into the benchmark DB

`import_benchmark_users.py` walks the Stage-1 candidate pool, pulls games via the existing FlawChess import pipeline (with benchmark-specific overrides), and records every attempted (user, TC) pair's outcome in `benchmark_ingest_checkpoints`. The script is resume-friendly and slot-filling — it keeps pulling replacements until each cell hits its target or the pool is exhausted.

1. **Safety guard** — refuses to run unless `DATABASE_URL` contains `'flawchess_benchmark'` AND port `5433`, preventing accidental writes to dev/prod.
2. **Slot-filling rule** — only checkpoints with `status='completed'` AND `games_imported >= --min-games` (default 100) count toward the `--per-cell` target. The orchestrator computes per-cell deficit on every resume, then walks the pool's unattempted candidates in id order, pulling one replacement per failed/low-yield attempt until the cell is filled or the pool runs out.
3. **Stub User row** — for each candidate, the script creates a `User` row in the benchmark DB with a sentinel email (`lichess-{name}@benchmark.flawchess.local`), an invalid `hashed_password`, and `is_active=False` so the row cannot serve auth even if the benchmark DB were exposed to a login surface. This stub gives the games table a real `user_id` to FK against.
4. **Lichess fetch overrides** — the script calls the existing `import_service.run_import` with three benchmark-specific overrides:
   - `since_ms_override` = 36 months before `--snapshot-month-end` (D-13). This bypasses `get_latest_for_user_platform` so the same lichess username can be imported once per TC without the second run inheriting the first run's `last_synced_at` cursor.
   - `perf_type = tc_bucket` — Lichess returns only games in that TC bucket. The perfType filter also silently excludes correspondence, Chess960, and from-position games, which matches the benchmark's intent.
   - `max_games = 1000` per (user, TC) — server-side cap, so the long tail of users with massive game histories is never downloaded. This replaces a prior post-hoc 20k skip path; per-user-rate analytics in downstream subchapters are no longer contaminated by a handful of high-volume users.
5. **Per-(user, TC) outcomes** — every attempt produces one terminal checkpoint:
   - `completed` — `games_imported ≥ --min-games`. Fills a slot. Won't be re-attempted on resume.
   - `skipped` — successfully imported but yield below the floor (`games_imported < --min-games`). The script purges the imported games for that TC (cascade through `game_positions`); if the user has no games left across any TC, the stub `User` row is also deleted, with the checkpoint's `benchmark_user_id` FK auto-NULL'd via `ondelete=SET NULL`. Won't be re-attempted on resume, but doesn't fill a slot — the orchestrator pulls a replacement from the pool.
   - `failed` — 404 from Lichess (deleted account) or any other error. Doesn't fill a slot, won't be re-attempted.
6. **Multi-TC safety** — a user who qualified in two TCs and filled one cell but went `skipped` on the other has only the skipped TC's games purged; the user row and the completed TC's games survive.
7. **Cheat contamination** — D-01 decision: no extra filtering at this phase. Lichess's own anti-cheat bans are relied upon. Phase 70's per-class gate (rook/minor/pawn endgames) is the safety net for residual upward bias in 2000+ buckets.
8. **Resume model** — interrupting and re-running picks up exactly where the last run left off. The checkpoint table is the source of truth; `benchmark_selected_users` is read-only after Stage 1. A pool-exhausted cell (every candidate has a terminal checkpoint) can only be widened by re-running Stage 1 with looser eligibility — re-running Stage 2 alone cannot grow the cell.

The output of Stage 2 is the final benchmark dataset: `users` + `games` + `game_positions` rows for every `completed` (user, TC) pair, jointly indexable by joining `benchmark_selected_users → benchmark_ingest_checkpoints (status='completed') → users → games`. The mandatory "Standard CTE — `selected_users`" in the next subsection enforces this join in every metric query.

#### Sample-shape implications for downstream queries

A few properties of this two-stage design that every metric query must respect (and that the canonical CTE / sparse-cell rule / equal-footing filter formalize):

- **Per-user TC anchoring.** Every game in the benchmark DB has a `time_control_bucket` that may or may not match the user's selected TC. Queries MUST filter `g.time_control_bucket = bsu.tc_bucket` so a user selected for `(2000, blitz)` only contributes blitz games even if they also have rapid games in the same row. Without this filter, multi-TC qualifiers would double-count across cells.
- **Selection vs game-time rating — RATING-LAG SELECTION BIAS (resolved by game-time bucketing — see the dedicated subsection below).** `benchmark_selected_users.rating_bucket` is the per-TC median at the 2026-03 snapshot, not the rating at each game's time. It is **no longer the analysis ELO bucket** — every per-metric query now buckets by the cohort user's rating *at game time* (`games.white_rating`/`games.black_rating`). `rating_bucket` / `median_elo` are retained only as longitudinal/trajectory columns. The corrected per-color middlegame-entry eval distribution (game-time-bucketed) is in `reports/noel/opening-end-eval-by-elo-blitz-rapid-classical-gametime-2026-05-20.md` — White flat at ≈+31 cp across all five ELO buckets, Black flat at ≈−21 cp; the rating-lag-attributable component of the per-color asymmetry collapses, leaving only the documented winrate-neutral opening-style residual. Full confound mechanism, the distorted-vs-robust analysis list, the mitigation, the residual out-of-scope confounds, and the acceptance test are in the **"Rating-lag selection bias (game-time bucketing)"** subsection immediately below.
- **Pool exhaustion vs target shortfall.** `(2400, classical)` is structurally pool-exhausted at the 2026-03 dump (12 completed / 23 candidate / 0 unattempted) — there are simply not enough 2400-classical Lichess players to populate the cell. Sparse-cell exclusion (see below) formalizes the rule that this cell is kept in cell-level grids with a footnote but dropped from marginals and Cohen's d.
- **Matchmaking confound.** Higher-rated cohorts on Lichess play opponents that average 50–130 Elo weaker (worse for 2400-classical). The "Equal-footing opponent filter (all subchapters)" subsection makes the `abs(opp_rating − user_rating) ≤ 100` filter universal across every per-metric query so the resulting benchmark zones represent skill at equal footing, not skill at typical Lichess matchmaking.

### Rating-lag selection bias (game-time bucketing)

**The confound.** `benchmark_selected_users.rating_bucket` is each user's per-TC *median rating at the single 2026-03 dump month*. Every user contributes up to 1000 games per TC over a 36-month window, and Stage-1 selection additionally requires ≥10 *engine-analyzed* games in the snapshot month — which over-samples active, improving players. Bucketing all 36 months of a climbing player's games under their *final* snapshot rating files their early, underrated games into a too-high bucket. The equal-footing opponent filter equalizes *rating*, not *strength*: a climbing player's "equal-rated" opponents at the time were genuinely weaker, so the cohort out-scores a fair-coin 0.500 and the apparent ELO skill ramp is inflated. This distorts absolute zone levels and, critically, the **ELO-axis Cohen's-d collapse verdicts** — the skill's core architectural output.

**Mitigation (applied — pure SQL, existing sample, no re-ingest / no re-selection).** Every per-metric query buckets ELO by the cohort user's **rating at game time**, not the frozen snapshot rating:

```sql
-- canonical game-time ELO bucket (see "user_elo_at_game / elo_bucket" in Shared SQL building blocks)
user_elo_at_game = CASE WHEN g.user_color::text='white' THEN g.white_rating ELSE g.black_rating END
elo_bucket       = CASE WHEN user_elo_at_game < 800  THEN NULL   -- sub-800 rows dropped
                        WHEN user_elo_at_game < 1200 THEN 800
                        WHEN user_elo_at_game < 1600 THEN 1200
                        WHEN user_elo_at_game < 2000 THEN 1600
                        WHEN user_elo_at_game < 2400 THEN 2000
                        ELSE 2400 END
```

The 36-month history stays fully intact — only the bucket *label* changes from snapshot-frozen to per-game. `bsu.median_elo` / `bsu.rating_bucket` are retained as longitudinal/trajectory columns (the bias is an aggregation/labeling artifact, not a collection one). A user now spans 2–3 ELO buckets across their career; cells are `(user × game-time elo_bucket × tc_bucket)` — see "Cell anchoring (canonical)" and "Collapse verdict methodology" for the reworked per-user value model and the ≥10-users/cell floor on the new membership.

**Distorted by the old snapshot bucketing — must be regenerated under game-time bucketing:** 3.1.1 Non-EG Score, 3.1.3 Achievable Score, 3.1.4 EG Score, 3.1.5 Achievable Score Gap (absolute level), 3.2.1 Conversion/Parity/Recovery + composite Endgame Skill, 3.3.x clock/time-pressure absolute curves, 3.4.x per-endgame-class score/conv/recov, and **every ELO-axis collapse verdict** across all subchapters.

**Robust / immune (cite as the template):** 2.1's symmetric baseline (already deduplicated to physical games — the correct, already-documented mitigation); all within-user *difference* metrics where the level shift cancels in the subtraction — 3.1.6 Endgame Score Gap (`eg − non_eg`), 3.4.2/3.4.3 per-type score-gap differences. TC-axis collapse verdicts are largely unaffected (the bias is an ELO-axis phenomenon).

**Behavior change to flag:** any single whole-career per-user scalar (e.g. composite Endgame Skill per user) is no longer one number under game-time bucketing — it becomes per-bucket or a trajectory. The live-UI comparator must absorb this; report it in the regenerated report header.

**Acceptance test (must pass post-fix).** Both run against the benchmark DB using the canonical checkpoint-joined `selected_users` CTE (see "Standard CTE"):
1. **Score flat ≈0.500, no monotone ramp.** Cohort score vs equal-rated opponents (`abs(opp−user)≤100`, both NOT NULL, sparse `(2400,classical)` excluded), bucketed by game-time rating: every bucket within `0.50 ± 0.015` with no monotone rise. Contrast: the old snapshot bucketing produced the smooth ramp `800→0.496, 1200→0.505, 1600→0.506, 2000→0.523, 2400→0.538`.
2. **Per-color middlegame-entry eval mirror-symmetric.** Reproduce the 2.1 methodology (MIN(ply) where `phase=1`, drop `eval_mate` / `abs(eval_cp)≥2000`, user-POV signed) but bucket by game-time rating: the rating-lag-attributable component of the per-color asymmetry collapses (contrast: old snapshot bucketing gave the asymmetric 1200 White ≈ +33 / Black ≈ −16).

**Residual, out of scope (do NOT chase by relaxing filters / re-collecting):**
- **2000/2400 score residual.** After game-time bucketing the 800–1600 region flattens to ≈0.504–0.508 (ramp removed) but 2000/2400 retain ≈0.52–0.53. This upward drift is partly **cheat contamination** — `scripts/select_benchmark_users.py` D-01 applies no cheat-filtering. It is **not** a bucketing defect and is **not** SQL-fixable here; it is a distinct concern handled by the Phase-70 per-class gate / TOS-ban exclusion. Keep it separate when validating.
- **Per-color opening-style residual.** Game-time bucketing removes the rating-lag-attributable half of the per-color asymmetry; a small **winrate-neutral opening-style residual** (~+4–7 cp midpoint, mid-ELO) remains. It is a selection-membership artifact of the ≥10-analyzed-games eligibility, not SQL-fixable — document, do not re-collect.

These two residuals are why acceptance tests 1 and 2 are read as "the rating-lag-attributable bias is removed", not "every bucket hits the literal ±0.015 / mirror-exact threshold". A clean numerical threshold cannot be met without cheat-filtering and re-selection, both explicitly out of scope for this fix.

### Target

- **Benchmark DB only** (`mcp__flawchess-benchmark-db__query`). Population baselines are computed against the stratified Lichess sample, never against FlawChess prod/dev data.
- Benchmark DB runs in Docker on `localhost:5433`. If `docker compose -p flawchess-benchmark ps` shows nothing, run `bin/benchmark_db.sh start` first.
- Each MCP call runs one statement (no `;`-separated multi-statement).

### Cell anchoring (canonical)

The **TC** axis anchors on `benchmark_selected_users.tc_bucket` (selection-time, stable per row). The **ELO** axis anchors on the cohort user's **rating at game time** (`games.white_rating`/`games.black_rating`), NOT on `benchmark_selected_users.rating_bucket` — see "Rating-lag selection bias (game-time bucketing)" above for why the snapshot bucket is a material confound. `rating_bucket` / `median_elo` are kept only as longitudinal/trajectory columns.

#### Schema

```
benchmark_selected_users
  id                  integer (PK)
  lichess_username    varchar  -- joins to users.lichess_username
  rating_bucket       smallint -- selection-snapshot bucket — LONGITUDINAL ONLY, not the analysis ELO bucket
  tc_bucket           varchar  -- 'bullet' / 'blitz' / 'rapid' / 'classical' (the TC axis anchor)
  median_elo          smallint -- precise rating at 2026-03 selection time (longitudinal/trajectory only)
  eval_game_count     smallint -- snapshot eval-bearing game count (sample quality)
  selected_at         timestamptz
  dump_month          varchar  -- provenance (currently '2026-03' for all rows)
```

#### Cell rules

- **20 cells**: 5 ELO buckets × 4 TC buckets. ELO anchors are `800 (800–1199), 1200 (1200–1599), 1600 (1600–1999), 2000 (2000–2399), 2400 (2400+)`, applied to the cohort user's **rating at game time** (`<800` rows dropped). A single user spans **2–3 ELO buckets across their career** — they are a distinct cell member in each `(game-time elo_bucket, tc_bucket)` they have ≥ the per-user game floor in. "ELO bucket effect" now means a genuine rating-at-game-time effect, not a snapshot-cohort effect.
- **Per-user TC anchoring**: one user can occupy multiple TC cells, one per TC where they qualified at selection time (compound `(lichess_username, tc_bucket)` key). Each row contributes only its TC's games via `g.time_control_bucket::text = su.tc_bucket`. A user in `(bullet)` and `(classical)` is scored on each TC's games independently, then further split by their game-time ELO bucket within each TC.
- **Per-user history caveat**: each user contributes up to 1000 games per TC (`max=1000` cap on the lichess API at ingest time), bounded by a 36-month window before the selection snapshot. Their rating varies across that window, so their games distribute across 2–3 game-time ELO buckets. `bsu.median_elo` / `bsu.rating_bucket` remain available as longitudinal/trajectory columns (e.g. selection-vs-game-time drift analysis) but MUST NOT be used as the analysis ELO bucket. Surface the game-time-bucketing methodology change in the report header.
- **Selection vs ingest**: per-cell selection target is `--per-cell` (typically 100–500). Multi-TC qualifiers add a small amount of incidental cross-cell membership (~0–10 users per ELO bucket overlap two cells). All cells should clear the ≥10 users/cell floor after ingest; verify with the sample-size query below.
- **Checkpoint-status filter (mandatory)**: the canonical CTE MUST join `benchmark_ingest_checkpoints` and filter `bic.status = 'completed'`. `benchmark_selected_users` is the *candidate pool*, not the ingested set — it includes rows that were never attempted (`null` checkpoint), 404'd / errored on import (`failed`), or fell below the `--min-games` ingest floor (`skipped`, with their games purged but stub `users` row preserved if a sibling TC filled). Without this filter, multi-TC qualifiers leak into queries with zero games for the unselected TC, dragging medians to zero. See "Sparse-cell exclusion" below.
- **Selection provenance**: 2026-03 Lichess monthly dump (single `dump_month` for the current DB). When new dumps land, group by `dump_month` so cross-snapshot drift is observable.

#### Standard CTE — `selected_users`

Every query starts with:

```sql
WITH selected_users AS (
  SELECT u.id AS user_id, bsu.tc_bucket,
         bsu.rating_bucket AS selection_rating_bucket,  -- LONGITUDINAL ONLY (not the analysis bucket)
         bsu.median_elo, bsu.eval_game_count
  FROM benchmark_selected_users bsu
  JOIN benchmark_ingest_checkpoints bic
    ON bic.lichess_username = bsu.lichess_username
   AND bic.tc_bucket = bsu.tc_bucket
   AND bic.status = 'completed'
  JOIN users u ON u.lichess_username = bsu.lichess_username
)
```

Then JOIN `selected_users su` on `g.user_id = su.user_id` and filter `g.time_control_bucket::text = su.tc_bucket`. **The ELO axis is NOT `su.selection_rating_bucket`** — every per-metric query derives `elo_bucket` per-game from the cohort user's rating at game time via the canonical `user_elo_at_game` / `elo_bucket` building block (see "Shared SQL building blocks"), and drops sub-800 rows. Cells are `(game-time elo_bucket, su.tc_bucket)`. **Cast note**: `games.time_control_bucket` is a custom enum (`timecontrolbucket`) and `benchmark_selected_users.tc_bucket` is `varchar` — without the `::text` cast Postgres errors with `operator does not exist: timecontrolbucket = character varying`.

**Why the checkpoint join is non-optional**: `benchmark_selected_users` is the candidate *pool*. The ingest orchestrator (`scripts/import_benchmark_users.py`) walks the pool, marking each `(lichess_username, tc_bucket)` row as `completed`, `skipped` (low yield, games purged), `failed` (404/error), or leaving it `null` (never attempted because earlier candidates filled the slot). Only `completed` rows have games in this TC. Skipping the filter pulls in 'skipped' multi-TC qualifiers (whose games for this TC were deleted) and never-attempted pool members, both of which appear as 0-game users in cell aggregates.

#### Sample size check

Verify cell coverage (count of `status='completed'` users) before running a full report:

```sql
SELECT bsu.rating_bucket, bsu.tc_bucket, COUNT(DISTINCT u.id) AS users_completed
FROM benchmark_selected_users bsu
JOIN benchmark_ingest_checkpoints bic
  ON bic.lichess_username = bsu.lichess_username
 AND bic.tc_bucket = bsu.tc_bucket
 AND bic.status = 'completed'
JOIN users u ON u.lichess_username = bsu.lichess_username
GROUP BY 1, 2
ORDER BY 2, 1;
```

Optionally also report the full status breakdown to spot pool exhaustion:

```sql
SELECT bsu.rating_bucket, bsu.tc_bucket,
       COALESCE(bic.status, 'unattempted') AS status,
       COUNT(*) AS n
FROM benchmark_selected_users bsu
LEFT JOIN benchmark_ingest_checkpoints bic
  ON bic.lichess_username = bsu.lichess_username
 AND bic.tc_bucket = bsu.tc_bucket
GROUP BY 1, 2, 3
ORDER BY 2, 1, 3;
```

A cell is **pool-exhausted** when `unattempted = 0` and `completed < target`. Topping up via re-running the orchestrator does nothing — the only fix is widening selection criteria in `select_benchmark_users.py` and re-running selection.

The two queries above use `bsu.rating_bucket` deliberately: they measure **selection-pool coverage** (a selection-time property), not analysis-cell membership. Analysis cells are now game-time-bucketed, so before a report also verify the **game-time cell sizes** actually clearing the per-user floors:

```sql
WITH selected_users AS ( /* Standard CTE */ ),
gt AS (
  SELECT g.user_id,
         (CASE WHEN g.user_color::text='white' THEN g.white_rating ELSE g.black_rating END) AS ueag,
         su.tc_bucket AS tc
  FROM games g JOIN selected_users su ON su.user_id = g.user_id
  WHERE g.rated AND NOT g.is_computer_game
    AND g.time_control_bucket::text = su.tc_bucket
    AND g.white_rating IS NOT NULL AND g.black_rating IS NOT NULL
    AND abs((CASE WHEN g.user_color::text='white' THEN g.white_rating ELSE g.black_rating END)
          - (CASE WHEN g.user_color::text='white' THEN g.black_rating ELSE g.white_rating END)) <= 100
)
SELECT (CASE WHEN ueag<1200 THEN 800 WHEN ueag<1600 THEN 1200 WHEN ueag<2000 THEN 1600
             WHEN ueag<2400 THEN 2000 ELSE 2400 END) AS elo_bucket,
       tc, count(DISTINCT user_id) AS users, count(*) AS games
FROM gt WHERE ueag >= 800 GROUP BY 1, 2 ORDER BY 2, 1;
```

A game-time cell with `< 10` users (after the subchapter's per-user game floor) is footnoted and excluded from that metric's marginals exactly like the sparse `(2400, classical)` cell.

#### Eval coverage check

Subchapters 3.1.2 / 3.1.3 / 3.2.1 / 3.4.1 depend on Stockfish eval being present at the first endgame ply. Coverage should be ~100% on the benchmark DB. If it dips below 99% the report header should flag it (NULL eval routes to parity, biasing the parity bucket).

```sql
WITH first_endgame AS (
  SELECT user_id, game_id, min(ply) AS entry_ply
  FROM game_positions
  WHERE endgame_class IS NOT NULL
  GROUP BY user_id, game_id HAVING count(*) >= 6
)
SELECT
  count(*) AS endgame_games,
  count(*) FILTER (WHERE ep.eval_cp IS NOT NULL OR ep.eval_mate IS NOT NULL) AS with_eval,
  round(100.0 * count(*) FILTER (WHERE ep.eval_cp IS NOT NULL OR ep.eval_mate IS NOT NULL) / count(*), 2) AS pct_with_eval
FROM first_endgame fe
LEFT JOIN LATERAL (  -- entry eval: see "Entry eval" in Shared SQL building blocks
  SELECT ep_row.eval_cp, ep_row.eval_mate FROM game_positions ep_row
  WHERE ep_row.user_id = fe.user_id AND ep_row.game_id = fe.game_id AND ep_row.ply = fe.entry_ply - 1
  LIMIT 1
) ep ON true;
```

#### Full-game analysis share

Distinct from the eval-coverage check above. That one asks "is there a Stockfish eval at the
**first endgame ply**" (it gates the conv/parity/recovery bucketing and sits at ~100% because
our own backfill fills it). This one asks how many games carry **whole-game move-quality
analysis** — the Lichess server-side Stockfish pass that produces per-ply evals plus the
per-color inaccuracy/mistake/blunder counts. It is the ceiling on every all-ply analysis built
on this DB (the ad-hoc story reports under `stories/`; §5 tactic zones read the full-analysis lane instead; §5 flaw zones read every fully analysed game), and it is
strongly non-uniform across cells, so it belongs in the methodology preamble rather than
buried in a caveat.

**Definition.** A game is analyzed iff `games.white_blunders IS NOT NULL` — the same predicate
as the app's `Game.is_analyzed` hybrid property (`app/models/game.py`), exposed as
`sql.FULL_ANALYSIS_PREDICATE`. On the benchmark DB this is exactly "Lichess attached a server
analysis": all 641,855 such rows also have `lichess_evals_at` set and none is engine-written,
so there is no provenance split to report (re-check with a `white_blunders IS NOT NULL AND
lichess_evals_at IS NULL` count if a future ingest ever runs our own full-ply drain here).

**Why not the ≥90%-of-plies-have-an-eval ratio** used by `reports/benchmark/benchmark-eval-coverage-*.md`
and `stories/two-pawns-up/two-pawns-up-report-latest.md`: it needs a `game_positions` aggregation over
~190M rows, and it agrees with the cheap predicate to within 0.05pp of cohort. Measured on this
cohort (2026-08-18): 563,226 games by `is_analyzed` vs 561,950 by ≥90% coverage — 1,276 games
(0.23%) are flagged analyzed with sparser per-ply coverage, and **zero** games clear 90%
coverage without being flagged. Prefer the predicate; reach for the ratio only when you are
already scanning `game_positions`.

**Basis (deliberate).** The primary grid uses `COHORT_GAME_FILTER` (rated, human opponent,
TC-anchored) **without** the equal-footing filter: analysis availability is a property of the
ingested data, not of an analysis design, and the story reports use the same cohort half. The
equal-footing subset is reported alongside as a sensitivity check — if the Δ ever grows past a
couple of points, the filter is interacting with who requests analysis and the §2/§3 denominators
need a caveat.

**Bucketing.** Canonical game-time ELO buckets (`800 = 800–1199 … 2400 = 2400+`, sub-800 dropped).
Note these are **not** the `600–999 → 800` anchors used by the ad-hoc coverage reports — that
grid is offset by 400 and its cells are not comparable to this one row-for-row.

**No collapse verdict.** This is a data-availability diagnostic, like the eval-coverage check.
It is not a per-user metric, has no zone, and MUST NOT appear in the Top-axis collapse summary
or the Recommended thresholds summary.

**Sparse cell.** `(2400, classical)` is kept in the cell grids with a `*` footnote and excluded
from every marginal and the pooled total, per the universal rule above.

**Emitted tables** (generator: `scripts/benchmarks/chapter1.py` `_analysis_share`, one `games`-table
scan; no hand SQL):

1. **Share grid** — 5×4 cells + an `all TC` ELO-marginal column and an `all ELO` TC-marginal row.
2. **Analyzed / total games** — the same grid with raw counts, so the denominators are auditable.
3. **Cohort vs equal-footing subset** — per-marginal share on both bases with the Δ.

Reference SQL (QA only): `references/queries.md` → "1. Full-game analysis share".

Marginals are summed in Python from these cell counts (they are counts, so the marginal is an
exact sum) with the sparse cell dropped — see `_share_totals` / `_marginal_keys_*`.

**Narration.** Report the three tables, then short paragraphs covering: the TC gradient, the
ELO gradient, the interaction (the two axes are not separable — the pooled ELO gradient is
largely a TC-mix effect), and which cells clear a usable share. No recommendations block
(nothing to calibrate).

Also run the **outcome-selection check** and report it, because a share below 100% means someone
chose these games and readers will ask whether the chosen ones differ in outcome. Two rules:

1. **Do not claim who requested the analysis.** Lichess attaches analysis to the game, not to a
   player; the export exposes only whether `%eval` annotations exist (`lichess_client.py`,
   `"evals": True`) and no requester is recorded anywhere in the API or our schema. Only the
   association between "analyzed" and the cohort user's result is measurable. Say "tilted toward
   the user's losses", never "the loser requested it".
2. **Use the paired within-(user, TC) estimator, never the pooled one.** Users differ enormously
   in how much they analyze, so a pooled analyzed-vs-unanalyzed comparison partly compares
   different users. On the 2026-08-18 snapshot the two estimators disagree in magnitude
   everywhere and in **sign** for blitz (pooled +2.3pp vs paired −3.4pp) — a Simpson's paradox.
   Compute per (user, TC) mean score (win + ½ draw, cohort-user POV) on analyzed vs unanalyzed
   games, floor at ≥20 games of each, then average the per-user differences. Report the pooled
   column only as a foil.

Snapshot result (paired Δ, score): bullet −3.5pp, blitz −3.4pp, rapid −5.3pp, classical
**−13.5pp**; 62–78% of individual users score worse in their own analyzed games. So the analyzed
subset is loss-tilted in **every** TC — a low share does not mean a cell is unselected, and a
high share does not mean it is clean (classical is both the best-covered and the most tilted).
Narrate that no outcome rate computed on the analyzed subset is a population rate. Note the
estimator's own scope limit (it excludes users at either coverage extreme) and that §5's tactic
basis is the Phase 212 full-analysis lane (both arms re-evaluated by our engine on an equal-footing
draw), not the lichess-analyzed subset, so this finding does not transfer to §5 tactics. §5's flaw
basis is every fully analysed game (it includes the analyzed subset); its paired you-minus-opponent delta is
not obviously biased by the loss tilt, but say it has not been checked separately.
If a future snapshot changes the sign or collapses the classical gap, that belongs in the report
header, not just here.

#### Sparse-cell exclusion

**Known sparse cell**: `(rating_bucket=2400, tc_bucket='classical')` is structurally undersampled and pool-exhausted as of the 2026-03 dump (12 completed users out of a 23-user pool, ~55 games/user vs ~900 in 2400-bullet). This is a property of the Lichess 2400-classical population (low player count × low games-per-player), not a fixable ingestion gap.

**Rule**: this cell **MUST be excluded from cross-axis aggregations** (TC marginals, ELO marginals, pooled overall, and Cohen's d on either axis) but **kept in cell-level 5×4 tables** for transparency. Add a footnote to the cell value and to every report header.

**Implementation pattern**: when computing marginals or pooled values, gate the aggregation:

```sql
-- Marginal / pooled aggregation: exclude the sparse cell
... WHERE NOT (elo_bucket = 2400 AND tc = 'classical') ...

-- Cell-level 5×4 grid: keep the cell, render with a footnote (e.g. "n=12*")
```

The Cohen's d marginal pools must apply the same exclusion — both the per-level `(n, mean, var)` aggregates and any pairwise comparisons it feeds. A 2400-row of an ELO-axis Cohen's d that includes (2400, classical) at n=12 would be statistically dominated by the other three TCs anyway, but mixing the sparse cell in distorts the variance estimate at the marginal level.

**Future extensions of this skill (new subchapters, new metrics) MUST honor this exclusion**: any new query that computes a TC marginal, ELO marginal, pooled overall, or Cohen's d input must apply the `NOT (elo_bucket = 2400 AND tc = 'classical')` filter at the marginal aggregation stage. Cell-level outputs should still include the cell with a footnote. If a future Lichess dump produces a denser 2400-classical cell (e.g. ≥40 completed users with ≥200 games/user), revisit this rule and document the change in the report header.

### Equal-footing opponent filter (all subchapters)

**Apply `abs(opp_rating - user_rating) <= 100` to every per-game CTE across all per-metric subchapters in Chapters 2 and 3.** No exceptions — the filter is part of the canonical "Base filter" alongside `g.rated AND NOT g.is_computer_game`.

#### Why

Without the filter, the 2400 cohort plays opponents averaging 50–130 Elo weaker (and 2400-classical is even more skewed). That matchmaking confound inflates the apparent ELO skill ramp on every per-game metric and makes cohort differences look larger than they actually are. The 2026-05-03 report measured per-cell `avg_opp_minus_user` ranging from +47 (800-classical) down to -372 (2400-classical) — see that report's opponent-gap analysis section.

The filter was originally scoped to Conv/Par/Recov and Endgame-type metrics only, on the argument that within-user-diff (score gap), clock behavior, and time-pressure-vs-performance were less skill-stratified. Decision revisited 2026-05-03: methodological consistency wins. The per-time-bucket score curve is genuinely confounded by matchmaking; the score-gap timeline Y-axis uses absolute eg/non_eg percentiles that are also inflated; the net-timeout-rate is partly "I beat weaker players on time." Single rule, single rationale, simpler header.

#### Framing — design decision

Benchmark zones are calibrated as the **"skill at equal footing"** baseline. The user's measured value in the live UI still uses unfiltered games (their real performance, including any matchmaking advantage), but the zones it's compared against are confound-free. Higher-rated players will naturally see their measurement sit above the equal-footing baseline — *that* is the intended signal. Users who want to view skill-only stats apply the in-app opponent-strength filter, which collapses their measurement to the equal-footing comparator. Full rationale in `.planning/notes/benchmark-equal-footing-framing.md`.

#### Sample-loss escape hatch

The filter retains ~85–90% of mid-ELO games but drops 2400-rapid to ~51% and 2400-classical to ~15% (already excluded as sparse cell). If a non-sparse cell drops below per-user sample floors after filtering:

1. **First-line fix**: re-run selection with a higher per-cell user target via `select_benchmark_users.py --per-cell N`, then re-ingest. The benchmark DB is meant to be re-populated, not preserved.
2. **Second-line fix**: widen the per-user game window in `import_benchmark_users.py` (currently capped at 1000 games / 36-month window per TC).
3. **Last resort**: footnote the cell with reduced n and exclude from marginals. Do NOT relax the equal-footing tolerance below ±100 Elo just to keep games — the whole point is the equal-footing baseline.

Track post-filter sample sizes per subchapter in the equal-footing retention subsection. Flag any cell that drops below floor.

#### SQL fragment

In every per-game CTE (across all subchapters), the filter goes alongside the existing `g.rated AND NOT g.is_computer_game` clause:

```sql
WHERE g.rated AND NOT g.is_computer_game
  AND g.time_control_bucket::text = su.tc_bucket
  AND g.white_rating IS NOT NULL AND g.black_rating IS NOT NULL
  AND abs(
        (CASE WHEN g.user_color='white' THEN g.white_rating ELSE g.black_rating END)
      - (CASE WHEN g.user_color='white' THEN g.black_rating ELSE g.white_rating END)
      ) <= 100
```

Both rating columns must be NOT NULL — the abs() expression silently returns NULL if either side is missing, and a NULL-comparing predicate evaluates to NULL (drops the row), but explicitly stating the NOT NULL keeps the intent legible and prevents accidental interaction with future SQL refactors.

#### Reporting

Add an "Equal-footing retention" subsection under each subchapter's cell coverage (every subchapter, not just Conv/Par/Recov and Endgame-type), showing the per-cell game retention vs the unfiltered baseline. The 2026-05-03 retention pattern was: mid-ELO cells retain ~85–90%, 2400-rapid drops to ~51%, 2400-classical to ~15% (already excluded as sparse cell). Flag any cell that drops below the per-user sample floor and apply the escape-hatch fix above.

When comparing against pre-2026-05-03 snapshots, note in the report header that the score-gap / clock / time-pressure metrics changed from unfiltered to equal-footing — the absolute numbers are not directly comparable across the boundary.

### Shared SQL building blocks

#### `endgame_game_ids`
Games meeting the 6-ply endgame rule (`ENDGAME_PLY_THRESHOLD = 6`):
```sql
SELECT game_id FROM game_positions
WHERE endgame_class IS NOT NULL
GROUP BY game_id HAVING count(*) >= 6
```

#### Entry eval (the eval of an entry position)
Row P of `game_positions` stores the eval of the position AFTER move P, i.e. of position P+1
(post-move). So the eval of an entry position Q (middlegame entry, first endgame ply, first ply
of a class span) is on **row Q-1**, never on row Q (Phase 281; before it the entry readers read
row Q, one move late, DATA-GAPS #29). Read it with a LATERAL primary-key probe, as
`app/models/game_position.py::eval_of_position_lateral_sql` renders it; the `LIMIT 1` keeps
Postgres from flattening it into a hash join over every position:
```sql
LEFT JOIN LATERAL (
  SELECT ev_row.eval_cp, ev_row.eval_mate FROM game_positions ev_row
  WHERE ev_row.user_id = e.user_id AND ev_row.game_id = e.game_id AND ev_row.ply = e.entry_ply - 1
  LIMIT 1
) ev ON true
```
A ply-0 entry (custom start position) has no such row and reads NULL.

#### `first_endgame`
First endgame ply per qualifying game:
```sql
SELECT game_id, min(ply) AS entry_ply
FROM game_positions
WHERE endgame_class IS NOT NULL
GROUP BY game_id HAVING count(*) >= 6
```

#### `user_score_expr`
User's score in a game:
```sql
CASE
  WHEN (g.result = '1-0' AND g.user_color = 'white')
    OR (g.result = '0-1' AND g.user_color = 'black') THEN 1.0
  WHEN g.result = '1/2-1/2' THEN 0.5
  ELSE 0.0
END
```

#### `user_elo_at_game` / `elo_bucket` (game-time ELO — canonical, replaces `su.rating_bucket`)

The cohort user's own rating **in that game**, bucketed with the same 400-wide anchors. This is the single source of truth for the ELO axis in **every** per-metric query (Chapters 2 and 3). Add `user_elo_at_game` to each per-game CTE and derive `elo_bucket` from it; sub-800 rows are dropped (NULL bucket). Never alias `su.selection_rating_bucket` / `su.rating_bucket` as `elo_bucket`.

```sql
-- in every per-game CTE (the games-filter CTE that joins selected_users su):
(CASE WHEN g.user_color::text = 'white' THEN g.white_rating ELSE g.black_rating END) AS user_elo_at_game

-- elo_bucket from user_elo_at_game (alias it `ueag` if projected, else inline the CASE-WHEN):
CASE WHEN user_elo_at_game < 800  THEN NULL
     WHEN user_elo_at_game < 1200 THEN 800
     WHEN user_elo_at_game < 1600 THEN 1200
     WHEN user_elo_at_game < 2000 THEN 1600
     WHEN user_elo_at_game < 2400 THEN 2000
     ELSE 2400 END AS elo_bucket
```

- **Drop sub-800 / NULL**: add `WHERE user_elo_at_game >= 800` (equivalently `elo_bucket IS NOT NULL`) at the projection that introduces the bucket. Both `g.white_rating` and `g.black_rating` are already required NOT NULL by the equal-footing filter, so `user_elo_at_game` is never NULL once that filter is applied; the `>= 800` guard drops only legitimately sub-800 games.
- **Cells = `(elo_bucket, su.tc_bucket)`**, membership per-game. A user contributes to every bucket they have ≥ the subchapter's per-user game floor in (2–3 buckets typical). Per-user metric values are computed **per `(user_id, elo_bucket, tc)`**, not once per user — `GROUP BY user_id, elo_bucket, tc` everywhere a per-user value is formed.
- **Longitudinal columns stay available**: keep `su.median_elo` (and, if a trajectory analysis needs it, `su.selection_rating_bucket`) as extra non-grouping columns; they are never the analysis bucket.
- **Sparse-cell + equal-footing rules unchanged**: the `NOT (elo_bucket = 2400 AND tc = 'classical')` marginal exclusion and the `abs(opp−user) ≤ 100` equal-footing filter apply exactly as before, now keyed on the game-time `elo_bucket`.

#### Base filter
Every query: `g.rated AND NOT g.is_computer_game` PLUS the **equal-footing opponent filter** (`abs(opp_rating - user_rating) <= 100`, both ratings NOT NULL). The equal-footing filter is universal across every per-metric subchapter in Chapters 2 and 3 — see "Equal-footing opponent filter (all subchapters)" for SQL fragment and rationale. Do not apply `recency` filters — population stats are unconstrained by per-user UI filters.

#### Sample floors

| Subchapter | Per-user / per-cell minimum |
|---|---|
| 2.1 MG-entry eval / 3.1.2 EG-entry eval | ≥20 games per user with continuous in-domain eval at the entry ply (matches `EVAL_CONFIDENCE_MIN_N = 20`) |
| 3.1.2 EG-entry eval (cell-level) | cell shown if ≥10 users (same as Cohen's d floor) |
| 3.1.3 Achievable Score (per-user) | ≥20 endgame games per user per cell |
| 3.1.4 Endgame score (per-user, EG-only) | ≥20 endgame games per user per cell |
| 3.1.5 Achievable Score Gap | ≥20 endgame-entry games per user per cell with a paired (actual, expected) score (mate included, cp clipped at 2000) |
| 3.1.6 Endgame Score Gap and Timeline | ≥30 endgame AND ≥30 non-endgame games per user (in their selected TC) |
| 3.2.1 Conv/Par/Recov pooled | cell shown if pooled n ≥ 100 |
| 3.2.1 Endgame Skill per-user | ≥20 endgame games per user, ≥2 of 3 material buckets non-empty; cell shown if ≥10 users |
| 3.3.1 clock stats | ≥20 endgame games per user in their cell |
| 3.3.2 pressure-vs-performance | per-(TC × time-bucket) cell shown if n ≥ 100 |
| 3.4.1 endgame-type | per-(cell × class): n ≥ 100 for score, ≥30 for conversion / recovery |
| Cohen's d | ≥10 users per marginal level |
