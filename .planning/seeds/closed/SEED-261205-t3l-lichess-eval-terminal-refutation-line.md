---
id: SEED-261205-t3l
status: promoted
planted: 2026-12-05
planted_during: investigation of the canary i warning of 2026-12-05 (lichess-eval flaws without a stored line after the flawed move), recorded as incident #23 in `.planning/DATA-GAPS.md`
trigger_when: Owner picks it up. Every lichess-eval game whose last move is a flaw still gets a permanent `[]` refutation line, and the canary i line warns on about half the days until this ships
scope: Small forward fix on the lease/submit path (lease the terminal position of lichess-eval games for its line only, never its eval), plus tests. Backlog of 5,363 flaws, about one search each, operator-run on a single machine, then the tier-4 re-walk and a retag of the touched flaws
---

# SEED-261205-t3l: give last-move flaws of lichess-eval games their refutation line

Promoted 2026-12-05 to [Phase 274](../phases/274-lichess-eval-terminal-line/CONTEXT.md).

## Why This Matters

- A flaw on the game's last move (`f.ply = ply_count - 1`) in a lichess-eval game never gets
  a stored line on the row after it, so its allowed-line blob is `[]`. The refutation cannot
  be walked on the board and no allowed-tactic tag can be set. These are mostly games that
  ended by resignation or timeout right after the flaw: the blunder that made the player
  resign is the one flaw whose refutation they never saw. Example: game 3447658, a blunder
  that allows mate in 1, then resignation.
- Size on prod (2026-12-05): 5,363 flaws (3,720 blunders) of 289 users. Last 7 days, 199 of
  199 last-move flaws on lichess-eval games have no line (0.68% of their 29,388 flaws);
  engine games 10 of 1,733. Present since 2026-06-14.
- The canary i lichess-eval line "flaws without a stored line after the flawed move" reads
  0.68% over 7 days against the provisional 0.5% threshold, so it warns on about half the
  days. While this is open, a WARN made up of last-move flaws is this gap, and a real new
  defect on the same line is harder to see.

## Cause

`_write_flaw_pvs` (`app/services/eval_apply.py`) stores the line of the position after a
flaw from the engine result of ply N+1. For the last move, ply N+1 is the terminal position,
which is a target only when `include_terminal` is set. Both the lease
(`_build_lease_positions`) and the submit (`app/routers/eval_remote.py`) pass
`include_terminal=not is_lichess_eval_game`: the terminal target was seen as an eval donor
only, and lichess evals are never shifted, so it was dropped. Its second job, supplying the
refutation line of a last-move flaw, was missed. Not a one-ply error.

Game-over terminals (checkmate, stalemate, insufficient material) are never targets, also
for engine games; a flaw that mates has no refutation to show, so those stay as they are.

## The Idea

1. **Forward fix.** Lease the terminal position for lichess-eval games too, and on submit use
   it for its pv only: no eval write (the lichess `%eval` of the last move stays), no best
   move on the final row, no effect on `game_length`. Canary i's "impossible rows" check
   (eval on the final row) must stay at 0.
2. **Backlog.** Search the final position of the 5,363 flaws' games, write its pv to the
   final row, NULL the `[]` allowed blobs in the same transaction so tier 4 rebuilds them,
   then retag the touched flaws. `scripts/repair_lease_skips.py` already does exactly this
   for engine games (its node-0 pass: a `[]` line whose node-0 row has no pv gets a pv, and
   the blob is NULLed for tier 4); a lichess-eval terminal mode there is probably cheaper
   than a new script.
3. **Canary.** After the backlog, the lichess-eval line should read near the engine-game
   value; reset its threshold with the Phase 272 AC-12 reset rather than special-casing
   last-move flaws.

## Open Questions

1. Does a failed terminal search count as a hole for a lichess-eval game (hold the game for
   a retry, Path B/C), or is the line best effort? Engine games count it; for lichess-eval
   games a hole today means a missing best move. Recommendation: count it, so a last-move
   flaw is never stamped with a `[]` line, which is the defect this seed removes.
2. Should the terminal target of a lichess-eval game be leased only when the last move is a
   flaw candidate? The flaws are classified at submit, so the lease cannot know.
   Recommendation: always lease it, one extra search per game is negligible.
3. Benchmark lichess arm: same gap? Check with the benchmark MCP before sizing the backlog.
   Note `stored_eval_predates_engine` (homogenized lichess-eval games read as engine games
   there, `is_lichess_eval_game` False), so the benchmark may already lease the terminal.
4. Are the evals of the last move consistent with the line found? The lichess `%eval` and
   our search of the terminal position can disagree (different engine, depth). The flaw
   stays classified from the lichess eval; the line only illustrates it. Worth a look in
   the owner spot-check, not a blocker.

## Related

- `.planning/DATA-GAPS.md` incident #23 (this gap), #20 (analysed lichess games got no flaw
  PVs, SEED-043: the same family, the `flaw_ply + 1` row missing for another reason).
- SEED-261202-k8r / Phase 271 (`scripts/repair_lease_skips.py`, the node-0 pv pass to reuse).
- Phase 272 canary i in `bin/health_canaries.sql`.
