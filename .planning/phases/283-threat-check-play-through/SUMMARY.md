# Phase 283 Summary: Threat Check sequences are played through

Built and closed on 2026-12-20 on the branch `phase/283-threat-check-play-through`, three days after
Threat Check went live. Squash commit `2a968dbba`, released the same day with #562 (prod on
`dd37d869`), a Sunday, so the week L-1 reads starts under the new rule (D-16). Decisions D-01 to D-19 and AC-1 to AC-20 in `CONTEXT.md`; the legs that stay
open in `UAT.md` (L-1 to L-3).

## What shipped

- **A sequence is played to its end.** A wrong answer (missed threat, wrong arrow, false alarm,
  timeout) scores 0 and the next question is issued. The sequence ends with the answer to its last
  question, so every sequence reaches the better-move step. Its outcome is cleared when every answer
  passed, else the kind of the first wrong answer; no migration, and `outcome IS NOT NULL` keeps
  meaning "judged" for the boards and the dashboard.
- **No answer is shown on the way** (D-06). The key stays on the server until the sequence is over;
  the solution is refused while questions are open.
- **A closing session** ends a sequence at the question on its clock (a timeout); the questions
  after it are never asked and score 0.
- **A Ready gate between two questions** (D-07 as changed). A question that ran out while the
  trainer was away is settled as a timeout by the reload, and the next one waits for Ready instead of
  starting its clock on the return. A sequence parked at such a gate with a wrong answer behind it
  is ended when its session closes.
- **Feedback on every answer** (D-17, D-19). The grade line in its colour with the points, the
  wrong-answer sound, a drawn arrow in the grade's colour, and Blunder Check's points badge over the
  board: a green "+N" that flies into the session score with one coin per point, a gray "+0" for a
  mistake. The feedback is held 1.2 s after every answer (`FEEDBACK_HOLD_MS`, replacing
  `ARROW_HOLD_MS` = 900 ms after an arrow only), and the server adds the hold to the next prompt's
  time.
- **The solution** lists every question with the trainer's answer and opens on Reply as before
  (D-18). Its headline counts the right answers when several were wrong.
- **Copy**: the rules stepper and the rules card, the dashboard's two notes, docstrings, the
  changelog bullet. The README never stated the old rule.
- **Score gaming measured again**: `scripts/threat_check/score_gaming.py` plays windows through;
  report `reports/threat-check/score-gaming-2026-12-20.md`.

No rules version bump, no pool refill, no migration, no new column (so no data canary).

## Acceptance criteria

Backend tests are in `tests/routers/` unless a path is given; frontend tests in
`frontend/src/.../__tests__/`. Suites at the close: see "Gate" below. Browser run: Claude, 2026-12-20,
as a throwaway guest on a second backend and Vite against the dev DB, screenshots in
`temp/283-uat/` (gitignored).

