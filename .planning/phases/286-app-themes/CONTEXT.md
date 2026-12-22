# Phase 286: App themes (Chess Clock, Pawn of Exile, Old Library)

**Written after the fact, on 2026-12-22, when the work was closed.** The themes were built the
same day on the branch `feat/chess-clock-theme` (13 commits) without a phase folder. At closing
the owner decided to record them as a phase. The decisions below are taken from the commit
messages, the code comments and `frontend/CLAUDE.md`; the criteria were derived from them and from
the changelog, not set before the code. Branch renamed to `phase/286-app-themes`. Frontend, plus
one value in the backend's feature-route list. No migration.

## Goal

The app gets a choice of looks. Classic stays the default and unchanged.

## Decisions

- **D-01 A theme is a set of CSS variables** in `index.css`, selected by `data-theme` on `<html>`
  (`lib/appTheme.ts`). Constants in `theme.ts` that differ between themes are `var(--…)`
  references, so a switch repaints without a React re-render. All themes are dark.
- **D-02 Stored on the device** (`flawchess_settings_theme` in localStorage), so guests keep their
  choice. Not on the account.
- **D-03 No flash of the wrong theme:** `public/theme-boot.js` sets the theme before the first
  paint. A file, because the CSP allows no inline scripts.
- **D-04 Four themes:** Classic, Chess Clock (a playing hall before the round, LCD digits), Pawn of
  Exile (id `exile`; torn parchment over a void) and Old Library (a book page by candlelight).
- **D-05 Pawn of Exile renames the bots for display only** (names, portraits, flavor lines,
  rarity). Stored games keep the registry name.
- **D-06 Art is generated** by `scripts/gen_<theme>_theme_art.py`. A theme's art is downloaded only
  when the theme is used.
- **D-07 No sound sets per theme.** Built and dropped the same day: they added nothing over the
  Classic set.
- **D-08 The red dot leads to the picker:** last feature-route step `themes`, done when the settings
  open, whether or not a theme is picked.
- **D-09 The three new themes are finished novelties.** A new feature gets no version of its own for
  them; which themes to check after a UI change is in `frontend/CLAUDE.md`.
- **D-10 Motion** (void, stars, candle, colon) only with a mouse and without reduced motion.

## Deferred

Nothing planned. No theme on the account (D-02), no light theme.

## Acceptance criteria

1. Settings show four themes; a pick applies at once and survives a reload; an unknown or missing
   stored value gives Classic.
2. Classic looks as before the phase.
3. With Classic active, no art of another theme is downloaded, and none is in the PWA precache.
4. Every theme variable used in `theme.ts` has a value in every theme.
5. Each theme has its own pieces on big and mini boards; Exile arrows are beams in the arrow's own
   color; other themes keep plain arrows.
6. In Pawn of Exile every bot has its own name, portrait and flavor line, and a stored bot game
   keeps the registry name.
7. Pages do not scroll sideways at phone width in any theme.
8. The red dot goes from the settings button (phone: More, then Settings) to the Theme heading, and
   is gone after the settings were opened.
9. A keyboard focus ring and the active-filter ring are visible in every theme. (Added at closing,
   from the review.)
10. Open tabs show one theme, never a mix, and the last choice wins. (Added at closing, from the
    UAT and the review.)
11. The owner approves the looks and the copy.
