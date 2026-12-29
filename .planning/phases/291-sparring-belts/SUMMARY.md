# Phase 291 Summary: Belts for Sparring

Built on 2026-12-28 on a branch stacked on `phase/288-sparring`, merged into `phase/288-sparring` on 2026-12-28 (up to `8e22f76e8`).
Closed with Phase 288 on 2026-12-29. Decisions
S-1 to S-7 and D-01 to D-09 and criteria AC-1 to AC-14 in `CONTEXT.md`, open legs in `UAT.md`.

## What shipped

- **The rule and the table:** `app/services/sparring_belts.py`, `sparring_belts` and `sparring_games.belt_checked_at`
  (migration `e7c1a5d9b3f6`, after 288's `d5b9f3a7c2e4`), `BELT_LADDER` in `sparring_rules.py`, exported to the frontend.
- **API:** `GET /sparring/belts`, `POST /sparring/belts/celebrate`, and `belt` in the summary of a game.
- **Setup:** a belt line above each row of bots, the next belt in the bot's dialog, new warnings (a check that is off costs the belt against every bot).
- **The end of a game:** the belt modal, then the result dialog (`useResultStage`), which also says why a win earned no belt.
- **Train page:** belts nobody has celebrated yet, after the medals. Both dialogs share `CelebrationDialog`.

`belt_checked_at` is not written by a pipeline, so there is no new data canary.

## Changed after the review (owner, 2026-12-28)

Commits after the gate: the koto (D-10), Fury as presenter (D-11), and:

- **The white belt is for everyone (D-12).** Eight colours are earned, yellow at 60% to black at 95%. White is not stored; migration `f2d8b6c4a1e9`
  (after `e7c1a5d9b3f6`) has the wins that had earned white judged again. Scores and colours in the evidence below are from the first ladder.
- **The Sparring card wears the best belt at the player's level (D-13, D-14)**, `belts/CardBelt.tsx`.

Both, and the koto and Fury, were read in the review of the whole branch on 2026-12-29 (`../288-sparring/REVIEW.md`, W1 to W14).

## Acceptance criteria

App checks: headless Chrome against the dev servers, scripts and screenshots in `temp/291-uat/`.

| # | Status | Evidence |
|---|---|---|
| AC-1 | met | `tests/services/test_sparring_belts.py`; over HTTP `test_one_win_earns_one_colour_even_with_a_perfect_score`, `test_each_row_has_its_own_ladder`, `test_games_that_earn_no_belt` |
| AC-2 | met | `test_reading_at_the_same_time_gives_one_belt`. App: a real win over the dev API with the real graders, 22 of 29 points: white at 75%, the same answer on the second read, one belt (`b3-api.py`) |
| AC-3 | met | `test_a_late_grade_holds_the_belt_back_until_it_is_there`, `test_a_grade_that_was_lost_starts_again_and_never_blocks_for_good`, `test_a_win_that_waits_for_a_grade_holds_back_its_row_only` |
| AC-4 | met | `test_a_belt_stays_when_its_game_goes`; the guest purge in `test_sparring_day.py` |
| AC-5 | met | `test_a_weak_bot_and_no_rating_count` |
| AC-6 | met | `tests/test_phase_291_migration.py`; `alembic check` clean on dev |
| AC-7 | met | `SparringGame.test.tsx`, `useResultStage.test.ts`. App, a mate played on the board with a stubbed score: belt at 2.6 s, the result only after Claim; score after 7 s: result at 3.6 s, no modal; server's own score: result at 2.6 s |
| AC-8 | met | `SparringBeltDialogHost.test.tsx`, `TrainMedalDialogHost.test.tsx`, `Train.subnav.test.tsx`. App: medal dialog, belt dialog, none, in all seven themes; gone after Claim |
| AC-9 | met | `SparringGame.test.tsx`; app: too low, too short |
| AC-10 | met | `SparringTab.test.tsx`; app in all seven themes |
| AC-11 | met | `TrainMedalDialogHost.test.tsx` unchanged in what it asserts; app: 36 bots and no belt line on the bots page, the medal dialog in all seven themes. No pixel comparison with `main` |
| AC-12 | met | Five sizes in seven themes, measured: 35 of 35 setups without horizontal overflow, 35 of 35 each of setup dialog, belt modal and result dialog (with the "too short" line) without scrolling. Nine new belts at once scroll inside the modal's list |
| AC-13 | met, approved by the owner on 2026-12-29 | The nine belts side by side in all seven themes (`sheet-colors.jpg`); U-1 |
| AC-15 | met | `sparringBelts.test.ts`, `TrainModeSettings.test.tsx`. App: seven themes at 375px, classic and frozen-lake on desktop, classic and zen-garden at 320px, no overflow (`temp/291-uat/card-final.png`) |
| AC-14 | met | Review below, and the whole branch on 2026-12-29. Gate at closing: `bin/pre_merge_gate.sh` on `2753c4eda`, exit 0: 9,162 backend tests passed, 8 skipped; 8,264 frontend tests passed; lint, types, build and knip clean |

## The independent review

A fresh context read the whole diff. No blocker, five findings, all fixed, each with a test that fails without its fix:

1. **A win judged out of order lost its belt for good** (reproduced): judged after a newer 55%, a 50% was measured against yellow, not white. Reading
   a score now judges the older wins first, and a win that waits for a grade holds back the newer ones of its row, for at most 10 minutes (D-03).
2. A win sent from the offline queue showed no belt on that visit: the queue now has the belts read again.
3. The belt modal could open on top of a bot's setup dialog: it now stays closed when another dialog is open, and the belts wait for the next visit.
4. A row outside the range gave a 500: now a 422.
5. The setup could keep the list from before a new belt: read again after a celebration.

Found while fixing them: the open result dialog could be replaced by the belt modal when a refetch brought a belt. Once open it stays.

## Deviations and learned

- The result dialog scrolled by 7 to 15px at 933x617 with one more line in its notes, already on 288 with "still being graded". Its gaps are now
  tighter below 640px of height, and the "too short" line fits on one line on phones.
- A win that is held back shows no belt line in its result: the next Train page celebrates the belt.

## Deferred

As in `CONTEXT.md`. Nothing new.
