# FlawChess DB Report — 2026-12-15

- **DB**: prod
- **Snapshot taken**: 2026-12-15T14:31Z (queries ran over ~15 min)
- **Sections run**: users / storage / performance / sanity (Checks A–D + 11b)
- **Stats windows**: `pg_stat_statements` reset 2026-07-28T20:57Z (≈20 weeks); `pg_stat_database` / table+index counters reset 2026-06-23T20:35Z (≈25 weeks)
- **Previous prod report**: 2026-11-20 (25 days ago)

## 0. Users Overview

### User summary

| total users | registered | guests |
|---|---|---|
| 1,771 | 818 | 953 |

(2026-11-20: 1,500 total / 705 registered / 795 guests.)

### 10 most recent users

| user id | chess.com | lichess | guest | registered | last login | games | positions |
|---|---|---|---|---|---|---|---|
| 1832 | ✓ | | | 2026-12-15 | 2026-12-15 | 250 | 12,448 |
| 1831 | ✓ | | ✓ | 2026-12-15 | 2026-12-15 | 242 | 11,969 |
| 1830 | ✓ | | | 2026-12-15 | 2026-12-15 | 137 | 7,655 |
| 1829 | ✓ | | ✓ | 2026-12-15 | 2026-12-15 | 29 | 1,714 |
| 1828 | ✓ | | | 2026-12-15 | 2026-12-15 | 132 | 7,301 |
| 1827 | | | ✓ | 2026-12-15 | 2026-12-15 | 0 | 0 |
| 1826 | ✓ | | | 2026-12-15 | 2026-12-15 | 127 | 8,908 |
| 1825 | | ✓ | | 2026-12-15 | 2026-12-15 | 2,028 | 119,532 |
| 1824 | ✓ | | | 2026-12-15 | 2026-12-15 | 29 | 1,387 |
| 1823 | ✓ | | | 2026-12-14 | 2026-12-14 | 1,538 | 106,338 |

### Platform breakdown

| platform | users | games |
|---|---|---|
| chess.com | 623 | 817,269 |
| lichess | 357 | 400,868 |
| flawchess (bot games) | 165 | 2,040 |
| pgn (upload) | 23 | 106 |

Activity: 9 of the last 10 signups linked an account and imported games, including 2 of the 3 guests. In the previous report it was 4 of 5 registered signups, and no guest had linked an account. Guests are 54% of all accounts.

---

## 1. Storage Report

### Overview

| metric | value | 2026-11-20 | Δ |
|---|---|---|---|
| Database size | **46 GB** | 39 GB | +18% |
| Total games | 1,220,283 | 1,108,875 | +10% |
| Total positions | 82,140,489 | 74,751,619 | +10% |
| Avg positions / game | 67.3 | 67.4 | ≈ |

### Per-table breakdown (top 10; everything else < 4 MB)

"Index + TOAST" is `total − heap`. Only `games` (1,391 MB) and `llm_logs` (5.6 MB) have meaningful TOAST.

| table | heap | index + TOAST | total | total 2026-11-20 |
|---|---|---|---|---|
| game_flaws | 18 GB | 1,956 MB | **20 GB** | 15 GB |
| game_positions | 8,981 MB | 11 GB | **20 GB** | 18 GB |
| games | 2,705 MB | 1,855 MB | 4,560 MB | 4,394 MB |
| opening_position_eval | 668 MB | 172 MB | 841 MB | 725 MB |
| game_best_moves | 371 MB | 311 MB | 682 MB | 625 MB |
| opening_cache_audit | 349 MB | 141 MB | 490 MB | 490 MB |
| benchmark_cohort_cdf | 23 MB | 17 MB | 40 MB | 37 MB |
| drill_solves | 17 MB | 2.3 MB | 19 MB | 13 MB |
| llm_logs | 288 kB | 5.8 MB | 6.1 MB | 5.7 MB |
| herring_pool | 2.4 MB | 1.0 MB | 3.4 MB | 3.4 MB |

### Per-index breakdown (≥ 10 MB)

