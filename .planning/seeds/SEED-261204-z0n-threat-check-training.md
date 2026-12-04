---
id: SEED-261204-z0n
status: dormant
planted: 2026-12-04
planted_during: explore session on new training modes (no active phase; Phase 267 analysis two-column on its branch)
trigger_when: when planning the next Train feature work, or once Blunder Check has about 4 weeks of retention data (from about 2026-12-17)
scope: large, two phases like Blunder Check (MVP on a beta-only Train tab, then schedule/streak/leaderboards/launch). New pieces: a null-move threat grader, a window pool with a background fill job, arrow input on the board.
---

# SEED-261204-z0n: Threat Check, spot the opponent's threat after every move

A third Train mode. Stretches of real games are replayed, and after every opponent move the player
draws the opponent's threat as an arrow, or answers "No threat", on a short timer. It trains the
habit of asking "what does my opponent want?" before thinking about your own plans, the cause of
most allowed-loss blunders, where Blunder Check catches the symptom.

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
- **D2 Grey zone:** a window is not used if any question position nearly qualifies (for example wins
  1 material, or costs 0.08-0.15 ES), so "No threat" is never arguably wrong. The supply cost is
  measured in calibration.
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
  explicit forfeits. Score % = points / possible points. With D4b/D4c, always answering "No threat"
  scores about 35% (5 questions, 22% threat rate); a perfect player 100%.
- **D7 Sources:** the user's own games (user responding), favouring windows with a threat the user
  ignored in the game; rating-matched windows from other users' games for guests and thin supply.
  Serve once, no spaced repetition (Blunder Check precedent). Copy must not say "your game" for a
  stranger's game.
- **D8 Compute:** a background job on prod tops up a per-trainer window pool when it runs low, plus
  a shared pool of foreign windows by rating band. Pre-filter candidates from stored data (eval band
  from stored evals; ignored-threat windows from `game_flaws.allowed_pv_lines`), then Stockfish only
  confirms and grades. Move to a worker-fleet job type if prod CPU becomes a problem. Rejected: in
  the browser (client-side answer key is cheatable for leaderboards; about 30 s+ per window on a
  phone); precomputing every opponent ply of every game (roughly doubles analysis cost).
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

Defaults (Claude, overridable):
- No question when the defender is in check (null move illegal); the position plays through.
- Same eval band as Blunder Check: skip questions where the defender's ES is outside [0.10, 0.90].
- No exclusion after captures; the material test handles pending recaptures.
- Window length 4-6 questions (named constant), tuned in calibration.

## Open Questions

- **Calibration:** owner spot-check of about 30 positions for the D1/D2 thresholds and the 4-ply
  limit, plus the grey-zone reject rate (supply).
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
  `scripts/gen_red_herring_pool.py`, `app/services/engine.py`.
