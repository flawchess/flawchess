# Phase 293 Summary: play a bot from any position on the analysis board

Built on 2027-01-02 on the branch `phase/293-play-from-here` from SEED-261108-n9t, with the statistics filter of
SEED-149 and the fix for `DATA-GAPS.md` #35. Decisions D-01 to D-18 and criteria AC-1 to AC-16 in `CONTEXT.md`. No
migration, no update of the workers. Released the same day, #612.

## What shipped

- **Play from here.** An item in the analysis board's More menu opens the bot roster with the shown position. Any bot,
  color and time control; "Bot may resign" starts off. Resume, Rematch and Analyze keep the position. The position
  travels in the URL until the game starts, then in the game's settings (`startFen`).
- **Custom starts are in no statistic.** `include_custom_start=False` is the default of `apply_game_filters`; only the
  Library's lists opt in. Train, Blunder Check, the decoy puzzles, the percentiles and the bot stars leave them out too.
  This also covers the chess.com games from a custom position imported before. They keep their analysis and get a
  "From position" label in the Library.
- **Games that start with Black to move have the right colors.** Their first move has ply 1, so an even ply is always
  White's (D-18, `app/services/ply_numbering.py`, `frontend/src/lib/gamePlies.ts`).
- **Repair script** for the games stored before: `scripts/repair_black_start_plies.py`. Dry run only so far.
- **Canary:** no new column. Canary h (`ply_gaps`) now expects ply 1 for a Black-to-move start, so such a game still
  numbered from 0 warns (it reads recent imports only). Row-level test in `tests/test_health_canaries.py`.

## Acceptance criteria

"App" is the dev app in headless Chrome at 375x667 and 1280x800, test accounts `uat293-a` to `-d`; scripts, log and
screenshots in `temp/293/uat/` (gitignored).

| # | Status | Evidence |
|---|---|---|
| AC-1 | passed | `tests/test_black_to_move_pipeline.py`, `tests/services/test_ply_numbering.py`. App: Black's 4...Ng4 and 5...Qg5 stored as blunders at plies 3 and 5 by the real pipeline |
| AC-2 | passed | `gamePlies`, `Analysis.test.tsx`, `EvalChart`. App: numbering, chart, markers, `?ply=5` opens 5...Qg5 (`c1-analysis.jpg`) |
| AC-3 | passed | `tests/scripts/test_repair_black_start_plies.py`. Prod dry run: 561 of 561 clean, nothing written |
| AC-4 | passed | prod 2027-01-02, after the repair (561 games, none skipped) and the new analysis (533 of 533 done): 414 of 427 analysed Black-to-move games with 20 plies or more have a flaw (97%), against 802 of 856 White-to-move starts (94%). With the games that are not analysed: 94% against 93%. 2,244 flaw rows, 30 before |
| AC-5 | passed | `tests/repositories/test_custom_start_exclusion.py`, fails for each query when the default is flipped |
| AC-6 | passed | same file, `LibraryGameCardPastedBadge.test.tsx`. App: `c2-library.jpg`, `c3-library-375.jpg` |
| AC-7 | passed | `test_the_train_pool_takes_no_puzzle_from_it` |
| AC-8 | passed | `AnalysisMoreMenu.test.tsx`. App: `a1-menu.jpg`, `b1-menu.jpg`, disabled after a checkmate |
| AC-9 | passed | `useBotGame.test.ts`, `MoveListPanel.test.tsx`. App: Black to move with either color against named bots, White to move with either color against the custom bot, numbered `3... h6` and `4. O-O` |
| AC-10 | passed | `PersonaDetailSurface.test.tsx`, `SetupScreen.test.tsx`. App: `a3-dialog.jpg`, `b3-custom.jpg`, `b6-dialog.jpg`. That the remembered settings stay is shown by the tests only |
| AC-11 | passed | `useBotGame.test.ts`. App: reload at 375 px; a hand-made version 1 save without `startFen` resumes |
| AC-12 | passed | `Bots.test.tsx`. App: `b5-unfinished.jpg`, position kept after the discard |
| AC-13 | passed | `test_store_bot_game_service.py`, `Bots.test.tsx`, `Analysis.test.tsx`. App: Rematch from the position; the stored game opens on it from the Library (`f1-analyze-start.jpg`) |
| AC-14 | passed | `test_a_win_from_a_chosen_position_earns_no_star`, `tests/routers/test_sparring_day.py` |
| AC-15 | passed | App, 375x667: no horizontal overflow, Play visible without scrolling in the bot dialog, Start reachable by scrolling on the custom screen (`a2-roster.jpg`, `a3-dialog.jpg`, `d1-custom.jpg`) |
| AC-16 | passed | two review rounds (below), pre-merge gate green |


## Review

**Round 1** (`/code-review high` on the whole diff): 8 findings, all real, all fixed in `740ce3dc1`.

- Two PGN replays still counted from 0: the resulting position in the Move Explorer (`openings_service`) and the bookmark
  suggestions. The suggestions also still counted custom starts, outside `apply_game_filters`.
- The eval chart reported its last ply on mount and moved a board that stood at the start position. Checked again in the
  app: on the page while the analysis arrives (desktop), and with the Eval tab opened (375 px).
- Links of a Black-to-move game that is not analysed yet were one move off. The server now sends `first_ply`.
- One start position that chess.js refuses took the whole Library list down.
- "Play from here" accepted positions the server would not analyse (too many pawns, impossible checks).
- The repair could renumber a game while a worker held it.

**Round 2** (a fresh agent on the fixes): 4 findings. Three fixed in `9c3bd665f`: the repair also has to leave games alone
that the idle best-move lane can pick; the chart's slider stayed on the last move at the start position; a made-up en
passant square was accepted, and chess.js put the missing pawn on the board. The position check was then compared with
python-chess on about 27,000 generated positions: no invalid one accepted, no valid one refused.

One left as is: until the repair has run, the Move Explorer can show the troll icon for the wrong position if its sample
is one of the 561 old games. Filtering them out would add a join to a query that runs on every move.

Every fix has a test that fails without it.

**Gate** on `1f398fedf`: 9,321 backend and 8,373 frontend tests passed, no files modified. The owner checked the wording
on 2027-01-02.

## Deviations from CONTEXT.md

- A game with its own start position opens on that position when the link names no ply, not after its first move like
  every other game. AC-13 asks for it, and it applies to imported custom-start games as well.
- A bot game from a position gets no opening name: the lookup assumes the standard start.
- The submit guards were missing in D-18's table. The AC-1 test found them: every submit for a Black-to-move game would
  have been refused.

## Learned

- D-18's table of places that equate ply and index missed two replays (`openings_service`, `position_bookmarks`). A search
  for every `mainline_moves()` would have found them.
- Header stamping of the stored bot PGN dropped `[SetUp]` and `[FEN]`. Only a test that reads the stored game back could
  show it.
- `test_claim_tier4_blob_anti_starvation_and_recency_preference` fails by chance about once in 3,000 runs. It did once
  here; 18.2% measured over 3,000 draws against 18.75% expected.

## Deferred

See CONTEXT.md. In short: an eval for the start position, so that the first move can get a mistake label; the entry from
the "Moves that Cost You" cards; Sparring from a position; repeated practice of a position (SEED-184). The percentiles of
the about 110 users with custom-start games refresh at their next import.
