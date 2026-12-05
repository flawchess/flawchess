# Phase 273: Threat Check, playable MVP on a beta-only Train tab (SEED-261204-z0n)

Promoted 2026-12-04 from `.planning/seeds/SEED-261204-z0n-threat-check-training.md`. The seed holds the
measurements (1,091 benchmark positions, prod usage of Blunder Check), the alternatives set aside and the
seed's own decision numbers (D1 to D16). This file holds what is locked for the build; decisions are numbered
anew. This is phase 1 of two, the same split as Blunder Check (Phases 249 and 251).

Terms used below:

- **Threat**: an opponent move that, if the player passes, costs the player at least 0.15 expected score (ES)
  and mates or wins at least 2 material within 4 plies.
- **Unclear position**: one that nearly holds a threat (see D-03).
- **Anchor**: the position in a real game where the responding player ignored a threat. Every ordinary window
  ends on one.
- **Window**: a stretch of one game, seen from the responding side, with one question after each opponent
  move.

## Goal

A beta user opens a Threat Check tab under Train and plays a session of windows from real games. After every
opponent move they draw the opponent's threat as an arrow or press "No threat", on a 10-second timer. A wrong
answer ends the window on a solution screen. The session ends with a Score %. Answers are graded on the
server from a key prepared in advance; nothing is computed for trainers who do not come back beyond one
session.

## Locked decisions

Owner, 2026-12-04 (seed decision in brackets):

- **D-01 Name: Threat Check.** It pairs with Blunder Check and matches the Library's threat-blindness stat.
- **D-02 Threat definition [D1].** In the null-move position (the player passes), an opponent move that costs
  the player >= 0.15 ES and mates or wins >= 2 material within 4 plies. Any qualifying move is an accepted
  answer (about 30% of threats have two or more). Every threshold is a named constant. The 4-ply limit is the
  starting point and is checked in calibration (AC-3). How the material is counted: D-26.
- **D-03 Three verdicts, no window rejection [D2 revised].** The grader returns threat (with the accepted
  moves), none, or unclear (with the near-threat moves). Unclear means nearly qualifying: for example wins 1
  material, costs >= 0.15 ES without the material win, or costs 0.08 to 0.15 ES with some material. On an
  unclear position the question is still asked and both answers are accepted: "No threat", or an arrow
  matching a near-threat move. Any other arrow is wrong. Reason: rejecting windows would discard about three
  of four computed windows, cannot exist in the later live game against a bot, and removes the tactically
  messy stretches.
- **D-04 Threats that existed before the opponent's last move count [D3].**
- **D-05 Windows are built around an anchor [D7 revised].** The anchor is a threat the responding player
  ignored in the game; trivial ones (a missed hanging piece) are included. Some windows without any threat
  are mixed in so a threat is not guaranteed.
- **D-06 A window ends at its anchor [D14].** After the anchor the game's own reply is the blunder, so the
  replay would continue from a lost position. Window length varies, so the anchor cannot be counted to.
- **D-07 Sources [D7, D16; revised 2026-12-04 after promotion].** Each window draws its origin: the user's
  own games (user responding) or other users' games, at a named share of 0.5 each, as Blunder Check's blunder
  windows do. Threat-free windows draw their origin at the same share, so recognising a game carries no
  information. Foreign windows come from games whose responding player is within Blunder Check's rating band
  of the solver (`FOREIGN_RATING_BAND`, 150). Guests, a trainer's first session and an own slot without
  supply are served foreign windows. Copy never says "your game" for a stranger's game. Serve once, no spaced
  repetition. Reasons for the mix over own-first: an own game can be remembered; own anchors are finite and
  served once; foreign windows are reusable across users, which halves the preparation per trainer. Cost:
  half the positions are not the trainer's own misses.
- **D-08 No exclusion against Blunder Check in either direction [D15 revised].** The overlap is about 1 window
  in 100 (median user: 5 own-game blunders served against roughly 440 candidates).
- **D-09 Flow [D4].** The Ready gate shows the position before the opponent's move, untimed. After Ready the
  opponent's move animates and the clock starts. If the answer is correct, the game's own reply and the next
  opponent move play and the next question comes. Any wrong answer ends the window: missed threat, wrong
  arrow, false alarm, timeout.
