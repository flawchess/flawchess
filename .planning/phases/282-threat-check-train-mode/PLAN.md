# Phase 282 plan and progress log

Working mode: autonomous (see `CONTEXT.md`, "Working mode"). Nothing is asked along the way; every
decision that `CONTEXT.md` does not settle goes into `UAT.md` under "Decisions and questions for the
owner", numbered. The close stops at the owner spot-check: no merge, no deploy, no prod writes.

A later session continues from this file: read "Progress log" bottom-up, then the next unchecked step.

## Steps (order of work from CONTEXT.md)

1. [x] **Rules version and reports** (D-11 to D-14, AC-1 to AC-3), done 2026-12-11
   - [x] Migration A `c2e4a6b8d0f1` (applied on dev): `rules_version`, `threat_check_reports`;
         test `tests/test_phase_282_rules_version_migration.py`
   - [x] `THREAT_RULES_VERSION` + `tests/services/test_threat_rules_version.py` (proven: fails on an
         unbumped change of `THREAT_ES_DROP` and of a `GraderRules` default)
   - [x] Version filter, stale prepared session dropped at Start and by the prep task, prep deletes
         unserved older windows: `tests/routers/test_threat_check_rules_version.py`
         (mutation-checked: filter and drop each reverted, one test fails each)
   - [x] Report endpoint + solution carries the own report: same test file
   - [x] Report button `ThreatCheckReport.tsx` + 5 tests in `ThreatCheckSolution.test.tsx`
   - [x] `scripts/threat_check/triage_reports.py` + `tests/routers/test_threat_check_triage.py`
   - Left for later steps: the landing-load drop of a stale prepared session rides on D-18 (step 7);
     the real triage run on dev after the UAT's reports (step 8); guest purge must delete
     `threat_check_sessions` once guests are allowed (step 6, `guest_cleanup_service.py`);
     `docs/dev-tooling.md` entries for `triage_reports.py` and `fill_pool.py` (step 7)
2. [ ] **Rule round 5** (D-10, AC-4): G1 to G3 as switches, measured against labels, sheet of changed
       keys with Claude's labels as the proposal, rules on, version 2
3. [ ] **Search outside the transaction and carried-over fixes** (D-22 to D-25, AC-10, AC-15)
4. [ ] **Migration B and backend integration** (D-15, D-16, D-19, D-20, AC-5 to AC-7): size, session
       day and expiry, resize, streak, reminder, progress and pending counts
5. [ ] **Leaderboards and medals** (D-05, D-28, AC-8)
6. [ ] **The page** (D-21, D-26, D-27, AC-9, AC-13, AC-14): live card, stepper for both modes, launch
       notice, tab and beta gate removal, guests, level step
7. [ ] **Supply** (D-17, D-18, AC-11, AC-12): prod measurement, `fill_pool.py`, landing-load
       preparation, Score % measurement
8. [ ] **Close**: browser UAT (AC-14, AC-16), independent review with named claims, `SUMMARY.md`,
       `STATE.md`, `ROADMAP.md`, changelog, full gate. Stop at the owner spot-check.

## Decisions taken along the way

Mirrored in `UAT.md` (numbered there as Q-n). Short form here so the code can cite them.

See `UAT.md` Q-1 to Q-7 (step 1).

## Progress log

- 2026-12-11, session 1: read CONTEXT, 273 SUMMARY, the seed's Phase 2 section, 251 CONTEXT and the
  threat-check backend. Plan written. Starting step 1.
- 2026-12-11, session 1: step 1 done in three commits (backend, report button, triage script). Test
  helpers of the threat-check API tests now live in `tests/threat_check_api.py` (plain helpers) and
  `tests/routers/conftest.py` (fixtures `clock`, `scheduled`, `ctx`; a module opts into `scheduled`
  with `pytestmark = pytest.mark.usefixtures("scheduled")`). Next: step 2, rule round 5.
