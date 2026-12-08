# Phase 280 Summary: a second and third chance at a missed Blunder Check blunder

Closed 2026-12-08. Backend, one migration, a small frontend change. Branch
`phase/280-blunder-check-second-chances` (worktree `../flawchess-280`), squash-merged to `main`.
Seed: SEED-261208-q7m.

## What shipped

- **Repeats**: a Blunder Check blunder the player let through, with a stored facepalm score of at
  least 0.70, is due again 7 days after the miss and once more 14 days after a second miss. A catch
  ends it, a third miss drops it. Own and foreign blunders alike. Nothing else repeats and there is
  no archive or mastered state.
- **No queue table**: what is due is read from `blunder_check_windows` (`due_repeats`). One new
  column, `attempt` (1 for a first serve, 2 or 3 for a repeat), and a third arm value,
  `WindowArm.REPEAT = 2`, with two CHECKs (`attempt BETWEEN 1 AND 3`, a repeat carries the repeat arm
  and a first serve never does). Migration `f1a3c5e7b280`.
- **Session mix**: repeats take `floor(n / 6)` blunder slots of a compose of `n` sequences, plus one
  more with probability `frac(n / 6)`; six sequences hold exactly one. They sit in blunder slots
  only, drawn at random among them. Due order: own first, then the higher stored score, then the
  older miss.
- **Re-drawn**: the repeat's shape is one weighted draw over the ordinary (length, position) pairs
  the blunder fits, without the missed attempt's position when another one fits.
- **Unlabelled in play, named afterwards**: no play-time payload carries the attempt. The solution of
  a caught or missed repeat carries `second_chance` (attempt and the time of the first miss) and the
  feedback paragraph gets one line before the hard-to-catch line.
- **The exploration arm stays clean** (owner, 2026-12-08): a repeat is stored under the repeat arm
  whatever arm first drew the blunder, the first trial's row is not written, repeat slots are sampled
  without looking at the arm, and `scripts/blunder_check/caught_rate.py` reads first serves only.
