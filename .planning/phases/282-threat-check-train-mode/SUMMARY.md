# Phase 282 Summary: Threat Check as a Train mode

Branch `phase/282-threat-check-train-mode`, closed up to the owner spot-check on 2026-12-12 (not merged).
Decisions D-01 to D-28 and AC-1 to AC-17 in `CONTEXT.md`; the decisions taken inside the phase and the
owner legs in `UAT.md` (Q-1 to Q-64, L-1 to L-5); the step log in `PLAN.md`.

## What shipped

- **Rules version and reports** (D-11 to D-14). Every window carries `rules_version`
  (`THREAT_RULES_VERSION = 2`); own and pool reads skip older windows, a prepared session holding one is
  dropped and prepared again, unserved older windows are deleted. A fingerprint test fails on any rule
  constant changed without a bump. A "Disagree?" button on the solution stores a report (three reasons,
  optional comment, the key's rules version) in `threat_check_reports`. `scripts/threat_check/
  triage_reports.py` regrades the reported positions under the current rules and writes a
  rule-candidates sheet. Migration A `c2e4a6b8d0f1`.
- **Rule round 5** (D-10). G1 a colour-symmetric move order in the material search, G2 a capped deeper
  confirmation marks the verdict incomplete, G3 only the fastest mate is the key. Switched on in the
  registry on Claude's labels (`reports/threat-check/rule-candidates-2026-12-11-round5.md`), recordings
  and the fixture made again.
- **Search outside the transaction** (D-22): an answer is claimed, the transaction ends, the arrow's
  own line is searched with no connection and no lock, the grade is written under the lock again. Plus
  the carried-over fixes: a gone game's window is replaced at Start (D-25), a reload shows the solution
  of the window that just ended (D-23), expected threat-arrow errors stay out of Sentry (D-24).
- **A Train mode** (D-15, D-16, D-19, D-20; migration B `e4a6c8d0f2b3`). Size 0 to 18 in steps of 3
  (default 6), one session per local day with its expiry, resize by the 251 D-06 rules, reminder and nav
  badge over three modes, launch notice.
- **One finished mode completes the day** (D-30, late owner decision 2026-12-14): the streak's day rule
  is now "any one mode done" for all three modes, replacing 251 D-02 / D-19. The nav badge and the mode
  cards' count badges keep their counts and turn grey once the day counts; the reminder stops after the
  first finished session; the streak explainer and the Threat Check launch notice say so.
- **Leaderboards and medals** (D-05, D-28): Threat Check Points and Score % (qualifies at 18
  sequences), weekly standings and medals under their own keys, a three-way mode switch on the card.
- **The page** (D-21, D-26, D-27): for everyone, guests included (pool windows only, on no board); a
  live third mode card with Spike; a shared rules stepper before the first session of both drills
  (Bruno's four texts moved there) and behind "Rules, step by step" on both cards; the drill on its own
  route `/train/threat-check` without a tab; hand-offs between all three score screens; no Threats tab.
- **Supply** (D-17, D-18): prod measured (`reports/threat-check/supply-2026-12-12.md`), a 20-cell grid of
  60 windows each, `scripts/threat_check/fill_pool.py` (dry run by default) to fill it from the operator's
  machine, a first session prepared when the Train landing opens, and a "being prepared" screen that
  starts the session by itself.
- **Score % gaming measured** (`scripts/threat_check/score_gaming.py`,
  `reports/threat-check/score-gaming-2026-12-12.md`).

## Acceptance criteria

| AC | Status | Evidence |
|---|---|---|
| AC-1 Rules version | pass | `tests/services/test_threat_rules_version.py` (fails on an unbumped change of `THREAT_ES_DROP` and of a `GraderRules` default); `tests/routers/test_threat_check_rules_version.py` (version filter, stale prepared session dropped at Start and by the prep task, open session keeps its key, served points unchanged; filter and drop each mutation-proven); `tests/test_phase_282_rules_version_migration.py` |
| AC-2 Report | pass | `tests/routers/test_threat_check_rules_version.py::test_a_reached_question_can_be_reported_once_its_window_ended` and the refusal tests next to it (before the end, another user's window, unknown reason), `test_a_nul_character_in_a_comment_is_dropped` (review fix); `ThreatCheckSolution.test.tsx` "ThreatCheckSolution report" (6 tests, incl. the dialog staying open while sending) |
| AC-3 Triage | pass | `tests/routers/test_threat_check_triage.py` (stub grader: `not_a_threat` whose move left the key and `answer_should_count` whose arrow scores now are fixed, the rest on the sheet; review fixes `test_a_window_of_the_current_rules_is_never_fixed`, `test_a_smaller_threat_arrow_now_in_the_full_key_is_fixed`). Dev run after the UAT's report: `uv run python scripts/threat_check/triage_reports.py --db dev` printed "1 reports on 1 questions; fixed 0, still open 1, not regraded 0" (`temp/threat-check/triage-dev-2026-12-12.md`) |
| AC-4 Rule round 5 | pass (owner label open: L-1) | `measure_rules.py --mirror` re-run at the close: "Recorded questions, registry: 0 of 1742 differ with colours swapped", "Fixture entries, registry: 0 of 74 differ" (without G1: 115 of 1,742 and 6 of 74). The cap hit is surfaced (G2) and handled by the stated rule; next to a mate only the fastest mate is the key (G3). Tests in `tests/services/test_threat_grader.py`, each rule proven by reverting it (order tie-break off: 98 fail; exchange tie-break off: 1; mate tier off: 12; cap not surfaced: 2). Measurement against the labels in the sheet's header: no owner label changes, keys equal to the owner's 16/24 and 6/7 before and after |
| AC-5 Size and resize | pass | `tests/routers/test_threat_check_train_mode.py` (opens with the stored size, cut and topped up as it opens, the five 251 D-06 cases, size 0 closes, a finished session never reopens; review additions for size 0 and back, Q-59); `tests/routers/test_train_threat_check_mode.py` (0 to 18 step 3, default 6, all three at 0 refused by API and table); `tests/test_phase_282_train_mode_migration.py` (existing rows read 6, 8 rejected rows, up and down) |
| AC-6 Streak (D-30) | pass | `tests/services/test_train_scheduler.py::test_day_is_complete_when_any_mode_is_done` (all 8 combinations); `tests/repositories/test_train_three_mode_streak.py` (each mode alone credits, later finishes add nothing, after midnight once, late completion of a missed day, lazy walk, one-day read incl. a leftover session at size 0, launch day ignored); `tests/repositories/test_train_two_mode_streak.py` (puzzles credit then blunder check adds nothing, off-day credit from one mode); `tests/services/test_train_reminder_service.py::test_reminder_skipped_when_puzzles_done_bc_pending`, `::test_reminder_skipped_when_only_threat_check_is_done`. With the old rule put back in `day_is_complete`, 35 of these tests fail; restored, all pass |
| AC-7 Session day and expiry | pass | `tests/routers/test_threat_check_train_mode.py::test_an_unfinished_session_expires_and_only_unseen_windows_come_back`, `test_a_sparse_schedule_keeps_the_session_until_the_next_session_day`, review fix `test_a_question_left_on_the_clock_is_a_timeout_when_its_day_closes` |
| AC-8 Leaderboards and medals | pass | `tests/services/test_train_leaderboard.py`, `tests/repositories/test_train_leaderboard_repository.py`, `tests/repositories/test_train_medals_finalization.py`, `tests/routers/test_train_leaderboard.py` (two keys, Score % at 18, guests and opted-out hidden, standings and medals, tally per mode; four rules proven by reverting); `TrainLeaderboardCard.test.tsx` "three-way mode switch" (6). Browser: the third mode on the leaderboard (screenshots in `temp/threat-check-uat/282/`), one Threat Check medal claimed in the dialog |
| AC-9 Launch for everyone | pass | `fbb81652d`: API tests for a user without the beta flag and a guest (start, play, finish; guest gets pool windows only and is on no board; `position-threats` still refuses a non-beta user); `Train.threatCheck.test.tsx` (Start for a registered user and a guest, level step once). Browser: the guest flow at 475x663 (level step, Spike's rules, 3 pool windows, end screen) |
| AC-10 No connection during the search | pass | `tests/routers/test_threat_check_search_outside_tx.py` (pool `checkedout()` 0 and the trainer lock free during a slow stub search; a grading cut between claim and write is graded on the next read; a reload during the search grades once; review fix: a search that raises grades from the stored key); the 273 overtaking test still passes |
| AC-11 Supply | pass (prod fill: L-3) | `reports/threat-check/supply-2026-12-12.md` (prod: 2,305,567 candidates, no cell short, thinnest cell 47 times the target; grid 20 x 100 Elo, target 60, slider maximum 18). Dev fill: 303 windows (`temp/threat-check/fill-pool-dev-2026-12-12.log`); afterwards every level 600 to 2600 draws 18 windows (`temp/threat-check/ac11-dev-levels-2026-12-12.md`; outside 1100 to 1800 the windows come from outside the band because dev only has those cells, Q-51). Landing preparation: `tests/routers/test_threat_check_landing_prep.py` (12, through the new prepare request). Scripts: `tests/routers/test_threat_check_fill_pool.py` (26), `tests/services/test_threat_check_measurements.py` (19) |
| AC-12 Score % gaming | measured, owner verdict open (L-4) | `reports/threat-check/score-gaming-2026-12-12.md`, re-run at the close after the D11 fixes: see "AC-12 numbers" below |
| AC-13 Rules stepper | pass (owner copy review: L-2) | `TrainRulesStepper.test.tsx` (10, incl. the board size per viewport height), `ThreatCheckTab.test.tsx` (Spike's rules before a first session, once; not on a resume), `TrainModeSettings` tests (opens again from both cards), `BlunderCheckTab` tests (Bruno's four texts, no intro in the host bubble). Browser: stepper and dialog at all six sizes after the two layout fixes (`09d9d7c7f`, `e08cf585c`) |
| AC-14 The page | pass | Browser UAT in headless Chrome (driver `temp/threat-check-uat/282/cdp.mjs`, scenarios `s01` to `s36`, screenshots `01` to `63`, `evidence.log`): three mode cards, Threat Check's row pending / in progress / done / off, slider minimum as the last mode on, launch notice for an existing user and not for a new one or a guest, nav badge, hand-offs, no Threats tab, the leaderboard's third mode; every screen at 375x553, 375x647, 475x663, 704x845, 933x617, 1280x800 with no horizontal overflow. `docs/mobile-foldable-layout.md` has the Phase 282 entry. D-30 badge colours: `App.test.tsx` "badge is red while the day is open and grey once one mode completes it" (fails with the wiring reverted), `TrainModeLauncherRow.test.tsx` (3 modes); browser on dev user 28 at dev clock +2 d: before, nav badge 29 red (`temp/282-uat-d30/01-desktop-day-open-red.jpg`); after one completed puzzle session, nav 23 grey, Blunder Check 12 and Threat Check 11 grey, flame 1 with one freeze (`02-desktop-day-complete-grey.jpg`); bottom-bar badge at 375x647 grey, `data-state=done`. User 28's row restored from a snapshot afterwards |
| AC-15 Carried-over fixes | pass | Reload on a finished window shows the identical solution (browser, 105 chars before and after); `ThreatCheckTab.test.tsx` (D-23 resume and marker tests); `usePositionThreats.test.tsx` and `queryClient.test.ts` (409, 422, 503 not reported, no refetch on focus); `tests/routers/test_threat_check_gone_game.py` (4) |
| AC-16 A whole day | pass (before D-30; the D-30 rule is AC-6/AC-14) | Browser, user 14 with the dev clock: after one of three modes streak 1, after two still 1, after the third 2 ("2 of 7 this week"); rows "Done today, 13 / 12 / 21 points"; the Threat Check points on the board; the next session prepared after each finish (dev DB after the close: user 14 sessions 27, 28, 29 `completed`, 33 `prepared`); the report of the UAT in `threat_check_reports` (id 1, triaged in AC-3) |
| AC-17 Arrow input on a real phone | open, owner leg L-5 | Touch arrows checked in headless Chrome at 375x647 (key arrow, wrong arrow, false alarm); the real device is the owner's |

### AC-12 numbers

Re-run at the close after the D11 fixes (`uv run python scripts/threat_check/score_gaming.py --db dev
--engine --out reports/threat-check/score-gaming-2026-12-12.md`, exit 0; 1,268 arrow searches, 0
without a line). The fixes changed no figure: no capture in these positions was decided by a king
or an underpromotion tie-break.

| Strategy | Recorded questions (1,742), Score % | On the board (305 dev windows, played as the drill plays them) |
|---|---|---|
| Always No threat | 23.1% | 11.5% |
| Always the most valuable capture | 53.7% | 25.5% |
| For scale: right on 50% / 60% / 70% / 80% / 90% of the questions | | 22.8% / 31.9% / 43.5% / 58.3% / 76.8% |

The window rule (the first wrong answer ends the sequence, unreached questions still count as
possible) is what takes the capture strategy from 54% to 26%. Verdict: owner leg L-4 (proposal:
publish, re-check two weeks after launch).

## Independent review

Five fresh reviewers, each given named claims to attack: (A) migrations and schema, (B) session
lifecycle, grading and the rules version, (C) streak, boards and medals, (D) the prod-writing scripts,
(E) the frontend. None could break the migrations, the claim/search/relock path, ownership checks, the
round-5 symmetry (300 random positions mirrored, 0 differences), the boards, or the dry run's
read-only guarantee. Real findings and their fixes (full triage in `PLAN.md`, "Review findings"):

- Prod fill script (`39fccff8a`): refuses a checkout that differs from `origin/production` or a dirty
  `app/`, and a database with newer rules; a dead engine is its own exit code; the cell is recounted
  before each batch; connection retry; only "already in the pool" and "game gone" are skipped; the
  sample covers only the open cells; `--log-file`.
- Sessions (`8ba678d09`): a question on the clock when its session closes ends as a timeout (it used to
  count nowhere, so walking away kept Score % clean); size 0 and back continues the day's session (it
  opened a new one each time); the result counts ended windows on both sides (166%); finish takes the
  trainer lock and completes only an open session; a search that raises no longer blocks the window; a
  NUL in a comment; an open session of a passed day no longer blocks the landing preparation; a session
  finished after midnight credits its day once (shared day credit); the landing preparation is its own
  request (it ran on the nav badge's progress read on every page) and runs one at a time; the app's
  writer skips a refused row instead of losing the batch.
- Frontend (`1f7012ac2`): a session resized on another device no longer dead-ends the drill; session
  points after a re-read; Back/Forward onto the drill route starts nothing; Try again guard; the report
  dialog stays open while sending; the notice dismissal cannot flicker back; the landing sends the
  prepare request.
- Scripts (`6aeab5ee1`): triage edge cases, score-gaming tie-breaks and failed-search count, the supply
  note at the ladder ends.

Every fix has a test that fails with the fix reverted (mutation runs logged in `PLAN.md`). The
findings left unchanged are listed for the owner in `UAT.md` Q-64.

**D-30 review** (2026-12-14, one fresh reviewer given six named claims on the diff): one real
finding, fixed. `streak_credited_on` keys one date only; under the any-mode rule a day's second and
third sessions reach the eager credit, so a Blunder Check session of Monday finished on Tuesday
(after Tuesday was credited) earned Monday a second credit as a "late completion", and every later
settings PUT then re-credited Tuesday (+1 freeze each). Fix: `apply_day_completion` credits a day
only on its first completed session (`completed_sessions_on`), and the settings PUT calls it only
when a resize completed a session. Tests: `test_train_three_mode_streak.py::test_a_second_session_of_a_credited_day_finished_late_mints_nothing`,
`test_train_settings_two_modes.py::test_settings_put_without_a_resize_never_recredits_today`; each fails
with its fix reverted. Three `test_train_settings_service.py` tests that expected a PUT to credit a
day from raw-seeded (never credited) sessions were rewritten: a PUT now credits only when it completes
a session. Held by the reviewer: callers of the changed signatures, every path that marks a session
completed needs real play (at least one played window or puzzle), the frontend states fail closed to
red, the rewritten tests are not vacuous. Not changed: `bg-red-500` now appears as two named
constants (route dot, badge due), different meanings.

## Deviations from CONTEXT.md

- **D-18's mechanism**: the landing preparation is `POST /threat-check/sessions/prepare`, sent by the
  Train landing, instead of a side effect of `GET /train/progress` (that read is also the nav badge's on
  every page). Same outcome, decided at the review (UAT Q-61).
- **Q-26 revised** (my own decision, not a D-xx): a window whose question was on the clock when its
  session closed is now a timeout instead of uncounted (Q-58).
- **One session per day through size 0** (D-15 made to hold where it did not; Q-59).
- **The shared day credit changed** for all three modes (C3, Q-60): one fix in
  `train_repository.apply_day_completion`.
- **D-30 after the close** (owner, 2026-12-14): the every-mode streak rule of D-02/D-19 became "one
  finished mode completes the day", with grey badges once the day counts. Folded into this phase so no
  user sees "all three required". The `*_streak_from` columns stay, unread. The owner's default-6
  change (`27e505b68`) left "3" in the changelog, ROADMAP and this summary; fixed with D-30.

## Data canary

None needed: the phase adds no column or table that the import or analysis pipeline writes (reviewer A
confirmed). Every new column is written by the Train request paths or by the operator's fill script.

## What was learned

- Two reviewers independently found the same two gaps (walking away from a question, and size 0 then
  N), both in rules I had written myself and judged acceptable. A rule that leaves a gaming path open
  needs a reviewer told to game it, not just to check it.
- A trigger placed on a shared read (the progress query) inherits every caller of that read. The nav
  badge made a "landing" preparation fire on every page.
- The browser UAT found three layout defects that the component tests passed (stepper buttons under
  the bottom bar, a dialog taller than the screen, a rounding mismatch). The 375x553 size is the one
  that catches them.
- A mutation that makes a test hang leaves the file mutated until the run is killed: always wrap
  mutation runs in `timeout`, and write waits so that a missing cancel fails rather than hangs.

## Deferred

- From CONTEXT.md: level 2 (own ideas), the TypeScript grader port, a cooldown against stretches seen
  in Blunder Check, difficulty ordering, "Train this" from the Library, a worker-fleet job type,
  refunding points for a right report, threat arrows for everyone, the habit question.
- Rule round 6 candidates (UAT Q-13, Q-14) and the reports as its input: in the seed, "Carried over
  from Phase 282".
- The Blunder Check twin of "size 0 then N opens a second session" (Q-59), A2 dead rows, B9 the beta
  `position-threats` connection (Q-64).
- Score % re-check two weeks after the launch (L-4).

## Owner legs (`UAT.md`)

L-1 label the round-5 sheet; L-2 Spike's rules steps and example boards; L-3 fill the pool on prod after
the deploy (exact commands, exit codes); L-4 the Score % verdict; L-5 arrow input on a real phone.
