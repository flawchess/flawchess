# FlawChess DB Report — 2026-12-24

- **DB**: prod
- **Snapshot taken**: 2026-12-24T09:09Z (queries ran over ~5 min)
- **Sections run**: users / storage / performance / sanity (Checks A–D + 11b)
- **Stats windows**: `pg_stat_statements` reset 2026-07-28T20:57Z (≈21 weeks); `pg_stat_database` / table+index counters reset 2026-06-23T20:35Z (≈26 weeks)
- **Previous prod report**: 2026-12-15 (9 days ago)
- **Server**: Postgres restarted 2026-12-24T02:15Z, the automatic reboot after OS updates

## 0. Users Overview

### User summary

| total users | registered | guests |
|---|---|---|
| 1,970 | 893 | 1,077 |

(2026-12-15: 1,771 total / 818 registered / 953 guests.)

### 10 most recent users

| user id | chess.com | lichess | guest | registered | last login | games | positions |
|---|---|---|---|---|---|---|---|
| 2031 | ✓ | | | 2026-12-24 | 2026-12-24 | 273 | 17,832 |
| 2030 | ✓ | | ✓ | 2026-12-24 | 2026-12-24 | 88 | 6,472 |
| 2029 | | | ✓ | 2026-12-24 | 2026-12-24 | 2 | 56 |
| 2028 | | | ✓ | 2026-12-24 | 2026-12-24 | 0 | 0 |
| 2027 | | | ✓ | 2026-12-24 | 2026-12-24 | 0 | 0 |
| 2026 | | | ✓ | 2026-12-24 | 2026-12-24 | 0 | 0 |
| 2025 | | | ✓ | 2026-12-24 | 2026-12-24 | 0 | 0 |
| 2024 | | | | 2026-12-23 | 2026-12-23 | 1 | 92 |
| 2023 | | | | 2026-12-23 | 2026-12-23 | 0 | 0 |
| 2022 | | | ✓ | 2026-12-23 | 2026-12-23 | 0 | 0 |

### Platform breakdown

| platform | users | games |
|---|---|---|
| chess.com | 716 | 892,280 |
| lichess | 379 | 410,070 |
| flawchess (bot games) | 178 | 2,117 |
| pgn (upload) | 23 | 107 |

