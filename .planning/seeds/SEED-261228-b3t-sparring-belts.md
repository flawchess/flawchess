---
id: SEED-261228-b3t
status: promoted
planted: 2026-12-28
planted_during: the owner's question about gamification for Sparring, during the UAT of Phase 288
trigger_when: ready, on the owner's word. It does not wait for the release of Sparring (owner, 2026-12-28; the first version of this seed did)
scope: one small phase. The rule on the server, a small table for earned belts, the belt on the setup screen, a moment when one is earned. To size it properly - whether the belt also goes on the leaderboards
depends_on: Phase 288
---

# SEED-261228-b3t: Belts for Sparring, a ladder of its own on each row of bots

Promoted: 2026-12-28 to Phase 291 (`phases/291-sparring-belts/`, branch `phase/291-sparring-belts`, stacked on Phase 288).

A long-term goal for Sparring: on each of the nine rows of bots a player works up from the white to the black belt. The
colour says how well they think, the row how strong the opponent is. The owner likes the idea (2026-12-28) and has set
the points under "Decided by the owner"; the other details are Claude's proposals.

## Decided by the owner (2026-12-28)

- **A belt per row, all colours on every row.** A player can hold a different belt on each row. "A weak player could achieve
  a black belt against weak bots."
- **The colours get harder by Score %**, from 50 for white to 90 for black, in steps of 5: nine colours.
- **Only a win earns a belt.** A draw is not enough.
- **No colour can be skipped**, even with a high score: one game raises the belt of its row by at most one colour.
- **A celebration modal for each new belt**, like the one for medals. It always shows the next belt to aim for and the
  Score % it needs.
- **The belt itself shows the bot strength** (its row).
- **Dan belts above black can follow later**, with higher requirements. Not part of the first version.

**Changed by the owner while building (Phase 291 D-12):** everyone starts with white; yellow takes 60, black 95. The table below is the first version.

The names and their order are Claude's proposal (common in karate):

| Belt | white | yellow | orange | green | blue | purple | red | brown | black |
|---|---|---|---|---|---|---|---|---|---|
| Score % needed | 50 | 55 | 60 | 65 | 70 | 75 | 80 | 85 | 90 |

