# Feed report: benchmark / lane / pilot

- started: 2026-12-01T06:27:41+00:00
- ended: 2026-12-01T12:27:46+00:00
- stopped because: gate tripped
- window size 500 games, low water 150 games
- work list size: 146219, feed cursor: 1000
- windows fed (this run): 2, (total): 2
- lines NULLed, missed: 1173, allowed: 910
- games fed: 435, completed: 7, pending: 428
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 6.00 h since the first fed game
- games per hour: 1.17
- lines per hour: 4.83
- projected weeks for the remaining work list: 372.596

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 7
- p50: 0.07 h, p95: 4.90 h, max: 4.90 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| projected_weeks | 372.596 | 8 | STOP |
| eval_change_share | 0 | 0.005 | PASS |

## Verdict: STOP
