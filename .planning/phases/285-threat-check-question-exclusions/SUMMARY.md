# Phase 285 Summary: Threat Check question exclusions

Built and closed on 2026-12-21 on the branch `phase/285-threat-check-question-exclusions` from
SEED-261220-s7t. Decisions D-01 to D-18 and criteria 1 to 15 in `CONTEXT.md`, open legs in
`UAT.md`. Not deployed. Rules version 8.

## What shipped

- **Two rules for which threat questions are asked** (`app/services/threat_check_asking.py`).
  A question with the verdict "threat" is not asked when its key is engine-only (no key line
  holds a capture that pays on its own square, a mate or a forced material win), or when Maia
  gives the key less than 15% (`THREAT_KEY_MIN_MAIA_PROB`, summed over the accepted moves, on the
  null-move board, at the game player's pinned Elo; 1500 when the window has none). The
  engine-only rule is checked first and costs no inference; "none" and "unclear" positions are
  asked as before, without an inference.
- **The builder plays an excluded lead position through** like one outside the eval band: it
  counts in the run of `MAX_PLAYED_THROUGH_MOVES`, it is no question, the walk goes on behind it.
  An excluded anchor builds nothing, decided right after its one search.
- **Maia's whole policy is stored with every threat question** (`threat_check_questions.
  maia_policy`, JSONB, `{"elo", "probs"}` rounded to four places; the decision is made on the
  rounded values). A later round reads it instead of asking Maia again.
- **No permanent rejection by these rules.** `threat_check_anchor_rejections.rules_version`:
  NULL is a rejection by verdict, for good; a version is an exclusion, which counts only while
  that version is current. A verdict rejection is never weakened by a later exclusion.
- **The regrade applies the rules** to the stored sequences of version 7: an unserved sequence
  with a question that is no longer asked is deleted (an excluded anchor is recorded with the
  version), the others are regraded in place with their policies stored. A sequence a session
  holds keeps key, lines and points.
- **Maia absent:** nothing is built, no search is spent, nothing is rejected, one log line and
  one Sentry message per process. `fill_pool.py --execute` and `regrade_windows.py` (both modes)
  refuse with exit 4. An inference without an answer is treated like a failed search.
- **Both operator scripts refuse a database behind the checkout's migrations** (exit 4, before
  any other read). Not in CONTEXT; see Deviations.
- Migration `e8b0c2d4f6a1` (two nullable columns, no backfill, no index). No API change, no
  frontend change, no generated TypeScript change.

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Engine-only keys are not asked | met | `tests/services/test_threat_check_asking.py::test_a_key_is_engine_only_without_a_paying_capture_a_mate_or_a_forced_win` (parametrized), `::test_one_concrete_key_line_is_enough`, `::test_only_the_key_lines_count`, `::test_an_engine_only_key_is_not_asked`, `::test_the_switch_asks_engine_only_keys_again` |
| 2 | The Maia cut | met | same file: `test_the_key_probability_is_the_sum_over_the_accepted_moves`, `test_a_key_below_the_cut_is_not_asked` (asked at exactly 0.15), `test_two_key_moves_pass_the_cut_together`, `test_maia_reads_the_null_move_board_at_the_pinned_elo`, `test_a_game_without_a_rating_is_read_at_the_default_level`, `test_the_decision_is_made_on_the_stored_rounding`; `::test_the_key_probability_matches_the_seeds_analysis` runs the real model on ten stored prod questions (`tests/fixtures/threat_check/maia_key_reference.json`) and matches the seed's `answers.csv` within 2e-4, four below the cut and six at or above |
| 3 | No inference where none is needed | met | same file, counting policy stub: `test_a_question_without_a_threat_is_asked_without_maia` (none, unclear), `test_an_engine_only_key_is_not_asked`, `test_a_stored_policy_of_the_same_elo_saves_the_inference` |
| 4 | An excluded lead question is played through | met | `tests/services/test_threat_check_windows.py::test_an_excluded_lead_question_is_played_through`, `::test_a_run_of_excluded_questions_ends_the_lead` (both rules), `::test_excluded_skipped_and_ungraded_moves_count_in_one_run`, `::test_an_excluded_question_is_none_of_the_minimum`, `::test_the_maia_cut_plays_a_lead_question_through` (the Maia asker itself) |
| 5 | An excluded anchor builds nothing, one search | met | `::test_an_excluded_anchor_builds_nothing_and_costs_one_search` (both rules) |
| 6 | No permanent rejection by these rules | met | `tests/routers/test_threat_check_exclusions.py`: `test_an_excluded_anchor_is_recorded_with_the_rules_version` (skipped while current, a candidate again under another version), `test_a_lead_left_too_short_by_an_exclusion_is_recorded_the_same_way`, `test_a_rejection_by_verdict_stays_for_good`, `test_an_exclusion_never_weakens_a_rejection_by_verdict`, `test_the_fill_script_stores_exclusions_apart_from_rejections` |
| 7 | The policy is stored | met | `test_a_stored_window_carries_the_policy_of_its_threat_questions` (SQL NULL on the other questions, key sum at or above the cut), `test_the_serving_queries_do_not_load_the_policy`. Dev rows of the browser run: key sums 0.369 to 0.952 on the eight threat questions, NULL on the three others |
| 8 | Maia absent | met | `test_without_maia_a_preparation_builds_nothing_and_says_so_once`, `test_without_maia_the_shared_build_spends_no_search`, `test_an_inference_without_an_answer_rejects_nothing`, `test_the_fill_script_refuses_to_run_without_maia`, `test_the_regrade_script_refuses_to_run_without_maia` (dry run and execute) |
| 9 | Regrade | met | `tests/routers/test_threat_check_regrade.py`: excluded lead (deleted, no rejection), excluded anchor (deleted, versioned row), `test_the_maia_cut_itself_deletes_a_window_of_before`, `test_a_regraded_window_stores_its_policies_and_the_next_regrade_reads_them` (second regrade: 0 inferences), no answer (undecided, untouched), served window with an excluded question (kept: key, lines, policy, points), confirmed window, the script's tally. Dev, real data and real Maia: 68 windows, 13 regraded, 48 confirmed, 7 kept, 165 inferences, 29 s (`temp/threat-check/phase-285/regrade-exec-dev.log`) |
| 10 | The grader and the arrows are untouched | met | `git diff main -- app/services/threat_grader.py app/services/threat_material.py app/services/threat_overlay.py frontend/` is empty (0 lines); the overlay tests pass unchanged in the full suite |
| 11 | Rules version | met | `tests/services/test_threat_rules_version.py`: `THREAT_RULES_VERSION == 8`, fingerprint `57e86291fa927990` pinned |
| 12 | No inference inside a transaction | met | `test_the_preparation_asks_maia_with_no_connection_held`, `test_the_regrade_asks_maia_with_no_connection_held` (the pool has no connection checked out at any decision) |
| 13 | Supply is measured | met | "Measurements" below |
| 14 | The drill still plays | met | "Browser run" below |
| 15 | Gate | met | `bin/pre_merge_gate.sh` on 2026-12-21 after the last code change (commit `9b6448fbd`): "GATE PASSED, no files modified"; backend 8,600 passed and 8 skipped, frontend 7,784 tests in 422 files (log in `temp/285-uat/gate.log`) |

Full backend suite on the branch (2026-12-21, after both rounds of review fixes): 8,600 passed, 8 skipped. `ruff check`, `ty check
app/ tests/ scripts/`, the nesting-depth check and `gen_threat_check_ts.py --check`: clean.

**Owner spot-check:** waived by the owner on 2026-12-21 ("Let's skip the labelling and close the
phase"). The sheet stays in `temp/threat-check/phase-285/spot-check.md` (30 prod questions around
the two rules); the rules themselves were the owner's decisions in the seed.

**Data canary:** none added. `threat_check_questions.maia_policy` is written by the Threat Check
preparation, not by the import or analysis pipeline that `bin/health_canaries.sql` watches, and
no Threat Check column has a line there. The invariant (every threat question of a version-8
sequence has a policy, key sum at or above the cut) held on all 216 threat questions on dev at
the review.

## Measurements

Scripts and logs: `temp/threat-check/phase-285/` (gitignored).

**Own supply** (`own_supply.py`; dev, one account, 9,522 own blunders from ply 16 on; 2,500 drawn
at random, 61.4 of 100 reach a search; 600 of those searched with the production grader and the
real Maia model; the four arms read the same grader answers, so their differences are paired):

| Rules | Built of 600 searched | Sequences per 100 own blunders |
|---|---|---|
| Version 7 (no exclusion) | 154 (25.7%) | 15.7 |
| Engine-only rule alone | 135 (22.5%) | 13.8 |
| Maia cut alone | 141 (23.5%) | 14.4 |
| Version 8 (both) | 125 (20.8%) | 12.8 |

Of the 154 sequences of version 7, 110 are built unchanged, 15 are built around an excluded lead
position (played through, the walk reaches one position further back) and 29 are lost (19 fall
to the engine-only rule alone, 13 to the cut alone). Questions per sequence: 3.85 before, 3.83
after. The seed expected about 12 per 100 before the Maia cut, from 13.5 measured under version 6
with 200 searched; the same method with 600 searched gives 15.7 for version 7, so both levels are
higher, and the loss to both rules together is 19%.

**The stored stock** (`survival.py`; prod, read-only, 2026-12-21; the 1,072 pool sequences of
version 7 that no session holds, 2,806 threat questions; no own sequence is unserved):

| Rule | Stands | Last question excluded | Lead question only | of them keep 3 questions |
|---|---|---|---|---|
| Engine-only alone | 888 (82.8%) | 109 (10.2%) | 75 (7.0%) | 48 |
| Maia cut alone | 916 (85.4%) | 52 (4.9%) | 104 (9.7%) | 75 |
| Both | 773 (72.1%) | 150 (14.0%) | 149 (13.9%) | 100 |

Of the threat questions 13.0% are no longer asked: 6.7% engine-only with Maia at or above the
cut, 1.2% engine-only and below it, 5.1% with a material key below it. The seed's 87.6% for the
engine-only rule counted a sequence that keeps three questions as surviving: (888 + 48) / 1,072
is 87.3%. Under D-13 the regrade deletes those too and the fill builds them again on the same
anchor, so the regrade will delete about 300 of the 1,072 (27.9%) and record about 150 anchors
as excluded. Of the 217 sequences of version 7 that a session holds, 47 hold a question that is
no longer asked; they are history and stay.

## Browser run (criterion 14)

Claude, 2026-12-21, the running dev app (backend with Maia loaded, on this branch) as an old
throwaway guest (user 159, size 3), screenshots in `temp/285-uat/`. Before it: `regrade_windows.py
--db dev --execute`, then 13 pool sequences stored through the production build path that each
play through an excluded position (`seed_played_through.py`).

- The app dropped the guest's prepared session of version 7 on landing and prepared session 74
  under version 8: two of the seeded sequences and one the app's own refill built at that moment
  (window 1273, created 12:08:04, policies stored).
- Sequence 1 (window 1264, questions at plies 41, 43, 47; ply 45 holds a threat question the
  rules exclude): after question 2 four moves played without a question, then question 3.
  Answered right ("Threat spotted (+3)"), better move found (+1), solution with chips M1, M2, M3,
  Reply and no fourth question (`01-…jpg`, `02-…jpg`). Questions 1 and 2 ran out of time while
  the input method was being found ("Time is up (+0)", the sequence went on).
- Sequence 2 (five questions): threat, no threat, unclear, threat, threat all answered right,
  12 of 12 points. Sequence 3 (the app-built one): a wrong arrow ("Not the threat (+0)"), then
  right; four moves played between questions 2 and 3.
- End screen: 21 of 30 points, three sequences (`03-…jpg`). Dev rows: session 74 completed,
  points 4/10, 12/12, 5/8. No console error.

## Review

Independent review by a fresh context on 2026-12-21 (deep: the migration, the repository upsert,
the build, the regrade, both operator scripts; it ran the 22 Threat Check test files serially and
read-only invariant queries on the dev database). Verdict: no blocking defect. On dev's
version-8 windows (216 threat questions) it found no question without a policy, none with a key
sum under 0.15 (minimum 0.1544), no engine-only key and no policy Elo that differs from the
window's. Found and fixed:

| Finding | Fix | Test that fails without it |
|---|---|---|
| The migration's downgrade dropped `rules_version` and kept the rows, so every exclusion became a rejection for good | the downgrade deletes the versioned rows first | `test_the_downgrade_takes_the_exclusions_with_the_column` (added after the second review) |
| A Maia inference that raises left the build; a preparation or a fill batch lost every window built so far | `MaiaAsker._policy` reports it to Sentry and reads it as no answer | `test_threat_check_asking.py::test_an_inference_that_raises_is_one_without_an_answer` |
| After an inference without an answer the build went on and spent one search per further candidate | the build stops there | `test_an_inference_without_an_answer_rejects_nothing` (three candidates, one search; 3 without the fix) |
| A dry regrade with row errors ended with exit 0 | errors give exit 1 in both modes | `test_the_exit_code_tells_undecided_windows_and_a_dead_engine` |
| `schema_behind` let a database with an empty `alembic_version` through | refused | `test_a_database_without_a_migration_revision_is_refused` |
| The "kept" label named a session; a kept window can also be an unreferenced one of the current rules (backfill) | neutral label | none |

**Second review, of the fix commit** (a fresh context again, 2026-12-21; it reverted each fix
in a throwaway copy and ran the tests). Four of the five fixes hold as claimed. Found and fixed:

| Finding | Fix | Test that fails without it |
|---|---|---|
| In the operator scripts, which have no Sentry, a raising Maia was now silent: a dry regrade read "need the engine" with exit 0, an executing one "ENGINE FAILED" or "run again", and the fill gave each cell up as "supply exhausted" (exit 2) after five rounds of searches | the asker counts and logs the failure; the fill ends after the batch in hand is stored, the regrade ends with exit 1, both name the exception | `test_a_raising_maia_ends_the_fill_as_a_failure` (reverted: no failure recorded), `test_a_raising_maia_ends_the_regrade_as_a_failure`, the exit-code test |
| In the app the build stopped per call, and a further own batch spent one more search and one more Sentry event (up to four) | the preparation stops drawing batches | `test_a_maia_that_starts_to_raise_keeps_what_the_run_has_built` (reverted: 3 inferences instead of 2); it also pins that the window built before the failure is stored |
| The downgrade fix had no test | the statement is a constant the test runs on seeded rows | `test_the_downgrade_takes_the_exclusions_with_the_column` |
| The refusal for a database without a revision said "at migration None, deploy first"; one without the table raised | its own message; a missing table is read the same way | `test_a_database_without_a_migration_revision_is_refused` |

Also: a cancelled inference is not swallowed (`test_a_cancelled_inference_is_not_swallowed`),
the Sentry event of a raising inference carries the position and the Elo, and the regrade
script's description of "kept" matches its label. This second round of fixes was proven by
reverting each one, not read by a third fresh context.

Tests added for gaps the first review named: an exclusion of an older round is replaced by the current one
(`test_an_exclusion_never_weakens_a_rejection_by_verdict`), and no answer for a lead question in
the regrade (`test_no_answer_for_a_lead_question_leaves_the_window_as_it_is_too`). Not done:
a `TypedDict` for the stored policy (it travels as `dict[str, Any]`, like `evidence`), and a
test that runs a script's `_run` past its refusals (both scripts ran for real on dev). Noted and
left: a kept window is inferred again on every regrade run because nothing is stored for it, and
the dry run before the executing run pays its inferences twice (about 2,400 on prod, minutes).

## Deviations from CONTEXT.md

- **Added: a migration check in both operator scripts** (`fill_pool.schema_behind`). A dry
  regrade against prod before the deploy raised an error on every one of 1,261 windows (the
  `maia_policy` column is not there yet) and still ended with exit 0. Both scripts now compare
  the database's Alembic revision with the checkout's head before any other read and refuse with
  exit 4 when the database is behind. Test: 
  `test_a_database_behind_the_checkouts_migrations_is_refused`, `test_both_scripts_check_the_migrations_before_they_read`.
- **Criterion 13, the tool:** `scripts/threat_check/measure_supply.py` counts candidates per
  rating cell and cannot run the builder. The yield was measured with a one-off script after the
  method of `reports/threat-check/supply-rules-2026-12-20.md` (whose script was never kept).
- **Criterion 13, the stock:** no dry regrade against prod was possible before the deploy (see
  above); the share was measured with the rule functions on the stored key lines and the real
  model instead, and the regrade itself was run for real on dev.
- The regrade summary's label for kept windows now names both reasons.
- `docs/dev-tooling.md` and the deploy skill's rule-round step name the Maia group and the two
  new refusals.

## Known edges

- **A sequence in a prepared, not yet started session that holds an excluded question** is kept
  by the regrade (a session holds it). The app drops that session at the trainer's next visit and
  serves nothing of it; the sequence then waits for a regrade again, and `fill_pool.py --execute`
  refuses until the regrade has run once more. Prod holds 160 sequences of version 7 in prepared
  sessions only; about 35 of them are expected to hold an excluded question. The same happened in
  round 7 for a key that differs, only less often. SEED-261221-k4r.
- **The grader's verdict moves at its border between runs.** One position was a threat with an
  engine-only key in the supply run and "unclear" (a cost of 0.198 expected score) in the next
  one. A stored sequence is regraded from its stored engine answers, so this touches builds
  only.
- **A position on which Maia raises every time** would stop every build that reaches it, since a
  raise is read as "Maia is gone" and nothing is recorded about the candidate. No such position
  is known: the encoder raises only on an empty placement field (second review, speculative).
- **The move counter counts questions.** After a position played through it reads "Move 3" for
  the fourth move of the player. As before the phase; more sequences have such a position now.

## Learned

- A stored engine answer per question (SEED-261220-e4v) and now a stored policy make a rule
  round a question of minutes: 165 inferences and 29 s for 68 sequences on dev.
- The two rules overlap little: only 1.2% of the threat questions fall to both.
- An operator script that reads through the ORM fails on every row when the schema is behind,
  and a dry run that swallows row errors hides it. Check the revision first.

## Deferred

- Excluding one-pawn wins, a difficulty measure for "No threat" questions and the remaining
  candidates of SEED-261220-d5g (out of scope by the handoff).
- SEED-261221-k4r: prepared sessions and the regrade.

## Left on dev

The dev database is at migration `e8b0c2d4f6a1` and its sequences are regraded to version 8
(13 regraded, 48 confirmed, 7 kept). It holds 13 pool sequences from the owner account's games
that were stored for the browser run (real sequences, built by the production path), and the
guest's completed session 74.
