# Phase 273 plan (one plan, executed inline; spans sessions)

Contract: `CONTEXT.md` (D-01 to D-29, AC-1 to AC-14). This file holds the build plan and the progress log.
Update the log before any `/clear` or session end.

## Step 1. Grader core, registry, generator, fixture (AC-1, AC-2)

- `app/services/threat_check_rules.py`: the threshold registry (named constants only, no I/O): ES drops
  (threat 0.15, near 0.08), material bar 2, line depth 3 (= 4 plies incl. the threat move), deeper-win
  depths (5, 7, 9, D-28), mate ply limit, ES band [0.10, 0.90] (re-exported from Blunder Check), engine
  budget (400k nodes, MultiPV 4, D-22), timer 10 s, points 3 / 1 / 1 (D-12, D-16), window lengths (D-20),
  threat-free share (D-21), origin share 0.5 (D-07), pool minimum stock (D-13).
- `app/services/threat_grader.py`: pure core. Input: position P (player to move), player ES in P, the
  null-move MultiPV lines (UCI pv, white-POV cp / mate). Output: `ThreatVerdict` (threat / unclear /
  none, accepted or near-threat first moves, per-line facts for the solution screen). Material by
  `quiet_best_line_facts` on the null board (D-26). Only first moves are answers (D-29).
- `app/services/threat_search.py`: the engine half. Null-move board, one MultiPV search at the grader's
  own node budget via a new generic `EnginePool.analyse_multipv(board, nodes, multipv)`; optional P search
  when no stored eval exists.
- `scripts/gen_threat_check_ts.py` -> `frontend/src/generated/threatCheck.ts`, `--check` mode, CI drift step.
- Fixture: `tests/fixtures/threat_check/grader_fixture.json` (recorded engine lines, expected verdicts),
  recorded by `scripts/threat_check/record_fixture.py` from a list of FENs + expected verdicts.
  Test: `tests/services/test_threat_grader.py` (>= 30 entries, coverage list of AC-1).

## Step 2. Calibration report (AC-3), then STOP for owner sign-off

- `scripts/threat_check/calibrate.py`: re-grade the seed's 1,091 FENs with the production search path
  (engine evals differ between machines; the report records the run), verdict shares, shares by
  first-move kind, right-after-capture, depth table (3 vs 5 vs 7 vs 9), multi-answer share, MultiPV-4
  saturation (all 4 lines qualify).
- Anchors from real blunders (dev / benchmark DB `game_flaws`, allowed losses): hit rate unfiltered and
  under the D-27 filter (`material_loss >= 2`) and the null-replay prefilter; always-"No threat" Score %
  under D-05, D-06, D-16 (simulated windows).
- Sample of ~30 positions with diagrams/links for the owner: threats, unclear, none, after a capture,
  quiet-move threats (prepared discovered attack, with and without in-between move).
- Output: `reports/threat-check/calibration-YYYY-MM-DD.md`. Owner sign-off -> thresholds frozen.

## Steps 3 to 6 (only after sign-off)

3. Anchor selection, window builder (pure, stubbed verdicts testable), preparation task, shared pool.
4. Models + migration, sessions, answers, server grading, solution endpoint (key never leaves before
   the answer).
5. Drill UI on the beta tab (arrow board + "No threat" + timer as prop-driven components, D-24).
6. Browser UAT desktop + phone width.

## Progress log

- 2026-12-04: doc edits committed on main (`079d8f518`), branch fast-forwarded. Plan written.
- 2026-12-04: step 1 done. `threat_check_rules.py`, `threat_grader.py` (pure core), `threat_search.py`,
  `EnginePool.analyse_multipv_lines`, `scripts/threat_check/record_lines.py`, generator + CI drift step,
  fixture of 35 entries (6 crafted, 29 reviewed seed positions), 47 tests. Seed re-grade through the
  production search: 1,084 questions, 305 s wall on 14 workers (`temp/threat-check/seed_lines.json`).
  Two proposed rules for the AC-3 checkpoint, both registry constants and pinned by the fixture:
  (P1) the walk's desperado exclusion is OFF for the grader (`desperado_exclusion` keyword on
  `quiet_best_line_facts`, facepalm default unchanged); (P2) material-only near rule
  (`MATERIAL_ONLY_NEAR_ES_DROP` = 0.0). Flag for the owner: AC-1's "discovered attack delayed by one
  in-between move = unclear" cannot happen under the D-26 walk, the capture extension reads it at
  depth 3 (threat); D-28 only bites on slower wins (fixture: seed-55, seed-50, seed-26).
