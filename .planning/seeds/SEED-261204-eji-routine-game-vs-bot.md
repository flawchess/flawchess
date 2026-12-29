---
id: SEED-261204-eji
status: promoted
planted: 2026-12-04
planted_during: explore session on Threat Check (SEED-261204-z0n)
trigger_when: SEED-261224-b7s (bot strength from human games) is done. Explored and settled 2026-12-24, ready for promotion after that
scope: large, probably two phases like the other Train modes (playable game first; schedule, streak, leaderboards and launch second). New are the routine layer over a live bot game, server-side live grading with its own tables, and the critical-move check on a live position
depends_on: SEED-261224-b7s (bot strength, for the leaderboard rule D8)
---

# SEED-261204-eji: Sparring, a scored thinking routine on top of a real game against a bot

Promoted: 2026-12-24 to Phase 288 (`phases/288-sparring/`, branch `phase/288-sparring`), as one phase with
schedule, streak and leaderboards (owner). The resignation switch below shipped on `main` before it
(`e2b6734bc`).

A Train mode where everything comes together: a normal game against one of the bots, with GM Noel
Studer's thinking routine asked and scored on the way, "a game on top of a real game of chess".
Threat Check, Blunder Check and Personalized Puzzles each drill one step on other positions; Sparring
chains them in a game the player is actually playing, to make the routine a habit.

## Why This Matters

- Noel's coaching (https://www.youtube.com/watch?v=mYXvzukRaMY) has three steps, added one per
  game: (1) the opponent's threats, (2) your own tactical ideas, (3) is your move safe. Alessia does
  it in real games, not in replays.
- A replay drill cannot test step 3 on the player's own candidate move, only on the move from the
  game (that is Blunder Check). In a live game the candidate is the player's own.
- Owner (2026-12-04): loves applying what we train against our bots; a great way of hammering in a
  systematic best-practice cognitive routine.

## What Was Established (2026-12-24)

Prod, owner's games excluded unless noted.

- **Volume is small:** 365 bot games by 58 players in 28 days; 39 players finished a Threat Check
  session in the same time. About 8 bot games at once at the peak of the last 60 days (rough: assumes
  12 s per ply).
- **Length:** the median bot game has 19 user moves after ply 16. Only 9 of them are inside Threat
  Check's eval band (-2 to +4.5), and 30% of games have fewer than 5 there (1,438 games, 90 days).
- **Answer time:** a Threat Check answer takes about 4 to 7 s (medians by verdict and result), so
  asking every move costs roughly 2 minutes a game.
- **Grading cost:** one position takes 0.4 to 1.7 s on the dev box (`threat_overlay.py`), plus one
  more search in about one position in ten. Not measured on prod.
- **Priority exists in part:** `interactive_search` goes ahead of queued background searches
  (`_WorkerSlots` in `app/services/engine.py`), but never interrupts a running one.
- **Critical positions:** 13% of 1,090 undecided positions have one critical move (best move at least
  0.10 expected score ahead of the second, `SHARP_GAP_ES`), flat across ratings. Without captures
  right after a capture: 8%. So about two per game. (Stockfish MultiPV 2 at 400k nodes on the
  positions of `temp/threat-check/threat_res2.json`.)
- **Dragging:** in 915 won bot games the player made a median of 3 moves past +8, 11 at the 90th
  percentile, 39 at most. Every named bot can resign from move 20 (`botDrawGate.ts`), but the
  Grinders almost never do, on purpose (2 of 203 won games, against 564 of 704 for the other named
  bots), and custom bots never do (0 of 17). Only 84 of 1,893 games (4%) have more than 40 user moves between -8 and +8.
- **Threat arrows on the analysis board are admin-only** (Phase 282 D-50), so without D9 a player
  would never see the threat they missed.

## The Idea

The player picks a bot, a colour, a time control and the active checks (Threat Check, Puzzles, Blunder
Check; all on by default). On a move:

1. **The bot moves.** The player draws its threat as an arrow, or answers "No threat".
2. **On some moves:** "One critical move or several?"
3. **The player makes a move.** It shows as a preview; the player confirms it or takes it back.

Points badges and coin sounds run during the game. After it, the result dialog shows the chess result
and the Sparring score side by side, and the analysis board does the review.

Set aside:
- **A TypeScript port of the grader** (the plan until 2026-12-24): the server has the exact grader and
  Maia, its key cannot be cheated, and the phone is already busy with the bot's search. Fallback if
  server grading turns out too slow (owner). Threat arrows for everyone (SEED-261208-r4k, stage 2)
  would still need the port.
- **An own-ideas arrow** (Level 2 of Threat Check): the player's move is the answer.
- **Asking "is it safe?"** about the player's own move: always a yes. The confirmation replaces it.
- **Splitting the leaderboards** by live feedback or time control: too few players.
- **A separate review screen:** the analysis board is enough (owner).

## Settled Decisions (owner, 2026-12-24)

- **D1 Name: Sparring.**
- **D2 Grading on the server, and the player never waits for it.** Live games get reserved engine
  capacity and must work well with several games at once. Grading starts when the bot has chosen its
  move, before the move is shown. When the player answers first, the game clock pauses until the
  grade is there; after 3 s the question stays unscored and the game goes on. An unreachable server
  never blocks the game.
