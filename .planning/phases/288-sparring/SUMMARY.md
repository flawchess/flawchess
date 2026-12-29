# Phase 288 Summary: Sparring

Built autonomously on 2026-12-24 on `phase/288-sparring`, iterated with the owner until 2026-12-29 and closed that day, together with
Phase 291 (belts). Decisions D-11 to D-98 and AC-1 to AC-33 in
`CONTEXT.md`, the step log in `PLAN.md`, what the owner has to check in `UAT.md`. The bot resignation switch went to `main`
before the phase (`e2b6734bc`).

## What shipped

- **The mode.** Train, fourth card: a full game against one of the 36 named bots with the bot game's own engine, board and
  clocks. From move 6 on each turn asks for the bot's threat (an arrow or "No threat"), at critical positions and
  some decoys whether one move or several are good, and shows the player's move as a preview to play or take back (not on quiet turns, D-89). Points as in
  D4 and D5 of the seed, coins and sounds as in Threat Check. The chosen bot asks, Fury the Wolverine (Phase 291, first Onyx the Cat) explains the rules and the setup. Three checks and the live feedback
  can be switched off. A decided game banks its points.
- **Live grading** (`sparring_grading.py`, `sparring_live.py`, `sparring_workers.py`). The grade starts when the bot has
  chosen its move, before it is on the board. The search for material runs in two helper processes; two workers of the
  engine pool are kept free while a Sparring game runs, and only then. An answer waits at most 3 s, with the clock held;
  a later grade does not count.
- **The server decides** what is asked, what scores and when points are banked. The browser only works out whether a
  turn has a threat question, so that it appears at once. No answer key reaches the browser before the answer.
- **Data:** `sparring_games`, `sparring_turns`, the goal in `train_settings` (migration `b7d9f1a3c5e8`), the goal
  at the start of each game (`c4a8e2f6b1d3`, added for D-51 when the first one was already on the dev DB), and the record of a turn
  (`d5b9f3a7c2e4`, D-67).
- **Train:** daily goal 0 to 3 games (default 1), streak, reminder, nav badge, hand-off from the other modes, weekly
  Points and Score % boards with medals, rules pages, launch notice.
- **Analysis board:** the stored threats of a Sparring game as red arrows, for every player. Since D-70 also the points: a chip
  per scored turn in the move list, the turn's breakdown in the move info strip, the player's wrong arrow in gray, and "Review
  game" opens at the first turn that lost points (`GET /sparring/review/{game_id}`, no migration).
- **Bot strength:** `reports/bots/bot-strength-2026-12-24.md`. The bots play about 200 points above their labels below
  1500 and far more above. New labels on 2026-12-24, merged into this branch: engine rating plus 225, the top row "2400+".
  The boards compare with the label, the correction of D-26 is gone.

## Evidence per criterion

"Browser" means complete games through the UI in headless Chrome against the dev servers, by script
(`temp/288-uat/`, gitignored; log in `evidence.log`): 20 finished Sparring games at seven sizes, three of
them after the review fixes.

