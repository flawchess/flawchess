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

Calibration checkpoint (AC-3), 2026-12-04. The owner delegated the decisions to Claude ("make reasonable
decisions"); detailed feedback comes in the MVP UAT, where any of these can still change. Evidence:
`reports/threat-check/calibration-2026-12-04.md`.

- **D-30 Thresholds frozen as drafted**: 0.15 / 0.08 ES, 2 / 1 material, 4 plies (walk depth 3). D-28 stays:
  a win first showing at depth 5+ is unclear. AC-1 reading: a double attack delayed by ONE in-between move
  is read as a threat at depth 3 (the walk's capture extension counts the win), so AC-1's "delayed" entry is
  a depth-5 win (fixture: seed-55, seed-50, seed-26).
- **D-31 The walk's desperado exclusion is off for the grader** (narrows D-26). On the null-move board it
  credits the threatening side with every trade it starts by a quiet move (a queen trade read as +9); wrong
  in 9 of the 11 positions it changes. `THREAT_WALK_DESPERADO_EXCLUSION = False`; facepalm unchanged.
- **D-32 Material-only lines are unclear**: a line winning >= 2 within 4 plies at a cost below 0.08 (but
  >= 0) is a near-threat, so an arrow whose own line wins material is never a false alarm.
  `MATERIAL_ONLY_NEAR_ES_DROP = 0.0`.
- **D-33 An anchor is "executed"**: the position before the blunder holds a threat AND the game's punishing
  reply (first move of the stored refutation) is an accepted arrow, so "you ignored this threat" is true.
  Candidates are tried in this order: the engine-free null replay passes first (the stored refutation,
  replayed with the player passing, still wins), then the other allowed-loss blunders ordered by
  `material_loss` (D-27 as ordering, not a gate: the decaying mean rates a fork at about 1.45). A candidate
  that does not confirm is dropped after its one search (D-13).
- **D-34 Window shape and mix as drafted** (D-20, D-21): always-"No threat" scores about 41%.
- **D-35 A false alarm on an arrow outside the key** gets one restricted search of the drawn move when the
  solution is opened, so D-10's screen has a line to show.

Build, 2026-12-04 (Claude, under the same delegation; the owner can override each):

- **D-36 A failed anchor candidate is remembered** in `threat_check_anchor_rejections` (game, ply), so a
  later preparation never searches it again. AC-4's "stores nothing" is read as "stores no window": without
  the record, a trainer's rejected candidates would be re-searched every session and the waste would grow as
  the executed ones are used up.
- **D-37 The drawn question count is cut to the clean stretch** before the anchor (an earlier flaw of the
  responder, the ply floor) instead of trying another anchor, so the anchor search is never wasted. Windows
  run a little shorter than the drawn count on average.
- **D-38 Foreign windows come from the game owner's side**, rated by the owner's rating, as Blunder Check's
  foreign draw does; one window per game per preparation run.

Owner, 2026-12-04, MVP UAT round 1 (feedback: a one-question window makes no sense; Analyze should open
the game; the solution's lines and arrows are not understandable):

- **D-39 Window length is Blunder Check's: 3 to 5 questions** for anchored and threat-free windows alike, one
  shared draw so the length carries no information. Replaces D-20's 1 to 6 and 4 to 6. An anchor whose clean
  stretch (D-37) gives fewer than 3 questions is dropped before any search, not served short. Cost: fewer
  usable anchors. Measured on the owner's dev account: 74 of 120 candidates keep a long enough stretch, and
  8 of the 21 that pass the null replay. Supply per trainer is re-measured under AC-13.
- **D-40 Analyze opens the game**, as Blunder Check does: `/analysis?game_id=…&ply=…` at the position before
  the blunder (the anchor) for an anchored window, at the last reached question for a threat-free one. The
  solution sends `game_id` for foreign games too (Blunder Check already does). Replaces the FEN link, which
  opened the null-move position.
- **D-41 The solution shows one line per question: the threat** (narrows D-10). For the anchor it is the move
  the game punished with (D-33), else the best accepted move. What it wins is said in words (wins material,
  mates), without ES percentages. Other accepted moves are named in text ("Also: Qh5"). Quiet and near-threat
  lines are not shown: they are grading evidence (e.g. a capturing piece retreating to safety counts as a
  near-threat by its ES cost), not teaching material. A wrong arrow or false alarm keeps the drawn move's own
  line (D-35), since it answers "why not my move".
- **D-42 "In the game" on the anchor question**: the move actually played and the opponent's punishing reply
  (the stored refutation), steppable on the board, for own and foreign games. "You played" wording only for
  the trainer's own game (AC-12); a foreign game names the side.
- **D-43 Solution arrows**: one red arrow, the threat of D-41. The drawn arrow is green when right and a
  distinct neutral colour when wrong (key and wrong arrow were the same red). A one-line legend with colour
  swatches. The board at step 0 is the real question position.
- **D-19 stays**: questions right after a capture are kept. "What does the opponent threaten" is answered by
  the continuing capture (Bxf8 after Bxg7); the player's own recapture is a Level 2 idea (Deferred).

Build, 2026-12-04, UAT round 1 (Claude):

- **D-44 A search that returns nothing rejects no anchor.** D-36 recorded a rejection whenever a search had
  been spent, also when the engine gave no answer; a preparation run without a working engine marked every
  candidate it touched as rejected for good. The grader now counts failed searches and a rejection needs a
  verdict. Test: `test_failed_search_does_not_reject_the_anchor` (fails with the guard reverted).

UAT round 2, 2026-12-04 (owner: "winning a clean pawn in one move counts as a threat"):

- **D-45 A capture that keeps its material is a threat at a lower bar** (amends D-02, D-30, D-32). UAT:
  Qxa2 won a clean pawn at a cost of 0.07 ES, was graded "no threat", the arrow a false alarm, and the copy
  said "wins nothing" beside a chip saying "+1". Two rule changes and one copy change:
  1. Capture tier: a move that itself captures and keeps >= 1 material at the line depth is a threat when it
     costs >= 0.05 ES (`CAPTURE_THREAT_MIN_MATERIAL`, `CAPTURE_THREAT_ES_DROP`). 0.05 because one pawn
     (100 cp) costs 0.05 to 0.09 ES inside the question band. Quiet first moves keep D-02's bars: with
     "1 material, any first move" 40% of random positions were threats (a pawn falling somewhere in an
     engine line), against 36% with the capture tier.
  2. D-32 widened from >= 2 to >= 1 material: any line that wins material within the depth at a cost >= 0 is
     at least unclear, so such an arrow is never a false alarm.
  3. False-alarm copy follows the drawn move's own line: "wins material, but the engine does not rate it a
     threat" when the line wins something, the borderline wording on an unclear position.
  Measured on the calibration sample (1,084 random questions): threat 23.7% -> 36.3%, unclear 29.1% -> 26.8%,
  none 47.2% -> 36.8%. Lead-in questions: threat 32% -> 45%; anchors confirmed as threats 41% -> 53%.
  Consequences not re-measured: threat-free windows are harder to build (a threat verdict restarts the run),
  and D-34's always-"No threat" score (41%) drops. AC-1's "a pawn attacking a pawn (not a threat)" now
  reads: not a threat when the capture is answered by a recapture; a threat when the pawn is kept (fixture
  `pawn-attacks-defended-pawn`, test `test_recaptured_pawn_is_no_threat`). Tests: fixture
  `uat-pawn-win-small-cost` and the capture-tier boundary tests in `tests/services/test_threat_grader.py`
  (9 fail with the tier disabled). The calibration report of 2026-12-04 predates this and is not regenerated.
  Windows prepared before the change keep their old verdicts.

UAT round 3, 2026-12-04 (owner: "use the feedback elements from Blunder Check"):

- **D-46 The solution screen is built from Blunder Check's parts** (carries out D-10, amends D-41 to D-43).
  The host's verdict card (a strip on phones), `TrainLineChips` for the lines (Arrow, Threat, Game; a catch
  is one "Arrow = Threat" chip), the reveal's controls row with Analyze and Next (the fixed bottom bar below
  the side layout) and a move list. The question selector is a row of small chips. At the question position
  the board draws one arrow per chip, the lit chip's opaque and the others translucent
  (`buildChipFocusOverlay`); the game move is the reveal's thin white arrow with the "??" / "???" badge.
  The threat stays red and the drawn arrow green or neutral (D-43); the chips' arrow icons replace D-43's
  legend. What the threat wins is said in the verdict sentence ("bxc5, winning material"), no longer on a
  line card. Not taken over: the move tree, free play, the browser engine and the eval bar. A line here is
  the server's and starts either after the pass or in the question itself, so one tree cannot hold both.
- **D-47 The avatar says what the game blunder was**, with the line of the puzzle reveal and Blunder Check
  ("Bxb4 ??: allowed fork in 1, loses material. Hard to spot (facepalm score 20%)."). The solution carries
  `game_flaw` (tags, type line, facepalm score) once the anchor is reached, read live from the owner's
  `game_flaws` row by the puzzle reveal's builder (`train_repository.revealed_flaw_at`). Without a flaw row
  the line falls back to "Black played Bxb4 in the game, punished by Qb3+." ("You played" for an own game,
  AC-12). This replaces the own-game "which cost 50%" note of D-10 and D-42: `played_cost` is still sent
  but no longer shown. Tests: `test_anchor_solution_carries_the_game_blunder_as_a_flaw`, and "says what the
  game blunder allowed" in `ThreatCheckSolution.test.tsx`.
- Analyze still opens a new tab (D-40): the shared reveal controls take `analyzeNewTab` for it.

Owner, 2026-12-04, after comparing with lichess's "show threat" (a null-move search that draws the best
line, with no threshold and no "no threat"; nothing to take over for the definition):

