# Phase 279 Summary: the Train Archive card shows the position after the flaw

Closed 2026-12-08. Backend and frontend, no migration. Branch `phase/279-train-archive-post-move-board`
(worktree `../flawchess-279`), squash-merged to `main`.

## What shipped

- **Archive card board** (`TrainPuzzleCard.tsx`): the board of the Flaw card. The position after the
  played move, the move as a from/to tint in its severity colour with the severity badge on the target
  square, a green arrow for the move that should have been played with the missed depth, a blue arrow
  for the opponent's best reply with the allowed depth. No played-move arrow, no arriving-move tint.
  An evicted puzzle gets the post-move board with the plain last-move tint and nothing else.
- **Analyze opens the position the card shows** (D-11): `buildGameAnalysisUrl(game_id, ply)`, as on
  the Flaw card. The solve screen and Blunder Check keep the puzzle-position link.
- **Archive API** (`TrainArchiveItem`): new `fen_after`, `best_move`, `reply_move`,
  `allowed_tactic_motif`, `allowed_tactic_depth`, `missed_tactic_motif`, `missed_tactic_depth`;
  `fen` and `last_move_uci` are gone. `replay_at_ply` returns `fen_after` (full FEN after the played
  move). Three `game_positions` reads (ply - 1, ply, ply + 1) as LATERAL primary-key lookups; the
  tactic slots pass `visible_tactic_slots`.
- **One reply rule**: `reply_move_expr` in `library_repository.py`, used by `query_flaws` and the
  Archive.
- **One board builder, one highlight map**: `buildFlawBoard` moved from `FlawCard.tsx` to
  `frontend/src/lib/flawBoard.ts` with a neutral input; `MOVE_HIGHLIGHT_SEVERITY` lives in `theme.ts`
  and replaces the four copies (`FlawCard`, `LibraryGameCard`, `useGameOverlay`, `useLiveMoveFlaw`).
- The Retry wording that justified hiding the answer is gone from the card, both wire types and the
  router.

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | API fields | pass | `tests/repositories/test_train_repository.py`: `test_archive_carries_the_flaw_card_board` (fen_after, best move at ply, reply at ply + 1, both slots), `test_archive_reply_falls_back_to_the_stored_line`, `test_archive_evicted_puzzle_keeps_its_board_without_tactics`, `test_archive_corrupt_pgn_keeps_row_with_null_fen` (null `fen_after`); `tests/routers/test_train.py` › `test_archive_lists_a_mastered_puzzle_end_to_end` asserts the exact key set without `fen`/`last_move_uci`; `tests/services/test_train_pool.py` › `TestReplayAtPly` (fen_after after a6, after O-O with castling rights, None at the end of the game). Live: `GET /api/train/archive` on the worktree backend returned the new fields for 5 real flaws of user 28 (dev) |
| 2 | Tactic gate | pass | `test_archive_tactic_slots_pass_the_display_gate` (confidence 10 is dropped, a decided-lost pre-move eval drops both slots) |
| 3 | Shared reply rule | pass | `grep -n "def reply_move_expr\|func.coalesce(.*best_move" app/repositories/*.py` shows one definition; `TestQueryFlawsPostMoveBoard` and the rest of `tests/repositories/test_library_repository.py` and `tests/test_library_repository.py` pass (117 tests) |
| 4 | Archive card board | pass | `TrainPuzzleCard.test.tsx` › "draws the Flaw card board on the mastered / parked list" (fen_after, lastMove b8-c6, blunder tint, `??` marker without facepalm, reply arrow "1" blue and best arrow "3" green, no played-move arrow), "tints a mistake in its own color and badges it", "draws both arrows without a depth number when no tactic passed the gate", "leaves out the reply arrow without a reply and the green arrow without a best move" |
| 5 | Evicted and unreplayable | pass | same file › "marks nothing as a flaw on an evicted puzzle: plain tint, no badge, no arrows", "renders the empty board slot for an unreplayable PGN and keeps Analyze working" |
| 6 | One builder, one highlight map | pass | `grep -rn "const MOVE_HIGHLIGHT_SEVERITY" frontend/src` returns `src/lib/theme.ts:32` only; both cards import `buildFlawBoard` from `@/lib/flawBoard`; the `FlawCard.test.tsx` board tests pass unchanged |
| 7 | Archive card and analysis board agree | pass | browser UAT (headless Chrome over CDP, worktree backend with `--lifespan off`, dev DB, user 28, 5 temporary drill items deleted afterwards), `temp/279/evidence.txt` and `temp/279/shots/`: at 1280x800 and 375x647, on Mastered (3 cards) and Parked (2 cards), every card has "same position on card and analysis board: true" and "same depth numbers and label colors: true" (allowed hanging-piece in 1, missed fork in 1, allowed discovered-attack in 3, missed pin in 1), no horizontal overflow, no console errors |

