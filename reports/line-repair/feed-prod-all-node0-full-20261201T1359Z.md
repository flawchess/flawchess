# Feed report: prod / all / node0-full

- started: 2026-12-01T06:30:44+00:00
- ended: 2026-12-01T13:59:51+00:00
- stopped because: failed step
- window size 800 games, low water 400 games
- work list size: 1116101, feed cursor: 433562
- windows fed (this run): 528, (total): 542
- lines NULLed, missed: 32845, allowed: 25820
- games fed: 25785, completed: 25368, pending: 417
- eval or flaw-set changed (fingerprint mismatch): 0

## Drain rate measured with the fleet as it is

- observed for 7.63 h since the first fed game
- games per hour: 3326.09
- lines per hour: 7481.75
- projected weeks for the remaining work list: 0

## User-visible NULL window per completed game (this run)

Hours from the feed to the poll that saw blobs_completed_at set, so each value is rounded up to the poll interval.

- completed games measured: 24680
- p50: 0.03 h, p95: 0.18 h, max: 2.34 h

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| failed_batches | 1 | 0 | STOP |

## Verdict: STOP