| index | table | size |
|---|---|---|
| game_positions_pkey | game_positions | 4,371 MB |
| ix_gp_user_endgame_game | game_positions | 1,995 MB |
| ix_gp_user_full_hash_move_san | game_positions | 1,586 MB |
| ix_game_positions_game_id | game_positions | 1,042 MB |
| ix_gp_user_black_hash | game_positions | 927 MB |
| ix_gp_user_white_hash | game_positions | 920 MB |
| ix_game_flaws_facepalm_inputs (new) | game_flaws | 739 MB |
| game_flaws_pkey | game_flaws | 562 MB |
| ix_gp_full_hash_opening | game_positions | 402 MB |
| ix_game_flaws_user_severity | game_flaws | 395 MB |
| game_best_moves_pkey | game_best_moves | 311 MB |
| ix_game_flaws_game_id | game_flaws | 190 MB |
| opening_position_eval_pkey | opening_position_eval | 172 MB |
| uq_games_user_platform_game_id | games | 132 MB |
| ix_games_user_played_at | games | 87 MB |
| opening_cache_audit_pkey | opening_cache_audit | 83 MB |
| games_pkey | games | 69 MB |
| uq_games_id_user_id | games | 66 MB |
| ix_game_flaws_blob_backfill | game_flaws | 64 MB |
| ix_games_user_full_evals | games | 56 MB |
| ix_opening_cache_audit_status | opening_cache_audit | 36 MB |
| ix_games_full_evals_pending | games | 29 MB |
| ix_opening_cache_audit_sample_game_id | opening_cache_audit | 22 MB |
| ix_games_needs_engine_full_evals | games | 17 MB |
| benchmark_cohort_cdf_pkey | benchmark_cohort_cdf | 13 MB |

### Storage notes

- **`game_flaws` is now as large as `game_positions`**, with a tenth of the rows (8.7 M vs 82 M). Its heap grew 14 → 18 GB while rows grew 11%, so part of the growth is not new flaws. The table has taken 83.7 M updates since June, up from 46.6 M on 2026-11-20 (69% of all updates non-HOT), from the line repairs and retags of early December. How much of the extra space is reusable free space and how much is larger PV-line payload was not measured.
- **`ix_game_flaws_facepalm_inputs` (739 MB) is new** and explains most of the index growth on `game_flaws`. It is heavily used (230 M scans), but not by the query it was also meant for (§2.7).
- **`ix_gp_user_endgame_game` (2.0 GB)** still carries `INCLUDE (eval_cp, eval_mate)`, which Phase 281 made unnecessary for the entry readers. SEED-261210-w8n covers dropping it.
- The `games` heap has stayed at 2,705 MB since 2026-09-02, and its planner row estimate is now correct: 1,227,557 vs 1,220,283 real. The 50%-high estimate from the last report is gone.

---

## 2. Performance Analysis

### 2.1 Buffer cache hit ratio

**99.53%**, excellent (2026-11-20: 99.56%).

### 2.2 Slowest queries by average time

| avg_ms | max_ms | calls | total_ms | query | status |
|---|---|---|---|---|---|
| **357,614** | 357,614 | 1 | 357,614 | `resweep_holed_games`, current form (with the guest filter) | **live, daily** (see 2.8) |
| 194,271 | 719,951 | 60 | 11,656,247 | `resweep_holed_games`, old form | dead shape, frozen at 60 |
| 185,757 | 326,695 | 21 | 3,900,891 | `COPY public.game_positions … TO stdout` | nightly pg_dump. Ignore |
| 58,978 | 128,548 | 11 | 648,759 | Maia/facepalm backfill candidate scan | dead since the last report (still 11 calls) |
| 47,028 / 15,134 | 62,273 | 9 / 246 | 4,146,261 | `game_flaws JOIN games JOIN game_positions … pv ~ …` | repair script (from 11-23). Frozen between samples |
| 7,283 / 5,439 | 10,733 | 367 / 734 | 6,665,148 | `WITH g AS (… id = ANY …), a AS (… opening_position_eval …)` | repair scripts (from 12-03). Frozen |
| 16,000–20,000 | — | 5–20 each | — | ~12 `count(*) FROM game_flaws JOIN games` shapes | backfill progress probes / ad-hoc counts |
| 5,714 | 55,849 (family) | 562 | 3,211,403 | old ranked endgame shapes | **dead, fix confirmed** (see 2.6) |
| 1,175 | 45,748 | 1,290 | 1,516,183 | canonical slice `WITH selected_users … recent_capped …` | percentile fetch; no calls during the sample window |

