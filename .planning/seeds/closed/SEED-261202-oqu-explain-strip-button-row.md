---
id: SEED-261202-oqu
status: promoted
planted: 2026-12-02
planted_during: owner screenshot of the analysis move-info strip on a phone, no active phase
trigger_when: owner picks it up; no dependency on other work
scope: one phase, mostly frontend. ExplainBar puts its buttons on a row under the headline, so the headline gets the full width; the strip grows only when buttons show. Best works on every analyzed main-line move that was not the engine's best, through one small read-only backend endpoint for the stored PV. Tests on both sides.
---

# SEED-261202-oqu: Best / Punish on their own row, the move-info strip headline gets its full width

Promoted 2026-12-02 to Phase 270 (`.planning/phases/270-explain-strip-button-row/`). Best on every move
(D-09) was split out to SEED-261202-b7t (since deleted by the owner, idea dropped) before implementation: the stored pv it relied on exists almost
only at mistakes, blunders and the ply after them (Phase 270 D-17).

Closed 2026-12-04: Phase 270 is merged (`.planning/phases/270-explain-strip-button-row/SUMMARY.md`) and
deployed in release #535.

The move-info strip (`ExplainBar`) under the move list shares one row between the headline and the
Best / Punish buttons. On a phone the buttons take more than half the row, so the headline is clipped
just where it says something useful: the tactic or the material it lost or missed.

## Why This Matters

- Owner screenshot, 2026-12-02 (phone, about 360-390px wide): "Qxh5 ??? (95%): allowed..." where the
  move list chip reads "checkmate 3". The two `size="lg"` buttons take about 215px of the row, the
  headline about 150px (two lines, `line-clamp-2`).
- The headline rules already bend around the lack of room: Phase 266 moved the facepalm score into
  parentheses and replaced "Facepalm score 2%" with a kind word, and the type part ("loses material")
  is dropped whenever a tactic is shown because the two together overflowed the two lines
  (`ExplainBar.tsx`, `Headline`).

## What Was Established

All 2026-12-02, from the code and the owner.

- `ExplainBar` is the sticky footer of the move list card in every layout, on the Moves tab only
  (Phase 267 D-04). Three states: `explain` (headline + Best + Punish), `got-it` (headline + line
  stepper + Done) and `hidden` (move info only, no buttons).
- Its height does not affect the board in any layout (owner confirmed): on phones the board is
  width-driven (`useBoardStageSize` only applies a height budget with `isDesktopFrame ||
  hasPinnedFooter`), and in the two-column layouts the board's chrome does not include the right
  panel. A taller strip only shrinks the visible part of the move list. The `min-h-9` comment in
  `ExplainBar.tsx` and the "Explain bar" example in `frontend/CLAUDE.md` ("need their height reserved,
  so a height-fitted board doesn't resize") date from before Phase 267.
- Best's line today comes from `GET /library/flaws/{game_id}/{ply}/tactic-lines`, which 404s without
  a `game_flaws` row (mistakes and blunders only). Its missed line is `game_positions[ply].pv`, the
  stored line from the position before the move, which exists for other plies too. `game_positions`
  stores no FEN. Per-ply `best_move` (UCI) and `best_move_tier` are already in the game's eval points.
- Testids `btn-analysis-explain-best` / `-punish` / `-got-it` / `-line-back` / `-line-forward` and the
  Umami targets `explain-best`, `explain-punish`, `explain-close` live in `ExplainBar.tsx` and
  `useExplainBar.ts`.

## The Idea

Keep Best and Punish in the strip, where they sit next to the text that explains them, but on their
own row under the headline. The headline gets the full width (one or two lines). The strip grows only
when buttons are shown. Best becomes available on every move unless the move played was already the
best.

Alternatives set aside:

- **Best / Punish in the board controls** (the first version of this phase, promoted and then
  dropped by the owner the same day): frees the strip without extra height, but separates the buttons
  from their explanation, crowds the footer (six or seven columns on a 360px phone, Start pushed into
  the More menu), and inside a line the board's Back / Next would have had to act as the clamped line
  stepper. The buttons are more salient and context specific in the strip.
- **Icon-only buttons in the strip**: frees about 130px with a tiny change, but a star and crossed
  swords do not explain themselves, and these two buttons are the feature's learning value.

## Settled Decisions

Owner, 2026-12-02 (numbered as in CONTEXT.md):

- **D-01** Best and Punish stay in the strip, on a row under the headline; the headline gets the full
  width, one or two lines.
- **D-09** Best is active on every move unless the move played was already the best. Punish stays on
  mistakes and blunders.
- **D-13** The strip grows only when buttons are shown; no height is reserved, since only the visible
  move list changes, never the board.

Claude's defaults (owner may override): D-07, D-08, D-10, D-11, D-14 to D-16 in CONTEXT.md.

## Related

- `frontend/src/components/analysis/ExplainBar.tsx`, `frontend/src/hooks/analysis/useExplainBar.ts`,
  `frontend/src/lib/explainBar.ts`, `frontend/src/lib/moveInfo.ts`
- `app/repositories/library_repository.py` (`fetch_tactic_lines`), `app/routers/library.py`
- Phase 245 (Best / Punish), Phase 266 (headline score and kind word), Phase 267 (strip in the Moves
  tab as the move list's footer)
