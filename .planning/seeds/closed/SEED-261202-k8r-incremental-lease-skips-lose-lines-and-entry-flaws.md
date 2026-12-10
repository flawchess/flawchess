---
id: SEED-261202-k8r
status: closed. Resolved by Phase 271 (forward fix release #536, repair script #537; prod and benchmark repaired, closed 2026-12-09).
planted: 2026-12-02
planted_during: Phase 252 final prod check (explore session); the check found ~8.5% empty `[]` line blobs on flaws after ply 20, traced to SEED-076
trigger_when: Now. Both defects still produce bad rows on every newly analysed engine game, and Phase 252's benchmark §5 refresh (plan 09) waits on this phase's benchmark repair (D4)
scope: Forward fix small but two-sided (lease filter in `_lease_position_redundant` AND the submit-side hole test in `_is_engine_hole` / `_count_prior_holes`, plus tests and a re-lease counter). Backlog large and operator-run, Phase 252 style. About 1.25 skipped positions per engine game since 2026-07-03 (roughly 1.2M re-searches, about 20% above the first estimate because entries at ply <= 20 count too), ~0.9M `[]` lines whose node-0 pv must be re-searched, a tier-4 feed, re-classify, then prod and benchmark retags. Rough estimate 5-6 days of local Stockfish at Phase 252 rates, plus the fleet re-walk
---

# SEED-261202-k8r: Stop the incremental lease from losing flaw lines and entry-ply flaws, and repair the backlog

Promoted 2026-12-02 to Phase 271 (`.planning/phases/271-lease-skip-fix-and-repair/`). Decisions are numbered anew
there (D-01 to D-19); the forward-fix mechanism is listed as proposed (P-1 to P-4) until the plan is reviewed.

Since SEED-076 (release #239, 2026-07-03 17:48Z) the atomic lease leaves out every position whose previous
`game_positions` row already carries an eval. That one filter causes two separate data defects in engine-analysed
games, on prod and on the benchmark engine lane. Both are silent, permanent and still happening.

## Why This Matters

1. **Lost flaw lines (missed and allowed).** About 8.5% of flaws after ply 20 in our-analysed (non-lichess) prod
   games have a permanent `[]` missed and allowed line, so they can never get a tactic tag. Roughly 0.45M missed and
   a similar number of allowed lines on prod (1% sample extrapolation; ~10% of these are legitimately empty mate or
   game-end positions).
2. **Flaws on the middlegame-entry and endgame-span-entry moves disappear.** The flaw on the move into the middlegame
   drops from 14-15% of games to 0.1% in affected games, because that move's eval swing is booked on the opponent's
   next move. About 70% of prod engine games and 100% of benchmark engine-lane games analysed since 2026-07-03 are
   affected. This skews flaw counts, phase attribution, tactic stats and the benchmark flaw and tactic zones that
   Phase 252's §5 refresh would recompute.

## What Was Established (2026-12-02, read-only prod and benchmark MCP queries, code read)

### Defect 1: lost pv on re-leased plies

- `_write_flaw_pvs` (`app/services/eval_apply.py`) writes `game_positions.pv` only at plies N and N+1 of the flaws in
  the *current* submit's classification, and only from that submit's in-memory `engine_result_map`. A pv for any
  other ply is discarded.
- `_lease_position_redundant` (`app/routers/eval_remote.py`) omits a position when the previous row already has an
  eval. So when a game finishes in several rounds (Path B holes, or the charge-free Path B' "made progress" rounds,
  which leave `full_eval_attempts` at 0), the final round's `engine_result_map` has no pv for the positions resolved
  earlier.
- The final round classifies on the complete evals. A flaw that was not a flaw in the earlier round's classification
  (which ran with holes) lands on a ply with no pv. `_derive_atomic_sentinel_lines` then writes `[]` for its lines,
  and tier 4 treats `[]` as done, so nothing heals it. SEED-076's design text predicted the opposite ("the expensive
  blobs live on midgame flaw plies that attempt 1 already evaluated and blobbed"); its follow-up 260703-qgp fixed
  only the opening-cache variant of this loss.
- Evidence: 0% empty missed lines after ply 20 on every day before 2026-07-03; first empty-line game completed at
  17:58Z, ten minutes after release #239 (17:48Z); 10-15% per month since, ~11% in games analysed in December.
  Games with `full_eval_attempts > 0`: 37-49% empty; with 0: ~6%. The empty lines are scattered (1,163 of 8,333
  sampled first-try games have at least one, ~3 per game), not whole-game failures. In all 4,930 sampled empty missed
  lines, the node-0 row has an eval and best move but a NULL pv. Benchmark engine lane: 2.4% empty (fewer
  multi-round games); lichess-eval games 0.2-0.8%.

### Defect 2: entry rows make the first lease skip the next position

- The import-time entry pass (`app/services/eval_entry.py`) writes a depth-15 eval of position P into row P
  ("no-shift") at the middlegame entry (first `phase = 1` ply) and at the first ply of each endgame-class span.
- Full-pass rows are post-move: row P holds the eval of position P+1. `_lease_position_redundant` reads the entry eval
  in row P as "position P+1 already resolved" and omits P+1 from the very first lease. Position P+1 is never searched,
  its best move stays NULL, and `preserve_existing_evals` keeps the stale entry eval in row P.
- Evidence (prod, middlegame entry after ply 20): best move NULL at entry+1 in 1,364 of 1,941 games analysed after
  the release, against 1 of 795 before. In skipped games row P nearly duplicates row P-1 (median gap 12 cp, 74%
  within 20 cp, against 19 cp and 52% normally) and the eval swing moves to row P+1 (median 41 cp against 23 cp).
  Flaw at the entry ply: 0.1% of skipped games against 14.2-15.0% otherwise; flaw at entry+1 8.9% against 13.5-15.5%.
  Endgame-span starts: 2,465 of 3,535 skipped. About one skipped position per game after ply 20 (3,847 rows in 3,695
  games).
- Benchmark DB: all 1,067 sampled engine games analysed after the release are skipped, flaw at the entry ply 0.1%.
  Lichess-eval games are unaffected (the lease bypasses the filter for them).
- A fresh full-pass eval overwrites a stored eval unconditionally (`_batch_update_eval_rows`; best move only when
  present), so a repair can write corrected post-move evals through the normal write path.
- **Entries at ply <= 20 are affected too** (review, 2026-12-02). The numbers above only sampled entries after ply
  20. In 2,746 prod engine games completed since 2026-11-20 that have a middlegame entry, entry+1 is at ply <= 20 in
  940 (34%), and the best move there is NULL in 572 of them (61%), against 1,271 NULL at entry+1 after ply 20. A
  cached opening position is filled by the dedup map (eval, best move, pv), so only uncached positions at ply <= 20
  are skipped. The pre-release baseline for ply <= 20 was not measured; the dry run confirms it.

### Review of the forward fix (2026-12-02, code read)

Removing the incremental test from the lease is necessary but not sufficient. The submit side has the same wrong
premise: `_is_engine_hole` and `_count_prior_holes` (`app/services/eval_apply.py`) treat "row already has an eval" as
"this position was resolved by an earlier round" under `preserve_existing_evals=True`. With a full lease, two silent
paths stay open:

- **Defect 2 residual.** If the search of position P+1 fails (timeout) in the first round, row P resolves to None,
  `_is_engine_hole` sees the import-time entry eval in row P and returns False. No hole is counted, the game can
  stamp complete on Path A, the stale no-shift eval stays, and best move at P+1 stays NULL. Same outcome as today,
  only rarer.
- **Defect 1 residual.** In a multi-round game, a position that resolved in round 1 and fails in round 2 is not a
  hole (its eval is preserved), but round 2's `engine_result_map` has no pv for it. `_derive_atomic_sentinel_lines`
  reads the pv only from that map (never from the stored `game_positions.pv`), so a flaw whose node 0 sits there gets
  `[]` again, and the game stamps complete.

Both come down to one rule: under a full lease, every non-cached position is searched every round, so "not in this
submit" means "failed this round", never "omitted on purpose".

### Entry-eval readers (2026-12-02, code read and prod sample)

Every reader takes the eval from the entry row itself (row P, the first row of the span or the first `phase = 1` row) with no
provenance branch: `endgame_repository.py` and `canonical_slice_sql.py` (`array_agg(eval_cp ORDER BY ply)[1]`),
`stats_repository.py` (`middlegame_entry_subquery` / `_lateral`, documented as "eval AFTER that move"),
`scripts/benchmarks/sql.py` and `entry_eval.py`. Time-pressure metrics read clocks only and are not affected.
- `endgame_class` and `phase` on row P describe position P, the board BEFORE move P (`zobrist.py` classifies
  before the push). So the eval "at entry" in the strict sense is the eval of position P. That is what the entry
  pass writes into row P, and what the skip left there in affected games. In lichess-eval games and in correctly
  analysed engine games, row P holds the eval of position P+1, one move into the phase.
- The repair therefore moves affected games' entry rows from the eval of position P to the eval of position P+1.
  That matches the lichess and pre-July convention and the `stats_repository` docstring, but it is one move late
  for "eval at endgame entry".
- Size (prod, 6,000 recent engine games, spans grouped as the readers do): in unaffected games the
  conversion/parity/recovery bucket (threshold 100) differs between position P and position P+1 in 7.7% of 1,655
  spans. The noise floor is 1.9% (4,358 skipped spans, depth-15 entry eval against the 1M-node eval of the same
  position). Expect roughly 6% of affected endgame spans to change bucket after the repair. A user who blunders on
  the first endgame move drops out of "conversion"; an opponent blunder there moves the user into it. The
  middlegame-entry avg-eval pillar shifts by the same one move (not quantified).
- The benchmark consequence is wider than D4 states: the engine lane is 100% affected, so the endgame
  chapters (conversion, parity, recovery, entry-eval zones) shift with the repair, not only §5. All
  entry-eval-based chapters are regenerated after the benchmark repair.
- Entry-only games (no full pass yet) keep the no-shift eval, so a user's numbers still move slightly when a game
  gets its full pass. Unchanged by this phase.

## The Idea

**Forward fix, lease side:** the lease omits only cached opening positions (`opening_position_eval` with a usable
pv). It no longer omits positions because a previous row has an eval, on the first lease or on re-leases. Every
successful submit then carries a pv for every non-cached position, and entry rows are overwritten with the correct
post-move eval.

**Forward fix, submit side** (added in review, see "Review of the forward fix"):
1. *Resolved signal.* A stored eval in row k no longer proves that position k+1 was searched. Recommended signal:
   the position's own row carries a best move (row k+1 `best_move`), because one search yields the eval and the best
   move together and the entry pass never writes a best move. The lichess branch already works this way
   (`_is_lichess_best_move_hole`, `stored_best_move`). `_is_engine_hole` and `_count_prior_holes` must change
   together and stay mirror images, and the Path B' termination proof in `apply_completion_decision` has to be
   re-checked against the new signal (best move is written with COALESCE, so the hole count still only falls).
2. *Missing pv is a hole, not a sentinel.* `[]` is written only for a line that is truly un-walkable: no start
   board, a mate or game-over position, or a pv that is present but walks fewer than 2 nodes. A flaw whose node-0
   position is searchable but has no pv in this submit counts as a hole, so the game stays pending and is retried.

Edge cases to settle in CONTEXT.md, each with a test:
- The last row: its after-position is the terminal donor, which has no row and so no best move. An entry eval on
  the last row plus a failed terminal search cannot be told apart by the best-move signal.
- Path C (attempt cap reached): the game stamps with its holes. Decide what a still-missing node-0 pv becomes there
  (`[]` as today, or NULL), and accept that a stale entry eval can survive at this rate. Both must be countable.
- The local drain (`_full_drain_tick`, `preserve_existing_evals=False`) already counts these as holes; confirm no
  change is needed there.

**Backlog:** one operator script, in the style of `scripts/repair_short_lines.py` (`--db prod|benchmark`, resumable,
dry run, pilot, gates as named constants), run from the owner's box:
1. Search each skipped position at 1M nodes; write the post-move eval and best move.
2. Re-classify the affected games through `_classify_and_fill_oracle` (blob-preserving diff/upsert; it clears the Maia
   stamp, so the Maia backfill re-scores on its own).
3. Repair the node-0 pv of every flaw line without one, at any ply (lift Selector B's `DEDUP_MAX_PLY` limit).
4. Feed the affected lines to tier 4 (the Phase 252 feeder).
5. Retag (`scripts/retag_flaws.py`), prod and benchmark.

**Alternatives set aside:**
- *Fix the test, keep it incremental* (treat a position as resolved only when its own row has a best move, plus a
  precise re-lease set: positions near holes and node-0 positions of flaws without a pv). Cheaper per retry, but the
  re-lease set is fiddly and a mistake loses data silently again. Kept as the follow-up if D1's measured cost is
  material.
- *Tier-4 heals missing pvs* (write NULL instead of `[]`, let tier 4 search node 0). Covers defect 1 only and needs a
  worker protocol change for the remote fleet.
- *Full re-analysis* (reset `full_evals_completed_at` for every affected game). About a million games and weeks of
  fleet time for about one bad position per game.

## Settled Decisions (2026-12-02)

Owner decisions:
- **One seed for both defects** (owner, 2026-12-02): same root cause, same fix, same repair run.
- **D1, forward fix (owner accepted; amended 2026-12-02 after review, at the owner's request):** the lease skips
  only cached openings, AND the submit-side hole test stops trusting a stored eval as "resolved" and stops writing
  `[]` for a searchable position with no pv (see "Forward fix, submit side"). The requirement is locked: after the
  fix no path may stamp a game complete with an unsearched non-cached position or with a `[]` line on a searchable
  node-0 position, short of Path C. The mechanism (best move as the resolved signal) is the recommendation, to be
  confirmed in CONTEXT.md. Add a re-lease counter and compare the full-tier load before and after; if the extra cost
  is material, the incremental "fix the test" variant follows.
- **D2, backlog method (owner accepted):** the targeted repair script above, not a full re-analysis.
- **D3, scope (owner accepted):** prod and the benchmark engine lane; guests excluded (as Phase 252 D-13); lichess-eval
  games untouched.
- **D4, Phase 252 sequencing (owner, 2026-12-02):** the Phase 252 benchmark re-walk keeps running. Phase 252's §5
  refresh (plan 09) and its close wait until this phase's benchmark repair is done, so the zones are computed once,
  from corrected data.
- **D5, gates (owner accepted):** dry run and 1% pilot first; stop on write failures, row-count mismatches, DB load,
  and on repaired entry plies not regaining flaws at roughly the normal 14-15% rate. One-way repair, no undo log.
- **D6, entry-eval readers (owner, 2026-12-02):** accept the post-move reading. The repair overwrites affected entry
  rows with the eval of position P+1, as in lichess-eval and pre-July games; the readers are not changed in this
  phase. About 6% of affected endgame spans change their conversion/parity/recovery bucket (see "Entry-eval
  readers"); this is expected and goes into the changelog bullet. Reading the strict entry eval (row P-1 for
  post-move games) is captured separately as SEED-261202-e4n. All entry-eval-based benchmark chapters are
  regenerated after the benchmark repair, not only §5.

Defaults settled in the session (owner may override):
- Affected positions: engine-game rows **at any ply** with a NULL best move that are not the game's last row
  (amended 2026-12-02: the earlier "after ply 20" limit would have missed about 30% of the skipped middlegame-entry
  positions). Cached opening positions already carry a best move from the dedup fill, so they drop out on their own.
  Affected lines: `[]` lines whose node-0 row has no pv, excluding mate and game-end positions.
- Post-ship canaries (acceptance criteria, prod and benchmark queries on games completed after the deploy, checked
  again after a week): (a) NULL best move at entry+1 back to the pre-release rate (1 of 795); (b) zero `[]` lines
  whose node-0 row is searchable and has a NULL pv, outside Path C games; (c) the flaw rate at entry plies back to
  14-15%. The forward fix ships and passes these before the backlog repair starts, so the repair is not refilling a
  leaking bucket.
- Review: higher-effort independent review with named claims to attack (re-classifies and writes prod data).
- The entry pass itself is unchanged; its no-shift evals are intended, only the lease's reading of them was wrong.

## Open Questions

- **D1 cost:** how many full-tier leases are re-leases today? Answered by the re-lease counter (or a one-off log count)
  before the forward fix ships.
- **Exact sizes:** full-table counts of skipped positions and affected lines on prod and benchmark, from the script's
  dry run, split by ply <= 20 and after.
- **Failure rate under a full lease:** how often does a single position fail in a round that otherwise succeeds? It
  sets how many games the stricter hole test sends to a retry, and how many reach Path C. Count it together with the
  re-lease counter.
- **Drill items:** `drill_items` anchors on `(game_id, ply)` with no FK to `game_flaws` by design. A re-classify that
  removes a flaw at entry+1 leaves its drill row without a flaw. Confirm how the Train pool serves those, and count
  them in the dry run.

## Related

- `.planning/seeds/closed/SEED-076-drain-timeout-hole-hardening.md`: introduced the incremental lease; its follow-up
  260703-qgp fixed the opening-cache pv loss only.
- `.planning/seeds/closed/SEED-261202-e4n-strict-entry-eval-readers.md`: the reader change set aside in D6.
- `.planning/seeds/closed/SEED-261112-s4v-short-stored-engine-lines.md` and Phase 252: repair script, feeder, retag and gates
  to reuse; Phase 252 plan 09 (§5 refresh) waits on this (D4).
- Code: `app/routers/eval_remote.py` (`_lease_position_redundant`, `_build_lease_positions`, `_apply_atomic_submit`),
  `app/services/eval_apply.py` (`_write_flaw_pvs`, `_derive_atomic_sentinel_lines`, `_apply_full_eval_results`,
  `_is_engine_hole`), `app/services/eval_entry.py`, `scripts/repair_short_lines.py`, `scripts/retag_flaws.py`.
- Example game: prod 3410527 (flaws at plies 50 and 61 with `[]` lines; best move NULL at row 34 after the middlegame
  entry at ply 33).
