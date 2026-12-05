# Phase 274 summary: refutation line for last-move flaws

Incidents #23 (planned) and #24 (found by the review). SEED-261205-t3l. Closed 2026-12-05.

## What shipped

- **Forward fix #23.** The atomic lease, the atomic submit and the local drain search the
  terminal of lichess-eval games too (`include_terminal=True`), for its pv only: the final
  row gets the pv that is the refutation line of a last-move flaw. No lichess eval and no
  best move is written. A terminal without a pv (or with `""`) is a hole for a lichess-eval
  game, so Path B retries it and Path C bounds it.
- **Forward fix #24.** Tier 4's board map (`_replay_board_at_ply`) now includes the final
  position. Before, every NULL allowed line of a last-move flaw became a permanent `[]`,
  whatever pv the final row held, for engine and lichess-eval games alike (since Phase 145,
  2026-06-30).
- **Backlog script** `scripts/repair_terminal_lines.py` with two passes: `search` (#23:
  search the final position of lichess-eval games, write its pv, NULL the `[]` line) and
  `relink` (#24: NULL a `[]` line whose final-row pv walks a legal move, no search). Tier 4
  rebuilds the NULL lines and their tactic tags. Runs after the deploy (UAT U-1).

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Lease includes the terminal of a lichess-eval game | pass | `tests/test_eval_worker_endpoints.py::test_lease_positions_include_terminal_for_lichess_eval_game` |
| 2 | No terminal for a game-over final board | pass | `test_lease_positions_no_terminal_when_game_over` |
| 3 | Submit writes the final-row pv, nothing else | pass | `test_submit_lichess_game_writes_final_row_pv_for_last_move_flaw` (lease round trip; revert proof: fails without the `include_terminal` fix) |
| 4 | A missing terminal pv is a hole, charged once nothing else progressed | pass | `test_submit_lichess_game_without_terminal_result_is_a_hole` |
| 5 | Local drain writes the final-row pv | pass | `tests/services/test_full_eval_drain.py::TestFlawPv::test_lichess_game_last_move_flaw_gets_final_row_pv` |
| 6 | Search pass writes pv, NULLs `[]`, refreshes the stamp, skips out-of-scope / game-over / concurrently filled | pass | `tests/scripts/test_repair_terminal_lines.py` (7 original tests) |
| 7 | Prod dry run without writes | pass | `repair --db prod --dry-run --limit-games 200` (before the pass split, same search logic): 200 games, 102 game-over, 98 searched, 0 failed; `reports/terminal-line-repair/repair-dryrun-prod-2026-12-05T101504Z.md`. Relink scope census on prod (read-only, same SQL as `census --pass relink`): 29,212 games / lines, 1,106 lichess-eval |
| 8 | Gate green, independent review | pass | Gate after the last code change (b73d341cf): ruff format (633 unchanged), ruff check, ty app/tests/scripts and analysis, nesting gate (1746 functions, no breaches), pytest -n auto -x: 7316 passed, 8 skipped; frontend lint, build, 7267 tests, knip. Review: fresh reviewer agent with 9 named claims, then a second look at the fix delta (below) |
| 9 | After deploy and repair: lines read 0 apart from failed searches; canary i drops | **open** | `UAT.md` U-1 to U-3 |
| 10 | Tier 4 builds the line from the final row | pass | AC-3 test extended with a tier-4 lease and submit; `test_tier_4_builds_the_line_after_the_search_pass`. Revert proof: without the replay fix the AC-3 test fails with `allowed line sentineled: {(5, 'missed'), (5, 'allowed')}` |
| 11 | Relink pass and scope guards | pass | `test_relink_nulls_empty_lines_with_a_stored_final_pv`, `test_relink_skips_unwalkable_pv_game_over_and_dry_run`, `test_a_mid_game_row_without_a_move_is_not_the_final_row`, `test_search_pass_is_refused_on_the_benchmark` |

No new column or table, so no new canary line; canary i already reads these lines.

## Review

Fresh reviewer agent, claims 1-9 from CONTEXT. Findings:

1. **High, fixed (D-7, #24):** tier 4 could not walk a line starting at the final row, so the
   repair would have been undone by the next tier-4 pick and the live path left `[]` too.
   Also explains the 28,410 engine-game `[]` lines the first CONTEXT draft had deferred.
2. Medium, pre-existing, deferred: lichess-eval flaws are classified on lichess evals,
   while the hint and the derivation use Stockfish evals. Not a regression.
   Minor part fixed (D-8): a `""` terminal pv is a hole.
3. Low, fixed: AC-4 test docstring said Path B; the test now asserts the charged attempt.
4. Low, fixed: the final row is the last row (a mid-game row with a failed SAN has no move
   either); the search pass is refused on the benchmark.

Claims 1-4, 6, 7 (mechanics) and 9 held. Second look at the fix delta (claims a to e): no blocker. Lows: run relink only with the
fix live (already the UAT order; tier 4 runs server-side, so the deploy suffices); a tier-4
lease in flight during relink, or the over-cap branch, can put `[]` back (operator-run, no
loop, a rerun re-NULLs it); the relink write does not re-check walkability under the lock
(only fresh engine searches write a final-row pv). Accepted as is. Note: relink clears
`blobs_completed_at` on about 29k games, a tier-4 backlog spike.

Owner spot-check: the re-derived tags come from the existing tactic deriver, now fed lines
it used to miss; the sample is only possible after the deploy and the repair (UAT U-4).

## Deviations from CONTEXT

- D-7, D-8 and the relink pass were added after the review (the phase goal was unreachable
  without D-7). The engine-game class moved from Deferred into scope.
- D-3 narrowed: the benchmark gets the relink pass (no search), since #24 hit it.

## Learned

- A test that hand-feeds the input a fix is about cannot prove the fix: the first AC-3 test
  passed without the fix. Lease round trips catch it.
- "Tier 4 will rebuild it" was asserted in CONTEXT and in a test comment without running
  tier 4. The review caught it by running `_replay_board_at_ply` on a toy PGN. Repair tests
  now run the consumer end to end.
- An "unexplained class" parked as deferred was the same bug one layer down.

## Deferred

- Review finding 2 (eval-source divergence on lichess-eval games, every ply).
- Prod repair run (owner go after the deploy), benchmark relink, canary readings: `UAT.md`.
