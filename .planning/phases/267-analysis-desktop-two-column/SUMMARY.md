# Phase 267 summary: two-column + tabs layout for /analysis on desktop

Built 2026-11-29 from SEED-261129-pi6 on `phase/267-analysis-desktop-two-column`, squash-merged
to `main` 2026-11-29 after three owner UAT rounds, the independent review and the full pre-merge gate.

## What shipped

- One layout from 768px (`frontend/src/pages/Analysis.tsx`): `useAnalysisLayoutMode` returns
  `'mobile' | 'twoColumn'`. Board column (board, player rows, eval bars) | right panel with the
  Stockfish card pinned above Moves | Maia | FlawChess [| Stats] and, from lg, the board controls
  pinned below them. The 3-column tree,
  its invisible player-bar spacers, `DESK3COL_BREAKPOINT_PX`, `SIDE_COLUMN_WIDTH_PX`,
  `DESKTOP_GRID_GAP_PX`, `DESKTOP_GRID_MAX_WIDTH_PX`, `MovesCard`, `DesktopMaiaPanel`, the
  tags-highlight state, `--breakpoint-desk3col`, the `deskshort` variant,
  `BOARD_WIDTH_LOCK_MIN_PX`/`BOARD_HEIGHT_LOCK_MIN_PX`, `EVAL_SLIDER_SLACK_PX` and
  `DESKTOP_BOARD_SIZE_REDUCTION_PX` are gone. The shell unlocks its `100dvh` at `md:` (App.tsx).
- Sizing (`hooks/analysis/useBoardStageSize.ts`, rewritten): the board fits the height left below
  the stage less `<main>`'s bottom padding, from 768px (below lg above the pinned footer, as
  before; from lg above a 16px padding). Width: from lg the row less the panel's 360px minimum,
  below lg 60% of the row as before. Floor 280px, ceiling 960px from lg (540px below). The hook
  also returns `fillHeight`, which sizes the right panel.
- Grid: `${board + 56}px minmax(360px, 560px)` from lg (`minmax(0, 560px)` below), centred.
- Strip (`AnalysisDesktopCards.tsx` `StockfishCard`, `AnalysisTabs.tsx` `pinnedStrip`): mounted
  inside the Tabs root above the TabsList, outside every TabsContent. The lines follow the Stockfish
  lines setting (1 to 5) at every width; the first build capped them at 3 from lg and 1 below
  (D-12), removed in the owner UAT. Rows are compact and `pinned` (`EngineLines.tsx`): one row
  each, clipped instead of scrolling; an expanded line wraps.
- Moves tab (`MovesTab`): card header (from lg), move list, eval chart (64px; 140px from lg until
  the owner UAT), the move-info strip as the card footer. Eval tab only on phones.
- From lg the board controls are pinned at the bottom of the right panel (owner UAT, D-05
  amended); the Stockfish strip has no header, its switch is in Settings (D-09 amended).
- Stats tab: `TagsPanel section="panel"` in the two-column layout (accuracy table and chips);
  phones keep `section="stats"` plus the chips in their Eval tab.
- Move-info strip (`ExplainBar.tsx`): the `placement` prop and its three variants are gone; one
  border-t footer row. Phones get `moveInfo` too (D-16).

## Acceptance criteria

Browser numbers: dev, game 3257944, ply 25 (a flaw, strip showing) unless noted, same-origin
iframes at the listed size. Raw phone numbers: `temp/phase-267/phones-before-after.txt`.