- 2026-12-04: step 2 done up to the owner checkpoint. Core takes a `GraderRules` object (defaults =
  registry) so the report grades the same recordings under variants. Anchors: 600 benchmark blunders
  (`scripts/threat_check/sample_anchors.py`), 510 asked, 210 confirmed (35%), 81 "executed" (13.5%:
  the game's punishing reply is an accepted arrow); null-replay prefilter: 65% confirmed / 51%
  executed among passers. Lead-ins of the 210 confirmed anchors graded (941 questions). Always-"No
  threat" Score % about 41%. Report: `reports/threat-check/calibration-2026-12-04.md` (41 sample
  positions with lichess links), recordings in `reports/threat-check/data/*.json.gz` (regenerates
  byte-identical). **STOPPED for the owner's sign-off (AC-3).** Open decisions, numbered as in the
  report header: 1 thresholds, 2 4-ply limit, 3 D-28 and AC-1 wording, 4 P1 desperado exclusion off,
  5 P2 material-only near, 6 anchor definition confirmed vs executed (recommend executed with
  null-replay-first ordering), 7 D-27 as ordering not gate, 8 D-20 / D-21. Steps 3 to 5 wait.
- 2026-12-04: owner delegated the checkpoint decisions ("make reasonable decisions, feedback in MVP UAT").
  Recorded as D-30 to D-35 in CONTEXT.md (recommendations taken as written). Step 3 starts.
- 2026-12-04: step 3 core in place. Tables (migration `1d97bdf0d10d`): `threat_check_windows` (prepared
  content; `prepared_for_user_id` NULL = shared pool), `threat_check_questions` (the key), sessions with
  status prepared / open / completed, `threat_check_session_windows` (unique user + window: never served
  twice), `threat_check_answers`, `threat_check_anchor_rejections`. Pure builder
  `app/services/threat_check_windows.py` (anchor first, lead walk back to the drawn count or an earlier
  responder flaw or the floor; threat-free run restarts after a threat or a flaw; engine-free start
  prefilter), 27 tests (AC-4, AC-5). `app/services/threat_check_prep.py`: one session ahead, own windows,
  pool refill (sample 2% then 20%), composition shared with sessions started without a prepared one.
  Implementation choices recorded in CONTEXT as D-36 to D-38: a failed anchor candidate is stored as a
  rejection (game, ply) so it is never searched again (AC-4's "stores nothing" read as "no window");
  the drawn question count is cut to the clean stretch instead of retrying another anchor (no wasted
  anchor search); foreign windows come from the game owner's side only (owner rating, as Blunder Check);
  an own window per game per run. First real run on dev (user 28): 12 windows (3 own, 9 pool) for 54
  searches incl. 10 rejected candidates, 44 s engine CPU, 55 s wall on one engine; own part 3 windows /
  14 searches. Dev has only 83 foreign owner-side blunders, so the pool's anchored stock stays thin there.
- 2026-12-04: step 4 done (`f4ff2faae`). Beta-only `/api/threat-check` (403 without the flag, Phase 249's
  `current_beta_user`): POST /sessions (open, else prepared, else composed from own leftovers + pool; 409
  without supply, pool refill scheduled), GET /sessions/open, window start / begin / answers, finish
  (Score %, schedules exactly one preparation), solution (409 while open; D-35 restricted search of a wrong
  arrow, stored on the answer row). Clock: a prompt's clock starts after the animation allowance
  (MOVE_ANIMATION_MS per game move, generated to TS); answers past deadline + 2 s grace are timeouts.
  Pure grading `threat_check_grading.py` (arrow matched by from/to squares). 20 API tests (AC-6 to AC-10);
  revert checks: beta gate, D-36 rejection record and finish idempotence each fail their test when removed.
  Next: step 5, the drill UI.
- 2026-12-04: step 5 built. Beta-only `/train/threat-check` tab ("Threats"; non-beta users are sent to
  Today). Prop-driven pieces (D-24): `ThreatArrowBoard` (drag or tap-tap an opponent piece; the move is
  checked as a legal null-board move, the piece never moves), `ThreatCheckSolution`, `ThreatCheckEndScreen`;
  `ThreatCheckDrill` runs the window reducer (`lib/threatCheckDrill.ts`), `ThreatCheckTab` the session.
  Layout reuses `BlunderCheckStage` and its timer ring. After a correct answer the next moves animate at
  once with the grade on screen (the server's clock allows MOVE_ANIMATION_MS per move from the grade, so a
  feedback hold before them would eat the player's time); the last grade holds 1.2 s before the solution.
  The question counter shows no window length (it would hint that the last question is the threat).
  Analyze opens /analysis?fen= in a new tab so the drill keeps its place. Umami: `threat-check-analyze`,
  `threat-check-line` actions. Tests: reducer and arrow legality, solution variants and AC-12 copy,
  TrainSubnav and page-level beta gate (AC-10).
  Browser UAT (desktop, partial): Ready gate, move animation, timer, drag and tap-tap submit, catch (+3),
  timeout solution, wrong-arrow solution with the live D-35 line all seen. UAT fix: a catch's solution
  opened on another key line and did not mark the drawn arrow; now it opens on the drawn line, drawn arrow
  green (revert-checked). Chrome stopped painting mid-UAT (screenshots time out, rAF ~1.5 fps, DOM idle):
  remaining legs (No threat, false alarm, end screen, phone widths) pending.
- 2026-12-04: step 6, browser UAT by Claude (AC-11), screenshots in `temp/threat-check-uat/` (gitignored).
  Desktop 1489x812, one full session (6 windows) on dev user 28: Ready gate (01), question with the timer
  after the move animation (02), timeout solution (03), tap-tap catch +3 and clean-window solution (04),
  six-question own window with "Correct, no threat (+1)", "Accepted (+1)" and a missed anchor with "In your
  game you played Kg1, which cost 17%." (05-07), false alarm with the drawn arrow's D-35 line (08), wrong
  arrow with its live D-35 line (checked in the DOM: "Your arrow: Be4 ... Wins nothing"), end screen 21%
  = 8 of 38 points, unreached questions counted (10). Finish prepared exactly one next session (status
  prepared, 6 windows, about 30 s after finish; AC-6 live). Phone frame: 375x647, 375x553, 475x663,
  704x845, 933x617 (side layout), 816x528 measured in a same-origin iframe; no horizontal overflow,
  answer button above the bottom bar at every size (11-18).
  UAT fixes: (1) a catch's solution opened on another key line and drew no distinct arrow (revert-checked
  test); (2) four Train tabs cut "Threats" off at 375px: tab icons hidden below sm when the beta tab shows;
  (3) the answer button sat under the bottom bar at 475x663 and 375x553 (scroll against the clock): the
  panel is one prompt line plus the ring beside counter, grade and button; the Ready copy fits one line
  so the button never moves between phases.
  Tool notes, not app defects: the extension's drags release early on long paths (g6-d3 registered as
  g6-e4, b1-b6 not at all), short drags and tap-tap register; its round trips exceed 10 s, so two
  questions timed out (DB: client_elapsed 10 s, no arrow). Chrome stopped painting for a while mid-UAT.
  Open for the owner: AC-14 (real phone, drag and tap-tap comfort). Follow-ups to consider at UAT: the
  phone solution scrolls to reach Next (Blunder Check uses the bottom bar there); a reload after a window
  ends skips that window's solution (Blunder Check caches it); `question_count` is on the wire though the
  UI hides it.
