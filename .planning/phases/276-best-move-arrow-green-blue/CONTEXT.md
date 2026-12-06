# Phase 276: green arrow for the move that should have been played, green/blue for Best and Punish (SEED-261206-g7b)

Promoted 2026-12-06 on the owner's "commit the seed on main and promote it to a phase in a separate
worktree". Worktree `../flawchess-276`, branch `phase/276-best-move-arrow-green-blue`. Frontend only.

## Problem

- On the analysis board, stepping onto a bad move shows what the engine wants to play next (blue),
  but not what should have been played instead. Lichess shows that as a green arrow.
- The Best / Punish buttons under the move-info strip are plain outline buttons with no link to the
  board.
- The two orientation colours (teal = missed, crimson = allowed) only appear when a tactic tag
  exists. Of the latest ~98k `game_flaws` rows on prod, 26% carry any stored motif (7.4% missed,
  19.1% allowed), before the display filter. In the other cases the arrows fall back to blue for
  both roles, so the colours tie nothing together most of the time.

## Facts the decisions rest on (2026-12-06)

- `EvalPoint.best_move` (UCI) is the engine's best move from the position before the played move.
  Prod: filled for 99.9% of evaluated positions in games we analysed, 100% in lichess-analysed
  games (latest 3,000 analysed games). Inaccuracies are covered. No backend work.
- `useAnalysisBoardArrows.ts` already draws a white next-move arrow on the main line and owns every
  board arrow of the analysis page.
- A Best / Punish line is drawn in the orientation colour only when it has a visible motif
  (`focusedLineHasMotif`); otherwise `buildPvArrow` draws payoff blue.
- Miniboards (`useGameOverlay.ts`, `LibraryGameCard.tsx`, `FlawCard.tsx`): the should-have-played
  arrow is teal with a missed tactic and `BEST_MOVE_ARROW` blue without; the opponent's best reply
  is crimson with an allowed tactic and blue without. `FlawCard` paints the played move crimson when
  it allowed a tactic.
- Tokens: `TAC_MISSED` / `TAC_ALLOWED` with `_BG`, `_BORDER`, `_LABEL` in `theme.ts`, read by
  `TacticLineChip`, `ChessBoard`, `EvalChart`, `FlawCard`, `TacticMotifChip`, `LibraryGameCard`,
  `useAnalysisBoardArrows`, `useGameOverlay`, `explainBar`, `tacticArrows`. Stockfish blue is
  `STOCKFISH_ARROW_RGB` (`37, 99, 235`). The orientation-less tactic colour is `TAC_BLUE` (indigo,
  hue 240), which the filter panel's tactic family tags use when selected (`FlawFilterControl.tsx`,
  `TacticFamilyGroup`); unselected tags are already muted.
- A `TacticMotifChip` always shows its orientation in words: "missed: fork", or a row label
  "Missed" / "Allowed" when the prefix is hidden.
- Best / Punish: `LINE_BUTTON` in `ExplainBar.tsx`, `variant="brand-outline"`, Star and Swords icons,
  on mistakes and blunders only.

## Decisions

Owner, 2026-12-06, unless marked.

- **D-01 The arrow.** On the main line, when the move just played is an inaccuracy, mistake or
  blunder, the board shows a translucent green arrow for `eval_series[ply].best_move`. Reason: it
  answers "what should have been played", and the data is already loaded.
- **D-02 Palette.** Missed becomes green and allowed becomes blue everywhere they appear (chips,
  strip tags, eval-chart tooltip, miniboard arrows and depth labels, opened lines, move-list tint).
  Teal and crimson are retired. Reason: the colours then match the two arrows the board shows in
  every position, with or without a tactic.
- **D-03 Arrows ignore tactic presence.** The should-have-played arrow is always green and the
  opponent's best reply always blue, on the analysis board and the miniboards. The depth number
  alone marks a tactic. Reason: otherwise button and arrow agree only in the 26% case.
- **D-04 Flaw cards render the played move in its severity colour.** It is never painted in the
  allowed colour; in blue it would read as "best move". The card's best-move arrow is green under
  D-03. Confirmed by the owner on 2026-12-06 ("Severity + green best move"). The allowed depth
  number stays on the played-move arrow, in the light allowed blue.
- **D-05 Allowed takes the Stockfish blue** (`STOCKFISH_ARROW_RGB`), so tag, button and board arrow
  are the same blue.
- **D-06 Neutral tactic tags turn white.** The orientation-less tactic family tags in the sidebar
  filter panel drop the indigo: white when selected, the existing muted state when not. Reason: it
  removes the near-clash between allowed blue (hue ~260) and indigo (hue 240). The other readers
  of the indigo (all through `TACTIC_FAMILY_COLORS`) follow, decided by Claude on 2026-12-06 after
  the owner delegated it ("make the decisions yourself and I'll give feedback in UAT"): the
  orientation-less fallback of `TacticMotifChip` (not rendered in the app today) turns white, and
  `TAC_BLUE` is replaced by a white `TAC_NEUTRAL`. The motif rows of `TagLegend` (legend popovers
  in the filter panel, on the Library game card and in the analysis Tags panel) carry no colour at
  all: that popover is light, so a white name vanished in it (found in browser UAT); icon and bold
  name take the popover's text colour. Open to owner feedback in UAT.
