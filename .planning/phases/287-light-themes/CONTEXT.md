# Phase 287: Light themes (Frozen Lake, Zen Garden)

**Written after the fact, on 2026-12-23, when the work was closed.** The themes were built on the
branch `feat/light-themes` (from `main` at `ee8c959ba`) without a phase folder; the owner asked for
the phase at closing. The decisions below come from the conversation with the owner, the code
comments and `frontend/CLAUDE.md`; the criteria were derived from them, not set before the code.
Branch renamed to `phase/287-light-themes`. Frontend and art generators only: no backend change, no
migration.

## Goal

The theme picker of Phase 286 had only dark looks. It gets two light ones, on par with Pawn of Exile
and Old Library.

## Decisions

- **D-01 Two themes out of four proposals.** Mockups of four were shown; the owner chose Zen Garden
  and Frozen Lake. Daylight and Sunday Comics are not built.
- **D-02 `<html>` keeps `class="dark"` in every theme.** The light themes switch the `dark:`
  utilities off through the custom variant, so third-party and shadcn styles need no second path.
- **D-03 Mode blocks.** A color that depends only on dark or light has its value in one of two
  blocks after the theme blocks in `index.css`, not in all six themes.
- **D-04 `-ink` colors.** Win, draw, loss, warning, severity and move quality colors keep their fill
  value; used as text they are separate variables that read on the light panels.
- **D-05 Frozen Lake** is a winter morning in the mountains: snow and black ice on the board, snow on
  the panels, icicles under the menu, a lantern and ice chessmen in the corners.
- **D-06 Zen Garden is seen at eye level, with a temple** (owner, 2026-12-23). The first version was
  a garden seen from above; it was replaced.
- **D-07 Calligraphy in Zen Garden** (owner, 2026-12-23): a hanging scroll (平常心, the calm, everyday
  mind), a writing table (禅), an enso behind dialogs, brush lines under card headers and the active
  menu item. The scroll hangs from an arm on a post, not from the menu, because the menu scrolls away.
- **D-08 Art is path traced by our own shaders** in headless Chrome (`scripts/theme_shader.py`), no
  new dependency and no third-party pictures. The one exception: the characters are set in Yuji Boku,
  a brush font under the SIL Open Font License, loaded from Google Fonts while the art is generated.
  The app ships only the pictures.
- **D-09 Corner pictures and the scroll only where the page leaves room** (the rule of the Exile
  globes), so not on phones.

## Deferred

Daylight and Sunday Comics (D-01). No theme on the account (286 D-02).

## Acceptance criteria

1. Settings show six themes; a pick of a light one applies at once and survives a reload.
2. Text in the light themes reads at 4.5:1 or better on panels and header bands.
3. Every theme variable has a value in every theme, directly or through a mode block.
4. The four older themes look as before.
5. With another theme active, no page art of the light themes is downloaded, and none is in the PWA
   precache.
6. Pages do not scroll sideways at phone width in the light themes.
7. Focus and filter rings are visible in the light themes.
8. The scroll has a visible support at every desktop width and scroll position, without a gap at the
   right edge.
9. The owner approves the looks.
