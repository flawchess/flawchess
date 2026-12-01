# Feed report: prod / all / full

- started: 2026-11-23T18:44:36+00:00
- ended: 2026-12-01T04:30:00+00:00
- stopped because: drained
- window size 800 games, low water 400 games
- work list size: 1056391, feed cursor: 1056391
- windows fed (this run): 801, (total): 1356
- lines NULLed, missed: 2220055, allowed: 1801808
- games fed: 899825, completed: 899825, pending: 0
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 294.16 h since the first fed game
- games per hour: 3059.00
- lines per hour: 13672.53
- projected weeks for the remaining work list: 0

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 548682
- p50: 0.10 h, p95: 0.71 h, max: 25.07 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| projected_weeks | 0 | 8 | PASS |
| eval_change_share | 0 | 0.005 | PASS |

## Verdict: PASS
