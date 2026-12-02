# Phase 271: Stop the lease from losing flaw lines and entry-ply flaws, and repair the backlog (SEED-261202-k8r)

Promoted 2026-12-02 from `.planning/seeds/SEED-261202-k8r-incremental-lease-skips-lose-lines-and-entry-flaws.md`.
The seed holds the evidence, the mechanisms, the measurements and the alternatives set aside; this file holds what
is locked for the build. "Position Q" is the board before move Q; row Q stores the eval of position Q+1 (post-move)
and the best move of position Q.

## Goal

A newly analysed engine game can no longer be stamped complete with a position that was never searched or with a
`[]` line on a searchable position, and every engine game analysed since 2026-07-03 on prod and on the benchmark
engine lane has its skipped positions searched, its flaws re-classified, its empty lines refilled and its tags
recomputed. Phase 252's benchmark refresh then runs once, on corrected data.

## Locked decisions

From the seed (owner, 2026-12-02):

- **D-01 One phase for both defects.** Same root cause, same fix, same repair run.
- **D-02 Forward fix, lease side.** `_lease_position_redundant` omits only cached opening positions
  (`opening_position_eval` with a usable pv). The "previous row has an eval" test goes, on first leases and on
  re-leases. The lichess-eval bypass and the empty-lease fallback stay as they are.
- **D-03 Forward fix, submit side (requirement).** No path short of Path C may stamp a game complete with an
  unsearched non-cached position, or with a `[]` line whose node-0 position is searchable. Under a full lease
  "not in this submit" means "failed this round".
- **D-04 Backlog method: a targeted repair script**, not a full re-analysis. One operator script in the style of
  `scripts/repair_short_lines.py` (`--db prod|benchmark`, resumable, dry run, pilot, gates as named constants), run
  from the owner's box:
  1. search each skipped position at 1M nodes, write the post-move eval, the best move and keep the pv;
  2. re-classify the affected games through `_classify_and_fill_oracle` (blob-preserving diff/upsert; it clears the
     Maia stamp, the Maia backfill re-scores on its own);
  3. repair the node-0 pv of every flaw line without one, at any ply;
  4. feed the affected lines to tier 4 (the Phase 252 feeder);
  5. retag (`scripts/retag_flaws.py`).
- **D-05 Scope: prod and the benchmark engine lane.** Guests excluded (as Phase 252 D-13). Lichess-eval games
  untouched.
- **D-06 Phase 252 sequencing.** The Phase 252 benchmark re-walk keeps running. Phase 252's plan 09 and its close
  wait for this phase's benchmark repair.
- **D-07 Gates.** Dry run and 1% pilot first. Stop on write failures, row-count mismatches, DB load, and on
  repaired entry plies not regaining flaws at roughly the normal 14-15% rate. One-way repair, no undo log.
- **D-08 Entry-eval readers stay unchanged.** The repair overwrites affected entry rows with the eval of position
  P+1, as in lichess-eval and pre-July games. About 6% of affected endgame spans change their
  conversion/parity/recovery bucket; that is expected and named in the changelog bullet. The strict entry eval is
  SEED-261202-e4n.
- **D-09 All entry-eval-based benchmark chapters are regenerated** after the benchmark repair, not only §5.
- **D-10 The entry pass is unchanged.** Its no-shift evals are intended; only the lease's and the hole test's
  reading of them was wrong.

Defaults from the seed session (owner may override):

- **D-11 Affected positions:** engine-game rows at any ply with a NULL best move that are not the game's last row.
  Cached opening positions carry a best move from the dedup fill and drop out on their own.
- **D-12 Affected lines:** `[]` lines whose node-0 row has no pv, excluding mate and game-end positions.
- **D-13 Review:** an independent reviewer at higher effort with named claims to attack (below), once for the
  forward fix and once for the repair script.

Settled at promotion, each with its reason:

