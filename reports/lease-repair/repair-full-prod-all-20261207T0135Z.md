# Lease skip repair, repair-full: prod / all

- mode: full
- engines: 28
- started: 2026-12-06T20:50:41+00:00, elapsed 17085 s
- work list size: 729243
- cursor before: 647293, after: 713693

## Counters

- games_done: 66400
- candidate_games: 41300
- skipped_positions: 83155
- skipped_ply_le_dedup: 15354
- cache_filled: 2031
- cache_without_best_move: 89
- unreplayable: 0
- searched_skipped: 81124
- searched_node0: 76415
- failed_searches: 68
- eval_rows_written: 82605
- eval_rows_changed: 78972
- best_moves_written: 82613
- pvs_written: 158700
- node0_needed: 110122
- node0_from_skipped: 18277
- node0_from_cache: 157
- node0_game_end: 32
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 39832
- not_classifiable: 0
- flaws_added: 13619
- flaws_removed: 1764
- flaws_severity_changed: 807
- drill_rows_orphaned: 0
- repaired_entries: 38748
- repaired_entry_flaws: 5499
- lines_nulled: 85684
- games_written: 41050
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 2.373
- candidate games per game of the work list: 0.622
- flaw share on repaired middlegame-entry rows: 0.1419
- searches per second: 9.22
- games per second: 3.89
- remaining games: 15550, projected days: 0.05

## DB health

- connections baseline 19, peak 24
- commit latency median baseline 0.0164s, rolling 0.0570s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0.000431639 | 0.02 | PASS |
| projected_days | 0.0463098 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| entry_flaw_share_min | 0.141917 | 0.1 | PASS |
| entry_flaw_share_max | 0.141917 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 24 | 45 | PASS |
| commit_latency | 3.47404 | 3 | STOP |

## Verdict: STOP
