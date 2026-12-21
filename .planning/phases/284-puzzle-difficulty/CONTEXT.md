# Phase 284: Personalized Puzzles by difficulty (easy onboarding, no engine-only puzzles)

Promoted 2026-12-21 on the owner's "lock in 15% and promote the seed to a phase", from
SEED-261221-h3p (measurements, option history and the sample sheet live there). Branch
`phase/284-puzzle-difficulty`, main checkout. Backend session composition, one line of Hilda's
copy. No migration, no API change.

## Problem

Personalized Puzzles has no difficulty input. A new guest at the beginner level got a first puzzle
whose answer was an engine line (best c5 at -2.6 against b5 at +1.4), while Hilda's tour was still
explaining what a result is. Since #569 a guest lands on /train, so this is the first thing most
visitors do. The same kind of puzzle keeps coming after the tour, at every level, and teaches
nothing.

## Facts the decisions rest on (prod, 2026-12-21)

- **The measure is stored:** `game_flaws.maia_best_prob`, Maia's probability of the best move at
  the blunderer's rating. 98% of solved own puzzles carry it.
- **It predicts solving.** First attempts (about 7,400, about 300 users, owner excluded), share with
  a good move: only-one-move puzzles 30% below 5%, 37% at 5 to 15%, 45% at 15 to 30%, 57% at 30 to
  50%, 68% at 50 to 70%, 81% from 70% up. Several-moves puzzles 47% to 79% over the same buckets.
- **The facepalm score does not,** for blunders that gave material away (correlation with solving
  0.14 against 0.33 for the best-move probability on only-one-move puzzles).
- **It is relative to the level.** Only-one-move puzzles below 15% are solved 34%, 34% and 35% of
  the time below 1200, at 1200 to 1799 and from 1800 up, and are 11%, 11% and 9% of all puzzles.
- **A 50% cut** passes about 20% of puzzles and they are solved 75% of the time (55% without a cut).
- **Supply in the foreign draw** (in the rating band): 23 to 26% pass 50%; 9 to 11% also qualify as
  a first puzzle (only one move, wins material). About 0.2 servable in-band blunders come per
  sampled game.
- **Draw timing, server side:** today's band step (40 games, 0.1% sample) 150 to 175 ms; 300 games
  590 to 690 ms; a larger sample percentage adds time and no rows.
- **Tour state:** 189 users have at least one session and tour stage 0 (18 of them four or more
  sessions), 36 more are at stage 1 or 2. Tying a rule to the tour alone would put them on easy
  puzzles with no end.
- **Session size:** 6 by default, 3 to 30 in steps of 3. A 3-puzzle session has no red-herring slot,
  a 6-puzzle one has one.
- **Leaderboard:** the Accuracy board counts own puzzles and red herrings, never foreign ones, and
  qualifies a user at 20 solves.
- **Code:** composition is `train_repository._assemble_session_items` (own due items, own new
  blunders from `pool_entry_stmt`, herrings, then the foreign fill and a seeded shuffle; a first-ever
  session is reordered by `_first_session_order`). What is servable is one list,
  `train_pool.servable_blunder_predicates`, shared by the own pool and the foreign draw; the scan of
  due items repeats its blob predicates by hand.

## Decisions

D-01 to D-08 are the owner's (2026-12-21). D-09 onward are implementation decisions (Claude,
overridable).

- **D-01 Onboarding cut.** Every newly drawn puzzle of an onboarding session has a Maia best-move
  probability of 50% or more. At every player level, no facepalm input. (Facepalm 70% alone and
  Maia 30% with facepalm 70% were tried on the sample sheet the same day and dropped.)
- **D-02 The rule is tied to Hilda's tour.** A session is an onboarding session while the reveal
  tour is unfinished (`reveal_tour_stage` below 3), so a user who leaves after puzzle 2 gets easy
  puzzles for the rest of the tour. The whole session is covered, whatever its size.
- **D-03 First puzzle.** Puzzle 1 of an onboarding session is an only-one-move puzzle that wins
  material.
- **D-04 Own first.** A user with imported games gets their own blunders that pass the cut, topped
  up with blunders of similarly rated players that pass it.
- **D-05 No red herrings in an onboarding session.** They have no blunder and no best-move
  probability. The "several moves" example the tour order wants as puzzle 2 or 3 comes from an easy
  several-moves blunder.
- **D-06 Short supply keeps the session size.** If the draw finds too few puzzles above 50%, the
  remaining slots are filled with the highest best-move probabilities available.
