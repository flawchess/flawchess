# Phase 286 Summary: App themes

Built and closed on 2026-12-22. Decisions D-01 to D-10 and criteria 1 to 11 in `CONTEXT.md`
(written after the fact, see there), open legs in `UAT.md`. Not deployed.

## What shipped

- **A theme picker** as the first card of the settings: Classic (default), Chess Clock, Pawn of
  Exile, Old Library. Kept on the device (`lib/appTheme.ts`, `public/theme-boot.js`).
- **Three new looks** with their own page, board, pieces, card headers and fonts. Chess Clock shows
  clocks and accuracies in LCD digits. Pawn of Exile draws arrows as beams and opens with a portal.
- **Pawn of Exile bots:** 24 names, portraits and flavor lines, display only
  (`lib/personas/themedPersona.ts`).
- **The red dot** of the feature route ends at the theme picker (step `themes`).
- **Three art generators** in `scripts/`. No table or column, so no data canary.

## Acceptance criteria

Tests are in `frontend/src`. Browser checks ran on 2026-12-22 on the dev app and on production
builds; screenshots and scripts in `temp/286-uat/`.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Four themes, applied at once, survive a reload, bad value gives Classic | met | `SettingsPanel.test.tsx`, `appTheme.test.ts` ("applies the stored theme, and the default for an absent or unknown value", the `theme-boot.js` test). In the app: each theme picked, analysis board reloaded in all three new ones, no console errors. |
| 2 | Classic as before | met for the pages compared | Builds of `main` and the branch, same new guest, 1300x850 and 390x844 (`compare.mjs`, `diff.py`): login identical at both sizes, Train identical on desktop. Remaining differences seen by eye: a randomly picked coach, live engine output, anti-aliasing around the pulsing dot; the settings dialog differs by design. Pages that need games (Opening, Endgame, Library with games) were not compared. |
| 3 | No other theme's art with Classic, none precached | met | With Classic and the settings open, no request for a theme or Exile portrait file. The built `sw.js` lists no theme art. The extended web font stylesheet costs everyone about 1.1 kB compressed (843 to 1,907 bytes); the font files load only when used. |
| 4 | Every theme variable in every theme | met | `appTheme.test.ts` "defines every theme.ts variable in every theme" |
| 5 | Own pieces, beams only in Exile | met | `boardTheme.test.tsx` (piece sets on a mounted board, beam arrows, two-color arrow, square highlight, backdrop); seen on the analysis board in all three |
| 6 | Exile bots, stored name unchanged | met | `themedPersona.test.ts`, including "keep the registry name, whatever the theme"; bots page seen in the app |
| 7 | No sideways scrolling at phone width | met | 375 px wide, 4 themes x 4 pages (Library games, Bots, Train, Endgame stats): overflow 0 in all 16. Settings at 390 px: 0. |
| 8 | The red dot's way to the picker | met | New dev guests, desktop and phone size: settings button or More, then Settings, then the Theme heading, gone after a reload. `ThemesRouteStop.test.tsx`, `featureRoute.test.ts`, `tests/test_feature_route.py` |
| 9 | Focus and filter rings in every theme | met after a fix | `appTheme.test.ts` "keep the focus and filter ring on ..." (4 cases). In a build: 3 px ring on a focused primary button and on an active chip in all four themes. |
| 10 | One theme across tabs, last choice wins | met after a fix | `appTheme.test.ts` "follows a switch made in another tab, in the colors and in React", `themePortal.test.ts`. In the app: four documents open, all follow. |
| 11 | Owner approval of looks and copy | met | Owner, 2026-12-22, asked at closing about the current state: "Already approved". |

`bin/pre_merge_gate.sh`: passed on the final code, no files modified (backend 8,600 passed and 8
skipped, frontend 7,826 passed). The first run was red: two `FlawCard.test.tsx` cases still expected
the highlight style from before the round glow. The tint was right, the expectation was updated.

## Defects found at closing, all fixed

Every fix has a test that was red with the fix reverted.

1. **UAT: two open tabs mixed two themes.** The other tab drew the new theme's pieces, arrows
   (black) and bot names over the old theme's colors, because React read the shared storage and
   `data-theme` was set only in the tab that switched. It now listens to the storage event.
2. **Review (`/code-review medium`): no keyboard focus ring** on primary buttons in the three new
   themes, and
3. **no active-filter ring** on the chips in Pawn of Exile. Same cause: the theme blocks are
   unlayered, so their `box-shadow` replaces Tailwind's rings. The panels had it too (the glow of
   mastered flaw cards), which the review did not list.
4. **Review: a late portal.** Pawn of Exile waits up to 0.9 s for its art, then overwrote whatever
   had been picked since.

The review ran before these fixes; the fixes were checked by tests and in the browser, not by a
second review.

## Deviations

- No CONTEXT before the code (see the note there). Criteria 9 and 10 were added at closing.
- A pick of Pawn of Exile is now tracked when it applies, not when it is tapped.

## Learned

- An unlayered `box-shadow` silently removes Tailwind's rings and shadows. The rule is a comment at
  the head of the theme blocks in `index.css`, and a test covers the four affected selectors.
- `useSyncExternalStore` over localStorage needs a `storage` listener as soon as part of the state
  also lives in the DOM.