- **D-07 Buttons.** Best and Punish keep `variant="brand-outline"` and get the icon and label in
  the missed and allowed colour. No filled colour (it would compete with the primary button), no
  new testids, no new Umami targets.
- **D-08 Green must not read as praise.** A green missed-tactic tag may look like something done
  well; green is also the best-badge and win colour. The phase has to minimise that risk and the
  owner judges the result on real screens (AC-12). Starting points: a green set apart from
  `MOVE_QUALITY_BEST` and the win green, and the word "missed" staying on or next to every chip.

## Revised on the running app (owner, 2026-12-06)

These override the decisions and acceptance criteria above where they differ.

- **D-08 resolved: the green is the best-move green**, `MOVE_QUALITY_BEST`, with a translucent
  version for the arrows, chosen after seeing mint, lime and sage candidates on real screens.
  Reason as Claude understands it: the move that should have been played is the best move, so one
  green stands for it everywhere. That green (L 0.40) is unreadable as text on the dark cards
  (about 2:1), so text and chips take a lighter step of the same hue (`oklch(0.76 0.17 145)`);
  Claude's addition, shown to the owner on the dev app.
- **D-01 look: the analysis-board arrow recedes.** "More transparent and smaller (same size as
  the white arrow)", then "more transparent" once more: its own token `SHOULD_HAVE_PLAYED_ARROW`
  (alpha 0.4) and the next-move arrow's width. The arrows of an opened Best line and of the
  miniboards keep `TAC_MISSED_ARROW` at the Stockfish arrow's alpha (Claude's reading: the
  request was about the analysis board).
  **Reverted in part at the close (owner, 2026-12-06):** "make the green best arrow less
  transparent, the same transparency as in a missed line". The analysis-board arrow now uses
  `TAC_MISSED_ARROW` (Stockfish alpha) and keeps the thin width; `SHOULD_HAVE_PLAYED_ARROW` is
  gone.
- **D-05 / AC-3 revised: allowed text is a lighter blue** (`rgb(96 165 250)`, about 6:1 on the
  cards against about 3:1), for chips, strip tag, Punish button and move-list tint. The arrow
  stays the exact Stockfish blue. `TAC_ALLOWED` is therefore no longer built from
  `STOCKFISH_ARROW_RGB`; only `TAC_ALLOWED_ARROW` is.
- **D-07 / AC-7 revised: Best and Punish get a coloured border and hover**, green and blue. New
  `Button` variant `accent-outline` (reads `--btn-accent`, set from `TACTIC_COLOR`): text, icon
  and resting border in the accent, hover with a tint fill and the full-strength border. Still no
  filled colour, no new testids, no new Umami targets.
  Inside an opened line the stepper and Done take the same variant in the line's colour (green in
  a Best line, blue in a Punish line), so the row tells which line is open.
- **Five arrows on a blunder: fine as is.**
- **D-11 revised, added scope: a "Board" settings card** below Sound with two switches for the
  analysis board's game-move arrows. "Next move arrow" (the white arrow, the move played next in
  the game) is **off by default**, which changes what every user sees today; "Best move arrow"
  (the green arrow) is on by default. Stored in localStorage like the other panel settings
  (`lib/engineSettings.ts`), part of Reset, one `settings-change` Umami event per change with
  the new `setting` values `nextMoveArrow` and `bestMoveArrow`. This also closes the deferred
  "a setting to switch the arrow off". Tests: `engineSettings.test.ts`, `SettingsPanel.test.tsx`,
  `useAnalysisBoardArrows.test.ts`.
- **Added scope: depth counters before a line is opened.** On a flawed move with a visible
  tactic the board shows the tactic's depth number right away, the same number the strip prints
  ("missed fork in 2"), for both players' moves like the strip. Missed: on the green arrow.
  Allowed: on the opponent's stored reply (`best_move[ply + 1]`); a drawn Stockfish arrow on that
  move takes the label, otherwise the reply gets its own blue arrow (Stockfish off, zero arrows,
  or a live top move that differs), so the counter does not depend on the live search. Claude's
  calls: that fallback arrow, and that the missed counter goes away with the green arrow when
  "Best move arrow" is switched off. Not shown under the move-quality hover or an opened line.
  Tests: `tacticArrows.test.ts`, `useAnalysisBoardArrows.test.ts`.
- **Added scope: engine arrows drop the best and good badges.** On the analysis board a Stockfish
  arrow gets a quality badge only when its move is an inaccuracy or worse. Reason (owner): the
  top engine arrow is always best and further lines are usually good, so those icons hold no
  information. Analysis board only; the Train free-explore arrows share the badge builder
  (`buildRankedEngineBadges`) and are left as they are (Claude's call, Train belongs to the
  Phase 273 session). Test: `useAnalysisBoardArrows.test.ts`.

Defaults settled by Claude, overridable:

- **D-09** The arrow shows for both players' moves, like the stored badges (the analysis board is a
  study surface).