| # | Result | Evidence |
|---|--------|----------|
| AC-1 | pass | `Analysis.test.tsx` "Analysis two-column layout (Phase 267)": "AC-1: board column \| Stockfish strip above …", "AC-1: free play has no Stats tab". Browser 1280x720 and 1920x960: tabs `moves\|human\|flawchess\|stats`, no Eval tab, no `analysis-human-column` |
| AC-2 | pass | 1280x720: page 720/720, board 537, panel 560x591, every tab measured (Stats table + chips fully visible without scrolling, FlawChess tab 436/436, Maia tab fits incl. ELO slider). 1920x960: page 960/960, board 777, panel 560x831. Panels have `overflow-y: auto` for anything taller |
| AC-3 | pass | `Analysis.test.tsx` "AC-3: the strip shows on every tab and keeps its DOM node across tab switches"; `AnalysisTabs.tracking.test.tsx` "keeps the same strip node across tab switches (no remount)". Browser 1280x720: strip 107px and panel 591px at every sample over 1.6s of engine start and 10 forward steps (20 samples) |
| AC-4 | pass | `Analysis.test.tsx` "AC-4: the Moves card holds the move list, then the eval chart, then the move-info strip", "AC-4: free play has no eval chart…", "AC-4: an unanalyzed game has no chart, a pending one shows the Analyzing state in its slot". Browser free play 1280x720: no chart, list 391px (14 rows) |
| AC-5 | pass | `Analysis.test.tsx` "Explain bar placement": strip is the Moves card's last child on phones and in both two-column frames, absent on every other tab, describes a move without lines in all three layouts (D-16) |
| AC-6 | pass | Browser 1280x720, Stats tab: clicking the `hanging-piece` chip moved the board to 13. c4?? and opened the allowed line (screenshot in the session) |
| AC-7 | pass | Browser 1280x720, Maia tab open: the forward button played 14...Nxd6 (board, strip and Maia chart updated), ArrowLeft stepped back (all three updated back) |
| AC-8 | pass | Panel 387 at 1024x700, 560 at 1280x720, 560 at 1920x960, 560 at 2560x1300 (360 at 1024x768, width-bound board 544). Board height-bound at 1280x720, 1920x960, 2560x1300 (ceiling 960). 2560: board column starts 256px from the left edge, panel ends 255px from the right edge. No horizontal overflow at any size. `useBoardStageSize.test.tsx` (D-08 rule, ceiling, floor) and `Analysis.test.tsx` "board size from the measured boxes (D-08)" |
| AC-9 | pass | 933x617: strip 86 (1 line), list 241px = 8.6 rows, chart, footer pinned at 546, page 617/617. 816x528: strip 86, list 152px = 5.4 rows, chart, footer pinned at 457, page 528/528. 1024x768: no scroll, 7.8 rows, strip 107 |
| AC-10 | pass | Before/after at 375x647, 375x553, 475x663, 704x845: Eval tab present, no page scroll, board 273/256/315/460 unchanged, Moves list 118/41/96/133px unchanged, other tabs +57/+57/+53/+53px (the strip) |
| AC-11 | pass | `grep -rn desk3col frontend/src`: only the removal note in `App.tsx`; the D-14 constants are gone; `npm run knip` clean |
| AC-12 | pass | `AnalysisTabs.tracking.test.tsx` "AnalysisTabs two-column tab set (Phase 267)": one `tab-switch` each for human, flawchess, stats, moves; existing eval/human/flawchess cases unchanged; `analytics.ts` untouched |
| AC-13 | pass | Owner UAT on 2026-11-29 in three rounds (laptop and foldable sizes); every adjustment they asked for is recorded under Deviations (D-05, D-09, D-10, D-12, D-17, D-18 amended). The owner asked to close the phase after the third round |

Pre-merge gate after the last code change (c05e9b416), all green: `ruff format` (627 files
unchanged), `ruff check`, `ty check` (app/tests/scripts and analysis/), `check_function_size.py`
(1725 functions, no breaches), `pytest -n auto -x` 7116 passed, 8 skipped; `npm run lint` (0
errors; 4 warnings from a local untracked `coverage/` folder), `npm run build`, `npm test -- --run`
7164 passed in 397 files, `npm run knip` clean.

## Deviations from CONTEXT

- D-12 read as a cap: the strip shows `min(Stockfish lines setting, 3)` from lg and
  `min(setting, 1)` below. At the default setting (2) desktop shows 2 lines, not 3.
  *Amended (owner UAT):* both caps are gone, the strip follows the setting up to 5 at every
  two-column width. At 1280x800 with 5 lines the strip is 145px and the page does not scroll
  (browser check). Maia tab with 5 lines: 340px visible for 447px of content at 933x617, 251px
  at 816x528, so it scrolls there. Owner UAT follow-up: in the Maia and FlawChess tabs the ELO
  slider is a fixed card footer and only the card body scrolls (every layout), and the Maia
  header reads "Human Moves" (was "Maia, Human Move Probability", which wrapped to two lines
  in the foldable-landscape panel). Browser check, slider in view without tab scroll: 933x617
  at 3 and 5 lines, 816x528 Maia and FlawChess at 5 lines, 1280x800, 375x647.
- D-10: the chart is 140px from lg but 64px below lg. At 140px the 816x528 foldable kept one move
  row (AC-9 wants five); 80px still gave 4.6 rows.
- D-09: the strip's lines are the compact single-row kind. The wrapping desktop rows changed the
  strip's height with the line length (117 to 136px in the 360px panel), against AC-3. A collapsed
  line is clipped at the panel edge; the chevron expands it (wrapping, strip grows on that click).
- New, then reverted: from lg the right panel ended 56px above the page bottom
  (`FEEDBACK_BUTTON_CLEARANCE_PX`) for the floating Feedback button. Gone with D-17 (below).