- **Admin difficulty card** (`fetch_blunder_check_difficulty`) reads first serves only.

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| AC-1 | Missed blunder at 0.70 or more is composed again after 7 days as attempt 2 under the repeat arm; not before | pass | `tests/services/test_blunder_check_repeats.py`: `test_missed_blunder_is_served_again_after_the_first_gap`, `test_missed_blunder_is_not_served_again_before_the_gap`, `test_repeat_window_is_stored_with_its_attempt_and_the_repeat_arm` |
| AC-2 | Missed second chance returns after 14 days as attempt 3; a missed third never; a caught repeat never | pass | `test_chain_of_attempts` (5 cases), `test_gap_mapping_covers_every_attempt_but_the_last` |
| AC-3 | Caught, cleared and false-alarm first attempts never repeat; neither does a miss below 0.70 or one without a snapshot | pass | `test_only_missed_blunders_at_the_cut_repeat` (4 cases); the serve-once tests in `tests/services/test_blunder_check_selection.py` pass unchanged |
| AC-3b | Not due when the live score is below 0.70 or the game is not fully evaluated; rejected due blunders do not block the ones behind them; two ended rows of one attempt read as one chain | pass | `test_blunder_that_now_scores_below_the_cut_is_not_repeated`, `test_another_qualifying_blunder_in_the_game_does_not_keep_a_missed_one_due`, `test_missed_blunder_that_is_no_longer_a_blunder_is_not_due`, `test_missed_blunder_of_a_game_that_is_not_fully_evaluated_is_not_due`, `test_due_blunders_the_judge_rejects_do_not_block_the_ones_behind_them`, `test_two_ended_copies_of_one_attempt_read_as_one_chain` (3 cases), `tests/routers/test_blunder_check_second_chance.py` › `test_stale_tab_ending_an_expired_repeat_does_not_reopen_a_caught_chain` |
| AC-4 | Quota `floor(n/6)` plus a `frac` draw, blunder slots only, never more than the quota | pass | `test_quota_is_one_per_six_sequences_without_a_draw`, `test_fractional_quota_is_rounded_at_random_around_the_share`, `test_session_holds_no_more_repeats_than_the_quota_and_takes_the_top_of_the_list`, `test_repeats_never_take_a_herring_slot` |
| AC-5 | Due order: own, then score, then age | pass | `test_due_order_is_own_first_then_score_then_age` |
| AC-6 | Re-drawn at another blunder position when the game allows it, fallback when not | pass | `test_repeat_shape_avoids_the_missed_position_when_the_blunder_fits_elsewhere`, `test_repeat_shape_stays_within_the_positions_the_blunder_fits`, `test_repeat_shape_falls_back_to_the_only_position_that_fits`, `test_repeat_window_starts_at_another_move_than_the_missed_one` (4 seeds). The fallback has a unit test only. In the browser run the repeats were drawn at positions 2 (missed at 4), 1 (missed at 2) and 2 (missed at 1) |
| AC-7 | A due repeat inside the puzzle cooldown waits | pass | `test_repeat_inside_the_puzzle_cooldown_waits` |
| AC-8 | Never-ended repeat of an expired session does not use the chance; one in the open session blocks a second copy; a false alarm in a repeat uses the chance | pass | `test_chain_of_attempts`, `test_pending_repeat_in_the_open_session_blocks_a_second_copy` (repository level, not through a session extension), `test_false_alarm_in_a_repeat_says_nothing_about_the_second_chance` (the third chance follows) |
| AC-9 | Solution of a caught or missed repeat carries `second_chance`; a first attempt and a false alarm carry none; start and answer payloads have no such field | pass | `tests/routers/test_blunder_check_second_chance.py` (4 tests, the key sets of the start and answer payloads are asserted), `tests/routers/test_blunder_check_solution.py` |
| AC-10 | The four feedback lines render before the hard-to-catch line | pass | `frontend/src/lib/__tests__/blunderCheckSolution.test.ts` (the four lines, the line without a date, the order), `BlunderCheckSolution.test.tsx` › "tells a caught repeat that it was a second chance (Phase 280)" |
| AC-11 | `caught_rate.py` leaves repeats out | pass | `tests/scripts/test_caught_rate.py` › `test_statement_reads_first_serves_only` (asserts the bound value) |
| AC-12 | Migration up and down, existing rows read `attempt = 1`, CHECKs reject bad rows | pass | `tests/test_phase_280_migration.py` (2 tests), `test_attempt_constraints_reject_inconsistent_rows`, `tests/repositories/test_blunder_check_window_snapshot.py` › `test_malformed_snapshot_is_rejected` (arm 3, repeat arm on a first serve). `alembic upgrade head` on an empty database ran through to `f1a3c5e7b280` (the UAT database) |
| AC-13 | End to end through the API with the dev clock | pass | `test_missed_blunder_returns_as_a_second_chance_and_a_catch_ends_it`, `test_two_misses_lead_to_a_third_chance_and_no_fourth` |
| AC-14 | Backlog at ship and the query cost on prod | pass | read-only on prod, 2026-12-08: 546 eligible misses of non-guest users, 301 past the 7-day gap, 39 users with something due (median 4, maximum 35), 135 of the due ones own blunders. The due query with the chain and live-blunder conditions for the user with the longest list: 56.9 ms cold (250 buffers read), 4 rows; 1.6 ms without the live-blunder condition |
| AC-15 | The running app shows the line on a repeat | pass | browser UAT, see below |

## Browser UAT (2026-12-08)

