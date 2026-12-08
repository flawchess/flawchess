# Phase 279: the Train Archive card shows the position after the flaw (SEED-261208-t5w)

Promoted 2026-12-08 on the owner's "Option B. Implement it on a worktree and merge to main when done".
Worktree `../flawchess-279`, branch `phase/279-train-archive-post-move-board`. Backend and frontend, no
migration.

## Problem

- The Archive card (`TrainPuzzleCard`, Train > Archive, Mastered and Parked lists) shows the position
  before the flaw, the arriving move as a plain tint and the played move as a severity-coloured arrow.
  Analyze opens the analysis board on the position after the move, and the Flaw card on the Flaws tab
  has shown that position since Phase 277.
- The card hides the best move for a Retry button (SEED-261106-q92) that the owner closed on
  2026-11-20. Archived puzzles never come back to be solved.

## Facts the decisions rest on (2026-12-08)

- `get_archive_page` (`app/repositories/train_repository.py`) replays the full PGN per row with
  `replay_at_ply` and returns the pre-move FEN, the arriving move and the played move (UCI and SAN).
  The post-move FEN is one `push` away, with castling and en passant intact (full FEN, not the
  placement-only `game_flaws.fen`).
- The query already outer-joins `game_flaws` on its primary key for the severity; an evicted puzzle
  (row gone) has a null severity and stays listed (D-14 of the Archive phase).
- `drill_items` are the user's own flaws: `(user_id, game_id, ply)` addresses `game_flaws` and
  `game_positions` alike.
- The Flaw card reads `best_move` from `game_positions` at ply and the reply from the row at ply + 1
  (`best_move`, else the first move of its `pv`, `_reply_move_subquery` in `library_repository.py`).
- `visible_tactic_slots` (`library_repository.py`) is the filter-free tactic gate (confidence floor and
  decided-lost suppression from the eval at ply - 1). The Train reveal and the blunder-check solution
  use it; the Flaws tab with no tactic filter applies the same gate through `tactic_slot_visible`.
- `buildFlawBoard` is private to `FlawCard.tsx`. `MOVE_HIGHLIGHT_SEVERITY` is copied in four files
  (`FlawCard`, `LibraryGameCard`, `useGameOverlay`, `useLiveMoveFlaw`).
- Prod: 66 of 8,384,483 `game_flaws` rows have no `move_san` at their ply, the only case where the
  Flaw card falls back to the pre-move board.

## Decisions

Owner, 2026-12-08: option B (full parity with the Flaw card), over A (board and tint only).

- **D-01 Board.** The Archive card draws what the Flaw card draws: the position after the flaw, the
  played move as a from/to tint in its severity colour, the severity badge on the target square, a
  green arrow for the move that should have been played with the missed depth, a blue arrow for the
  opponent's reply with the allowed depth. No played-move arrow, no arriving-move tint.

Defaults settled by Claude, overridable:

- **D-02 One board builder.** `buildFlawBoard` moves to `frontend/src/lib/flawBoard.ts` with a neutral
  input (pre-move FEN, post-move FEN, played UCI, best move, reply, severity, facepalm flag, the two
  tactic slots), and both cards call it. `MOVE_HIGHLIGHT_SEVERITY` moves to `theme.ts` and replaces
  the four copies (the Phase 277 deferral). Reason: the second card that draws this board is the
  point where a private copy would start to drift.
- **D-03 Wire shape.** `TrainArchiveItem` gains `fen_after`, `best_move`, `reply_move`,
  `allowed_tactic_motif`, `allowed_tactic_depth`, `missed_tactic_motif`, `missed_tactic_depth` (all
  nullable) and drops `fen` and `last_move_uci`, which only the pre-move board read. Names follow
  `FlawListItem`. A client on the old build reading the new API for the minutes before its version
  check reloads it would see `fen` undefined; accepted, as for any field removal.