- **D-07 Floor at every level, in every session:** no only-one-move puzzle with a best-move
  probability below 15%, own blunders included. About one puzzle in ten.
- **D-08 Nothing else changes.** The existing servability rules stay (20% expected score before the
  blunder, second-best move not winning). Blunder Check and Threat Check are not touched. No curated
  puzzle set.
- **D-09 A cap on D-02:** a session is an onboarding session only if the user has started at most
  two sessions before it (`ONBOARDING_MAX_PRIOR_SESSIONS = 2`). Reason: 225 existing users have
  sessions and an unfinished tour, and without a cap anyone could stay on easy own puzzles, which
  count on the Accuracy board, by never finishing the tour. Three sessions are enough for three
  tour parts.
- **D-10 What "wins material" means:** `material_missed > 0` and the blunder is a missed win by the
  facepalm type rule (`facepalm_type_of`), the one definition the app already has.
- **D-11 First-puzzle fallback:** easy only-one-move that wins material, then any easy
  only-one-move, then any only-one-move, then the shuffled order. If the user's own easy blunders
  hold no qualifying first puzzle, one slot goes to a foreign one (D-03 outranks D-04 for that slot).
- **D-12 Fill order under D-06:** own easy, foreign easy, then foreign below the cut by descending
  best-move probability, then own below the cut by descending probability. Own puzzles below the cut
  come last: the user meets them later anyway, and the foreign draw's next-best is usually close to
  50%. A blunder without a stored probability ranks below every scored one.
- **D-13 Due repeats are exempt from D-01.** A repeat that is due in an onboarding session (possible
  from the second session on) is served as scheduled. It is subject to D-07 like every puzzle.
- **D-14 The floor is a servability rule.** `difficulty_floor_admissible` joins
  `servable_blunder_predicates` and the due scan, written like `dead_band_admissible`: read live
  from the flaw row, never stored on the item. An own blunder below the floor never enters the pool;
  an item already tracked is skipped at every composition and keeps its status and due date. A row
  without a stored probability passes (a floor cannot prove "hard" from a NULL).
- **D-15 "Only one move" in SQL** is the classifier's rule (`classify_puzzle_type`): best minus
  second-best expected score of at least `SHARP_GAP_ES`.
- **D-16 The onboarding foreign draw reads 300 games** instead of 40 in its band step (same 0.1%
  sample), about 0.65 s on prod, once or at most three times per account. The 0.5 s budget of
  `train_foreign.py` keeps applying to every other draw; the onboarding band step gets 1.0 s. The
  nearest-first second step keeps its shape.
- **D-17 No leaderboard change.** D-07 applies to everyone and moves nobody's relative standing.
  Onboarding puzzles from own games count on the Accuracy board; with D-09 that is at most three
  sessions per account.
- **D-18 Hilda says it once,** in the intro welcome of the first session (the only place the intro
  runs), inside the 145-character budget: the first puzzles are easy ones. No API field: the intro
  runs exactly when the first session is an onboarding session.
- **D-19 History is not rewritten.** Open sessions keep their puzzles. Tracked items below the
  floor are not deleted or parked.

## Deferred

- A difficulty measure for several-moves puzzles (the Maia probability of all good moves together
  is not stored; the best-move probability understates how easy they are).
- A facepalm or difficulty input for the foreign draw after onboarding, beyond D-07.
- Threat Check: Maia's probability of the threat move (SEED-261220-s7t; settled there on 2026-12-21 as a Maia cut, outside this phase).
- Showing a difficulty label on a puzzle instead of dropping it.
- Excluding onboarding sessions from the Accuracy board.
- A curated tutorial set (needs the static puzzle source Phase 263 D-03 deleted).

## Acceptance criteria

1. **Onboarding session, no own games.** With enough supply, every puzzle of a first session is a
   foreign blunder with `maia_best_prob >= 0.5`. Test: composition test on the real foreign draw.
2. **First puzzle.** Puzzle 1 of an onboarding session is an only-one-move puzzle that wins
   material whenever the candidates hold one; the fallback tiers of D-11 apply in order. Tests: the
   ordering function (unit) and one composition test.
3. **No red herring** in an onboarding session of 6 puzzles while the herring pool has rows. Test.
4. **Own first.** A user with own blunders above and below the cut gets the ones above it, and
   foreign easy puzzles before any own one below it. Test.
5. **First puzzle from a foreign game** when the own easy blunders hold none that qualifies and the
   foreign draw does (D-11). Test.
