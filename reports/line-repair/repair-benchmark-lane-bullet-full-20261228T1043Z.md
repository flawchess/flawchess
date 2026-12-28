# Line repair report: benchmark / lane-bullet / full

- target: benchmark
- mode: full
- engines: 8
- started: 2026-12-28T04:01:37+00:00
- ended: 2026-12-28T10:43:52+00:00
- work list size: 99325
- cursor before: 994, after: 99325

## Counters

- selected_a: 146676
- selected_b: 2
- sentinel_beyond_dedup_ply: 44
- legit_short: 72
- unreplayable: 0
- searched: 146606
- written: 146604
- would_write: 0
- unchanged: 2
- still_short: 0
- mate_short: 3
- pin_mismatch: 0
- failed: 0
- best_move_written_null: 606
- best_move_written_illegal: 0
- concurrently_changed: 0
- game_deleted: 0
- row_count_mismatch: 0
- failed_batches: 0
- games_done: 98331

## Throughput

- rows searched per second: 6.07
- games per second: 4.07
- projected days for the remaining work list: 0.00

## DB health

- connections baseline 9, peak 9
- commit latency median baseline 0.0023s, rolling 0.0018s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| still_short_share | 0 | 0.03 | PASS |
| projected_days | 0 | 10 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| connections | 9 | 45 | PASS |
| commit_latency | 0.79349 | 3 | PASS |

## Verdict: PASS
