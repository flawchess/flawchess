# Phase 268 SUMMARY: Desktop boards that fit the screen, with a resize grip

Branch `phase/268-desktop-board-fit-resize-grip`, 2026-12-01. Squash-merged to `main` the same
day after the owner confirmed the 880px ceiling (D-10) and the grip feel on centred pages.

## What shipped

- **Fit (part 1).** Openings desktop, Bots, Train solve and every Blunder check screen size the
  board to the screen height like Analysis, up to a default 880px board (Analysis keeps 960px).
  Was 400px (Openings) and 600px (Bots, Train, Blunder check). Openings desktop got a real height
  fit (`pages/openings/useOpeningsDesktopBoardSize.ts`) and a 480px minimum for the tab content.
  Bots widened from `max-w-5xl` to `max-w-7xl` from `lg`.
- **Grip (part 2).** `components/board/BoardResizeGrip.tsx`: two dark brown diagonal lines
  (`BOARD_RESIZE_GRIP_COLOR`) in the board's corner, and on hover or while dragging a translucent
  orange circle centred on the corner (`BOARD_RESIZE_GRIP_HOVER_BG`, owner request 2026-12-01,
  lichess look; screenshot `temp/268-board-fit/grip-hover-circle.png`). The 32px round hit area is
  centred on the corner, so only its inner quarter lies over h1 (the first draft's faint
  lines were hard to see). Pointer capture, live resize per animation frame, double-click
  resets, release stores. `hooks/useBoardResize.ts` combines a page's screen
  fit with its stored size and hands `ChessBoard` the grip handle (`resize` prop) in the desktop
  frame with a fine hovering pointer (`hooks/useHasFinePointer.ts`). Storage and clamping are pure
  functions in `lib/boardSizePreference.ts` (localStorage `flawchess.boardSize.<page>`, board px).
- **Analysis panel (D-06).** The panel's 560px cap grows by what the grip takes off the default
  board. `useBoardStageSize` now reports the uncapped fit (`boardFitWidth`); the page applies 960px
  or the stored size. This amends Phase 267 D-08's panel rule.
