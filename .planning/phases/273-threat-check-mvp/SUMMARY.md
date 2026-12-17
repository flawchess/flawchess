# Phase 273 Summary: Threat Check, playable MVP on a beta-only Train tab

Closed 2026-12-11. Branch `phase/273-threat-check-mvp`, 39 commits over a week (2026-12-04 to 12-11),
squash-merged to `main`. Seed: SEED-261204-z0n. Decisions D-01 to D-73 and the criteria are in
`CONTEXT.md`; the day-by-day log up to 12-08 is in `PLAN.md`; the threat-arrow review that produced
D-69 to D-73 is in `overlay-review.md`.

## What shipped

- **The grader** (`app/services/threat_grader.py`, pure; `threat_search.py`, `threat_check_rules.py`):
  a position after the player passes is a threat, no threat or unclear, with the accepted moves. The
  definition was turned around during the phase (D-54, D-55): forced material first, the engine's
  expected score second. The later rules narrow the key: top material tier only (D-62), parries (D-65,
  D-73), delays (D-67, D-72, D-73), the biggest threat with smaller ones scored apart (D-70), four
  distinct engine lines from one finished iteration (D-71). Thresholds live in one registry and are
  generated to TypeScript (`scripts/gen_threat_check_ts.py`).
- **Windows and preparation** (`threat_check_windows.py`, `threat_check_prep.py`): a window is a stretch
  of a real game that ends on a blunder whose punishing reply was a threat the player could have seen
  one move earlier (D-33). The anchor is searched first, a failed candidate is remembered and never
  searched again (D-36). One session is prepared ahead per trainer by a background task; a shared pool
  per rating band serves first sessions, guests and foreign slots; own games fill a short pool (D-64).
- **Sessions and grading on the server** (`threat_check_service.py`, `routers/threat_check.py`, six
  tables, two migrations): the key never leaves the server before an answer, the 10 s clock is checked
  on the server with an allowance for the move animation. Points: 3 for the biggest threat, 1 for a
  smaller one, 1 for a correct No threat, 1 on an unclear position for either answer. A wrong answer or
  a timeout ends the sequence; unreached questions count as possible points. Score % at the end.
- **The drill** (`frontend/src/components/train/threat-check/`, beta-only tab `/train/threat-check`):
  Ready gate, animated opponent move, arrow by drag or tap-tap, No threat button, timer ring, host bot.
  The solution is built from Blunder Check's parts: the reveal move tree with the threat's line, the
  drawn arrow's own line, the game continuation on the anchor, Stockfish lines, the eval bar, "Also a
  threat" moves as translucent arrows, the avatar's sentence on the game blunder.
- **Threat arrows on the analysis board** (D-68, beta only): Settings > Board > Threat arrows draws what
  the side that just moved threatens, by the drill's rules (`threat_overlay.py`,
  `GET /threat-check/position-threats`).
