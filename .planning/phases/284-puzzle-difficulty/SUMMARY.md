# Phase 284 Summary: Personalized Puzzles by difficulty

Built and closed on 2026-12-21 on the branch `phase/284-puzzle-difficulty`, the day the owner got
an engine-line puzzle as a beginner guest. Decisions D-01 to D-19 and criteria 1 to 14 in
`CONTEXT.md`, measurements in SEED-261221-h3p, open legs in `UAT.md` (L-1 to L-3). Not deployed.

## What shipped

- **A difficulty measure for Personalized Puzzles:** the stored Maia best-move probability at the
  blunderer's rating (`game_flaws.maia_best_prob`). No migration, no new column (so no data
  canary), no API change.
- **Onboarding sessions.** A session started while Hilda's reveal tour is unfinished, the first
  three at most, has no red herring; its new puzzles have a best-move probability of 50% or more,
  own blunders first, then blunders of similarly rated players. Puzzle 1 is an only-one-move
  puzzle that wins material, taken from another player's game when the own easy blunders hold
  none. A draw with too few easy puzzles is filled from the easiest of the rest. Due repeats are
  served as scheduled. Rules in `app/services/train_onboarding.py`, composition in
  `train_repository._assemble_session_items`.
- **A floor in every session at every level:** an only-one-move puzzle below 15% is not served,
  from the own pool, the due repeats or the foreign draw
  (`train_pool.difficulty_floor_admissible`, part of `servable_blunder_predicates`). A tracked
  item below the floor is skipped and keeps its status and due date.
- **The onboarding foreign draw reads 300 games** per statement instead of 40.
- **Hilda's welcome** says the first puzzles are easy ones (two variants, owner-checked).

## Acceptance criteria

Tests are in `tests/repositories/test_train_onboarding.py` unless a path is given.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Onboarding session, no own games: all foreign, all 50% or more | met | `test_onboarding_session_draws_only_easy_foreign_blunders` |
| 2 | Puzzle 1 an only-one-move puzzle that wins material, fallback tiers | met | `test_onboarding_session_opens_on_the_material_winning_sharp_puzzle` (records the tiers the order ranked by), `test_first_session_order_takes_the_best_tier` (4 cases), `tests/services/test_train_onboarding.py::test_first_puzzle_tier` |
| 3 | No red herring in an onboarding session | met | `test_onboarding_session_has_no_red_herring` |
| 4 | Own easy blunders before foreign ones, no own one below the cut | met | `test_own_easy_blunders_come_before_foreign_ones` |
| 5 | First puzzle from a foreign game when own has none | met | `test_first_puzzle_comes_from_a_foreign_game_when_own_has_none`, `test_own_first_puzzle_leaves_no_slot_to_the_foreign_draw`, `test_held_slot_goes_back_to_an_own_easy_blunder` (3 cases) |
| 6 | Short supply keeps the size, fill order of D-12 | met | `test_short_easy_supply_fills_with_the_easiest_of_the_rest`, `test_short_supply_without_foreign_games_falls_back_to_own_blunders`, `test_hard_sharp_pick_in_the_slack_never_replaces_an_easy_one` |
| 7 | Normal session with the tour done or as the fourth session | met | `test_finished_tour_composes_a_normal_session`, `test_fourth_session_composes_a_normal_session` (third is onboarding, fourth is not) |
| 8 | Due repeats served in an onboarding session | met | `test_due_repeat_is_served_in_an_onboarding_session` |
| 9 | Floor in the own pool, the due scan and the foreign draw; several-moves and unscored blunders still served | met | `test_floor_keeps_hard_sharp_blunders_out_of_the_own_pool`, `test_floor_skips_a_due_item_and_leaves_it_active`, `test_floor_keeps_hard_sharp_blunders_out_of_the_foreign_draw` |
| 10 | Existing behaviour holds | met, with a deviation | `bin/pre_merge_gate.sh` green on the final tree; no test deleted. Deviation below. |
| 11 | Hilda's line, within budget, no scrolling at phone size | met | `frontend/src/lib/__tests__/trainBotCopy.test.ts` ("both welcome variants say the first puzzles are easy", the budget test). In the app at 371x643: the no-own welcome (163 characters) takes five lines, page and bubble do not scroll, nothing clipped. Owner: "Ship both as written." |
| 12 | A new guest's first session in the running app | met on prod data, not on dev; in-app leg open (L-1) | Dev, new guest, beginner: 6 puzzles, no herring, puzzle 1 an only-one-move puzzle that wins material, first tour part after the solve; but best-move probabilities 0.49, 0.10, 0.13, 0.58, 0.21, 0.10. Cause: the draw samples 0.1% of `games`, dev has 166k games and 12k analysed ones, so two easy blunders came back and D-06 filled the rest. The app's own `_backfill_foreign_blunders`, read-only on prod (`temp/train-easy-draw/onboarding_draw_check.py`, final code): 15 of 15 draws at the three levels gave 6 of 6 puzzles at 50% or more and a first puzzle of the top tier. Owner accepted this on 2026-12-21 with the in-app check moved after the deploy. |
| 13 | Onboarding band step under 1.0 s on prod | met before deploy; leg open (L-2) | EXPLAIN ANALYZE of the final statement, 0.1% sample, 300 games, three rounds per level: 745 to 782 ms (1000), 700 to 782 ms (1500), 660 to 777 ms (2000), 267 to 333 rows. The nearest step never ran in 30 draws. |
| 14 | Outcome after the release | open (L-3) | Needs released sessions. |

