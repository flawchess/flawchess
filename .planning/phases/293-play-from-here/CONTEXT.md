# Phase 293: Play a bot from any position on the analysis board

Seed: `SEED-261108-n9t` (the evidence is there, not repeated in full). It absorbs `SEED-149` (statistics filter) and
repairs `DATA-GAPS.md` #35 (Black-to-move starts). Promoted by the owner on 2027-01-02. Branch
`phase/293-play-from-here`.

## Goal

From any position on the analysis board the user picks a bot and plays on. The game lands in the Library, can be
analysed like any other game, and counts in no statistics.

## Decisions

### From the seed (owner, 2027-01-02)

| # | Decision |
|---|---|
| D-01 | Use case: try a position out once, plus Rematch from the same position. No goals, no schedule |
| D-02 | The games are saved to the Library and left out of all statistics |
| D-03 | Entry: "Play from here" in the analysis board's More menu, in every layout. Reason: the control row is tight on phones |
| D-04 | It opens the normal bot roster with a small board that shows the start position. The game is not played on the analysis board, whose engines, eval bar and arrows would have to be hidden |
| D-05 | The preselected color is the side at the bottom of the board; it can be changed. In the user's own games that is the color they played |
| D-06 | "Bot may resign" starts off for these games; the player can switch it on. Reason: from a won position past move 20 the bot would resign after 3 to 5 of its turns |
| D-07 | The statistics filter of SEED-149 is built in this phase (the recommendation was a step before it): `include_custom_start=False` by default in `apply_game_filters`, opt-in for the Library, and the Train pool, which bypasses the filter. It also takes the 1,763 chess.com custom-start games (111 users) out of the statistics |
| D-08 | Black-to-move starts get correct colors at the source, and the 592 stored games are repaired, in this phase |

### Defaults (Claude, overridable)

- **D-09** All 36 bots, custom bots and the usual time controls. Full clocks for both sides.
- **D-10** The opening book is off in these games: it matches the moves from move 1, and an empty history matches the
  wrong lines.
- **D-11** A win from a chosen position earns no bot star (`count_wins_by_persona`).
- **D-12** An unfinished bot game is offered first, resume or discard. After a discard the chosen position is still
  there.
- **D-13** The menu item is disabled when the game on the board is over, and for positions the engine cannot play.
- **D-14** Library cards show a small "From position" label on custom-start games.
- **D-15** Draw offers work as in any bot game.
- **D-16** The start position is stored through the PGN (`[SetUp]`, `[FEN]`) and `games.initial_fen`. The moves before it
  are not carried into the new game: they would count twice.
- **D-17** A `trackFeature` event for the menu item, registered in `FeatureEventMap`.

## D-18: how a Black-to-move start is numbered (settled 2027-01-02, Claude, overridable)

**Choice: the first move of such a game gets ply 1.** An even ply stays White's everywhere. Rows run from 1 to
N + 1 for N moves, there is no row 0, and `games.ply_count` stays "the last ply" (N + 1), which the resweep and the
canaries rely on. Only the side to move counts, not the FEN's move number: the FEN's number is used for display only.

**Why not a start color that readers look up:** the parity rule is the more widely used of the two assumptions. It is
in about 70 calls of the SQL and Python helpers (`is_opponent_expr`, `mover_color_expr`, `mover_color_for_ply`, 35 of
them in `library_repository`), and in raw SQL in the canaries and scripts. Each would need the game's start color, and
a forgotten one would be silently wrong again, which is how #35 came about.

**What equates ply and list index, and changes** (read in the code on 2027-01-02):

