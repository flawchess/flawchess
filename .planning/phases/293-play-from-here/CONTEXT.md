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

## To settle before code

**How a Black-to-move start is numbered.** Plies are numbered from 0 in `process_game_pgn` whatever the side to move,
and all readers take an even ply as White's. Likely answer: the first move of such a game gets ply 1. First list what
reads ply 0 or equates ply and list index: `ply_count`, the eval queue with lease, submit and entry evals, the resweep,
`game_flaws`, `game_best_moves`, the flaw walk (`range(1, len(positions))` in `flaws_service`), the health canaries, the
analysis board's main line, eval chart and `?ply=` links. The alternative is a start color that every reader looks up.
Record the choice and its reasons here as D-18, and bring the owner in if it turns the phase into something much
larger.

## Order

1. D-18, the numbering at the source, and the repair script. Shifting plies is not enough: with the colors swapped the
   flaws were never found, so the games need re-classification and possibly new engine lines.
2. The statistics filter.
3. The feature.

The feature must not be released before 1 and 2. Its games would be stored wrong and counted.

## Deferred

- "Play from here" on the "Moves that Cost You" cards.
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
