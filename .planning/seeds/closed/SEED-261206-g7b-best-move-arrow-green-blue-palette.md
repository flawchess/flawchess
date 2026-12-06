---
id: SEED-261206-g7b
status: closed
closed: 2026-12-06
planted: 2026-12-06
planted_during: explore session during Phase 273 (Threat Check MVP), from an owner screenshot of the analysis move-info strip
trigger_when: owner picks it up after Phase 273 is merged; no dependency on other work
scope: one small phase, frontend only. A new green arrow on the analysis board (data already in the eval series), the missed/allowed palette changed from teal/crimson to green/blue in theme.ts and its 10 consumers, coloured Best / Punish buttons, white neutral tactic tags in the filter panel. Most of the effort is checking every surface in the browser and the owner's spot-check of the hues.
---

# SEED-261206-g7b: Green arrow for the move that should have been played, and one green/blue colour system for Best and Punish

On the analysis board, a move that was an inaccuracy or worse gets a translucent green arrow for the
best move from the position before it, as lichess does. The app's two orientation colours change to
match what the board then shows: missed (Best) becomes green, allowed (Punish) becomes blue. Teal and
crimson are retired, so buttons, arrows, tags and opened lines agree with or without a tactic.

Promoted 2026-12-06 to Phase 276 (`.planning/phases/276-best-move-arrow-green-blue/`). Decisions are
numbered anew there (D-01 to D-14, AC-1 to AC-13).

## Why This Matters

- Stepping onto a bad move today shows what the engine wants to play next (blue), but not what should
  have been played instead. That is the first question a reader has, and lichess answers it with a
  green arrow.
- The Best / Punish buttons under the move-info strip are plain outline buttons with no link to the
  board. Owner, 2026-12-06: a green Best and a blue Punish button would correspond directly with the
  arrows.
- The current orientation colours only appear when a tactic tag exists, which is the minority case
  (see below). In the common case the arrows fall back to blue for both roles, so teal and crimson
  never get the chance to tie anything together.

## What Was Established

All 2026-12-06, from the code and prod.

- **The data is there.** Every `EvalPoint` in the game's eval series carries `best_move` (UCI): the
  engine's best move from the position before the played move (`frontend/src/types/library.ts`,
  `game_positions.best_move`). On prod it is filled for 99.9% of evaluated positions in games we
  analysed and 100% in lichess-analysed games (latest 3,000 analysed games). Inaccuracies are covered
  like mistakes and blunders. No backend work is needed.
- **Tactics are the minority.** Of the latest ~98k `game_flaws` rows on prod, 26% carry any stored
  tactic motif (7.4% missed, 19.1% allowed), before the display filter. Best and Punish open a stored
  line in every case, but it is only drawn in the orientation colour when it has a visible motif
  (`focusedLineHasMotif` in `useAnalysisBoardArrows.ts`); otherwise its arrows are plain payoff blue.
- **Arrow colours depend on tactic presence today.** On the miniboards (`useGameOverlay.ts`,
  `LibraryGameCard.tsx`, `FlawCard.tsx`) the should-have-played arrow is teal with a missed tactic
  and blue without; the opponent's best reply is crimson with an allowed tactic and blue without.
- **`FlawCard` paints the played move crimson** when it allowed a tactic
  (`showAllowedTactic ? TAC_ALLOWED : severityColor`), so "allowed" colours two different things: the
  flaw move itself there, the punishing reply everywhere else.
- **Colours in use on the analysis board:** blue = Stockfish (`BEST_MOVE_ARROW`, Tailwind blue-600,
  hue ~260), gold = FlawChess Engine, white = next move played, dark green = best-move badge
  (`MOVE_QUALITY_BEST`, hue 145), light green = good move, teal (hue 200) = `TAC_MISSED`, crimson
  (hue 10) = `TAC_ALLOWED`. Board squares are brown (`#B68965` / `#F0DAB7`), so green reads well.
- **Tokens are central.** `TAC_MISSED*` / `TAC_ALLOWED*` (colour, `_BG`, `_BORDER`, `_LABEL`) live in
  `theme.ts` and are read by `TacticLineChip`, `ChessBoard`, `EvalChart`, `FlawCard`,
  `TacticMotifChip`, `LibraryGameCard`, `useAnalysisBoardArrows`, `useGameOverlay`, `explainBar`,
  `tacticArrows`; 4 test files reference them. Chips without an orientation (the filter panel) use
  the neutral indigo `TAC_BLUE` (hue 240).
- **The word "missed" is always visible next to a chip.** `TacticMotifChip` labels read
  "missed: fork", or sit in a row whose group label says "Missed" / "Allowed" (`hidePrefix`). The
  strip headline says "missed discovered-attack in 2".
- **Best / Punish** are `variant="brand-outline"` buttons in `ExplainBar.tsx` (`LINE_BUTTON`, Star and
  Swords icons), shown on mistakes and blunders only. `frontend/CLAUDE.md` keeps button looks in the
  `Button` variants.