- **D-10 Solution screen [D4b].** Reuses Blunder Check's (line chips, Best/Game cards, Analyze). Missed
  threat: the board with the opponent to move again, the threat arrow and its line; for own games, what the
  player played and what it cost. False alarm: the player's arrow and the engine line showing it wins nothing.
- **D-11 Timer and input [D5].** 10 seconds per question (named constant); a timeout counts as wrong. Dragging
  or tap-tapping an opponent piece draws the arrow and submits at once; the piece does not move. A large
  "No threat" button.
- **D-12 Scoring [D6, D4c].** 3 points for a correct threat arrow, 1 for a correct "No threat", 0 otherwise.
  Unreached questions count as possible points. Score % = points / possible points.
- **D-13 Preparation on demand, one session ahead [D8 revised].** A background task on prod prepares the next
  session's windows for a trainer when they finish a session. Waste is at most one session per lapsed user.
  The anchor is graded first; a candidate that does not confirm is dropped after that one search. Only the
  own slots of the next session (about half, D-07) are prepared per trainer. The foreign slots come from a
  shared pool of foreign windows, reusable across users. The pool keeps a small minimum stock per rating band
  (named constant), the only work computed ahead of demand; the same task adds foreign windows when a trainer
  has fewer unserved pool windows in their band than the next session needs. No worker-fleet job type.
- **D-14 Grader architecture [D13].** Python, split into the engine searches and a pure classification core
  (engine lines in, verdict out: ES conversion, material by the quiet walk of D-26, thresholds). Thresholds live in one
  Python registry and are generated into `frontend/src/generated/` by a `scripts/gen_*.py` script. A committed
  fixture of recorded engine lines with expected verdicts is tested from pytest. Reason: the later routine
  game against a bot (SEED-261204-eji) ports only the core to TypeScript and tests it against the same
  fixture.
- **D-15 Rollout [D9].** This phase ships the playable mode on a beta-only tab. Schedule, streak, leaderboards
  and the public launch are phase 2.

Owner, 2026-12-04, after promotion (reuse of the facepalm material analysis):

- **D-26 The material test is the facepalm quiet walk.** The grader counts material with
  `quiet_best_line_facts` (`app/services/line_material.py`) on the null-move board: the opponent is the mover
  and the threat is the first move of the line. "Wins >= 2 material within 4 plies" is `material_at(3) >= 2`,
  "mates" is `opponent_mate_ply` within the same depth. Depth 3 is read at the first quiet point at or after
  it, so an exchange is never cut in the middle. Reasons: the walk is tested code that already handles
  pending recaptures, desperados, promotions and short lines (static exchange), and the routine game then
  ports one material rule to TypeScript, not two. The decaying mean of the facepalm inputs is not used as the
  threshold: it is fitted for how visible a loss is, and a knight won at depth 3 averages to about 1.45,
  below the 2-material bar.
- **D-27 The full facepalm score does not grade questions.** Its main term is Maia's probability of a played
  move, and a question has none (the "blunder" is a hypothetical pass). Its stored inputs are used for anchor
  selection only: facepalm type "allowed loss" with `game_flaws.material_loss >= 2` (named constant) is the
  first filter on anchor candidates. The score itself is a filter input at most, never a ranking: Blunder
  Check's main arm already selects at score >= 0.70, and ranking by it would concentrate both modes on the
  same blunders (the revisit trigger of D-08).

Defaults from the explore sessions (Claude; the owner can override each):

