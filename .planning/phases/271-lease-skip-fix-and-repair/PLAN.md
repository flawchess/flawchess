# Phase 271 plan: lease skip fix and backlog repair

Written 2026-12-02 after a full read of the lease, submit and worker code and a first set of prod reads.
`CONTEXT.md` holds the locked decisions (D-01 to D-19) and the acceptance criteria; this file holds the order of
work, the design of the forward fix, and what the code read added. Status at the bottom is updated as work lands.

## 1. What the code read added

These are not in CONTEXT.md or the seed. F-1 and F-2 change the design of the fix.

- **F-1 The mirror-image rule is not enough for termination.** `apply_completion_decision` treats a round as
  charge-free when `failed < prior`. With the best move as the resolved signal, two cases make a row count as a
  prior hole in every round while it is never a failed hole, so `failed < prior` holds forever and a game with one
  permanently failing position never reaches Path C:
  - a cached opening position whose cache row has no best move (prod: 3,637 of 2,473,888 confirmed rows, 175 of
    them with a pv), because the dedup fill resolves the eval each round but never writes a best move;
  - a worker result with an eval and no best move (allowed by `AtomicSubmitEval`, expected to be very rare).
  Fix: progress is counted directly, not as a difference of two counts (section 3.2).
- **F-2 A pv hole cannot go through the progress test.** A missing node-0 pv (P-2) is not a persistent database
  state, so it cannot count as progress. It blocks the stamp and is always charged (section 3.3).
- **F-3 The worker needs no change.** It submits every leased position, with an all-None tuple for a failed one
  (after one retry at 15 s, 8 positions per cycle). No protocol change, no schema version bump. Games that are
  mid-flight at deploy time heal on their own: their skipped positions count as holes under the new test and the
  next lease is full.
- **F-4 The local drain needs no change.** `_full_drain_tick` searches every non-cached position each tick and
  passes `preserve_existing_evals=False`; it has no "already has an eval" skip. Settles that item of CONTEXT.
- **F-5 The lease is not exclusive for tier 3.** Tier-3 picks are a lottery with no lease row, so several workers
  can hold the same game at once. In the Caddy sample below 13 games drew 36 leases and 36 submits, mostly in
  groups of identical size within a second. Not in scope here, but it means lease counts cannot be read as rounds.
- **F-6 A line left NULL at Path C becomes `[]` on its own.** Tier 4 builds the walk from `game_positions.pv`, and
  a NULL node-0 pv ends in the all-sentinel branch, which stamps `[]`. So P-3 needs no new write path. To be
  confirmed by the AC-6 test before it is relied on.

Found while building the fix (2026-12-03):

- **F-7 The line pre-classification ignored stored evals (fixed in this phase).**
  `_derive_atomic_sentinel_lines` classified on the evals of the current submit alone. A position that
  failed in this round but was searched in an earlier one then looked un-analysed, the flaw next to it
  was not found there, and its lines were never examined, while the write (which keeps the stored eval)
  did create the flaw. Under the old code that was a third way to a lost line. The eval map now falls
  back to the stored row evals, as the write does (`_fall_back_to_stored_evals`). The AC-4 test found it.
