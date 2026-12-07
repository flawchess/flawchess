# Line repair report: prod / all / full

- target: prod
- mode: full
- engines: 28
- started: 2026-11-13T22:52:56+00:00
- ended: 2026-11-14T02:15:33+00:00
- work list size: 1056391
- cursor before: 145164, after: 175564

## Counters

- selected_a: 91850
- selected_b: 2983
- sentinel_beyond_dedup_ply: 24572
- legit_short: 147
- unreplayable: 0
- searched: 94686
- written: 94037
- would_write: 0
- unchanged: 1
- still_short: 0
- mate_short: 4
- pin_mismatch: 0
- failed: 0
- best_move_written_null: 615
- best_move_written_illegal: 0
- concurrently_changed: 0
- game_deleted: 0
- row_count_mismatch: 0
- failed_batches: 1
- games_done: 30400

## Throughput

- rows searched per second: 7.79
- games per second: 2.50
- projected days for the remaining work list: 4.08

## DB health

- connections baseline 27, peak 29
- commit latency median baseline 0.0165s, rolling 0.0192s

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| still_short_share | 0 | 0.03 | PASS |
| projected_days | 4.07679 | 10 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| failed_batches | 1 | 0 | STOP |
| connections | 29 | 37 | PASS |
| commit_latency | 1.16638 | 3 | PASS |

## Verdict: STOP