| # | Status | Evidence |
|---|--------|----------|
| AC-1 | pass | `test_threat_check.py::test_a_wrong_answer_leaves_the_window_open_and_later_points_count` (5 kinds: missed, wrong arrow, false alarm by arrow and on an unclear position, timeout): `window_ended` false, next prompt issued |
| AC-2 | pass | same test (the last answer ends it, outcome = the wrong kind) and `test_two_mistakes_keep_the_first_as_the_outcome_and_a_clean_run_is_cleared`. Browser: dev rows of session 60, sequence 1 answers false alarm, missed, caught gave outcome false alarm; sequence 2 timeout, timeout, right, right gave outcome timeout |
| AC-3 | pass | same parametrized test: `window_points == THREAT_POINTS` after a wrong first answer, `points_possible` unchanged in the finish response. Browser: 3 of 8 and 4 of 7 points |
| AC-4 | pass | `test_threat_check_better_move.py::test_the_step_comes_after_the_last_question_of_a_sequence_with_a_mistake`. Browser: "Threat spotted! +3 Now find a good move." after two mistakes |
| AC-5 | pass | `test_the_solution_of_a_sequence_with_mistakes_lists_every_question` (no key field in the answer to a missed threat or a false alarm, solution 409 while open), `test_possible_points_and_length_stay_hidden_until_a_window_ends`, `test_threat_check_rules_version.py::test_report_refusals` (a report is refused while the sequence is open) |
| AC-6 | pass | `test_every_answer_is_given_its_feedback_hold_before_the_next_clock` (5 answer kinds): next prompt time = hold + animation + 12 s. Changed with D-19: the hold follows every answer |
| AC-7 | pass | `test_a_reload_after_a_wrong_answer_resumes_at_the_next_question`, `test_reload_settles_an_expired_question` (gate, then Ready issues question 2) |
| AC-8 | pass | `test_threat_check_train_mode.py::test_a_closing_session_ends_a_sequence_at_the_question_on_its_clock`: outcome missed, 1 point kept, solution lists three questions, no better move |
| AC-9 | pass | `test_the_solution_of_a_sequence_with_mistakes_lists_every_question`; `ThreatCheckSolution.test.tsx`. Browser: chips ✗ M1, ✗ M2, ✓ M3, ✗ Reply (`05-…jpg`) and ✗ ✗ ✓ ✓ ✗ (`08-…jpg`) |
| AC-10 | pass | `threatCheckDrill.test.ts` "a window played through (Phase 283)" (4 kinds of wrong answer go on), `ThreatCheckDrill.test.tsx` "a sequence played through (Phase 283)". Browser log: grade, hold, moves, next question |
| AC-11 | pass, one part not run in the browser | `test_the_weekly_board_counts_the_points_scored_after_a_mistake` (`fetch_week_tc_aggregates`), the finish asserts of the AC-1 test. The session end screen was not opened in the browser run; its code is unchanged |
| AC-12 | pass | `lib/__tests__/trainRules.test.ts` (3 tests). `git grep "ends the sequence" -- frontend/src README.md`: one hit, `trainBotCopy.ts` `BLUNDER_CHECK_RULES`, which is Blunder Check's rule. Browser: rules step 5 reads "A wrong answer scores nothing and the sequence goes on. After its last question, find a good move for 1 more point." |
| AC-13 | pass | `pages/activity/__tests__/domIds.test.ts` "the Threat Check notes read the outcome as the first wrong answer"; `app/services/activity_queries.py` changed in a docstring only |
| AC-14 | measured; verdict open (UAT L-2) | `tests/services/test_threat_check_measurements.py` (20 tests); report `reports/threat-check/score-gaming-2026-12-20.md`. Dev pool, 285 sequences, engine-searched: "always the most valuable capture" 50.5 to 60.8% (before 21.1 to 22.6%), "always No threat" 13.7 to 24.0% (before 10.2 to 12.4%) |
| AC-15 | pass | Browser: sequence 1 with a false alarm on question 1 and a missed threat on question 2 played to its end, offered the better move, solution with all three questions |
| AC-16 | open, a time leg | UAT L-1: prod query for the week of 2026-12-21, with the decision rule |
| AC-17 | pass (the "+0" is a gray badge since D-19) | `ThreatCheckDrill.test.tsx` "holds a wrong arrow in red with "+0"…", "says "Missed threat (+0)"…". Browser: `01-…jpg` (red arrow held, red "False alarm (+0)"), `03-…jpg`, `10-…jpg`; the page log shows the 2.15 s loss clip at each wrong answer |
| AC-18 | pass | `test_reload_settles_an_expired_question`, `test_threat_check_train_mode.py::test_a_sequence_waiting_between_two_questions_ends_with_its_day_after_a_wrong_answer`, `::test_a_sequence_waiting_at_its_first_gate_stays_open_when_its_day_closes`, `::test_the_mode_off_during_an_arrows_search_and_on_again_goes_on_with_the_window`; reducer and component tests "waits at a Ready gate…". Browser: `07-…jpg`, Ready then played two moves only |
| AC-19 | pass | `ThreatCheckSolution.test.tsx` "opens on the last question also when an earlier one was answered wrong", "opens the solution also after a wrong answer before the last question"; `threatCheckDrill.test.ts` headline test. Not re-run in the browser after D-18 was turned back (it is the behaviour before the phase) |
| AC-20 | pass | `test_every_answer_is_given_its_feedback_hold_before_the_next_clock`; `ThreatCheckDrill.test.tsx` "gives a correct "No threat" a green +1 badge and its coin…", "gives a spotted threat its sound at once and three coins…"; reducer "holds the feedback after "No threat" too". Browser: `09-…jpg` (+1 green), `10-…jpg` (+0 gray), `11-…jpg` (+3); page log: grade at 21,969 ms, coin and score 7 to 8 at 22,748 ms, next move at 23,182 ms |

## Deviations from CONTEXT.md as first written

