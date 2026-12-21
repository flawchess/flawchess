# Phase 285: Threat Check does not ask threat questions nobody can answer

Promoted 2026-12-21 on the owner's "Promote SEED-261220-s7t to Phase 285 and implement it", from
SEED-261220-s7t (measurements, alternatives and the option history live there). Branch
`phase/285-threat-check-question-exclusions`, main checkout. Backend only: two rules in the Threat
Check preparation, one migration, a rules version bump, the regrade and the two operator scripts.
No API change, no UI change.

## Problem

One kind of threat question is failed by nearly everyone at every rating: a key without a paying
capture, without a mate and with a forced win of a pawn at most is caught 14 to 15% of the time
(101 and 169 answers), and the rate does not rise with the level. It is the largest single source
of lost points and of Disagree reports. A solution that is hard to follow even with the engine
teaches nothing (owner, 2026-12-21).

## Facts the decisions rest on

From the seed (prod, 2026-12-17 to 2026-12-21, 924 threat answers on 857 questions, 35 users):

- **Maia predicts catching.** Maia's probability of the key (summed over the accepted moves, on the
  null-move board, at the game player's pinned Elo): under 15% caught 7 to 8% (69 answers), 15 to
  30% caught 27%, 60% and up caught 78%. AUC 0.82, the best single measure.
- **Maia does not explain the class.** Engine-only keys are caught 15% and one-pawn search wins 15%,
  and inside the class the rate stays low at every Maia probability. So the engine-only half gets a
  rule of its own.
- **Score estimate:** 66% today, about 73% with both rules. The owner's range is 60 to 75%.

Read for this phase (prod, 2026-12-21, rules version 7):

- **Stock:** 1,081 pool sequences no session holds, 119 pool sequences already served to somebody
  (still servable to others), 86 own sequences in sessions. 2,828 threat questions in the 1,081.
- **Engine-only in the 1,081:** 110 end on an engine-only key (10.2%), 75 more hold one in a lead
  question (6.9%); 48 of those 75 would keep three questions without it.
- **Pinned Elo:** every pool sequence has one. 10 of 326 own sequences have none (a game without a
  rating).
- **Maia in the app:** the backend image, CI and the dev environment install the `maia-inference`
  group; the backend loads one session at startup with one thread (about 80 ms per inference).
  The test suite does not start it, so `maia_engine.full_policy` returns None there.
- **Code:** a window is built by `threat_check_windows.build_anchored_window` (anchor first, then
  the lead walk), driven by `threat_check_prep.build_anchored`, which the app and `fill_pool.py`
  share. A lead ply the grader gives no question for is already played through and counted in the
  run of `MAX_PLAYED_THROUGH_MOVES`. A candidate that cost a search and built nothing is recorded in
  `threat_check_anchor_rejections` for good. The regrade (`threat_check_regrade.grade_window`)
  grades every stored question again and deletes a window with a question that is no longer asked,
  without a rejection.
- **The rule registry is fingerprinted:** any new UPPER_CASE constant of `threat_check_rules.py`
  that is not listed as irrelevant forces a version bump
  (`tests/services/test_threat_rules_version.py`).
- **The stub graders of the tests** return a threat verdict without lines, which reads as an
  engine-only key under D-02. They get a key line with a paying capture.

## Decisions

D-01 to D-04 are the owner's (seed, 2026-12-21). D-05 onward are implementation decisions (Claude,
overridable). D-10, D-11 and D-13 were put to the owner on 2026-12-21 and confirmed; see "Owner's
answers".

- **D-01 The Maia cut.** A threat question is not asked when Maia gives its key less than 15%: the
  probability summed over the accepted key moves, on the null-move board, at `responder_elo`.
- **D-02 Engine-only keys.** A threat question is not asked when its key holds no capture that pays
  on its own square, no mate and no forced material win. One-pawn wins found by the material search
  stay asked when they pass D-01.
- **D-03 Excluded, not regraded.** "Not asked" means: a lead position is played through like a
  position outside the eval band, and a sequence whose last question is hit is not built.
- **D-04 One round.** Both rules ship together under one rules version.
- **D-05 Where the rules sit.** In the preparation, after the verdict: a new module
  `app/services/threat_check_asking.py` holds the two rule functions and the `Asker` that the window
  builder and the regrade share. `threat_grader.py`, `threat_material.py` and `threat_overlay.py`
  are not touched, so verdicts, keys and the analysis-board arrows stay as they are.
