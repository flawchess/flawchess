# Lease skip repair, check: benchmark / lane-bullet

- repaired rows logged: 1211, sampled: 150, compared: 150
- median |stored - fresh eval of the position after the move|: 5 cp
- median |stored - fresh eval of the row's own position|: 15.5 cp
- control games: 2000, changed: 0

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| median_cp_to_position_after | 5 | 25 | PASS |
| after_minus_own_median | -10.5 | 0 | PASS |
| rows_compared_min | 150 | 1 | PASS |
| control_games_changed | 0 | 0 | PASS |
| control_snapshot_missing | 0 | 0 | PASS |

## Verdict: PASS