| # | State | Evidence |
|---|---|---|
| AC-1 | passed on dev | `measure_latency.py`: 100% in time in every run with one game and with eight at once, under background load. On the final code: median 0.71 s and 0.58 s, max 2.78 s and 2.04 s (slowest grade of an earlier run: 4.92 s). All browser games: 237 graded turns, median 0.49 s, p95 1.52 s, max 4.42 s. 14 of 182 answers got no grade in time, all in the two games whose connection was slowed or cut on purpose. **Prod: open, U-6** |
| AC-2 | passed | engine tests on the reservation; `test_every_request_of_a_game_reserves_engine_workers` |
| AC-3 | passed | `tests/test_phase_288_migration.py` (round trip with old rows, downgrade with rows the old schema cannot hold), `alembic check` clean |
| AC-4 | passed | `tests/services/test_sparring_scoring.py`, every combination; the move after a wrong threat answer scores since D-76, a spotted hidden threat 3 of 3 since D-77, a blunder takes back the turn's points since D-90 |
| AC-5 | passed | `test_a_wrong_answer_never_names_the_threat...`, `test_without_live_feedback_nothing_shows_before_the_end` |
| AC-6 | passed | `test_a_grade_after_the_limit_leaves_the_question_unscored`; browser with every request 7 s late: five waits of 2.7 to 2.9 s, then "not counted", and the game went on |
| AC-7 | passed | browser, server unreachable from ply 20 to the end (43 moves, checkmate, stored on the device and sent on the next visit) and from ply 18 to 36 |
| AC-8 | passed | hold and release in `useBotGameClock.test.ts`, `useSparringRoutine.test.ts`; browser: the clock stood still in all five waits (9:53 to 9:53 over 2.7 s), and the `%clk` values of the stored game agree with the clocks on screen |
| AC-9 | passed | three banking tests, repeated positions in two; browser: "Decided! Points are safe, no more questions.", no question after it |
| AC-10 | passed | `tests/routers/test_sparring_day.py`; browser: resigned at move 6, slot used, day not complete; resigned at move 9 with goal 1, goal raised to 2 on the card, both slots free (D-51) |
| AC-11 | passed | the board and medal tests of `test_sparring_day.py`; browser: a ranked game on the Points board, a bot too weak named as the reason in the dialog |
| AC-12 | passed | `test_a_switched_off_check_is_neither_asked_nor_scored`; browser: one game with each check off, no question and no line of it |
| AC-13 | passed | `test_a_reload_gets_the_turn_back_as_it_was`, snapshot tests; browser: reload while waiting, at the threat, critical, confirm and move phases, feedback on and off |
| AC-14 | passed | `SparringGame.test.tsx`; browser: take back and confirm in every game, clock running; the flag falls under an open confirmation |
| AC-15 | passed | `SparringGame.test.tsx`; browser, every game |
| AC-16 | passed | `useSparringReview.test.tsx`; browser as a normal user: arrows at the turn, none on the move between, none in a variation |
| AC-17 | passed | `TrainModeSettings.test.tsx`, `TrainStartScreen.test.tsx`, `SparringTab.test.tsx`; browser: card new, in progress, done and with the notice; rules before the first game; leave, resume, discard |
| AC-18 | passed in headless Chrome | the five sizes plus 475x663 and 704x845, Classic and two light themes, no page scroll and no overflow in a game; every line of the coach measured in its panel. **Real phone: open, U-5** |
| AC-19 | passed | full suites; browser: a regular bot game with leave, resume and resign, and the resignation switch |
| AC-20 | passed | `test_a_guest_plays_and_the_purge_takes_the_rows` |
| AC-21 | passed | take back, check and feedback toggles, slider, turn on, notice asserted in the component tests; the registry is typed |
| AC-22 | done | the report, 1,330 games of 103 players |
| AC-23 | passed | two reviewers with a fresh context, 32 findings, all in `REVIEW.md`: 22 fixed (B8 after the owner's decision), 1 fixed in part (B13), 9 accepted with the reason. `bin/pre_merge_gate.sh` green on `0835fab9b`: 8,732 backend tests passed, 8 skipped; 8,016 frontend tests passed; lint, types, build and knip clean. The game review (D-70 to D-75) had its own reviewer, 7 findings, all fixed. The whole branch with Phase 291 was reviewed on 2026-12-29 (W, X), and the last commits and their fixes at closing (Y, Z). Gate at closing: `bin/pre_merge_gate.sh` on `2753c4eda`, exit 0: 9,162 backend tests passed, 8 skipped; 8,264 frontend tests passed; lint, types, build and knip clean |
| AC-24 | passed | `test_sparring.py` (`test_the_review_*`), `useSparringReview.test.tsx`; browser: the owner's last game (18 turns) and two games played for it |
| AC-25 | passed | `useSparringReview.test.tsx`, `SparringReviewChips.test.tsx`; browser, mouse and touch |
| AC-26 | passed | `test_the_parts_of_a_review_add_up_to_its_points`; in both played games the chips add up to the result (9 of 13, 9 of 10) |
| AC-27 | passed | `useAnalysisBoardArrows.test.ts`, `test_sparring.py`; browser: Kxh2 gray beside Qxh2 red |
| AC-28 | passed | `SparringGame.test.tsx`; browser: both played games opened at the wrong arrow of move 7 |
| AC-29 | passed | browser: room left beside every chip at 375x647, 375x553, 816x528 and 933x617; two lines, except for some turns with all three parts on foldables in landscape: three. After the reorder of D-73, measured at 375x647 in all seven themes: three lines only for "Unclear, accepted" or "Hidden threat spotted" (Frozen Lake also "No threat, right") with the guess; before it, Frozen Lake and Chess Clock took three for every threat label with "Guessed one critical" |

## Found by playing it, fixed

- After an outage the browser sent every old move again at each turn: 1,018 move requests in one game, now 37.
- The result of an old move was shown as if it belonged to the current one.
- The coach's lines wrapped out of their panel on small phones. They are shorter now, the panel is wider than a small board,
  and a test limits their length.
- The result dialog's table and title were too wide on phones and had "0 of 0" lines; "Review the threats" opened at move 1; four
  mode tabs did not fit 375 px.

## Found by the review, fixed (the heavier ones)

- A game left before its first move was lost together with its slot of the day. Leaving a game inside the app gave the
  thinking time back.
- A game that ended offline as the day's last one was never sent from the Train page.
- After an outage a re-sent move could shorten the stored game, and the current move was graded on the wrong board.
- Three games left after one right answer each led the Score % board with 100%.
- Points on the boards could differ from the result dialog when grades arrived out of order around banking.
- The first game after a server start stopped all other requests for 0.6 s, and so did the first grading after a restart in
  the middle of a game. With eight games at once the longest stop is now 0.12 s (dev); on the
  restarted dev server a first turn took 1.7 s and no other request waited longer than 75 ms.

## Changed after the owner's UAT

- **The player's rating in the setup, bots that do not count muted** (D-53). One rating for all time controls, the same in the
  coach's line, the player's row in the game and the server's rule. The dialog says "Too weak for the leaderboards." where it
  said "All three count for the Score % board." for every bot, which was wrong for a weak one. Evidence:
  `test_the_players_rating_is_the_rapid_one_else_the_one_with_the_most_games`, `sparringCopy.test.ts`, `SparringTab.test.tsx`,
  `PersonaCard.test.tsx`; browser with a rating of 1778 at 1280x800, 816x528, 375x647 and 375x553 in Classic, Exile, Frozen Lake
  and Zen Garden (14 bots muted, up to ~1550; no overflow, the dialog does not scroll), with 900, 2850 and no rating, and a game started
  against a muted bot (server: `bot_too_weak`, row "You ~1778").

- **The top row always counts** (D-54). Evidence: `test_the_top_row_counts_for_every_rated_player`, `sparringCopy.test.ts` (also fails
  when a relabelling moves the row); browser with a rating of 2850: 20 bots muted, the four "2400+" not.
- **Players without a rapid rating get a rapid equivalent** (D-53). Evidence: `test_lichess_rapid_equivalent`,
  `test_a_rating_outside_the_conversion_table_is_used_as_it_is`; browser with a blitz rating of 1557 only: "~1758", 14 bots muted.
- **Bug found on the way: Maia got the rapid rating** where the drill gives it the blitz equivalent (D-55). A few subtle threats
  fewer are asked now. `test_maia_reads_the_question_on_the_blitz_scale` fails without the fix (1930 instead of 1780).
- **The questions start at move 6, not 9** (D-56). Evidence: `test_the_opening_has_no_routine` and the one after it, `sparringRoutine.test.ts`;
  three browser games (White at 1280x800 and 375x553, Black at 375x647) with the first graded turn at ply 10, 10 and 11, slowest grade
  1.3 s. 240 dev positions graded to compare moves 6 to 8 with 9 to 11, numbers in D-56.
- **The chosen bot speaks during the game** (D-57). Evidence: `SparringGame.test.tsx`; the same three games (Classic and Exile, with the
  theme's own portrait); every combination of the new lines measured in the panel at seven sizes in three themes, none overflows.
- **At most 50 scored moves a game, was 40** (D-58). Evidence: `test_the_points_are_banked_after_the_most_scored_turns` (the rule, with the cap
  set to 2), the generated constant in the coach's line.
- **A warning box in the setup dialog for a bot that is too weak** (D-59). Evidence: `SparringTab.test.tsx`; browser with a rating of 1778 in Classic
  (seven sizes) and Zen Garden (five): one row, the dialog does not scroll; none for a bot that counts.
- **The host stays on top of the bot list** (D-60, `StickyRosterHost.tsx`), also on the regular Bots page. Evidence: `StickyRosterHost.test.tsx`,
  `PersonaGrid.test.tsx`; browser, both pages, Classic (1280x800, 375x647, 375x553, 933x617) and Zen Garden (1280x800, 375x647, 816x528): it sticks to the
  end of the list, the page at rest is unchanged to the pixel, no horizontal overflow. It takes 92 to 164px; at 375x553 two rows of bots stay visible.
- **A move instead of an answer shakes the question box** (D-61). Evidence: `SparringGame.test.tsx`; browser, by drag and by two taps, at
  1280x800 in Classic (both questions) and 375x647 in Zen Garden (threat question): it runs again on every try, the board keeps its size.
- **Bug: "Unclear" on plain threats** (D-62). Half of the unclear questions in the dev DB (15 of 30) came from the node cap alone. Evidence:
  `test_sparring_grading.py` (three of its tests fail without the fix); the live grader with engine and Maia on 50 capped positions: 41 are asked
  as threats now, none of them wrongly, 9 stay unclear.
- **"Unclear" for a trapped queen, the feedback's wording, the points above the board** (D-63 to D-65). Evidence: `test_sparring.py` (hidden: spotted,
  missed, none after a capped search), `sparringCopy.test.ts`, `SparringGame.test.tsx`; browser: real games at 1280x800 and 375x647 in four themes;
  every result with every line below it measured at eight sizes in Classic, Zen Garden and Exile, none overflows, no page scroll.
- **A threat whose loss is forced is asked for** (D-66, on `main` for the drill). Evidence: `test_sparring_grading.py` (fails without the fix); the owner's
  game replayed over HTTP on the dev server: after 11...Nb4 and 12...Be7 "No threat" is missed (0 of 3) and Rb8 caught (3 of 3), graded in 0.9 to 2.5 s.
  Cost on positions that need the search, 6 workers under load: 0.6 s more (at most 1.25 s), the whole grade at most 2.1 s. About 1% of the turns need it.
- **Moves taken back, times and the rules version are recorded** (D-67). Evidence: `test_a_turn_keeps_what_was_tried_and_how_long_it_took`,
  `test_turns_from_before_the_record_was_kept`, `sparringRoutine.test.ts`, `useSparringRoutine.test.ts`, `SparringGame.test.tsx`; browser: four games, two
  moves tried and taken back at every turn, the stored rows match what was on the board.
- **"No clear threat, only plans."** (D-69) in place of "Unclear, so accepted." where the grader itself says unclear. Evidence: `test_sparring.py`
  (set without an unclear reason, not with one), `sparringCopy.test.ts` (wording); one row at 375 px in all themes, measured in Chrome (a longer wording wrapped in Frozen Lake).
- **"Review game" and the Analyzing badge.** The result dialog has one label for every game (was "Review the threats" or "Analyze this game"). While a
  game is analyzed, the analysis board keeps the eval chart's space free, with the badge in it (in the phones' Eval tab at its top: the middle is
  below the fold at 375x553). The badge has the amber look of the other "Stockfish is working" places, also in the Library, and only its icon pulses.
  Evidence: `Analysis.test.tsx`; browser: the slot is as high with the badge as with the chart at 1280x800, 933x617, 816x528, 704x845, 375x647 and
  375x553, in four themes.