- **F-8 A worker result has a pv exactly when it has a best move** (both come from the engine's pv), so
  P-7 (eval without best move) and "missing pv" are the same event in production.
- **F-9 A rare `[]` on a searchable line (fixed after the review, see 4a).** When one line of a flaw is a real
  sentinel and the worker's local hint did not blob the sibling line, `_assemble_one_line_blob` writes
  `[]` for the sibling although its node-0 pv exists. D-12 does not select it (the pv is there). Needs a
  per-line NULL in the blob map; left out of this fix, to be decided with the repair selection.
- **F-10 Not changed: lichess-eval and homogenized games keep the old `[]` rule** (claim 4). They can
  still lose a line when a position that already has a best move fails in a later round. Seed measured
  0.2 to 0.8% empty lines there.
- **F-11 Tests that seeded "an earlier round" as evals without best moves** were updated to seed the
  best move too, and the shared submit fixture now carries real pvs. Two golden write-path snapshots
  changed from `[]` to NULL lines for the same reason (a submit with no pv at all).

## 2. Proposals to confirm before any code

P-1 to P-4 are from CONTEXT.md, with what the code read adds. P-5 to P-7 are new.

| # | Proposal | Recommendation |
|---|----------|----------------|
| P-1 | Resolved signal: row k's eval proves that position k+1 was searched only when row k+1 has a best move | Confirm, with the F-1 change: one classifier function per row, used for the hole count and for progress, and a cached position counts as resolved by the dedup fill whatever its best move |
| P-2 | A missing pv on a searchable node 0 is a hole, `[]` only for a line that cannot be walked | Confirm, with F-2: pv holes block the stamp and are charged an attempt, they never make a round charge-free |
| P-3 | Path C keeps `[]` for a still-missing pv, and both leftovers are counted | Confirm. No new write: the line stays NULL at the stamp and tier 4 turns it into `[]` (F-6). The Path C log line gets the two counts; the lasting count is canary (a) and (b) on the database |
| P-4 | The last row keeps the eval-based signal | Confirm. The dry run counts games with an entry on their last row |
| P-5 | New: cached positions with no best move (F-1) | In the fix only make sure they cannot loop. Count the affected game rows in the dry run and decide then whether the repair searches them or the selection (D-11) and canary (a) exclude them |
| P-6 | New: how D-16 is measured (section 4) | No counter-only deploy. Three counters on `worker_heartbeats` ship with the fix; the "before" side is what can be read today |
| P-7 | New: an eval without a best move from the worker | The eval is written, the position still counts as a hole and is retried. Without this F-1 applies |

## 3. Forward fix (first integration point, D-15)

### 3.1 Lease side (D-02)

`_lease_position_redundant` keeps only the cache test and loses its `target_by_ply` argument. The lichess-eval
bypass and the empty-lease fallback in `_build_lease_positions` stay. Docstrings in both functions and the
`preserve_existing_evals` text in `_apply_full_eval_results` are rewritten: the flag now means "a position that
failed this round but was searched in an earlier one is not a hole", no longer "omitted on purpose".

### 3.2 Submit side, resolved signal (D-03, P-1, P-4, P-7)

One pure function classifies each non-terminal engine-game row k from this round's results and the row's stored
state. Position k+1 is "resolved now" when it is a dedup hit, or the terminal donor with an eval, or a worker
result with an eval and a best move. It was "resolved before" when row k has an eval and row k+1 has a stored best
move; for the last row, when row k has an eval (P-4).

| Status | Meaning | Counted as |
|--------|---------|------------|
| legit NULL | the move ends the game | nothing |
| resolved now, first time by a worker | no stored best move at k+1 before this round | progress |
| resolved now, again | already resolved before, or filled by the cache | nothing |
| not resolved now, resolved before | failed this round only | nothing (eval kept) |
| not resolved now, never resolved | includes an entry eval in row k with no best move at k+1 | hole |

`failed_ply_count` is the number of holes. `prior_failed_ply_count` passed on is `holes + progress`, so
`made_progress` is true exactly when a worker resolved a position for the first time. That writes a best move
(COALESCE, never cleared), so each row gives progress at most once. Charge-free rounds are bounded by the row
count and Path C is reached within `ply_count + MAX_EVAL_ATTEMPTS` submits (claim 3). `_is_engine_hole` and the
engine branch of `_count_prior_holes` are replaced by this function; the lichess and homogenized branches are not
touched (claim 4). The drain passes `preserve_existing_evals=False` and gets today's behaviour.

### 3.3 Submit side, pv holes (D-03, P-2, P-3)

`_derive_atomic_sentinel_lines` returns two sets. Sentinel lines as today, but only when there is no start board,
the node-0 board is game-over, or a pv is present and walks fewer than 2 nodes. A line whose node-0 board is
searchable and has no pv in this submit goes into the new pv-hole set and is left out of the blob map, so its
column stays NULL.

`apply_full_eval` gets `pv_hole_count`. The game is stamped on Path A only when holes and pv holes are both zero.
A round with pv holes makes progress only through 3.2, otherwise it is charged. At Path C the game is stamped with
the lines still NULL (F-6) and the report line carries the pv-hole count and the number of holes whose row holds a
stored eval (stale entry evals).

### 3.4 Counters (P-6, AC-8)

Three BIGINT columns on `worker_heartbeats`, one migration, written in the existing heartbeat upsert on the atomic
lane only: `atomic_submits`, `atomic_resubmits` (the game already had a stored best move on a non-cached row
before this submit) and `plies_resent` (submitted positions that were already resolved before the round). The
last one is the direct cost of the full re-lease, so the "is the full re-lease too expensive" question of D-02 is
answered by `plies_resent / plies_leased` after the fix, with no need for a matching number from before.

### 3.5 Tests

| AC | Test |
|----|------|
| AC-1 | `_build_lease_positions`: an entry eval in row P, entry+1 is in the first lease |
| AC-2 | re-lease after a partial round holds every non-cached position; existing cache-aware lease tests stay green |
| AC-3 | `apply_full_eval`: entry eval in row P, search of P+1 failed: one hole, no stamp |
| AC-4 | through `_apply_atomic_submit`: two rounds, a flaw's node 0 fails in round 2: game pending, line NULL, not `[]` |
| AC-5 | `[]` still written for a game-over node 0 and for a pv that walks fewer than 2 nodes |
| AC-6 | one permanently failing position reaches Path C within the cap; report counts; tier 4 then writes `[]` (F-6) |
| AC-7 | the D-17 ground-truth pipeline test over all orderings, serial and `-n auto` |
| claim 3 | new: a game with a cached opening without a best move plus one permanently failing position still reaches Path C (F-1), and the same with an eval-without-best-move result (P-7) |
| claim 4 | existing lichess and homogenized tests unchanged and green |

Each of AC-1, AC-3, AC-4 and AC-7 is proved by reverting its half of the fix and watching the test fail. The D-17
test also covers the entry pass running after the full pass; if that ordering turns out to overwrite a post-move
eval, it is a finding for this phase, not a test to weaken.

### 3.6 Canaries and close of the first integration

`bin/health_check.sh` canary section (D-18, AC-19) ships with the fix so the AC-9 numbers come from the same
queries: EXPLAIN ANALYZE on prod first, thresholds as named constants, WARN only, a seeded bad row on dev.

Then: independent review at higher effort against claims 1 to 5 (plus F-1 as an explicit attack on claim 3), every
finding fixed or recorded, changelog bullet, full pre-merge gate, squash-merge. The deploy is the owner's call.
After the deploy: AC-9 on release day and a week later, AC-8 "after" numbers from the counters.

## 4. D-16 baseline: what can be read today

Answer to "counter deploy, or `worker_heartbeats` and Sentry": neither gives the re-lease share.

- **Sentry: nothing.** Traces for `/api/eval/remote/` are sampled at 0, Path C is a log warning, and prod drops
  app INFO lines.
- **`worker_heartbeats`: load and hole rate, not rounds.** `plies_leased` and `holes_submitted` are atomic-lane
  only. Deltas over a window with completions from `games` give positions leased per completed game and holes per
  leased position. There is no per-submit or per-game record, so first leases and re-leases cannot be split.
- **`games.full_eval_attempts`: only rounds without progress.** A round that resolves anything is charge-free and
  leaves no trace.
- **Caddy access log: about 2 h 20 min of retention** (5 files of 50 MB), compressed response sizes, and tier-3
  collisions (F-5) that look the same as re-lease rounds.

Read on 2026-12-02 (queries and raw samples in `temp/phase-271/`):

| Measure | Value | Note |
|---------|-------|------|
| Games completed in the last 24 h | 2,222 (1,496 engine games) | |
| of these with `full_eval_attempts > 0` | 31 (1.4%); engine games 1 of 1,496 | lower bound on multi-round games |
| Heartbeat totals, all time | 48.26M positions leased, 8.79M holes (18.2%) | not a current rate, includes the weak-worker period before SEED-076 |
| Caddy, 19:35 to 21:54 UTC | 36 leases with work, 36 submits, 13 games completed | one import burst, 2.8 submits per game, mostly collisions |
| Fleet | 6 workers seen in 3 h, queue empty outside import bursts | |

Still to do for the "before" side: a second heartbeat sample at least a day after the first (T0 is saved per
worker), which gives positions leased per completed game and holes per leased position for the current fleet.
The share of multi-round games before the fix stays an estimate (seed: 14% of first-try games have an empty line,
37 to 49% of games with a charged attempt).

Canary values before the fix (prod, engine games completed in the 24 h before 2026-12-02 22:30 UTC,
via `CANARY_NOT_BEFORE='2026-01-01 00:00:00+00' bin/health_check.sh`):

| Canary | Value before the fix |
|--------|----------------------|
| (a) non-last rows without a best move | 1,751 of 83,809 (2.09%), 1,165 games, about 1.5 per game |
| (b) `[]` lines whose node-0 row has no pv | 2,428 of 14,776 flaw lines (16.4%) |
| (c) flaw at the middlegame entry ply | 42 of 1,104 games (3.8%); one ply before 98 (8.9%), one ply after 76 (6.9%) |

Query runtimes on prod (EXPLAIN ANALYZE): 1.3 s, 0.5 s, 0.5 s. Canary (c) covers every middlegame entry,
not only entries after ply 20, so its normal level is below the seed's 14 to 15%; the first week of
post-fix data sets the thresholds (D-18).

## 4a. Independent review of the forward fix (2026-12-03, AC-17 first half)

A fresh reviewer at high effort attacked claims 1 to 5 on commit b0916f0d9, with throwaway tests for every
break it claimed. Verdict: claims 3, 4 and 5 hold; claims 1 and 2 broken in edge cases, none a regression,
nothing a must-fix. Outcome per finding (fixes in commit 5b2eb2e84, each with a test that fails when the
fix is reverted):

| # | Finding | Outcome |
|---|---------|---------|
| 1.1 | Position 0 is never checked: an uncached start position whose search failed stamped on Path A | Fixed: `_classify_start_position`; `test_failed_start_position_is_a_hole` |
| 1.2 | A result with a best move and no eval turned a stale entry eval into "kept" on the next round | Fixed: such a result is treated as a failed search for plain engine games; `test_best_move_without_eval_does_not_mark_a_position_as_searched` |
| 1.3 | A gap in `game_positions` rows falls into the last-row branch | Not fixed, hypothetical. To count in the dry run (`max(ply) + 1 <> count(*)`) |
| 2.1 | A leased cached opening (unusable cached pv) that the worker failed: the write used the cached eval, the line pre-classification did not, so the flaw's pv hole went unseen | Fixed: the pre-classification applies the cache with the write's priority; `test_failed_cached_opening_with_unusable_pv_holds_the_game` |
| 2.2 | F-9 is live (sentinel on one line, sibling written `[]` although walkable) | Fixed after all: a line that comes out empty without being a sentinel leaves the whole flaw to tier 4; `test_unwalkable_line_gets_its_sentinel_and_the_sibling_line_survives` |
| 2.3 | The pv-hole rule ignored a node-0 pv stored by an earlier round: no data lost, but up to five wasted rounds and a Path C stamp | Fixed: such a line is left to tier 4 and does not hold the game; `test_node0_failing_with_a_stored_pv_does_not_hold_the_game` |
| 3 note | Racing submits with the same snapshot are all charge-free, so the bound is per round wave | Unchanged from before the fix, still finite. Recorded |
| b | Counters: the terminal donor is not in `plies_resent`; a failed position counts as resent; a tier-3 collision after a pending first submit counts as a resubmit; lichess-eval submits are in `atomic_submits` | Recorded. Read `plies_resent / plies_leased` as an upper bound on the cost of the full re-lease |
| c | Canaries: empty window prints no row; `at_cap` also catches Path A games at 4 attempts; late duplicate submits on a complete game can still be charged and re-stamp it | Comment corrected. The duplicate-submit behaviour predates the fix; recorded |
| d | Test blind spots: AC-5 asserted one line only; the fixture's ply 0 had no best move; no ordering compared a "kept" row with the truth; no final-position row | All four closed (AC-5 rewritten, fixture fixed, ordering `kept_rows_in_the_stamping_round`, final row added) |

Consequence of 2.2 and 2.3 for F-9 above: F-9 is fixed, not just recorded. The golden snapshot of scenario 1
changed because its fake now blobs both lines, as a worker does.

P-5 measured (prod, engine games completed in the 24 h before 2026-12-03 00:10 UTC): of 1,075 non-last
rows without a best move, 42 sit on a confirmed cache row that has no best move. All 42 have a cached pv,
across 8 distinct positions. That is the floor canary (a) keeps after the fix, about 0.05% of rows, well
under the provisional 0.5% threshold. The cached pv's first move is the missing best move, so the 175
cache rows with a pv and no best move can be repaired with one UPDATE; to decide with the repair.

## 5. Backlog repair (second integration point, after the canaries, D-14)

Not detailed further until the fix is live; the order is fixed by D-04 and D-07.

1. `scripts/repair_lease_skips.py` in the style of `repair_short_lines.py`: `--db prod|benchmark`, `--dry-run`,
   `--pilot`, `--resume`, gates as named constants, selections D-11 and D-12, guests and lichess-eval games
   excluded, the fresh-engine check with a control group as a mode (D-19).
2. Dry run on prod and benchmark (AC-10): positions, lines, games, orphaned drill rows, split by ply <= 20; also
   the P-4 count (entry on the last row) and the P-5 count (rows on cached positions without a best move).
3. Settle from the dry run: the run estimate, the drill-row question (how the Train pool serves a drill row
   without a `game_flaws` row), P-5.
4. Independent review against claims 6 to 9, gate, merge.
5. 1% pilot on prod with every D-07 gate and the D-19 check (AC-11, AC-20), then the prod run, then benchmark
   (the Phase 252 re-walk is not touched; its plan 09 waits), tier-4 feed, retags with reports committed before
   any re-run (AC-12 to AC-14).
6. Benchmark regeneration of every entry-eval-based chapter and §5 (AC-15), owner spot-check (AC-16), second
   changelog bullet, SUMMARY.md, STATE.md.

Where it runs (owner, 2026-12-03): the prod repair runs on the owner's faster Windows box under Git Bash, where
earlier repair scripts already ran. This machine (ai-slim) keeps the Phase 252 re-walk and the benchmark-DB part,
since that DB is local here. The script gets a shard option (`md5(id) % n`) so the prod run can also be split
across both boxes. The script and its wrappers must therefore run under Git Bash (no `setsid`, no Linux-only
tooling in the required path).

Run limits: prod `max_connections` 50 with operator connections under about 25, the 02:15 UTC reboot, home IP
rotation (keepalive and supervisor scripts from Phase 252).

## 6. Status

- 2026-12-02: plan written. Baseline T0 taken (section 4).
- 2026-12-02: owner confirmed P-1 to P-7 as recommended. Forward fix started.
- 2026-12-03: forward fix built (commit b0916f0d9 on the phase branch): lease, row classifier, pv holes,
  F-7, counters and migration, canary section, AC-1 to AC-7 tests. Each part proven by revert: lease
  (AC-1, AC-2, five D-17 orderings fail), resolved signal (AC-3, P-7 test, D-17 entry_then_entry_next_fails),
  pv-hole rule and stored-eval fallback (AC-4, AC-6, D-17 complementary_failures and terminal_then_rest).
  Owner authorised merge and deploy without confirmation (2026-12-03, before going offline). The backlog
  repair is NOT covered by that and waits for the canaries and the owner.
- 2026-12-03: independent review done, findings fixed (section 4a, commit 5b2eb2e84). Real-worker run on dev
  with real Stockfish on an overloaded machine (worker log and queries in `temp/phase-271/`): of 26 enqueued
  games 15 completed normally, with 0 `[]` lines among 152 flaws and 8 rows without a best move, all 8 on
  cache rows that have none (P-5); 4 reached the attempt cap, 0 `[]` lines among 56 flaws, 1 row without a
  best move beyond P-5. Full pre-merge gate green: 7,160 backend tests under `-n auto`, the touched files
  also serially (167), ty, ruff, nesting depth, frontend lint, build, tests and knip. Squash-merged to main.

- 2026-12-03: deployed. Release PR #536 (CI green), `bin/deploy.sh` finished about 23:56 UTC on 2026-12-02,
  prod on 2eaf895e, alembic head d5f7b9c1e486, site 200, containers up, forward-port pushed.
- 2026-12-03, 02:45 UTC, first canary reading (AC-9, release day). Only ONE engine game was analysed since
  the deploy (game 3439995, a 47-ply bot game, imported 01:31 UTC; nobody else imported overnight), so this
  is a smoke check, not a pass. Canary a: 0 of 47 non-last rows without a best move. Canary b: 0 of 42 flaw
  lines empty without a pv. Canary c: 1 game, flaw at the entry present. Counters: 11 atomic submits,
  0 resubmits, 0 plies resent, `full_eval_attempts` 0, so the game was stamped on its first round.
  Side observation (F-5, not new): the idle fleet leased this one game 11 times within 6 seconds and all 11
  submitted (Caddy log, 01:31:32 to 01:35:31 UTC). Each later submit overwrote evals, flaws and the
  completion stamps, so `full_evals_completed_at` shows the last submit (01:35:29), not the first (01:32:12).
  Harmless for correctness here, but it is 10 wasted analyses and it makes completion times read late.
- 2026-12-03, 07:50 UTC, second canary reading (AC-9, release day), games completed since the deploy: 221
  engine games. Canary a: 10 of 10,823 non-last rows without a best move, 0.09% (before the fix 2.09%).
  Canary b: 0 of 3,266 flaw lines empty without a pv (before 2,428 of 14,776). Canary c: 168 games with a
  middlegame entry, flaw before 27, at the entry 38, after 35 (before the fix 98 / 42 / 76 of 1,104).
  AC-8 counters: 304 atomic submits, 29 resubmits (9.5%), 965 plies resent; 3 of 221 games with
  `full_eval_attempts` > 0 (baseline 31 of 2,222), 1 at the attempt cap. The week-later reading and the
  threshold reset stay open.
- 2026-12-03: repair script written on branch `phase/271-backlog-repair` (`scripts/repair_lease_skips.py`,
  subcommands census, repair, check; 15 tests in `tests/scripts/test_repair_lease_skips.py`). Not reviewed
  yet (claims 6 to 9), not merged. Dry run done on prod and benchmark, nothing written (AC-10). Reports in
  `reports/lease-repair/`.
- 2026-12-04: canary b warned in the morning health check: 1 empty line without a node-0 pv among 39,098 flaw
  lines of the last 24 h (canary a 0.07%, canary c ok). Since the deploy: 2,667 engine games, 39,314 lines, this one
  line. It is the missed line of the flaw at ply 20 in game 3445188 (user 1692, one of 777 games imported at
  01:16 UTC): the row has a best move and no pv, the game is complete with `full_eval_attempts` 1. Cause: F-5. A
  second analysis of the game (tier-3 picks are not exclusive) was written over the completed game. Its evals made
  ply 20 a flaw, its own search of position 20 had failed, so Path B charged an attempt, but the game was already
  stamped and stayed complete; tier 4 wrote `[]` 17 minutes later. Reproduced on the dev DB with the same end
  state. Not a hole in the Phase 271 rules for a pending game. Which lane sent the late result (a remote worker
  or the in-process drain) cannot be told from the data: both leave this state, no per-submit log survives.
  Fix merged to `main` the same day (commit 726535b1a, full pre-merge gate, owner's go-ahead; not deployed):
  `apply_full_eval` discards a tier-3 result (no job id) for a game that is already done, checked under the
  per-game write lock, for both lanes; the atomic submit also exits early from its read snapshot. Independent
  review done (named claims); its findings: the in-process drain was unguarded (fixed by moving the check into
  `apply_full_eval`), the predicate test covered 4 of 8 states (now 8), and two residuals. (1) A submit with a
  job id was still applied over a completed game (a tier-1 job whose game a tier-3 worker finishes first; about
  25 tier-1 jobs a day), with the same possible damage: fixed in a follow-up commit on `main` the same day. A
  job-id result for a done game is discarded unless the job is active and was created after the game was
  completed (a requested re-analysis); on discard the job is completed, so it is not swept and analysed again.
  Second independent review done: the rule holds, its test gaps are closed, the Path A job stamp is now
  matched on the game too, and one case stays open on purpose (a job created after the game was completed,
  for example a stale Analyze click, is still applied on top): SEED-261204-d7q. (2) A game stamped at the
  attempt cap no longer gets healed by a late complete
  duplicate (the daily resweep still re-arms eval holes): accepted. The one damaged line is not in the repair
  worklist built on 2026-12-03.

### Dry run results (2026-12-03, AC-10)

Full census (read-only SQL over the whole work list):

| | prod | benchmark lane |
|---|---|---|
| games in scope (engine, non-guest, completed since 2026-07-03) | 729,015 | 84,422 |
| games with anything to repair | 465,418 (64%) | 72,840 (86%) |
| skipped positions (D-11) | 925,620 | 144,091 |
| ... at ply <= 20 | 167,558 | 24,775 |
| ... answered by the confirmed opening cache, no search (includes P-5) | 21,039 | 293 |
| open lines (`[]`) whose node 0 has no pv (D-12) | 969,022 | 10,883 |
| ... node 0 at ply <= 20 | 13,680 | 3 |
| ... node 0 scored as a mate (legitimately empty) | 138,980 | 122 |
| node-0 searches beyond the skipped positions | 629,458 | 53 |
| searches for the stored state | 1,534,039 | 143,851 |
| P-4: last played row is a phase or endgame-class entry | 23,542 (3.2%) | 2,876 (3.4%) |
| games with row gaps (review 1.3) | 0 | 0 |

Searched sample (random, real Stockfish at 1M nodes, 8 engines on a box at load 13, no writes):

| | prod, 1,000 games | benchmark lane, 500 games |
|---|---|---|
| searches per game (incl. lines of flaws the re-classify adds) | 2.14 | 1.93 |
| failed searches | 0 | 0 |
| flaws added / removed / severity changed | 198 / 35 / 14 | 120 / 17 / 7 |
| flaw share on repaired middlegame-entry rows (gate 10-20%, normal 14-15%) | 81 of 576, 14.1% | 53 of 423, 12.5% |
| `[]` lines handed to tier 4 | 1,034 | 53 |
| drill rows on a removed flaw | 0 | 0 |
| projected run on this box, 8 engines, contended | 6.7 days | 0.5 days |

Settled by the dry run:
- Run estimate: about 1.56M searches on prod (2.14 x 729,015), 163,000 on benchmark. More than the 1.2M
  working estimate because 40% of the searches are node-0 pvs of `[]` lines outside the skipped positions.
- Extrapolated flaw changes on prod: about 144,000 added, 25,000 removed, 10,000 severity changes.
- Drill rows: none orphaned in 1,000 games, so the Train pool question is small; the exact count comes
  from the pilot report (counter `drill_rows_orphaned`).
- P-5: handled in the script. A confirmed cache row answers the position without a search, its best move
  taken from the pv when the cache row has none.
- Row gaps (review 1.3): none in either database.
- P-4 (entry on the last played row, 3.2%): unchanged, the repair selects by missing best move and the
  terminal position has none. Recorded, not repaired.

Design points before the pilot (the inline feed was decided on 2026-12-03: the owner left the call to Claude, and
`--feed inline` stays the default for the reason given here):
- Step 4 deviates from D-04: the script NULLs a repaired `[]` line in the same transaction that writes its
  node-0 pv (`--feed inline`, the default), instead of the Phase 252 feeder. Reason: a `[]` line shows
  nothing today, so there is no visible line to protect while tier 4 rebuilds it, and no window in which a
  pv sits next to a `[]`. `--feed none` leaves the lines for a feeder pass (not built).
- The benchmark lane backend on port 8001 still runs the pre-fix code, so the benchmark repair must wait
  until it is restarted on the new code, or it refills.
- On a writing run the worker on the repair box is stopped first (engine capacity).

### Independent review of the repair script (2026-12-03, AC-17, claims 6 to 9)

A fresh reviewer at high effort attacked claims 6 to 9 and reproduced its findings in tests under
`temp/lease-repair/review/`. Verdict before the fixes: not ready for the pilot. Fixed in `fa97109eb`:

| # | Finding | Outcome |
|---|---------|---------|
| F1 (claims 8, 9) | The search of a skipped position fails, then a node-0 search of the same row succeeds: best move and pv are written without the eval on the row before, and D-11 can never find the stale eval again | Fixed: `plan_node0` leaves a row without a best move for a later pass (`node0_deferred`). Test `test_failed_skipped_search_blocks_the_node0_search_of_that_row` |
| F2 (claim 6) | Scope was checked only when the work list was frozen. The daily resweep clears the stamp of holed games mid-run; a stale list file is the other route | Fixed: the scope is part of every read and of the fingerprint under the write lock. Tests `test_out_of_scope_ids_in_the_list_are_never_written`, `test_game_leaving_the_scope_after_the_read_is_skipped` |
| F3 (D-12) | A mate-scored node 0 was treated as legitimately empty. The live code has no such rule (1,481 of 1,482 such lines on dev carry real blobs) | Fixed: searched like the others; tier 4 writes `[]` again where the pv walks fewer than 2 nodes. This adds the 138,980 prod lines of the first census to the work |
| F4 (claim 9) | The eval on row Q-1 is replaced whenever row Q has no best move; a correct eval there changes by engine noise | Counted in the census (`overwrite_non_entry`), see below. Every written value is a 1M-node eval of the right position |
| F5 (claim 8) | The cursor was not tied to its work list; `--feed none` left `[]` lines that D-12 could never select again | Fixed: the cursor names its list and a mismatch stops the run; `--feed` removed (inline feed decided) |
| F6 | Commit latency not an immediate gate; no gate on concurrently changed games; no lock timeout | Fixed: all three added |
| F7 | `concat_ws` drops NULLs, so cp 3 and mate 3 fingerprinted alike | Fixed |
| F8 | A game deleted between the fingerprint read and the UPDATE stops the run (fail-safe); a re-classify rewrites tactic columns of flaws with a NULL allowed line until the retag | Recorded; the retag is step 5 |

Mutation checks after the fixes: each of nine guards removed in turn (F1 deferral, scope fragment, stored
best-move guard, stored-pv guard, both `[]`-NULLing predicates, line state in the fingerprint, cursor digest,
cp/mate in the fingerprint) fails at least one test; 22 tests pass with the guards in.

Checked and found sound by the reviewer: the advisory lock key is the one the submit path and tier 4 take; evals
go through the same `evaluate_nodes_with_pv` and score conversion as the worker; one connection, no session open
during searches; `_classify_and_fill_oracle` with an empty engine map writes no pv and no blob.

Census and dry run repeated with the fixed script (2026-12-03, read-only, reports in `reports/lease-repair/`):

| | prod | benchmark lane |
|---|---|---|
| Games needing repair | 465,418 of 729,015 | 72,840 of 84,422 |
| Searches for the stored state | 1,640,089 | 143,854 |
| F4: skipped positions, not cached, behind a non-entry row that holds an eval | 362 | 0 |
| Dry run sample | 1,000 games | 500 games |
| Searches per game of the work list | 2.268 (about 1.65M) | 1.944 (about 164,000) |
| Failed searches | 0 | 0 |
| Flaws added / removed / severity changed | 192 / 39 / 12 | 124 / 15 / 8 |
| Flaw share on repaired middlegame-entry rows | 82 of 576 (14.2%) | 13.2% |
| `[]` lines handed to tier 4 | 1,200 | 55 |
| Drill rows on a removed flaw | 0 | 0 |
| Projected days on ai-slim (8 engines, contended) | 5.3 | 0.5 |
| Gates | all PASS | all PASS |

F4 settled: 362 of 904,581 searched skipped positions on prod (0.04%) and none on benchmark sit behind a row whose
eval may already be the right one. The repair replaces it with a fresh 1M-node eval of the same position, so the
change is engine noise on at most 362 rows. No code change.

Pre-merge gate on `fa97109eb` plus these notes: ruff, ty (app, tests, scripts, analysis), depth gate, 7,182 backend
tests under xdist, frontend lint, build, tests and knip, all green. The reviewer's scratch tests under
`temp/lease-repair/review/` are renamed to `.py.txt` so pytest does not collect them.

### 1% pilot on prod (2026-12-03, AC-11, AC-20)

First prod write, started by the owner's go-ahead, run on ai-slim with 8 engines (12:30 to 13:38 UTC). Work list
refrozen before the run (729,243 games); control snapshot of 2,000 untouched games taken first. Reports:
`repair-pilot-prod-all-20261203T1338Z.md`, `check-prod-all-20261203T1438Z.md`, `census-prod-all-20261203T1438Z.md`.

| | value |
|---|---|
| Games walked / written | 7,293 / 4,092 |
| Searches (skipped positions + node 0) | 7,794 + 6,582 = 14,376, 0 failed |
| Eval rows written / changed | 8,012 / 7,602 |
| Best moves / pvs written | 8,012 / 14,602 |
| Games re-classified | 3,916 |
| Flaws added / removed / severity changed | 1,394 / 178 / 101 |
| Flaw share on repaired middlegame-entry rows | 565 of 3,839 (14.7%) |
| `[]` lines handed to tier 4 | 7,367 |
| Drill rows on a removed flaw | 1 |
| Concurrently changed, row-count or classify mismatches, failed batches | 0 |
| Peak connections / commit latency ratio | 21 of 45 / 0.97 of 3 |
| Projected days for the rest on ai-slim | 4.6 |

Every D-07 gate passed. Census over the 7,293 pilot games afterwards: 0 skipped positions, 0 open lines without a
node-0 pv (221 P-4 games, not in scope of the repair). D-19 check: 300 repaired rows re-searched, median distance
to a fresh eval of the position after the move 8 cp, to the row's own position 21 cp; 0 of 2,000 control games
changed. Next: the full prod run from the cursor (7,293), planned for the Windows box.


### Full prod run (2026-12-04 to 2026-12-07, AC-12 in part)

Run on the Windows box with 28 engines, resumed from the pilot cursor (7,293) after each stop (tunnel drops, the
02:15 UTC reboot, one commit-latency STOP), in segments under `bin/supervise_lease_repair.sh`. The final segment
(2026-12-07, 05:02 to 05:59 UTC) reached the end of the 729,243-game work list with every gate PASS. Reports in
`reports/lease-repair/repair-full-prod-all-*.md`; the reports for cursor ranges 7,293-279,693, 314,493-482,493 and
519,693-632,893 were not copied, so the counter totals below cover only the segments with a report.

| | segments with a report (pilot included) |
|---|---|
| Games walked / written | 175,643 / 109,313 |
| Searches (skipped positions + node 0) | 217,800 + 201,592, 89 failed |
| Games re-classified | 106,176 |
| Flaws added / removed / severity changed | 36,288 / 4,578 / 2,123 |
| Repaired middlegame entries / flaws on them | 104,562 / 14,827 (14.2%) |
| `[]` lines handed to tier 4 | 221,763 |
| Drill rows on a removed flaw | 1 |
| Concurrently changed, row-count or classify mismatches | 0 |

STOP verdicts: `failed_batches` 1 in five segments (cause not in the reports; tunnel drops and the reboot fall in
that window) and `commit_latency` 3.47 of 3 in the segment ending 2026-12-07 01:35 UTC. Each was resumed from the
cursor; no segment shows a row-count or classify mismatch.

Census afterwards (2026-12-07 06:43 UTC, `census-prod-all-20261207T0643Z.md`, read-only, 33 min):

| | before (2026-12-03) | after |
|---|---|---|
| Games with anything to repair | 465,418 | 8 |
| Skipped positions (D-11) | 925,620 | 167 (39 answered by the cache) |
| Open lines whose node 0 has no pv (D-12) | 969,022 | 0 |
| Searches for the stored state | 1,640,089 | 128 |
| P-4 games (entry on the last row, out of scope) | 23,542 | 23,546 |

The 8 games are most likely the failed searches (89) and the one `node0_deferred` row; a residual pass over them
is open. Count columns: all 736,111 engine games completed since 2026-07-03 (counts present) match `game_flaws`
(2,145,448 mistakes and 3,241,295 blunders on both sides). Tier 4: 8,469 missed and 8,416 allowed lines NULL on
all of prod at 06:21 UTC (new games included), so the fleet has drained most of the 221k+ nulled lines.

The 8 games are all incident #25 games (chess.com `[SetUp "1"]` games from an impossible start position, users
11, 397 and 1179): the #25 cleanup left them stamped with no evals, flaws or counts on purpose, so their 167 rows
have no best move by design. No residual pass. Five of them were re-stamped on 2026-12-05 by that cleanup.

D-19 check after the run (2026-12-07, `check-prod-all-20261207T0930Z.md`): 2,000 control games, 0 changed; the
re-search half used the pilot's 8,012 logged rows (the full run's row log stays on the Windows box), median 8 cp to
the position after the move, 21 cp to the row's own position. PASS.

