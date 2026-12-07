# Line repair report: prod / all / full

- target: prod
- mode: full
- engines: 28
- started: 2026-11-14T23:01:00+00:00
- ended: 2026-11-15T09:07:39+00:00
- work list size: 1056391
- cursor before: 268364, after: 355164

## Counters

- selected_a: 274709
- selected_b: 6673
- sentinel_beyond_dedup_ply: 47360
- legit_short: 456
- unreplayable: 0
- searched: 280926
- written: 280922
- would_write: 0
- unchanged: 4
- still_short: 0
- mate_short: 6
- pin_mismatch: 0
- failed: 0
- best_move_written_null: 1196
- best_move_written_illegal: 0
- concurrently_changed: 0
- game_deleted: 0
- row_count_mismatch: 0
- failed_batches: 0
- games_done: 86800

## Throughput

- rows searched per second: 7.72
- games per second: 2.38
- projected days for the remaining work list: 3.40

## DB health

- connections baseline 19, peak 31
- commit latency median baseline 0.0195s, rolling 0.0158s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| still_short_share | 0 | 0.03 | PASS |
| projected_days | 3.40341 | 10 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| failed_batches | 0 | 0 | PASS |
| connections | 31 | 29 | STOP |
| commit_latency | 0.811314 | 3 | PASS |

## Verdict: STOP
