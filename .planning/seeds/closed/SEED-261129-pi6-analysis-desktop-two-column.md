---
id: SEED-261129-pi6
status: promoted
planted: 2026-11-29
planted_during: explore session on the /analysis desktop layout (no active phase), prompted by the owner's 1080p-class laptop screenshots (temp/analysis-board.png vs temp/analysis-board-below-1200px.png)
trigger_when: promoted the same day
promoted_to: Phase 267 (2026-11-29)
scope: one medium frontend phase, no backend. Mostly reuses the existing mid-range two-column tree plus a Moves-tab rework and deleting the 3-column tree; browser UAT at 1280x800, 1920x1080 and the foldable sizes. Decisions settled 2026-11-29; only exact sizes are left to tune after UAT.
---

# SEED-261129-pi6: Use the two-column + tabs layout for /analysis on desktop too

The desktop 3-column layout (Maia/FlawChess | board | Stockfish/moves/accuracy) shows every
surface at once, but on the screens most visitors use it is clipped at the bottom and reads as
cluttered. The mid-range two-column layout (board | tabbed panel, 768–1199px today) is much
cleaner. Make it the desktop layout, with a Stockfish strip pinned above the tabs so the
on-every-move information stays visible.

Promoted to Phase 267 on 2026-11-29; decisions and acceptance criteria live in
`.planning/phases/267-analysis-desktop-two-column/CONTEXT.md`.

## Why This Matters

- Phase 161 (SEED-088) locked the desktop frame to `100dvh`, so the page doesn't scroll; the side
  columns clip instead. On the owner's laptop the Accuracy table and the Missed/Allowed tags under
  the eval chart are cut off. More height tuning won't fix a layout that stacks this many cards.
- The amount of information at once is overwhelming; the owner finds the below-1200px layout
  cleaner even on a large screen.

## What Was Established

All from Umami, `/analysis` sessions in the 30 days before 2026-11-29. Screen size, not
viewport: browser chrome and the OS taskbar come off on top.

- Almost every desktop visitor gets the 3-column layout: 207 of 216 laptop and desktop sessions
  had screens at least 1200px wide; only 3 were 1024–1199.
- Most have short screens: about 78% of laptop and desktop sessions have a screen height of 1080
  or less (the 1000–1099 bucket is the biggest, 93 sessions). That leaves roughly 850–900px of
  content height under the nav.
- Code facts (2026-11-29): three layout trees in `frontend/src/pages/Analysis.tsx` (mobile <768,
  mid 768–1199 `grid-cols-[3fr_2fr]`, desk3col ≥1200 `grid-cols-[360px_1fr_360px]` with invisible
  player-bar spacer rows for alignment). The mid Eval tab holds Stockfish lines + eval chart +
  the tags chips (`section="tags"`); the mid Stats tab holds the Accuracy table
  (`section="stats"`). `AnalysisTagsPanel` mirrors the Library game card (Accuracy table + the
  Missed | Allowed | Context chip block together).

## The Idea

One two-column layout from 768px up (foldables in landscape, tablets, laptops, desktops):

- **Board column**: board, player bars, eval bars, board controls under the board (so stepping
  through moves works with any tab open).
- **Right column**: a Stockfish strip pinned above the tab bar and visible on every tab, then
  the tabs **Moves | Maia | FlawChess | Stats**. No Eval tab. The blue arrows are always on the
  board, so the lines behind them should be too; useful to compare with the FlawChess lines and
  the Maia chart. Mounted once above `TabsList`, not inside each tab.
  - **Moves**: move list (flexible height), eval chart below it, move-info strip (`ExplainBar`)
    in the move list card footer (where desk3col already puts it).
  - **Maia** and **FlawChess**: as in mid today, each with the ELO slider.
  - **Stats**: Accuracy table plus the Missed/Allowed/Context chips, back together like the
    Library game card.
- **Delete the desk3col tree**: invisible spacers, the `desk3col` breakpoint,
  `DESKTOP_GRID_MAX_WIDTH_PX` and friends. Two layout trees instead of three.
