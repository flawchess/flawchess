# Feed report: benchmark / lane / pilot

- started: 2026-12-01T06:25:40+00:00
- ended: 2026-12-01T06:25:41+00:00
- stopped because: gate tripped
- window size 500 games, low water 150 games
- work list size: 146219, feed cursor: 500
- windows fed (this run): 0, (total): 1
- lines NULLed, missed: 1119, allowed: 870
- games fed: 442, completed: 424, pending: 18
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 360.60 h since the first fed game
- games per hour: 1.18
- lines per hour: 5.29
- projected weeks for the remaining work list: 652.793

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 424
- p50: 360.60 h, p95: 360.60 h, max: 360.60 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| projected_weeks | 652.793 | 8 | STOP |
| eval_change_share | 0 | 0.005 | PASS |

## Verdict: STOP
