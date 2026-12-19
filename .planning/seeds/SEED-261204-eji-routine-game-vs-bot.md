---
id: SEED-261204-eji
status: dormant
planted: 2026-12-04
planted_during: explore session on Threat Check (SEED-261204-z0n)
trigger_when: Met 2026-12-17, Threat Check is released (#557). Needs its own /explore before promotion
scope: large, needs its own /explore first. Reuses the bots, the in-browser engine and Threat Check's grader; new are a routine layer over a live bot game and live scoring.
depends_on: SEED-261204-z0n (threat grader)
---

# SEED-261204-eji: Routine game, play a bot with the full thinking routine enforced

A separate training mode where everything comes together: a real game against one of the bots,
with GM Noel Studer's thinking routine enforced on every move and scored live, "a game on top of a
real game of chess". Threat Check and Blunder Check each drill one step on replayed games; this
mode chains all steps in a game the player is actually playing, to make the routine a habit.

## Why This Matters

- Noel's coaching (https://www.youtube.com/watch?v=mYXvzukRaMY) has three steps, added one per
  game: (1) the opponent's threats, (2) your own tactical ideas, (3) is your move safe. Alessia does
  it in real games, not in replays.
- A replay drill cannot test step 3 on the player's own candidate move, only on the move from the
  game (that is Blunder Check). In a live game the candidate is the player's own, so the safety
  check is real.
- Owner (2026-12-04): loves applying what we train against our bots; a great way of hammering in a
  systematic best-practice cognitive routine.

## The Idea (owner, 2026-12-04)

Play a normal game against a bot. On every move:

1. **After the bot moves:** draw the bot's threat as an arrow, or answer "No threat" (Threat Check,
   step 1).
2. **Before playing your move:** confirm the move with a blunder check (is it safe?) and draw your
   own threat arrow, your tactical idea (steps 2 and 3).

Live scoring runs alongside the game: points for each routine step done right, so the player is
scored on the process as well as on the result.

## What Threat Check Settles For This Mode (2026-12-04, SEED-261204-z0n D2/D8/D13; Phase 273 D-03/D-14/D-24)

- **Grader:** Threat Check builds it in Python with a pure classification core, generated
  thresholds and a shared fixture. This mode ports only the core to TypeScript and runs the
  searches on the existing in-browser worker pool (no extra wasm instance), during the player's
  think time.
- **Unclear positions:** the question is asked and both answers are accepted, the same rule as in
  Threat Check. A live game cannot reject a position.
- **Division of labour:** Threat Check concentrates on ignored threats; this mode trains the habit
  at the natural rate (about 21% threats, most of them simple captures).
- **Shared UI:** the arrow-input board with "No threat", the scoring rules and the solution view
  are built in Threat Check without ties to its window or session state.

## Taken Over From Threat Check (2026-12-19, SEED-261204-z0n closed)

- **The TypeScript port of the grader core** (D13 there). Port after rule round 7, or every later rule
  change is made twice. Round 5 gave ties between equal lines a rule (G1); the port needs the same one,
  its move order differs.
- **Level 2, own ideas** (D10 there): Noel's step 2, the same test as a threat without the null move. Open:
  input and scoring for two answers per question. Step 2 of the routine needs the same answers, so it is
  settled here first; a Level 2 in the Threat Check drill can follow.
- **Threat arrows for everyone** (SEED-261208-r4k, stage 2) become possible with the same port.

## Public Teaser (2026-12-06)

A nameless "coming soon" card ("???", lock icon) is live on Train Today, under the mode cards
(`frontend/src/components/train/TrainTeaserCards.tsx`). Sly the Coyote announces it: "I can't say
what it is yet. Only that every drill so far was getting you ready for it." Not Tank, who hosts the
landing for every newcomer and would show twice (owner, 2026-12-06). It is a pure teaser, with
nothing to tap and no event. Remove the card in the phase that ships this mode, and give the reveal its name.

## Open Questions (for a dedicated /explore)

- **Engine agreement:** does the lite wasm net give the same verdicts as native Stockfish at 400k
  nodes? Re-run the 1,091 measured positions (`temp/threat-check/threat_res2.json`) through the
  wasm build in Node.
- **Phone search speed** for the grader's two searches per move (`engine-speed-probe.mjs`).

- **Step 3 semantics:** the player picks a move and then confirms "safe"? A move they believe is
  unsafe would not be played, so the check is mostly about catching the moves they did not check.
  Is a "not safe, let me reconsider" answer allowed (take the move back)? How is a blunder played
  after confirming "safe" scored?
- **Step 2 grading:** own threats in the current position use Threat Check's test (mates or wins
  >= 2 material within 4 plies). What when there is none: a "No idea" answer, as with "No threat"?
- **Clock:** the routine costs time. Untimed game, the clock paused during routine questions, or a
  routine timer like Threat Check's 10 s?
- **Grading engine:** live grading needs an answer key per position during play. The in-browser
  Stockfish already runs for the bots, but a client-side key is cheatable; fine without a
  leaderboard, needs server grading with one.
- **Scoring and result:** how routine points and the game result combine; whether there are
  leaderboards; whether it joins the Train schedule and streak.
- **Mobile load:** bot move search plus routine grading on a phone (see the iOS wasm reservation
  budget memory).
- **Library:** do routine games land in the Library as ordinary bot games? Probably yes, like other
  bot games.
- **Progression:** start with step 1 only and add steps, mirroring Noel's game 1, 2, 3?
- **Start position:** always from move 1, or also from positions of the user's own games (overlaps
  SEED-261108-n9t)?

## Related

- SEED-261204-z0n: Threat Check (steps 1 and 2 on replayed games, D11/D12 there).
- Blunder Check (SEED-261108-dk0, Phases 248-251): step 3 on replayed games.
- SEED-261108-n9t, SEED-184: practice a position against a bot.
- SEED-261114-iuv (closed): threat and chance blindness stats in the Library.
