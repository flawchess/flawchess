# Phase 268: Desktop boards that fit the screen, with a lichess-style resize grip (SEED-261201-r7k)

Promoted 2026-12-01 from `.planning/seeds/SEED-261201-r7k-desktop-board-fit-and-resize-grip.md`.
The seed holds the motivation, the Umami numbers and the rejected alternatives; this file holds
what is locked and how the phase is judged.

## Goal

On desktop (the `lg` frame), the main boards of Analysis, Openings, Bots, Train solve and every
Blunder check screen fit the screen without page scroll, and mouse users get a grip in the
board's bottom-right corner to pick their own size, remembered per page. Coordinates move to the
lichess layout on every board so the grip has the h1 corner to itself.

## Locked decisions

From the seed (owner, 2026-12-01):

- **D-01** Pages: Analysis, Openings desktop, Bots, Train solve, every Blunder check screen. Not
  the mini boards (library game cards, flaw cards, puzzle cards, the bot bubble).
- **D-02** One stored size per page, in px of board width, not a global zoom. Clamped to the
  screen fit every time it is applied (a size set on a large monitor shrinks on a laptop and
  comes back on the monitor). No per-screen key.
- **D-03** Stored in localStorage (per device, guests included, no backend); every read and
  write in try/catch, falling back to the default.
- **D-04** Coordinates move to the lichess layout on every board that uses `ChessBoard`: rank
  numbers at the top-right of the right-hand file, file letters at the bottom-left of the bottom
  rank (relative to the viewer, so flipped boards mirror it). The grip takes the pointer before a
  piece drag can start; the rest of h1 still drags pieces.
- **D-05** Mouse-only grip: shown for `(hover: hover) and (pointer: fine)`. Touch devices,
  tablets and the Fold8 never see it.
- **D-06** Analysis: a smaller board widens the right panel. The panel's 560px cap grows by what
  the user takes off the default board.
- **D-07** Openings desktop gets a height fit and a minimum width for the tab content, so a larger
  board never pushes the content off screen.
- **D-08** SEED-261129-q3s stays open as the phone-portrait counterpart and should reuse the
  stored-size model built here.
- The ceiling of the grip range is the screen fit: the board never grows into page scroll.
- Defaults: live resize while dragging (requestAnimationFrame), double-click on the grip resets
  to the page default, one `trackFeature` event per completed drag or reset (bounded values),
  no keyboard control in the first version, pointer capture so the drag survives leaving the
  board.

Resolved while promoting (Claude, 2026-12-01, overridable):

- **D-09 The grip and the stored size apply in the desktop frame (`lg` and up) only.** D-05 says
  "at any window width", the seed's Constraints say the phone and foldable layouts are not
  touched. The phone-frame layouts (stacked boards, the `trainside` band) have their own sizing
  and are SEED-261129-q3s's ground, so a mouse user with a window under 1024px wide gets no grip.
  D-05's pointer query still decides inside the desktop frame (an iPad in landscape at 1180px is
  `lg` but coarse, so no grip there).
- **D-10 Default ceiling 880px** for Openings, Bots, Train and Blunder check (board width; the
  eval-bar column comes on top where a page has one). Analysis keeps its 960px. To be confirmed
  or changed in browser UAT at 2560x1440 (the seed's open question). Wider page containers where
  they capped the board below the fit: Bots goes from `max-w-5xl` to `max-w-7xl` on desktop.
- **D-11 Size model.** The grip sets the board width to the pointer's projection on the board's
  diagonal, measured from the board's live top-left corner on every animation frame (centred
  layouts move that corner while the board grows, so the loop runs until the size settles). The
  value stored on release is the board's rendered width, so a drag past what the width allows
  stores what the user sees.
- **D-12 Coordinates are drawn by FlawChess, not react-chessboard.** The library only draws rank
  numbers inside the first file's squares, so it cannot put them on the right edge. Its
  notation is switched off and `ChessBoard` draws a pointer-transparent coordinate layer with
  the same font (13px, weight 600, the opposite square's color).
- **D-13 Wheel over the grip.** The grip stops pointer and mouse events from reaching the board
  (no piece drag, no square click). A wheel turn over the 20px grip still steps moves like the
  rest of the board; that is not a drag the grip starts.

## Deferred

- Keyboard resizing of the board.
- The grip below `lg` (SEED-261129-q3s covers phone portrait).
- Whether the grip earns its keep: read the `option-change` / `board-size` events a few weeks
  after the release.

## Acceptance criteria

| # | Outcome | Evidence |
|---|---|---|
| AC-1 | Bots, Train solve, Blunder check and Openings desktop size the board to the screen height (default ceiling D-10) instead of 600/400px, with no page scroll and no horizontal overflow at 1536x864 | browser UAT, measured board widths and scroll heights |
| AC-2 | At 2560x1440 every page's default board stays at its ceiling with no page scroll | browser UAT |
| AC-3 | The grip renders only in the desktop frame with a fine hovering pointer, and only on the five pages | unit tests (`ChessBoard` grip prop, `useBoardResize`) + browser |
| AC-4 | Dragging the grip resizes the board live, clamped between the page floor and the screen fit; release stores the size per page; a reload restores it; double-click resets to the default | unit tests + browser UAT |
| AC-5 | A stored size larger than the current screen fit shows at the fit; a stored size never drops the board under the floor | unit tests (`resolveBoardPx`) + browser at two window sizes |
| AC-6 | Analysis: a smaller board widens the right panel past 560px by the width taken off | browser UAT |
| AC-7 | Openings desktop: the board column fits the height; the tab content keeps its minimum width | browser UAT |
| AC-8 | Coordinates in the lichess layout on every `ChessBoard`, both orientations | unit test + browser screenshot |
| AC-9 | A pointer down on the grip never starts a piece drag or a square click | unit test + browser UAT |
| AC-10 | One `option-change` / `board-size` event per completed drag or reset, with a bounded value and the page | unit test |
| AC-11 | localStorage failures (throwing accessor, garbage value) fall back to the default | unit test |
| AC-12 | Phone and foldable layouts unchanged at 375x647 and 933x617 (no grip, same board sizes) | browser UAT |
| AC-13 | Pre-merge gate green | gate output |
