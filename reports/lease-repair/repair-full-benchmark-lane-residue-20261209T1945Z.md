# Lease skip repair, repair-full: benchmark / lane

- mode: full
- selector: residue
- engines: 8
- started: 2026-12-09T19:35:22+00:00, elapsed 586 s
- work list size: 84422
- cursor before: 845, after: 84422

## Counters

- games_done: 83577
- candidate_games: 1448
- skipped_positions: 1448
- skipped_ply_le_dedup: 1448
- cache_filled: 4
- cache_without_best_move: 0
- residue_within_noise: 1001
- unreplayable: 0
- searched_skipped: 1444
- searched_node0: 84
- failed_searches: 0
- eval_rows_written: 447
- eval_rows_changed: 447
- best_moves_written: 0
- pvs_written: 84
- node0_needed: 84
- node0_from_skipped: 0
- node0_from_cache: 0
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 447
- not_classifiable: 0
- flaws_added: 126
- flaws_removed: 3
- flaws_severity_changed: 159
- drill_rows_orphaned: 0
- repaired_entries: 447
- repaired_entry_flaws: 126
- lines_nulled: 0
- games_written: 1448
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 0.018
- candidate games per game of the work list: 0.017
- flaw share on repaired middlegame-entry rows: 0.2819
- searches per second: 2.61
- games per second: 142.62
- remaining games: 0, projected days: 0.00

## DB health

- connections baseline 16, peak 19
- commit latency median baseline 0.0017s, rolling 0.0015s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 19 | 45 | PASS |
| commit_latency | 0.912332 | 3 | PASS |

## Verdict: PASS
