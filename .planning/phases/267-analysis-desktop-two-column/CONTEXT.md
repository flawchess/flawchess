# Phase 267: Two-column + tabs layout for /analysis on desktop (SEED-261129-pi6)

Promoted 2026-11-29 from `.planning/seeds/closed/SEED-261129-pi6-analysis-desktop-two-column.md`.
The seed holds the motivation, the Umami numbers and the rejected alternatives; this file holds
what is locked and how the phase is judged.

## Goal

From 768px wide up, `/analysis` uses one two-column layout: the board column (board, player
bars, eval bars, board controls) and a right panel with a pinned Stockfish strip above the tabs
**Moves | Maia | FlawChess | Stats**. The 3-column desktop layout (≥1200px) is deleted. Nothing
is clipped and the page does not scroll at 1280x800 and 1920x1080. On phones (<768px) only the
move-info strip moves, into the Moves tab's move list footer, as on every other layout.

## Locked decisions

Owner, 2026-11-29 (explore session):

- **D-01** The two-column + tabs layout replaces the 3-column desktop layout. Reason: on ~78% of
  desktop analysis sessions (screen height ≤1080) the 3-column layout clips the Accuracy table
  and the tags, and it reads as cluttered.
- **D-02** The Stockfish strip is pinned above the tab bar and visible on every tab. Mounted once,
  outside `TabsContent`, so it never remounts on a tab switch. Reason: the blue arrows are always
  on the board; the lines behind them are compared with the FlawChess lines and the Maia chart.
- **D-03** Moves and Eval merge into one **Moves** tab: move list (flexible height), then the eval
  chart. No Eval tab in the two-column layout.
- **D-04** The move-info strip (`ExplainBar`) sits in the move list card footer and shows on the
  Moves tab only, not on Maia, FlawChess or Stats. This applies to every layout, phones included
  (owner, amended 2026-11-29): the phone strip leaves its row above the footer.
- **D-05** Board controls stay under the board in the board column (or in the pinned phone footer
  below `lg`, as today), so moves can be stepped with any tab open.
  *Amended 2026-11-29 (owner UAT):* from `lg` the controls sit at the bottom of the right panel,
  like chess.com, mounted once outside every TabsContent so they never move on a tab switch.
  Below `lg` unchanged (phone footer).
- **D-17** (owner UAT, 2026-11-29) The floating Feedback button is gone on every page. Feedback is
  a nav item right after Analysis (desktop header) and in the More drawer (phones, where it was
  hidden before), and on the phone analysis page, which has no bottom bar, in its More (⋮) menu
  after Settings. The analysis panel drops its 56px clearance and runs to the page's bottom
  padding, giving the move list the space. The panel stays as tall as the screen allows; it is
  NOT shortened to the board column (owner: the move list should use the available space).
  The submission `source` stays `floating_button` (now meaning "user-opened"), since a new value
  needs a `ck_feedback_source` migration.
- **D-18** (owner UAT, 2026-11-29) Below `lg` (phone frame: phones, foldables, tablets) the Maia
  and FlawChess cards have no header; their info icons end the ELO slider row. From `lg` both
  headers stay as they were (switch, title, FlawChess ELO and node count, info icon). The Maia
  and FlawChess on/off switches are also in Settings on every frame (same store and Umami
  events as the header switches). The Maia chart fills the card body's height between 112 and
  320px instead of a fixed 192px, sized from the body (not from what the verdict leaves) so it
  does not change height from move to move. Reason: on the foldable's inner screen in portrait
  the Maia tab had about 100px of body for a 192px chart. Option 2 of that discussion (move list
  beside the board in portrait from 600px) is not pursued unless the 112px chart reads too small
  on the device.
  *Amended 2026-11-29 (owner UAT):* the headerless cards are reverted on every frame. The gain
  was small (37 to 41px) and new users lose the title and the info icon that explain the card.
  Both cards keep their header with the switch and the info icon; the Maia title is now
  "Human Move Probability". Kept from D-18: the Settings switches, the chart that fills the
  body, the Maia slider padding. The vertical squeeze in portrait goes to a user-movable
  board/tabs splitter, captured as SEED-261129-q3s.
- **D-06** Foldables in landscape and tablets (768–1023px, phone frame) get the same layout:
  strip, merged Moves tab with the chart under the move list.
