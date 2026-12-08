# Phase 280: A second and third chance at a missed Blunder Check blunder (SEED-261208-q7m)

Promoted 2026-12-08 on the owner's "create a seed, promote to a phase and implement in a worktree
from main". Worktree `../flawchess-280`, branch `phase/280-blunder-check-second-chances`. Backend
(one migration on `blunder_check_windows`), a small frontend change (one feedback line). Phase 273
stays open in the main checkout.

## Problem

See the seed. In short: a Blunder Check sequence is served once. 41% of main-arm blunders are let
through, and the player never gets to show they would catch that blunder now.

## Facts the decisions rest on (2026-12-08)

- `served_for_games` and `_unserved_qualifying_blunder_exists` make serve-once a hard rule for the
  fresh composer: a `(user, game, blunder_ply)` with any window is never composed again. A repeat
  therefore needs its own path; the fresh path stays as it is.
- `judge_game` turns a stored blunder into a `BlunderCandidate` with `max_position` (the latest
  window position it fits) and the plies before it, so a window can be built around a named blunder
  at any position up to that maximum.
- A blunder window's score snapshot is all-or-nothing with `selection_arm` (CHECK constraints), and
  `scripts/blunder_check/caught_rate.py` reads `selection_arm` to calibrate the score. A repeat is
  easier than a first attempt, so it must not be read as a main-arm or exploration-arm window.
- `expire_stale_sessions` deletes the never-started windows of an expired session. A started window
  without an outcome can stay behind.
- The solution of a caught or missed window already carries a feedback paragraph
  (`SolutionCopy.feedback.lines`); a false alarm's solution never names the unreached blunder.
- Cross-mode cooldown: a flaw attempted as a puzzle in the last 7 local days is not composed as an
  own blunder (`puzzle_cooled_pairs`), and a started blunder window cools the flaw for puzzles.
- The Alembic head on `main` is `e8b2c6f4a913` (Phase 278). Phase 273's open branch has a migration
  on the same parent.

## Decisions

Seed decisions 1 to 9 (owner, 2026-12-08) are carried as D-01 to D-09. D-10 onward are
implementation decisions (Claude, overridable).

- **D-01 Eligible**: outcome MISSED, stored `facepalm_score >= FACEPALM_SCORE_MIN` (0.70), own and
  foreign.
- **D-02 Three chances**: `MAX_ATTEMPTS = 3`. Gaps by the attempt that was missed: 7 days after the
  first, 14 days after the second (`REPEAT_GAP_DAYS`), measured from the window's `ended_at` to the
  compose time (`now_utc`, so the dev clock moves it).
- **D-03 Caught ends it, a third miss ends it.** No state beyond the windows themselves.
- **D-04 No queue table.** One new column: `blunder_check_windows.attempt` (1 for a first serve, 2
  or 3 for a repeat).
- **D-05 Cap**: a compose of `n` sequences gets `floor(n / 6)` repeats plus one more with
  probability `frac(n / 6)` (`REPEAT_SHARE`), so six sequences hold exactly one. Repeats take
  blunder slots only, drawn at random among them. Order of the due list: own first, then stored
  score descending, then the oldest miss.
- **D-06 Re-drawn**: the repeat's shape is one draw over the (length, position) pairs of an
  ordinary blunder shape at their ordinary probabilities, limited to the positions the blunder
  fits and, when another one fits, without the missed attempt's position. A blunder that only fits
  the missed position is served there again. (Changed during implementation: the first form drew
  ordinary shapes until one fitted, which fell back to the missed position in about one case in
  ten even when another position fitted.)
- **D-07 Points as normal**: a repeat scores and counts on the boards like any sequence.
- **D-08 Unlabelled in play.** No play-time payload carries the attempt. The solution of a caught
  or missed repeat carries `second_chance` (the attempt and the date of the first miss) and the
  feedback paragraph gets one line. A false alarm's solution says nothing: the blunder was not
  reached and comes back.
- **D-09 The existing misses count.** The migration sets `attempt = 1` on every row; the due query
  needs nothing else.
- **D-10 The score decides, not the arm.** An exploration-arm miss whose stored score is at least
  0.70 repeats. Confirmed by the owner on 2026-12-08 under one condition: "the exploration arm
  stays clean for later analysis; repetition is fine only if it does not count as an experimental
  trial". That holds: a repeat is stored under the repeat arm (D-11) and never as an exploration
  row, the first trial's row is not written, repeat slots are sampled without regard to the arm
  (so the exploration share among fresh blunder windows and the stored `arm_probability` are
  unchanged), and `caught_rate.py` reads first serves only. Test:
  `test_repeat_of_an_exploration_arm_miss_is_no_exploration_trial`. A window without a snapshot
  (before Phase 261) never repeats. The blunder must also still score at least 0.70 live (D-15)
  and still pass the judge at compose time.
