# Lease skip repair, repair-pilot: prod / all

- mode: pilot
- selector: residue
- engines: 6
- started: 2026-12-08T07:11:45+00:00, elapsed 72 s
- work list size: 729009
- cursor before: 0, after: 7291

## Counters

- games_done: 7291
- candidate_games: 94
- skipped_positions: 94
- skipped_ply_le_dedup: 94
- cache_filled: 6
- cache_without_best_move: 0
- residue_within_noise: 92
- unreplayable: 0
- searched_skipped: 88
- searched_node0: 1
- failed_searches: 0
- eval_rows_written: 2
- eval_rows_changed: 2
- best_moves_written: 0
- pvs_written: 1
- node0_needed: 1
- node0_from_skipped: 0
- node0_from_cache: 0
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 2
- not_classifiable: 0
- flaws_added: 1
- flaws_removed: 0
- flaws_severity_changed: 0
- drill_rows_orphaned: 0
- repaired_entries: 2
- repaired_entry_flaws: 1
- lines_nulled: 0
- games_written: 94
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 0.012
- candidate games per game of the work list: 0.013
- flaw share on repaired middlegame-entry rows: 0.5000
- searches per second: 1.23
- games per second: 100.59
- remaining games: 721718, projected days: 0.08

## DB health

- connections baseline 20, peak 21
- commit latency median baseline 0.0140s, rolling 0.0143s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0.0830435 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| connections | 21 | 45 | PASS |
| commit_latency | 1.02389 | 3 | PASS |

## Verdict: PASS
