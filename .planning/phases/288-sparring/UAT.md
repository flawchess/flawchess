# Phase 288 UAT: what the owner has to check

Built autonomously on 2026-12-24, closed on 2026-12-29. The open boxes do not block the merge. Decisions taken
for you are among D-11 to D-98 in `CONTEXT.md`, evidence per criterion is in `SUMMARY.md`. Every one of them can
still change.

## U-1 Play it (desktop, dev)

Train, Sparring card, Turn on, Start.

- [ ] One whole game with everything on, against a bot around your level.
- [ ] **Is a question at every move too much?** That is the one thing no test answers. Compare a game with feedback off,
      or with the critical question off.
- [ ] Do the questions come at the right moments: from move 6 (your feedback, D-56), none once the game is decided?
- [ ] Is "Look again" without naming the threat right (D-28), or should it show the arrow?
- [ ] Is it right that the bot says it has a well-hidden threat (D-63; since D-66 only where players of your level hardly ever see it) and the move
      after that still scores?
- [x] Moving counts as "No threat" (D-82): you did catch yourself moving without looking, so it is taken back (D-87, 2026-12-28).
- [ ] After "Correct, no threat." your move is played at once (D-89). Does the game flow better, and do you still check the move yourself? Any slips of the mouse?
      Owner, 2026-12-28, on D-87 to D-89 together: "much better". Still open: slips of the mouse, over a few more games.
- [ ] A blunder takes back what its turn earned, and a safe move earns nothing (D-90). Is the Score % now where it should be? If still too easy: stronger bots.
- [ ] The questions stop from 5 on (D-88, was 8), but not before 15 scored turns (D-99). Too early, too late?
- [ ] Does the confirmation help or annoy ("Is Nf3 safe?", Take back / Play it)?
- [ ] Is a bot at your level the right opponent? They play stronger than their labels (U-4).

## U-2 Judgement: threats and critical questions

- [ ] "Review game" after a game (D-70 to D-75): do the chips lead you to the turns worth looking at, is the text in the strip clear
      ("Guessed several +0"), and is a chip on every scored turn too much?
- [ ] After a game press "Review game" and step through your turns: is every red arrow a threat you would
      want to have seen? The rules are Threat Check's (version 6), with a lighter search (D-24, D-25).
- [ ] "How many good moves?" is asked at every critical position and at some others as decoys, fewer since 2026-12-29, where the move no longer scores (D-92), and never where the second move is an inaccuracy (D-97). Too often, too rarely? Is "several" still an easy point?
- [ ] Is a mate threat worth the same 3 points as a hanging pawn?

## U-2b The amount on the Train cards (D-96)

- [ ] Minus and plus on all four cards instead of the slider: easy to hit on your phone, and is "Info" / "Level & info" clear?
- [ ] The Sparring card's belt has 20px more room below it, so that its tails do not cover the plus button. Still good?

## U-3 Copy

- [ ] The bot's lines during the game (your feedback, D-57), Onyx's in the setup, the five rules pages (`/train/rules/sparring`), the card's pitch and "Why and how it works".

## U-4 Bot labels (decided and done 2026-12-24)

Relabelled and merged into this branch: 1000 to 2050 and "2400+" instead of 750 to 1800, on the Lichess scale. How the bots
play is unchanged. `reports/bots/bot-strength-2026-12-24.md`, "New labels". New bots for the gaps: SEED-261224-n4r.


## U-4b Three rules, decided by the owner on 2026-12-24

- [x] Midnight (B12): the rule of the other modes stays (D-49).
- [x] Goal raised after an early resignation (B8): the slot comes back (D-51).
- [x] A hidden tab stops the clock (F16), as in regular bot games (D-52).

## U-4c The setup (your feedback of 2026-12-24)

- [ ] Onyx names your estimated rating, the bots that do not count for the leaderboards are faded and can still be played (D-53);
      the top row counts for everyone (D-54). Their dialog shows a warning (D-59), and Onyx stays on top while you scroll (D-60).

## U-5 On a real phone

- [ ] Drawing the bot's threat by drag and by two taps; the previewed move by drag and by two taps.
- [ ] The coach's panel: is the text readable next to the board, are the buttons easy to hit?
- [ ] Sounds: verdicts, coins, and the clock warning together.
- [ ] Heat and battery over a 20 minute game (the bot runs in the browser as in every bot game).
- [ ] Lock the phone during a question and come back.
- [ ] iPhone: play a puzzle session first, then start Sparring from Today without a reload. The puzzles' engine is stopped for
      the game (D-50), but whether the memory is enough only the phone can tell.

## U-6 After the deploy: grading speed on prod

The migration takes a short lock on `games` and `users` (new foreign keys), so deploy at a quiet hour.

Dev is no evidence for prod (fewer and slower cores, remote workers cover the pool). After your first games:

```sql
SELECT count(*) AS turns,
       percentile_cont(ARRAY[0.5, 0.9, 0.95]) WITHIN GROUP (ORDER BY t.grade_ms) AS ms,
       avg((t.grade_ms <= 5000)::int) AS within_5s,
       avg(t.answer_void::int) FILTER (WHERE t.answered_at IS NOT NULL) AS answers_without_grade
FROM sparring_turns t
WHERE t.graded_at IS NOT NULL;
```

- [x] Read 2026-12-30: 414 turns, median 630 ms, 95% within 1.9 s, no answer without a grade.
      `answers_without_grade` should stay below 0.05 (AC-1). If not, the knobs are in
      `app/services/sparring_rules.py`: `LIVE_VETO_NODES`, the material search's node cap, `RESERVED_WORKERS`.
- [ ] Memory: the two helper processes and their fork server took about 104 MB on dev. Check `docker stats` for the
      backend after the first game.
- [ ] The two reserved engine workers slow the background evals only while a Sparring game is running. The canaries
      should not notice.
