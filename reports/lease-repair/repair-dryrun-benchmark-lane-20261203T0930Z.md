# Lease skip repair, repair-dryrun: benchmark / lane

- mode: dryrun, random sample of 500
- engines: 8
- started: 2026-12-03T09:26:35+00:00, elapsed 244 s
- work list size: 84422
- cursor before: 0, after: 0

## Counters

- games_done: 500
- candidate_games: 432
- skipped_positions: 883
- skipped_ply_le_dedup: 143
- cache_filled: 3
- cache_without_best_move: 0
- unreplayable: 0
- searched_skipped: 880
- searched_node0: 92
- failed_searches: 0
- eval_rows_written: 883
- eval_rows_changed: 857
- best_moves_written: 883
- pvs_written: 972
- node0_needed: 271
- node0_from_skipped: 179
- node0_from_cache: 0
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 0
- not_classifiable: 0
- flaws_added: 124
- flaws_removed: 15
- flaws_severity_changed: 8
- drill_rows_orphaned: 0
- repaired_entries: 423
- repaired_entry_flaws: 56
- lines_nulled: 55
- games_written: 0
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 1.944
- candidate games per game of the work list: 0.864
- flaw share on repaired middlegame-entry rows: 0.1324
- searches per second: 3.98
- games per second: 2.05
- remaining games: 84422, projected days: 0.48

## DB health

- connections and commit latency: not monitored in this run

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0.477484 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| entry_flaw_share_min | 0.132388 | 0.1 | PASS |
| entry_flaw_share_max | 0.132388 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |

## Verdict: PASS
