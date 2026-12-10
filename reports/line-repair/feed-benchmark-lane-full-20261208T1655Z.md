# Feed report: benchmark / lane / full

- started: 2026-12-02T08:12:54+00:00
- ended: 2026-12-08T16:55:08+00:00
- stopped because: drained
- window size 500 games, low water 150 games
- work list size: 146219, feed cursor: 146219
- windows fed (this run): 290, (total): 293
- lines NULLed, missed: 321923, allowed: 252648
- games fed: 124823, completed: 124823, pending: 0
- eval or flaw-set changed (fingerprint mismatch): 157

## Drain rate measured with the fleet as it is

- observed for 154.51 h since the first fed game
- games per hour: 807.89
- lines per hour: 3718.77
- projected weeks for the remaining work list: 0

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 124416
- p50: 0.13 h, p95: 0.63 h, max: 73.75 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| projected_weeks | 0 | 8 | PASS |
| eval_change_share | 0.00125778 | 0.005 | PASS |

## Verdict: PASS