How the belt shows its row (Claude's proposal): the row's rating as a number on the belt, for example a green belt with
"1600". It is the average of the row's four labels, rounded to 200:

| Row | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|
| Labels on 2026-12-28 | 750-800 | 1000-1100 | 1200-1250 | 1350-1500 | 1500-1700 | 1800-1850 | 1900-2050 | 2150-2300 | 2400+ |
| On the belt | 800 | 1000 | 1200 | 1400 | 1600 | 1800 | 2000 | 2200 | 2400+ |

No stripes for the strength: on real belts they stand for grades, and the dan belts will need them.

## Why This Matters

- Points, Score %, medals, streak and freezes all work by the day or the week. Nothing in Sparring grows over months.
- It gives a reason to pick a stronger bot. Owner, 2026-12-28: "It feels quite easy to score high" (D-90 of Phase 288).
- The win stars on the bot cards reward the result only. A belt rewards the thinking routine as well.

## What Was Established (2026-12-28)

The owner's 12 finished dev games, points worked out anew by the rules of D-90 (the stored points are older):

| Game | Bot (label) | Row | Result | Score % | Blunders |
|---|---|---|---|---|---|
| 32 | attacker-1400 (1600) | 5 | loss | 8/8, 100 | 0 |
| 38 | attacker-1400 (1600) | 5 | loss | 18/27, 66 | 2 |
| 42 | trickster-1500 (1800) | 6 | draw | 26/31, 83 | 1 |
| 66 | wall-1500 (1850) | 6 | loss | 33/51, 64 | 1 |
| 71 | attacker-1400 (1600) | 5 | loss | 32/52, 61 | 1 |
| 98 | grinder-1400 (1700) | 5 | draw | 106/125, 84 | 2 |
| 99 | grinder-1400 (1700) | 5 | loss | 45/45, 100 | 0 |
| 110 | grinder-1400 (1700) | 5 | loss | 7/16, 43 | 1 |
| 111 | trickster-1400 (1550) | 5 | win | 72/110, 65 | 3 |
| 117 | wall-1400 (1500) | 5 | loss | 90/113, 79 | 1 |
| 118 | attacker-1400 (1600) | 5 | draw | 55/66, 83 | 2 |
| 119 | grinder-1200 (1450) | 4 | win | 16/18, 88 | 0 |

- By the rule below one of the 12 games counts: 111, white on row 5. Game 119, the other win, fails because its threat check
  was off. The draws 42, 98 and 118 do not count. The owner always played near their own level; on a row or two below, wins
  should come more often.
- Neither half of the rule is enough alone: game 99 is a perfect score in a lost game, game 111 a win with 65%.
- One player and one rating (1778), so this shows that the rule is reachable, not that the steps are the right numbers.
- The labels inside a row differ by up to 200 (row 5: 1500 to 1700), and rows overlap in part.

## The Idea

- **Rule:** a win with at least the Score % of the row's next colour (floored, as everywhere) in one full
  game, that is at least `SCORE_FULL_GAME_POINTS` possible points (11 since D-92 of Phase 288, was 14), with all three checks on.
- **Rows:** the nine rungs of `personaRegistry.ts`, about 800 to 2400+. Any of the four bots of a row will do, and every row is
  open from the start.
- **Where:** the current belt beside each row on the setup screen, and the celebration modal after the game. With black
  earned the modal has no next colour on this row until dan belts exist; it can point to the next row instead (row 9 has none).

Set aside:
- **A draw as enough:** the first proposal, because the owner won only 2 of 12 games against bots near their level. No longer
  needed, since every row is open and a weaker one can be picked.
- **Score % alone.** It would reward a well-commented loss (games 32 and 99).
- **One belt per bot.** 36 ladders would be a collection to work through.
- **One colour per row** (white for the weakest bots, black for the strongest): Claude's first reading. Weak players would
  never get far, strong ones would start with games far below their level.

## Constraints

- **An earned belt has to be stored.** Working it out from the turns each time needs no table, but the review and the summary
  use the rules of the day: every change of the scoring could take a belt away.
- The rungs are ids that stay while the labels move, so a belt belongs to a rung, never to a label. One row per earned
  colour (player, rung, colour, the game, when, and whether its modal was shown), not only the current colour: it keeps the history.
- Award only when no grade is pending any more: the last ones can arrive after the game is stored.
- The number on the belt is display only and follows the labels when the bots are measured again. The stored belt keeps its rung.
- A belt gives no points. Points and Score % stay as they are.

## Settled (2026-12-28)

Claude's recommendations, agreed by the owner:

1. **One game is enough.** Two different bots of the row would be the stricter version, if belts come too easily.
2. **A modal for every colour**, looked at again in the UAT (nine rows with nine colours are 81 belts).
3. **A belt cannot be lost.**
4. **Players without a rating and guests earn belts too.** The 200-point rule is about the boards.
5. **Not on the leaderboards yet**, later, once enough players have one.
6. **The name of the colour always stands next to the belt.** Nine colours have to be told apart in all seven themes, next to the
   gold of the medals and the win stars; the close pairs are yellow and orange, orange and red, red and brown.
7. **The minimum of 14 possible points stays** (11 since 2026-12-29, for the same number of turns: D-92 of Phase 288), and the player is told when a game was too short. It takes about 6 to 7 scored
   turns. Won bot games on prod with fewer than 6 / fewer than 7 undecided turns from move 6 on (about 970 wins, an estimate from
   the stored evals): row 1 47% / 53% (15 wins only), row 2 27% / 35%, row 3 11% / 15%, rows 4, 5 and 7 6 to 8% / 7 to 12%; too few wins on
   rows 6, 8 and 9.
8. **A win without a belt says why**, in one line of the result dialog: "Green needs 65%, you had 61%", too short, or a check was
   off. The bot's setup dialog shows the row's next colour and its Score %.
9. **Bots that are too weak for the leaderboards stay faded**, but the belt of their row is shown at full strength, and the
   warning in their dialog adds that the game still counts for belts.
10. **The decoys of the critical question stay at 25%** (reversed on 2026-12-29, 15%: D-92 of Phase 288; owner, 2026-12-28, D-90 of Phase 288): with fewer, being asked would give the
    answer away.

**When the belt modal opens.** The owner doubts a modal on top of the result dialog. Claude's proposal instead, one after the other:
- After a win the result dialog is already held back while the confetti falls. The score is fetched in that time. With a new belt the
  belt modal comes first, and closing it opens the result dialog.
- If the last grades are not there after a short wait, the result dialog opens as usual, and the belt modal waits for the next time the Train
  page is shown, as for medals. The same way covers a player who left early or was offline. Guests get it too (the medal host leaves them out).

## Still Open

- **Are the steps right?** Read the Score % and the share of wins of real players per row, a few weeks after the release.

## Related

- `.planning/phases/288-sparring/CONTEXT.md`: D-47 and D-90 (full game), D-53 and D-54 (which bots count), D-90 (scoring).
- `app/services/sparring_scoring.py`, `app/services/sparring_live.py` (`score_of`), `frontend/src/lib/personas/personaRegistry.ts`.
- `frontend/src/components/train/medals/MedalClaimDialog.tsx` and `TrainMedalDialogHost.tsx`: the medal modal to follow.
- SEED-261224-n4r: the bot rows of Phase 289.
