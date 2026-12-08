---
id: SEED-261208-q7m
status: closed
closed: 2026-12-08
planted: 2026-12-08
planted_during: explore session (owner asked for a second and third chance at missed Blunder Check sequences), branch phase/273-threat-check-mvp
trigger_when: promoted the same day
scope: about one small phase. One migration (an attempt counter on blunder_check_windows), a due query, a repeat path in the session composer, one line in the solution feedback. No new table, no archive, no schedule.
---

# SEED-261208-q7m: A second and third chance at a missed Blunder Check blunder

Promoted 2026-12-08 to Phase 280 (`.planning/phases/280-blunder-check-second-chances/`). Closed 2026-12-08: shipped with
Phase 280 (`SUMMARY.md` there). The open question below (recall on repeats) is carried in `STATE.md`.

Blunder Check shows every sequence once. A sequence whose blunder the player let through comes
back after a week for a second chance and, if missed again, two weeks later for a third. A catch
ends it. Nothing else repeats, and there is no mastered or parked state.

## Why This Matters

The owner (2026-12-08): personalized puzzles use spaced repetition, Blunder Check deferred it. A
player who let a facepalm blunder through gets no way to show they would see it now. The two
earlier rounds (SEED-261108-dk0, 2026-11-13 and 2026-11-18) kept serve-once and left "one retry
after a long gap" as the form to revisit. This seed is that revisit, widened to two retries.

## What Was Established (prod, non-guest users, 2026-12-08)

- Since the launch on 2026-11-19: 2,063 blunder sequences ended, 998 caught, 871 missed, 194 ended
  on a false alarm before the blunder.
- Main arm (score cut 0.70): 726 caught, 511 missed (486 "Good" pressed on the blunder, 25
  timeouts), a miss rate of 41%. All 511 carry a stored score of at least 0.70. 33 exploration-arm
  misses also score 0.70 or more. 162 misses are from before the score snapshot (Phase 261).
- 246 of the 544 misses with a score of 0.70 or more are the player's own blunders.
- After a miss the player finds a good better move in 223 of 459 cases.
- Since 2026-11-27: 44 users, 223 sessions, 8.4 sequences per session on average, 5.5 of them with
  a blunder, 1.66 main-arm misses per session. Misses per user: median 3, 90th percentile 23,
  maximum 59.
- Personalized puzzles (SEED-207, 2026-11-02): a retry the day after a fail is solved at 66% in
  19.5 s, a first attempt at 61% in 31 s, a retry after 2 to 5 days at 54% in 34 s. The recall
  advantage is gone after a few days. That is for finding a move; recognising a position may last
  longer.
- No missed window has lost its game (`game_id` NULL) so far.

## The Idea

A missed blunder with a stored facepalm score of at least 0.70 becomes due again 7 days after the
miss. The repeat takes a blunder slot of a later session, re-drawn so it starts at another move.
Caught: done for good. Missed: due once more 14 days later. Missed three times: dropped silently.
The player is told only afterwards, in the solution feedback, that this was a second or third
chance.

Set aside:

- **A full ladder with mastered and parked states** (the 2026-11-18 form): the owner wants no
  archive and no repeats of correct answers.
- **One retry after 3 to 4 weeks** (the deferred form): the owner wants up to two retries; the
  shorter first gap is checked against the recall measurement below.
- **Labelling the repeat before it is played**: it announces that a blunder is coming.
- **Progress through statistics only** (catch-rate trend): it does not give the "I see it now"
  moment the owner asked for.

The 2026-11-18 argument still holds: only missed blunders come back, so recognising the position
gives the answer away. The design limits it (a week or more between attempts, a re-drawn start, no
label, about one repeat per session) and measures it after launch.

## Settled Decisions (2026-12-08)

The owner accepted the proposed shape as a whole ("Sounds good"), including the two questions
asked (feedback after play, backlog included).

1. **Eligible**: a sequence whose blunder was let through ("Good" pressed or timeout), stored
   score at least 0.70, own and foreign blunders alike (owner).
2. **Three chances in total**: first repeat at least 7 days after the miss, second at least 14
   days after the first repeat (owner).
3. **Caught once is done, missed three times is dropped.** No mastered or parked state, no archive
   (owner).
4. **No queue table**: what is due is read from `blunder_check_windows` (owner accepted; the phase
   adds one attempt counter).
5. **Repeats take blunder slots, about one per six sequences.** The herring third stays. Own
   blunders first, then the higher score. A backlog waits (owner).
6. **Re-drawn, not replayed**: another start and another blunder position where the game allows
   it (owner).
7. **Points count as normal** (owner).
8. **Unlabelled during play, named in the feedback afterwards** (owner, question 1).
9. **The existing misses count from day one** (owner, question 2). At 2026-12-08 that is the 511
   main-arm misses plus the exploration-arm ones at 0.70 or more.

Defaults settled by Claude, overridable (details in the phase CONTEXT):

- The rule is the stored score, not the arm: an exploration-arm miss at 0.70 or more repeats too.
  The owner's wording was "non-experimental sequences at 70% or more"; the score is what says the
  blunder is a facepalm, and the arm only says how it was drawn.
  Owner, 2026-12-08: fine, as long as a repeat never counts as an experimental trial and the
  exploration arm stays clean for later analysis. It is stored under its own arm (Phase 280 D-10,
  D-11).
- Misses from before the score snapshot (162) do not repeat: they have no stored score.
- A false alarm inside a repeat uses up that chance.

## Open Questions

- **Is a repeat solved by recall?** Needs data that does not exist yet: catch rate and answer time
  on repeats against first attempts (59% and 7.8 s on the blunder move today). If repeats come out
  near 90% in 3 s, lengthen the gaps. Readable about three weeks after the release.

## Related

- SEED-261108-dk0 (closed): Blunder Check itself, with both earlier rounds on repetition.
- SEED-207 (closed): the puzzle ladder rework and its recall evidence.
- Phase 261: the score snapshot and the exploration arm this builds on.