- **Phones (<768)** keep their Eval tab (the strip doesn't fit there); only the move-info strip
  moves into the Moves tab's move list footer, as everywhere else (owner, amended 2026-11-29).

Owner's own review loop, for what to prioritise: move list, eval chart and Stockfish lines on
every move; the Maia chart often (possibly developer validation); the FlawChess card rarely,
since the amber arrow carries its main message.

## Settled Decisions (2026-11-29, explore discuss step)

Owner's answers unless marked as a default:

- **Two-column layout on desktop, 3-column layout deleted** (owner). Reason: clipped and
  cluttered at the screen sizes most visitors use.
- **Stockfish strip on all tabs, above the tab bar** (owner). Reason above.
- **Merge Moves and Eval** into one Moves tab: move list, then eval chart (owner).
- **D1 Short screens** (owner): foldables in landscape get the same layout as desktop, with the
  strip and the eval chart under the move list. Phones keep the Eval tab as it is today. The
  move-info strip sits at the bottom of the move list card and shows on the Moves tab only (not
  on Maia, FlawChess or Stats), on every layout including phones (amended the same day). Default, overridable: the strip shows 3 lines from `lg` and 1
  line below it (foldables, tablets), following the "switch at `lg`" rule; check at 933x617 and
  816x528 in UAT and raise to more lines if the move list keeps enough rows.
- **D2 Column widths** (owner, adjust after seeing it): board limited by height; right panel
  min 360px, max about 560px; the pair centred, surplus width to the margins. Replaces 3fr:2fr.
- **D3 Strip header** (owner): keep the current card header with the on/off toggle and
  "Stockfish 18, depth N" for now, since it is the only place to turn Stockfish off; may be
  dropped later. Reserve the lines' height (`engineLinesMinHeightPx`) so the panel doesn't jump.
- **D4 Eval chart** (owner): about 140px fixed in the Moves tab; absent in free play and on an
  unanalyzed game (the move list takes the space); the "Analyzing" state while analysis runs.
- **D5 Tags chips** (owner): Missed/Allowed/Context chips in the Stats tab under the Accuracy
  table. Accepted loss: chip hover no longer highlights eval-chart markers.
- **ELO slider** (default, existing behaviour): stays in both the Maia and FlawChess tabs, as on
  mid today.

Set aside:
- **Keep 3 columns only on very tall screens**: few users have them, and all the complexity stays.
- **Keep the dense layout and tune heights**: already tried in Phase 161; the content doesn't fit
  at 1080p.

Accepted losses: the Maia and FlawChess surfaces are one click away instead of always visible
(less discovery of the differentiators); chip hover no longer highlights eval-chart markers
(already true on mid and mobile); the move-info strip and Explain button only show on the Moves
tab.

## Open Questions

None blocking promotion. Exact sizes (panel min/max, chart height, strip line count below `lg`)
get tuned after the owner sees the implementation.

## Constraints

- Height-fitted board must not resize between moves: reserve slots that appear and disappear
  (Explain bar, bubble lines), per `frontend/CLAUDE.md`.
- Tab switches between Moves and others must not remount the variation tree (cursor loss), as the
  current single `Tabs` tree already guarantees.
- `docs/mobile-foldable-layout.md` checkboxes need updating with the layout change.
- Tab switches are already tracked (`trackFeature('tab-switch')`, `ANALYSIS_TAB_IDS` in
  `lib/analytics.ts`); keep the `eval` id since phones keep that tab (never rename a target).
  Side benefit: desktop sessions will start emitting tab-switch events, the first data on how
  often people open the Maia, FlawChess and Stats surfaces.

## Related

- `.planning/seeds/closed/SEED-088-analysis-page-responsive-layout.md`: Phase 161, the `100dvh`
  lock and height-bound board this builds on.
- Phase 263 / v2.32: the phone, foldable and tablet layouts that introduced the mid two-column tree.
- `frontend/src/pages/Analysis.tsx`, `components/analysis/AnalysisTabs.tsx`,
  `AnalysisBoardStage.tsx`, `AnalysisDesktopCards.tsx`, `AnalysisTagsPanel.tsx`, `ExplainBar.tsx`.
- Screenshots: `temp/analysis-board.png` (desk3col, clipped), `temp/analysis-board-below-1200px.png`.