Run by Claude in Chrome against this branch: a throwaway database `flawchess_uat_280` on the dev
Postgres, migrated with `alembic upgrade head`, a second backend on :8002 and a second Vite dev
server on :5180 (the shared dev database is on Phase 273's migration and was not touched). One beta
user with 16 seeded own games and a second user with 12. All of it was removed afterwards.

1. Session 1 (real clock): six sequences, all answered "Good". Four blunders missed, two herrings
   cleared.
2. Dev clock +8 days, new session: position 0 was a repeat of the first miss (attempt 2, repeat arm,
   blunder at position 2 instead of 4). Ready copy and prompts were the ordinary ones. Caught. The
   verdict showed "Second chance taken: you missed this blunder on Dec 8."
   (`temp/280/uat-second-chance-caught.jpg`). The first serve of that blunder was an exploration-arm
   window (arm 1, probability 0.2); its row is unchanged and the repeat is stored under arm 2.
3. Dev clock +10 days, new session: the caught blunder did not return. Position 2 was a repeat of the
   second miss. Missed again: "You missed this blunder before, on Dec 8. It comes back once more."
   (`temp/280/uat-second-chance-missed.jpg`).
4. The two other due blunders were postponed by hand in the UAT database, dev clock +25 days, new
   session: position 0 was the third chance (attempt 3). Caught: "Third chance taken: this blunder
   got away twice before." (`temp/280/uat-third-chance-caught.jpg`).

The stored rows of the two chains are in `temp/280/uat-windows.txt`.

Not seen in the browser: the missed third chance ("This blunder got away for the third time. It
won't come back.") and the line without a date; both are covered by the frontend unit tests.

## Review

Two independent reviewers, each given named claims to attack (a migration and selection logic).

**First review** (the whole phase, nine claims): eight held, one was refuted with a repro.

- A caught blunder could come back: a started repeat left in an expired session could be ended by a
  stale tab after the blunder had been composed again with the same attempt number. Fixed: the due
  query reads the chain (`_caught_in_chain`, row-id tie-break in `_later_attempt_exists`).
- Blunders that could no longer be served stayed at the head of the due list for good. Fixed: the
  live score and the fully-evaluated gate are in the due query (`_still_a_facepalm_blunder`) and the
  composer pages through the list (`REPEAT_MAX_PAGES`).
- The third-chance copy said "you missed this blunder twice before", which is wrong after a false
  alarm in the second chance. Reworded to "got away".
- The admin difficulty card pooled repeats. Fixed.
- `caught_rate` test asserted only the column name. Fixed.
- The migration docstring now says what a downgrade followed by an upgrade does to repeat rows.

Each fix was proven by reverting it and watching a test fail (20 reverts across the phase, each
with at least one failing test).

**Second review** (the fix commit, six claims): all six held, no defect found. It checked the
chain logic by enumerating 512 chains (two copies of attempt 2 and of attempt 3, every outcome and
session status, either id order) against a reference model of D-12, and reverted each fix on its
own. Closed from its findings:

- Two conditions of the live-blunder check had no test (the ply correlation and the severity).
  Added `test_another_qualifying_blunder_in_the_game_does_not_keep_a_missed_one_due` and
  `test_missed_blunder_that_is_no_longer_a_blunder_is_not_due`, each proven by reverting its
  condition.
- The comment on the page limit claimed more than it does. It now says the limit: 12 rejected
  blunders at the head of a six-sequence session's list still block the rest.
- The admin card's note and the query docstring now say that second and third chances are left out.
- The migration docstring described the downgrade-then-upgrade case wrongly.

Accepted and not changed (see Deferred): the gap of a chain with two copies of one attempt runs from
the newer row, and a chain can hold more than three ended windows when a stale tab ends a copy.

## Deviations from CONTEXT

- **D-06**: the shape is one weighted draw over the allowed pairs, not a loop of ordinary draws. The
  loop fell back to the missed position in about one case in ten when another position fitted.
- **D-15**: the live score check moved from Python into the due query, and the composer reads up to
  three pages (review finding).
- **D-16**: the day is written "Nov 30", like the app's other short dates. The third-chance lines say
  "got away" (review finding).
- **Downgrade**: repeat windows are kept as main-arm rows, not deleted.

## Data canary

None. `blunder_check_windows.attempt` is written by the session composer, not by the import or
analysis pipeline, and it is NOT NULL with a default, so there is no fill rate to watch.

## What was learned

- A started window can outlive its session and be ended later (answers on an expired session are
  accepted since Phase 249). Any rule that reads "the latest attempt" from rows has to read the
  chain, not one row.
- A candidate that is skipped in Python but stays in the SQL result blocks a `LIMIT`ed list for good.
  Conditions that are permanent belong in the query.
- A browser UAT on a branch whose migration the shared dev database does not have works with a
  throwaway database on the dev Postgres, a second uvicorn (`DATABASE_URL`, `ENVIRONMENT`,
  `PYDANTIC_AI_MODEL_INSIGHTS=test` in the environment) and a Vite config that overrides the proxy.
  The synthetic click sequence picks a piece up on the Blunder Check board but does not drop it; real
  clicks (source, then target) work.

## Deferred

- A counter ("blind spots fixed: 12 of 30") on the stats or end screen.
- A line on the first miss that promises the repeat.
- Tuning the gaps from the recall measurement: catch rate and answer time on repeats against first
  serves (59% and 7.8 s on the blunder move today), readable about three weeks after the release.
- The due order. Own first, then the higher score: at about 1.4 repeats per session against 1.2 to
  1.7 new eligible misses, low-score foreign misses may never return. Oldest-first is the
  alternative. Kept as the owner accepted it; to revisit with the recall measurement.
- Phase 273's migration shares the parent `e8b2c6f4a913`: it must re-point its `down_revision` to
  `f1a3c5e7b280` before it merges.
- Stale copies (second review, low): when a started repeat outlives its session and a stale tab ends
  it later, the chain holds two ended windows of one attempt. The due list stays right, but both
  copies score, the next gap runs from the newer row and not from the later answer, and a chain can
  hold more than three ended windows. The cure would be to refuse answers on a window of an expired
  session when a newer window of the same blunder exists, which changes Phase 249 behaviour.
- The page limit of the due list (12 rejected blunders for a six-sequence session). A judge rule
  change that rejects served blunders in bulk needs its condition added to the due query.
- **Owner copy spot-check**: the four lines were approved as written on 2026-12-08.
