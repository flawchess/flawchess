# Lease skip repair, repair-pilot: benchmark / lane

- mode: pilot
- selector: residue
- engines: 8
- started: 2026-12-09T19:34:49+00:00, elapsed 9 s
- work list size: 84422
- cursor before: 0, after: 845

## Counters

- games_done: 845
- candidate_games: 13
- skipped_positions: 13
- skipped_ply_le_dedup: 13
- cache_filled: 0
- cache_without_best_move: 0
- residue_within_noise: 7
- unreplayable: 0
- searched_skipped: 13
- searched_node0: 1
- failed_searches: 0
- eval_rows_written: 6
- eval_rows_changed: 6
- best_moves_written: 0
- pvs_written: 1
- node0_needed: 1
- node0_from_skipped: 0
- node0_from_cache: 0
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 6
- not_classifiable: 0
- flaws_added: 2
- flaws_removed: 0
- flaws_severity_changed: 1
- drill_rows_orphaned: 0
- repaired_entries: 6
- repaired_entry_flaws: 2
- lines_nulled: 0
- games_written: 13
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 0.017
- candidate games per game of the work list: 0.015
- flaw share on repaired middlegame-entry rows: 0.3333
- searches per second: 1.61
- games per second: 97.26
- remaining games: 83577, projected days: 0.01

## DB health

- connections baseline 16, peak 17
- commit latency: 2 commits, too few to compare

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0.0099453 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| connections | 17 | 45 | PASS |

## Verdict: PASS