Activity: more guests now have no games. Of the 61 guests created since 2026-12-21, 47 (77%) have none, against 50 of 106 (47%) from 12-10 to 12-20. Guests have landed on the Train page since 12-21 (#569) and can start there without an import, so this is expected and says nothing about engagement. Headless browsers may account for some of them; they have been refused since the evening of 12-22 (#577). Guests are 55% of all accounts.

---

## 1. Storage Report

### Overview

| metric | value | 2026-12-15 | Δ |
|---|---|---|---|
| Database size | **48 GB** | 46 GB | +4% |
| Total games | 1,304,574 | 1,220,283 | +6.9% |
| Total positions | 87,496,173 | 82,140,489 | +6.5% |
| Total flaws | 9,164,927 | ~8.7 M | +5% |
| Avg positions / game | 67.1 | 67.3 | ≈ |

### Per-table breakdown (top 10; everything else < 4 MB)

"Index + TOAST" is `total − heap`.

| table | heap | index + TOAST | total | total 2026-12-15 |
|---|---|---|---|---|
| game_positions | 9,542 MB | 12 GB | **21 GB** | 20 GB |
| game_flaws | 18 GB | 2,043 MB | **20 GB** | 20 GB |
| games | 2,705 MB | 1,986 MB | 4,691 MB | 4,560 MB |
| opening_position_eval | 735 MB | 172 MB | 907 MB | 841 MB |
| game_best_moves | 389 MB | 327 MB | 715 MB | 682 MB |
| opening_cache_audit | 349 MB | 141 MB | 490 MB | 490 MB |
| benchmark_cohort_cdf | 23 MB | 17 MB | 40 MB | 40 MB |
| drill_solves | 18 MB | 2.5 MB | 20 MB | 19 MB |
| threat_check_questions (new in the top 10) | 16 MB | 0.8 MB | 16 MB | — |
| llm_logs | 304 kB | 6.1 MB | 6.4 MB | 6.1 MB |

### Per-index breakdown (≥ 10 MB)

| index | table | size | scans |
|---|---|---|---|
| game_positions_pkey | game_positions | 4,659 MB | 734 M |
| ix_gp_user_endgame_game | game_positions | 2,139 MB | 25.8 M |
| ix_gp_user_full_hash_move_san | game_positions | 1,712 MB | 11.4 M |
| ix_game_positions_game_id | game_positions | 1,111 MB | 188 M |
| ix_gp_user_black_hash | game_positions | 1,003 MB | 1,907 |
| ix_gp_user_white_hash | game_positions | 998 MB | 1,783 |
| ix_game_flaws_facepalm_inputs | game_flaws | 778 MB | 232 M |
| game_flaws_pkey | game_flaws | 591 MB | 207 M |
| ix_gp_full_hash_opening | game_positions | 434 MB | 172 k |
| ix_game_flaws_user_severity | game_flaws | 404 MB | 1.6 M |
| game_best_moves_pkey | game_best_moves | 326 MB | 16.7 M |
| ix_game_flaws_game_id | game_flaws | 200 MB | 74.9 M |
| opening_position_eval_pkey | opening_position_eval | 172 MB | 66.1 M |
| uq_games_user_platform_game_id | games | 142 MB | 2.4 M |
| ix_games_user_played_at | games | 93 MB | 252 M |
| opening_cache_audit_pkey | opening_cache_audit | 83 MB | 14.8 M |
| games_pkey | games | 73 MB | 12.7 M |
| uq_games_id_user_id | games | 70 MB | 36.8 B |
| ix_game_flaws_blob_backfill | game_flaws | 64 MB | 698 B |
| ix_games_user_full_evals | games | 59 MB | 152 k |
| ix_opening_cache_audit_status | opening_cache_audit | 36 MB | 442 |
| ix_games_full_evals_pending | games | 29 MB | 293 |
| ix_opening_cache_audit_sample_game_id | opening_cache_audit | 22 MB | 201 k |
| ix_games_needs_engine_full_evals | games | 17 MB | 11.0 B |
| benchmark_cohort_cdf_pkey | benchmark_cohort_cdf | 13 MB | 296 k |

### Storage notes

- **The `game_flaws` jump did not continue.** It stayed at 20 GB with 5% more rows. The fast growth before 12-15 coincided with the repairs and retags.
- **Games grew fast:** 84k in 9 days (~9.4k a day), against 111k in the 25 days before (~4.5k a day).
- **`ix_gp_user_endgame_game` (2.1 GB)** still carries `INCLUDE (eval_cp, eval_mate)`. SEED-261210-w8n covers dropping it.
- Free disk space on the server is not visible through this connection and was not checked.

---

## 2. Performance Analysis

### 2.1 Buffer cache hit ratio

**99.53%**, excellent (unchanged).

### 2.2 Follow-up on the fixes of 2026-12-15

All were deployed on 2026-12-15 at 15:40Z.

| fix | before | now | verdict |
|---|---|---|---|
| Blunder Check picker uses its index | p95 4.1 s, max 7.6 s (14 days) | p95 1.5 s, max 1.5 s (7 days); slowest sample since the deploy 2.2 s | **worked** |
| `game_flaws` vacuums at 5% | 57% of pages all-visible, 14.7% dead | **89%** all-visible, 3.5% dead | **worked** |
| `resweep_holed_games` rewrite | 358 s a day | no run found in the stats | **not confirmed**, see 2.3 |

The Blunder Check **median** did not move (~1.05 s before and after). The fix removed the slow tail only. What the remaining second consists of was not measured.

### 2.3 Daily background jobs are skipped when prod restarts often

> **Update (same day):** fixed on `main`, not yet deployed. Both jobs now first run one hour after a start. The analysis describes the deployed code.

`run_periodic_holed_game_resweep` (`app/services/eval_drain.py:2018`) and `run_periodic_guest_cleanup` (`app/services/guest_cleanup_service.py:243`) both sleep 24 hours **before** their first run. Every deploy or reboot restarts that wait. With several releases a day the jobs do not run at all.

There were 22 successful deploys between 2026-12-15 and 2026-12-23. Only three gaps between them were longer than 24 hours, so each job could run at most three times in nine days:

| gap between deploys | length | earliest run |
|---|---|---|
| 12-16 04:53Z → 12-17 13:52Z | 33 h | 12-17 04:54Z |
| 12-18 20:13Z → 12-20 08:09Z | 36 h | 12-19 20:14Z |
| 12-21 15:43Z → 12-22 19:11Z | 27 h | 12-22 15:44Z |

**The data confirms it for the guest cleanup.** The job stamps every eligible guest on each run. 777 guests carry a stamp from the 15:00Z hour of 2026-12-22, which matches the third gap, and there has been no mass stamp since. Because of the 02:15Z reboot today, the next run is 2026-12-25 02:15Z at the earliest, and only without a deploy before then.

**Harm so far: almost none.**
- One guest is past the advertised 30 days and still has data: 1 game, 17 hours late.
- No real eval holes are waiting. The same search found 11 games, all with a custom start position that the job skips on purpose. That is the same count as on 12-15.

The risk is silent: a long stretch of daily releases would stop both jobs without any error.

### 2.4 Slowest queries by average time

| avg_ms | max_ms | calls | total_ms | query | status |
|---|---|---|---|---|---|
| 194,271 | 719,951 | 60 | 11,656,247 | `resweep_holed_games`, old form | dead shape, still 60 calls |
| 180,570 | 326,695 | 30 | 5,417,098 | `COPY public.game_positions … TO stdout` | nightly pg_dump. Ignore |
| 21,287 / 14,562 | 25,777 / 16,198 | 12 / 12 | 430,186 | `WITH g AS MATERIALIZED …` integrity checks | nightly health check (since 12-16, 04:00Z). Off-peak |
| 15,134 | 43,935 | 246 | 3,723,006 | `game_flaws JOIN games JOIN game_positions … pv` | repair script from November. Frozen |
| 10,932 / 6,414 / 4,856 | 38,949 | 14 / 58 / 64 | 835,814 | Threat Check anchors from sampled games | operator pool fill, see below |
| 7,283 / 5,439 | 10,733 | 367 / 734 | 6,665,148 | `WITH g AS (… id = ANY …)` | repair scripts from 12-03. Frozen |
| 5,714 | 55,849 | 562 | 3,211,403 | old ranked endgame shapes | dead, still 562 calls |
| 4,687 | 4,936 | 9 | 42,184 | sampled foreign puzzles, first form of 12-21 | no calls while sampling |
| 807 | 990 | 45 | 36,305 | sampled foreign puzzles, second form of 12-21 | no calls while sampling |
| 585 | 42,915 | 6,166 | 3,605,378 | percentile slice `WITH selected_users … recent_capped …` | no calls while sampling |

The three Threat Check shapes have no "not this trainer's games" filter. In the code (`_sampled_foreign_games`, `app/repositories/threat_check_repository.py:229`) only the operator fill leaves it out, so no user waited for them.

### 2.5 Highest total time

| total_ms | calls | avg_ms | avg_ms since 12-15 | query | verdict |
|---|---|---|---|---|---|
| 35,851,836 | 23,288,522 | 1.54 | **3.5** | tier-3 eval user picker | worker polling, live |
| 21,694,497 | 20,529,179 | 1.06 | **3.2** | best-move picker | polling, live |
| 18,642,672 | 20,834,072 | 0.89 | **2.1** | tier-4 blob picker | polling, live |
| 6,167,652 | 61,155 | 101 | 115 | `COPY game_positions FROM STDIN` | import bulk insert. Expected |
| 5,620,866 | 1,213,544 | 4.6 | 7.4 | per-user eval-candidate game picker | drain. Fine |
| 4,915,797 | 86,815 | 57 | 30 | pending-blob `count(*)` | fine |

"Live" comes from sampling `calls` between 09:09:28Z and 09:13:41Z.

**The three pickers cost two to three times their long-run average.** The plans are healthy: every probe is an index-only scan with 0 heap fetches. The cost is one or two index probes per account on every poll, so it rises with the number of accounts, including inactive guests. It is also paid in full when there is nothing to do, as now. At 2.8 polls per second and 8.9 ms for all three, this is about **2.5% of one CPU core**. No action is needed yet.

A cheaper form exists for the idle case. Measured on prod with nothing pending, one run each:

| picker | as shipped | with a global "is anything pending?" check first |
|---|---|---|
| best-move | 4.1 ms | 0.7 ms |
| tier-3 (check on the lichess branch only) | 6.0 ms | 1.9 ms |
| tier-4 blob | not measured | no gain: 3,241 pending guest games keep the check true |

This would save roughly 1% of one core, so it is not worth a change to these queries now. If it is ever done, the best-move check should be a separate statement (as `_blob_backfill_pending` is): inside the picker it changed the plan to a hash join over all pending games, which would be slow with a large backlog.

### 2.6 User-facing latency (Sentry, last 7 days, sampled requests, slowest p95)

| endpoint | p50 | p95 | max |
|---|---|---|---|
| `/api/threat-check/position-threats` | 0.7 s | 17.2 s | 17.2 s |
| `/api/insights/endgame` (includes an LLM call) | 8.7 s | 10.7 s | 10.7 s |
| `/api/admin/activity/stats` (admin only) | 1.2 s | 6.8 s | 6.8 s |
| `/api/train/sessions` | 0.5 s | 2.5 s | 3.2 s |
| `/api/endgames/ranked-stats` | 0.2 s | 2.0 s | 2.0 s |
| `/api/library/flaws` | 0.1 s | 1.6 s | 1.8 s |
| `/api/blunder-check/sessions` | 1.1 s | 1.5 s | 1.5 s |
| `/api/stats/most-played-openings` | 0.2 s | 1.3 s | 1.4 s |

- **`position-threats` is not a database problem.** It waits for a live engine search. The 17.2 s and 12.1 s samples are from 12-17 and 12-18, before live searches were moved ahead of the eval queue (deployed 12-18 20:13Z). The four samples since then took 0.6 to 3.2 s. That is a small sample.
- **`activity/stats`** took 0.3–0.4 s in the three samples since #568 (12-21), down from up to 6.8 s.

### 2.7 Sequential scans

| table | seq_scan | change since 12-15 | verdict |
|---|---|---|---|
| games | 214,035 | +593 | fine against 86 B index scans |
| game_positions | 922 | +54 | fine: pg_dump, health checks, reports |
| game_flaws | 1,163 | +39 | fine |
| opening_cache_audit | 3,573 | +9 | fine |
| users, eval_jobs, drill_*, oauth_account, bot_game_settings | 0.3–81 M | — | small tables. A seq scan is the right plan |

### 2.8 Index usage

- **Zero scans in 26 weeks:** `uq_openings_eco_name_pgn` (unique constraint, keep), `ix_oauth_account_oauth_name` (auth, keep), `ix_herring_pool_recency`, `ix_openings_eco_name`, `ix_opening_cache_repair_rows_hash`, `ix_llm_logs_findings_hash`, `ix_llm_logs_endpoint_created_at`, and a few pkeys. All are under 500 kB, so dropping them is not worth a migration.
- **Large, rarely used:** `ix_gp_user_white_hash` / `ix_gp_user_black_hash` (998 + 1,003 MB, +64 / +84 scans in 9 days). They back the per-color opening tree. **Keep.**

### 2.9 Dead tuples / autovacuum

- `game_positions`: 3.0 M dead / 87.5 M (3.4%), last vacuum 2026-12-19. 64% of pages are all-visible, down from 73%. The next vacuum starts at 5%.
- `games`: 146k / 1.32 M (11.1%), vacuumed 2026-12-22.
- `game_flaws`: 324k / 9.15 M (3.5%), vacuumed 2026-12-21.
- At or above 20% are only small tables: `push_subscriptions` 20/39, `blunder_check_sessions` 183/752, `threat_check_sessions` 72/307, `train_settings` 186/923, `drill_items` 1,737/8,679. Not worth acting on.

### Recommendations

- **Recommended:** let the two daily jobs run without 24 hours of uptime (2.3). The simplest form is a short first delay (for example one hour after the start), then every 24 hours. The cleanup re-checks each guest before deleting, and the resweep search takes about 10 s now. The one cost: a game whose positions keep failing in the engine would be retried after every deploy instead of once a day; there is none at the moment.
- **Consider:** SEED-261210-w8n (drop the INCLUDE columns on the 2.1 GB endgame index).
- **Monitor:**
  - The cost of the three pickers as accounts grow (2.5).
  - `position-threats` latency, once there are more samples since 12-18.
  - `pg_stat_statements` holds 4,814 of 5,000 entries and has evicted entries 61 times (47 on 12-15). Rarely called shapes can be missing here, which is also why the absent resweep query proves nothing on its own.
- **No action needed:** pg_dump, health checks, the operator pool fill, frozen repair shapes, small-table seq scans.

---

## 3. Sanity Checks

### Check A — Flaw counts: `games` oracle columns vs `game_flaws`

| platform | flaw rows | **counts null gap** | counts present | both match | match rate | mistake mm | blunder mm |
|---|---|---|---|---|---|---|---|
| chess.com | 820,790 | **0** | 838,465 | 838,465 | **100.00%** | 0 | 0 |
| lichess | 390,626 | **0** | 398,812 | 398,812 | **100.00%** | 0 | 0 |
| flawchess | 2,047 | **0** | 2,087 | 2,087 | 100.00% | 0 | 0 |
| pgn | 105 | **0** | 107 | 107 | 100.00% | 0 | 0 |

| platform | mistakes oracle / gf | blunders oracle / gf |
|---|---|---|
| chess.com | 2,486,774 / 2,486,774 | 3,794,156 / 3,794,156 |
| lichess | 1,141,237 / 1,141,237 | 1,728,750 / 1,728,750 |
| flawchess | 5,506 / 5,506 | 7,790 / 7,790 |
| pgn | 303 / 303 | 411 / 411 |

Every game matches exactly on every platform. The 21 lichess mismatches of 2026-12-15 are gone and no new ones appeared. **Verdict: PASS.**

### Check B — Eval coverage ≥ 90% vs oracle presence (Flaws Timeline gate)

| platform | games ≥ 90% coverage | **ge90_but_oracle_null** | oracle present |
|---|---|---|---|
| chess.com | 821,620 | **0** | 821,620 |
| lichess | 393,699 | **0** | 393,699 |
| flawchess | 2,040 | **0** | 2,040 |
| pgn | 106 | **0** | 106 |

**Verdict: PASS.**

#### Query 11b — full evals done, oracle NULL

| platform | full_evald_oracle_null | short_mates | of those standard start | nonstd_start | latest |
|---|---|---|---|---|---|
| chess.com | 68 | 54 | **0** | 68 | 2026-12-05 |

Unchanged: all 68 are custom-start games, the expected residue. **Verdict: PASS.**

### Check C — Opening cache vs lichess median

| n_checked | **n_bad** | n_gross (> 150 cp) |
|---|---|---|
| 47,041 | **1** | 53 |

| n_disagreed | n_unconfirmed | total rows |
|---|---|---|
| 2,969 | 3,779,215 (60%) | 6,346,260 |

The one `n_bad` row is not a wrong eval. The cache says −99 cp (marked confirmed, no disagreements). The three lichess games range from −203 to −339 cp, with a median of −269. The sign is the same, and the row counts only because −99 is just inside the ±100 cp limit. `n_disagreed` grew by 0.12% of the new rows, in line with 0.11% last time. **Verdict: PASS.**

### Check D — Opening bounce rate (plies 2–19, engine games, 1-in-16 sample by `game_id % 16`)

| n_checked | bounce_pct_any | n_band (250–360 cp drops) | bounce_pct_band |
|---|---|---|---|
| 1,219,652 | **0.672%** | 16,281 | **0.253%** |

A third small rise in a row (0.625% → 0.661% → 0.672% and 0.232% → 0.247% → 0.253%), still inside the recorded prod range (0.625–0.844% / 0.243–0.298%). Check C shows no poisoning. **Verdict: PASS**; look at the trend again next time.

---

## Summary

- **Recommended fix:** the hole resweep and the guest cleanup wait 24 hours after every restart, so frequent releases skip them. They could run at most three times in the last nine days, and the last confirmed cleanup was on 2026-12-22. Almost no harm so far: one guest's data is 17 hours past the advertised 30 days, and no real eval holes are waiting.
- **Data integrity is clean.** Checks A–D pass. Flaw counts match exactly for every game on every platform (1.24 M games). All games of registered users are analysed. The 62,369 pending games belong to 127 guests.
- **Two of the three fixes of 12-15 worked:** Blunder Check p95 went from 4.1 s to 1.5 s (its median is still 1 s), and `game_flaws` went from 57% to 89% all-visible pages. The third, the faster resweep, has no confirmed run yet.
- **Growth:** 48 GB (+4%), 1.30 M games (+6.9% in 9 days, twice the earlier daily rate), 87.5 M positions, 1,970 users (893 registered). Cache hit ratio is 99.53%.
- **Watch:** the three worker pickers cost two to three times their long-run average per call, because each poll checks every account. Together they use about 2.5% of one core.