- **Default arrow load on a blunder:** one gold, two blue (`DEFAULT_FC_ARROWS` 1,
  `DEFAULT_SF_ARROWS` 2), the white next-move arrow, plus the new green one.
- Lichess draws the engine's best move in blue and the "best move was" of its server analysis in
  pale green (from memory, not re-checked).

## The Idea

1. **The arrow.** On the main line, when the move just played was an inaccuracy or worse, draw a
   translucent green arrow for `eval_series[ply].best_move`.
2. **One palette.** Missed = green, allowed = blue, across chips, strip tags, eval-chart tooltip,
   miniboard arrows and labels, opened lines and the move-list tint.
3. **Arrows stop depending on tactic presence.** Should-have-played is always green, the opponent's
   best reply always blue. The depth number alone marks a tactic.
4. **Buttons.** Best in green, Punish in blue.

Alternatives set aside:

- **Green arrow, green Best / blue Punish buttons, teal and crimson kept for tactics**: the owner's
  first shape. Three colour systems for two concepts, and a blue Punish button under a crimson
  "allowed …" tag.
- **Teal arrow, teal Best / crimson Punish** (Claude's first suggestion): rested on the wrong
  assumption that the lines are usually drawn in teal and crimson. They are not (26% at most), so
  the Punish button would match no arrow in most positions.

## Settled Decisions

Owner, 2026-12-06, unless marked otherwise.

- **D1 Palette.** Missed becomes green and allowed becomes blue everywhere; teal and crimson are
  retired.
- **D2 Arrows ignore tactic presence.** Should-have-played is always green and the best reply always
  blue, on the analysis board and the miniboards. Without this the colours match only in the tactic
  case.
- **D3 Flaw cards render severity-colour arrows for the played move.** The blunder is never painted
  in the allowed colour; in blue it would read as "best move". Claude's reading of the owner's "we
  could just render severity color arrows": it concerns the played-move arrow, and the card's
  best-move arrow turns green under D2. Confirm when planning.
- **D4 Blue hue.** Allowed takes the Stockfish blue, so it matches the board arrow exactly.
- **D5 Neutral tactic tags turn white.** The orientation-less tactic tags in the sidebar filter panel
  drop the indigo and become white, with muted white as the disabled state. This removes the
  near-clash between allowed blue and neutral indigo.
- **D6 Buttons.** Best and Punish get a coloured icon and label on the existing `brand-outline`
  button, not a filled colour, which would compete with the primary button.
- **D7 Green must not read as praise.** The owner sees a real risk that a green missed-tactic tag
  looks like something done well. The phase has to minimise it; see Open Questions.

Defaults settled by Claude, overridable:

- The arrow shows on the main line only, for both players' moves, like the existing badges.
- It is hidden inside an opened Best / Punish line and during the move-quality hover preview.
- No new setting; it shows alongside the live engine arrows.
- Arrow width and alpha, and the exact lightness of the green for chips and depth labels, are tuned
  in the browser.
- A Best line without a motif draws green arrows too, so the line matches its button.

## Open Questions

- **How to keep green from reading as "good" (D7).** Needs a look at real screens, not more
  argument. Candidates to try: a green clearly apart from the best-star dark green and the win
  green (cooler or paler), keeping the "missed" word on or next to every chip (already the case),
  and checking the Library game card, where win/loss colours sit close to the chips. Answered by the
  owner's spot-check of mock or dev screens before merge.
- **Five arrows on a blunder.** Whether the board gets too busy at default settings is a judgement
  on the running app. If it does, the fallback is to hide the green arrow when two or more Stockfish
  arrows are drawn, or to make it thinner.

## Constraints

- Colours live in `theme.ts`; arrow tokens must be `rgba`, since `oklch()` does not reliably paint in
  the SVG `fill` attribute (comment at `FLAWCHESS_ENGINE_ARROW`).
- `ChessBoard` paints every arrow at `ARROW_OPACITY` 0.75 on top of the token's own alpha.
- The `_LABEL` variants (depth numbers on arrows) need their own lighter green and blue.
- Colour and copy are judgement outputs: owner spot-check before merge. Every touched surface gets a
  browser check at the usable sizes in `frontend/CLAUDE.md`.
- `CHANGELOG.md` and any user-facing text that names teal or crimson need the new colours.

## Related

- SEED-261202-oqu / Phase 270 (`.planning/phases/270-explain-strip-button-row/`): Best / Punish on
  their own row; "Best on every move" was dropped there because the stored line exists almost only
  at mistakes and blunders. That limit does not apply to a single-move arrow.
- SEED-208 (closed): the analysis Explain button.
- `frontend/src/hooks/analysis/useAnalysisBoardArrows.ts`, `frontend/src/lib/theme.ts`,
  `frontend/src/components/analysis/ExplainBar.tsx`, `frontend/src/lib/tacticArrows.ts`,
  `frontend/src/hooks/useGameOverlay.ts`, `frontend/src/components/library/FlawCard.tsx`,
  `frontend/src/components/library/TacticMotifChip.tsx`,
  `frontend/src/components/filters/FlawFilterControl.tsx`.
