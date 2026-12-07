# Lease skip repair, repair-full: prod / all

- mode: full
- engines: 28
- started: 2026-12-04T21:49:03+00:00, elapsed 5 s
- work list size: 729243
- cursor before: 314493, after: 314493

## Counters

- games_done: 0
- candidate_games: 0
- skipped_positions: 0
- skipped_ply_le_dedup: 0
- cache_filled: 0
- cache_without_best_move: 0
- unreplayable: 0
- searched_skipped: 0
- searched_node0: 0
- failed_searches: 0
- eval_rows_written: 0
- eval_rows_changed: 0
- best_moves_written: 0
- pvs_written: 0
- node0_needed: 0
- node0_from_skipped: 0
- node0_from_cache: 0
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 0
- not_classifiable: 0
- flaws_added: 0
- flaws_removed: 0
- flaws_severity_changed: 0
- drill_rows_orphaned: 0
- repaired_entries: 0
- repaired_entry_flaws: 0
- lines_nulled: 0
- games_written: 0
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 1

## Rates

- searches per game of the work list: 0.000
- candidate games per game of the work list: 0.000
- flaw share on repaired middlegame-entry rows: n/a
- searches per second: 0.00
- games per second: 0.00
- remaining games: 414750, projected days: 0.00

## DB health

- connections: unavailable
- commit latency: 0 commits, too few to compare

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 1 | 0 | STOP |

## Verdict: STOP