### 2.3 Highest total time

| total_ms | calls | avg_ms | query | verdict |
|---|---|---|---|---|
| 32,286,283 | 22,267,506 | 1.45 | tier-3 eval user picker | worker polling, live. Fine |
| 18,760,044 | 19,608,601 | 0.96 | best-move picker | polling, live. Fine |
| 16,694,620 | 19,914,838 | 0.84 | tier-4 blob picker | polling, live. Fine |
| 11,656,247 | 60 | 194,271 | `resweep_holed_games`, old form | dead shape; successor in 2.8 |
| 6,924,183 + 3,787,168 | 158,923 + 84,408 | 44 | `game_flaws LEFT JOIN game_positions` loaders | backfill. Frozen |
| 5,690,586 | 41,042 | 139 | Phase 252 short-line loader | frozen |
| 5,506,044 | 55,411 | 99 | `COPY game_positions FROM STDIN` | import bulk insert. Expected |
| 5,005,379 | 1,130,244 | 4.4 | per-user eval-candidate game picker | drain. Fine |
| 4,602,093 | 76,444 | 60 | pending-blob `count(*)` with LATERAL prior position | live (one call between samples). Fine at 60 ms |

The three worker pickers take 68 M ms together, at 0.8–1.5 ms per call and off the request path. Their average cost rose slightly (tier-3 1.35 → 1.45 ms), as expected with more users.

"Live" and "frozen" come from sampling `calls` at 14:31:36Z and 14:33:48Z.

### 2.4 User-facing latency (Sentry, last 14 days, sampled requests, slowest p95)

| endpoint | p50 | p95 | max |
|---|---|---|---|
| `/api/insights/endgame` | 30.3 s | 48.6 s | 48.6 s |
| **`/api/blunder-check/sessions`** | **1.1 s** | **4.1 s** | 7.6 s |
| `/api/admin/activity/stats` (admin only) | 3.1 s | 3.8 s | 3.8 s |
| `/api/train/sessions` | 0.6 s | 3.4 s | 12.3 s |
| `/api/stats/most-played-openings` | 0.2 s | 2.4 s | 3.4 s |
| `/api/library/flaws` | 0.1 s | 1.6 s | 4.3 s |
| `/api/endgames/ranked-stats` | 0.2 s | 1.3 s | 1.3 s |

`/api/insights/endgame` includes an LLM call, so its duration is not a database finding; the split was not checked. Both `train/sessions` and `blunder-check/sessions` had their worst cases on the evening of 12-06 (12.3 s and 7.6 s, same trace).

### 2.5 Sequential scans

| table | seq_scan | change since 11-20 | verdict |
|---|---|---|---|
| games | 213,442 | +1,919 | fine against 82 B index scans |
| game_positions | 868 | +163 | fine: pg_dump, daily resweep, health canaries, scripts |
| game_flaws | 1,124 | +365 | fine: repair and retag scripts, canaries |
| opening_cache_audit | 3,564 | +18 | fine |
| users, eval_jobs, drill_*, oauth_account, bot_game_settings | 0.3–78 M | — | tiny tables. A seq scan is the right plan |

### 2.6 Ranked endgame stats: last report's fix is confirmed

`/api/endgames/ranked-stats` went from p50 531 ms / p95 82 s / max 111 s to **p50 206 ms / p95 1.3 s / max 1.3 s** over the last 14 days. The four old query shapes stopped at 562 calls. The replacements that serve regular traffic average 10–50 ms, with a maximum of 1.0 s.

### 2.7 Blunder-check session picker misses its covering index (live, user-facing)

> **Update (same day):** fixed on `main`, not yet deployed. The analysis describes the deployed code.

`pick_own_game_ids` → `_unserved_qualifying_blunder_exists` (`app/repositories/blunder_check_repository.py:421`) probes `game_flaws` once per game. Its docstring says the probe is served by `ix_game_flaws_facepalm_inputs`. It is not: that index is partial (`WHERE severity = 2`), and the query never states `severity = 2`. The planner therefore uses `game_flaws_pkey` and reads the wide heap rows (~2 KB each). The code on `production` has the same gap, and the Sentry span text of slow requests matches.

