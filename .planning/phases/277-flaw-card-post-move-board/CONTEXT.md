# Phase 277: the Flaw card shows the position after the flaw, one depth number everywhere (SEED-261206-p4f)

Promoted 2026-12-06 on the owner's "yes to all, write a seed. promote it to a phase and implement it
on a separate worktree branched from main". Worktree `../flawchess-277`, branch
`phase/277-flaw-card-post-move-board`. Backend and frontend, no migration.

## Problem

- The Flaw card (Flaws tab) shows the position before the flawed move with the played move as an
  arrow. The Games card and the analysis board show the position after it, with the move as a
  from/to tint. Clicking Analyze on a card changes the picture of the same flaw.
- The card counts an allowed tactic's depth one higher than the other two surfaces (stored depth
  + 2 against stored depth + 1). A hung piece the opponent simply takes reads "2" on the card and
  "1" on the analysis board.
- The depth filter adds the same +1 for allowed tactics, a scale that the Games card and the
  analysis board do not show. (As first written this said an allowed tactic labelled "2" is filed
  under "Mid: 3-6" on the Games tab. That case does not occur in the data, see "Found during
  implementation".)

## Facts the decisions rest on (2026-12-06)

- `FlawCard.tsx` renders `flaw.fen` (`game_flaws.fen`, piece placement before the flaw), a
  severity-coloured arrow for the played move (squares from chess.js on that FEN) with the allowed
  depth, and a green arrow for `flaw.best_move` with the missed depth.
- `LibraryGameCard.tsx` and `useAnalysisBoardArrows.ts` render the position after the move, tint the
  move's squares with `MOVE_HIGHLIGHT_SEVERITY`, put a severity badge on the target square, draw the
  green should-have-played arrow (`best_move[ply]`) and a blue arrow for the opponent's reply
  (`best_move[ply + 1]`), which carries the allowed depth.
- `toDisplayDepthForOrientation(depth, orientation, anchored = true)` adds
  `ALLOWED_DECISION_DEPTH_OFFSET` (1) for allowed. Every caller except `FlawCard` passes
  `anchored = false`.
- The depth filter applies the offset in `_tactic_orientation_pairs`, `_depth_in_range` and
  `tactic_slot_visible` (`app/repositories/library_repository.py`); `slotPassesFilter`
  (`frontend/src/lib/tacticComparisonMeta.ts`) mirrors it for the analysis page. Nothing else in
  `app/`, `scripts/` or `docs/` reads the offset.
- User 28 on prod (`game_flaws`, both players, mistakes and blunders, before the confidence gate):
  6,540 allowed tactic tags, 2,660 missed, 121 flaws with both. 2,636 of the 4,707 allowed tactics
  on blunders are stored at depth 0.
- `FlawListItem` carries no post-move board and no reply move. `query_flaws` joins
  `game_positions` at ply, ply - 1 and ply - 2 through `_flaw_position_lateral`.
- python-chess rejects castling and en passant on a board built from a placement-only FEN
  (checked: `IllegalMoveError` for `O-O` and for `exd6`; both parse once the castling rights or the
  en-passant square are set). chess.js fails the same way, so the card has no played-move arrow on
  such flaws today.
- `MiniBoard` already takes `lastMove`, `lastMoveColor` and `squareMarkers`.

## Decisions

Owner, 2026-12-06 ("yes to all" on D1 to D4 of the seed).

- **D-01 Post-move board.** The card shows the position after the flaw. The played move is a from/to
  tint in its severity colour with the severity badge on the target square. No played-move arrow.
  Reason: the card becomes a thumbnail of what Analyze opens, and the board shows what the move
  allowed, the more common tactic (6,540 against 2,660).
- **D-02 Arrows.** The green should-have-played arrow stays and carries the missed depth. A blue
  arrow for the opponent's reply is added on every flaw and carries the allowed depth. Reason:
  without the reply arrow the allowed number has nowhere to sit, and the Games card draws it on
  every flaw too.
- **D-03 Display depth.** The card drops the +1 for allowed and the `anchored` switch is removed, so
  a depth number means the same on every surface: moves until the tactic lands, counted from the
  first move of its own line.
- **D-04 Depth filter.** The +1 is removed from the filter as well, backend and frontend mirror, so
  "Low: 1-2" matches the badges. Accepted trade-off: the filter no longer equalises look-ahead from
  the decision, and allowed tactics move down one band at the edges. (Measured afterwards: with
  the presets no tactic changes its band, see "Found during implementation".)

Defaults settled by Claude, overridable:

- **D-05 The backend supplies what the card draws.** `FlawListItem` gains three nullable fields:
  `fen_after` (piece placement after the flaw), `move_uci` (the played move) and `reply_move` (UCI,
  `game_positions.best_move` of the row at ply + 1). `fen` stays for the fallback. Reason: the
  reply is not in the response today, and replaying the move in the browser fails on the same
  castling and en-passant cases.
- **D-06 The replay restores what the stored FEN lost.** Before the SAN is parsed, castling rights
  are granted wherever king and rook stand on their home squares; a pawn capture onto an empty
  square is retried with that square as the en-passant square. Reason: the move was legal in the
  game, the placement-only FEN just cannot prove it. This also gives castling and en-passant flaws
  a marked move, which they lack today.
- **D-07 Fallback.** When the move cannot be replayed (`fen_after` null: no SAN stored, or the parse
  still fails), the card shows the pre-move board with the green arrow only: no tint, no badge, no
  reply arrow and no allowed depth number. The chips still name the tactics.
- **D-08 Tint and badge follow the Games card**: `MOVE_HIGHLIGHT_SEVERITY[severity]` for the two
  squares, the severity square marker on the target square with the facepalm variant ("???") when
  `isFacepalmBlunder(score)`.
- **D-09 One depth helper.** `toDisplayDepthForOrientation` and `ALLOWED_DECISION_DEPTH_OFFSET` are
  removed in both stacks; callers use `toDisplayDepth`. Stored depths, the slider domain, the
  presets and the query parameters keep their 0-based unit. No migration, no backfill. A depth
  range a user has stored in the browser keeps its numbers and from now on means the same for
  allowed as for missed.
- **D-10 Arrow rules.** The green arrow is hidden when its squares equal the played move's (as
  today); the blue arrow is hidden when `reply_move` is null. Both arrows are drawn with and
  without a tactic; the depth number alone marks a tactic (Phase 276 D-03).