- **Coordinates (D-04, D-12).** `components/board/BoardCoordinates.tsx` draws rank numbers on the
  right edge and file letters along the bottom (viewer-relative) on every `ChessBoard`, at 14px
  (the library's were 13px); the library's notation is off.
- **Analytics.** `option-change` / `board-size`, value = width rounded to 100px or `reset`, plus
  `board` (the page), one per completed drag or double-click.

## Acceptance criteria

| # | Result | Evidence |
|---|---|---|
| AC-1 | Pass | Browser, 1668x910 tab: Openings 593px (was 400, column ends 32px above the bottom), Bots 713 (was 600), Train 689, Blunder check 713, Analysis 801; `scrollHeight == clientHeight`, `scrollWidth == clientWidth` on each. Iframe 1536x730: Analysis 621, Openings 413, Bots 533, Train 509, Blunder check 533, none scroll. |
| AC-2 | Pass | Iframe 2560x1300 (1440p usable height): Bots, Train, Blunder check 880 (ceiling), Analysis 960, no scroll. Openings 656, held by the page width (`max-w-7xl` and the 480px content minimum). Screenshot `temp/268-board-fit/train-2560x1300-default.jpg`. |
| AC-3 | Pass | `useBoardResize.test.tsx` (pass-through below the desktop frame, no grip without a fine pointer), `ChessBoard.coordsGrip.test.tsx` (grip only with a handle); browser: grip on all five pages at desktop sizes, absent at 375x647 and 933x617. |
| AC-4 | Pass | Tests: `useBoardResize.test.tsx` "resizes live, stores on release...", `ChessBoard.coordsGrip.test.tsx` drag tests. Browser on Analysis: drag 801 → 647, stored `647`, reload restores 647, drag far out clamps at the fit 801 with no scroll, double-click resets (storage cleared). Same drag/reset checked on Bots (713 → 518 → reset) and Train (689 → 581 → reset). |
| AC-5 | Pass | `boardSizePreference.test.ts` `resolveBoardPx` cases; `useBoardResize.test.tsx` "restores the stored size on the next mount, clamped to the current fit". |
| AC-6 | Pass | Browser: board 801 → 647, grid `703px minmax(360px, 714px)`, panel rendered 714px (560 + 154). |
| AC-7 | Pass | AC-1/AC-2 Openings rows; Stats → Moves tab switch lands at 593px with no scroll (hidden-column guard in `useFitBoardToViewport`). |
| AC-8 | Pass | `ChessBoard.coordsGrip.test.tsx` BoardCoordinates (positions and colors, both orientations; one label per rank/file); browser zoom of h1 (white) and a8 (Blunder check, black at the bottom). |
| AC-9 | Pass | Test "a press on the grip never selects a square or moves a piece"; browser: grip presses and double-clicks on Analysis left no selected square. |
| AC-10 | Pass | `useBoardResize.test.tsx` checks exactly one `trackFeature('option-change', {target: 'board-size', value: '500', board: 'train'})` per drag and `value: 'reset'` per reset. |
| AC-11 | Pass | `boardSizePreference.test.ts` garbage values and throwing `getItem`/`setItem`. |
| AC-12 | Pass | Iframes 375x647 and 933x617 on Analysis, Openings, Bots, Train, Blunder check: no grip, no horizontal overflow. Board sizes unchanged by construction: below `lg` every page passes its old cap to the fit hook and `useBoardResize` is a pass-through. Only the coordinate layout changes there (D-04). |
| AC-13 | Pass | Backend: `ruff format`, `ruff check --fix`, both `ty` checks, nesting gate and `pytest -n auto -x` all exit 0 (`temp/268-board-fit/backend-gate.log`; no backend files changed). Frontend after the review fixes: `npm run lint` 0 errors, `npm run build` OK, `npm test -- --run` 400 files / 7208 tests pass, `npm run knip` clean. |

## Independent review

`/code-review` on `main...phase/268-desktop-board-fit-resize-grip` found seven issues, all fixed:

1. A release mid-motion stored the size asked for, not the size shown: the drag end now applies
   the size and stores the rendered width one frame later (test "stores what renders even when
   released mid-motion...").
2. `pointercancel` committed the cancel event's coordinates (can be 0,0): a cancel or lost
   capture now keeps the size last shown, or nothing if the board never moved (two tests).
3. Openings desktop never measured its fit while the page was scrolled (the guard exists for
   sticky Train columns): new `measureWhenScrolled` option on `useFitBoardToViewport`, used by
   the non-sticky Openings column. Browser: arriving from a Library page scrolled to 1500px lands
   at a 537px board that fits.
4. A drag could get stuck when capture failed: a move with the button up ends it (test "ends a
   stale drag...").
5. Exact-coordinate click detection let a jittery double-click store sizes: 3px slop
   (`CLICK_SLOP_PX`, test with half-pixel jitter).
6. The 20px grip covered much of h1 on small boards: now 16px.
7. Coordinates at 13px broke the 14px minimum font rule: now 14px.

The six grip tests among these fail with the pre-review `BoardResizeGrip.tsx` restored.

## Deviations from CONTEXT

- None in scope. A bug found in browser UAT and fixed with a regression test: a quick drag
  released before its first animation frame was dropped (the release cancelled the pending
  frame). The release now applies its own position (`BoardResizeGrip.tsx`, test "applies a drag
  released before any frame ran", which fails with the fix reverted).

## Learned

- On a centred layout the board's corner cannot follow the pointer on both axes (horizontally it
  moves at half the width change). The diagonal projection settles between the two: on Bots and
  Train the corner ends about 60 to 70px right of the pointer after a diagonal drag. Left-anchored
  pages (Analysis, Openings) track exactly.
- `left_click_drag` in the Chrome extension releases right after its last move, which is how the
  dropped-drag bug showed up. Its screenshot coordinate frame also changes when the browser's
  viewport changes; recompute the scale from each screenshot before a drag.

## Owner decisions (2026-12-01)

- **D-10 ceiling**: 880px default for Bots, Train, Blunder check and Openings kept, although at
  1440p it leaves about a quarter of the height empty under the Train board (the full fit would be
  about 1,150px). Users who want more drag the grip up to the fit. One constant,
  `DESKTOP_BOARD_DEFAULT_MAX_PX`, if it ever changes.
- **Grip feel on centred pages** (Learned, first point): accepted as is, no vertical-only mode.
- **Openings at 1440p** stays width-bound at 656px by the page's `max-w-7xl`; widening that page
  is out of scope.

## After the review

The hover circle (owner request, commit `fcda2fb67`) came after `/code-review`: the grip's 32px
hit area is now centred on the board corner and sits outside the board's clipped box, so it
reaches 16px past the board's right and bottom edges. Checked at close for page scroll, iframe
1536x730: Analysis (board 621, grip bottom at 730, the viewport edge), Openings 413, Bots 533,
Train solve 509, Blunder check 533, all with `scrollHeight == clientHeight` and
`scrollWidth == clientWidth`. At 2556x1527 Analysis 960, Openings 656, Bots 880, no scroll. The
pre-merge gate was re-run after this commit (`temp/268-board-fit/close-gate.log`).

## Deferred

- Keyboard resizing; the grip below `lg` (SEED-261129-q3s); reading the `board-size` events a few
  weeks after release to decide whether the grip stays.
