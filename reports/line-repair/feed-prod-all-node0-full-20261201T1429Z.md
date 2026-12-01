# Feed report: prod / all / node0-full

- started: 2026-12-01T14:01:33+00:00
- ended: 2026-12-01T14:29:36+00:00
- stopped because: failed step
- window size 800 games, low water 400 games
- work list size: 1116101, feed cursor: 433562
- windows fed (this run): 0, (total): 542
- lines NULLed, missed: 32845, allowed: 25820
- games fed: 25785, completed: 25369, pending: 416
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 8.12 h since the first fed game
- games per hour: 3123.23
- lines per hour: 7025.27
- projected weeks for the remaining work list: 0

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 1
- p50: 3.99 h, p95: 3.99 h, max: 3.99 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_batches | 1 | 0 | STOP |

## Verdict: STOP
