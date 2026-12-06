# Phase 277 Summary: the Flaw card shows the position after the flaw, one depth number everywhere

Closed 2026-12-06. Backend and frontend, no migration. Branch
`phase/277-flaw-card-post-move-board` (worktree `../flawchess-277`).

## What shipped

- **Flaw card board** (`FlawCard.tsx`, `buildFlawBoard`): the position after the flawed move, the
  played move as a from/to tint in its severity colour with the severity badge on the target square
  ("???" on a facepalm blunder), a green arrow for the move that should have been played with the
  missed depth, a blue arrow for the opponent's best reply with the allowed depth. No arrow for the
  played move. Fallback without a replayable move: the board before the move with the green arrow
  only.
- **Flaws list API** (`FlawListItem`): three new nullable fields, `fen_after`, `move_uci`,
  `reply_move` (`game_positions.best_move` at ply + 1, else the first move of that row's stored
  line, read through a correlated scalar subquery on the page rows). No migration.
- **Replay helper** (`app/services/flaw_board.py`, `replay_flaw_move`): replays the SAN on the
  placement-only `game_flaws.fen`, granting castling rights where king and rook stand at home and
  retrying a pawn capture onto an empty square as en passant (only when the enemy pawn to take is
  there).
- **One depth scale**: `ALLOWED_DECISION_DEPTH_OFFSET` is gone from `library_repository.py`
  (`_tactic_orientation_pairs`, `_depth_in_range`, `tactic_slot_visible`) and from the frontend
  (`slotPassesFilter`); `toDisplayDepthForOrientation`, the `anchored` parameter of
  `resolveVisibleTactic` and the orientation parameter of `tacticDepthBadge` are removed, callers
  use `toDisplayDepth`.
- **A stored move that contradicts its stored board is reported**: one Sentry warning per page
  ("Flaw move does not replay on its stored board") when a flaw has a SAN that cannot be played
  on `game_flaws.fen`. A flaw without a SAN stays silent.

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Replay | pass | `tests/services/test_flaw_board.py`, 21 cases: `TestPlainMoves` (white, black, mover from the ply, capture, promotion), `TestCastling` (4 castlings, "no castling when the king is not at home"), `TestEnPassant` (white, black, "a capture with no pawn to take stays illegal"), `TestNoReplay`, `test_real_game_agrees_with_a_full_replay`. On the dev DB all 36,104 stored flaws of user 28 replay, 674 castling moves among them, 0 failures (script run 2026-12-06) |
| 2 | API fields | pass | `tests/repositories/test_library_repository.py` › `TestQueryFlawsPostMoveBoard`: `test_item_carries_board_after_move_and_reply`, `test_reply_is_null_without_the_next_row`, `test_unreplayable_move_leaves_board_fields_null`, `test_reply_falls_back_to_the_first_move_of_the_stored_line`, `test_stored_best_move_wins_over_the_stored_line`. Live: `GET /api/library/flaws` on the worktree backend returns the three fields for real rows; 1,918 rows read, none without `fen_after` |
| 3 | Card board | pass | `FlawCard.test.tsx` › "Board" › "position after the flaw": "shows fen_after, not the board before the move", "tints the from and to squares of a played blunder / mistake in its severity color", "puts the … badge on the target square" (`??`, `?`, `???`), "draws no arrow for the played move" |
| 4 | Card arrows | pass | same file › "arrows" (5 cases) and "tactic depth numbers": "allowed tactic at stored depth 0 reads 1, on the blue reply arrow" (also depth 1 and 5), "missed tactic at stored depth 4 reads 5, on the green arrow", "both tactics: the same stored depth reads the same on both arrows" |
| 5 | Fallback | pass | same file › "fallback without fen_after" (4 cases) |
| 6 | One depth number | pass | `grep -rnE "toDisplayDepthForOrientation\|ALLOWED_DECISION_DEPTH_OFFSET" app frontend/src tests` returns 0 lines; `tacticComparisonMeta.test.ts` › "returns the display depth (stored + 1) for a mapped motif" (the badge takes no orientation); `resolveVisibleTactic.test.ts` › "allowed reads on the same scale as missed (stored depth + 1)" |
| 7 | Filter without the offset | pass | `tests/repositories/test_library_repository.py` › `test_allowed_depth_no_offset` (stored 0 and 1 in, 2 out, equal to missed); `tests/test_library_repository.py` › `test_depth_columns_are_compared_as_stored_for_both_orientations`; `tests/test_query_utils.py` › `test_depth_columns_compared_as_stored_for_both_orientations`; `resolveVisibleTactic.test.ts` › "applies the depth range to the stored depth of both orientations" |
| 8 | Card and analysis board agree | pass | browser UAT (headless Chrome over CDP, dev DB, user 28), `temp/277/evidence.txt` and `temp/277/shots/`: at 1280x800 and 375x647, for an allowed tactic (game 3257944, 13. c4) and a missed one (game 3252408, 18... b5), "same position on card and analysis board: true" and "same depth numbers and label colors: true" (card "1", strip "allowed hanging-piece in 1" / "missed pin in 1"). All 24 cards of the first page draw the tint, the badge and two arrows at both sizes; no horizontal overflow, no console errors |
| 9 | Filter and badges agree | pass | same run: orientation Allowed + "Low: 1-2" gives 1,287 flaws, every card of the page reads "1"; "Mid: 3-6" gives 599 flaws, the cards read 3 (17) and 5 (7). No "2" can appear: stored depths are even, see below |

