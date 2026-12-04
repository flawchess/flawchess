# Phase 270: Best / Punish on their own row in the move-info strip (SEED-261202-oqu)

Promoted 2026-12-02 from `.planning/seeds/closed/SEED-261202-oqu-explain-strip-button-row.md`.
The seed holds the motivation, the code facts and the rejected shapes (buttons in the board controls,
icon-only buttons); this file holds what is locked and how the phase is judged.

Revised the same day: the phase was first promoted as "Best / Punish in the board controls"; the
owner moved it back into the strip. The decisions of that version are listed under Dropped, keeping
their numbers so the commit history stays readable.

## Goal

On `/analysis` the move-info strip shows its headline on the full width, one or two lines, with Best
and Punish on a row underneath, so the tactic and the material lost or missed are no longer clipped
on phones. The strip grows only when buttons are shown. Best and Punish stay on mistakes and blunders
(D-17: Best on every move was split out before any code was written).

## Locked decisions

Owner, 2026-12-02:

- **D-01** Best and Punish stay in `ExplainBar`, on their own row under the headline. Reason: next to
  the text that explains them they are more salient and context specific than in the board controls.
  The headline takes the full width, one or two lines (`line-clamp-2` stays).
- **D-09** Best is active on every move unless the move played was already the best. Concretely:
  available on a main-line move of a game when a stored engine line exists for the position before it,
  and not available when the played move equals that position's stored `best_move` (the `best`, `gem`
  and `great` tiers), on ply 0 (the missed-line fork cannot sit at the root) and off the main line.
  Punish stays on mistakes and blunders with a usable allowed line: a refutation only makes sense for a
  bad move.
- **D-13** The strip grows only when buttons are shown: one row (headline only) in the `hidden` state as
  today, headline plus button row otherwise. No height is reserved. Reason: the strip is the move list
  card's sticky footer, so its height only changes how much of the move list is visible, never the
  board (`useBoardStageSize` takes no height budget from it in any layout).

Claude's defaults (owner may override):

- **D-14** Button row: Best and Punish share the row in equal halves (`flex-1`), the bigger touch
  targets the full row allows. On a flaw both show and an unusable one is disabled (Phase 245 D-10
  rule). On a non-flaw move where Best is available, only Best shows, in the same left-hand position,
  so it never moves under the finger. Inside a line the row holds the line stepper (back, forward) and
  Done, with today's behaviour. The stepper part is owner-confirmed (2026-12-02): it stays in the strip
  because it is clamped to the line (the board's Next at the fork would leave it for the main line or
  the sibling line), it sits next to the line's headline, and the row costs no extra height in line
  mode.
- **D-15** One layout in every width (Phase 267 D-04), desktop included.
- **D-07** Testids and Umami targets stay (`btn-analysis-explain-best`, `-punish`, `-got-it`,
  `-line-back`, `-line-forward`; `explain-best`, `explain-punish`, `explain-close`).
- **D-08** The headline's wording rules (type part suppressed next to tactics, kind word) stay as they
  are in this phase.
