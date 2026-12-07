# Lease skip repair, check: benchmark / lane

- repaired rows logged: 144090, sampled: 300, compared: 295
- median |stored - fresh eval of the position after the move|: 6 cp
- median |stored - fresh eval of the row's own position|: 18 cp
- control games: 1086, changed: 0

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| median_cp_to_position_after | 6 | 25 | PASS |
| after_minus_own_median | -12 | 0 | PASS |
| rows_compared_min | 295 | 1 | PASS |
| control_games_changed | 0 | 0 | PASS |
| control_snapshot_missing | 0 | 0 | PASS |

## Verdict: PASS