- **D-14 The forward fix ships first and passes its canaries (AC-9) before the backlog repair starts.** Otherwise
  the repair refills a bucket that still leaks, and the canaries could not tell old damage from new.
- **D-15 Two integration points.** The forward fix is squash-merged and released on its own, with the full
  pre-merge gate, its review and a changelog bullet. The repair script merges second. The phase stays open, with
  SUMMARY.md written at the end, until the benchmark repair and the benchmark regeneration are done. Reason: the
  fix stops new damage on every game analysed and must not wait weeks for the operator run.
- **D-16 Measure before changing the lease.** The re-lease counter and the single-position failure rate (how often
  one position fails in a round that otherwise succeeds) are read on prod before the fix ships, so the load
  comparison in D-02's follow-up has a baseline. If a deploy only for the counter is too slow, a one-off count from
  `worker_heartbeats` and Sentry replaces it; the plan says which.

## Proposed, to confirm when the plan is reviewed

These are the reviewer's recommendations from the seed. They are the working assumption, not owner decisions yet.

- **P-1 Resolved signal: the position's own best move.** Row k's eval counts as "position k+1 was searched" only
  when row k+1 carries a best move. One search yields eval and best move together, and the entry pass never writes
  a best move. `_is_lichess_best_move_hole` already works this way. `_is_engine_hole` and `_count_prior_holes`
  change together and stay mirror images.
- **P-2 A missing pv is a hole, not a sentinel.** `[]` only for a line that cannot be walked: no start board, a
  mate or game-over position, or a pv that is present but walks fewer than 2 nodes. A flaw whose node-0 position
  is searchable but absent from this submit counts as a hole and the game stays pending.
- **P-3 Path C keeps `[]`** for a still-missing pv (as today), and both leftovers at Path C (missing pv, stale entry
  eval) are counted in the Path C report so their rate is known. Writing NULL instead would hand them to tier 4,
  which needs a worker protocol change (seed, alternatives).
- **P-4 The last row keeps the eval-based signal.** Its after-position is the terminal donor, which has no row and
  no best move. An entry eval on the last row plus a failed terminal search stays undetectable; count how many
  games have an entry on their last row before accepting this.

## To settle in the plan (measurements, not decisions)

- Exact sizes from the dry run: skipped positions and affected lines, prod and benchmark, split by ply <= 20 and
  after. Working estimate: about 1.25 skipped positions per engine game, roughly 1.2M searches, 5-6 days of local
  Stockfish at Phase 252 rates plus the tier-4 feed.
- Re-lease share and single-position failure rate (D-16), and with them the number of games the stricter hole test
  sends to a retry or to Path C.
- `drill_items` rows whose flaw the re-classify removes: count in the dry run, and confirm how the Train pool
  serves a drill row without a `game_flaws` row (it LEFT JOINs by design).
- Whether `_full_drain_tick` (`preserve_existing_evals=False`) needs any change. Expected: none.
- Prod limits for the run: `max_connections` 50 with the app pool up to 20, the 02:15 UTC reboot, home IP rotation
  (keepalive and supervisor scripts from Phase 252).

## Deferred

- Reading the strict entry eval in the endgame and opening readers (SEED-261202-e4n).
- The incremental "fix the test" lease (a precise re-lease set). Only if D-16's comparison shows the full re-lease
  costs too much.
- Tier 4 healing a missing node-0 pv (worker protocol change).
- A full re-analysis of affected games.
- Guest games and lichess-eval games.

## Named claims for the independent review (D-13)

Forward fix:
1. No sequence of submits stamps an engine game complete (Path A) while a non-cached, non-terminal position has
   never been searched.
2. No Path A or Path B' submit writes `[]` for a line whose node-0 position is searchable.
3. The retry loop still terminates: the hole count under the new signal never rises, Path B' stays charge-free only
   on real progress, and Path C is reached within `ply_count + MAX_EVAL_ATTEMPTS` submits.
