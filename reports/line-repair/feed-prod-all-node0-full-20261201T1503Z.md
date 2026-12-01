# Feed report: prod / all / node0-full

- started: 2026-12-01T14:31:11+00:00
- ended: 2026-12-01T15:03:58+00:00
- stopped because: failed step
- window size 800 games, low water 400 games
- work list size: 1116101, feed cursor: 433562
- windows fed (this run): 0, (total): 542
- lines NULLed, missed: 32845, allowed: 25820
- games fed: 25785, completed: 25369, pending: 416
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 8.70 h since the first fed game
- games per hour: 2917.47
- lines per hour: 6562.44
- projected weeks for the remaining work list: 0

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 0
- p50: 0.00 h, p95: 0.00 h, max: 0.00 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_batches | 1 | 0 | STOP |

## Verdict: STOP
