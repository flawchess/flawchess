# Lease skip repair, check: benchmark / lane-bullet

- repaired rows logged: 98896, sampled: 300, compared: 300
- median |stored - fresh eval of the position after the move|: 6 cp
- median |stored - fresh eval of the row's own position|: 17 cp
- control games: 2000, changed: 0

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| median_cp_to_position_after | 6 | 25 | PASS |
| after_minus_own_median | -11 | 0 | PASS |
| rows_compared_min | 300 | 1 | PASS |
| control_games_changed | 0 | 0 | PASS |
| control_snapshot_missing | 0 | 0 | PASS |

## Verdict: PASS
