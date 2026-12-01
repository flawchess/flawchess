---
id: SEED-261129-q3s
status: dormant
planted: 2026-11-29
planted_during: Phase 267 owner UAT (analysis two-column layout), after the headerless Maia/FlawChess card trial was reverted
trigger_when: after Phase 267 merges; sooner if the Fold8 device check finds the 112px Maia chart (with the verdict behind a scroll) unusable in portrait
scope: one small frontend phase, no backend. A hook for the stored split, a handle component, one more limit in the phone board cap (`lib/analysisTakeoverBoard.ts`), a feature event, browser UAT at the portrait target sizes plus a Fold8 device leg for the touch drag.
---

# SEED-261129-q3s: A board/tabs splitter on the portrait analysis page

In portrait (the phone takeover below 768px: phones, the Fold8 cover screen and its inner screen)
the board sits on top and the tabs get whatever height is left. That is too little for the Maia
tab, and no fixed split suits everyone: during a game you want the board, during a review you
want the chart. Let the user drag a handle between the board and the tabs: up makes the board
smaller and the tabs taller, down the reverse.

## Why This Matters

- Measured on Phase 267's branch (game 3257947, Maia tab): the tab panel is 194px at 704x845
  (inner screen, portrait), 183px at 375x647, against a Maia card that needs about 340px for its
  header (41px), a 112px chart, the move-quality verdict (about 96px plus padding) and the ELO
  row (52px). Today the chart shows and the verdict scrolls under it.
- Phase 267 UAT tried taking the Maia and FlawChess card headers away below lg. It gained about
  40px and cost new users the title and the info icon that explain the card, so it was reverted
  (CONTEXT D-18, amended). The rest of the page's chrome is already trimmed (no app header,
  the move-info strip moved into the Moves tab).
- Any fixed rule picks a loser. Shrinking the board only on the Maia tab makes the board jump on
  every tab switch, under the user's thumb. Putting the move list beside the board in portrait
  (as Openings does from 600px wide) shrinks the board for everyone and still leaves the Maia tab
  short.

## What Was Established

- The board block's width is capped in CSS by `takeoverBoardBlockMaxWidth`
  (`frontend/src/lib/analysisTakeoverBoard.ts`): `min(92vw, ceiling, max(floor, 100svh - reserve))`
  with a 256px board floor (`TAKEOVER_BOARD_MIN_PX`) and a 460px ceiling. The board is square and
  width-driven, so a user cap is one more term in that `min()`.
- What a splitter can give, by screen: 704x845 board 460px, so up to about 200px for the tabs
  (about 145px is enough for the whole Maia card); 475x663 board 315px, about 60px; 375x647
  board 273px, about 17px. At the 256px floor phones have almost nothing to give; the inner and
  cover screens gain the most.
- The Maia chart already fills its card body (112 to 320px, `MaiaHumanPanel.tsx`
  `FILL_CHART_HEIGHT_CLASS`), so taller tabs show more chart without further work there.
- The landscape and desktop layouts (768px and up) put the panel beside a height-bound board;
  the splitter is not for them.

## The Idea

- A slim handle row between the bottom player row (or the board, in free play) and the tab bar:
  a short pill, about 12px of layout height, with a touch area of at least 44px that reaches into
  the gaps above and below it. `touch-action: none` on the handle so a drag neither scrolls the
  page nor triggers pull-to-refresh. Pointer events, so mouse and touch share one path.
- Dragging sets a user board cap, clamped between the board floor and today's computed cap.
  Live resize while dragging (the board block's `max-width` only, throttled with
  requestAnimationFrame); the board's own size hook follows as it does on a window resize.
- The value persists across visits. Double-tap (or double-click) on the handle resets it.
- One `trackFeature` event per completed drag (an existing verb such as `option-change`, a
  bounded value such as the board size bucket), never per move of the pointer.
- Keyboard: the handle is a focusable separator (`role="separator"`, `aria-orientation`,
  `aria-valuenow`) that arrow keys move in steps.

## Open Decisions (recommendations; settle in the /explore discuss step)

1. **Free drag or snap points?** Recommend free drag, clamped. Snap points (for example full,
   medium, compact) are easier to test but fit the three screen sizes badly: the useful range is
   200px on the inner screen and 17px on a phone.
2. **Stored per screen or once?** Recommend per screen, keyed by a coarse viewport size, so the
   Fold8 cover and inner screens keep their own split and unfolding does not apply the cover
   screen's value to the inner screen. Store the cap as a board size in px, not a percentage.
3. **Lower the board floor for users who drag?** Today's 256px floor protects the default. A
   user who drags may accept a smaller board (for example 200px, 25px squares) to read the Maia
   card on a phone. Recommend keeping 256px first and revisiting after the device check, since
   piece taps get hard below it.
4. **Does the Moves tab keep its row count?** The phone board cap reserves the move-info strip
   so the Moves tab keeps its rows (Phase 267 D-16). With a user cap the tabs only grow, so
   nothing is lost; check that the reserve still applies at the user's smallest board.
5. **Discoverability.** Recommend the visible pill only, no tooltip or coach mark. The default
   split stays today's, so users who never find the handle see no change.
6. **Live resize cost.** Resizing the board while Maia runs on a phone might stutter (see the
   Maia WebGPU / compositor note in memory). Fallback: resize on release with a guide line
   during the drag. Measure on the Fold8 before choosing.

## Constraints

- No layout jump between moves or tab switches: the split changes only while the user drags.
- No page scroll and no horizontal overflow at the portrait targets (375x647, 375x553, 475x663,
  704x845, 416x569, 616x728), at the default split and at both ends of the range.
- Board pages' touch rules (`frontend/CLAUDE.md`, Layout Targets): touch-sized targets below lg,
  check at the usable heights, not DevTools presets.
- The drag must never start a piece drag or a move-list scroll.

## Related

- SEED-261201-r7k (desktop board fit and corner resize grip, 2026-12-01): considered as a
  replacement for this seed and set aside, since its grip is mouse-only and leaves the
  phone-portrait problem open. If it ships first, this splitter should reuse its stored-size
  model (localStorage, size per page in px, clamped to the screen fit) instead of a second one,
  with the splitter bar as the touch grip.
- `.planning/phases/267-analysis-desktop-two-column/CONTEXT.md` D-16, D-18 (amended)
- `frontend/src/lib/analysisTakeoverBoard.ts` (the board cap this extends)
- `docs/mobile-foldable-layout.md`, Analysis section (open item for this seed)
- SEED-261129-pi6 (Phase 267) for the two-column layout this leaves alone