| Place | Assumption | Change |
|---|---|---|
| `zobrist.process_game_pgn` | `enumerate` from 0, `ply_count = len(nodes)` | the source: start at 0 or 1 from `board.turn` |
| `eval_apply._collect_full_ply_targets`, `_replay_board_at_ply` | PGN walk from 0; terminal ply = number of moves | same offset; terminal and game-ending ply from the last ply |
| `eval_remote` lease (`fen_by_ply`) | PGN walk from 0, `terminal_ply = len(...)` | same offset. Workers only echo plies, so the fleet needs no update |
| Submit guards (`game_length` in `eval_remote` and `eval_apply`) | valid plies are 0 to N - 1 | the plies of the game's own moves. Missed in the first reading, found by the AC-1 test: every submit for such a game would have been refused |
| `eval_entry._snapshot_boards`, `_entry_eval_stored` | PGN walk from 0; "no row before the start" means ply 0 | same offset; the start is the first ply |
| `maia_flaw_scoring` board rebuild | PGN walk from 0 | same offset |
| `flaws_service` (fen map, flaw walk, tags, move time) and `eval_apply` pre-flaw eval | `positions[n]` is ply n | one helper puts an empty row in front, so index = ply holds again. `scripts/retag_flaws.py` already does this |
| `accuracy_acpl` | start eval sits at position 0, White moves first | read the first ply from the rows |
| `library_service` | moves replayed from the standard start, a phase change at ply 0 is no transition, book depth from the moves alone | use `initial_fen`; first ply instead of 0; book depth 0 for custom starts |
| Canary h (`ply_gaps`) | the first ply is 0 | allow 1 for a Black-to-move start |
| Frontend: analysis board, Library card, eval chart, gem sweep | `mainLine[ply]`, `moves[ply]` | stored plies are converted to list indexes where the game data arrives, and back for `?ply=` and the tactic lines. The few parity checks (`plyOwnership`, the chart label, the clocks) get the start side |

**Checked, no change:** the resweep and canaries e, i, j, k (they use `ply_count` and ply differences), the eval cache,
`game_best_moves`, SQL by ply. Threat Check and Sparring leave custom starts out. Blunder Check and the Train pool also
equate ply and index, but lose these games through D-07.

**Found on the way, for White-to-move starts too, and fixed here because AC-1, AC-2 and AC-6 need it:** the Library card
and the "best" label replay the moves from the standard start; book moves are matched without looking at the start; and
accuracy assumes a start eval of +0.15, so from a lost position the first move is charged with the whole deficit. For
custom starts the first move is left neutral in accuracy and ACPL.

**Known limit, not changed:** the eval of the start position is not stored, so the first move of a game never gets a
mistake or blunder label. In "Play from here" that is the move from the chosen position. Storing it is a separate step
(deferred).

**Size:** 8 backend files, one canary check, about 10 frontend files. No migration, no worker update. Not much larger
than planned.

**Repair:** 592 games (558 of 29 registered users, 34 of 2 guests), 26,829 plies, 30 flaw rows, 9 best-move rows, no
Train puzzle. Between the deploy and the repair these games are shown one move off, so the repair should follow the
deploy directly.

## Order

1. D-18, the numbering at the source, and the repair script. Shifting plies is not enough: with the colors swapped the
   flaws were never found, so the games need re-classification and possibly new engine lines.
2. The statistics filter.
3. The feature.

The feature must not be released before 1 and 2. Its games would be stored wrong and counted.

## Progress

