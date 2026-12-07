# Lease skip repair, repair-full: prod / all

- mode: full
- engines: 28
- started: 2026-12-06T18:25:56+00:00, elapsed 3362 s
- work list size: 729243
- cursor before: 632893, after: 647293

## Counters

- games_done: 14400
- candidate_games: 9269
- skipped_positions: 19395
- skipped_ply_le_dedup: 3302
- cache_filled: 437
- cache_without_best_move: 25
- unreplayable: 0
- searched_skipped: 18958
- searched_node0: 18285
- failed_searches: 0
- eval_rows_written: 18446
- eval_rows_changed: 18445
- best_moves_written: 18446
- pvs_written: 35934
- node0_needed: 26285
- node0_from_skipped: 4353
- node0_from_cache: 24
- node0_game_end: 19
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 8564
- not_classifiable: 0
- flaws_added: 3219
- flaws_removed: 427
- flaws_severity_changed: 181
- drill_rows_orphaned: 0
- repaired_entries: 8723
- repaired_entry_flaws: 1320
- lines_nulled: 19690
- games_written: 8781
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 1

## Rates

- searches per game of the work list: 2.586
- candidate games per game of the work list: 0.644
- flaw share on repaired middlegame-entry rows: 0.1513
- searches per second: 11.08
- games per second: 4.28
- remaining games: 81950, projected days: 0.22

## DB health

- connections baseline 19, peak 21
- commit latency median baseline 0.0169s, rolling 0.0184s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0.221426 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 1 | 0 | STOP |
| entry_flaw_share_min | 0.151324 | 0.1 | PASS |
| entry_flaw_share_max | 0.151324 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 21 | 45 | PASS |
| commit_latency | 1.08898 | 3 | PASS |

## Verdict: STOP