- Below lg the board width budget no longer reserves the eval-chart slider slack (24px), since the
  chart left the board column. Only matters on a phone held sideways (width-driven board).
- Owner UAT (2026-11-29): the board resized from ply 0 to ply 1. Two causes: the move-info strip
  was absent at the root, and the player row grew 4px when the first `%clk` badge appeared. The
  strip now shows "Starting position" at the root (`MoveInfo` kind `start`), and the player
  row's name span carries the badge's padding. Evidence: game 3257946 at 1280x800, 933x617 and
  375x647, board width at plies 0 to 3 was 621/617/617/617 and 465/461/461/461 before, constant
  617 / 461 / 273 after; strip 53px on every ply. Tests: `moveInfo.test.ts` "labels the root",
  `ExplainBar.test.tsx` "labels the root in a button-less info row".
  Follow-up (owner): the strip also stays on during a Jump run (the `fastForwardRunning` gate in
  `resolveMoveInfo` is gone) and names each move as the run passes it. Evidence: a
  MutationObserver over three Jump runs per size logged the strip on every change, 53px, with
  the board at a constant 617 / 461 / 273.

- Owner UAT (2026-11-29), second round:
  - Tactic chips: two long chips on one row ("discovered-attack 3" on both sides) overflowed
    their half-width move cells and gave the move list a horizontal scrollbar. The chips now sit
    on their own line under the row (`VariationTree.tsx` `renderChipLine`): white's group takes
    the white half (wider if a chip needs it), black's group starts at the black column or wraps
    onto its own right-aligned line. Evidence: game 3257942, move 29, at 1280x720 and 1024x700
    both chips on one line under their moves, at 816x528 black's chip wraps; `scrollWidth ===
    clientWidth` at all three.
  - D-05 amended: from lg the board controls are the right panel's pinned footer
    (`AnalysisTabs` `pinnedFooter`, testid `analysis-board-controls`), not under the board. D-10
    amended: chart 64px at every width. D-09 amended: the Stockfish header is gone, the switch is
    in Settings (`SettingsPanel.tsx` `StockfishSwitchRow`). Browser, game 3257942:
    1280x720 board 537 → 579px, move list 167 → 238px (8 rows), page 720/720; 1024x700 board
    517 → 544, list 147 → 218px (7 rows), panel 360; 1920x960 board 777 → 819, list 478px;
    2560x1300 board 960 (ceiling), list 818px; 933x617 and 816x528 keep the phone footer, 10 and
    6 rows, strip 45px (1 line, no header). No page scroll or horizontal overflow at any size. The
    controls keep their node and position across a Maia-tab switch at all four desktop sizes.
    Strip 70px at 1280x720 with Stockfish on and off ("Stockfish is off. Turn it on in
    Settings."). Tests: `Analysis.test.tsx` "AC-1 …" (controls in the panel after the tab list,
    not in the board column), "the board controls show on every tab and keep their DOM node
    across tab switches"; `SettingsPanel.test.tsx` "Stockfish switch". Screenshot:
    `temp/phase-267-uat/controls-in-panel-1280x720.jpg`.
  - D-17: the floating Feedback button is gone (App.tsx, `FeedbackButton.tsx` and its two
    hooks `useScrollDirection`/`useOverlayOpen` deleted). Feedback is a header nav button after
    Analysis (`btn-nav-feedback`) and a More-drawer item after Analysis (`btn-drawer-feedback`),
    both opening `FeedbackModal` and sending Umami `panel-open` / `feedback` (new PanelTarget).
    The analysis panel lost its 56px clearance. Browser: 1280x720 list 238 → 294px (10 rows),
    panel and controls end at 704 (page bottom padding); 1024x700 list 274px (9 rows); 1920x960
    534px; 933x617 unchanged (the clearance was lg-only). Header order on all sizes: ...,
    Analysis, Feedback, Admin, Activity. 375x647 /library: the drawer shows Feedback after
    Analysis; tapping it closed the drawer and opened the modal. The phone analysis page has no
    bottom bar, so its More (⋮) menu got a Feedback item after Settings
    (`analysis-menu-feedback`); at 375x647 it opened the modal and closed the menu.
    `AnalysisMoreMenu.test.tsx` "Feedback opens the feedback modal in place …". No page scroll or horizontal
    overflow. Tests: `App.test.tsx` "NavHeader: Feedback sits right after Analysis …",
    "MobileMoreDrawer: Feedback sits right after Analysis …"; `Analysis.test.tsx` "height-bound:
    … the panel fills the same height". Screenshot: `temp/phase-267-uat/feedback-nav-and-drawer.jpg`.
  - Card widths: the Maia and FlawChess tabs wrapped their card in `px-3` and Stats in `px-2`,
    so those cards were narrower than the Moves card and the board controls. The wrappers lost
    their horizontal padding (`AnalysisTabs.tsx`, both layouts; the phone Moves card had none
    either). Browser at 1355px: move list, board controls, Stockfish strip, Maia card and
    FlawChess card all 544px wide from x=728; game 3257947, Stats tab: both cards 544px from
    x=712, same as the move list.

- Owner UAT (2026-11-29), third round (D-18): foldable portrait left the Maia chart too little
  height. Below lg the Maia and FlawChess cards lost their headers (info icon at the end of the
  ELO row, `maia-human-footer` / `analysis-flawchess-footer`); from lg the headers stay. Maia and
  FlawChess switches added to Settings (`SettingsPanel.tsx` `EngineSwitchRow`, new Maia card).
  The Maia chart height is `clamp(112px, 100cqh - 112px, 320px)` of the card body (a size
  container); both cards fill their tab, so the ELO row sits at the tab's foot on both. The Maia
  slider row got the FlawChess row's padding (owner). Browser, game 3257947 ply 20, Maia tab:
  704x845 panel 194px, chart 112px fully visible (was a 192px chart in a ~100px body under a
  36px header), verdict scrolls below it; 475x663 and 375x647 chart 112px; 933x617 chart 225px,
  816x528 136px, both with chart and verdict fully in view; 1280x720 236px with the header;
  1920x960 320px (ceiling). Chart height constant at 225px over 8 moves at 933x617. No page
  scroll at any size. Tests: `Analysis.test.tsx` "Maia and FlawChess card headers by frame",
  "sends nothing on render or when an engine switch changes in Settings";
  `MaiaHumanPanel.test.tsx` header / headerless / off-notice cases; `SettingsPanel.test.tsx`
  "Maia and FlawChess switches". Seen, not caused here: the chart's "100%" y-axis label is
  clipped by about 10px on HEAD too.
  - Amended (owner): headerless cards reverted on every frame (D-18 amended), Maia title "Human
    Move Probability". Browser, Maia tab: the title is one line with nothing truncated (180px of
    text below lg, 158px from lg) at 816x528, 375x647, 704x845, 933x617, 1024x700 and 1280x720;
    header 41px below lg, 37px from lg; chart 112px at 816x528, 375x647 and 704x845, 184px at
    933x617, 240px at 1024x700, 260px at 1280x720; no page scroll. Tests: `Analysis.test.tsx`
    "keeps both headers with their switches and info icons on the desktop frame / phone frame";
    `MaiaHumanPanel.test.tsx` header with and without the switch. The portrait squeeze moves to
    the splitter seed (SEED-261129-q3s).

## Learned

- `overflow-x: hidden` on one axis turns the other into `auto`: the eval chart's ply tooltip got
  clipped into a scroll box. The slider overhang fits the wrapper padding, so no clip.
- jsdom tests that relied on the 3-column layout showing every card needed the tab opened
  (`openAnalysisTab`); the default test layout is now the desktop frame (`min-width: 1024px`).

## Review

`/code-review` (default level) on `main...phase/267-analysis-desktop-two-column`: no important
finding, five nits.

- Fixed (c05e9b416): `EngineToggleHeader`'s `icon` prop had no caller left after the Stockfish
  header went; prop and stale doc comment removed (render unchanged). `docs/mobile-foldable-layout.md`
  contradicted itself (old "phones keep the flaw-only strip" bullet, stale strip heights and row
  counts); amended and dated.
- Not a defect: an empty eval-chart slot when `evalChartReady` holds but `EvalChartPanel` returns
  null. `evalChartReady` (`Analysis.tsx`) carries the panel's exact guards, and `evalPending`
  needs `gameData`, which game mode only has with a `gameId`. `PlayerBar`'s `py-0.5` on bot-game
  rows: `botPlayerRow.ts` always passes a numeric `clockSeconds`, so the badge is always there and
  the padding changes no height.
- Deferred: feedback from the nav item, the More drawer and the analysis More menu is stored
  with `source = 'floating_button'` (D-17, avoids a `ck_feedback_source` migration).

## Deferred

- `feedback.source` still reads `floating_button` for user-opened feedback (now "user-opened",
  from three entry points that can't be told apart). A new value needs a `ck_feedback_source`
  migration; do it if feedback origin ever matters.
- Board/tabs splitter on the portrait analysis page: SEED-261129-q3s.
- Player names beside the board on short windows, chip
  hover → chart highlight, any further phone change (as in CONTEXT).
- Device check on the Fold8 in landscape (`docs/mobile-foldable-layout.md`).