Tier 4 writes the tactic tags in the same transaction as each rebuilt blob, and the retag skips NULL lines, so the
prod retag does not wait for the drain (12,776 NULL lines on prod at 09:40 UTC, about 1,200 an hour).

### Benchmark run (started 2026-12-07, AC-13)

Benchmark DB migrated f3a7b9c1e259 -> d5f7b9c1e486 (`bin/benchmark_db.sh start`, small tables only) and the :8001
backend restarted with `bin/run_benchmark_backend.sh` on `main` (Maia loaded; blob leases and submits flowing,
so the Phase 252 re-walk continues). The work list frozen on 2026-12-03 was set aside
(`temp/lease-repair/benchmark-old-20261203/`) and refrozen: 84,422 games, the same as on 2026-12-03. Control
snapshot 1,086 games. Census before (`census-benchmark-lane-20261207T0926Z.md`): 72,840 games, 144,091 skipped
positions, 10,883 open lines, 143,854 searches. Repair running on ai-slim with 8 engines next to the fleet worker,
about 3.5 searches/s, about a day. Log in `temp/lease-repair/repair-benchmark-full-*.log`.

Prod retag (AC-14) started 2026-12-07 11:47 UTC on ai-slim (`retag_flaws.py --db prod --workers 6 --throttle-ms 50`,
log `temp/lease-repair/retag-prod-*.log`, about 6.5 s per 2,000-flaw page, so about 7.5 h for 8.37M flaws). The
ai-slim fleet worker is stopped for the retag and the benchmark repair (owner, 2026-12-07); restart it when both end.

