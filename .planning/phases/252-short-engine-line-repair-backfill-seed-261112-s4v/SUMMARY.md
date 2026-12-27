---
phase: 252-short-engine-line-repair-backfill-seed-261112-s4v
seed: SEED-261112-s4v
status: done (closed 2026-12-09)
---

# Phase 252 Summary: short engine line repair backfill

## What shipped

Stockfish lines stored before the 2026-11-12 fix were often cut to 1-2 plies (27% of stored lines on prod), so
tactic tags, puzzle solutions and the facepalm rule read truncated lines (DATA-GAPS #18). The forward fix shipped as
quick tasks before this phase (releases #471 to #473). This phase built the repair tooling, shipped it in release
#474 (plan 05), and repaired both databases:

- **Prod**: short `game_positions.pv` rows re-searched (plan 06), every affected flaw line blob NULLed and rebuilt
  by the tier-4 fleet (plan 07), opening lines given their node-0 second-best move (plan 10, D-16), then a full
  retag (plan 07).
- **Benchmark**: the classical and rapid lane tranches got the same line repair, re-walk and node-0 check (plans
  07, 08, 10), a full retag, and the §5 tactic zones plus `app/services/tactic_delta_zones.py` were refit on the
  repaired data (plan 09).

Tooling: `scripts/repair_short_lines.py` (`repair`, `feed` with `--pass short|node0`, `measure-flips`, `status`),
the per-line tier-4 lease/submit and the blob-only server-pool tick (plans 01 to 04), and the operator wrappers
`temp/line-repair/tunnel_keepalive.sh` and `feed_supervisor.sh` (gitignored; documented in memory).

## Acceptance criteria

`252-CONTEXT.md` predates the current workflow and has decisions (D-01 to D-16) but no numbered acceptance
criteria. At the close the owner chose an adapted close (2026-12-09): criteria derived from the ROADMAP goal, each
with its evidence. All pass.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | A 1% pilot measured throughput before the prod run | pass | `reports/line-repair/repair-prod-all-pilot-20261112T2207Z.md`: 10,564 games, 30,652 lines, 0 still short, 0 failed, projected 6.87 days against a 10-day gate (252-06) |
| 2 | Prod short `game_positions.pv` rows re-searched | pass | 1,056,391 non-guest work-list games repaired 2026-11-12 to 2026-11-18; selector A over all 12,747,771 flaw-line start rows afterwards: 5,946 (0.047%) still under 3 plies, from about 28% before; residual pass left 25 rows the engine could not extend, the rest end the game legitimately (252-06, `repair-prod-residual-pass-20261118T2218Z.md`) |
| 3 | Prod affected flaw line blobs re-walked through tier 4 | pass | `reports/line-repair/feed-prod-all-full-20261201T0430Z.md`: 899,825 games, 2,220,055 missed + 1,801,808 allowed lines rebuilt, 0 in flight, eval_changed 0, gates PASS; 1-element missed blobs 15.8% to 0.53% (prod MCP, 1% sample, 252-07); daily canary d reads 0.16% |
| 4 | Prod opening lines carry their node-0 second move (D-16) | pass | node-0 gap missed 4.5% to 0.001% (18 / 1,654,008), allowed 4.0% to 0.14% (2,133 / 1,516,877, the single-legal-move floor), 0 lines left NULL (252-10, `feed-prod-all-node0-full-20261202T0621Z.md`) |
| 5 | Prod tactic tags re-derived | pass | `reports/retag/retag-2026-12-02-prod.md`: 8,173,245 flaws examined, 340,479 changed, EXIT_RETAG=0 (252-07) |
| 6 | Evals untouched (D-05) | pass | every feed report: prod eval_changed 0; benchmark `eval_change_share` 0.00126 against the 0.005 gate (fingerprint of eval or flaw set, which also moves with concurrent analysis) |
| 7 | Benchmark classical and rapid lane repaired and re-walked | pass | `repair-benchmark-lane-full-20261116T0246Z.md` (line repair 2026-11-14 to 2026-11-16); `feed-benchmark-lane-full-20261208T1655Z.md`: 124,823 games, 574,571 lines, 0 pending, gates PASS; node-0 dry run selected 0 lines (`feed-benchmark-lane-node0-dryrun-20261209T1818Z.md`); lane status 99.9% with blobs done (252-08, 252-10) |
| 8 | Benchmark retagged | pass | full retag 2026-12-07 from `main` after `1dcb752ef`: 5,638,552 flaws examined, 105,329 changed (`temp/lease-repair/retag-2026-12-07-benchmark.md`, 252-08) |
| 9 | §5 tactic zones re-run, `tactic_delta_zones.py` refit with the owner's sign-off | pass | chapter5 fast path on snapshot 2026-12-09T18:29Z; owner: "option 1, accept the small flaw/tempo drift"; `derive_tactic_bands.py --check`: OK; `tests/services/test_tactic_delta_zones.py` 16 passed; tactic comparison payload for user 28 on the dev DB carries the 9 new bands in every TC (`temp/close-252/uat_tactic_payload.py`) (252-09) |
| 10 | Owner spot-check of the repaired tags | pass | 12 prod missed-side tags of user 28 from games analysed before the fix (fork, hanging piece, pin, skewer, discovered attack, mate, deflection, discovered check, promotion), opened on the analysis board by the owner: "the tags look right" (2026-12-09) |

## Phase close checks (2026-12-09)

- **Run the real thing**: the change users see in this close is the refit tactic bands in Library Stats; the
  payload check above exercises the service the Stats tab calls. No frontend code changed. The browser leg stayed
  logged out (no seed credentials), not needed for a payload-only change.
- **Independent review**: a fresh reviewer agent on the plan 09 commit `b5f5cea8e`, seven named claims (registry
  vs JSON quartiles, has_zone set, test pins, diff-gate values, report numbers and sentences, flaw registry
  untouched, changelog): all hold, no blockers; four nits fixed in `28c743e74` (252-09-SUMMARY). Earlier code was
  reviewed when it merged (plan 05 for plans 01 to 04, plan 10 Task 1 by its own named-claim review).
- **Pre-merge gate** on `main` at `b5f5cea8e`, every command exit 0: ruff format, ruff check, ty (app/tests/
  scripts and analysis), nesting depth, `pytest -n auto -x` 7,657 passed / 8 skipped, frontend lint, build,
  7,398 tests, knip (`temp/close-252/gate.log`). `28c743e74` after it changes report, changelog and summary text
  only.
- **Data canary**: no new column. The repair's canary is d (short lines among lines that can be longer), added by
  Phase 272.
- **Changelog**: Phase 252 bullets under `[v2.30]` (the repair, release #474) and `[Unreleased]` (the refit tactic
  ranges).
- **No squash-merge**: the phase ran on `main` after plan 05; there is no phase branch.

## Deviations from CONTEXT

- **No numbered acceptance criteria** in CONTEXT (GSD-era phase); the criteria above are derived from the goal,
  owner's choice at the close.
- **D-09 order relaxed** (owner, 2026-12-01): the benchmark feed started alongside the prod node-0 pass; it stalled
  because the fleet only falls back to :8001 when prod is idle, and was relaunched after the prod passes (252-08).
- **D-14 order for the benchmark retag**: it ran on 2026-12-07, right after the SEED-261202-k8r benchmark repair,
  before the benchmark re-walk drained and before the node-0 check. It stands: the node-0 pass found nothing, and
  tier 4 tags each rebuilt line on write (252-08).
- **Diff gate partly red**: the flaw and tempo x phase blocks of `test_chapter5_diff.py` drift while the bullet
  tranche fills; tactic blocks, viable set and cohorts pass. Accepted by the owner (252-09).
- **Prod full repair reports missing** for the Windows-box segments (cursor ranges noted in 252-06 and DATA-GAPS
  #18); the after-state was measured on prod instead (criterion 2).

## What was learned

- The lines were short from the first day `pv` storage shipped, so there was never a healthy baseline to regress
  from. This is why Phase 272 made a fill-rate canary mandatory for every pipeline-written column.
- A repair through the shared fleet only goes as fast as the fleet's idle time: the benchmark feed drained 7 games
  in 6 h while the prod node-0 pass held the fleet, then 226 games/h in its pilot and 808 games/h over the full run
  (252-08).
- Long operator runs over an SSH tunnel need a keepalive loop and a relaunch-from-state supervisor; the owner's
  home IP rotates (252-10).
- Repairing data changes the benchmark zones: the retag (with the mate-tag fixes of DATA-GAPS #19 and #21) nearly
  doubled the allowed-mate count per user, and the allowed-mate band went from ±5.55 to ±9.70 (252-09).
- A phase that spans five weeks of operator runs outlives its planning format; its record lived in the plan
  summaries and DATA-GAPS, which is what made this close possible.

## Deferred

- **Flaw-zone refresh** (done 2026-12-27, see 252-11-SUMMARY.md) once the benchmark bullet tranche is complete: under rule B every bullet flaw band would
  widen (by up to 0.10 per 100 moves), blitz, rapid and classical stay within 0.03, and low_clock x middlegame is
  viable again but band-less. Then regenerate the diff gate.
- **Entry-eval chapters** (§2.1, §3) of the benchmark report, after the DATA-GAPS #20 repair: a Phase 271 item.
- **Deploy**: the refit tactic registry reaches users with the next release (owner's call).
- **The 25 prod rows** the engine could not extend (residual pass) stay as they are.