- **A move counts as "No threat"; it stays on the board, and the first question needs an answer** (D-82 to D-84, AC-31, AC-32; D-82 and D-83 were taken back the next day, see D-87). Evidence: `SparringGame.test.tsx` (verdict awaited, critical question, blunder check off, feedback off, scrolling back); browser,
  three games side by side: 1280x800 Classic by drag, 375x647 Zen Garden by two taps with the critical question on every turn, 375x553 Exile by two taps with the blunder check off and
  every second verdict made a miss. One answer per turn, no overflow, no page scroll. On a short screen the verdict replaces
  "Is Nf3 safe?" (a cross in front of it read as its answer).
- **A blunder is 0 of 3, and the bots' lines after a win fit every win** (D-85, D-86). Evidence: `test_sparring_scoring.py`, `test_sparring.py` (summary and review), `botGameCopy.test.ts` (no line
  claims a long, close or hard game); browser: the rules' points step at 1280x800, 933x617, 816x528, 375x647 and 375x553
  (Classic, the smallest also in Frozen Lake): nothing overflows, the board as large as before. The owner's game 110 on dev reads 15/24 (62%) in the review, was 15/22. The owner approved the new lines at closing.
- **Only an answer answers the threat question, a game is decided from 5, and quiet turns need no "Play it"** (D-87 to D-89, AC-9, AC-31, AC-33). Evidence: `SparringGame.test.tsx`,
  `sparringRoutine.test.ts` (which turns are confirmed), `test_sparring.py` (the grades of the owner's game 111 bank at its move 44); browser, five games: 1280x800 Classic by drag, 375x647 Zen
  Garden and 375x553 Classic by two taps, one of them with live feedback off. A move was tried before the answer on every threat question: never played, never sent as an answer. After "Correct, no
  threat." the move was played at once and scored 2 of 2; after a caught, missed or unclear threat, a false alarm or the critical question, and always with feedback off, it waited. Four games banked at the second
  turn past 5. No overflow, no page scroll. The rules' longer step on the move stays shorter than the points step, so the board keeps its size (five sizes, the smallest also in Frozen Lake).
- **A safe move earns nothing, a blunder takes back the turn's points** (D-90, AC-4, AC-15, AC-26). Evidence: `test_sparring_scoring.py`, `test_sparring.py` (only the turn's own points, the summary, the parts of
  the review with and without the threat check), `sparringRoutine.test.ts`, `SparringReviewChips.test.tsx`, `SparringStatsCard.test.tsx`; browser, three games: 1280x800 Classic (8 to 7 points after a quiet turn),
  375x647 Zen Garden (a caught threat, 9 to 6, red "−3" on the board), 375x553 Frozen Lake without the threat check (a safe move +1; that game was decided before a blunder). No badge on safe moves, the
  dialog and the strip add up, no overflow.