- **D-10** Data for Best on a non-flaw move: a new read-only `GET /library/games/{game_id}/{ply}/best-line`
  returns the stored `game_positions[ply].pv` (the line from the position before move `ply`, the same
  source as a flaw's missed line) as UCI moves, or null. Not owner-scoped, like tactic-lines. The
  client converts to SAN from the node's board (`game_positions` stores no FEN) and grafts it through
  the existing missed-line path (`openLine(ply, 'missed')`, fork at ply-1). Flaw moves keep the
  tactic-lines endpoint. The `best_move` per ply already in the eval points decides availability
  without a request; the line is fetched on press, so a short wait with the busy state is acceptable.
- **D-11** Inside a Best line on a non-flaw move the strip shows that move's info headline ("Nf3 ?!:
  Inaccuracy") above the stepper and Done, not an empty row.
- **D-16** Stale height notes go: the `min-h-9` / board-resize comments in `ExplainBar.tsx` and the
  "Explain bar" example in `frontend/CLAUDE.md` ("Slots that appear and disappear ... need their height
  reserved") are corrected, since the strip no longer sits in the board's height budget.

## Scope cut before implementation (owner, 2026-12-02)

- **D-17** D-09, D-10 and D-11 (Best on every move, the `best-line` endpoint, the info headline inside
  a non-flaw Best line) are taken out of this phase and moved to SEED-261202-b7t (the owner deleted that seed later the same day: Best on every move is dropped). Reason: their premise
  was wrong. `game_positions.pv` is not stored on most plies: in a 0.2% prod sample pv sits on about 16%
  of rows, and 99.5% of those are a mistake / blunder ply or the ply right after it (dev: 1,457 of
  96,927 pv rows elsewhere). `best_move` is on about 94% of rows. So Best "where a stored line exists"
  would add almost nothing beyond today's flaws, and inaccuracies would never qualify. Asked with the
  options "pv, else a one-move line from best_move", "pv only" and "stop and rethink"; the owner chose to
  rethink and ship only the strip layout (D-01, D-13, D-14 for flaws, D-15, D-16, D-07, D-08).
  Consequences: no backend change; the D-14 "only Best on a non-flaw move" case does not arise (Best
  and Punish only show on a flaw, both, the unusable one disabled); AC-9, AC-10 and AC-11 move to the
  seed, and AC-4 keeps its flaw half.

- **D-18** (owner, 2026-12-02, after UAT) On the shortest phones the move list yields to the strip on
  flaw moves. Measured on a flaw move (strip 97-101px instead of 53px): 375x647 keeps 72-76px of list,
  475x663 50px, but 416x569 only 15px and 375x553 0px, because the board already sits at its 256px floor
  there and the extra row can only come from the list (before this phase those sizes showed one move
  row on every move). Options offered: accept, lower the board floor to ~210px with the full strip in
  the budget, or the old side-by-side row below ~600px tall. Owner accepted: the strip names the move,
  and the list comes back on the next plain move. AC-3 holds from 375x647 up.

## Dropped (first version, board controls)

D-02 (always-rendered slots in the footer), D-03 (board Back / Next as the line stepper), D-04 (footer
order and labels), D-05 (switch to the Moves tab on press), D-06 (`BoardControls` slot) and D-12 (Start
into the More menu). Reason: owner moved the buttons back into the strip (D-01).

## Deferred

- Best on sideline moves and on games without stored engine lines, via the live Stockfish of the
  parent position.
- Prod lines still truncated to 1-2 plies until Phase 252's repair finishes: Best shows the short line
  as stored; no workaround in this phase.
- Revisiting the headline wording now that it has room (showing the type part next to a tactic, the
  spelled-out facepalm score). Separate decision once the new width is seen on a phone.

## Acceptance criteria

| AC | Outcome | Evidence |
|----|---------|----------|
| AC-1 | At 375x647 on a game flaw with a tactic, the headline shows in full (move, badge, score, tactic text) without an ellipsis, above the Best / Punish row | browser UAT screenshot |
| AC-2 | The strip is one row on a move without buttons and headline plus button row on a move with buttons; the board's size does not change between the two at 375x647, 933x617 and 1280x800 | browser UAT: strip and board heights read at both states and three sizes |
| AC-3 | Stepping across moves where the strip grows or shrinks keeps the current move visible in the move list, at 375x647 and taller (D-18: below that the list yields on flaw moves) | browser UAT at 375x647 and 475x663; 375x553 and 416x569 measured for D-18 |
| AC-4 | On a flaw both buttons show, under the headline, and an unusable one is disabled (the non-flaw "only Best" half went with D-17) | ExplainBar tests |
| AC-5 | Best opens the missed line and Punish the allowed line as before, with the same testids and Umami targets | existing Best / Punish tests pass |
| AC-6 | Inside a line the button row holds the stepper and Done with today's behaviour (Back disabled at the fork, Next at the fork enters this line, Done returns to the flaw move) | existing stepper tests pass; UAT |
| AC-7 | Free analysis (no game) shows the one-row strip as today | existing tests; UAT spot check |

AC-9, AC-10 and AC-11 (Best on non-flaw moves, the `best-line` endpoint, the info headline inside a
non-flaw Best line) moved to SEED-261202-b7t with D-17. AC-8 was dropped with the board-controls version.