- **Step 1, done 2027-01-02.** Numbering in backend, canary and frontend; AC-1 and the repair's AC-3 are tested. The
  repair puts a game back to the state after a fresh import and queues it at the new `TIER_REPAIR` (after the users'
  own requests). Shifting the stored evals instead would save engine time (about 27,000 positions), but would need its
  own code for lines, flaws and best moves, and would not be comparable with a fresh analysis. Dry run on prod: 561 of
  561 clean (`DATA-GAPS.md` #35).
- **Step 2, done 2027-01-02.** `include_custom_start=False` in `apply_game_filters`; True only for the Library's two
  lists. Also outside the shared filter: the ranked sample behind the endgame statistics and the percentiles
  (`canonical_slice_sql`), the Train pool (own, other users' and pending puzzles), Blunder Check, the decoy puzzles,
  bot stars. The percentiles of the about 110 users with such games refresh at their next import.
- **Step 3, done 2027-01-02.** Choices made while building:
  - The position travels in the URL (`/bots?fen=...&color=...`), so it survives a reload and the discard of an
    unfinished game. Once the game starts it is `BotGameSettings.startFen`, which the saved game (still version 1, the
    field is optional), the store queue and Rematch carry already.
  - The standard start, whatever its counters, gives the plain roster and a normal game that counts.
  - A bot game from a position gets no opening name: the lookup assumes the standard start.
  - The server's PGN header stamping dropped `[SetUp]` and `[FEN]`. Found by the storage test, fixed in `bot_game_pgn.py`.
  - A game with its own start position now opens on that position when the link names no ply, before its first move.
    Every other game still opens on its first move. This also applies to imported custom-start games.
  - When the game could not be stored, "Analyze" opens the start position without the moves.
  - The "From position" label has its own line below `lg`, because the column is only about 106 px wide on a phone.

Evidence per criterion: `SUMMARY.md`.

## Deferred

- "Play from here" on the "Moves that Cost You" cards.
- An eval for the start position, so that the first move can get a mistake or blunder label (D-18).
- Practising a position repeatedly with goals or a schedule (SEED-184).
- Sparring from a position.
- Benchmark scripts (`gen_benchmarks.py`) leave custom starts in, as in SEED-149 D-04.

## Constraints

- The prod repair writes prod data: dry run first, and the owner decides when it runs. Prod allows few connections, and
  old-game samples are limited by its memory.
- SEED-149's line numbers and call counts are from August. Use its decisions, not its locations.
- SEED-149 D-01 and D-02 stand: custom-start games stay in the Library and keep their analysis.
- In-progress games are saved on the device (`botGameSnapshot`, version 1). Games already saved there must still resume
  after the release.
- Import and progress counters in `game_repository.py` keep counting these games (SEED-149 section 3).

## Acceptance criteria

"Test" is an automated test, "app" a check in the running app with its evidence in `SUMMARY.md`.

| # | Outcome | Checked by |
|---|---|---|
| AC-1 | In a game that starts with Black to move, every stored ply has the right color: flaws, best moves, clocks and accuracy land on the player who moved. Run through the import and the eval pipeline with a fake engine | test |
| AC-2 | The analysis board shows such a game correctly: moves, numbering, eval chart, flaw markers, and a `?ply=` link opens the right position | test, app |
| AC-3 | The repair script has a dry run, can be run twice without harm, and its result on a copy of affected games equals a fresh import and analysis of the same games | test, log |
| AC-4 | After the prod repair the share of analysed Black-to-move games (20 plies or more) with flaws is close to that of White-to-move starts (5% against 92% on 2027-01-02), and `DATA-GAPS.md` #35 is updated | prod query |
| AC-5 | For every repository behind a statistic, a mix of a standard and a custom-start game gives the numbers of the standard game alone, also with "Include bot games in statistics" on. Each test fails when the default is reverted | test |
| AC-6 | The Library still lists custom-start games, with the "From position" label | test, app |
| AC-7 | The Train pool creates no puzzle from a custom-start game | test |
| AC-8 | "Play from here" is in the More menu on phone and desktop, opens the roster with the start position, and is disabled in a finished position | test, app |
| AC-9 | A game can be started with either color from a White-to-move and from a Black-to-move position, against a named and a custom bot. The right side moves first, the move list is numbered from the position, and the bot does not use its book | test, app |
| AC-10 | The side at the bottom of the board is preselected, and "Bot may resign" is off. Neither changes the remembered settings of normal bot games | test, app |
| AC-11 | A reload during the game resumes it at the same position; a game saved before the release still resumes | test, app |
| AC-12 | With an unfinished bot game, "Play from here" offers it first, and after a discard the chosen position is used | test, app |
| AC-13 | The finished game is stored with its `initial_fen`, opens with "Analyze" at the chosen start position, and Rematch starts from there | test, app |
| AC-14 | A win earns no bot star and does not change Sparring's rating estimate | test |
| AC-15 | The setup with the small board fits at 375 px, and Play can be reached | app |
| AC-16 | Independent review done, in depth for the numbering and the repair; findings fixed or listed; pre-merge gate green | log |
