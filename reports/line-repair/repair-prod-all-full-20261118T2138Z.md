# Line repair report: prod / all / full

- target: prod
- mode: full
- engines: 28
- started: 2026-11-15T11:25:37+00:00
- ended: 2026-11-18T21:38:47+00:00
- work list size: 1056391
- cursor before: 357764, after: 1056391

## Counters

- selected_a: 2240632
- selected_b: 47402
- sentinel_beyond_dedup_ply: 388694
- legit_short: 4009
- unreplayable: 0
- searched: 2284025
- written: 2283972
- would_write: 0
- unchanged: 28
- still_short: 1
- mate_short: 49
- pin_mismatch: 0
- failed: 25
- best_move_written_null: 9502
- best_move_written_illegal: 0
- concurrently_changed: 0
- game_deleted: 0
- row_count_mismatch: 0
- failed_batches: 0
- games_done: 698627

## Throughput

- rows searched per second: 7.72
- games per second: 2.36
- projected days for the remaining work list: 0.00

## DB health

- connections baseline 28, peak 40
- commit latency median baseline 0.0162s, rolling 0.0172s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| still_short_share | 4.37824e-07 | 0.03 | PASS |
| projected_days | 0 | 10 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| connections | 40 | 45 | PASS |
| commit_latency | 1.05739 | 3 | PASS |

## Verdict: PASS
