# Line repair report: benchmark / lane-bullet / pilot

- target: benchmark
- mode: pilot
- engines: 8
- started: 2026-12-28T03:56:12+00:00
- ended: 2026-12-28T04:01:23+00:00
- work list size: 99325
- cursor before: 0, after: 994

## Counters

- selected_a: 2060
- selected_b: 0
- sentinel_beyond_dedup_ply: 0
- legit_short: 0
- unreplayable: 0
- searched: 2060
- written: 2060
- would_write: 0
- unchanged: 0
- still_short: 0
- mate_short: 0
- pin_mismatch: 0
- failed: 0
- best_move_written_null: 8
- best_move_written_illegal: 0
- concurrently_changed: 0
- game_deleted: 0
- row_count_mismatch: 0
- failed_batches: 0
- games_done: 994

## Throughput

- rows searched per second: 6.63
- games per second: 3.20
- projected days for the remaining work list: 0.36

## DB health

- connections baseline 9, peak 9
- commit latency: 5 commits, too few to compare

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| still_short_share | 0 | 0.03 | PASS |
| projected_days | 0.355655 | 10 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| connections | 9 | 45 | PASS |

## Verdict: PASS
