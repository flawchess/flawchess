---
id: SEED-261206-p4f
status: closed
closed: 2026-12-06
planted: 2026-12-06
planted_during: explore session during Phase 273 (Threat Check MVP), from the owner's question why the Flaw card shows the position before the flaw
trigger_when: promoted on the day it was planted; no dependency on other work
scope: one small phase. Flaw card renders the position after the flaw (frontend), the Flaws list API gains the post-move board, the played move as UCI and the opponent's reply (backend, no migration), and the +1 on allowed tactic depths is removed from the card, the helpers and the depth filter (backend and its frontend mirror).
---

# SEED-261206-p4f: The Flaw card shows the position after the flaw, and one depth number everywhere

The Flaw card on the Flaws tab is the last surface that shows the position before the flawed move,
with the played move as an arrow and the allowed tactic's depth counted one higher than everywhere
else. It moves to the view the Games card and the analysis board already use: the position after the
move, the move as a tinted from/to highlight, a green arrow for the move that should have been
played and a blue arrow for the opponent's reply. The +1 on allowed depths goes away, in the display
and in the depth filter.

Promoted 2026-12-06 to Phase 277 (`.planning/phases/277-flaw-card-post-move-board/`). Decisions are
numbered anew there (D-01 to D-10, AC-1 to AC-9).

## Why This Matters

- The same flaw reads differently on two screens. A hung piece the opponent simply takes shows "2"
  on the Flaw card and "1" on the analysis board that the card's Analyze button opens.
- The card shows the geometry of the less common case. Before the move, the board shows what the
  player could have done (missed); what the move allowed is only visible after it.
- The depth filter counts allowed tactics one higher than the badges on the Games card show them.
  (Corrected during Phase 277: stored depths are even, so with the presets this never put a tactic
  in a band that disagrees with its badge; it only shows with a custom slider range. See the
  phase's `CONTEXT.md`, "Found during implementation".)

## What Was Established

All 2026-12-06, from the code and prod.

- **Three surfaces, two conventions.** Flaw card: position before the flaw, played move as a
  severity-coloured arrow carrying the allowed depth as stored depth + 2
  (`toDisplayDepthForOrientation`, `anchored = true`). Games card (scrubbed) and analysis board:
  position after the flaw, from/to tint and severity badge, allowed depth on the blue opponent-reply
  arrow as stored depth + 1 (`anchored = false`, Phase 140 and Phase 276).
- **It is history, not a decision that still holds.** The card was built as a static decision board
  and the +1 was added in Phase 130 (`ALLOWED_DECISION_DEPTH_OFFSET`) so that the missed and the
  allowed depth could sit on that one board.
- **Counts (user 28 on prod, `game_flaws`, both players, mistakes and blunders, before the
  confidence gate):** 6,540 allowed tactic tags against 2,660 missed; 121 flaws carry both. Of the
  4,707 allowed tactics on blunders, 2,636 are stored at depth 0, the case that reads "2" against
  "1".
- **The miniboard can already draw it.** `MiniBoard` takes `lastMove`, `lastMoveColor` and
  `squareMarkers`; the Games card uses all three.
- **The depth filter adds the +1 for allowed on every tab** (`_tactic_orientation_pairs`,
  `_depth_in_range`, `tactic_slot_visible` in `app/repositories/library_repository.py`, mirrored by
  `slotPassesFilter` in `frontend/src/lib/tacticComparisonMeta.ts`).
- **The Flaws list does not carry what the new view needs.** `FlawListItem` has the pre-move
  `fen` (`game_flaws.fen`, piece placement only), the SAN and `best_move` (the engine's best move
  from the position before the flaw). The opponent's reply is `game_positions.best_move` of the row
  at ply + 1.
- **A placement-only FEN cannot replay every move.** python-chess rejects castling (no castling
  rights) and en passant (no en-passant square) on a board built from `game_flaws.fen`. The Flaw
  card's played-move arrow is missing on such flaws today for the same reason (chess.js, same FEN).

## The Idea

Render the Flaw card as a thumbnail of what Analyze opens: the position after the flaw, the played
move as a from/to tint in its severity colour with the severity badge, the green should-have-played
arrow with the missed depth, the blue opponent-reply arrow with the allowed depth. Count a tactic's
depth from the first move of its own line on every surface and in the filter.

Set aside:

- **Change the display only and keep the filter's +1.** The filter summary would then disagree with
  the badges on the Flaws tab as it already does on the Games tab.
- **Compute the post-move board in the browser.** chess.js fails on the same castling and
  en-passant cases, and the reply move is not in the response anyway.

## Settled Decisions

Owner, 2026-12-06 ("yes to all"):

- **D1 Post-move board.** The card shows the position after the flaw; the played move is a
  severity-tinted from/to highlight with the severity badge; no played-move arrow.
- **D2 Arrows.** The green should-have-played arrow stays and carries the missed depth. A blue
  opponent-reply arrow is added on every flaw and carries the allowed depth.
- **D3 Display depth.** The +1 on the card goes away and the `anchored` switch is removed.
- **D4 Depth filter.** The +1 is removed from the filter too, backend and frontend mirror. Accepted
  trade-off: the filter no longer equalises look-ahead from the decision, and allowed tactics move
  down one band at the edges.

Defaults settled by Claude, overridable: see D-05 to D-10 in the phase's `CONTEXT.md`.

## Constraints

- The green arrow is drawn on a board where its move is no longer legal. When the right move was
  the same piece going elsewhere, it starts on the now-empty source square. The Games card and the
  analysis board already show it that way.
- Train puzzle cards keep the position before the flaw: that is the puzzle.

## Related

- Phase 276 (`.planning/phases/276-best-move-arrow-green-blue/`): green/blue arrows and depth
  counters on the analysis board.
- Phase 130: introduced the decision-anchored +1.
- `frontend/src/components/library/FlawCard.tsx`, `frontend/src/lib/tacticDepth.ts`,
  `frontend/src/lib/tacticComparisonMeta.ts`, `app/repositories/library_repository.py`.