4. Lichess-eval games and homogenized benchmark games behave exactly as before.
5. Cached openings are still omitted from the lease and still get their eval, best move and pv from the dedup map.

Repair script:
6. It never writes to a lichess-eval game, a guest game or a game analysed before 2026-07-03 that is not affected.
7. It never replaces a non-empty line or a non-NULL best move, and never shortens a stored pv.
8. A kill at any point followed by `--resume` reaches the same end state as an uninterrupted run.
9. The selection in D-11 and D-12 has no false positives that change a correct flaw set.

## Acceptance criteria

| # | Outcome | Evidence |
|---|---------|----------|
| AC-1 | An engine game whose entry row already holds an import-time eval gets entry+1 in its first lease | unit test on `_build_lease_positions`; fails with the fix reverted |
| AC-2 | A re-lease after a partial round contains every non-cached position; cached openings are still omitted | unit test; existing cache-aware lease tests stay green |
| AC-3 | A submit where the search of entry+1 failed counts a hole and does not stamp the game, although row P holds an entry eval | test on `apply_full_eval`; fails with the fix reverted |
| AC-4 | Two rounds, a position resolved in round 1 fails in round 2 and a flaw has its node 0 there: the game stays pending and no `[]` is written for that line | test through `_apply_atomic_submit`; fails with the fix reverted |
| AC-5 | `[]` is still written for a mate or game-end node 0 and for a pv that walks fewer than 2 nodes | regression tests |
| AC-6 | A game with one permanently failing position reaches Path C within the cap, and the Path C report counts its missing pvs and stale entry evals | test on `apply_completion_decision` plus the report fields |
| AC-7 | A game finished in two rounds ends with a best move on every non-last row and a walkable or legitimately empty line on every flaw | end-to-end test on the atomic lane |
| AC-8 | Re-lease share, single-position failure rate and full-tier load are recorded before and after the fix | numbers and their queries in SUMMARY |
| AC-9 | Canaries on games completed after the deploy, prod and benchmark, on release day and a week later: (a) NULL best move at entry+1 at the pre-release rate (1 of 795); (b) zero `[]` lines on a searchable node 0 with a NULL pv outside Path C games; (c) flaw rate at entry plies 14-15% | query results in SUMMARY |
| AC-10 | The repair script's dry run prints the affected positions, lines, games and orphaned drill rows for prod and benchmark, split by ply <= 20 and after | dry-run output in SUMMARY |
| AC-11 | The 1% pilot passes every gate of D-07; in pilot games entry+1 has a best move, the entry-ply flaw rate is 14-15%, and affected lines are non-empty except at mate and game-end positions | pilot report |
| AC-12 | After the prod run: remaining D-11 positions and D-12 lines are counted and explained (Path C games, deleted games); `games` blunder and mistake counts equal `game_flaws` | queries in SUMMARY, `/db-report` integrity section |
| AC-13 | The same for the benchmark engine lane | queries in SUMMARY |
| AC-14 | Prod and benchmark retags finished; the retag reports are committed before any re-run | committed reports |
| AC-15 | The benchmark report is regenerated with every entry-eval-based chapter and §5; Phase 252 plan 09 is unblocked in `STATE.md` | `reports/benchmark/benchmarks-latest.md` diff |
| AC-16 | Owner spot-check of a sample of repaired games: flaws that appeared at entry plies, flaws that left entry+1, tags on lines that were empty | owner leg, sample list in SUMMARY |
| AC-17 | Two independent reviews (forward fix, repair script) attacked the named claims; every finding is fixed or recorded | review outcomes in SUMMARY |
| AC-18 | `CHANGELOG.md` has a bullet for the fix and one for the repair, naming the shift in endgame conversion, parity and recovery counts (D-08) | diff |

The prod and benchmark runs (AC-11 to AC-14) are operator runs started by Claude from the owner's box, as in Phase
252. The deploy of the forward fix and AC-16 stay with the owner.