**Proven by reverting**: with the +1 put back (display and filter, both stacks) 7 frontend tests and
7 backend tests fail (`FlawCard`, `resolveVisibleTactic`, `tacticComparisonMeta`,
`test_allowed_depth_no_offset[1-True]`, the SQL-compile tests of both filter sites); restored, all
pass.

**Owner spot-check**: the owner looked at the card after the report that flagged D-04 and answered
"Looks good close the phase" (2026-12-06). D-04 stands.

## Review

`/code-review` (default level) on `main...phase/277`: no defect in the replay helper, the query or
the filter change. The reviewer fuzzed `replay_flaw_move` against 465,538 random legal moves
(1,745 castlings, 1,101 en-passant captures, 3,101 promotions) with 0 failures, and read the plan
of the new subquery (one primary-key lookup per page row). Seven findings:

- **Fixed** (important): `reply_move` read only `best_move` at ply + 1, which is NULL on some rows
  that hold the line the allowed tactic was found in, so the card named the tactic in its chip but
  drew no blue arrow and no number. Now it falls back to the line's first move. Dev DB: 58 of
  9,871 allowed-tagged flaws had no `best_move` there, all 58 get a reply from the line. Test
  `test_reply_falls_back_to_the_first_move_of_the_stored_line`, proven by reverting.
- **Fixed** (pre-existing): the "best move is the played move" check compared squares only, so an
  underpromotion with another piece as best move lost its green arrow and missed depth number.
  Now whole UCI strings. Test "an underpromotion keeps its green arrow when another piece was
  best", proven by reverting.
- **Fixed** (nit, a CLAUDE.md rule): an unreplayable stored move was swallowed without a Sentry
  event. Now reported once per page. Tests `test_move_that_contradicts_its_board_is_reported_once`
  (proven by reverting) and `test_expected_fallbacks_are_not_reported`.
- **Fixed** (nit): `tacticDepthBadge` still took an orientation that no longer changed its result;
  the parameter is gone from the helper and its nine call sites.
- **Fixed** (nit): three comments that described the old card (`theme.ts` twice,
  `_fetch_flaw_type_lines`).
- **Deferred** (important, shared with the Games card and the analysis board): `best_move` and the
  first move of the stored line differ on some rows, so the blue arrow that carries the allowed
  number is not always the first move of the Punish line. See "Deferred".
- **Deferred** (nit, already listed): two depth numbers overlap when both arrows end on one square.

**Gate** (2026-12-06, on the squash result in the worktree, after the last code change): `ruff
format`, `ruff check`, `ty` (app, tests, scripts and analysis) and `check_function_size` clean;
`uv run pytest -n auto -x`: 7,551 passed, 9 skipped; frontend `lint`, `build`, `test` (7,361
passed) and `knip` clean. The first `ty` run on the squash result found one error (SQLAlchemy
types `COALESCE` as non-null, the reply subquery returns `str | None`), fixed with a typed cast
before the gate was run again in full.

## Deviations from CONTEXT

- **D-04's effect is smaller than stated when it was decided.** Stored tactic depths are even (prod,
  user 28: all 6,540 allowed, 2,656 of 2,660 missed), so the removed +1 never moved an allowed
  tactic across a preset edge. The filter change alters results only for a custom slider range. The
  seed's claim that the Games tab filed an allowed tactic labelled "2" under "Mid: 3-6" was wrong
  for real data; seed and CONTEXT are corrected. The owner decided D-04 on that claim, was told,
  and kept it.
- **D-05 `reply_move`** is `best_move` at ply + 1 with the stored line's first move as fallback
  (review fix), not `best_move` alone.
- **D-07 fallback** is no longer fully silent: a SAN that cannot be played on its stored board
  sends one Sentry warning per page (review fix).
- AC-2 named `tests/test_library_repository.py` "or the file that holds the `query_flaws` tests";
  the tests are in `tests/repositories/test_library_repository.py`.

## Learned

- A tactic's stored depth is even by construction (it lands on a move of the side whose line it
  is), so the numbers users see are 1, 3, 5.
- python-chess generates an en-passant capture from the en-passant square alone, without checking
  for the pawn to take.
- `uvicorn --lifespan off` gives a second backend for a browser check that starts no drains, no
  orphan cleanup and no engine against the shared dev DB. A dev JWT for it comes from
  `get_jwt_strategy().write_token(user)` under the worktree's default secret.

## Deferred

- **`best_move` against the stored line.** The row after a flaw holds `best_move` and the line
  (`pv`) the tactic tagger read; they come from two searches and their first moves differ on 103
  of 35,640 flaw rows of user 28 on prod (66 of them at ply 20 or earlier, the region where evals
  are transplanted between games), 5 of 6,540 allowed-tagged ones. On those, the Flaw card, the
  Games card and the analysis board draw the allowed number on `best_move` while the Punish line
  starts with the line's first move. The card keeps `best_move` first so the three surfaces stay
  the same; switching all three to the line's first move is one follow-up. Not registered in
  `DATA-GAPS.md`: two engine answers for one position, neither is wrong, as far as checked.
- `fetch_tactic_lines` replays the flaw move on the same placement-only board and so returns no
  allowed line for a castling or en-passant flaw. `replay_flaw_move` could serve it.
- `MOVE_HIGHLIGHT_SEVERITY` now exists in four files (`FlawCard`, `LibraryGameCard`,
  `useGameOverlay`, `useLiveMoveFlaw`); one shared map in `theme.ts` would do.
- When the green arrow and the reply arrow end on the same square and both carry a depth number
  (a flaw with a missed and an allowed tactic, about 1% of tagged flaws), the two numbers overlap,
  as on the Games card.