- **D-10** It is hidden off the main line, inside an opened Best / Punish line, during the
  move-quality hover preview, when `best_move` is null and when it equals the played move.
- **D-11** No new setting; the arrow shows alongside the live engine arrows.
- **D-12** A Best line without a motif draws green arrows too, so the line matches its button.
- **D-13** Arrow tokens are `rgba` (`oklch()` does not reliably paint in the SVG `fill` attribute);
  the chip tokens may stay `oklch`. Width, alpha and the lightness of the chip green and of the two
  `_LABEL` variants are tuned in the browser.
- **D-14** The filter panel's "Tactic Missed vs Allowed" toggle keeps its neutral look.

## Found while planning (2026-12-06)

- `useGameOverlay().boardArrows` is not rendered: `Analysis.tsx` reads only its square markers,
  eval and last-move tint, and every analysis-board arrow comes from `useAnalysisBoardArrows`. It is
  recoloured for AC-4 all the same; removing the dead output is out of scope.
- On the Library game card and in `useGameOverlay` the should-have-played arrow exists today only
  with a missed tactic (only `FlawCard` draws it without one). AC-4 ("green with and without a
  missed tactic") therefore adds the arrow on every scrubbed flaw ply of the game card miniboard,
  the same rule as D-01. Claude's reading; shown to the owner in AC-12.
- Port 5174 is held by a leftover Vite of the deleted `phase-260` worktree; this phase uses 5175.

## Open, settled on the running app

- **Five arrows on a blunder** at default settings (one gold, two blue, white, green). If the owner
  finds it too busy (AC-12), the fallback is a thinner green arrow, or hiding it while two or more
  Stockfish arrows are drawn.

## Deferred

- A green arrow on sideline moves (the live grade has the parent's best move too). Main line only.
- Best on inaccuracies as a button: the stored line exists almost only at mistakes and blunders
  (Phase 270 D-17).

## Acceptance criteria

1. **Arrow drawn.** On a main-line node whose stored move is an inaccuracy, a mistake or a blunder,
   `boardArrows` holds one arrow on the squares of `eval_series[ply].best_move` in the missed arrow
   token, for a white and for a black move. Test: `useAnalysisBoardArrows.test.ts`.
2. **Arrow not drawn** on a best, good or book move, at the root, on a sideline node, with a null
   `best_move`, with `best_move` equal to the played move, while a Best / Punish line overlay is
   active and while the move-quality hover is active. Test: `useAnalysisBoardArrows.test.ts`, one
   case each.
3. **Palette.** `TAC_ALLOWED` and the allowed arrow colour are built from `STOCKFISH_ARROW_RGB`;
   `TAC_MISSED` is a green; no teal or crimson value and no "teal" / "crimson" wording is left in
   `frontend/src`. Check: a theme test for the two tokens, and
   `grep -rniE "teal|crimson|0\.15 200|0\.22 10" frontend/src` returns nothing that names these
   two colours.
4. **Miniboard arrows ignore tactic presence.** In the game overlay and on the Library game card the
   should-have-played arrow is green with and without a missed tactic, and the reply arrow is blue
   with and without an allowed tactic; the depth label appears only with a tactic. Tests:
   `useGameOverlay.test.ts`, `LibraryGameCard.test.tsx`.
5. **Flaw card.** The played-move arrow has the severity colour with and without an allowed tactic;
   the best-move arrow is green. Test: `FlawCard.test.tsx`.
6. **Opened lines.** A Best line draws green arrows with and without a motif; a Punish line draws
   blue arrows; the move-list tint follows. Tests: `useAnalysisBoardArrows.test.ts` and a test for
   `buildPvArrow`.
7. **Buttons.** Best renders its icon and label in the missed colour, Punish in the allowed colour;
   variant, testids (`btn-analysis-explain-best` / `-punish`) and Umami targets are unchanged. Test:
   `ExplainBar.test.tsx`.
8. **Filter panel.** A selected tactic family tag is white, an unselected one looks as before.
   Test: `FlawFilterControl.test.tsx`.
9. **The arrow paints.** In the running app the green arrow is visible on the analysis board on an
   inaccuracy, a mistake and a blunder of a real game, and its squares match the Best line's first
   move where a Best line exists. Manual check: browser UAT by Claude, screenshots in `temp/276/`.
10. **Every recoloured surface looks right** at 1280x800 and 375x647: analysis board (blunder with an
    allowed tactic, mistake with a missed tactic, flaw without a tactic, an opened Best and an
    opened Punish line), Library game card with both chip groups, flaw card, eval-chart tooltip,
    filter panel. Depth numbers are readable on their arrows. Manual check: browser UAT by Claude,
    screenshots in `temp/276/`.
11. **No regressions in the gate.** `npm run lint`, `npm run build`, `npm test -- --run` and
    `npm run knip` pass in `frontend/`.
12. **Owner spot-check.** The owner approves, on the screenshots of AC-10 or the dev app: the green
    does not read as praise (D-08), the board is not too busy with five arrows, and the two hues.
    Manual check: owner, before the merge.
13. **Changelog.** One user-facing bullet under `## [Unreleased]` in `CHANGELOG.md`.