- **D-06 D-02 in code.** The key lines are the verdict's lines of kind `threat`. The key is
  engine-only when none of them has `pays > 0`, a `mate_ply` or `material > 0`. This is the seed's
  SQL on the stored key. A registry switch `ENGINE_ONLY_KEYS_ASKED = False` puts the rule into the
  fingerprint.
- **D-07 D-01 in code.** `maia_engine.full_policy(null_move_board(board).fen(), elo)`, summed over
  `verdict.moves`; excluded below `THREAT_KEY_MIN_MAIA_PROB = 0.15` (at 0.15 it is asked). The Elo
  is the game's pinned Elo, the value a window stores as `responder_elo`; a game without a rating
  uses `DEFAULT_USER_LEVEL_ELO` (1500), as the seed's analysis did. The constant is separate from
  `HARD_SHARP_BEST_PROB_MIN` of Personalized Puzzles on purpose (a comment says so): the two
  numbers were set on different data and move independently.
- **D-08 Order and cost.** Verdicts "none" and "unclear" are asked without an inference. For a
  threat D-02 is checked first (it needs only the key); Maia runs only on what remains. No
  exemption for mates (seed default).
- **D-09 An excluded lead question is a played-through move in every respect.** It counts in the
  run of `MAX_PLAYED_THROUGH_MOVES` and it is not one of the `WINDOW_MIN_QUESTIONS`. The walk goes
  on past it to reach the drawn count, as it does past an ungraded ply. An excluded anchor is
  decided right after the anchor's grading, before any lead search: it costs that one search and
  one inference. Follows from D-03's wording; the seed assumed the same.
- **D-10 Storage (owner, 2026-12-21).** A new nullable JSONB column
  `threat_check_questions.maia_policy`: Maia's whole policy of the null-move position with the Elo
  it was read at, `{"elo": 1480, "probs": {"e7e5": 0.4123, ...}}`, probabilities rounded to four
  places. Written for every threat question that reaches D-01, NULL otherwise and on rows of
  before. Deferred like `evidence`: only the regrade and analyses read it. Reasons against the
  seed's default (a number per graded line inside `lines`): `lines` is the grader's output and is
  history once served, the regrade's "confirmed" path must not touch it, and a later round that
  changes a key would have no number for a move that was no graded line. The whole policy answers
  every later question (another cut, another key, the rank) without an inference, at about half a
  kilobyte per threat question.
- **D-11 Rejections (owner, 2026-12-21).** `threat_check_anchor_rejections` gets a nullable
  `rules_version`. NULL is a rejection by verdict, permanent as before. A candidate that a search
  was spent on and that only D-01 or D-02 turned down (the anchor itself, or a lead left too short
  by excluded questions) is recorded with the current rules version, and the candidate queries skip
  it only while that version is current. A later round that moves the cut bumps the version and
  the anchor is a candidate again, with no search spent on it in between. The alternative (record
  nothing) needs no column but searches such an anchor again whenever it is drawn, out of the same
  budget that builds own sequences.
- **D-12 Maia absent.** Every sequence ends on a threat question, so without Maia no sequence can
  be judged. A preparation in a process without a Maia session builds nothing, spends no search,
  rejects nothing, and reports it once per process (log line and a Sentry message). Sessions are
  then composed from the stock that exists. `fill_pool.py --execute` and `regrade_windows.py`
  start Maia themselves and refuse to run without it (exit 4). An inference that returns nothing
  during a run is treated like a failed search: the candidate builds nothing and is not rejected,
  a regraded window is "undecided".
- **D-13 The stock (owner, 2026-12-21).** `THREAT_REGRADE_FROM_VERSION` stays 7 and the
  existing regrade judges the unserved sequences. It reads a stored policy when the question has
  one and asks Maia otherwise, as it asks the engine for missing evidence, so the one-off Maia pass
  is the regrade run itself (about 2,800 inferences, roughly four minutes) and its results are
  stored. A sequence with an excluded question is deleted and `fill_pool.py` rebuilds what is
  missing: from the counts above and the seed's Maia shares about 30% of the 1,081, some 20 minutes
  of fill. Trimming an excluded lead question out of a stored sequence in place would save about a
  third of those and was left out: it rewrites a window's questions, which the regrade never does.
- **D-14 Regrade outcomes.** Unreferenced and of older rules: every question asked gives
  "regraded" with the policies stored; an excluded question gives "deleted", recorded per D-11
  when the anchor is the excluded one, never as a rejection by verdict. Referenced (served pool
  sequences, sequences in a prepared session): an excluded question gives "kept" (it stays on its
  version and is not served again, history untouched); otherwise "confirmed", which writes the
  evidence and the policies and never the key or the lines.
- **D-15 No inference inside a transaction.** The preparation's engine stage and the regrade's
  grading already hold no connection; the inference runs there, in a thread.