- **Calibration and review tooling**: `scripts/threat_check/` (recordings, calibration, rule switches
  measured against the owner's labels, a position diagnosis script), reports in `reports/threat-check/`.

Size: 103 files, about 32,000 lines added, of which about 18,000 are reports and recorded fixtures.

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| AC-1 | Verdicts for every fixture entry, material search against its recording | pass | `tests/services/test_threat_grader.py` (91 tests) over `tests/fixtures/threat_check/grader_fixture.json` (74 entries; the criterion asks for at least 30, with every case it lists from D-55 to D-73); `tests/services/test_line_material.py` (19), `tests/services/test_engine_bound_lines.py` (25) |
| AC-2 | One source for thresholds | pass | CI step `uv run python scripts/gen_threat_check_ts.py` (`.github/workflows/ci.yml:69`), run locally at the close: no drift |
| AC-3 | Calibration and owner spot-check | pass (as amended 12-04: the spot-check moved into the UAT) | `reports/threat-check/calibration-2026-12-04.md` and `-12-05.md` (verdict shares, anchor hit rate 35% confirmed and 13.5% executed, always-"No threat" about 41%, 41 sample positions). Sign-off: see "Owner sign-off" below |
| AC-4 | Anchor first: an unconfirmed candidate costs one search and builds no window | pass | `test_unconfirmed_anchor_costs_one_search`, `test_unconfirmed_anchor_without_stored_eval_costs_two_searches`, `test_out_of_band_anchor_costs_nothing`, `test_stretch_below_the_minimum_drops_the_anchor_without_a_search` (`tests/services/test_threat_check_windows.py`); `test_unconfirmed_own_anchor_is_rejected_once` (router tests). "Stores nothing" is read as "no window" since D-36, see Deviations |
| AC-5 | Window shape | pass for anchored windows; the threat-free half is void (D-58) | `test_anchored_window_ends_at_the_anchor` (3 cases), `test_question_counts_stay_in_range`, `test_in_check_position_plays_through`, `test_out_of_band_position_plays_through_without_a_search`, `test_lead_stops_at_an_earlier_flaw_of_the_responder`, `test_lead_stops_at_the_ply_floor` |
| AC-6 | One session ahead | pass | `test_finish_prepares_exactly_one_further_session`; live at the close: session 23 was prepared 18 s after finishing 22, session 24 25 s after finishing 23, one each |
| AC-7 | Origin mix, first session, guests, no window twice | pass | `test_origin_mix_own_and_pool`, `test_slot_plan_draws_anchored_windows_at_the_own_share`, `test_slot_plan_is_seeded`, `test_first_session_comes_from_the_pool` (user and guest), `test_foreign_slot_without_pool_supply_takes_an_own_window`, `test_no_window_is_served_twice_and_a_short_supply_is_prepared`, `test_pool_refill_builds_foreign_windows_in_the_band` |
| AC-8 | Grading and scoring per answer kind | pass | `test_correct_answers_walk_the_window_and_never_leak_the_key`, `test_any_accepted_arrow_of_a_multi_answer_threat`, `test_unclear_accepts_no_threat`, `test_wrong_answers_end_the_window_and_unreached_points_stay_possible` (5 cases), `test_late_answer_is_a_timeout`, `test_arrow_outside_the_key_is_graded_by_its_own_line` (7 cases), `test_an_arrow_on_a_smaller_threat_scores_one_point_and_the_window_goes_on`; `tests/services/test_threat_check_grading.py` (5) |
| AC-9 | The key stays on the server | pass, widened by the review | `test_correct_answers_walk_the_window_and_never_leak_the_key` (response fields, solution refused while open). Added at the close: `test_possible_points_and_length_stay_hidden_until_a_window_ends`, `test_position_threats_is_refused_while_a_question_is_on_the_clock` |
| AC-10 | Beta only | pass | `test_non_beta_user_is_refused`, `test_position_threats_is_beta_only`; frontend `TrainSubnav.test.tsx` ("hides the Threat Check tab without the beta flag"), `Train.subnav.test.tsx` ("sends a user without the beta flag from /train/threat-check to /train") |
| AC-11 | The drill in the browser | pass | Browser UAT by Claude on 12-04 (desktop and six phone and fold sizes, screenshots `01` to `18`) and again at the close, see below |
| AC-12 | Foreign-game copy | pass | `ThreatCheckSolution.test.tsx`: 'never says "your game" for another user\'s game (AC-12)'; seen live on a foreign window at the close ("The opponent threatened Nf7+") |
| AC-13 | Preparation cost, measured | pass (recorded; above the seed's estimate) | 12-04, dev user 28: 12 windows for 54 searches including 10 rejected candidates, 44 s engine CPU, 55 s wall on one engine; 4.5 searches per accepted window. At the close, under the D-73 rules: session 23 ready 18 s after the finish (22 searches, 6 windows), session 24 after 25 s (27 searches, 6 windows) |
| AC-14 | Arrow input on a real phone | pass (owner, 2026-12-17) | `UAT.md`, tested with Phase 282 (L-5) |
| AC-15 | Threat arrows (D-68) | pass | `tests/services/test_threat_overlay.py` (10), the `position_threats` tests in `tests/routers/test_threat_check.py` (4 with the close's), "threat arrows" in `useAnalysisBoardArrows.test.ts`, `usePositionThreats.test.tsx` (3), the "(D-68)" cases in `SettingsPanel.test.tsx`; browser run on 12-08 (`temp/threat-check-uat/d68-all-solid-nxd4-exd4.jpg`) |

Suite at the close: 307 threat-related backend tests, 5 frontend test files with 41 tests in the
threat-check folders, and the full gate (see the end).

### Owner sign-off (AC-3)

The owner delegated the calibration checkpoint on 12-04 ("make reasonable decisions, feedback in MVP
UAT") and gave that feedback over the week: nine UAT rounds on the drill (D-39 to D-65), among them the turn of
the definition (D-54), the spot-check sheets R1 to R5 with 24 labelled keys, and 19 analysis-board
positions in `overlay-review.md`, settled in four decision rounds (D-69 to D-73, reports
`reports/threat-check/rule-candidates-2026-12-10.md`, `-12-11.md`, `-12-11-round4.md`). Each rule change
was measured against the labels before it was switched on; the last round changed no label (R5 16 of 24,
named keys 6 of 7). On 2026-12-11 the owner wrote "We have refined the threat detection quite a bit and I
think we're ready for the integration of threat check as a proper train mode". That is the sign-off. The
grader is known to be imperfect; the report button of Phase 282 (seed P2-8) is how further cases come in.

## Browser UAT at the close (2026-12-11, dev app, user 28)

Screenshots in `temp/threat-check-uat/` (gitignored), `c1` to `c10`.

- A full session (23): own window cleared 7 of 7 ("Threat spotted: Bxd1"), a foreign window missed with
  neutral copy (`c1`), an unclear position accepted by No threat and by an arrow (+1 each), a wrong arrow
  with its own line ("Qb8 is not the threat. The threat was e5, winning material.", `c2`), a timeout with
  an "Also a threat" arrow (`c3`), a promotion arrow caught (b8=Q, `c4`), a false alarm ("Rf7 wins
  nothing", `c5`), the end screen at 55% (22 of 40, `c6`).
- A smaller threat (session 24): "A threat, but not the biggest (+1)", the sequence went on, the headline
  read "Every move answered, but a bigger threat was missed", 8 of 10 (`c8`).
- Phone 375x553 in a same-origin iframe: no horizontal overflow, Start and No threat above the bottom bar,
  the prompt on one line (`c9`, `c10`).
- **Found and fixed**: "Play another session" right after a finish did nothing while the next session was
  still being prepared (the 409 had no place to show on the end screen). It now returns to the start card
  with the "being prepared" line (`c7`); test `ThreatCheckTab.test.tsx`, proven by reverting.
- **After the review fixes**: the rest of session 24 on the changed wire. A double tap on No threat posted
  one answer and the sequence went on; the counter read Move 1, 2, 3 and stayed on 3 while the last grade
  showed; `position-threats` answered 409 during a question and 200 after the session; a window whose
  question had run out hours earlier resumed as a timeout solution; end screen 45% (26 of 58).

## Review

Three independent reviewers (fresh agents, read-only, each given named claims to attack): the grader
core, the backend sessions and migrations, the frontend. Findings they confirmed by running code, and
what was done. Every fix has a test that fails with the fix reverted.

Backend:

| Finding | Fix | Test |
|---|---|---|
| A second answer overtook an arrow whose own-line search was still running (a second try on a slow response) | One request per trainer at a time, a transaction-scoped advisory lock (`repo.lock_trainer`) on start, begin, answer and the prep insert | `test_second_answer_cannot_overtake_an_arrow_being_searched` |
| Concurrent `POST /sessions`: a 500 on the unique index and a false "no supply" | same lock | `test_concurrent_starts_open_one_session` |
| A double Ready: a 500 on the answer row's primary key | same lock | `test_concurrent_ready_issues_one_prompt` |
| A prompt left open for more than 24.9 days overflowed `server_elapsed_ms` (int4); the session could never be read or finished again | clamp | `test_question_left_open_for_weeks_settles_as_a_timeout` |
| `position-threats` ran the drill's grader on any position, the open question included (12 of 12 keys read) | refused with 409 while the trainer has a question on the clock | `test_position_threats_is_refused_while_a_question_is_on_the_clock` |
| `points_possible` of unplayed windows and `question_count` gave away how many questions hold a threat | `points_possible` is null until a window ends, `question_count` left the wire | `test_possible_points_and_length_stay_hidden_until_a_window_ends` |
| The next question's clock was dated at the request's arrival, so an accepted arrow's search came out of the next question's time | the prompt is dated after the search | `test_next_question_clock_starts_after_the_arrow_search` |
| Own windows of a deleted game were still served as own | filter on `game_id` | `test_own_window_of_a_deleted_game_is_not_served` |
| An empty search result was not counted as a failed search (D-44) | `if not lines` | covered by `test_failed_search_does_not_reject_the_anchor` |
| SQL in the service (`_claim`) | moved to the repository | |

Survived: the beta gate and user scoping on all eight routes, identical double answers, the key fields
of every response, the prep task's session handling, the migrations (`alembic check` clean, single head
`a4c6e8f0b392`, no existing table altered), the clock dependency.

Frontend:

| Finding | Fix | Test |
|---|---|---|
| A promotion arrow was sent as a knight (chess.js lists it first); a wrong one read "b8=N is not the threat" | queen preferred | `threatCheckDrill.test.ts`, "a promotion arrow" |
| The deadline tick and a click in the same frame both posted; the refused second one reloaded the window over the grade, and went to Sentry | one answer per question (a ref), answer conflicts marked expected | `ThreatCheckDrill.test.tsx` |
| The game's reply picked the shown threat on earlier questions too, ahead of a heavier one (against D-57) | applies to the anchor question only (`refutationFor`) | `threatCheckSolution.test.ts` |
| A drawn smaller threat was grey on the solution, D-70 says yellow | partial tone | `threatCheckSolution.test.ts` |
| "Play another session" silent failure | fixed in the UAT, above | `ThreatCheckTab.test.tsx` |

No regression was found for users without the beta flag.

Grader core. No crash, no sign error, no fix at the close: the three confirmed findings are rule
questions, each changes keys and needs the owner's call and a measurement against the labels. They go to
Phase 282, where `rules_version` (seed P2-3) makes a rule change safe to ship. The owner deferred them at
the spot-check (see below).

| # | Finding | Size | Where |
|---|---|---|---|
| G1 | The key can depend on which of several equal-valued lines the material search returns first (generation order, not colour-symmetric). Delay, trade and parry tests read that one line. Fixture `overlay-18`: key Nd6 as recorded, the mirror of Bxd7 with colours swapped (re-run at the close with the real engine, 3 of 3 runs each) | 2 of 74 fixture keys and 4 of 788 recorded questions differ under a colour swap, one of them a verdict (`seed-114`) | `threat_material.py:178-214`, read at `threat_grader.py:628-703`, `:554`, `:1000-1010` |
| G2 | The deeper confirmation's node cap (D-72) decides a key silently: on the cap `forces_win` answers False and the move stays in the key; whether the cap is hit depends on move order | 1 of 40 confirmations in 1,740 recorded questions (`seed-88`, dxc4) | `threat_material.py:423-424` |
| G3 | Next to a mate in 1, every slower move that forces material is a full key move (D-70 lists "a mate sets no tier" as open). A drill question with Qh7# accepts seven knight moves for 3 points; the overlay drew 21 solid arrows on a crafted position | 10 of 913 recorded threat questions | `threat_grader.py:744-746`, `:583-589` |

Smaller, read or reproduced at function level, same destination: a redundant move stays when the win
that covers it sits in a mutual pair (0 cases in 1,740 questions); in check, a capture that promotes is
never drawn by the overlay; `_newly_en_prise` subtracts a capture elsewhere on top of a netted recapture
(tiering only); D-71's "one finished iteration" passes a mixed block when the node limit stops the engine
mid-iteration (29 of 74 searches, no key or verdict change, the duplicate fix holds); D-63's floor uses
the top tier including delays.

Survived: the pure grader is colour-symmetric on recorded material (74 fixture entries and 1,740
questions mirrored, only G2 differs); the null-move position (move number, en passant, castling rights);
the material search's values against a pruning-free minimax on 60 positions (0 mismatches, every line
legal); no threat verdict with an empty key in 1,740 questions; the grading boundaries (promotion by
squares, key over smaller, late answer, points equal the registry); the engine change is confined to the
`complete_iteration` branch and leaks no MultiPV setting; the generated constants equal the registry.

Not fixed, carried forward (none blocks a beta-only tab):

- The request's DB connection stays idle in a transaction during an arrow's own-line search (up to about
  a second), and the trainer lock is held for that time. Fine for 8 beta users; for the public launch the
  search should run outside the transaction (Phase 282).
- Sessions prepared before a game was deleted keep that game's window (the filter acts at composition).
- A reload after a window ended opens the next window; that window's solution is gone (Blunder Check
  caches it).
- Threat-arrow request errors (503, 422, and now the 409 during a question) reach Sentry through the
  query cache and refetch on focus.
- Cosmetic: the selected-square highlight stays after a tap-tap capture arrow. An ex-beta user's
  `threat_arrows` setting keeps Settings off its defaults.

## Owner spot-check at the close

Put before the owner on 2026-12-11, after the gate and before the merge:

1. The copy written at the close: the prompt "Draw the biggest threat." (was "Draw your opponent's
   threat.", D-70) and the start card's sentence with the points.
2. The grader findings G1 to G3: defer to Phase 282 (recommended) or fix before the merge.
3. AC-14 stayed open in `UAT.md` at the close; done 2026-12-17.

Answer (owner, 2026-12-11): "copy is fine, defer G1-G3 and merge".

## Deviations from CONTEXT

- **AC-5, threat-free windows**: dropped by D-58 (owner: "they tend to be very boring"). `kind` keeps the
  value in the schema; nothing builds such a window.
- **AC-4 "stores nothing"**: a failed candidate stores a rejection row (D-36), so it is never searched
  again. No window is stored.
- **AC-13**: about 44 s of engine CPU per session at first measure, not the seed's 30 s; 18 to 25 s wall
  under the final rules on the dev machine.
- **D-68 settle time**: the decision says the board rests 400 ms before it asks; the code waits 150 ms
  (`THREAT_ARROWS_SETTLE_MS`, commit "perf(273): threat arrows answer sooner"). Deliberate, not recorded
  as a decision at the time.
- **A window's length on the wire**: the UI never showed it; since the close the server no longer sends
  it either.
- **The grader's definition** changed twice inside the phase (D-54 and D-70). The calibration reports of
  12-04 and 12-05 describe the first definition; the rule-candidates reports describe the current one.

## Data canary

None. The six `threat_check_*` tables are written by the on-demand preparation task and by the drill's
own requests, not by the import or analysis pipeline, so no fill rate is due under a pipeline condition.

## What was learned

- **"Threat" has no short definition.** The first one (expected-score drop) passed its fixture and failed
  on the board within a day. What held was collecting disagreements in batches, sorting them into classes
  and settling a rule round at a time, each rule a switch measured against all labels before it went on.
  One patch per position would have looped.
- **The analysis-board overlay was the best review tool.** Seeing the grader's key on any position found
  more rule defects in two days than the drill rounds before it, because the owner picks the positions.
- **A key that is hidden in every response still leaks by arithmetic and by neighbours.** Possible points
  minus the question count gave the number of threats; a second endpoint ran the same grader. Self-review
  and 27 API tests missed both; a reviewer told to attack "the key stays on the server" found them in
  minutes.
- **A search inside a request opens races that the tests' instant stub hides.** The overtaking answer
  needed a stub that takes real time.
- **chess.js lists the knight promotion first.** "The first legal move from a to b" is not the queen.

## Deferred

- **Phase 282, Threat Check as a Train mode** (seed section "Phase 2", decisions P2-1 to P2-9): schedule
  and streak, `rules_version` on prepared windows, pool prefill so the first Start never waits, Points and
  Score % leaderboards, per-mode session size, the rules stepper by Spike (and Bruno for Blunder Check),
  the report button with its triage script, the public launch. The arrow search outside the request
  transaction belongs there too.
- From CONTEXT, unchanged: level 2 (the player's own ideas), the TypeScript port of the grader for the
  routine game (SEED-261204-eji), a "Train this" link from the threat-blindness stat, excluding stretches
  seen in Blunder Check, a worker-fleet job type for preparation, ordering windows by difficulty.
- Not measured: whether a filter on stored flaw data lifts the anchor hit rate beyond the null-replay
  ordering (65% confirmed among passers).
- AC-14, the real-phone leg: done 2026-12-17 (`UAT.md`).
