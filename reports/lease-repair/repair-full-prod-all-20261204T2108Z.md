# Lease skip repair, repair-full: prod / all

- mode: full
- engines: 28
- started: 2026-12-04T18:40:50+00:00, elapsed 8883 s
- work list size: 729243
- cursor before: 279693, after: 314493

## Counters

- games_done: 34800
- candidate_games: 22443
- skipped_positions: 43846
- skipped_ply_le_dedup: 7746
- cache_filled: 906
- cache_without_best_move: 63
- unreplayable: 0
- searched_skipped: 42940
- searched_node0: 39870
- failed_searches: 0
- eval_rows_written: 42920
- eval_rows_changed: 41761
- best_moves_written: 42921
- pvs_written: 81729
- node0_needed: 57706
- node0_from_skipped: 9877
- node0_from_cache: 70
- node0_game_end: 25
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 21332
- not_classifiable: 0
- flaws_added: 7282
- flaws_removed: 823
- flaws_severity_changed: 401
- drill_rows_orphaned: 0
- repaired_entries: 20929
- repaired_entry_flaws: 3063
- lines_nulled: 43648
- games_written: 21969
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 1

## Rates

- searches per game of the work list: 2.380
- candidate games per game of the work list: 0.645
- flaw share on repaired middlegame-entry rows: 0.1464
- searches per second: 9.32
- games per second: 3.92
- remaining games: 414750, projected days: 1.23

## DB health

- connections baseline 20, peak 23
- commit latency median baseline 0.0157s, rolling 0.0175s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 1.22528 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 1 | 0 | STOP |
| entry_flaw_share_min | 0.146352 | 0.1 | PASS |
| entry_flaw_share_max | 0.146352 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 23 | 45 | PASS |
| commit_latency | 1.1155 | 3 | PASS |

## Verdict: STOP