Prod retag finished 2026-12-07 19:49 UTC (8 h 2 min): 8,378,932 flaws, 698 changed, 319 of them MATE tags now
suppressed (`reports/retag/retag-2026-12-07.md`). Known residual: the retag writes tags by primary key without
re-checking the blob it read, so a line tier 4 rebuilds while its page is in flight (a few seconds) can keep tags
derived from the old state. Expected count a handful of rows; not measured.

Benchmark run finished 2026-12-07 19:28 UTC (`repair-full-benchmark-lane-20261207T1928Z.md`, every gate PASS):
84,422 games walked, 72,840 written, 143,798 + 16,787 searches (1 failed), 23,053 flaws added, 2,865 removed,
1,357 severity changed, entry flaw share 14.0%, 7,986 lines handed to tier 4, 0 drill rows orphaned. The failed
search left 1 position; a residual pass on a refrozen list (`...T1937Z.md`) wrote it, the census afterwards
(`census-benchmark-lane-20261207T1931Z.md` before the pass) shows 0 open lines and 1 position, now 0. D-19 check
PASS (`check-benchmark-lane-*.md`: 1,086 control games, 0 changed; median 6 cp to the position after the move,
18 cp to the row's own position). Count columns match `game_flaws` on all 209,756 benchmark engine games completed
since 2026-07-03. Benchmark retag started 19:49 UTC with 12 workers (about 5.6M flaws).

Decision (owner, 2026-12-07): the benchmark regeneration (AC-15) waits for the Phase 252 benchmark re-walk to
finish; then the whole report is regenerated once (entry-eval chapters, tactic chapters and §5 together), not
the entry-eval chapters now and the rest later.
