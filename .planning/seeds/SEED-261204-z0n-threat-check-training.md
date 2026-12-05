---
id: SEED-261204-z0n
status: promoted
planted: 2026-12-04
planted_during: explore session on new training modes (no active phase; Phase 267 analysis two-column on its branch)
trigger_when: when planning the next Train feature work, or once Blunder Check has about 4 weeks of retention data (from about 2026-12-17)
scope: large, two phases like Blunder Check (MVP on a beta-only Train tab, then schedule/streak/leaderboards/launch). New pieces: a null-move threat grader (Python, with a pure core that is ported to TypeScript for SEED-261204-eji), on-demand window preparation one session ahead, arrow input on the board.
---

# SEED-261204-z0n: Threat Check, spot the opponent's threat after every move

A third Train mode. Stretches of real games are replayed, and after every opponent move the player
draws the opponent's threat as an arrow, or answers "No threat", on a short timer. It trains the
habit of asking "what does my opponent want?" before thinking about your own plans, the cause of
most allowed-loss blunders, where Blunder Check catches the symptom.

Promoted 2026-12-04 to Phase 273 (`.planning/phases/273-threat-check-mvp/`), the playable MVP. Decisions are
numbered anew there (D-01 to D-25). Phase 2 (schedule, streak, leaderboards, launch) and Level 2 stay here.

## Why This Matters

