# Feed report: prod / all / node0-full

- started: 2026-12-01T15:05:39+00:00
- ended: 2026-12-02T06:21:30+00:00
- stopped because: drained
- window size 800 games, low water 400 games
- work list size: 1116101, feed cursor: 1116101
- windows fed (this run): 854, (total): 1396
- lines NULLed, missed: 73534, allowed: 58015
- games fed: 57745, completed: 57745, pending: 0
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 23.99 h since the first fed game
- games per hour: 2407.27
- lines per hour: 5484.01
- projected weeks for the remaining work list: 0

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 32376
- p50: 0.04 h, p95: 0.29 h, max: 17.71 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| projected_weeks | 0 | 8 | PASS |
| eval_change_share | 0 | 0.005 | PASS |

## Verdict: PASS