- **D-07** Phones (<768px) otherwise keep their current layout, including the Eval tab (the
  pinned strip doesn't fit there). The only phone change is D-04.
- **D-08** Column widths: the board is limited by height; the right panel is min 360px, max about
  560px; the pair is centred and surplus width goes to the margins. Replaces `grid-cols-[3fr_2fr]`.
  The owner will ask for adjustments after seeing it.
- **D-09** The strip keeps the current Stockfish card header (on/off toggle, "Stockfish 18, depth
  N") for now; it is the only place to turn Stockfish off. It may be dropped in a later change.
  The lines' height is reserved (`engineLinesMinHeightPx`) so the panel does not jump.
  *Amended 2026-11-29 (owner UAT):* the header row is dropped. The Stockfish on/off switch moves
  to the Stockfish card in Settings (every layout; phones had no Stockfish switch before), with
  the same `toggle` / `engine-stockfish` Umami event. The "depth N" label goes with the header.
- **D-10** Eval chart in the Moves tab: about 140px fixed (*amended 2026-11-29, owner UAT:* 64px
  at every width, as already below `lg`, to pay for the controls moving into the panel). Absent in free play and on an
  unanalyzed game (the move list takes the space); the existing "Analyzing" state while analysis
  runs.
- **D-11** Stats tab: the Accuracy table plus the Missed/Allowed/Context chips under it (both
  sections of `AnalysisTagsPanel`, like the Library game card). Accepted loss: hovering a chip no
  longer highlights eval-chart markers.

Defaults settled in the explore session (Claude, overridable):

- **D-12** The strip shows 3 lines from `lg` (1024px) and 1 line below it, following the "switch
  at `lg`" rule. Check at 933x617 and 816x528; raise if the move list keeps enough rows.
  *Amended 2026-11-29 (owner UAT):* no cap at any two-column width; the strip shows the full
  Stockfish lines setting (1-5). The cap of 3 hid lines 4 and 5, and the move list is not short
  of height. The real squeeze on foldable landscape is the Maia tab (chart + verdict + ELO).
- **D-13** The ELO slider stays in both the Maia and the FlawChess tab, as on mid today.
- **D-14** The `desk3col` breakpoint and everything only it uses go: the 3-column tree and its
  invisible player-bar spacers in `Analysis.tsx`, `--breakpoint-desk3col` and the `deskshort`
  lock rule in `index.css` if nothing else needs them, `DESKTOP_GRID_MAX_WIDTH_PX`,
  `SIDE_COLUMN_WIDTH_PX`, `DESK3COL_BREAKPOINT_PX`, the 1200px lock in `useBoardStageSize.ts`
  (`BOARD_WIDTH_LOCK_MIN_PX`), desk3col branches in `App.tsx` and `AnalysisBoardStage.tsx`, and
  `AnalysisDesktopCards.tsx` parts that become unused. Knip must stay clean.
- **D-16** Phones: the strip in the Moves footer shows every move (move, badge, word), as on the
  other layouts, instead of today's flaw-only strip, so all layouts share one placement and the
  reserved footer is never an empty band. The board cap on phones (`analysisTakeoverBoard.ts`,
  `hasExplainBar`) keeps reserving the strip's height, so the Moves tab keeps the same number of
  move rows as today and the other tabs gain that height. Overridable.
- **D-15** The `eval` tab id stays in `ANALYSIS_TAB_IDS` (phones keep the tab); no Umami target
  is renamed. Desktop sessions start emitting `tab-switch` events as a side effect.

## Deferred

- Player names and clocks beside the board on short windows (`docs/mobile-foldable-layout.md`,
  open idea).
- Restoring chip hover → eval-chart highlight across tabs.
- Any phone layout change beyond D-04 and D-16.

## Acceptance criteria

Browser checks run by Claude in same-origin iframes at the listed sizes (`frontend/CLAUDE.md`),
game mode on an analyzed game unless stated, plus free play where noted.

- **AC-1 Structure.** At 1280x800 and 1920x1080 the page shows two columns: board column and a
  right panel with the Stockfish strip above the tabs Moves | Maia | FlawChess | Stats. No Eval
  tab, no `analysis-human-column`. *Vitest render test at desktop width + browser check.*
- **AC-2 Fits.** At 1280x720 and 1920x960 viewports (1280x800 / 1920x1080 screens less browser
  chrome): no page scroll (`scrollHeight === clientHeight`), nothing clipped. Every tab's content
  is fully reachable by its own internal scroll, including the last Accuracy row and the chips.
  *Browser check with measurements.*
- **AC-3 Strip.** The strip shows on every tab, keeps its DOM node across tab switches (no
  remount), and its height does not change between moves or while the engine starts. *Vitest
  (strip testid present and same element on each tab) + browser check of the panel's height over
  10 moves.*
- **AC-4 Moves tab.** Order: move list, eval chart (~140px), move-info strip in the card footer.
  Free play and unanalyzed game: no chart, the list fills the space. Pending analysis: the
  Analyzing state. *Vitest for the three states + browser check.*
- **AC-5 Move-info strip scope.** In every layout, phones included, the strip renders as the move
  list card footer on the Moves tab only; nothing renders above the phone footer any more. On
  phones it describes every move (D-16). *Vitest for both layouts.*
- **AC-6 Stats tab.** Accuracy table and Missed/Allowed/Context chips; clicking a chip steps the
  board to that flaw. *Browser check.*
- **AC-7 Controls with other tabs.** With the Maia tab open, stepping with the board controls (and
  arrow keys) updates the board, the strip and the Maia chart. *Browser check.*
- **AC-8 Widths.** Right panel between 360 and ~560px at 1024x700, 1280x720, 1920x960 and
  2560x1300; board height-bound; at 2560 the pair is centred. No horizontal overflow. *Browser
  measurements.*
- **AC-9 Foldables and tablets.** At 933x617 and 816x528: strip (1 line), merged Moves tab with
  at least 5 visible move rows and the chart, footer pinned as before, no page scroll. At 1024x768
  (tablet landscape, desktop frame) the same with 3 strip lines. *Browser measurements.*
- **AC-10 Phones otherwise unchanged.** At 375x647, 375x553, 475x663 and 704x845: Eval tab
  present, no pinned strip, board size and the Moves tab's visible move rows equal to today, the
  other tabs taller by the strip's height, no page scroll. *Existing tests pass + browser
  screenshots and measurements before/after.*
- **AC-11 Dead code gone.** `grep -rn desk3col frontend/src` finds nothing (or only a comment
  explaining the removal), and the constants in D-14 are gone. *grep + `npm run knip` in the
  pre-merge gate.*
- **AC-12 Analytics.** `tab-switch` still fires for moves, human, flawchess and stats; `eval` stays
  a valid id. *Existing `analytics.test.ts` + a tab-switch test.*
- **AC-13 Owner spot-check.** The owner looks at the layout on their laptop and approves or asks
  for size adjustments (D-08, D-12). *Owner, recorded in SUMMARY.md.*
