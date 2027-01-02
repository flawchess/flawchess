# Phase 292 Summary: "Disagree?" reports for Sparring, shared with Threat Check

Built on 2027-01-02 on the branch `phase/292-disagree-reports` from SEED-270102-xaa. Decisions D-01
to D-17 and criteria AC-1 to AC-14 in `CONTEXT.md`. Released the same day, #611.

## What shipped

- **One table for both modes.** Migration `a4c8e1d5b7f3` renames `threat_check_reports` to
  `disagree_reports` (ids kept), adds `sparring_turn_id` and the checks: exactly one source per row,
  a comment for "Other", a rules version for every Threat Check row. The downgrade deletes the rows
  the old table cannot hold (Sparring, "Other").
- **Sparring.** The review of a turn carries `report_reasons` (empty: no button) and the player's
  `report`. `POST /sparring/review/{game_id}/turns/{ply}/report` stores it, a second one replaces it.
  The server decides which reasons a turn offers, so the frontend holds no scoring rule.
- **One button and form** (`frontend/src/components/train/DisagreeReport.tsx`): "🤔 Disagree?" on the
  Threat Check solution, 🤔 alone at the end of the strip on the analysis board, with a check mark
  once reported.
- **One dashboard card**, "Disagree reports" in "User feedback", for both sources. A Sparring row
  also has the turn's points, the guess with its key, the move with its cost and the best move.
- **Triage script**: `scripts/threat_check/triage_reports.py` regrades the Sparring reports with a
  reason about the threat next to those of Threat Check.

## Acceptance criteria

Tests without a path are in `tests/routers/test_sparring_reports.py`. "App" is a run in headless
Chrome against the dev backend on 2027-01-02 (scripts, log and screenshots in `temp/292-uat/`).

| # | Status | Evidence |
|---|---|---|
| AC-1 | passed | `tests/test_phase_292_migration.py::test_round_trip_with_an_old_report`; `alembic check` on the migrated dev DB: "No new upgrade operations detected"; the reviewer compared the migrated table with one made from the model, identical |
| AC-2 | passed | `tests/test_phase_292_migration.py::test_the_checks` |
| AC-3 | passed | `test_a_turn_is_reported_once_and_the_review_shows_it`; app: sent, reloaded, the form opens with the stored comment and "Update" |
| AC-4 | passed | `test_what_cannot_be_reported`, `test_a_turn_still_being_graded_is_refused` |
| AC-5 | passed | `test_the_reasons_follow_what_was_lost` (10 cases, with D-17); `DisagreeReport.test.tsx` |
| AC-6 | passed | `DisagreeReport.test.tsx`, `test_threat_check_rules_version.py::test_report_refusals`; app: Send is disabled without a comment in both modes |
| AC-7 | passed | `useSparringReview.test.tsx` and `SparringReviewChips.test.tsx`; app: shown on the lost turn, not for another chip under the mouse, nor for one with full points |
| AC-8 | passed | `ThreatCheckSolution.test.tsx` (report block); app: reported move 1 of a sequence. The Reply step has no button, as before |
| AC-9 | passed | App at 375x667, Classic and Frozen Lake, three parts and "Analyzing…": nothing cut off, no horizontal overflow, squares 33.125 px as without the badge, tap area at least 44 px on all four sides. See "Learned" for the strip's height |
| AC-10 | passed | `test_the_dashboard_row_has_what_the_turn_was_graded_on`, `test_the_reports_of_both_modes_are_one_list_newest_first`, `DisagreeReportList.test.tsx`; the card's place and the missing old card: app only, 1280 and 375 px |
| AC-11 | passed | `test_the_triage_reads_the_reports_about_a_threat`, `test_a_threat_the_mode_does_not_ask_for_is_compared_as_a_threat` |
| AC-12 | passed | `test_a_report_stays_with_the_sparring_game`, `test_a_report_goes_with_the_account` |
| AC-13 | passed | `docs/activity-dashboard.md`, "User feedback" |
| AC-14 | passed | Review below, in three rounds; `bin/pre_merge_gate.sh` on the final code (`eacc1ef97`): 9,235 backend and 8,302 frontend tests, no files modified |

## Independent review

A fresh agent reviewed the branch. Migration, reasons, access, upserts, dashboard and triage held.
Findings:

1. Important, fixed: arrow keys stepped the board behind the open form, which closed it with its
   comment (Radix never sets `aria-modal`).
2. Important, fixed in a second attempt: an analysis that finished while the form was open closed it.
   The first fix (opening the form selects the turn) did not hold on the real page, where the whole
   moves card is built anew at that moment, found by the second review. The form now lives at the top
   of the page, apart from its button, and also survives a change of layout (turning the phone).
3. Minor, fixed: a refetch answered before the report could take the "reported" mark away.
4. Minor, fixed: the focus did not return to the button.
5. Minor, deferred, see below.
6. Minor, fixed (third round): after browser Back to another game with the form open, the report was sent
   for that game.

Each fix has a test that fails when only that fix is reverted (checked one by one); for 2 it runs the
real Analysis page (`Analysis.test.tsx`, "an open report form keeps its comment when the analysis
lands"). Also seen in the app at 1280 and 375 px. The second review also found a flaky new test (fixed,
15 of 15 runs green) and a tooltip that reopened in jsdom after closing (not seen in Chrome).

Found by me in the app, before the review: the form ran off the screen at 816x528 (now two columns
there; six reasons fit without scrolling at 375x667, 933x617 and 816x528, and scroll at 375x553), and
the tap area was 42 px.

Found by the owner on a phone: on Threat Check the button took a line of its own and pushed the line chips
down. It now shares the last chip's line, and its label shows only where there is room (checked at 320 to
1280 px in Classic and Frozen Lake). This came after the last review round.

## Deviations from CONTEXT

None. The owner approved the wording of the form on 2027-01-02.

## Learned

- The moves card of the analysis board is rebuilt when the analysis lands (`moveListKey`). Anything in
  it that holds the user's input has to live outside it. A hook test could not show this, only the page.
- With the "Analyzing" badge the strip on a phone can be one line (20 px) taller than without the
  button on some turns. Others had that height before. It ends with the analysis.
- Dev games from before the release of Sparring hold points of an older formula in
  `points_scored` / `points_possible`. On prod none of 1,770 scored turns does.

## Deferred

- A turn whose move could not be graded for good (an engine failure) stays "pending" and so cannot be
  reported, although its threat was graded (`report_reasons`, D-16 taken literally). Found by reading.
- Reports for Personalized Puzzles and Blunder Check, and regrading guess and move reports (CONTEXT).