6. **Short supply.** With fewer easy candidates than slots the session keeps its size and is filled
   in the order of D-12. Test.
7. **End of onboarding.** A session composed with `reveal_tour_stage = 3`, or as the fourth session
   with the tour unfinished, is a normal one: herring slots, no 50% cut. Test.
8. **Due repeats** in an onboarding session are served as scheduled. Test.
9. **Floor.** An only-one-move blunder with `maia_best_prob < 0.15` is served from none of: the own
   pool, the due scan, the foreign draw. A several-moves blunder below 15% and a blunder without a
   stored probability are still served. Tests: the predicate against the database, one test per
   read path.
10. **Existing behaviour holds.** The full backend suite passes with onboarding switched off in the
    tests that are about normal composition (they state the tour as finished, no test is deleted to
    make room).
11. **Hilda's line.** Both welcome variants say the first puzzles are easy and stay within
    `STEPPER_COPY_MAX_CHARS`. Test: the copy budget test. Manual: the intro at 375x647 without
    scrolling, in the running app.
12. **In the running app.** A new guest starts a first session on dev: the puzzles served carry
    `maia_best_prob >= 0.5` in the dev database, puzzle 1 is an only-one-move puzzle, no herring.
    Manual, by Claude, with the session's rows read back from the database.
13. **Timing on prod.** The onboarding band step stays under 1.0 s server side at the three levels
    (590 to 690 ms measured before the build with `temp/train-easy-draw/time_onboarding_draw.py`).
    Re-measured before the merge on the final statement. Owner leg after the deploy: `UAT.md`.
14. **Outcome, read later (UAT.md):** first-session completion and the share of good moves on
    puzzle 1 for first sessions after the release, against the SEED-200 funnel and the 57% of today.

## Build notes (2026-12-21, before the close)

Built on the branch in `dfe456379`. Closed the same day: see `SUMMARY.md` for the final evidence
and the review, `UAT.md` for the open legs. The notes below are the state before the review.

Evidence so far:

- **1 to 9:** `tests/repositories/test_train_onboarding.py` (19 tests) and
  `tests/services/test_train_onboarding.py` (28). Each rule was switched off once and a test went
  red: the floor, the onboarding rule, the session cap, the first-puzzle preference of the
  foreign pick, the best-available fill, the own fallback, the slot left to a foreign first
  puzzle, the own first puzzle, the tier ranking of the order, the easy filter.
- **10:** full backend suite 8,522 passed, 8 skipped. **Deviation:** normal composition is stated
  by an autouse conftest fixture (`_no_onboarding_sessions`, the `_stub_foreign_draw` pattern),
  not per test; onboarding tests opt in with `onboarding_sessions`. The two guest router tests
  opt in, since onboarding is what a new guest gets.
- **11:** copy tests pass, frontend build, lint and knip clean. In the app at 371x643 (a
  375x647 iframe less its border): the no-own welcome is 163 characters, five lines, no scroll,
  nothing clipped. The own-games welcome is 105 characters.
- **12, not met on dev as written:** a new guest at beginner level got 6 puzzles, no herring,
  puzzle 1 an only-one-move puzzle that wins material, the tour's first part after the solve.
  But only 1 of 6 had a best-move probability of 50% or more (0.49, 0.10, 0.13, 0.58, 0.21,
  0.10). Cause: the draw samples 0.1% of `games`; dev has 166k games, 12k of them analysed, so
  the sample held two easy blunders and the session was filled under D-06. The same code run
  read-only against prod (`temp/train-easy-draw/onboarding_draw_check.py`, the app's own
  `_backfill_foreign_blunders`): 15 of 15 draws at the three levels gave 6 of 6 puzzles above
  50% and a first puzzle of the top tier, from the band step alone.
- **13, before deploy:** in those 15 draws the band statement took 662 to 928 ms wall clock
  through the tunnel (267 to 360 rows). The nearest step never ran.

Known edges:

- D-11 (fixed in the close, review finding 2): the slot left open for a foreign first puzzle was
  filled by any foreign puzzle. It now goes back to the own easy blunder unless the draw returns
  a puzzle of the top tier.
- D-18: the intro runs while `intro_seen_at` is NULL, not strictly in the first session. On prod
  29 users have three or more sessions and have not seen it; if they open it, Hilda says "easy"
  before a normal session.
- A small table starves the draw (see 12). Prod is far from it; a fresh self-hosted install is not.
