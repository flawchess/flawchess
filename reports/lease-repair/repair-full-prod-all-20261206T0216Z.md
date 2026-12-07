# Lease skip repair, repair-full: prod / all

- mode: full
- engines: 28
- started: 2026-12-05T23:31:25+00:00, elapsed 9910 s
- work list size: 729243
- cursor before: 482493, after: 519693

## Counters

- games_done: 37200
- candidate_games: 24405
- skipped_positions: 48935
- skipped_ply_le_dedup: 9038
- cache_filled: 973
- cache_without_best_move: 69
- unreplayable: 0
- searched_skipped: 47962
- searched_node0: 45499
- failed_searches: 21
- eval_rows_written: 47878
- eval_rows_changed: 46620
- best_moves_written: 47878
- pvs_written: 92543
- node0_needed: 64735
- node0_from_skipped: 10525
- node0_from_cache: 65
- node0_game_end: 24
- node0_deferred: 1
- pin_mismatch: 0
- games_reclassified: 23271
- not_classifiable: 0
- flaws_added: 7735
- flaws_removed: 1005
- flaws_severity_changed: 466
- drill_rows_orphaned: 0
- repaired_entries: 22897
- repaired_entry_flaws: 3129
- lines_nulled: 50084
- games_written: 23894
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 1

## Rates

- searches per game of the work list: 2.512
- candidate games per game of the work list: 0.656
- flaw share on repaired middlegame-entry rows: 0.1367
- searches per second: 9.43
- games per second: 3.75
- remaining games: 209550, projected days: 0.65

## DB health

- connections baseline 20, peak 24
- commit latency median baseline 0.0242s, rolling 0.0256s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0.000224693 | 0.02 | PASS |
| projected_days | 0.646118 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 1 | 0 | STOP |
| entry_flaw_share_min | 0.136655 | 0.1 | PASS |
| entry_flaw_share_max | 0.136655 | 0.2 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 24 | 45 | PASS |
| commit_latency | 1.05667 | 3 | PASS |

## Verdict: STOP