- **D-16** An accepted answer on an unclear position scores 1 point.
- **D-17** A window without mistakes also ends on the solution screen, so the caught threats can be reviewed.
- **D-18** No question when the player is in check (the null move is illegal) or when the player's ES is
  outside [0.10, 0.90] (Blunder Check's band); the position plays through.
- **D-19** No exclusion after captures. "Recapture or lose more" positions are looked at in calibration (AC-3).
- **D-20** Window length 1 to 6 questions including the anchor; threat-free windows 4 to 6 questions. Named
  constants, tuned in calibration.
- **D-21** Share of threat-free windows: about 1 in 5 (the natural share at 5 questions was 19%). Named
  constant.
- **D-22** Engine budget: 400k nodes, MultiPV 4 on the null-move position, as measured in the seed. The
  existing engine wrapper searches at 1M nodes (`app/services/engine.py`, `_NODES_BUDGET`); the grader gets its
  own named constant. The player's ES before the question comes from stored evals where the game has them.
- **D-23** Session size: Blunder Check's default, not configurable in this phase.
- **D-24** The arrow-input board with the "No threat" button, the scoring rules and the solution view take
  their data as props and hold no window or session state, so the routine game can reuse them.
- **D-25** Guests get the mode on the same terms as Blunder Check's beta tab (whatever that gate allows today).
- **D-28** A win of >= 2 material that first shows at depth 5, 7 or 9 of the quiet walk (D-26) is unclear, not
  a threat. Example: a discovered double attack whose material win is delayed by one in-between move of the
  defender. Calibration (AC-3) decides whether depth 5 becomes a threat.
- **D-29** Only the first move of a threat line is an accepted arrow. After a bishop steps behind its own pawn
  to prepare a discovered double attack, the answer is the pawn push, not the later capture. The solution
  screen shows the whole line so the reason is visible.

## Order of work

1. Grader core, threshold registry with its generator, fixture (D-02, D-03, D-14).
2. Calibration report on the seed's 1,091 positions plus anchors from real blunders, and the owner spot-check
   (AC-3). Thresholds are frozen after it.
3. Anchor selection from stored flaw data, window building, the preparation task and the shared pool (D-05,
   D-06, D-07, D-13).
4. Sessions, answers, server grading and the solution endpoint (D-09, D-10, D-12).
5. The drill UI on the beta tab (D-09 to D-11, D-24).
6. Browser UAT, then the phone leg.

## Acceptance criteria

Each is an observable outcome with its test or named manual check.

- **AC-1 Verdicts.** The pure core returns threat, none or unclear, with the accepted or near-threat moves, for
  every fixture entry. Test: pytest over the committed fixture, at least 30 entries covering each verdict,
  mate threats, multi-answer threats, a pending recapture, a threat that predates the last move, a pawn
  attacking a piece (threat) and a pawn attacking a pawn (not a threat), a discovered double attack prepared
  by a quiet move that wins within depth 3 (threat, the first move is the pawn push) and one delayed by an
  in-between move (unclear, D-28).
- **AC-2 One source for thresholds.** The generated frontend constants equal the Python registry. Test: the
  generator's drift check in CI (same mechanism as the other `scripts/gen_*.py` outputs).
- **AC-3 Calibration, owner spot-check.** A report in `reports/threat-check/` gives the verdict shares, the
  anchor hit rate (seed estimate: about 30% of blunders confirm), the always-"No threat" Score % under D-05,
  D-06 and D-16, and a sample of about 30 positions (threats, unclear, none, some right after a capture, and
  quiet-move threats such as prepared discovered attacks, with and without an in-between move). The owner
  reads the sample and confirms or changes the thresholds, the 4-ply limit and the deeper-win rule (D-28). Manual check: owner
  sign-off recorded in `SUMMARY.md`.
- **AC-4 Anchor first.** A candidate whose anchor does not confirm costs one engine search and stores nothing.
  Test: unit test with a stubbed engine counting searches.
- **AC-5 Window shape.** An ordinary window ends at its anchor, holds 1 to 6 questions, skips in-check and
  out-of-band positions, and stores a verdict for every question. A threat-free window holds no threat
  verdict. Test: pytest on the window builder with stubbed verdicts.
- **AC-6 One session ahead.** Finishing a session schedules preparation of exactly one further session for
  that user; a user who never finishes a session has none prepared beyond the first. Test: service test
  counting prepared windows before and after `finish`.
- **AC-7 Origin mix, first session and guests.** A trainer with own supply gets own and foreign windows at
  the named share (the origin draw is tested with a seeded RNG, threat-free windows included). A user with
  nothing prepared, a guest, and an own slot without supply get foreign windows from the shared pool at their
  rating band. No window is served to the same user twice, and a trainer who has used up the pool windows of
  their band triggers a refill. Test: service tests.
- **AC-8 Grading and scoring.** For each answer kind (correct arrow, any accepted arrow of a multi-answer
  threat, correct "No threat", both answers on an unclear position, wrong arrow, false alarm, timeout) the
  server returns the right result, ends the window when wrong, and counts unreached questions as possible
  points. Test: pytest on the answer endpoint.
- **AC-9 The key stays on the server.** No response before an answer contains the verdict or the accepted
  moves of an unanswered question; the solution endpoint refuses until the window has ended. Test: API test
  asserting the response fields, plus the refusal.
- **AC-10 Beta only.** A user without the beta flag sees no Threat Check tab and gets a refusal from the API.
  Test: API test and a component test on the Train sub-navigation.
- **AC-11 The drill in the browser.** In the running app: Ready gate, the opponent's move animates, the timer
  runs, an arrow drawn by drag and by tap-tap submits, "No threat" submits, a wrong answer and a timeout end
  the window, each solution variant of D-10 renders, the session ends with a Score %. Manual check: browser
  UAT by Claude on desktop and at phone width, screenshots in `SUMMARY.md`.
- **AC-12 Foreign-game copy.** A window from another user's game never shows "your game" wording. Test:
  component test on the solution view with `is_own=false`.
- **AC-13 Preparation cost.** Preparing one session on the dev machine takes about 30 s of CPU (seed
  estimate); the measured value and the searches per accepted window are recorded. Manual check: timed run,
  output in `SUMMARY.md`.
- **AC-14 Arrow input on a phone.** On a real phone, drawing an arrow within the 10 seconds is comfortable by
  drag or by tap-tap. Owner leg; stays open in `UAT.md` if not done before the merge.

## Deferred

- **Phase 2:** the shared Train schedule, per-mode session size (0 allowed), streak, Points and Score %
  leaderboards, public launch.
- **Level 2, the player's own ideas** (seed D10): later, as a toggle or an unlock. Input and scoring for two
  answers per question are open.
- **The TypeScript port of the grader core** and everything else of the routine game (SEED-261204-eji).
- **A "Train this" link** from the Library's threat-blindness stat.
- **Excluding stretches already seen in Blunder Check** (D-08): only if both modes turn out to concentrate on
  the same blunders.
- **A worker-fleet job type** for preparation: only if prod CPU becomes a problem.
- **Ordering windows by difficulty** with `game_flaws.maia_best_reply_prob` (how likely a peer opponent finds
  the refutation, a stored proxy for how visible the threat is).

## Open, answered inside the phase

- Whether a filter on stored flaw data lifts the anchor hit rate above 30%. Measured in step 2 or 3 and
  recorded with AC-13. Candidates: the tagged allowed tactic, the D-27 filter, and a null-replay check that
  needs no engine: replay the stored refutation line from the position before the blunder with the player
  passing; if its first move is legal there and the quiet walk still wins >= 2, the threat probably
  predated the blunder. Not measured yet.
- Whether the drill builds the unprompted habit cannot be answered here; it can only be read later from
  trainers' threat-blindness stat.

## Related

- Seeds: SEED-261204-z0n (this), SEED-261204-eji (routine game against a bot), SEED-261114-iuv (closed, threat
  and chance blindness), SEED-261108-dk0 (closed, Blunder Check).
- Precedent: Phases 248 to 251 in `.planning/milestones/v2.30-phases/`.
- Code: `app/services/blunder_check_rules.py`, `app/services/blunder_check_service.py`,
  `app/services/train_foreign.py`, `app/services/train_pool.py`, `app/services/engine.py`,
  `app/services/line_material.py`, `app/services/facepalm_inputs.py`, `app/services/facepalm_score.py`,
  `app/models/blunder_check.py`, `frontend/src/lib/blunderCheckDrill.ts`, `frontend/src/pages/Train.tsx`.
- Measurement script and raw results (gitignored): `temp/threat-check/threat_rate.py`,
  `temp/threat-check/threat_res2.json`.