## Review

`/code-review medium` on the phase diff, three findings.

1. **Fixed:** the trim of the foreign fill rescued a below-the-cut only-one-move pick from the
   reconstruct slack and dropped an easy pick for it. Now only an easy pick is rescued in an
   onboarding session. Test `test_hard_sharp_pick_in_the_slack_never_replaces_an_easy_one`, red
   with the fix reverted.
2. **Fixed:** the slot held back for a foreign first puzzle was filled by any foreign puzzle,
   one below the cut on a thin table, while an own easy blunder stayed unused. Now the slot stays
   foreign only for a puzzle of the top tier (`_foreign_fill`). Test
   `test_held_slot_goes_back_to_an_own_easy_blunder`, red in all three cases with the fix reverted.
3. **Not fixed, owner's decision ("Merge as is"):** see the first known edge below.

## Deviations from CONTEXT.md

- **Criterion 10:** normal composition is stated by an autouse conftest fixture
  (`_no_onboarding_sessions`, the `_stub_foreign_draw` pattern) instead of a finished tour in each
  test's setup, which would have touched 26 tests. Onboarding tests opt in with
  `onboarding_sessions`; the two guest router tests opt in, since onboarding is what a new guest
  gets.
- **Criterion 12** is met on prod data and not on dev (see the table).
- **D-11, tightened by the review:** the slot left to the foreign draw goes back to the own easy
  blunder unless the draw returns a first puzzle of the top tier.
- **No-own welcome:** 163 characters, over the 145-character guard like the 155 it replaces; the
  seven-line bound of its test holds and the app shows five lines.

## Known edges

- **Own blunders held back, and copy that gives the wrong reason.** About one own blunder in five
  passes the 50% cut, so a registered user's onboarding session often holds no own puzzle. Of 185
  first sessions of the last 90 days that had own puzzles, 34 (18%) had three or fewer and none
  at 50% or more; 47 more had none among four or more served (their pool may hold easy ones), so
  the share is between 18% and 44%. `own_puzzle_count` is then 0 and Hilda says "Once some of your
  games are imported and analyzed, puzzles will come from your own games", the score screen "Once
  your games are analyzed, your own mistakes take over", although the games are analysed. The own
  puzzles arrive with the next normal session. A fix needs a "own blunders are waiting" signal on
  the session response and three copy sites.
- **The intro runs while `intro_seen_at` is NULL,** not strictly in the first session. 29 prod
  users have three or more sessions and have not seen it; Hilda would say "easy" before a normal
  session.
- **A small `games` table starves the draw** (criterion 12 on dev). Prod is far from it, a fresh
  self-hosted install is not.

## Learned

- The facepalm score measures how obvious the blunder was, not how hard the puzzle is: for
  blunders that gave material away its correlation with solving is 0.14 against 0.33 for the
  best-move probability.
- The best-move probability is relative to the level: only-one-move puzzles below 15% are solved
  about a third of the time at every rating, so one floor serves all levels and moves nobody on
  the leaderboard.
- A dev check of a sampled draw says little: the sample scales with the table. The read-only run
  of the app's own function against prod was the check that counted.
- Each rule was switched off once to see a test fail. One mutation survived at first (the tier
  ranking of the order), because the shuffle put the right puzzle first by luck; the test now
  records the tiers.

## Deferred

- The "own blunders are waiting" copy (first known edge).
- A difficulty measure for several-moves puzzles; a difficulty input for the foreign draw after
  onboarding; a difficulty label instead of a drop; keeping onboarding sessions off the Accuracy
  board; a curated tutorial set (all in CONTEXT.md).
- Threat Check: Maia's probability of the threat move. Validated and settled the same day in a
  separate session (SEED-261220-s7t, D1: a Maia cut at 15%), not part of this phase. The note this
  phase had added to that seed was dropped at the merge in favour of main's version.
