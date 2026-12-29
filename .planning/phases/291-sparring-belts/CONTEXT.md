# Phase 291: Belts for Sparring

Seed: `SEED-261228-b3t` (the owner's decisions and the settled questions are there, with the evidence; not repeated in full).
Promoted by the owner on 2026-12-28. Branch `phase/291-sparring-belts`, stacked on `phase/288-sparring`, which waits for the owner's UAT;
merged into it on 2026-12-28 at the owner's word, to test both together.

## Goal

A long-term goal for Sparring: on each of the nine rows of bots a player works up from the white to the black belt.

## Decisions

### From the seed (short form)

| # | Decision |
|---|---|
| S-1 | (Changed by D-12) Nine colours on each of the nine rows, by Score %: white 50, yellow 55, orange 60, green 65, blue 70, purple 75, red 80, brown 85, black 90 |
| S-2 | A win, all three checks on, at least 11 possible points (was 14; D-92 of Phase 288), and the Score % (floored) of the row's next colour. One game raises a row by one colour at most |
| S-3 | A belt cannot be lost. Guests, players without a rating and bots that are too weak for the leaderboards all count |
| S-4 | The belt shows its row's rating (the average of the row's labels, rounded to 200; "2400+" on top); the name of the colour stands next to it |
| S-5 | A modal for each new belt, with the next belt and its Score %. One dialog at a time, never one on top of another |
| S-6 | A win without a belt says why in the result dialog; the setup dialog names the next belt |
| S-7 | Not on the leaderboards, no dan belts, no points for a belt |

### Taken while planning (Claude, overridable)

- **D-01 A table `sparring_belts`, one row per earned colour** (player, rung, belt, Score %, game, `earned_at`, `celebrated_at`). The current belt of a row is
  its highest one. The game is `SET NULL`, so a belt outlives it.
- **D-02 `sparring_games.belt_checked_at` marks a win whose belt question is settled.** Belts are awarded when the score is read (`summary`) and when
  the belts are read (`GET /sparring/belts`), whichever comes first. The second one covers a player who left early or was offline, and wins from
  before the belts existed. Without the mark every read would judge every old win again, by rules that may have changed.
- **D-03 A win with grades still on their way waits, for at most 10 minutes.** A grade that failed for good would otherwise keep the belt back forever. After
  that the missing parts are unscored, as everywhere.
- **D-04 The belt modal comes before the result dialog.** After a win the result waits for the confetti (3 s) and for the belt, 4 s after the end of the
  game at most. A belt that comes later is named in the result dialog and celebrated on the next Train page.
- **D-05 On the Train page medals come first, then belts.** The belt host opens only when no medal dialog is open.
- **D-06 A line above each row of bots in Sparring's setup** holds the belt, its name and the next one. The bots page has no belts: only
  Sparring games earn them, so its roster stays as it is.
- **D-07 (replaced by D-12) Without a belt the row shows an empty outline** with the rating on it, "No belt yet" and what white needs.
- **D-08 Belt colours are the same in all themes**, like the medals'. Each belt has an edge of its own, so that white shows on light and black on dark
  surfaces.
- **D-10 A new belt has its own sound, a koto** (`Belt.mp3`, `scripts/gen_sparring_sounds.py`). Picked by the owner on 2026-12-28 out of five (gong,
  singing bowls, shakuhachi, taiko, koto), without the small bell it ended on. Medals keep the win chime.
- **D-11 Fury the Wolverine presents Sparring, not Onyx the Cat** (owner, 2026-12-28; amends 288's D-68): the card, the rules and the setup. With
  belts the mode has a martial arts theme, and Fury wears the headband.
- **D-12 Everyone starts with the white belt on every row; it is not earned** (owner, 2026-12-28, "that's how it works in martial arts as well";
  amends S-1 and D-07). Eight colours are earned, in the owner's range from 60 to 95: yellow 60, orange 65, green 70, blue 75, purple 80, red 85,
  brown 90, black 95. White is not stored (migration `f2d8b6c4a1e9`). The empty outline is left for belts that could not be read.
- **D-13 The Sparring card is tied with the player's best belt** (owner, 2026-12-28, variant A of four): the highest colour on any row, the stronger row
  on a tie, with the row's rating. The white belt names no row there. In the setup every belt keeps its row's rating, white too: it labels the row.
- **D-14 The card's belt comes from a row at the player's level** (owner, 2026-12-28; narrows D-13): a row with at least one bot that counts for the
  leaderboards at the player's current rating. Weaker rows still give belts and show them in the setup, but no trophy on the Train page: players should
  not hunt colours there instead of competing. A win stays necessary. Without a rating (no imported games, or below chess.com 500) every row counts
  (Claude, overridable): there is no leaderboard to neglect. Rising past a row takes its belt off the card, not away.
- **D-15 Start on the Sparring card plays a shakuhachi** (`Sparring.mp3`), number 3 of the same five (owner, 2026-12-28). Not on Resume and not on
  "Continue with Sparring" on another mode's score.
- **D-09 No feature event.** The rows are in the database (`frontend/CLAUDE.md`: do not duplicate them), as with medals.

## Deferred

- Belts next to the name on the leaderboards, dan belts, two different bots per belt (seed, S-7).
- Whether the steps are right: read the Score % and the share of wins of real players per row, a few weeks after the release.

## Acceptance criteria

"Test" is an automated test, "app" a check in the running app with its evidence in `SUMMARY.md`.

| # | Outcome | Checked by |
|---|---|---|
| AC-1 | The rule: only a win, only with all checks, only from 11 possible points, floored Score % against the next colour; one colour a game even at 100%; each row on its own | test |
| AC-2 | A game is judged once: reading the score or the belts again, or both at the same time, gives no second belt | test |
| AC-3 | Nothing is awarded while a grade is on its way; it is awarded afterwards, also when the score is never read, and after 10 minutes without the missing grade | test |
| AC-4 | A belt stays when its game is deleted; a guest's belts go with the account | test |
| AC-5 | A weak bot and a player without a rating earn belts | test |
| AC-6 | Migration applies to and rolls back from a database with old rows; `alembic check` is clean | test |
| AC-7 | After a win with a belt: belt modal, then the result dialog, never both; without a belt or with a slow server only the result dialog, after 4 s at most | test, app |
| AC-8 | A belt not celebrated yet shows on the next Train page, once, after the medals; also for guests, not while an admin impersonates | test, app |
| AC-9 | The result dialog says why a win earned no belt (score, too short, checks off) and nothing after a loss or draw or with black earned | test, app |
| AC-10 | The setup shows each row's belt and the next one; the bot's dialog the next belt, and its warning says what counts | test, app |
| AC-11 | The bots page and the medal dialog look and behave as before | test, app |
| AC-12 | Setup, setup dialog, belt modal and result dialog fit 1280x800, 375x647, 375x553, 933x617 and 816x528 in all seven themes: no horizontal overflow, no scrolling dialog | app |
| AC-13 | The nine colours can be told apart in all seven themes | app, owner |
| AC-15 | The Sparring card wears the best belt at the player's level (D-14), white from the start, and fits its card in all seven themes on a phone and on desktop | test, app |
| AC-14 | Independent review done, findings fixed or listed; pre-merge gate green | log |