- **The result's statistics on the analysis board** (D-78, AC-30). Evidence: `test_sparring.py` (the review's score equals the summary's; none for a
  regular bot game), `useSparringReview.test.tsx`, `SparringStatsCard.test.tsx`; browser: Classic (1280x800, 375x647, 375x553) and Frozen Lake (1280x800,
  933x617, 816x528) on an analyzed game, Classic (1280x800) on one never analyzed: card on top, no horizontal page overflow, no console errors. Not
  looked at in the browser: the line shown while the last answers are still being graded (component test only).
- **The score ring and Score % per check** (D-79, AC-15, AC-30), in the dialog and on the card. Evidence: `SparringGame.test.tsx`,
  `SparringStatsCard.test.tsx`; browser: a real game, resigned, showed the same numbers in both places. The dialog after a usual game, with a stubbed
  score, in Classic, Frozen Lake and Zen Garden at six sizes: no scrolling. With every note at once (resigned before move 10, no rating, grades pending,
  another game left) it scrolls 31px at 933x617 and 4px at 816x528 (Frozen Lake). The card at 375x647 is fully in sight; labels wrap at 816x528 from two-digit
  points on, and on a phone in a very long game (112/147); nothing overflows, in the same three themes.
- **A warning when a check is off** (D-80), in place of the hint "All three count for the Score % board.". Evidence: `SparringTab.test.tsx`; browser at 375x647,
  375x553, 816x528 and 1280x800 in Classic, Frozen Lake and Zen Garden: one line, the dialog does not scroll.
