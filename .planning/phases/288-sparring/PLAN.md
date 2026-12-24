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
3. [x] **Latency** (AC-1, AC-2): the live grader (`sparring_grading.py`), reserved workers in `engine.py`, a
       measuring script `scripts/sparring/measure_latency.py`; numbers below
4. [x] **Bot strength** (AC-22): analysis script, report with a recommendation, the rating used by D8
5. [x] **Backend A** (AC-3 to AC-9, AC-20): models and migration, rules registry and its TypeScript mirror,
       scoring, turn service, router, end of the game, guest purge
6. [x] **Backend B** (AC-10, AC-11): settings, daily goal, streak, progress row, notice, reminder, boards, medals
7. [x] **Frontend A** (AC-6 to AC-9, AC-12 to AC-14): API client, routine state, the game screen, clock pause,
       confirmation, snapshot
8. [x] **Frontend B** (AC-15 to AC-17, AC-21): setup, result dialog, analysis arrows, Train card, rules, settings,
       boards, medals, notice, hand-off, events
9. [x] **App check** (AC-6 to AC-9, AC-12 to AC-19): complete games, desktop and mobile, the owner's list
10. [x] **Review and close** (AC-23): independent review, fixes, SUMMARY, UAT, STATE, changelog, gate

## Progress log

- 2026-12-24: packages 1 and 2 done.
- 2026-12-24, package 3 (AC-1, AC-2). `scripts/sparring/measure_latency.py`: turns of stored games, pool of 6 as
  on prod, 24 background searches of 1M nodes always queued, dev box under other load. "In time" is the share
  of grades ready within 3 s of an answer given 2 s after the bot's move.

  | Setup | Games | Turns | Median | p95 | Max | In time |
  |---|---|---|---|---|---|---|
  | Threads, no reserved workers | 8, a turn every 6 s | 35 | 1.87 s | 9.50 | 14.26 | 77% |
  | Threads, 2 reserved | 8, 6 s | 34 | 1.78 | 7.39 | 11.64 | 74% |
  | 2 helper processes, none reserved | 8, 6 s | 52 | 1.84 | 6.80 | 9.60 | 90% |
  | 2 helper processes, 2 reserved | 8, 6 s | 53 | 1.79 | 2.96 | 9.24 | 96% |
  | As built (also: 80k material cap, 600k veto) | 8, 6 s | 40 | 1.32 | 4.71 | 4.92 | 100% |
  | As built | 8, 10 s | 24 | 1.02 | 1.96 | 2.66 | 100% |
  | As built | 1, no pause | 19 | 1.07 | 3.92 | 3.92 | 100% |

  A real game has a turn about every 20 s, so the 6 s rows are harder than eight real games. What was slow was
  not the engine queue but the material search: pure Python, so eight games shared one core, and the event loop
  stood still for up to 0.5 s. Hence the helper processes, the lower node cap (5% of 945 positions
  hit it and count as unclear) and the lighter veto. Not measured: prod (UAT).
- 2026-12-24, package 4 (AC-22): `reports/bots/bot-strength-2026-12-24.md`. The bots play above their labels at
  every level; the correction for D8 is `BOARD_BOT_RATING_CORRECTION`.
- 2026-12-24, packages 5 and 6 (backend). Migration `b7d9f1a3c5e8` (applied to the dev DB, which `main` therefore
  does not know). Routes under `/api/sparring`; the end of a game comes through `POST /bots/games`. Tests:
  `tests/services/test_sparring_scoring.py`, `tests/routers/test_sparring.py` (live flow, stubbed searches),
  `tests/routers/test_sparring_day.py` (goal, streak, boards, medals, guests), `tests/test_phase_288_migration.py`.
  Two bugs found by them: a request waiting for a grade read the banked flag from before the wait, and a
  replaced bot move left the new position without a turn. A game with the real graders ran over the dev API.
  The helper processes took 84 MB each, not the 13 MB noted first; with the grader preloaded in the fork
  server all three processes together take about 104 MB (measured, dev).
- 2026-12-24, packages 7 and 8 (frontend). Everything written; `tsc -b`, eslint, knip and the full Vitest suite
  clean. New tests: routine logic and snapshot, `useSparringRoutine` against a scripted server, the clock hold,
  `SparringGame` (a turn, the end), `SparringTab` (setup, rules, refusals, resume), `useSparringThreats`, card,
  boards, routes. The teaser cards are gone, their place is the live card. Not yet opened in a browser.
- 2026-12-24, package 9 (app check). 15 complete Sparring games and one regular bot game through the UI in
  headless Chrome (`temp/288-uat/r02-play.mjs`, evidence in `temp/288-uat/evidence.log`), up to five at once: feedback on and
  off, each check off, slow server (7 s per request), unreachable server until after the end, unreachable for
  a stretch, reload in every phase, resignation at moves 6 and 12, flag under an open confirmation, decided games, a
  ranked game, Classic, Zen Garden and Frozen Lake, seven sizes. Found and fixed: a request storm after an outage (1,018
  move requests in one game, now 37), old moves' feedback shown as current, coach lines that wrapped at 375 px, result table
  and title on phones, "0 of 0" lines, the analysis opening at move 1, four mode tabs too wide at 375 px.
  Grading time in those games: 157 turns, median 0.49 s, p95 1.65, max 4.42; no answer without a grade.
- 2026-12-24, package 10. Two independent reviews (backend; frontend), 32 findings, states in `REVIEW.md`; fixes in
  `6e8c3d770`, `f3d7a92aa` and `971da46fc`, tests first. Checked again in the app: a game left during the engine download and before
  its first move, a game ended offline on the last slot, two whole games (desktop; landscape fold, black, feedback off).
  Not done on purpose: merge, push, deploy.
- 2026-12-24, after the report: the owner decided the three open rules. Only B8 needed code (D-51): `slots_used` in place of
  the count of started games, `goal_at_start`, migration `c4a8e2f6b1d3`.