- **D-16 Rules version 8.** Bumped by hand, fingerprint pinned. The two new constants are
  fingerprinted. `MAX_PLAYED_THROUGH_MOVES` and `WINDOW_MIN_QUESTIONS` keep their values.
- **D-17 No generated TypeScript change.** The client never applies these rules, so
  `gen_threat_check_ts.py` mirrors neither constant. `trainRules.ts` ("win material or give mate")
  stays as it is and fits better than before.
- **D-18 Served history is not rewritten.** Open and completed sessions keep their keys, points and
  questions.

## Owner's answers

Asked 2026-12-21 with the alternatives named in each decision, all three answered as recommended:

- D-10: the whole policy in a new column (not a number per graded line, not the key sum alone).
- D-11: a versioned rejection (not "record nothing").
- D-13: regrade with Maia, then refill (not trimming in place, not a full rebuild). The owner is
  asked again before anything writes to prod.

## Deferred

- Excluding one-pawn wins (the seed's open question; waits for about 200 answers on one-pawn keys
  that pass the cut).
- A difficulty measure for "No threat" questions.
- The remaining candidates of SEED-261220-d5g (3, 4 and the solution copy of report 11).
- Any change to the analysis-board arrows.
- Trimming stored sequences in place (D-13).
- An exemption for mates below the cut (no data: 29 of 30 mate answers sit at 60% and up).

## Acceptance criteria

1. **Engine-only keys are not asked.** A key with a paying capture, a mate or a forced win of one
   pawn or more is asked; a key with none of them is not. Test: the rule function on graded lines.
2. **The Maia cut.** The key probability is the sum over the accepted moves on the null-move board
   at the pinned Elo; below 0.15 the question is not asked, at 0.15 it is. Tests: the rule with a
   stubbed policy, and the real model against the reconstruction of
   `temp/threat-check/maia-threat/maia_threat.py` (board from `start_fen` and the moves, null-move
   board, sum over the key) on stored questions.
3. **No inference where none is needed.** A "none" or "unclear" verdict and an engine-only key cost
   no inference. Test: a counting policy stub.
4. **An excluded lead question is played through.** The built window holds no question at that ply
   and its moves still run through it; a run of more than `MAX_PLAYED_THROUGH_MOVES` such moves ends
   the lead; fewer than `WINDOW_MIN_QUESTIONS` asked questions build nothing. Tests on the builder.
5. **An excluded anchor builds nothing** and costs one search and no lead search. Test.
6. **No permanent rejection by these rules.** A candidate turned down only by D-01 or D-02 is
   recorded with the rules version, is skipped while that version is current and is a candidate
   again under another one; a candidate rejected by verdict stays rejected. Tests against the
   database.
7. **The policy is stored.** Every threat question of a stored window carries `maia_policy`, other
   questions NULL, and the key sum read back from it is at least 0.15. Test.
8. **Maia absent.** A preparation without a Maia session stores no window, spends no search,
   records no rejection and reports once. `fill_pool.py --execute` and `regrade_windows.py` exit 4.
   Tests.
9. **Regrade.** An unserved window of version 7 with an excluded lead or anchor question is
   deleted without a rejection by verdict; one without is regraded to version 8 with its policies
   stored; a second regrade of stored policies runs no inference; a served window keeps its key,
   lines and points. Tests.
10. **The grader and the arrows are untouched.** `git diff main -- app/services/threat_grader.py
    app/services/threat_material.py app/services/threat_overlay.py` is empty, and the overlay
    tests pass unchanged. Named check.
11. **Rules version.** `THREAT_RULES_VERSION` is 8 and its fingerprint is pinned. Test.
12. **No inference inside a transaction.** Test, next to
    `tests/routers/test_threat_check_search_outside_tx.py`.
13. **Supply is measured.** Own sequences per 100 own blunders under version 8 (method of
    `reports/threat-check/supply-rules-2026-12-20.md`, 13.5 under version 6; the seed expects about
    12 before the Maia cut), and the share of the version-7 stock that survives each rule and both
    (the seed's table: 87.6% of pool sequences for D-02 alone). Named check, numbers in SUMMARY.
14. **The drill still plays.** A session of version-8 sequences is played in the running app,
    including one that plays through an excluded position. Named check (browser).
15. **Gate.** `bin/pre_merge_gate.sh` is green.

## Owner steps (not started without the owner's word)

- After the deploy: `regrade_windows.py --db prod --execute` (writes prod, includes the Maia pass),
  then `fill_pool.py --db prod --execute`.
- The squash-merge and the deploy.