- **D-04 Same sources as the Flaw card.** `best_move` is `game_positions.best_move` at ply; the reply
  is one shared expression (`best_move` at ply + 1, else the head of that row's `pv`) used by both
  `query_flaws` and the Archive; the tactic slots pass `visible_tactic_slots` with the eval at
  ply - 1.
- **D-05 No facepalm variant on the Archive.** A blunder reads "??", never "???". The Archive has no
  facepalm score, and computing one costs a scoring query per row for a badge variant.
- **D-06 No tactic chips.** The depth numbers sit on the arrows only; the card's text column keeps
  what it shows today (move, severity, opponent, date, time control, status). Analyze names the
  tactics.
- **D-07 Evicted puzzle** (severity null): the post-move board with the played move in the plain
  last-move tint, no badge, no arrows: the flaw is no longer classified, so nothing is drawn as one.
- **D-08 Unreplayable PGN**: the empty board slot, as today.
- **D-09 The Flaw card's pre-move fallback stays.** 66 prod rows reach it; removing it would leave
  them with no board, and it is a few lines.
- **D-10 Retry wording goes.** The comments and docstrings that justify hiding the answer by a later
  Retry (`TrainPuzzleCard`, `TrainArchiveItem` in both stacks, the router) are rewritten.

## Found during implementation (2026-12-08)

- **D-11 Analyze opens the post-move position.** The Archive card's Analyze used
  `buildTrainPuzzleAnalysisUrl` (`?ply=P-1`, the puzzle's own position before the mistake), unlike
  the Flaw card's `buildGameAnalysisUrl` (`?ply=P`, after the move). The seed and the explore session
  assumed the Archive already opened after the move; it did not. With the post-move board the card
  now links like the Flaw card, so the card is a thumbnail of what Analyze opens (AC-7). The solve
  screen and Blunder Check keep the puzzle-position link: they show the puzzle itself. Claude's
  call, overridable.

## Deferred

- Tactic chips and the facepalm "???" on the Archive card (D-05, D-06), if the owner wants them.

## Acceptance criteria

1. **API fields.** A row of `GET /train/archive` carries `fen_after` (the full FEN after the played
   move), `best_move` (`game_positions.best_move` at ply), `reply_move` (the shared reply rule) and the
   two tactic slots after the gate; it no longer carries `fen` or `last_move_uci`. An evicted puzzle
   keeps `fen_after` and has null tactic slots; an unreplayable PGN has null `fen_after`. Test:
   `tests/repositories/test_train_repository*.py` (the archive tests) and the router test.
2. **Tactic gate.** A slot below the confidence floor, or on a flaw whose pre-move eval is decided
   lost, is null in the archive item. Test: the archive repository tests.
3. **Shared reply rule.** `query_flaws` and the Archive read the reply through one expression; the
   existing `TestQueryFlawsPostMoveBoard` tests still pass. Check: grep shows one definition.
4. **Archive card board.** With `fen_after` set and a severity, the miniboard gets `fen_after`, the
   played move as `lastMove` in its severity tint, a severity marker on the target square, a green
   arrow on `best_move` with the missed depth (stored + 1) and a blue arrow on `reply_move` with the
   allowed depth; no arrow on the played move. Test: `TrainPuzzleCard.test.tsx`.
5. **Evicted and unreplayable.** Severity null: `fen_after`, plain `lastMove`, no marker, no arrows.
   `fen_after` null: the empty slot. Test: `TrainPuzzleCard.test.tsx`.
6. **One builder, one highlight map.** `FlawCard` and `TrainPuzzleCard` both call the shared builder;
   `grep -rn "const MOVE_HIGHLIGHT_SEVERITY" frontend/src` returns one line (`theme.ts`). The
   `FlawCard.test.tsx` board tests still pass unchanged.
7. **Archive card and analysis board agree.** In the running app, for an archived puzzle with an
   allowed tactic, the card and the analysis board reached through Analyze show the same position,
   arrows and depth numbers, at 1280x800 and 375x647, on both lists. Manual check: browser UAT by
   Claude, screenshots in `temp/279/`.