- **D-11 A repeat is its own arm.** `WindowArm.REPEAT = 2`, `arm_probability` 1.0 (not a draw
  between arms). Readers that filter on main or exploration skip repeats without a change;
  `caught_rate.py` is taught to skip them explicitly. A repeat always carries a snapshot (the
  feedback needs it); one that cannot be snapshotted is not served. CHECK:
  `(attempt > 1) = (selection_arm = 2)`.
- **D-12 What uses up a chance**: an ended repeat, whatever its outcome. A catch at any attempt
  ends the chain, and of two rows with the same attempt number the newer one counts (a started
  repeat can stay behind unended in an expired session and be ended later by a stale tab; review
  finding). A false alarm before the
  blunder counts as not caught and the next chance follows after that attempt's gap. A repeat that
  was composed but never ended does not count, unless its session is still open (then it blocks a
  second copy, for example when the session is extended).
- **D-13 The game must still exist.** A missed window whose game was deleted (`game_id` NULL) is
  not repeated: the re-draw needs the game.
- **D-14 Cross-mode cooldown applies**: a due repeat whose flaw was attempted as a puzzle inside
  the cooldown waits.
- **D-15 Candidates per compose**: the due query leaves out what can no longer be served for a
  known reason: the stored blunder must still exist as a blunder in a fully evaluated game and
  still score at least 0.70 live. The composer reads the list in pages of four times the largest
  possible quota, at most three pages, so a few due blunders the judge no longer accepts do not block
  the ones behind them (12 of them at the head of a six-sequence session's list still would). (Changed after the review: the first form checked the live score in Python
  on one page, so re-scored blunders stayed at the head of the list for good.)
- **D-16 Copy** (owner spot-check before merge):
  - second chance, caught: "Second chance taken: you missed this blunder on Nov 30."
  - second chance, missed: "You missed this blunder before, on Nov 30. It comes back once more."
  - third chance, caught: "Third chance taken: this blunder got away twice before."
  - third chance, missed: "This blunder got away for the third time. It won't come back."
  The third-chance lines say "got away", not "you missed": the second chance may have ended on a
  false alarm before the blunder (D-12), which is no miss (review finding).
  The line stands before the hard-to-catch line. Without a date (the game was deleted): "...
  you missed this blunder before." The day is written like the app's other short dates.

## Deferred

- A counter ("blind spots fixed: 12 of 30") on the stats or end screen.
- A line on the first miss that promises the repeat.
- Tuning the gaps from the recall measurement (seed open question; data about three weeks after
  the release).

## Acceptance criteria

| # | Outcome | Check |
|---|---------|-------|
| AC-1 | A missed blunder at 0.70 or more is composed again once 7 days have passed, with `attempt = 2` and the repeat arm; not before | selection tests (due and not yet due) |
| AC-2 | A missed second chance comes back after 14 days as `attempt = 3`; a missed third never; a caught repeat never | selection tests |
| AC-3 | Caught, cleared and false-alarm first attempts never repeat; neither does a miss below 0.70 or one without a snapshot | selection tests; the existing serve-once tests stay green |
| AC-3b | A blunder that no longer scores 0.70 live, or whose game is not fully evaluated, is not due; due blunders the judge rejects do not block the ones behind them; two ended rows of one attempt read as one chain | repository and selection tests, router test (stale tab) |
| AC-4 | The quota is `floor(n/6)` plus a `frac` draw, repeats sit in blunder slots only, never more than the quota | unit test of the quota, selection test with a long due list |
| AC-5 | Due order: own before foreign, then the higher score, then the older miss | repository test |
| AC-6 | The repeat is drawn at another blunder position when the game allows it and falls back when it does not | unit tests of the shape draw (both cases), selection test (another position) |
| AC-7 | A due repeat inside the puzzle cooldown is not composed | selection test |
| AC-8 | A never-ended repeat of an expired session does not use the chance; one in the open session blocks a second copy; a false alarm in a repeat uses the chance and the next one follows | repository tests |
| AC-9 | The solution of a caught or missed repeat carries `second_chance` with the attempt and the first-miss time; a first attempt and a false alarm carry none; the start and answer payloads have no such field | router tests |
| AC-10 | The four feedback lines render, before the hard-to-catch line | frontend unit tests |
| AC-11 | `caught_rate.py` leaves repeats out | script test |
| AC-12 | The migration upgrades and downgrades (the downgrade keeps repeat windows, as main-arm rows); existing rows read `attempt = 1`; the CHECKs reject an attempt outside 1..3 and a repeat without the repeat arm | migration test, constraint tests |
| AC-13 | End to end through the API with the dev clock: miss a blunder, move the clock 8 days, start a session, the same blunder is served and its solution says "second chance" | router test |
| AC-14 | The due query on prod data: the backlog size at ship and the query cost | read-only query on prod, numbers in SUMMARY |
| AC-15 | The running app shows the line on a repeat | browser UAT (needs a dev DB on this branch's migration head, see SUMMARY) |