Measured on prod with the app's own SQL for 12 Blunder Check users with 2.7k to 14.9k analysed games, alternating which form ran first. These are the cold first runs:

| form | users (games) | time | blocks read |
|---|---|---|---|
| as shipped | 2 (9.9k) | 7.7 s | 50,673 |
| as shipped | 949 (7.4k) | 4.6 s | 36,105 |
| as shipped | 3 (6.2k) | 3.8 s | 33,138 |
| as shipped | 601 (5.7k) | 3.7 s | 28,056 |
| as shipped | 1242 (3.1k) | 1.9 s | 14,362 |
| as shipped | 1091 (2.7k) | 0.7 s | 18,641 |
| with `severity = 2` | 1308 (14.9k) | 4.5 s | 27,631 |
| with `severity = 2` | 397 (8.3k) | 2.2 s | 16,128 |
| with `severity = 2` | 423 (6.0k) | 1.8 s | 13,465 |
| with `severity = 2` | 1069 (4.2k) | 1.0 s | 7,208 |
| with `severity = 2` | 1637 (2.9k) | 0.8 s | 4,450 |
| with `severity = 2` | 1379 (2.7k) | 0.7 s | 5,218 |

- **About 2x faster, and more once the table is vacuumed.** For all six users where the new form ran cold, the old form was still about twice as slow when it ran second on a partly warm cache (e.g. user 1308: 4.5 s, then 8.7 s).
- **What remains is mostly heap fetches** (3,517 to 23,808 per query), because only 57% of `game_flaws` pages are marked all-visible. See 2.9.
- **Exception:** for the largest account (user 95, 40k games, no Blunder Check sessions) the new form was not faster: 8.4 s cold with 53,533 heap fetches, against 6.3 s for the old form on a partly warm cache with three parallel processes. There the gain depends entirely on the vacuum setting.
- The predicate does not change what a user can be served. `load_blunder_flaws` already drops everything except `severity = 2`. Today, 523 scored mistake rows can make the picker choose a game that then yields no blunder.
- The foreign-game picker passes no `flaw_owner_id`, so the predicate alone would not let it use this index, whose first column is `user_id`.

The slowest recorded call of this family (19.5 s, 2026-12-15 07:54Z) is **not explained** by this: it read only 1,232 blocks. A neighbouring query took 3.5 s for 206 blocks at the same moment, so the server was probably stalled. No Sentry sample covers those minutes.

### 2.8 `resweep_holed_games`: a 35x cheaper form exists

> **Update (same day):** fixed on `main`, not yet deployed.

`app/services/eval_drain.py:1804`, once a day in-process. The current form took **358 s** today (02:41Z) and read 6.8 M blocks (~52 GB). The old form averaged 194 s and 3.3 M blocks. This is one observation, so the increase may partly be chance.

The cost comes from computing `max(ply)` per game over all 82 M rows and then probing `game_positions` again per game. `games.ply_count` already holds that value: it equals `max(ply)` for **all 1,217,646 games that have positions**, with no NULLs. Measured on prod with `gp.ply < g.ply_count - 1` instead of the subquery and without the `LIMIT`:

| form | time | blocks read |
|---|---|---|
| as shipped (today's run) | 357.6 s | 6,829,074 |
| `games.ply_count` | **10.2 s** | 1,495,426 |

This settles the open question from the last report, which suspected the cheaper form but had not measured it. With the app's `LIMIT 5000` on the search itself, the planner prefers a nested loop over the hash join measured here. The fix therefore puts the search in a `MATERIALIZED` CTE with the limit outside; that exact SQL took 9.9 s on prod. The new form finds the same 11 games as today's run. All 11 are custom-start games that `_drop_unanalyzable_games` filters out, so there is **no real hole on prod**.

### 2.9 Dead tuples / autovacuum

- **`game_flaws`: 1,282,568 dead / 8.7 M (14.7%)**, last autovacuum 2026-12-06. It still runs on the default scale factor of 0.2, so the next autovacuum only starts at ~1.74 M dead rows. `game_positions` was already tuned to 0.05. The stale visibility map costs heap fetches on index-only scans (2.7).
- `game_positions` 1.0 M / 82 M (1.3%), vacuumed 2026-12-14, 73% all-visible. `games` 203k / 1.23 M (16.5%), vacuumed 2026-12-12.
- Above 20% are only small tables: `push_subscriptions` 20/39 and `users` 372/1,771. Not worth acting on.

### 2.10 Index usage

- **Zero scans in 25 weeks:** `uq_openings_eco_name_pgn` (unique constraint, keep), `ix_oauth_account_oauth_name` (auth, keep), `ix_herring_pool_recency`, `ix_openings_eco_name`, `ix_opening_cache_repair_rows_hash`, `ix_llm_logs_findings_hash`, `ix_llm_logs_endpoint_created_at`, and a few pkeys. All are under 500 kB, so dropping them is not worth a migration.
- **Large, rarely used:** `ix_gp_user_white_hash` / `ix_gp_user_black_hash` (920 + 927 MB, 1,719 / 1,823 scans). They back the per-color opening tree. **Keep.**
- `ix_games_full_evals_pending` is in use after all (47 → 281 scans). Keep.

### Recommendations

- **Done on `main`, deploy pending**
  - `GameFlaw.severity == blunder` in `_unserved_qualifying_blunder_exists` (2.7).
  - `autovacuum_vacuum_scale_factor` and `autovacuum_vacuum_insert_scale_factor` = 0.05 on `game_flaws`, by migration `b7d3f1a9c5e2` (2.9). The table is already past the new threshold, so a vacuum should start soon after the deploy.
  - `games.ply_count` instead of the `max(ply)` subquery in `resweep_holed_games` (2.8).
- **Check after the deploy:** `game_flaws` all-visible share (57% now), the blunder-check p95 (4.1 s now) and the duration of the daily resweep.
- **Consider:** SEED-261210-w8n (drop the INCLUDE columns on the 2 GB endgame index) and SEED-261210-k2j (JIT thresholds). JIT is still on with default thresholds.
- **Monitor:** `pg_stat_statements` holds 4,903 of 5,000 entries and has evicted entries 47 times. Queries with `(game_id, ply) NOT IN ((…), …)` create a new shape for every list length. Rarely called shapes can therefore be missing from this report.
- **No action needed:** worker pickers, pg_dump, frozen repair and backfill shapes, tiny-table seq scans.

---

## 3. Sanity Checks

### Check A — Flaw counts: `games` oracle columns vs `game_flaws`

| platform | flaw rows | **counts null gap** | counts present | both match | match rate | mistake mm | blunder mm |
|---|---|---|---|---|---|---|---|
| chess.com | 768,807 | **0** | 785,362 | 785,362 | **100.00%** | 0 | 0 |
| lichess | 384,667 | **0** | 392,754 | 392,733 | **99.99%** | 13 | 20 |
| flawchess | 1,972 | **0** | 2,010 | 2,010 | 100.00% | 0 | 0 |
| pgn | 104 | **0** | 106 | 106 | 100.00% | 0 | 0 |

| platform | mistakes oracle / gf | blunders oracle / gf |
|---|---|---|
| chess.com | 2,326,386 / 2,326,386 | 3,545,513 / 3,545,513 |
| lichess | 1,123,554 / 1,123,470 | 1,700,711 / 1,700,568 |
| flawchess | 5,307 / 5,307 | 7,493 / 7,493 |
| pgn | 302 / 302 | 406 / 406 |

The previous report had 728 chess.com and 523 lichess mismatches. Now chess.com is exact and lichess has 21. The December repairs (incident #26 among them) are the likely reason.

**All 21 lichess games have count columns but no `game_flaws` rows at all:**

| group | games | cause |
|---|---|---|
| long games (224–287 plies) | 11 | known incident #31: lichess stops its analysis at ply 200 |
| short checkmates (7–9 plies) | 6 | **residue of incident #15**, see below |
| other short games (9–13 plies) | 4 | the last 2–4 rows have no eval, so coverage is below 90%. Same defect as #31: lichess gave the last moves no eval |

The six short checkmates (1871151, 2218885, 2218888, 2395971, 2448148, 2590447) were analysed between 2026-07-24 and 2026-09-25, before the coverage fix of 2026-09-27. They pass today's coverage rule. The `--oracle-gap` repair skipped them because it looks for NULL count columns, and lichess had filled those at import. Query 11b has the same blind spot. `backfill_flaws.py --stale-flaws` looks for missing rows.

> **Update (same day):** repaired on prod with `--stale-flaws`: 6 games, 7 flaw rows added, 0 errors. The other 15 (11 long games, 4 short ones) were repaired after a fix in the eval pass (incident #31). **0 lichess mismatches remain.** The 7 new flaws have no engine lines and no Maia score yet (incident #15 in `.planning/DATA-GAPS.md`).

**Verdict: PASS** (null gap 0, aggregates within 0.01%). The 21 mismatches were repaired the same day.

### Check B — Eval coverage ≥ 90% vs oracle presence (Flaws Timeline gate)

| platform | games ≥ 90% coverage | **ge90_but_oracle_null** | oracle present |
|---|---|---|---|
| chess.com | 769,731 | **0** | 769,731 |
| lichess | 387,726 | **0** | 387,726 |
| flawchess | 1,967 | **0** | 1,967 |
| pgn | 105 | **0** | 105 |

**Verdict: PASS.**

#### Query 11b — full evals done, oracle NULL

| platform | full_evald_oracle_null | short_mates | of those standard start | nonstd_start | latest |
|---|---|---|---|---|---|
| chess.com | 68 | 54 | **0** | 68 | 2026-12-05 |

All 68 are custom-start games, the expected residue (56 on 2026-11-20). **Verdict: PASS.**

### Check C — Opening cache vs lichess median

| n_checked | **n_bad** | n_gross (> 150 cp) |
|---|---|---|
| 46,227 | **0** | 51 |

| n_disagreed | n_unconfirmed | total rows |
|---|---|---|
| 2,450 | 3,406,542 (58%) | 5,918,020 |

`n_gross` is stable as a rate (0.110% vs 0.104%). `n_disagreed` grew by 805 while the cache grew by 729k rows, or 0.11% of new rows against the ~0.05% noted last time. With `n_bad` at 0 this is not a sign of poisoning, but compare it again next time. **Verdict: PASS.**

### Check D — Opening bounce rate (plies 2–19, engine games, 1-in-16 sample by `game_id % 16`)

| n_checked | bounce_pct_any | n_band (250–360 cp drops) | bounce_pct_band |
|---|---|---|---|
| 1,157,159 | **0.661%** | 15,169 | **0.247%** |

Slightly up from 0.625% / 0.232% on 2026-11-20, but inside the recorded prod range (0.625–0.844% / 0.243–0.298%). **Verdict: PASS**, corroborated by Check C.

---

## Summary

- **Data integrity is the cleanest so far.** Checks A–D pass. chess.com flaw counts match exactly across 785k games, the NULL gaps are 0, `n_bad` is 0, and every registered user's games are analysed (0 pending; 37,429 pending games all belong to guests).
- **Last report's fix worked:** `/api/endgames/ranked-stats` p95 went from 82 s to 1.3 s.
- **Fixed on `main`, deploy pending (user-facing):** the blunder-check session picker missed its covering index because the query lacked `severity = 2`. With it, the query is about twice as fast uncached for Blunder Check users with 2.7k to 15k games. The endpoint's p95 is 4.1 s. A lower autovacuum threshold on `game_flaws` ships with it and should remove most of the remaining heap reads.
- **Fixed on `main`, deploy pending:** `resweep_holed_games` takes 358 s a day and reads ~52 GB. With `games.ply_count` instead of `max(ply)` the same search took 9.9 s on prod; the two values agree for every game.
- **Small data gap, repaired the same day:** 21 lichess games had mistake and blunder counts but no flaw rows. 6 were short checkmates missed by the September repair (their engine lines and Maia scores are still missing). In the other 15, lichess had stopped its analysis before the end of the game; the eval pass now fills those rows (on `main`, deploy pending).
- **Growth:** 46 GB (+18% in 25 days), 1.22 M games, 82 M positions, 1,771 users (818 registered). `game_flaws` (20 GB) has caught up with `game_positions`. Cache hit ratio is 99.53%.
- **Unexplained:** one 19.5 s blunder-check query at 07:54Z today that read almost nothing, probably a brief server stall.