- **The card's rules say that the threat question adapts to the rating** (D-81). Evidence: browser, the open card on a 1363px desktop window: three lines, no overflow.
- **Fewer decoys, and the move scores at critical positions only** (D-92). Evidence: `test_the_move_at_a_decoy_earns_nothing`, `test_a_blunder_at_a_decoy_takes_back_the_guess`,
  `test_decoys_are_drawn_for_positions_that_are_not_critical`, `test_a_move_at_a_decoy_is_not_judged_without_the_blunder_check`.
- **Only a recapture on the same square is left out of the critical question** (D-93). Evidence: `tests/services/test_sparring_live.py`, whose capture-elsewhere cases fail without the fix.
- **A review of the whole branch, with Phase 291** (2026-12-29, `REVIEW.md`, W1 to W14): nine findings fixed, each with a test that fails without the fix, four accepted, one to be looked at in the browser. One is a new rule: a
  running game without live feedback is not on the leaderboards (D-94, `test_a_running_game_without_live_feedback_is_not_on_the_boards`).
- **The fixes were reviewed too** (`REVIEW.md`, X1 to X6): two of them were incomplete and are finished, one rare case is accepted.
- **The setup scrolls to the first bots that count** (D-95). Evidence: `SparringTab.test.tsx`; browser, from the scrolled Train page through the rules at 360x640, 375x647, 740x360, 816x528 and 1280x800 with ratings
  1778, 2600 and none: starts at the top, and the row's belt is visible below the coach each time.
