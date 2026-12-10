# Lease skip repair, repair-full: benchmark / lane

- mode: full
- engines: 8
- started: 2026-12-07T09:30:37+00:00, elapsed 35856 s
- work list size: 84422
- cursor before: 0, after: 84422

## Counters

- games_done: 84422
- candidate_games: 72840
- skipped_positions: 144091
- skipped_ply_le_dedup: 24775
- cache_filled: 293
- cache_without_best_move: 0
- unreplayable: 0
- searched_skipped: 143798
- searched_node0: 16787
- failed_searches: 1
- eval_rows_written: 144090
- eval_rows_changed: 139771
- best_moves_written: 144090
- pvs_written: 160753
- node0_needed: 47989
- node0_from_skipped: 31088
- node0_from_cache: 61
- node0_game_end: 36
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 72382
- not_classifiable: 0
- flaws_added: 23053
- flaws_removed: 2865
- flaws_severity_changed: 1357
- drill_rows_orphaned: 0
- repaired_entries: 71825
- repaired_entry_flaws: 10056
- lines_nulled: 7986
- games_written: 72840
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 1.902
- candidate games per game of the work list: 0.863
- flaw share on repaired middlegame-entry rows: 0.1400
- searches per second: 4.48
- games per second: 2.35
- remaining games: 0, projected days: 0.00

## DB health

- connections baseline 19, peak 22
- commit latency median baseline 0.0035s, rolling 0.0011s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 6.22723e-06 | 0.02 | PASS |
| projected_days | 0 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| entry_flaw_share_min | 0.140007 | 0.1 | PASS |
| entry_flaw_share_max | 0.140007 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 22 | 45 | PASS |
| commit_latency | 0.3208 | 3 | PASS |

## Verdict: PASS