- **D-48 An arrow outside the graded lines is graded by its own search** (amends D-35 and the Goal's "graded
  from a key prepared in advance"). The key holds the top 4 MultiPV lines, so a qualifying move ranked below
  them was a wrong arrow or false alarm. Measured on the calibration sample with one extra search restricted
  to the moves outside the recorded lines (`temp/threat-check/outside_top4.py`): 47 of 1,084 questions (4.3%)
  hold such a move; 37 of 394 threat questions (9.4%) have an incomplete key, mostly because strong quiet
  moves without material take top-4 slots; 10 questions (0.9%) would change verdict. D-35's restricted search
  (`search_arrow_line`, about 0.5 s) now runs when the answer is graded, only for an arrow outside the graded
  lines, and is stored on the answer so the solution reuses it. A "threat" line is a catch on a threat
  question (3 points). On an unclear or threat-free question a "threat" or "near" line is accepted for the
  question's own points (1), which carries out D-32 ("never a false alarm"). The stored verdict and the
  points possible do not change, so "No threat" on one of the 10 flipped questions still scores. A failed
  search keeps the keyed grade, and the solution retries it as before. The solution adds a caught arrow to
  the question's key so it is named as the threat. Rejected: a second restricted search for every question
  in preparation (doubles the search cost to fix what only matters when that move is drawn). Tests:
  `test_arrow_outside_the_key_is_graded_by_its_own_line` (7 cases, all fail with the search disabled) and
  `test_keyed_arrow_and_no_threat_spend_no_search`.

Owner, 2026-12-04, MVP UAT round 2:

- **D-51 Analyze opens the game at the question on screen** (amends D-40). Each solution question carries its
  own game `ply`; the window-level `analysis_ply` is gone. The solution opens on the last reached question,
  so the first click still lands before the blunder. Tests: the `ply` asserts in
  `tests/routers/test_threat_check.py`, and "opens the game at the question on screen" in
  `ThreatCheckSolution.test.tsx`.
- **D-49 User-facing wording: "sequence" and "move".** A sequence is the stretch of one game, as in Blunder
  Check. Its prompts are counted as moves, one per opponent move: counter "Move 2", chips M1, M2. The owner
  first asked for "sequence" / S1 for the prompts; that would have given both levels one word, so the
  prompts got "move" instead. Scope: UI copy and testids only. Code, API fields and DB keep "window" and
  "question", as Blunder Check's code keeps "window" (shared types and components).
- **D-50 The host bot talks in the drill**, as in Blunder Check: `TrainBotBubble` under the board. The Ready
  gate says which side the player has ("You play white. Your opponent moves next."), because the board
  orientation alone is unclear in an endgame. During a question the bubble holds the prompt ("Draw your
  opponent's threat."), the move counter, the grade and the No threat button, with the countdown ring in
  the avatar's place. One bot per sequence, shared by the drill and its solution (drawn in
  `ThreatCheckTab`). The copy is short on purpose: longer lines put Ready and No threat under the bottom
  bar at 375x553. Measured in the browser: both buttons end at 485 px (bar at 492) at 375x553, and at 546
  and 570 px (bar at 602) at 475x663.

Owner, 2026-12-05, UAT round 4:

- **D-52 The low-time sound plays in the drill**, once per question as the ring turns red (the last third of
  the question time, Blunder Check's `timerZone` rule). Checked in the running app: the clip starts 7.3 s
  after Ready (0.55 s of move animation plus two thirds of 10 s).
- **D-53 The solution shows Stockfish lines** (amends D-46's "no browser engine"). The reveal's Stockfish row
  sits under the move list for the position a line has stepped to, with the lines setting. Not at the
  question position (the chips there are the server's key) and not on a finished game. There is still no
  move tree: a clicked engine move replaces the rest of the line on screen, and picking a line chip or a
  move chip restores the server's line. Tests: "shows Stockfish lines below the question position and plays
  a clicked one" and "has no Stockfish row on a finished game" in `ThreatCheckSolution.test.tsx`.
- **D-54 The threat definition is turned around: forced material first, expected score second** (direction
  agreed, amends D-02, D-03, D-26, D-28, D-45 and D-48 once implemented; the rules are settled after the
  owner's spot-check). Found on a UAT puzzle (N3h4 graded a threat): the ES drop is measured against the
  player's own move, so an opponent move that only parries the player's threat (Ra2, Be3 against Nxf2+)
  costs 0.4 to 0.5 ES, and the material was the defender's own exchange sacrifice in the engine line.
  ES cannot tell "takes what I have" from "stops what I was about to take". New definition: after the pass,
  an opponent move that forces a net material win or mate within the move plus 3 plies (captures played
  out) against the defence that keeps the most material, found by an alpha-beta search on material alone
  over all legal moves. A two-move threat is in scope (the horizon holds the set-up move and the
  execution). The engine stays as a second opinion: a sanity check that the line is not good for the
  player, and an "unclear" verdict for a line that stands out by 0.15 without forced material (mating
  attacks, pawn races: about 1% of positions). Measured on the calibration sample (2,535 positions,
  `temp/threat-check/material_search.py`): 994 of 1,091 current threats stay threats, 97 are dropped, 173
  are new (46 outside the engine's top four, which removes D-48's blind spot); "unclear" falls from 27% /
  33% / 25% to 4% in all three samples. A blunt alternative (0.15 above the weakest material-less engine
  line) flipped 394 threats and is rejected. Open: the node cap and its fallback (median 0.67 s, worst
  90 s per position in Python), naming the executing capture when a loss is unstoppable, whether a pawn
  win in a decided position is a threat, and an engine score for moves outside the top four. Spot-check
  sheet: `reports/threat-check/material-search-spotcheck-2026-12-05.md` (43 disagreements in 8 groups).

Owner, 2026-12-05, after the spot-check (43 positions labelled; "I value simplicity in a ruleset over a few
more matches with my labels"):

- **D-55 The grader's rules: a material test or an engine test** (implements D-54; replaces D-02, D-03, D-26,
  D-28, D-32 and D-45, narrows D-48). Everything is judged on the position after the player passes:
  1. Eligibility: not in check, ES before the question inside the band (D-56).
  2. Material test, on every legal opponent move: the opponent forces a net win of a pawn or more
     (`THREAT_MIN_MATERIAL` 1), or mate, within that move plus three plies (`THREAT_LINE_DEPTH`), whatever
     the defender plays; captures still pending are played out. Then the move is a threat.
  3. Engine test, on the four MultiPV lines: a move is a threat if it costs at least 0.15 ES
     (`THREAT_ES_DROP`) and at least 0.15 more than the fourth-best line (`THREAT_STANDOUT_ES_MARGIN`).
  4. Verdict: threat when a move passes 2 or 3 (any such move is an accepted arrow); unclear when none
     does but an engine line costs 0.15 or more (those lines are the accepted arrows, next to "No
     threat"); none otherwise.
  Why two tests: ES is measured against the player's own best move and material on an engine line can be the
  defender's choice (D-54), so the material test asks only what can be forced. It is blind past its horizon
  (mating attacks, promotion races); the engine test covers that, and its comparison with the fourth-best
  line keeps out positions where every opponent move is good because the player needed their own move.
  Evidence from the labels: forced pawn wins were called threats (14 of 23, 2 not), lines that stand out
  were all called threats (8 of 8), material on an engine line without stand-out was not (1 of 7). D-55
  matches 22 of the 25 labelled threats on a sheet made of disagreements. Three simplifications were chosen
  over a closer fit, each with a known cost:
  - No "unclear" tier for a quiet move that wins one pawn (99 of 2,535 positions become threats).
  - No material condition in the engine test: a positional stand-out counts (2.9% of questions; the owner
    labelled one such position, number 6, no threat).
  - The defender may play any legal move in the material test, also an engine blunder, so a pawn win that
    needs a sensible defender is missed (positions 1, 2, 7; about 1.5% of threats).
  Dropped after a test: "a forced win counts only if the engine does not dislike taking it" explained 1 of
  the 9 unclear or no-threat labels it was meant for.
  Code: `app/services/threat_material.py` (the search, pure Python, node cap 300k: 0.3% of positions hit
  it and ask no question), `threat_grader.py` (the steps), `threat_search.py` (runs the search in a thread).
  The key now holds every forced win, also outside the engine's lines, so D-48's restricted search of a
  drawn arrow can no longer make a catch; it still accepts a costly arrow on an unclear or threat-free
  question and feeds the false-alarm solution (D-35). A graded line carries `forced`; a forced win outside
  the engine's lines has no ES (`gain` and `es_after` are null) and shows the search's own line.
  Report: `reports/threat-check/calibration-2026-12-05.md`.
- **D-56 Questions only in undecided positions** (tightens D-18): Blunder Check's undecided rule, an eval
  between -2 and +3 from the player's side (ES 0.32 to 0.75), in place of the 0.10 to 0.90 band. Outside it
  ES is flat, so the engine test cannot see a piece win, and a threat in a decided game teaches little. It
  removes 31% of the recorded positions. The owner labelled several pawn wins in lost positions as threats:
  this is a choice about what to drill, not a correction.
- **D-57 The solution names the heaviest threat** (amends D-41). The key can hold a dozen forced wins and is
  stored alphabetically, so the shown threat (when neither the drawn move nor the game's reply is in the
  key) is the mate, else the move forcing the most material; the explanation names three other accepted
  moves and counts the rest.
- **D-58 No threat-free windows** (drops D-21, narrows D-05 and D-07; owner: "they tend to be very boring").
  Every window is anchored. Under D-55 a run of three questions without a threat exists in 13% of recorded
  five-question stretches, and a dry run needed 126 searches and 113 s for four such windows (seven
  anchored ones: 50 searches, 52 s). Known cost: a window always ends in a threat, so the last question
  of a full-length window is given away; earlier threats (76% of simulated windows) keep the others
  open, and always answering "No threat" scores 13%. The stored `kind` column and its "threat_free" value stay for now (removing them means editing
  the unreleased migration and re-migrating dev); nothing writes or serves that kind any more.

Owner, 2026-12-05, UAT round 5 ("engine lines live and free move exploration, like the other modes"):

- **D-59 The solution board follows the reveal move tree** (replaces D-53's line stepper, amends D-46's "no
  move tree"). `useTrainRevealTree` and `TrainMoveTreeList`, wired as in Blunder Check: a chip owns its first
  move, the rest of its line is the dimmed preview (the server's line as the seed, the live engine line once
  it reaches depth 10), the Stockfish row and the engine arrows follow the board, and a move played on the
  board forks a graded sideline. A question has two start positions, so it has two trees: one after the
  player's pass (Arrow, Threat) and one in the question itself (Game, the player's own tries). Only the tree
  on screen runs its engine; the other rests at its start. At the question position a piece of either colour
  can be moved, and its colour picks the tree. Known and accepted: once the board is on the game move, the
  live line can show a different reply than the one the game punished with (the verdict still names it);
  switching trees restarts the engine worker. The Stockfish row is now hidden
  on a finished game in every mode (shared `TrainMoveTreeList`; the other two showed a skeleton there).
  Tests: the four "(D-59)" cases in `ThreatCheckSolution.test.tsx`; browser run on the dev app.
- **D-61 The solution has the eval bar** (owner, same day), as Blunder Check: the engine's reading of the tree
  on screen, a finished game's result from the rules. At the question position that is the lit chip's
  start: after the pass on Threat or Arrow (so the bar already shows what the threat is worth), the question
  itself on Game. Test: the eval-bar assert in "has no Stockfish row on a finished game".
- **D-60 Black's pass ends the move** (bug found in the D-59 browser run): `nullMoveFen` raises the move
  number when Black passes, so White's threat is numbered 18 after Black's move 17, not 17 again. Test:
  "counts Black's pass as the end of the move" in `threatCheckDrill.test.ts`.

Owner, 2026-12-06, UAT round 6 ("I don't see how these other moves are threats to win material"; the
solution read "Threat spotted: Nxd7, winning material. Also a threat: e4, g4, c4 and 1 more."):

- **D-62 A forced win counts only in the top material tier** (narrows D-55 step 2 and step 4, amends D-57).
  With a queen en prise, every move that adds a second attack forces something (a pawn push hitting a
  bishop, a pawn capture the defender cannot answer), so D-55 accepted moves that only ride on the queen
  capture. Rule: among the forced wins of a position, a material win is a threat only if it wins at most
  `THREAT_MATERIAL_TIER_MARGIN` (1) less than the heaviest material win; a mate is always a threat and sets
  no tier. A forced win below the tier is a rider: never a threat, also not by the engine test (what it
  costs is the threat it rides on), kept among the graded lines as `near` or `quiet` with `forced` and its
  material, so the solution can say "wins material, but there was a bigger threat". The owner chose the
  rule on the key over a filter on the copy alone.
  Known cost: a separate, much smaller threat next to a big one is a wrong arrow (fixture `seed-699`: a
  knight en prise next to a fork of king and queen). No cheap test for "depends on another threat" exists
  in the material search; a static-exchange test for banked captures would recover that case and was left
  out for simplicity.
  Measured on the recordings (rule on against off): no verdict changes; the key shrinks in 80 of 314 seed
  threats, 69 of 235 anchors and 116 of 345 lead-ins, mean key size 2.9 to 1.9, 3.1 to 2.2 and 3.6 to 2.2;
  anchors whose game reply is in the key 140 to 127 of 363 (the lost ones punished with the smaller win).
  Tests: the four "material tier" cases in `test_threat_grader.py`, five fixture entries tagged `rider`,
  "(D-62)" in `ThreatCheckSolution.test.tsx`. Calibration variant "no material tier" grades the old rule.

Owner, 2026-12-06, UAT round 7 ("Bd6 is not a threat in this position yet. It would become a mate threat
if white had to pass 2 turns"; the solution read "Threat spotted: Qxg5, winning material. Also a threat:
Bd6."):

- **D-63 Next to a forced win, the engine test needs that win's cost** (narrows D-55 step 3). Bd6 passed
  the engine test: it cost 0.27 ES against 0.09 for the fourth-best line. But the knight on g5 was en
  prise (Qxg5 forced, 0.50), and Bd6 only added a mate threat one move later, so White answers both with
  one move and still stands worse. Rule: when the position holds a forced win in the key, an engine line
  without a forced win is a threat only if it costs at least as much ES as the costliest such forced win's
  engine line; otherwise it is a `near` line. A forced win outside the engine's lines sets no bar (it costs
  less than all four lines). Without a forced win the engine test is unchanged.
  Considered: the engine test off whenever a forced win exists (simpler). Rejected because it turns a
  bigger deep threat next to a small forced win into a wrong arrow (recorded: Qa5+ at 0.34 next to a pawn
  win at 0.31).
  Measured on the recordings: questions with a forced and an engine-only threat in the key 54 to 12 of 894
  threat questions (50 moves leave the key); no verdict changes; anchors whose game reply is in the key
  127 to 125 of 363. Fixture `seed-10` (Re8 beside Nxc5) changes. No new threshold.
  Tests: the three "beside a forced win" cases in `test_threat_grader.py`, fixture tag
  `standout-below-forced-win`.

Owner, 2026-12-06, UAT round 8 ("the session I got only has one puzzle", after a reset that also cleared
the pool):

- **D-64 A session is filled from the trainer's own games when the pool is short** (amends D-07 and D-13).
  Three gaps let a thin band (dev: 19 foreign games near the owner's rating, of which the 20% sample
  found two) produce a one-window session: a session started without a prepared one was composed from the
  pool alone and served as it stood, a foreign slot never fell back to an own window, and the preparation
  built own windows for the drawn own slots only. Now:
  1. `compose_windows`: a slot whose source is empty takes a window from the other source.
  2. `prepare_next_session`: the pool is refilled first, then own windows are built for the own slots
     and for every slot the pool cannot fill.
  3. `start_or_resume`: when the supply is short of a full session, nothing is served; the start answers
     409 (the "being prepared" empty state) and schedules the preparation, whose prepared session the
     next start activates. A session is shorter than six only when own games and pool together cannot
     supply more (a guest in an empty band).
  The 50% own share (D-07) is the target mix, not a cap. Cost: the first start in a thin band waits for
  one preparation (about a minute) instead of opening a short session at once.
  Tests: `test_foreign_slot_without_pool_supply_takes_an_own_window`,
  `test_preparation_builds_own_windows_for_slots_the_pool_cannot_fill`,
  `test_no_window_is_served_twice_and_a_short_supply_is_prepared` in `tests/routers/test_threat_check.py`.

Owner, 2026-12-06, UAT round 9 ("None of these are threats. The opponent just captured black's knight with
Nxe4. The logical response is to take back. Of course white could save the knight with several moves, but
that is not a threat we want to practice on"; the solution read "The opponent threatened Nc3. Also a threat:
Ng3, Nc5."):

- **D-65 A parry is not a threat** (narrows D-55 step 3 and step 4). The three knight retreats passed the
  engine test: they cost 0.43 to 0.46 ES against 0.23 for the fourth-best line, and no material was forced.
  What they cost was Black's recapture. This is D-54's confusion ("stops what I was about to take"), which
  the fourth-line comparison only keeps out when most opponent moves parry; here three did.
  Rule: when the player can take a piece with profit in the question position (a legal capture whose static
  exchange on that square is above zero), an opponent move after which the best of those captures is worth
  less is a parry: the piece stepped aside, got a defender, was shielded, or took something itself. A parry
  is `quiet` at any cost, so it is neither a threat nor a near line, in the key and in the restricted search
  of a drawn arrow (D-48). A forced win is untouched: the material test counts from the board as it stands,
  so a retreat that wins on its own (a fork) stays a threat. No new threshold.
  The count is static (attackers and defenders of one square; turn, pins and checks ignored), so a check or
  a mate threat that leaves the piece en prise is no parry.
  Considered and rejected:
  - The engine test off whenever the player has a forced win of their own (the material search run for the
    player): 27% of questions hold one, and it drops real threats next to it (f6 with mate on g7 while the
    player could take a pawn).
  - "The player's best forced win shrinks after the move", by the material search: it also flags that f6,
    because the player must answer the mate threat and has no time to take.
  - Netting what the move itself captures against the player's captures: it flags a pawn capture elsewhere
    while the player's capture stays (bxc6 with a pawn fork to follow).
  Known cost: a move that parries and also starts something past the material horizon is no longer a
  threat, and a piece that sells itself counts as a parry even when the trade is the point (recorded anchor
  1274415-50: Nxg4 takes a rook and removes an attacker of the player's target). A second attacked piece
  that sells itself while the first stays en prise is still a threat by the engine test (fixture
  `seed-1281`, Bxb8).
  Measured on the recordings (rule on against off, 1,740 questions): 11 threat questions become none and 4
  unclear, 31 unclear become none; the key changes in 33 more. Shares: threat 51.4% to 50.5%, unclear 10.5%
  to 8.9%, none 38.2% to 40.6%. Engine-test threat moves 126 to 100. Anchors confirmed 235 to 230 of 363,
  with the game reply in the key 95 to 90 (`calibrate.executed`).
  Copy: a false alarm on a parry reads "Nc3 only saves a piece you could have taken. That is no threat."
  A graded line carries `parry`.
  Code: `threat_material.capture_gain` (the static exchange), `threat_grader.capture_targets` and
  `_is_parry`. `grade_line` now takes the question position. Calibration variant "no parry test" grades the
  old rule.
  Tests: the nine cases under "The static exchange and the parry test" in `test_threat_grader.py` (five of
  them and six fixture entries fail with the rule off), fixture tags `parry` and `own-capture-kept`
  (`uat-knight-retreat-after-capture` is the reported position), "(D-65)" in `ThreatCheckSolution.test.tsx`.
  Live check: the reported position through `grade_question` with a real search gives none, four parry
  lines. Windows prepared before the change keep their stored verdicts.

Owner, 2026-12-06 ("On the threat check solution screen, render the 'also a threat' moves with transparent
arrows. Analogous to what we do in personalized puzzle red herrings."):

- **D-66 "Also a threat" moves are translucent arrows** (amends D-41 and D-43). At the question position
  the board draws one arrow per move the explanation names after "Also a threat", in the threat's red. They
  have no chip, so the chip focus never lights them: they stay at the dimmed opacity
  (`TRAIN_FOCUS_ARROW_DIM_OPACITY`) beside the lit threat, as a red herring's certified alternatives do on
  the puzzle reveal. The arrows and the copy come from one list with one cap (three, D-57), so the board
  never shows a move the text does not name; the moves counted as "and N more" get no arrow. No badge and
  no legend entry. The arrows paint beneath the chips' arrows and disappear below the question position,
  like the others.
  Code: `threatCheckSolution.alsoThreatUcis` and `solutionOverlay`'s second argument.
  Tests: "(D-66)" in `ThreatCheckSolution.test.tsx` (colour, opacity under either lit chip, none without a
  threat), and the D-55, D-41 and catch tests now expect the extra arrows.
  Browser check: dev session window 98, question 1 (key `c5b3 c5e4 f6e4`): Ncxe4 opaque, Nfxe4 and Nb3
  translucent, gone after one step forward and back again at the question.

Owner, 2026-12-07, after labelling the 24 positions of review section R5 on the spot-check sheet ("I think
the rule is mostly good, but some positions were hard to judge", "my labels are up for debate", then "Let's
go with your recommendation"):

- **D-67 A delay is not a threat** (narrows D-55 step 2 and step 4, next to D-62). The owner's R3 call on
  the first sheet: with a piece en prise, every waiting move also "forces" the win within four plies and
  lands in the key (25 moves with a pinned rook, 16 with a trapped bishop); only the imminent threat counts.
  Rule: a material win of the top tier leaves the key when another one makes it redundant, by either test:
  1. **It wins as much sooner**: the other move has forced at least as much at every depth (0 to 3 plies
     after the move, captures played out) and reaches this move's full win at a smaller depth.
  2. **It takes the same pieces sooner**: every piece this move's line takes, the other line takes too and
     no later, at least one of them sooner (a check or a second attacker in front of the same capture).
  Never a delay: a mate; a move that passes the engine test's two numbers on its own (0.15 ES and 0.15
  above the fourth line), since that is the engine's own choice of threat; a win the search could not
  profile; and wins that only make each other redundant (the same threat in two move orders: a move leaves
  only for a win that itself stays; this keeps a move in 6 of 2,527 recorded positions, one of them a
  question). A delay stays among the graded lines
  as `near` or `quiet` with `forced`, its material and `delay`, like a rider. A drawn arrow on it is a wrong
  arrow; the copy reads "Bb3 wins material, but later. The direct threat was Bxf7+, winning material."
  The draft shown on the sheet (three clauses: as much sooner, same piece sooner, same capture after a
  trade) matched 15 of the 24 labels and was replaced:
  - It clocked a move by its full win, so a capture that wins part at once and the rest later looked slow:
    Bxb3+ left the key while 21 waiting moves stayed (R5.8), Nxf2 and Bxf1 were dropped (R5.5, R5.13).
    "At least as much at every depth" fixes that.
  - "Same piece sooner" had no size check: Kxf2 (3) dropped Ng5 (4, with a mate threat) in R5.10.
  - The trade clause was rejected by the owner in all three positions where it fired as trade then
    capture ("a valid capture-the-defender tactic", R5.11, R5.14, R5.15). It is left out. A version with an
    exception for a traded-off defender fitted all four trade labels and was not taken (a third clause).
  Stockfish at depth 20 on the disputed positions: Bd4 in R5.13 is +3.8 for the opponent while Bxf1 leaves
  the player ahead (-2.4), and Nxf2 in R5.5 is the only move that holds; both were dropped by the draft.
  That is the reason for the engine guard.
  Result against the labels: 18 of 24 on R5 (draft 15) and 5 of 7 multi-move positions of the first sheet
  (draft 6); wrongly kept or dropped moves on R5 4 and 3 (draft 22 and 9). Where the rule still differs,
  and why it stays:
  - R5.6: b6 stays next to Rxd6 (label: fine to drop). It is the engine's refutation, 0.25 ES against 0.06.
  - R5.7: Rxe4 stays next to Nxe4 (label: drop). The engine's second choice, 0.33 ES, the same knight.
  - R5.8: the key is Bxb3+ alone (label: also Nd4 and Nd2). Both take the same rook a move later.
  - R5.9: Nxc2 leaves (label: keep). It wins as much as Nxe6 a ply later and costs 0.13 ES against 0.36.
  - R5.15: exf4 stays next to Nxe3 (label: drop, "a blunder"). It wins the pawn and leaves the opponent
    +1.6 against +4.1; a matter for the material test (D-55's defender), not for the key rule.
  - R5.17: Rd1 stays next to Bf4 (the draft dropped it): the same pawn by another route at the same speed.
  - First sheet 30 (`seed-1432`): Bb5 stays next to Bd5. First sheet 27 (`seed-463`): Rxe7, a rook trade
    before Bxa2, stays: the cost of having no trade clause.
  Measured on the recordings (rule on against off, 1,740 questions, 879 with a threat): no verdict changes;
  the key changes in 203 threat questions (622 moves leave); mean key size 2.03 to 1.32; keys of four or
  more moves 78 to 9; anchors whose game reply is in the key 90 to 81 of 363.
  Code: `threat_material.forced_wins` profiles every material win when a position holds two or more
  (`ForcedWin.gains`, `ForcedWin.captures`; a node budget of its own, `MaterialSearch.nodes` unchanged),
  `threat_grader._delays` and `GraderRules.delay_test`. `material_wins.json.gz` is re-recorded with the
  profiles (same wins, lines and node counts as before). Calibration variant "no delay test" grades the
  old rule. No new threshold.
  Tests: the cases under "The delay test (D-67)" and the four profile tests in `test_threat_grader.py`
  (17 tests fail with the rule off, 11 of them fixture entries), seven new fixture entries tagged `delay`,
  `delay-stands-out` or `trade-first` (six older entries change their key), "(D-67)" in
  `ThreatCheckSolution.test.tsx`.
  Live check: R5.8 and R5.13 through `grade_question` with a real engine give the keys Bxb3+ and
  Bd4, Bxf1 (1.8 s and 2.2 s). Windows prepared before the change keep their stored keys.
  Open for the owner: the wrong-arrow copy for a delay.

Owner, 2026-12-08, explore session ("add a toggle in the Board card of the settings to turn on red
arrows for showing threats in the position (default: off)"; "create the seed, and implement it in this
phase"). Seed: `.planning/seeds/SEED-261208-r4k-threat-arrows-board-setting.md` (stage 1 here, stage 2 open).

- **D-68 Threat arrows on the analysis board, beta only.** A "Threat arrows" switch in Settings > Board
  (default off, part of Reset, shown to beta users only) draws red arrows on the analysis page for the
  moves this grader calls threats: what the side that just moved would play if the side to move passed,
  following the board (both colours, every ply). A beta endpoint, `GET /threat-check/position-threats?fen=`,
  runs the drill's own grader on the position (`threat_overlay.position_threats`: the position search for
  the ES, the MultiPV 4 search after the pass, the material search), so the overlay debugs exactly the
  code that grades the drill. Differences from a question, all for a display: every position is graded,
  also outside the undecided band (D-56; a hanging piece in a won game is shown, the engine test is
  nearly blind there); a capped material search still shows what it found; in check and on a finished
  game nothing is drawn. Only the "threat" verdict draws: unclear lines, riders (D-62) and delays (D-67)
  do not. Every threat is drawn alike, solid red (amended the same day, below).
  Not in the Train drills or their solutions, bot games or Openings. No readout and no loading cue (owner:
  "Just showing the arrow is sufficient"): for about 2 s "no arrows" can mean either. A request goes out
  after the board rests 400 ms on a position (fast-forward asks nothing), a stale one is aborted, and a
  result is drawn only on its own position; results are cached per position (FEN without clocks) in the
  browser and in a 4,096-entry LRU on the server, cleared by a deploy. No stored analysis can be reused
  (the position after a pass never occurs in a game), and MultiPV 2 was considered and dropped: at a fixed
  node budget it saves no time and it would change the engine test's comparison with the fourth line.
  Stage 2 of the seed (a TypeScript port in the browser, for everyone) waits until these rules freeze.
  Measured on the dev box: 2.3 to 3.0 s per uncached position, 20 ms cached.
  Amended 2026-12-08, owner UAT (game 3257948, ply 3: "I don't see why Nxd4 is a heavier threat than
  exd4"; "We could render all threats solid"): the first build drew the heaviest threat (D-57's order)
  solid and the rest dimmed. Both moves force the same pawn; with no mate and equal material the order
  fell back to the line order, which is Stockfish's MultiPV order after the pass (Nxd4 first, though its
  expected-score cost was the lower one, 0.152 against 0.160). The overlay no longer ranks: every move in
  the key is an equally correct arrow in the drill, the dimming on the solution exists to match its copy
  (D-66) and the analysis board has none, and the key only holds wins within one pawn of the biggest
  (D-62), so a real difference is rare. Seen for the drill, not changed: the solution's named threat
  (D-57) uses the same tie-break.

Owner, 2026-12-10, review of the threat arrows on the analysis board (eight positions of games 3257948
and 3257944, `overlay-review.md`; "Enable the fixes you suggested. The ones which are clear
improvements."):

- **D-69 Four key rules and one overlay rule from the threat-arrow review** (narrows D-65 and D-67, widens
  D-55 step 3 and D-68). The owner's calls: a move that hits a piece first and takes the same thing a move
  later is no threat (Rfd8 behind Qxc3, "a tempo on the queen"; b4 behind Nc7+, Nd3+ in front of Bxd2+); a
  move that saves a piece and then takes what was loose anyway is none (Ba5); a capture that wins a pawn
  at once is one although other moves cost as much (Qxc2, "a threat doesn't need to be clearly the
  strongest move"); a capture next to a check is one although the checking piece can be taken (Nxf8).
  1. **A delay is exempt only next to a win it costs at least as much as** (`delay_exempt_needs_cost`).
     D-67 never dropped a move that passes the engine test on its own. But a delayed version of a big win
     always stands out, because it is the same win. Now the exemption holds against another win only when
     the move's engine line costs at least as much ES as that win's (a win outside the engine's lines
     costs less than every line).
  2. **Taking the same pieces sooner outranks winning as much sooner** (`same_pieces_outrank`). A check in
     front of a capture scores more at depth 0 than the capture, since its played-out captures run through
     the forced recapture; each move then made the other redundant and both stayed.
  3. **A paying capture needs the plain bar** (`capture_plain_bar`). A capture with a static exchange
     above zero on its square is a threat by the engine test at 0.15 ES (`THREAT_ES_DROP`), without the
     stand-out margin; D-63's bar next to a forced win stays. The engine cost keeps out a capture that
     loses to a tactic.
  4. **A quiet parry that then takes what was loose is no threat** (`parry_forced`). D-65 left every
     forced win alone. Now a forced win is a parry (quiet, out of the key, setting no tier) when its move
     is no capture, passes D-65's test, and its line's first capture is of a piece the opponent could
     already take with profit, for no more than that capture was worth. A retreat that wins something new
     (a fork) stays a threat.
  5. **In check the overlay draws the paying captures** (overlay only). No pass exists in check, so the
     grader cannot run; the board shows every capture of the checking side with a static exchange above
     zero, by its cheapest attacker, never the king. No engine stands behind these arrows. The drill still
     asks no question in check (D-55 step 1).
  Measured (`reports/threat-check/rule-candidates-2026-12-10.md`, `scripts/threat_check/measure_rules.py`):
  the owner's key in 21 of 21 live runs of the seven reviewed positions (7 before); the earlier labels
  unchanged (R5 18 of 24, first sheet 5 of 7 keys and 25 of 43 verdicts); of 1,740 recorded questions 43
  keys change (26 moves leave, 20 join), 14 unclear questions become threats (threat 879 to 893, unclear
  155 to 141, none 706), anchors with the game reply in the key 81 to 83.
  Known cost, open for the owner's spot-check (the report's sheet, section A): about ten of the 24 moves
  rule 1 drops are a second, smaller idea next to a bigger win, not the same win a move later (Bf6 forking
  rook and bishop next to Bxh6). Narrowing rule 1 to lines that take the same piece would keep them and
  catch b4 only in some runs.
  Not taken: a margin on D-63's bar (every move it dropped is one the engine rates above the forced win,
  Qa5+ at 0.34 next to a pawn win at 0.31 among them); "an engine line that plays a forced win a move
  later is a delay" (`engine_delay`, kept as a variant: it fixed none of the reviewed positions in the
  live runs and drops Rc8 in R5.19, labelled ok). Nc4 (a quiet move forcing one pawn the engine barely
  values) stays a threat by the owner's call, so D-55 step 2 stands.
  Tests: five fixture entries tagged `overlay-review` with `test_overlay_review_entry_needs_d69` (each
  grades differently with the rules off, four of them with their one rule off),
  `test_a_check_before_the_capture_needs_both_delay_rules`,
  `test_a_check_in_front_of_the_capture_is_its_delay_though_it_scores_sooner`,
  `test_in_check_the_paying_captures_are_drawn`. Calibration variant "before D-69" grades the old rules.
  Windows prepared before the change keep their stored keys.

Owner, 2026-12-11, second round of the threat-arrow review (three positions of game 3257942,
`overlay-review.md` examples 9 to 11; "threats to gain material should be included, even if they are
punished by stronger replies"; "the ignorable threats should still be shown and included in drills, because
the player needs to take them into consideration and decide deliberately whether to respond or ignore
them"; "we still also want to include threats which threaten tactics like forks, pins"):

- **D-70 The drill asks for the biggest threat, and a paying capture is a threat without the engine**
  (widens D-55 step 2, amends D-62 and D-68, makes D-69 rule 3 a fallback). Three readings of the task
  were on the table: (1) draw the biggest threat, (2) draw any threat that wins material short term,
  (3) find the opponent's strongest move by the engine that happens to win material. The owner chose 1.
  Reading 3 is the definition D-54 left: at example 10 the engine's first line after the pass is c6, at
  example 11 a move that saves a rook, and a threat the player may ignore is by definition not the
  engine's best line. Readings 1 and 2 need the same detector (every short-term material win with its
  size) and differ only in the key, so the detection below holds for both.
  1. **A paying capture is a threat** (`paying_captures`). After the pass, a capture nets above zero by
     the static exchange on its square, counted with the capturing piece itself going first
     (`threat_material.capture_move_gain`; en passant left out, as in `capture_targets`). No engine bar,
     no netting against the player's own captures, and a parry flag (D-65) does not apply. It needs no
     search, so it is the same in three runs.
  2. **Its size is what it takes on its own square, minus what it leaves newly en prise** (owner: "I
     lean towards including such threats ... I still value simplicity, since we have to explain the
     rules to the players"). A capture that the material search also calls a forced win has the larger
     of the two numbers. A capture that takes a rook and then loses the queen to a tactic is a
     rook-sized threat. The subtraction is the owner's UAT of 2026-12-11 (game 3257942, ply 63, overlay
     review 12): exf4 took a loose pawn with the pawn that guarded a bishop the king attacked, and was
     drawn as a pawn-sized threat. `_newly_en_prise`: the player's best paying capture after the
     capture, on any square but the capture's own, above their best one before the pass. So what the
     player could take anyway still comes off nothing (example 11 keeps its three captures), and what
     the capture itself gives up does. One static look, no search. A capture left below a pawn is no
     threat. Switch: `GraderRules.capture_minus_unguarded`.
  3. **One tier over both kinds** (D-62's margin, 1). The heaviest size of the position, forced wins and
     paying captures together, sets the tier; a mate is always in and sets none. In the key: forced wins
     in the tier that are no delay (as before) and paying captures in the tier.
     **A capture the search does not confirm sets no tier for the forced wins** (owner, 2026-12-11:
     "Add the guard rule"). The captures are measured against the heaviest threat of any kind; the
     forced wins only against forced wins, a paying capture that is one included with its larger
     number. A capture the search does not call a forced win may be refuted by a tactic, so it must
     not push a sound, smaller forced win out of the key: at `seed-1109` Bxf4 takes a bishop, Nxf6+
     and Rxe8 answer it, and the forced pawn Bxe4 (the engine's first line) had become a rider. Both
     are in the key now. Switch: `GraderRules.capture_tier_needs_search`.
  4. **A paying capture below the tier is a smaller threat** (`GradedLine.smaller`,
     `ThreatVerdict.smaller`): real, not the answer. A forced win below the tier that is no paying
     capture stays a rider (D-62: with a queen en prise every second attack forces something), and a
     delay stays a delay (D-67); neither is drawn.
  5. **The overlay draws both** (amends D-68's "every threat is drawn alike"): the key solid, smaller
     threats translucent. `GET /threat-check/position-threats` returns `threats` and `smaller`. In check
     (D-69 rule 5) the same two groups, from the paying captures alone.
  How the three positions grade: example 9, exf4 solid and exd4 translucent (Qxd4 too); example 10, Bxe5
  and Nxe5; example 11, Bxc2, Bxe5 and Nxe5.
  Known costs, accepted for the simpler rule:
  - A capture refuted by a tactic is a threat, also when the search sees the refutation inside its four
    plies (33 recorded captures by a static proxy). The four-ply boundary was arbitrary here: at example
    10 it told Bxe5 from Nxe5. The solution copy must not say "wins material" for such a capture.
  - A big punished capture sets the tier among the captures: a sound, smaller capture next to it that
    the search does not force is a smaller threat (1 point). Forced wins are shielded by the guard of
    rule 3.
  - A tactic threat (a fork) is still netted against the player's own captures and missed when the
    player has a bigger one. Subtracting what the player could take anyway makes a parry look like a
    threat again (D-54). No example yet.
  Scoring in the drill (owner, 2026-12-11: "1 point for finding a minor threat but ignoring a stronger
  one is reasonable. I would keep the sequence going in that case"): the biggest threat scores
  `THREAT_POINTS` (3), an arrow on a smaller threat scores `SMALLER_THREAT_POINTS` (1) and the window
  goes on. It is a result of its own, `AnswerResult.SMALLER_THREAT` (7, wire `smaller_threat`), in
  `CORRECT_RESULTS` (the results that keep a window going) and with no window outcome: a window that
  runs to its end with one is `cleared`. The question's possible points stay 3, so the miss shows in
  the score. The smaller threats of a question are its stored lines flagged `smaller`; an arrow on one
  needs no search of its own (it is a graded line). A rider or a delay is still a wrong arrow. On
  screen it is the third tone, between right and wrong: yellow arrow and grade line
  (`THREAT_CHECK_ARROW_PARTIAL`), the partial-score sound, "~" on the solution chip, "A threat, but not
  the biggest (+1)", and a cleared window's headline reads "Every move answered, but a bigger threat
  was missed". Migration `a4c6e8f0b392` widens the CHECK on `threat_check_answers.result`.
  Measured (`scripts/threat_check/measure_rules.py`, against the rules before D-70; the table and the 6
  questions that lose a key move are in `overlay-review.md`, round 2): of 1,740 recorded questions threat
  893 to 931, unclear 141 to 132, none 706 to 677; 93 keys change (97 moves join, 90 of them captures
  the search does not force; 9 leave, 4 as smaller threats and 5 as riders under the raised tier); 121
  questions hold a smaller threat; mean key size 1.30 to 1.34; anchors with the game reply in the key 83
  to 86. Labels: first-sheet verdicts 25 to 28 of 43, named keys 5 of 7 as before, R5 keys 18 to 16 of
  24. R5.24 gains Bxh2, a capture the sheet never listed; R5.22 is real: Nxa1 takes a rook, so the
  three captures of a minor piece the owner's key held are smaller threats. The subtraction of rule 2
  alone (variant "without: capture minus what it unguards"): 19 keys, 16 moves leave (6 questions turn
  from threat to none), and R5.20 and R5.21 match the owner again (14 to 16).
  The guard of rule 3 alone (variant "without: unconfirmed capture sets no tier") changes 3 keys, the
  three questions where an unconfirmed capture had lifted the tier over a sound forced win (5 before
  the subtraction of rule 2): `seed-1109` (Bxe4 back), `seed-17` (Re6 back), `anchor-1616376-34` (Bxc2
  back). No label changes. Still open: a mate sets no tier (D-62), which fits "the biggest threat"
  badly.
  Code: `threat_material.capture_move_gain`; `threat_grader.paying_captures`, `_newly_en_prise`,
  `capture_threats`, `_tier_floor`, `GraderRules.paying_captures`,
  `.capture_minus_unguarded` and `.capture_tier_needs_search`, `GradedLine.pays` and `.smaller`,
  `ThreatVerdict.smaller`; `threat_overlay.PositionThreats`; stored lines and the wire carry `pays` and
  `smaller`. Frontend: `usePositionThreats` returns both lists, `useAnalysisBoardArrows` draws the
  smaller ones at `ANALYSIS_SMALLER_THREAT_OPACITY`; the solution copy says "is a threat, but there was
  a bigger one" for a drawn smaller threat and "taking material" for a key capture without a forced win.
  Scoring: `threat_check_grading.grade_answer(smaller_ucis=...)`, `threat_check_service._apply_answer`,
  `models.threat_check.AnswerResult.SMALLER_THREAT`; frontend `resultTone` and `outcomeHeadline` in
  `threatCheckDrill.ts`.
  Tests: the fixture's four `overlay-review-2` entries, `test_paying_capture_entry_needs_d70` (seven
  entries grade differently with the rule off) `test_capture_unguards_entry_needs_its_rule`
  (example 12) and `test_unconfirmed_capture_entry_needs_its_rule` (`seed-1109`, `seed-17`), `test_threat_check_grading.py`,
  `test_an_arrow_on_a_smaller_threat_scores_one_point_and_the_window_goes_on` (API),
  `test_phase_273_smaller_threat_migration.py`, "a smaller threat (D-70)" in `threatCheckDrill.test.ts`, the cases under "Paying captures (D-70)" in
  `test_threat_grader.py`, two overlay tests on examples 9 and 11, "(D-70)" in
  `ThreatCheckSolution.test.tsx`, `useAnalysisBoardArrows.test.ts` and `usePositionThreats.test.tsx`.
  Calibration variant "before D-70" grades the old rules. Browser check: the analysis board at plies 9,
  13 and 17 of game 3257942 draws the keys named above. Windows prepared before the change keep their
  stored keys.
- **D-71 The engine's four lines are one finished iteration, and a lost line sets no zero baseline**
  (a bug fix under D-55 step 3, 2026-12-11; overlay review 14). The analysis board drew three arrows
  (e4, Qc1, Rc1) on moves that each only dealt with the player's own threat. The rules said "unclear"
  in every fresh run. Cause: a MultiPV search stopped by its node limit prints a last block that
  mixes two iterations, with a bound line at the index it was working on. `_select_final_infos`
  picks the last exact line per index, so that index fell back one block, to another root move: one
  move came back twice, one was lost. The grader dropped the duplicate and read three lines as "few
  legal moves" (`_standout_baseline`: zero), so every line at THREAT_ES_DROP was a threat.
  1. `EnginePool.analyse_multipv_lines` (Threat Check is its only caller) returns the lines of the
     last block of full size with no bound line and one depth
     (`engine._select_complete_iteration_infos`); with no such block it falls back to the per-index
     lines. Every other engine caller keeps `_select_final_infos`.
  2. As a net in the grader: fewer distinct lines than the rank in a position with at least that
     many legal moves is measured against the last line there is. Zero stays for positions with
     fewer legal moves than the rank.
  Measured: 130 of the 1,740 recorded questions (7.5%) hold a duplicated line; with the net 14 go
  from threat to unclear and one key loses a move (threat 931 to 917, unclear 132 to 146, none 677;
  anchors with the game reply in the key 86 to 85); no label changes. Live on the review's position
  (60 replays, both searches at once): 5 of 60 drew three arrows before, none after. Windows
  prepared before the fix keep their stored keys.
  The two rule candidates of the same round are D-72.
  Code: `engine._select_complete_iteration_infos`, `_acquire_and_analyse(complete_iteration=)`;
  `threat_grader._standout_baseline`. Tests: `TestSelectCompleteIteration` in
  `test_engine_bound_lines.py` (the stream recorded from the review's position),
  `test_a_lost_line_is_measured_against_the_last_line_left` and
  `test_fewer_legal_moves_than_multipv_have_no_baseline` in `test_threat_grader.py`. Both halves of
  the fix were reverted once and their tests failed.

- **D-72 A trade in front of a capture is a delay, and a search-only win is confirmed one step
  deeper** (amends D-67 and D-55 step 2; owner, 2026-12-11: "can you enable the switches now?",
  taken without the spot-check sheets; overlay review 13 and 15).
  1. **Trade first** (`GraderRules.trade_first_delay`, review 15): a forced win that starts with a
     capture and then takes only what another win takes sooner, for no more in all, is a delay of
     that win. Not when the piece it took first guarded one of those targets: taking the defender is
     a threat of its own (the owner kept R5.11 Bxc3+, R5.14 Bxc6+ and R5.15 Nxe3 for that reason,
     which is why D-67 had left the trade clause out). Bxg1 Rxg1 dxe4 next to dxe4 is no threat.
  2. **Deeper confirmation** (`.confirm_search_wins`, review 13): a win that is in the key by the
     material search alone (no paying capture, no mate) is looked at from the end of its line, the
     defender to move. If the defender forces the material back by the same search, the win is
     none. Nxf6+ gxf6 Bb7 Rb8 Bxa6 won a pawn on the search's last ply, and Rb6 trapped the bishop
     on the next. The key is graded again after a win leaves, until every such win in it holds.
  3. **A win the engine backs is not looked at** (`.confirm_spares_engine_lines`): a win whose
     engine line costs the player THREAT_ES_DROP stays. Added when the rule was taken, because rule
     2 as first measured undid D-70's guard at `seed-1109`: the search ends Bxe4's line with a
     knight taking a pawn into a pin (f3 wins it back), while Bxe4 is the engine's first line
     (Stockfish depth 24: -3.4 against -2.6 for the next move). What rule 2 tests is the search's
     own line, and its last move can be a greedy capture nobody would play. Of the seven keys the
     candidate changed, the three where the engine backs the move stay (`seed-378` Qh6+,
     `seed-1109` Bxe4, `anchor-807474-26` Qxd1, the last two the engine's first lines).
  4. A line that cannot be replayed on the board (a win handed in from outside the search) is not
     looked at either.
  Rule 2 is a material search per win it looks at (up to about a second), so both callers on the
  event loop (`threat_overlay._grade`, `threat_search.grade_question`) run `classify_threat` in a
  thread.
  Measured against the rules before D-72 (`measure_rules.py`, 1,740 recorded questions): 19 keys
  change (19 moves leave, 2 join), one question goes from threat to none (threat 917 to 916, none
  677 to 678, unclear 146). Rule 1 alone 15 keys, rule 2 with rule 3 alone 3 keys. Labels: the named
  keys of the first sheet go from 5 to 6 of 7 (`seed-463`: Rxe7 leaves); R5 16 of 24, first-sheet
  verdicts 28 of 43 and anchors with the game reply in the key (85) as before. The analysis board:
  no arrow at review 13, dxe4 and Nxe4 at review 15, nothing at review 14 (D-71). Windows prepared
  before D-72 keep their stored keys.
  Not spot-checked by the owner: the sheets of `reports/threat-check/rule-candidates-2026-12-11.md`
  are unlabelled, and new overlay-review positions take their place.
  Code: `threat_grader._trades_first`, `_won_back`, `_refuted_wins`, `_costs_the_plain_bar`;
  `threat_material.forces_win`. Tests: the six under "Overlay review round 3 (D-72)" in
  `test_threat_grader.py`, each with its rule on and off; `test_fixture_verdict[seed-1109]` and
  `test_unconfirmed_capture_entry_needs_its_rule[seed-1109]` hold rule 3. Calibration variants
  "before D-72" and one "without" per switch.

- **D-73 A parry in any form is no threat, a trade is read off its line, and a delay of a delay is a
  delay** (widens D-65, amends D-72 rule 1 and D-67; owner, 2026-12-11: "yes, flip them on", after
  labelling every recorded key the rules change; overlay review 16 and 19 and the round 4 sheets).
  1. **A parry a move later** (`GraderRules.parry_a_move_later`, review 16): an engine line whose
     third move is a parry (D-65) in the position after its first two, with the player's capture
     still there before it, and which costs less than a parry among the engine's lines played at
     once, is a parry. Bc7 Qe8 Nc3 hit the queen first and saved the knight a move later, for 0.35 ES
     against 0.39 for Nc3 at once. Both halves are needed: the cost alone turned on engine noise
     (`seed-1281`: 0.224 against 0.228), the line alone took out a pawn that steps away with a fork
     (`anchor-114789-21`: c4 Qe4 d5, the game reply, at 0.34 where no parry costs over 0.07).
  2. **A trade is read off the search's line** (`.trade_reads_line`, review 19): D-72 rule 1 read
     what a win takes after its first capture off the delay profile, whose shortest line ends before
     the recapture when declining it loses as much (gxh5 Qxh5 Bxb2+ listed h5 alone). A first
     capture that pays nothing on its square and that the defender can legally take back reads the
     rest off the search's own line. The legal recapture is asked for because the static count
     knows no pins: it priced Qxe4+ at nothing where a pinned knight "guards" e4 (owner: keep).
  3. **A parry takes away any capture** (`.parry_any_capture`, sheet item `seed-1281`): D-65 asked
     whether the player's best capture is worth less after the move. With a knight and a bishop en
     prise, Bxb8 exf5 Bh2 saved the bishop by a trade and stood out as a threat (owner: "it's a
     trade, I don't see a material win"). Now any of the player's captures worth less makes the move
     a parry. A capture that pays on its own square keeps D-65's best-capture reading: taking a loose
     piece is the threat itself (D-70), whatever it guards on the way (Qxd3 at
     `anchor-120490-50-lead1`, owner: keep).
  4. **A delay of a delay is a delay** (`.delay_of_a_delay`, sheet item `anchor-2230789-37-lead2`):
     D-67 let a move stay when everything that made it redundant had left the key. d6+ was the check
     in front of exf5, exf5 left by rule 2, and d6+ came back (owner: drop). A move that only a
     delay makes redundant now leaves too. Wins that only make each other redundant still stay.
  Not changed, on the owner's word after the diagnosis (2026-12-11, "ok keep both as threats"):
  review 17 (Nxe4, which wins a piece because dxe4 runs into dxe5 and the pin on d7) and review 18
  (Nd6, the knight the player can take steps away and forces the e5 pawn). `parry_forced` (D-69)
  stands: a retreat that wins something new is a threat.
  Measured against the rules before D-73 (`measure_rules.py`, 1,740 recorded questions): 23
  questions change. 16 keys (17 moves leave, 1 joins), three of them from threat to none, and seven
  more questions from unclear to none (threat 916 to 913, unclear 146 to 139, none 678 to 688).
  One rule off at a time, against the registry: rule 1 one key and four questions back to unclear,
  rule 2 ten keys, rule 3 five keys and three back to unclear, rule 4 two keys. The owner labelled all 23 and two more that an
  earlier shape of rules 2 and 3 changed (25 items on
  `reports/threat-check/rule-candidates-2026-12-11-round4.md`); the registry meets every label.
  R5 16 of 24, named keys 6 of 7, first-sheet verdicts 28 of 43 and anchors with the game reply in
  the key (85) as before. The analysis board (game 3252409, in the running app): nothing at ply 18,
  Nxe4 at ply 28, Nd6 at ply 30, Bxb2+ and Qxf2 at ply 37. Windows prepared before D-73 keep their
  stored keys.
  Known and left alone: the static exchange counts a pinned defender, so a capture like Qxe4+ is no
  paying capture under D-70. There the material search has it; a capture the search does not confirm
  would be missed.
  Code: `threat_grader._is_parry` (`any_capture`), `_parry_cost`, `_parries_a_move_later`,
  `_is_trade`, `_trades_first`, `_redundant_next_to_a_win_that_stays` (`chained`). Tests in
  `test_threat_grader.py`: seven new fixture entries (`overlay-16` to `overlay-19`, three
  `round-4-sheet` questions) and `seed-1281` with its new key under `test_fixture_verdict`;
  `test_round_4_entry_needs_its_rule` (each switch off gives the old key);
  `test_a_capture_with_no_legal_recapture_is_no_trade`,
  `test_a_paying_capture_is_no_parry_by_the_wider_reading`,
  `test_a_tempo_move_that_costs_more_than_the_parry_is_no_parry`,
  `test_a_move_only_a_delay_makes_redundant_leaves_too`,
  `test_taking_away_a_lesser_capture_is_a_parry`. Each switch and the two unswitched conditions
  (legal recapture, paying capture) were turned off once in the code and their tests failed.
  Calibration variants "before D-73" and one "without" per switch.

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
  attacking a piece (threat) and a pawn attacking a pawn (no threat when it is recaptured), a discovered
  double attack prepared by a quiet move (threat, the first move is the pawn push), and since D-55: a threat
  by the engine test alone, a forced win outside the engine's lines, costly lines that do not stand out
  (unclear), owner-labelled spot-check positions, since D-62 a rider (a forced win far below the heaviest), since D-65 a parry (none) and a threat next to a capture the player keeps, and since D-67 a delay (a waiting move next to a capture), a delay that stands out and a trade before a capture (both stay), and since D-73 a parry a move later (none), a pawn trade in front of another win's capture (leaves), a delay of a delay (leaves), a capture a pinned piece cannot take back (stays) and a paying capture that guards a piece on the way (stays). The material search is tested against its recording
  in the same fixture.
- **AC-2 One source for thresholds.** The generated frontend constants equal the Python registry. Test: the
  generator's drift check in CI (same mechanism as the other `scripts/gen_*.py` outputs).
- **AC-3 Calibration, owner spot-check.** A report in `reports/threat-check/` gives the verdict shares, the
  anchor hit rate (seed estimate: about 30% of blunders confirm), the always-"No threat" Score % under D-05,
  D-06 and D-16, and a sample of about 30 positions (threats, unclear, none, some right after a capture, and
  quiet-move threats such as prepared discovered attacks, with and without an in-between move). The owner
  reads the sample and confirms or changes the thresholds, the 4-ply limit and the deeper-win rule (D-28). Manual check: owner
  sign-off recorded in `SUMMARY.md`. 2026-12-04: the owner delegated the decisions (D-30 to D-35); the
  spot-check moves into the MVP UAT, and `SUMMARY.md` records that feedback as the sign-off.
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
- **AC-15 Threat arrows (D-68).** The endpoint refuses non-beta users and bad positions and grades any
  position by the drill's rules, outside the undecided band too; the board draws the threats in red, the
  all alike, never another position's, and the switch is hidden from non-beta users. Tests:
  `tests/services/test_threat_overlay.py`, the three `position_threats` tests in
  `tests/routers/test_threat_check.py`, "threat arrows" in `useAnalysisBoardArrows.test.ts`,
  `usePositionThreats.test.tsx`, the "(D-68)" cases in `SettingsPanel.test.tsx`. Manual check: browser run
  on the dev app (screenshots `temp/threat-check-uat/d68-*.jpg`).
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