- **D-07**: the reload after an away-timeout leaves a Ready gate instead of issuing the next
  question. Issuing it started a 12-second clock at the moment the page reopened. The gate brought
  one new rule with it: a sequence parked at a gate with a mistake ends when its session closes.
- **D-17 to D-19 were added during the build**, all three from the owner playing it: feedback on
  every answer, the solution opening on Reply (the first build opened it on the first mistake; the
  owner turned that back), and the points badge with a hold after every answer.
- **AC-6** first said the hold follows an arrow only; with D-19 it follows every answer.
- **`ARROW_HOLD_MS` was renamed** `FEEDBACK_HOLD_MS` and went from 900 to 1,200 ms. A cached client
  build still holds 900 ms after an arrow and nothing after "No threat"; its question then starts
  early with the full 12 s on the ring while the server allows a little more, so nothing is lost.
- **A correct "No threat" lost its fanfare**: its sound is now the coin as the point lands, as in
  Blunder Check. A spotted threat keeps the fanfare and gets three coins. Claude's choice, shown to
  the owner, who did not object.

## Review

`/code-review high` on `main...HEAD` by a fresh context (the phase changes scoring and clock logic).
One finding, real, fixed in `2f417c087`:

- **A sequence with a wrong answer could stay unjudged for good.** A size change can close the
  session while an arrow before the last question is searched (282 D-22), and the resize skips the
  claimed question. The grade then issued no next question, and since a wrong answer no longer ends
  the window, it set no outcome either: off the boards, the solution refused with 409. Before the
  phase the wrong answer itself ended it. Now the grade ends such a window when any of its answers
  is wrong (first wrong answer as outcome); without a mistake it stays open as before. Test:
  `test_threat_check_train_mode.py::test_a_wrong_answer_graded_into_a_session_closed_during_its_search_ends_the_window`,
  seen failing before the fix (`window_ended` false) and passing with it.

The fix was reviewed again by a second fresh agent given the claim to attack: no defect (ended
twice, stale status, the gate and end callers, the better-move step, solution, finish, boards and
the reopen path all checked with line evidence). Two coverage gaps it named, left open: the test
covers an earlier wrong answer, not the searched arrow being the first mistake itself (same
branch), and a session closed as completed by a shrink during the search.

## Gate

`bin/pre_merge_gate.sh` on `2f417c087` (the last code change), 2026-12-20: "GATE PASSED, no files
modified". Backend 8,427 passed and 8 skipped, frontend 7,749 passed in 421 files, ruff, ty, the
nesting-depth check, eslint, build and knip clean. The working tree held an uncommitted
`frontend/package-lock.json` (TypeScript 7.0.2 to 7.1.2 and others) that is not part of this phase
and was left alone; the frontend legs ran on the installed packages.

## What was learned

- **A rule that ends a run early multiplies the cost of every hard item.** 73% of answers were right
  and the score was 44.5%, because 31% of the lost points sat behind the subtle threats that ended
  sequences. Reading score % without the reach (2.55 of 3.62 questions answered) misleads.
- **Playing through raises what guessing earns.** The drill's old rule was also its guard against
  no-skill strategies: "always capture" went from about 22% to 50 to 61%. The Score % board now
  depends on the content (subtle threats, quiet positions) to separate skill.
- **A reveal between questions leaks.** In one pair in five the next question asks for the same
  move (391 of 1,909 threat-to-next pairs in the pool). Feedback without the answer costs nothing
  and avoided a new response field.
- **Pace only shows when played.** The build passed every test and was still too fast between
  questions; the owner found it in a minute. A hold that is part of the server's prompt time is the
  one place to tune it.
- **A reload must not start a clock.** The existing "issue the question at the read" rule was
  harmless while a timeout ended the sequence, and became a trap the moment it did not.

## Deferred

- The subtle-threat regrade (SEED-261220-s7t): 14% pass rate across all ratings, about +8 points of
  Score %, and the one change that takes points away from "always capture".
- Showing the missed threat right after a wrong answer (D-06).
- A longer clock on the first question (4.6% timeouts and 20% false alarms there).
- A middle rule (one mistake allowed). Not estimated.
- A marker of the rule change on the dashboard charts: the score chart will show a step on the
  release day.
- A line at the Ready gate between two questions saying that the last question ran out. The gate
  only says "The sequence goes on with the next move."

## Left in the dev database

A guest account made for the browser run, with Threat Check session 60 half played (three of six
sequences). It was not deleted.
