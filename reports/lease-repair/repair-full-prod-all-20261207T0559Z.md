# Lease skip repair, repair-full: prod / all

- mode: full
- engines: 28
- started: 2026-12-07T05:02:32+00:00, elapsed 3409 s
- work list size: 729243
- cursor before: 713693, after: 729243

## Counters

- games_done: 15550
- candidate_games: 9527
- skipped_positions: 18488
- skipped_ply_le_dedup: 3418
- cache_filled: 372
- cache_without_best_move: 19
- unreplayable: 0
- searched_skipped: 18116
- searched_node0: 13867
- failed_searches: 0
- eval_rows_written: 18488
- eval_rows_changed: 17653
- best_moves_written: 18488
- pvs_written: 32363
- node0_needed: 20354
- node0_from_skipped: 3869
- node0_from_cache: 22
- node0_game_end: 12
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 9261
- not_classifiable: 0
- flaws_added: 2878
- flaws_removed: 354
- flaws_severity_changed: 155
- drill_rows_orphaned: 0
- repaired_entries: 8984
- repaired_entry_flaws: 1190
- lines_nulled: 15290
- games_written: 9527
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 2.057
- candidate games per game of the work list: 0.613
- flaw share on repaired middlegame-entry rows: 0.1325
- searches per second: 9.38
- games per second: 4.56
- remaining games: 0, projected days: 0.00

## DB health

- connections baseline 17, peak 18
- commit latency median baseline 0.0168s, rolling 0.0151s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| entry_flaw_share_min | 0.132458 | 0.1 | PASS |
| entry_flaw_share_max | 0.132458 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 18 | 45 | PASS |
| commit_latency | 0.895907 | 3 | PASS |

## Verdict: PASS
