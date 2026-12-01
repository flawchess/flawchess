---
id: SEED-261201-r7k
status: promoted
planted: 2026-12-01
planted_during: explore session, no active phase (owner asked for a lichess/chess.com style board resize handle)
trigger_when: when the owner picks the next frontend phase; no dependency on other work
scope: one medium frontend phase, no backend. Two parts in one phase: (1) desktop boards fit the screen (Openings, Bots, Train, Blunder check), (2) a corner resize grip with a stored size per page, plus the lichess coordinate layout. Browser UAT at a laptop size (about 1536x864) and a large monitor (2560x1440), at the default size and both ends of the grip range.
---

# SEED-261201-r7k: Desktop boards that fit the screen, with a lichess-style resize grip

Promoted 2026-12-01 to Phase 268 (`.planning/phases/268-desktop-board-fit-resize-grip/`).

On desktop, three of the five main boards ignore the space the screen has: Openings is a fixed
400px, Bots and Train stop at 600px even on a 1440p monitor. Let every main board fit the screen
the way Analysis already does, and on top of that give mouse users a grip in the board's
bottom-right corner (as on lichess and chess.com) to pick their own size, remembered per page.

## Why This Matters

- Desktop and laptop are about half the traffic and use the board pages heavily (Umami, last 60
  days, 2026-12-01): Train 898 desktop/laptop sessions, Analysis 529, Openings 396, Bots 262.
- Screen heights (Umami `session.screen`, same window): laptops (1,910 sessions) are 95% at or
  under 1199px tall and 46% under 1000px; desktops (399 sessions) are 88% at 1200px or more. On a
  1080p laptop the page has roughly 900px of height and the Openings board uses 400px of it.
- The fit (part 1) helps every desktop user without any new control. The grip (part 2) serves
  personal preference (a smaller Analysis board for a wider panel, a modest board on a big
  monitor) and matches what lichess and chess.com users expect.
- No user has asked for it: none of the 29 prod `feedback` rows (since 2026-06-14) mention board
  size. The owner chose to build the grip anyway (2026-12-01) and may remove it later.

## What Was Established (2026-12-01, from the code)

| Page | Desktop board today | Sizing code |
|---|---|---|
| Analysis | fills the height, up to 960px (`DESKTOP_BOARD_MAX_PX`), floor 280px | `hooks/analysis/useBoardStageSize.ts` |
| Bots | fits the height, ceiling 600px, floor 240px | `useFitBoardToViewport` in `pages/Bots.tsx` |
| Train solve | fits the height, ceiling 600px, floor 240px | `useFitBoardToViewport` in `components/train/TrainSolveScreen.tsx` |
| Blunder check (drill, solution, better move) | fits the height, `BLUNDER_CHECK_BOARD_MAX_WIDTH_PX` | `useFitBoardToViewport` in `components/train/blunder-check/BlunderCheckStage.tsx` |
| Openings desktop | fixed 400px (`ChessBoard`'s default `maxWidth`), no height fit | `pages/Openings.tsx` (the mobile panel already uses `useFitBoardToViewport`) |

- Analysis' right panel is a grid track `minmax(360px, 560px)` (`Analysis.tsx`, `PANEL_MIN_WIDTH_PX`
  / `PANEL_MAX_WIDTH_PX`), so a smaller board today would only leave empty space.
- Coordinates come from react-chessboard's defaults: file letters at the bottom-right of the
  bottom-row squares, rank numbers at the top-left of the a-file squares. The "h" sits exactly
  where the grip goes. `ChessBoard.tsx` already passes `darkSquareNotationStyle` /
  `lightSquareNotationStyle`; `alphaNotationStyle` / `numericNotationStyle` are the props that
  move them.
- The board wrapper has `border-radius: 0.5rem` and `overflow: hidden`, so the grip sits inside
  the rounded corner, as on lichess.

## The Idea

**Part 1: fit the screen.** Bots, Train solve, Blunder check and Openings desktop size their board
to the largest square that fits without page scroll, like Analysis. Openings desktop gets a real
height fit and a minimum width for its stats panel. The ceilings move from today's 400/600px to a
new large-screen ceiling (see Open Questions). Users who never touch the grip get this as the new
default.