## Review

`/code-review` (default level) on `main...phase/279`: one important finding and three nits.

- **Fixed** (important): `Train.subnav.test.tsx` still held the old Archive fixture and expected the
  Analyze link at ply 19, so the frontend suite failed. The fixture takes the new shape and the test
  expects ply 20.
- **Fixed** (nit): the three `game_positions` joins were plain outer joins on `ply + k`, the pattern
  that made the Flaws tab time out before `_flaw_position_lateral`. They are LATERAL `LIMIT 1` lookups
  now; `EXPLAIN` on the dev DB shows a nested loop with one `game_positions_pkey` index scan per alias
  (`temp/279/explain.sql`).
- **Fixed** (nit): the card's comment claimed a full replay never fails half-way. A PGN that ends at
  the puzzle ply has a board before the move and none after; the card shows the empty slot there. The
  comment says so. Not worth a pre-move field on the wire for that case.
- **No change** (nit): the new motif fields are `string | null` on the frontend, not a union. No
  frontend motif union exists; `FlawListItem` and the other wire types use `string`, and the shared
  builder takes the Flaw card's fields. A union is a cross-cutting change for its own commit.

Not proven by reverting: no fix in this phase repairs a bug in shipped code (the test fix and the
query shape are corrections inside the phase).

**Gate** (2026-12-08, on the squash result in the worktree, after the last code change): `ruff format`
(no change), `ruff check`, `ty` (app, tests, scripts and analysis) and `check_function_size` clean;
`uv run pytest -n auto -x`: 7,580 passed, 9 skipped; frontend `lint`, `build`, `test` (7,376 passed)
and `knip` clean.

## Deviations from CONTEXT

- **D-11 added** (found during implementation): the Archive's Analyze opened the puzzle position
  (`?ply=P-1`), not the position after the move as the seed assumed. It now opens the post-move
  position like the Flaw card.
- The three position reads are LATERAL lookups (review), not the plain outer joins first built.

## Learned

- The Archive replays the full PGN, so its post-move board needs none of `replay_flaw_move`'s
  castling and en-passant reconstruction.
- The dev DB had no mastered or parked puzzles; the UAT inserted five drill items for user 28 and
  deleted them afterwards (keys in `temp/279/`).
- `tsc -b` (`npm run build`) does not type-check test files, so a stale fixture of a changed wire type
  shows up only when the test runs.

## Deferred

- ~~Tactic chips and the facepalm "???" on the Archive card (D-05, D-06)~~: done 2026-12-08 on the owner's
  request, as small follow-up work (branch `archive-card-tactic-chips`): the Archive API carries the
  library facepalm score, type and type line (blunders only), and both cards render the shared
  `FlawChips` (severity chip, tactic chip). The card now has the Flaw card's layout (owner, 2026-12-08): the chips in
  the column beside the board, Analyze full width under it, so the column never pushes Analyze off the
  board's line (the review's phone finding). The board is 168px instead of 200px, so the move and its "??? Facepalm"
  chip share one line on a parked card from sm (owner). Browser UAT at 1280x800 and 375x647 on 7 seeded cards.
- A frontend `TacticMotif` union for the wire types (review nit above).
