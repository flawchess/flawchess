# Lease skip repair, repair-dryrun: benchmark / lane

- mode: dryrun, random sample of 20000
- selector: residue
- engines: 8
- started: 2026-12-09T19:31:04+00:00, elapsed 206 s
- work list size: 84422
- cursor before: 0, after: 0

## Counters

- games_done: 20000
- candidate_games: 355
- skipped_positions: 355
- skipped_ply_le_dedup: 355
- cache_filled: 1
- cache_without_best_move: 0
- residue_within_noise: 249
- unreplayable: 0
- searched_skipped: 354
- searched_node0: 19
- failed_searches: 0
- eval_rows_written: 106
- eval_rows_changed: 106
- best_moves_written: 0
- pvs_written: 19
- node0_needed: 19
- node0_from_skipped: 0
- node0_from_cache: 0
- node0_game_end: 0
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 0
- not_classifiable: 0
- flaws_added: 29
- flaws_removed: 0
- flaws_severity_changed: 35
- drill_rows_orphaned: 0
- repaired_entries: 106
- repaired_entry_flaws: 29
- lines_nulled: 0
- games_written: 0
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 0.019
- candidate games per game of the work list: 0.018
- flaw share on repaired middlegame-entry rows: 0.2736
- searches per second: 1.81
- games per second: 97.17
- remaining games: 84422, projected days: 0.01

## DB health

- connections and commit latency: not monitored in this run

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0.0100556 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |

## Verdict: PASS
