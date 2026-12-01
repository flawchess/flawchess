# Feed report: prod / all / node0-pilot

- started: 2026-12-01T06:22:10+00:00
- ended: 2026-12-01T06:30:41+00:00
- stopped because: drained
- window size 800 games, low water 400 games
- work list size: 1116101, feed cursor: 11162
- windows fed (this run): 14, (total): 14
- lines NULLed, missed: 915, allowed: 653
- games fed: 688, completed: 688, pending: 0
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 0.14 h since the first fed game
- games per hour: 4887.86
- lines per hour: 11139.78
- projected weeks for the remaining work list: 0.0829168

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 688
- p50: 0.04 h, p95: 0.14 h, max: 0.14 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| projected_weeks | 0.0829168 | 8 | PASS |
| eval_change_share | 0 | 0.005 | PASS |

## Verdict: PASS
