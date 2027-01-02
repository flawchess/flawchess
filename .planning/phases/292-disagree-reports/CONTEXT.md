# Phase 292: "Disagree?" reports for Sparring, shared with Threat Check

Seed: `SEED-270102-xaa` (the evidence is there, not repeated in full). Promoted by the owner on 2027-01-02.
Branch `phase/292-disagree-reports`.

## Goal

A player who disagrees with how a Sparring turn was graded can say so in the game review, with the same button, dialog,
table and dashboard card as in Threat Check.

## Decisions

### From the seed

The owner asked for D-01 to D-05. D-06 to D-10 are Claude's proposals, accepted by the owner on 2027-01-02.

| # | Decision |
|---|---|
| D-01 | In the Sparring review a 🤔 button sits in the move info strip, only on a turn where the player did not get the full points |
| D-02 | The Threat Check solution uses the same button, so that it is recognised |
| D-03 | Both share the table and the backend as far as possible |
| D-04 | On the activity dashboard the reports move from the Threat Check part to the "User feedback" section |
| D-05 | The dialog has an "Other" option |
| D-06 | One report per user and turn, sending again replaces it. Only the reasons of the parts that lost points are offered. Threat: the three existing ones. Guess: "The critical move answer is wrong". Move: "My move was good enough". Always: "Other" |
| D-07 | "Other" requires a comment; for the other reasons it stays optional |
| D-08 | `threat_check_reports` is renamed to `disagree_reports`, with a nullable foreign key to `sparring_turns` (`ON DELETE CASCADE`). A check: exactly one source per row, a Threat Check question or a Sparring turn. Unique per user and source. Not stored in `feedback`, which has no reason and no link to a position |
| D-09 | `scripts/threat_check/triage_reports.py` also regrades the Sparring reports with a threat reason. Guess and move reports appear only in the dashboard |
| D-10 | "🤔 Disagree?" with text on the Threat Check solution; only 🤔 in the strip, with a tooltip, an `aria-label` and a visible "reported" state |

### Defaults (Claude, overridable)

- **D-11** Threat Check keeps its button on every question.
- **D-12** No 🤔 in the strip's hover preview: the mouse could not reach it without ending the preview.
- **D-13** The dialog says that points do not change, and drops the sentence "Threat Check is new".
- **D-14** One dashboard card, "Disagree reports", newest first. Each row names its source (Threat Check or Sparring) and shows the
  key, the answer and, for Sparring, the turn's points: an admin who opens the game does not see the turn's review.
- **D-15** `rules_version` is filled from the turn's `threat_rules_version`, and is NULL for a turn without a threat grade.
- **D-16** Only the player of the game can report a turn, once the game is finished and the turn is graded. The server checks
  that the turn lost points and that the reason fits a part that did; a Threat Check question takes only the threat
  reasons and "Other".
- **D-17** "My move was good enough" is also offered for a blunder after a wrong threat answer. That move part is worth 0 of 0
  (the turn had nothing left to take back), so a check on lost points alone would miss it.

## Deferred

- Reports for Personalized Puzzles and Blunder Check. The table could take them later.
- Regrading guess and move reports.

## Constraints

- The strip is laid out for two lines at 375 px, and a turn with all three parts fills them.
- Comments are free text: the card is rendered by React, never by `render.js` (`innerHTML`).
- The existing reports on prod (22 on 2027-01-02) survive the migration with their ids.

## Acceptance criteria

"Test" is an automated test, "app" a check in the running app with its evidence in `SUMMARY.md`.

| # | Outcome | Checked by |
|---|---|---|
| AC-1 | The migration keeps every existing report unchanged, applies to and rolls back from a database with old rows, and `alembic check` is clean | test |
| AC-2 | The database refuses a report with no source or with two, and "Other" without a comment | test |
| AC-3 | A turn that lost points can be reported; a second report replaces the first; a reload shows it as reported | test, app |
| AC-4 | The server refuses a report on another player's turn, in an unfinished game, on an ungraded turn, on a turn with full points, and with a reason of a part that lost nothing | test |
| AC-5 | The dialog offers exactly the reasons of D-06 for a turn that lost the threat, the guess, the move or several of them, and D-17's case | test |
| AC-6 | "Other" cannot be sent without a comment, in Sparring and in Threat Check | test, app |
| AC-7 | The strip shows 🤔 on a turn with lost points, and not with full points, in the hover preview or on a move without a Sparring turn | test, app |
| AC-8 | Threat Check shows "🤔 Disagree?" on every question, and reporting there works as before | test, app |
| AC-9 | The strip with 🤔, all three parts and the "Analyzing" badge fits at 375 px: no overflow, nothing cut off, the board keeps its size; the button is at least 44 px to touch | app |
| AC-10 | The "User feedback" section has one card with the reports of both modes, newest first, with the fields of D-14 and working position links; the Threat Check part has none | test, app |
| AC-11 | The triage script lists and regrades Sparring threat reports next to those of Threat Check | test |
| AC-12 | Sparring reports go with the account and with the Sparring game, and stay when only the library game is deleted | test |
| AC-13 | `docs/activity-dashboard.md` describes the new card | review |
| AC-14 | Independent review done, findings fixed or listed; pre-merge gate green | log |
