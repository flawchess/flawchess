# Lease skip repair, repair-pilot: benchmark / lane-bullet

- mode: pilot
- selector: skipped
- engines: 8
- started: 2026-12-27T23:29:53+00:00, elapsed 304 s
- work list size: 90617
- cursor before: 0, after: 907

## Counters

- games_done: 907
- candidate_games: 589
- skipped_positions: 1211
- skipped_ply_le_dedup: 200
- cache_filled: 1
- cache_without_best_move: 0
- residue_within_noise: 0
- unreplayable: 0
- searched_skipped: 1210
- searched_node0: 148
- failed_searches: 0
- eval_rows_written: 1211
- eval_rows_changed: 1180
- best_moves_written: 1211
- pvs_written: 1359
- node0_needed: 429
- node0_from_skipped: 279
- node0_from_cache: 0
- node0_game_end: 2
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 588
- not_classifiable: 0
- flaws_added: 193
- flaws_removed: 21
- flaws_severity_changed: 13
- drill_rows_orphaned: 0
- repaired_entries: 587
- repaired_entry_flaws: 67
- lines_nulled: 86
- games_written: 589
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 1.497
- candidate games per game of the work list: 0.649
- flaw share on repaired middlegame-entry rows: 0.1141
- searches per second: 4.46
- games per second: 2.98
- remaining games: 89710, projected days: 0.35

## DB health

- connections baseline 9, peak 10
- commit latency median baseline 0.0020s, rolling 0.0010s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0.348359 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| entry_flaw_share_min | 0.11414 | 0.1 | PASS |
| entry_flaw_share_max | 0.11414 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 10 | 45 | PASS |
| commit_latency | 0.500218 | 3 | PASS |

## Verdict: PASS
