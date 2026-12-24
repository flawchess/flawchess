# Phase 288 plan and progress log

Working mode: autonomous, nothing is asked along the way. New decisions go into `CONTEXT.md` ("Taken for the
owner") or, when they change it, under "Deviations" in `SUMMARY.md`. A later session continues from here: read
the progress log at the bottom, then the next unchecked package.

## How it works

**One turn.** The bot has chosen its move, so the client sends the game's moves so far (`POST positions`) and
shows the bot's move after its usual delay. The server replays the moves, stores the turn and grades it in the
background: a search of the position (best and second-best move, the eval), the null-move search, the material
search, Maia's 15% rule. The player draws an arrow or presses "No threat" (`POST answer`), the server waits for
the grade up to the limit and returns the verdict (live feedback on) or just an acknowledgement. The critical
question follows if the server asks for it. The move is previewed and confirmed (`POST move`), graded during the
bot's think time, and its result shown when it arrives.

**The server is the authority** on what is asked, on points, and on banking. The client works out by itself
only whether a turn has a threat question (move number, check, repetition, legal moves), so that the question
appears without a round trip.

**Tables:** `sparring_games` (settings, day, rating flags, banked, end of the game) and `sparring_turns` (one
row per graded player turn: position, grade, answers, points, `scored_at`). Points of the boards are summed over
turns.

## Work packages

1. [x] Bot resignation switch, on `main` (`e2b6734bc`)
2. [x] Promotion, CONTEXT.md, this plan
3. [ ] **Latency** (AC-1, AC-2): the live grader (`sparring_grading.py`), reserved workers in `engine.py`, a
       measuring script `scripts/sparring/measure_latency.py`; numbers below
4. [ ] **Bot strength** (AC-22): analysis script, report with a recommendation, the rating used by D8
5. [ ] **Backend A** (AC-3 to AC-9, AC-20): models and migration, rules registry and its TypeScript mirror,
       scoring, turn service, router, end of the game, guest purge
6. [ ] **Backend B** (AC-10, AC-11): settings, daily goal, streak, progress row, notice, reminder, boards, medals
7. [ ] **Frontend A** (AC-6 to AC-9, AC-12 to AC-14): API client, routine state, the game screen, clock pause,
       confirmation, snapshot
8. [ ] **Frontend B** (AC-15 to AC-17, AC-21): setup, result dialog, analysis arrows, Train card, rules, settings,
       boards, medals, notice, hand-off, events
9. [ ] **App check** (AC-6 to AC-9, AC-12 to AC-19): complete games, desktop and mobile, the owner's list
10. [ ] **Review and close** (AC-23): independent review, fixes, SUMMARY, UAT, STATE, changelog, gate

## Progress log

- 2026-12-24: packages 1 and 2 done.
