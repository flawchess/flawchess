# Lease skip repair, repair-dryrun: prod / all

- mode: dryrun, random sample of 1000
- engines: 8
- started: 2026-12-03T09:16:02+00:00, elapsed 627 s
- work list size: 729015
- cursor before: 0, after: 0

## Counters

- games_done: 1000
- candidate_games: 609
- skipped_positions: 1233
- skipped_ply_le_dedup: 213
- cache_filled: 22
- cache_without_best_move: 1
- unreplayable: 0
- searched_skipped: 1211
- searched_node0: 1057
- failed_searches: 0
- eval_rows_written: 1233
- eval_rows_changed: 1177
- best_moves_written: 1233
- pvs_written: 2293
- node0_needed: 1543
- node0_from_skipped: 281
- node0_from_cache: 6
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 0
- not_classifiable: 0
- flaws_added: 192
- flaws_removed: 39
- flaws_severity_changed: 12
- drill_rows_orphaned: 0
- repaired_entries: 576
- repaired_entry_flaws: 82
- lines_nulled: 1200
- games_written: 0
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 2.268
- candidate games per game of the work list: 0.609
- flaw share on repaired middlegame-entry rows: 0.1424
- searches per second: 3.62
- games per second: 1.60
- remaining games: 729015, projected days: 5.29

## DB health

- connections and commit latency: not monitored in this run

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 5.28828 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| entry_flaw_share_min | 0.142361 | 0.1 | PASS |
| entry_flaw_share_max | 0.142361 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |

## Verdict: PASS