- Inspired by GM Noel Studer coaching Alessia (https://www.youtube.com/watch?v=mYXvzukRaMY). The
  video has three steps, added one per game: (1) the opponent's threats, drawn as an arrow right
  after the opponent moves, quickly, before thinking about own plans; (2) the player's own tactical
  ideas; (3) safety, is the move safe to play (that is Blunder Check).
- The Library already diagnoses the weakness: **threat blindness** (player's allowed-loss facepalm
  rate minus the opponents', SEED-261114-iuv). Nothing trains it yet. Level 2 (own ideas) is the
  other end of that axis, **chance blindness**.
- Train is the feature with daily return (SEED-184); new modes are the retention lever.
- Competitor research (2026-11-29): no app found with an unannounced, graded threat-spotting drill.

## What Was Established (2026-11-29 to 2026-12-04)

Measurement: 1,440 random positions from the benchmark DB (rated blitz/rapid, ply >= 16, 120 games
per rating band with both players in the band, 3 positions per game), Stockfish 18 at 400k nodes,
MultiPV 4 on the null-move position. 125 positions dropped as in check, 224 as outside the eval band
[0.10, 0.90], leaving 1,091. Script and raw results: `temp/threat-check/threat_rate.py`,
`temp/threat-check/threat_res2.json` (gitignored).

- **A pure expected-score threshold measures tempo, not threats.** The median position loses 0.10 ES
  by passing. At "pass loses >= 0.15", 40% of positions would be threats.
- **Concrete definition** (pass loses >= 0.15 ES AND the opponent's line mates or wins >= 2 material
  within 4 plies): **about 21-23% of positions hold a threat**, flat across rating bands (800: 21.7%,
  1200: 26.2%, 1600: 21.1%, 2000: 23.2%). "No threat" is correct about 78% of the time.
- **Depth:** threat rate by plies needed to win the material: 2 plies 18.8%, 4 plies 20.6%,
  6 plies 22.1%, 10 plies 22.3%. Four plies catches about 92% of what exists at 10.
- **About 35% of threats have 2+ acceptable moves**, so the answer key is a set.
- **Threats ignored in the real game** (the mover's reply lost >= 0.10 ES): 25% at 800, 19-21% at
  1200/1600, 10% at 2000. Most threats are noticed; the drill's value is the rest, and the gap is
  largest at low ratings.
- **Compute cost:** about 0.8 s per search (1 thread, 400k nodes, dev machine). With grey-zone
  rejects, about 15-25 s CPU per accepted window, about 2 min per 6-window session.
- **Blunder Check precedent (code, 2026-12-04):** Ready gate on the start position, then
  `LEAD_IN_PLIES = 1` (`app/services/blunder_check_rules.py`, cut from 4 after UAT), window ends at
  the first blunder, every window ends on a solution screen, serve-once, Score % board.
- **Pool precedent:** `herring_pool` is a cross-user pool filled by an operator script
  (`scripts/gen_red_herring_pool.py`). Threat Check is the first Train mode that needs new engine
  work on each user's own games (Blunder Check selects from precomputed `game_flaws`).

### Challenge round (2026-12-04, second explore session)

Re-analysis of the same 1,091 positions (`temp/threat-check/threat_res2.json`) and a prod query.

- **Blunder Check is used:** 36-49 users per week since launch (2026-11-16), 33 users on 3 or more
  days (prod `blunder_check_sessions`, owner excluded). Enough to plan a second mode before
  2026-12-17.
- **Most threats are simple captures.** By the first move of the threat: takes an undefended piece
  42% (ignored in the game 12%), takes a bigger defended piece 33% (12%), other capture 10% (52%),
  quiet move 8% (22%), mate in 1 6% (29%), check 2% (40%). Ignored threats are 3.9% of all
  positions.
- **A quarter of positions are unclear** (Claude's reading of D2's grey zone): 18% lose >= 0.15 ES
  by passing without 2 material in 4 plies (62% of those win no material at all), 7% lose >= 0.08
  with some material. Clean no-threat positions are 54%. Rejecting a window on any unclear question
  would keep 24% of 5-question windows (18% at 6).
- **36% of threats come right after an opponent capture** (28% of all positions do).
- **About 30% of game blunders had a threat already on the board** (27% at a played drop >= 0.10,
  33% at >= 0.20); the rest created the problem with the move itself. So about three anchor
  searches per accepted window.
- **Load:** about 30 s CPU per session; at Blunder Check's volume (100-150 sessions a week) about
  an hour of CPU per week.
- **Bot games run fully in the browser** (`stockfish-18-lite-single` wasm via
  `frontend/src/lib/engine/workerPool.ts`), so the live routine game (SEED-261204-eji) cannot use a
  server pool and needs the grader client-side.

## The Idea

Name: **Threat Check** (pairs with Blunder Check).

A window is a stretch of one game, seen from the side that responds (the user's side in own games).
Per question: the opponent's move plays, the timer starts, the player drags or tap-taps an opponent
piece to draw the threat arrow (the piece does not move; the arrow submits at once) or presses
"No threat". If correct, the game's own reply and the next opponent move play and the next
question comes. A wrong answer ends the window on a solution screen with the analysis tools.

Alternatives set aside:
- **"The idea behind the move" as the answer** (coach-style): no engine can grade it.
- **Single puzzle-style positions:** announces that something is there, the weakness puzzles have.
- **A step inside Blunder Check:** slows a mode that just launched; see D11.
- **All three steps in one replay drill:** see D11. The full routine moves to bot games
  (SEED-261204-eji).

## Settled Decisions (owner, 2026-12-04, unless marked)

- **D1 Threat definition:** an opponent move in the null-move position (defender passes) that costs
  the defender >= 0.15 ES AND mates or wins >= 2 material within 4 plies. Any qualifying move is
  accepted. All thresholds are named constants. Owner: unsure 4 plies is enough; it is the starting
  point, revisit in calibration (the depth table above says deeper adds 1-2 points).
- **D2 Unclear positions (revised 2026-12-04, replaces window rejection):** the grader returns
  three verdicts: threat (with the accepted moves), none, or unclear (nearly qualifies: for example
  wins 1 material, or costs >= 0.15 ES without the material win, or 0.08-0.15 ES with some
  material). On an unclear position the question is still asked and both answers are accepted:
  "No threat", or an arrow matching one of the near-threat moves; any other arrow is wrong. Same
  rule in the live routine game. Reasons: window rejection would discard about three of four
  computed windows, cannot exist in a live game, and removes the tactically messy stretches. Cost:
  about a quarter of questions cannot be failed with "No threat". Default (Claude, overridable):
  an accepted answer on an unclear position scores 1 point.
- **D3 Pre-existing threats count** (a piece still hanging from earlier). A real game does not care
  when the threat started.
- **D4 Flow:**
  - **D4a** No multi-ply lead-in. The Ready gate shows the position before the opponent's move,
    untimed, so the player can study it. After Ready the opponent's move animates and the clock
    starts.
  - **D4b** Any wrong answer ends the window: missed threat, wrong arrow, false alarm, timeout. The
    solution screen reuses Blunder Check's (line chips, Best/Game cards, Analyze):
    - missed threat: the board with the opponent to move again ("if you pass"), the threat arrow and
      its line; for own games, what the player played in the game and what it cost;
    - false alarm: the player's arrow and the engine line showing it wins nothing.
  - **D4c** Unreached questions count as possible points in Score %, as in Blunder Check.
  - Default (Claude, overridable): a window without mistakes also ends on the solution screen, so the
    caught threats can be reviewed.
- **D5 Timer and input:** 10 s per question (named constant), timeout counts as wrong. Drag or
  tap-tap an opponent piece draws the arrow and submits; a large "No threat" button.
- **D6 Scoring:** 1 point for a correct "No threat", 3 for a correct threat arrow, 0 otherwise; no
  explicit forfeits. Score % = points / possible points. A perfect player scores 100%. The earlier
  estimate that always answering "No threat" scores about 35% was for random windows; with anchored
  windows (D7, D14) and unclear positions (D2) it has to be recomputed in calibration.
- **D7 Sources (revised 2026-12-04):** every window is built around an anchor, a threat the
  responding player ignored in the game (trivial ones included: a missed hanging piece is a real
  miss), with some threat-free windows mixed in so a threat is not guaranteed. Origin (revised again
  2026-12-04, after promotion; Phase 273 D-07): each window is drawn from the user's own games or from
  rating-matched games of other users at 0.5 each, as in Blunder Check, threat-free windows included.
  Reasons: an own game can be remembered, own anchors are finite and served once, and foreign windows
  are reusable across users (half the preparation per trainer). Guests, first sessions and own slots
  without supply get foreign windows. This replaces "own games first".
  The natural base rate is left to the live routine game (SEED-261204-eji).
  Serve once, no spaced repetition (Blunder Check precedent). Copy must not say "your game" for a
  stranger's game.
- **D8 Compute (revised 2026-12-04; owner: compute as little unused work as possible):** a
  background task on prod prepares windows on demand, one session ahead per active trainer,
  triggered when a session is finished. Waste is at most one session per lapsed user. A shared pool
  of foreign windows by rating band covers first sessions and guests; those are reusable across
  users. Pre-filter candidates from stored data (eval band from stored evals; ignored-threat
  anchors from `game_flaws.allowed_pv_lines`), then grade the anchor first and drop the candidate
  after that one search if it is not a real ignored threat. No window is discarded for an unclear
  question (D2). No worker-fleet job type; revisit only if prod CPU becomes a problem. Rejected: in
  the browser (client-side answer key is cheatable for leaderboards; about 30 s+ per window on a
  phone); precomputing every opponent ply of every game (roughly doubles analysis cost); an
  operator script filling a pool in Node (cannot compute on demand, new server-side tooling).
- **D13 Grader architecture (2026-12-04):** the grader is Python, split into the engine searches and
  a pure classification core (engine lines in, verdict out: ES conversion, material after 4 plies,
  thresholds). Thresholds come from one Python registry and are generated into
  `frontend/src/generated/` by a `scripts/gen_*.py` script. A committed fixture of recorded engine
  lines with expected verdicts is tested from pytest now and from vitest when the core is ported to
  TypeScript for the routine game. The own-ideas test (D10) is the same core without the null move.
  Default (Claude, overridable): the arrow-input board with the "No threat" button, the scoring
  rules and the solution view are built without ties to window or session state, so the routine
  game can reuse them.
- **D9 Rollout:** phase 1 = playable MVP on a beta-only Train tab; phase 2 = shared Train schedule,
  per-mode session size (0 allowed), streak, Points and Score % leaderboards, launch. Same split as
  Blunder Check (Phases 249-251).
- **D10 Level 2, own ideas:** Level 1 (opponent threats) ships first. "Level 2: your ideas too"
  (Noel's step 2) comes later as a toggle or an unlock after N sessions. Own threats use the same
  test in the actual position. Input and scoring for two answers per question are open (auto-submit
  breaks; probably draw 0-2 arrows then Done, with partial credit).
- **D11 No merge with Blunder Check:** Threat Check covers steps 1 and 2; step 3 stays Blunder
  Check's. Reasons: Noel adds one step per game, a replay drill can only test step 3 on the game's
  move (which is Blunder Check), the two ask different questions (what is on the board vs. is this
  move safe), and a merged mode would take about 30 s per move and pull in Blunder Check's
  selection and leaderboards.
- **D12 Full routine:** chaining all three steps belongs in a game against a bot, captured as
  SEED-261204-eji.
- **D14 Window end (2026-12-04):** a window ends at its anchor, the threat the player ignored in the
  game, as Blunder Check ends at the first blunder. After the anchor the game's own reply is the
  blunder, so the replay would continue from a lost position. The anchor is always the last
  question; variable window length and the threat-free windows (D7) keep it from being countable.
- **D15 Overlap with Blunder Check (2026-12-04, revised the same day):** no exclusion in either
  direction. Both modes draw from the same blunders in the user's games, but the overlap is too
  small to matter: the median Blunder Check user has been served 5 own-game blunders (heaviest 81)
  against roughly 440 own blunders with a tagged allowed tactic (prod, 65 users; 886 for both
  players, halved, a rough proxy for anchor supply). About 1 window in 100 would repeat a stretch,
  and a repeat is a weak spoiler. Revisit only if both modes turn out to concentrate on the same
  blunders (for example the most recent or the most embarrassing).
- **D16 First session (2026-12-04):** a trainer's first session comes from the shared pool of other
  users' games while their own windows are prepared in the background. The shared pool keeps a
  small minimum stock per rating band (named constant), the only work computed ahead of demand.
- **Name (2026-12-04):** Threat Check stays. It pairs with Blunder Check, matches the Library's
  threat-blindness stat and still fits Level 2. Set aside: Threat Scan (runner-up, breaks the
  pairing), Threat Radar, Danger Check, Spot the Threat.
- **D17 Reuse of the facepalm material analysis (2026-12-04, after promotion; Phase 273 D-26 to D-29):**
  - The material half of the threat test is the facepalm quiet walk (`quiet_best_line_facts` in
    `app/services/line_material.py`) on the null-move board, with the opponent as mover: "wins >= 2 within
    4 plies" is `material_at(3) >= 2` at the first quiet point, "mates" is `opponent_mate_ply`. It already
    handles pending recaptures, desperados, promotions and short lines, and the routine game
    (SEED-261204-eji) ports one material rule to TypeScript.
  - The decaying mean is not the threshold: it measures how visible a loss is (a knight won at depth 3
    averages to about 1.45).
  - The full facepalm score does not grade questions: it needs a played move, and a question has only a
    hypothetical pass. Stored inputs serve anchor selection: type "allowed loss" with `material_loss >= 2`
    as a filter. Never rank anchors by the score (Blunder Check's main arm selects at >= 0.70; see D15).
  - Default (Claude, overridable): a win of >= 2 that first shows at depth 5 to 9 is unclear, for example
    a discovered double attack delayed by one in-between move.
  - Default (Claude, overridable): only the first move of the threat line is an accepted arrow. A pawn
    attacking a piece is a threat (pawn takes); a pawn attacking a pawn is not. A bishop stepping behind
    its own pawn is a threat at once only when the pawn push wins >= 2 by a double attack on two pieces,
    and then the arrow is the pawn push.

Defaults (Claude, overridable):
- No question when the defender is in check (null move illegal); the position plays through.
- Same eval band as Blunder Check: skip questions where the defender's ES is outside [0.10, 0.90].
- No exclusion after captures; the material test handles pending recaptures.
- Window length 4-6 questions (named constant), tuned in calibration.

## Open Questions

- **Calibration:** owner spot-check of about 30 positions for the D1/D2 thresholds and the 4-ply
  limit, including unclear positions and threats right after an opponent capture ("recapture or
  lose more").
- **Anchor hit rate:** whether a filter on stored flaw data lifts the 30% of blunders that confirm
  as an ignored threat. Measured when the selection is built. One candidate needs no engine: replay
  the stored refutation line from the position before the blunder with the player passing; if its
  first move is legal there and the quiet walk still wins >= 2, the threat probably predated the
  blunder.
- **Difficulty order:** `game_flaws.maia_best_reply_prob` is a stored proxy for how visible a threat
  is and could order windows from easy to hard. Not in the MVP.
- **Transfer:** the drill asks the question for the player; whether that builds the unprompted
  habit can only be read from trainers' threat-blindness stat over time.
- **Phone arrow input:** only a device UAT will tell whether drag or tap-tap is fast enough under
  10 s.
- **Level 2 input and scoring** (D10).
- **Pointing users here:** a "Train this" link from the Library threat-blindness stat is a natural
  entry, not designed yet.

## Related

- SEED-261204-eji: the full routine in bot games (where everything comes together).
- SEED-261114-iuv (closed): threat and chance blindness in the Library.
- SEED-261108-dk0 (closed) and Phases 248-251: Blunder Check, the precedent for flow, scoring,
  serve-once and rollout.
- SEED-184, SEED-261108-n9t: positions played out against bots.
- `app/services/blunder_check_rules.py`, `frontend/src/lib/blunderCheckDrill.ts`,
  `scripts/gen_red_herring_pool.py`, `app/services/engine.py`, `app/services/line_material.py`,
  `app/services/facepalm_score.py`.
