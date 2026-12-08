# Lease skip repair, repair-dryrun: prod / all

- mode: dryrun, random sample of 50000
- selector: residue
- engines: 6
- started: 2026-12-08T07:02:25+00:00, elapsed 512 s
- work list size: 729009
- cursor before: 0, after: 0

## Counters

- games_done: 50000
- candidate_games: 795
- skipped_positions: 795
- skipped_ply_le_dedup: 795
- cache_filled: 125
- cache_without_best_move: 0
- residue_within_noise: 620
- unreplayable: 0
- searched_skipped: 670
- searched_node0: 25
- failed_searches: 0
- eval_rows_written: 175
- eval_rows_changed: 175
- best_moves_written: 0
- pvs_written: 25
- node0_needed: 27
- node0_from_skipped: 0
- node0_from_cache: 0
- node0_game_end: 2
- node0_deferred: 0
- pin_mismatch: 0
- games_reclassified: 0
- not_classifiable: 0
- flaws_added: 40
- flaws_removed: 0
- flaws_severity_changed: 62
- drill_rows_orphaned: 0
- repaired_entries: 175
- repaired_entry_flaws: 40
- lines_nulled: 0
- games_written: 0
- concurrently_changed: 0
- row_count_mismatch: 0
- classify_mismatch: 0
- failed_batches: 0

## Rates

- searches per game of the work list: 0.014
- candidate games per game of the work list: 0.016
- flaw share on repaired middlegame-entry rows: 0.2286
- searches per second: 1.36
- games per second: 97.58
- remaining games: 729009, projected days: 0.09

## DB health

- connections and commit latency: not monitored in this run

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_search_share | 0 | 0.02 | PASS |
| projected_days | 0.0864689 | 14 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| classify_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| concurrently_changed_share | 0 | 0.05 | PASS |

## Verdict: PASS