**Part 2: the grip.** Two faint diagonal lines inside the h1 corner (lichess look), brighter on
hover, shown only on devices with a mouse. Dragging sets a preferred board size for that page,
clamped between the page's floor and its screen-fit size from part 1. Effective size =
`min(preferred, screen fit, width available)`, never below the floor.

**Alternatives set aside**
- Grip only, no fit: leaves the 400/600px boards for everyone who never finds the grip, which is
  most users.
- Fit only, no grip: the recommended minimum in the session; the owner chose to include the grip.
- One global zoom percentage (lichess): fits badly when the pages start at 400 to 960px.
- Growing past the screen fit with page scroll (lichess allows it): rejected, it breaks the
  no-scroll layout work on every board page.
- Grip on phones and touch: the h1 corner is a piece square of 32 to 40px there, too small to hit
  and in conflict with piece drags. Phone portrait stays with SEED-261129-q3s.

## Settled Decisions (2026-12-01)

Owner's answers (accepted the recommendations, amended D4, and chose to build part 2 now):

- **D1. Pages:** Analysis, Openings desktop, Bots, Train solve, every Blunder check screen. Not
  the mini boards (library game cards, flaw cards, puzzle cards, the bot bubble).
- **D2. One stored size per page, in px of board width, not a global zoom.** It is clamped to the
  screen fit every time it is applied, so a size set on a large monitor shrinks on a laptop and
  comes back on the monitor. No per-screen key.
- **D3. Stored in localStorage** (per device, guests included, no backend), every read and write
  wrapped in try/catch, falling back to the default.
- **D4. Coordinates move to the lichess layout on every board** (owner amendment): rank numbers to
  the top-right of the h-file squares, file letters to the bottom-left of the first-rank squares.
  The bottom-right corner of h1 is left to the grip. The grip takes the pointer before a piece
  drag can start; the rest of h1 still drags pieces.
- **D5. Mouse-only grip:** shown for `(hover: hover) and (pointer: fine)` at any window width.
  Touch devices, tablets and the Fold8 never see it.
- **D6. Analysis: a smaller board widens the panel.** The panel's 560px cap grows by what the user
  takes off the board.
- **D7. Openings desktop gets a height fit** and a minimum stats-panel width, so a larger board
  never pushes the panel off screen.
- **D8. SEED-261129-q3s stays open** as the phone-portrait counterpart; it should reuse the
  stored-size model built here.
- **The ceiling is the screen fit** (owner, 2026-12-01): the board never grows into page scroll.

Defaults settled in the session (overridable):
- Live resize while dragging, throttled with requestAnimationFrame.
- Double-click on the grip resets to the page default.
- One `trackFeature` event per completed drag (bounded value, such as the page and a size
  bucket), never per pointer move.
- No keyboard control for the grip in the first version.
- Pointer events with pointer capture, so the drag keeps working when the cursor leaves the
  board; the size follows the pointer's distance from the board's top-left corner.

## Open Questions

- **The large-screen ceiling for part 1.** Filling the full height on a 2560x1440 monitor gives
  about a 1,100px board, which may look oversized next to a side panel on Bots and Train. Settle
  in browser UAT at 2560x1440: a ceiling around 800 to 900px, or the full fit. With the grip, a
  user who wants more can drag up to the screen fit.
- **Whether the grip earns its keep.** No usage data exists before it ships. Revisit after a few
  weeks of the `trackFeature` drag event; removing it leaves part 1 intact.

## Constraints

- No page scroll and no horizontal overflow on any board page at the default size and at both
  ends of the grip range.
- The phone and foldable layouts (`docs/mobile-foldable-layout.md`) are not touched: part 1 and
  part 2 apply to the desktop layouts only, except D4's coordinate move, which applies to every
  board.
- The grip must never start a piece drag, an arrow draw (right-drag), or wheel navigation.

## Related

- SEED-261129-q3s (phone-portrait board/tabs splitter): the touch counterpart, reuses this model.
- `.planning/phases/267-analysis-desktop-two-column/CONTEXT.md` D-08 (the panel width rule D6
  changes).
- `frontend/src/components/board/ChessBoard.tsx`, `boardSize.ts`, `hooks/useFitBoardToViewport.ts`,
  `hooks/analysis/useBoardStageSize.ts`.
