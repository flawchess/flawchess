# Lease skip repair, repair-full: benchmark / lane-bullet

- mode: full
- selector: skipped
- engines: 8
- started: 2026-12-27T23:36:15+00:00, elapsed 15410 s
- work list size: 90617
- cursor before: 907, after: 90617

## Counters

- games_done: 89710
- candidate_games: 47826
- skipped_positions: 97685
- skipped_ply_le_dedup: 15854
- cache_filled: 133
- cache_without_best_move: 0
- residue_within_noise: 0
- unreplayable: 0
- searched_skipped: 97552
- searched_node0: 11996
- failed_searches: 0
- eval_rows_written: 97685
- eval_rows_changed: 95205
- best_moves_written: 97685
- pvs_written: 109753
- node0_needed: 35456
- node0_from_skipped: 23308
- node0_from_cache: 84
- node0_game_end: 65
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 47573
- not_classifiable: 0
- flaws_added: 16508
- flaws_removed: 1941
- flaws_severity_changed: 1156
- drill_rows_orphaned: 0
- repaired_entries: 47685
- repaired_entry_flaws: 6218
- lines_nulled: 6750
- games_written: 47826
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 1.221
- candidate games per game of the work list: 0.533
- flaw share on repaired middlegame-entry rows: 0.1304
- searches per second: 7.11
- games per second: 5.82
- remaining games: 0, projected days: 0.00

## DB health

- connections baseline 9, peak 10
- commit latency median baseline 0.0014s, rolling 0.0015s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| entry_flaw_share_min | 0.130397 | 0.1 | PASS |
| entry_flaw_share_max | 0.130397 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 10 | 45 | PASS |
| commit_latency | 1.05706 | 3 | PASS |

## Verdict: PASS