## Found while planning (2026-12-06)

- `fetch_tactic_lines` (`library_repository.py`) replays the flaw move on the same placement-only
  board, so a castling or en-passant flaw gets no allowed line there (`allowed_sans = None`). Not
  fixed here: the new replay helper could serve it, as a follow-up.

## Found during implementation (2026-12-06)

- **Stored tactic depths are even.** A tactic lands on a move of the side whose line it is, so its
  0-based index within that line is 0, 2, 4 and so on. Prod, user 28: all 6,540 allowed depths are
  even, 2,656 of 2,660 missed depths are. The numbers on screen are therefore 1, 3, 5 (and were 2,
  4, 6 for allowed on the old Flaw card).
- **So the filter change (D-04) moves nothing between the presets.** The preset edges lie between
  stored 1 and 2 and between 5 and 6; with or without the +1 an allowed tactic at stored 0 is Low,
  at 2 or 4 Mid, at 6 and above High. The claim in the seed and in the first version of this file,
  that an allowed tactic labelled "2" was filed under "Mid: 3-6", was derived from the code and is
  wrong for real data: the old filter and the Games card badges agreed for every preset. D-04
  changes results only for a custom slider range, where an allowed tactic now passes exactly when
  its number on screen lies in the range shown (before, a range of "1" alone held no allowed
  tactic at all, and a range of "2" alone held the ones labelled "1"). It is still the right
  cleanup: one scale in the filter, the helpers and on screen.
- **python-chess does not check that an en-passant capture has a pawn to take** once the
  en-passant square is set, so the replay checks for the enemy pawn itself before retrying.
- **A second backend for the browser check** runs with `--lifespan off`: no orphan cleanup, no
  drains and no engine start against the shared dev DB, which the session in the main checkout is
  using.

## Deferred

- The tactic-lines replay gap above.
- Train puzzle cards keep the position before the flaw: that is the puzzle.

## Acceptance criteria

1. **Replay.** The helper returns the placement after the move and the move's UCI for a plain move,
   a capture, a castling move, an en-passant capture and a promotion, for white and for black; it
   returns nothing for a missing or illegal SAN. Test: `tests/services/test_flaw_board.py`.
2. **API fields.** A row of `query_flaws` carries `fen_after` and `move_uci` for its move and
   `reply_move` equal to `game_positions.best_move` at ply + 1; `reply_move` is null when that row
   is missing. Test: `tests/test_library_repository.py` (or the file that holds the `query_flaws`
   tests).
3. **Card board.** With `fen_after` set, the miniboard gets `fen_after`, the played move's squares
   as `lastMove`, the severity tint and a severity marker on the target square (facepalm variant on
   a facepalm blunder). No arrow lies on the played move's squares. Test: `FlawCard.test.tsx`.
4. **Card arrows.** The green arrow lies on `best_move` and carries the missed depth as stored
   depth + 1; the blue arrow lies on `reply_move` and carries the allowed depth as stored depth + 1
   (stored 0 reads "1"); without a tactic both arrows are drawn without a label; the blue arrow is
   absent with a null `reply_move`. Test: `FlawCard.test.tsx`.
5. **Fallback.** With `fen_after` null the miniboard gets `fen`, no `lastMove`, no marker, the green
   arrow only. Test: `FlawCard.test.tsx`.
6. **One depth number.** No `anchored` parameter, `toDisplayDepthForOrientation` or
   `ALLOWED_DECISION_DEPTH_OFFSET` is left. Check:
   `grep -rnE "toDisplayDepthForOrientation|ALLOWED_DECISION_DEPTH_OFFSET" app frontend/src tests`
   returns nothing; the depth tests of `tacticDepth.test.ts`, `tacticComparisonMeta.test.ts` and
   `resolveVisibleTactic.test.ts` assert stored depth + 1 for both orientations.
7. **Filter without the offset.** The SQL clause compares the bare allowed column; an allowed slot
   at stored depth 1 is visible for the range [0, 1] and hidden at stored depth 2, exactly like a
   missed slot; the frontend mirror agrees. Tests: `tests/repositories/test_library_repository.py`,
   `tests/test_library_repository.py`, `tests/test_query_utils.py`, `resolveVisibleTactic.test.ts`.
8. **Card and analysis board agree.** In the running app, for a blunder with an allowed tactic and
   one with a missed tactic, the Flaw card and the analysis board reached through Analyze show the
   same position, the same two arrows and the same depth numbers, at 1280x800 and 375x647. Manual
   check: browser UAT by Claude, screenshots in `temp/277/`.
9. **Filter and badges agree.** In the running app with orientation Allowed and depth "Low: 1-2",
   every depth number on the Flaws tab's cards reads 1 or 2. Manual check: browser UAT by Claude.

Owner spot-check before the merge: the look of the card (tint strength, two arrows on the small
board) on real flaws.
