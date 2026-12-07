# Line repair report: prod / all / full

- target: prod
- mode: full
- engines: 28
- started: 2026-11-14T18:56:30+00:00
- ended: 2026-11-14T19:10:36+00:00
- work list size: 1056391
- cursor before: 237364, after: 240164

## Counters

- selected_a: 8295
- selected_b: 228
- sentinel_beyond_dedup_ply: 1972
- legit_short: 10
- unreplayable: 0
- searched: 8513
- written: 8513
- would_write: 0
- unchanged: 0
- still_short: 0
- mate_short: 0
- pin_mismatch: 0
- failed: 0
- best_move_written_null: 48
- best_move_written_illegal: 0
- concurrently_changed: 0
- game_deleted: 0
- row_count_mismatch: 0
- failed_batches: 1
- games_done: 2800

## Throughput

- rows searched per second: 10.07
- games per second: 3.31
- projected days for the remaining work list: 2.85

## DB health

- connections baseline 20, peak 20
- commit latency median baseline 0.0178s, rolling 0.0169s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| still_short_share | 0 | 0.03 | PASS |
| projected_days | 2.85232 | 10 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| failed_batches | 1 | 0 | STOP |
| connections | 20 | 30 | PASS |
| commit_latency | 0.948715 | 3 | PASS |

## Verdict: STOP
