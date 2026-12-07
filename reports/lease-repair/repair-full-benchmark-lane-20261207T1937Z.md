# Lease skip repair, repair-full: benchmark / lane

- mode: full
- engines: 8
- started: 2026-12-07T19:35:49+00:00, elapsed 104 s
- work list size: 84422
- cursor before: 0, after: 84422

## Counters

- games_done: 84422
- candidate_games: 1
- skipped_positions: 1
- skipped_ply_le_dedup: 0
- cache_filled: 0
- cache_without_best_move: 0
- unreplayable: 0
- searched_skipped: 1
- searched_node0: 0
- failed_searches: 0
- eval_rows_written: 1
- eval_rows_changed: 1
- best_moves_written: 1
- pvs_written: 1
- node0_needed: 0
- node0_from_skipped: 0
- node0_from_cache: 0
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 1
- not_classifiable: 0
- flaws_added: 0
- flaws_removed: 0
- flaws_severity_changed: 0
- drill_rows_orphaned: 0
- repaired_entries: 1
- repaired_entry_flaws: 0
- lines_nulled: 0
- games_written: 1
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 0.000
- candidate games per game of the work list: 0.000
- flaw share on repaired middlegame-entry rows: 0.0000
- searches per second: 0.01
- games per second: 813.71
- remaining games: 0, projected days: 0.00

## DB health

- connections baseline 17, peak 19
- commit latency: 1 commits, too few to compare

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| connections | 19 | 45 | PASS |

## Verdict: PASS