- **D3 Threat question on every move after the opening**, also outside the drill's eval band; not
  when the player is in check. Reasons: otherwise many games have too few questions, and silence
  would give away the eval. The questions end when the game is decided (D10).
- **D4 "One critical move or several?" in selected positions, as a trial.** Asked at critical
  positions and at quite a few decoys, since the question is a strong giveaway (owner). The answer is
  revealed only after the move is played. Points as in Personalized Puzzles (1 for the guess, 2 / 1 /
  0 for the move). Built so that it can be removed again.
- **D5 Move confirmation.** Preview, then confirm or take back; taking back before the confirmation is
  free. A safe move scores 1, a blunder 0. With live feedback on, the move after a wrong threat answer
  does not score (neither points nor possible points), because the feedback was a hint. **Reversed on
  2026-12-26 (D-76 of Phase 288):** it scores.
- **D6 Time and time controls.** No drill timers: the game clock runs during the questions, and the
  player budgets it as in a real game. 10+0 and slower, no blitz.
- **D7 Daily goal:** a slider from 0 to 3 games, default 1, which is also the most games a day. It can
  be raised during the day: after one game at 1, a player can set 3 and play two more. Reaching the
  goal completes the day for the streak, like any other mode. A game resigned before move 10 uses up
  a slot and does not count towards the goal.
- **D8 Leaderboards:** weekly Points and Score %, as for the other modes. Any bot can be played, but a
  game counts only when the bot's rating is at most 200 below the player's. Bot strength is
  re-evaluated first (SEED-261224-b7s). Players without imported games are left out, since their
  strength is unknown. Score % counts only games with all three checks on.
- **D9 Review on the analysis board,** with the threats drawn for Sparring games, for every player.
- **D10 No points from dragging out a decided game.** Owner's concern: dragging out completely won
  games is a way to game the Points board.
  - Once the eval is past 8 for either side on two player moves in a row, the points are banked: no
    more questions and no more points, and the coach says so. It does not reopen. The game itself goes
    on, since converting is good practice.
  - At most 40 scored moves per game, against shuffling at +5. Repeated positions never score. Owner:
    40 may be too few, start with it. A named constant, to revisit with real games.
- **Live feedback** is a switch, on by default. On: right or wrong after each threat answer, without
  showing the missed threat, so the player can look again. Off: points, coins and verdicts wait until
  the end of the game.
- **The game result** is shown but gives no points.

Defaults (Claude, overridable):
- D4: every critical position is asked, except a capture right after a capture (since 2026-12-29 only a recapture on the same square), and each other
  position with a 25% chance. That is about 2 critical and 4 decoys a game, so "critical" is right
  about one time in three.
- D2: the capacity is one or two reserved workers of the six, plus the existing front-of-queue rule for
  the rest. Eight games at once need about one worker on average. Grading of the player's move runs
  during the bot's think time.
- D3: keys the drill would not ask (engine-only, or under 15% in Maia) count as unclear: both answers
  are accepted for 1 point. Threat points as in the drill (3 / 1).
- D5: "blunder" is the project's blunder threshold on expected score.
- D7: a day that is complete stays complete when the slider is raised later.
- D8: the player's rating must come from any time control with an anchor. Classical bot games have no
  rating of their own today (0 of 306 have an anchor), so a per-bucket lookup would exclude them all.
- D9: draws the stored answer keys on the moves of the game. No new searches, no arrows in variations.
- Sparring games land in the Library as ordinary bot games.

## Bot Resignation Switch (owner, 2026-12-24)

A switch in the bot dialog, on by default, for regular bot games as well as Sparring: on, the bot may
resign a lost game; off, the player always gets to finish it. It does not replace D10, which covers
games where the switch is off, the Grinders, and games in which the player is the one who is lost.

Suggestions (Claude):
- "On" keeps today's behaviour per style, so the Grinders still play to mate. Custom bots never resign
  today; they would get the normal threshold (0.12, as the Attackers), and the switch goes on the custom
  setup screen too. Their moves are graded already, so this needs no extra engine work.
- Ship it on its own before Sparring: a small change that is useful for regular bot games and does not
  depend on this seed.

## Open Questions

- **Latency on prod:** time from the bot's move to the grade, alone and with several games at once,
  while the eval drain is running. Measure before building the UI; it decides the reserved capacity
  and whether the port is needed.
- **The critical question (D4):** does it stay? Read after a few weeks: accuracy on critical positions
  against decoys, and the owner's own impression.

## Public Teaser (2026-12-06)

A nameless "coming soon" card ("???", lock icon) is live on Train Today, under the mode cards
(`frontend/src/components/train/TrainTeaserCards.tsx`), announced by Sly the Coyote. Remove it in the
phase that ships this mode, and give the reveal its name.

## Related

- SEED-261224-b7s: bot strength from games against humans (first).
- SEED-261204-z0n (closed): Threat Check. Its grader: `threat_grader.py`, `threat_search.py`,
  `threat_overlay.py`.
- SEED-261208-r4k: threat arrows for everyone. The TypeScript port is no longer part of this seed.
- SEED-261108-n9t, SEED-184: practice a position against a bot. Sparring starts from move 1.
