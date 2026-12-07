# Lease skip repair, repair-full: prod / all

- mode: full
- engines: 28
- started: 2026-12-04T22:45:09+00:00, elapsed 117 s
- work list size: 729243
- cursor before: 314493, after: 314493

## Counters

- games_done: 0
- candidate_games: 474
- skipped_positions: 925
- skipped_ply_le_dedup: 161
- cache_filled: 19
- cache_without_best_move: 5
- unreplayable: 0
- searched_skipped: 906
- searched_node0: 1074
- failed_searches: 0
- eval_rows_written: 0
- eval_rows_changed: 888
- best_moves_written: 0
- pvs_written: 0
- node0_needed: 1541
- node0_from_skipped: 220
- node0_from_cache: 0
- node0_game_end: 1
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 0
- not_classifiable: 0
- flaws_added: 161
- flaws_removed: 27
- flaws_severity_changed: 12
- drill_rows_orphaned: 0
- repaired_entries: 442
- repaired_entry_flaws: 61
- lines_nulled: 0
- games_written: 0
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 1

## Rates

- searches per game of the work list: 1980.000
- candidate games per game of the work list: 474.000
- flaw share on repaired middlegame-entry rows: 0.1380
- searches per second: 16.96
- games per second: 0.00
- remaining games: 414750, projected days: 0.00

## DB health

- connections baseline 22, peak 23
- commit latency: 0 commits, too few to compare

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 1 | 0 | STOP |
| entry_flaw_share_min | 0.138009 | 0.1 | PASS |
| entry_flaw_share_max | 0.138009 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 23 | 45 | PASS |

## Verdict: STOP
