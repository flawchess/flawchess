---
id: SEED-270102-xaa
status: promoted
planted: 2027-01-02
planted_during: explore session, no active phase
trigger_when: ready, on the owner's word
scope: one small phase. One migration (rename and extend a table of about 22 rows), a Sparring report endpoint, the shared dialog and button, the dashboard card, the triage script. Nothing left to learn before sizing it
---

# SEED-270102-xaa: "Disagree?" reports for Sparring turns, shared with Threat Check

Promoted: 2027-01-02 to Phase 292 (`phases/292-disagree-reports/`, branch `phase/292-disagree-reports`). Decisions are
numbered anew there (D-01 to D-17, AC-1 to AC-14).

Threat Check lets a player report a question whose answer they disagree with. A Sparring turn is graded by the same
threat rules, plus a critical-move guess and a move verdict, and has no such report. Add it to the game review on the
analysis board, with the same button, dialog, table and dashboard card as Threat Check.

## Why This Matters

The reports are how wrong threat keys get found and turned into rule fixes (SEED-261220-d5g). Sparring produces graded
positions from live games, and a player who disagrees with one has only the general feedback form, which stores no position.

## What Was Established (2027-01-02, counts from prod, the rest from the code)

- **Threat Check has 22 reports** since 2026-12-17: 16 by the owner, 6 by other users. 21 of the 22 are on answers that
  lost points (missed, wrong arrow, false alarm), although the button shows on every question.
- **Sparring since its release:** 31 players finished 95 games with 1,769 scored turns. 477 turns lost points, 325 of
  them (68%) with a wrong or smaller-threat answer.
- **A turn keeps its evidence.** `sparring_turns` stores the verdict, key, smaller threats, the player's answer and move,
  the two best moves, the points and `threat_rules_version`. The position follows from `sparring_games.moves` and `ply`.
- **The review is the player's own.** `GET /sparring/review/{game_id}` is empty for anybody else, so an admin who opens the
  game from the dashboard sees the position without the turn's threats and points.
- **The strip** shows a turn's breakdown (`SparringBreakdown`, inside `ExplainBar`) while the position before the move is on
  the board, or as a preview while the mouse is on a points chip. It is laid out for two lines at 375 px.
- **Today's button** on the Threat Check solution is a flag icon with "Disagree?", and a check with "Reported" once sent.

## The Idea

- **Sparring review:** a 🤔 button in the move info strip on a turn that lost points. It opens the report dialog.
- **Threat Check solution:** the same 🤔 in place of the flag.
- **Backend:** one table and one set of reasons for both.
- **Activity dashboard:** the reports move from the Threat Check part to the "User feedback" section, as one card.

Set aside: storing the reports in `feedback`. That table has no reason and no link to a position, and it allows several
rows per user where a report replaces the one before.

## Settled Decisions (2027-01-02)

From the owner's request:

- The 🤔 button shows in Sparring only where the player did not get the full points.
- The same button on Threat Check solutions, so that it is recognised.
- A shared table and backend, as far as possible.
- The dashboard list moves to the user feedback section.
- The dialog has an "Other" option.

Proposed by Claude, accepted by the owner:

- **D1, reasons follow what was lost.** One report per user and turn; sending again replaces it. The dialog offers only the
  reasons of the parts that lost points:
  - threat: the three existing ones ("Not a real threat", "The solution missed a threat", "My answer should count")
  - guess: "The critical move answer is wrong"
  - move: "My move was good enough"
  - always: "Other"
- **D2, "Other" requires a comment.** Without one the report says nothing. The comment stays optional for the other reasons.
- **D3, one table.** Rename `threat_check_reports` to `disagree_reports` and add a nullable foreign key to
  `sparring_turns` (`ON DELETE CASCADE`). A check ensures that a row has exactly one source: a Threat Check question or a
  Sparring turn. Unique per user and source.
- **D4, the triage script covers Sparring.** `scripts/threat_check/triage_reports.py` also regrades the Sparring reports
  with a threat reason. Guess and move reports appear only in the dashboard.
- **D5, the button.** "🤔 Disagree?" with text on the Threat Check solution, which teaches the icon. Only 🤔 in the strip,
  with a tooltip, an `aria-label` and a visible "reported" state.

Defaults, which the owner can override:

- Threat Check keeps its button on every question.
- No 🤔 in the strip's hover preview: the mouse could not reach it without ending the preview.
- The dialog says that points do not change, and drops the sentence "Threat Check is new".
- One dashboard card, "Disagree reports", newest first, each row labelled Threat Check or Sparring, with the key, the answer
  and the points, since the admin cannot see the turn's review.
- `rules_version` is filled from the turn's `threat_rules_version` and becomes nullable, for turns without a threat grade.
- A turn can be reported once its game is finished and it is graded, by the player of the game only.
- Personalized Puzzles and Blunder Check are out of scope. The table could take them later.

## Constraints

- The strip at 375 px: the emoji with its touch target takes width from a breakdown that already fills two lines. Check a
  turn with all three parts there, with the "Analyzing" badge too.
- The comments are free text: the dashboard card stays rendered by React, not by `render.js` (`innerHTML`).

## Related

- SEED-261220-d5g (triage of the Disagree reports), Phase 282 (D-08, D-13: the reports), Phase 288 (D-70 to D-75: the review)
- `frontend/src/components/train/threat-check/ThreatCheckReport.tsx`, `frontend/src/lib/threatReportReasons.ts`
- `frontend/src/components/analysis/SparringReviewChips.tsx`, `frontend/src/hooks/analysis/useSparringReview.ts`
- `frontend/src/pages/activity/ThreatCheckReportList.tsx`, `app/services/activity_threat_reports.py`, `docs/activity-dashboard.md`
- `app/models/threat_check.py`, `app/models/sparring.py`, `scripts/threat_check/triage_reports.py`