- **The amount per day on the cards** (D-96). Evidence: `TrainModeSettings.test.tsx` ("a burst of taps is one edit", "Start with an unsaved edit"), `useTrainSettingsDraft.test.ts`; browser: 4 taps send one PUT,
  minus then Start at once stores 15 before the session is composed with 15, leaving the page keeps the edit; one footer row and no overflow at 360x640, 375x553, 375x647, 416x569, 933x617 and
  1280x800. The Sparring card is 20px taller, so that the belt's tails stay clear of the plus button.
- **No critical question when the second move is an inaccuracy** (D-97). Evidence: `test_no_question_when_the_second_move_is_an_inaccuracy`, whose two cases in between fail without the fix; the measurement is in D-97.
- **At closing** (2026-12-29). Browser, on the final flow: two real games (1280x800 Classic by drag, 375x647 Zen Garden by two taps), 15 threat questions, each refused a move before the answer, 4 quiet moves
  played at once, both games banked on the second turn past 5; a third game through "Review game" (chips 4 of 8, as in the result, the lost turn's info without a click); the cards with their bands at 1280x800, 375x647
  and 360x640, no overflow. After a won game the result dialog first enters the page 3.5 s after the last move, or after Claim (W10). Regular bot games share that fix.
- **Owner's spot-check at closing** (2026-12-29): the threat grades of the owner's game of that morning, the bots' lines after a win (D-86) and the look of the belts: all fine.
- **Data canary: none.** `sparring_games` and `sparring_turns` are written by a game being played, not by the import or analysis pipeline. How often a grade comes in time on prod is U-6.

## Deviations from the seed

- New bot labels, planned as a recommendation only, are part of this branch (owner, 2026-12-24). D8 compares with them, without D-26's correction.
- The live grader searches less than the drill (D-24, D-25), because the drill's effort did not fit into 3 s. In about 1% of the
  positions it cannot rule a threat out: "unclear", where both answers are accepted (D-62; 5% before).
- With live feedback off the 3 s limit does not apply, as nobody waits (D-27).
- The Score % board needs three full games' worth of points, not three games (D-47).
- Reserved engine capacity only while somebody plays (D-16).

## Learned

- The time went into Python, not Stockfish: the material search held the interpreter lock and stopped the event loop for up to
  0.5 s. Hence the helper processes.
- The dev machine says little about prod. Everything on speed here is dev only.
- The test scripts found the visible faults, the reviewers the ones in rare orders of events (late answers, outages, a game
  before its first move). Neither replaced the other.

## Open

- Everything in `UAT.md`, above all grading speed on prod (U-6), a real phone (U-5), and whether a question at every move is
  too much (U-1).
- Not seen in the browser: a bot's draw offer during a Sparring game (component test only) and a guest account (backend tests
  only).
- Regular bot games still give the thinking time back when they are left inside the app, as before this phase (D-48).
- Small: the resume dialog names the bot "FlawChess Bot (700)" and says "1 moves", as on the Bots page; the result dialog
  scrolls a little on foldables in landscape with every note at once (D-79).
- The test users on the dev DB are `uat288-*@example.com` and `uat291-*@example.com`.
- Deferred, as in `CONTEXT.md`: the TypeScript port of the grader, new bot labels, Sparring charts on the Activity page.
