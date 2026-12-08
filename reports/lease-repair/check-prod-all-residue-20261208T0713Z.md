# Lease skip repair, check: prod / all

- repaired rows logged: 2, sampled: 2, compared: 2
- median |stored - fresh eval of the position after the move|: 15 cp
- median |stored - fresh eval of the row's own position|: 83 cp
- control games: 2000, changed: 0

## Gates

| gate | value | threshold | verdict |
|---|---|---|---|
| median_cp_to_position_after | 15 | 25 | PASS |
| after_minus_own_median | -68 | 0 | PASS |
| rows_compared_min | 2 | 1 | PASS |
| control_games_changed | 0 | 0 | PASS |
| control_snapshot_missing | 0 | 0 | PASS |

## Verdict: PASS
