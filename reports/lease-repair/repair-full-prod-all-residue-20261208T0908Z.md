# Lease skip repair, repair-full: prod / all

- mode: full
- selector: residue
- engines: 6
- started: 2026-12-08T07:13:31+00:00, elapsed 6927 s
- work list size: 729009
- cursor before: 7291, after: 729009

## Counters

- games_done: 721718
- candidate_games: 10964
- skipped_positions: 10964
- skipped_ply_le_dedup: 10964
- cache_filled: 1889
- cache_without_best_move: 0
- residue_within_noise: 8596
- unreplayable: 0
- searched_skipped: 9075
- searched_node0: 401
- failed_searches: 0
- eval_rows_written: 2368
- eval_rows_changed: 2368
- best_moves_written: 0
- pvs_written: 433
- node0_needed: 438
- node0_from_skipped: 0
- node0_from_cache: 32
- node0_game_end: 5
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 2368
- not_classifiable: 0
- flaws_added: 610
- flaws_removed: 37
- flaws_severity_changed: 821
- drill_rows_orphaned: 0
- repaired_entries: 2368
- repaired_entry_flaws: 610
- lines_nulled: 0
- games_written: 10964
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 0.013
- candidate games per game of the work list: 0.015
- flaw share on repaired middlegame-entry rows: 0.2576
- searches per second: 1.37
- games per second: 104.20
- remaining games: 0, projected days: 0.00

## DB health

- connections baseline 20, peak 26
- commit latency median baseline 0.0147s, rolling 0.0138s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |
| connections | 26 | 45 | PASS |
| commit_latency | 0.937561 | 3 | PASS |

## Verdict: PASS
