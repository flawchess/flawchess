# Line repair report: prod / all / full

- target: prod
- mode: full
- engines: 28
- started: 2026-11-14T04:52:25+00:00
- ended: 2026-11-14T04:52:30+00:00
- work list size: 1056391
- cursor before: 175564, after: 175564

## Counters

- selected_a: 0
- selected_b: 0
- sentinel_beyond_dedup_ply: 0
- legit_short: 0
- unreplayable: 0
- searched: 0
- written: 0
- would_write: 0
- unchanged: 0
- still_short: 0
- mate_short: 0
- pin_mismatch: 0
- failed: 0
- best_move_written_null: 0
- best_move_written_illegal: 0
- concurrently_changed: 0
- game_deleted: 0
- row_count_mismatch: 0
- failed_batches: 1
- games_done: 0

## Throughput

- rows searched per second: 0.00
- games per second: 0.00
- projected days for the remaining work list: 0.00

## DB health

- connections: unavailable
- commit latency: 0 commits, too few to compare

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| still_short_share | 0 | 0.03 | PASS |
| projected_days | 0 | 10 | PASS |
| row_count_mismatch | 0 | 0 | PASS |
| failed_batches | 1 | 0 | STOP |

## Verdict: STOP
