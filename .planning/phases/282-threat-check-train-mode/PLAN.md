# Phase 282 plan and progress log

Working mode: autonomous (see `CONTEXT.md`, "Working mode"). Nothing is asked along the way; every
decision that `CONTEXT.md` does not settle goes into `UAT.md` under "Decisions and questions for the
owner", numbered. The close stops at the owner spot-check: no merge, no deploy, no prod writes.

A later session continues from this file: read "Progress log" bottom-up, then the next unchecked step.

## Steps (order of work from CONTEXT.md)

1. [ ] **Rules version and reports** (D-11 to D-14, AC-1 to AC-3)
   - [ ] Migration A: `threat_check_windows.rules_version` (SMALLINT NOT NULL DEFAULT 1),
         `threat_check_reports`
   - [ ] `THREAT_RULES_VERSION` constant + fingerprint test
   - [ ] Version filter on own and pool reads; stale prepared session dropped at Start and on the
         landing; prep deletes unserved older windows
   - [ ] `POST /threat-check/sessions/{id}/windows/{position}/reports` + schema + tests
   - [ ] Report button on the solution (frontend) + component test
   - [ ] `scripts/threat_check/triage_reports.py` + test with a stub grader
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

(none yet)

## Progress log

- 2026-12-11, session 1: read CONTEXT, 273 SUMMARY, the seed's Phase 2 section, 251 CONTEXT and the
  threat-check backend. Plan written. Starting step 1.