- 2026-12-08: rebased onto `main` with Phase 280 (`75096a6e3`). The Threat Check migration
  `1d97bdf0d10d` now revises the Phase 280 one, `f1a3c5e7b280` (chain: 278, 280, 273). The dev DB,
  stamped at `1d97bdf0d10d` before 280 existed, got the 280 statements applied by hand (no downgrade,
  the Threat Check tables keep their rows). Full backend suite, ty, frontend lint, tsc and tests green
  after the rebase. Pre-rebase ref kept as `backup/273-before-280-rebase`.
- 2026-12-08: D-68 threat arrows (SEED-261208-r4k, stage 1). Backend `app/services/threat_overlay.py`
  and `GET /threat-check/position-threats`; frontend switch in Settings > Board (beta only),
  `usePositionThreats`, the red layer in `useAnalysisBoardArrows`. Revert checks: the band test fails with
  the drill's eligibility gate added to the overlay, the stale-position test fails without the `settled`
  guard. Browser run on the dev app (real engine): Rxd4 on a hanging knight, Qxf7# solid and Bxf7+ dimmed
  in the scholar's-mate position, switch off removes them, six quick steps through a game sent one request
  for the final position (the one for the position the board left was aborted). Uncached 2.3 to 3.0 s,
  cached 20 ms. Seen: on page load one request goes out for the start position before the URL's position
  is applied (cached on the server after the first, so a one-off cost per deploy).
- 2026-12-08: D-68 amended after owner UAT: all threat arrows solid, the overlay's ranking removed
  (`heaviest_first` and the dimmed opacity gone). Browser check: game 3257948 ply 3 draws Nxd4 and exd4
  alike (`temp/threat-check-uat/d68-all-solid-nxd4-exd4.jpg`).

