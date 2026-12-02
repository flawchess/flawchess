# Feed report: benchmark / lane / pilot

- started: 2026-12-02T06:24:46+00:00
- ended: 2026-12-02T08:12:51+00:00
- stopped because: drained
- window size 500 games, low water 150 games
- work list size: 146219, feed cursor: 1463
- windows fed (this run): 3, (total): 3
- lines NULLed, missed: 1038, allowed: 830
- games fed: 407, completed: 407, pending: 0
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 1.80 h since the first fed game
- games per hour: 225.97
- lines per hour: 1037.13
- projected weeks for the remaining work list: 1.06077

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 407
- p50: 0.50 h, p95: 1.50 h, max: 1.80 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| projected_weeks | 1.06077 | 8 | PASS |
| eval_change_share | 0 | 0.005 | PASS |

## Verdict: PASS
