# Lease skip repair, repair-pilot: prod / all

- mode: pilot
- engines: 8
- started: 2026-12-03T12:30:54+00:00, elapsed 4056 s
- work list size: 729243
- cursor before: 0, after: 7293

## Counters

- games_done: 7293
- candidate_games: 4092
- skipped_positions: 8012
- skipped_ply_le_dedup: 1638
- cache_filled: 218
- cache_without_best_move: 5
- unreplayable: 0
- searched_skipped: 7794
- searched_node0: 6582
- failed_searches: 0
- eval_rows_written: 8012
- eval_rows_changed: 7602
- best_moves_written: 8012
- pvs_written: 14602
- node0_needed: 9827
- node0_from_skipped: 1962
- node0_from_cache: 27
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 3916
- not_classifiable: 0
- flaws_added: 1394
- flaws_removed: 178
- flaws_severity_changed: 101
- drill_rows_orphaned: 1
- repaired_entries: 3839
- repaired_entry_flaws: 565
- lines_nulled: 7367
- games_written: 4092
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 1.971
- candidate games per game of the work list: 0.561
- flaw share on repaired middlegame-entry rows: 0.1472
- searches per second: 3.54
- games per second: 1.80
- remaining games: 721950, projected days: 4.65

## DB health

- connections baseline 20, peak 21
- commit latency median baseline 0.0145s, rolling 0.0141s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 4.6476 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| entry_flaw_share_min | 0.147174 | 0.1 | PASS |
| entry_flaw_share_max | 0.147174 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 21 | 45 | PASS |
| commit_latency | 0.969569 | 3 | PASS |

## Verdict: PASS
