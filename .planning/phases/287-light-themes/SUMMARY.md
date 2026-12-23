# Phase 287 Summary: Light themes

Built and closed on 2026-12-23. Decisions D-01 to D-09 and criteria 1 to 9 in `CONTEXT.md` (written
after the fact, see there), open legs in `UAT.md`.

## What shipped

- **Frozen Lake and Zen Garden** in the theme picker: page, board, pieces, card headers, fonts and
  corner pictures of their own.
- **Light surfaces in general:** two mode blocks in `index.css` for what depends only on dark or
  light, `-ink` colors for text (`qualityInk()` in `lib/theme.ts`), veils as `--tint`. The rule for
  new UI is in `frontend/CLAUDE.md`.
- **Art generators:** `scripts/gen_frozen_lake_theme_art.py`, `scripts/gen_zen_garden_theme_art.py`
  and their helpers (`theme_shader.py`, `theme_brush.py`, `theme_zen_trees.py`, `theme_shaders/`).
- No table, column or endpoint, so no data canary and no migration.

## Acceptance criteria

Tests are in `frontend/src`. Browser checks ran on 2026-12-23 in headless Chrome on production builds
of the branch and of `main`, with the dev backend.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Six themes, applied at once, survive a reload | met | In the build: six options; Zen Garden and Frozen Lake each picked, applied without a reload, still there after one. `appTheme.test.ts`. |
| 2 | Text at 4.5:1 on panels and header bands | met after fixes | `appTheme.test.ts` "reads at 4.5:1 or better on the panels and header bands of ..." (18 inks and accents per theme). It checks the colors, not that a component uses the ink; the review found the places that did not (below). |
| 3 | Every variable in every theme | met | `appTheme.test.ts` |
| 4 | The four older themes as before | met for the pages compared | Library, Library stats, Train and an analysis game at 1300 px, branch against `main`: 0 to 74 pixels differ on the Library pages, the QR code (it holds the port) on Train, live engine output on the analysis page. Compared before the review fixes; the variables those add have the old values in the dark mode block. |
| 5 | No page art of the light themes with another theme, none precached | met | Built `sw.js`: no theme art. With Classic: only the two small board previews of the picker load, and only with the settings open, as those of the older themes do on `main`. |
| 6 | No sideways scrolling at phone width | met | 375x647, both themes, 6 pages (Library, Bots, Train, Endgames, Library stats, Analysis): none |
| 7 | Focus and filter rings | met | `appTheme.test.ts` "keep the focus and filter ring on ..." covers the rules of all themes |
| 8 | The scroll has a support, no gap at the edge | met | Seen at 1300 and 1920 px, at the top and scrolled, once with a real scrollbar |
| 9 | Owner approval of the looks | met | Owner, 2026-12-23, after the last change to the scroll: "Perfect." The remark was about Zen Garden; Frozen Lake was shown in screenshots and got no objection. |

`bin/pre_merge_gate.sh`: passed on the final code, no code files modified (backend 8,603 passed and 8
skipped, frontend 7,873 passed).

## Defects found at closing, all fixed

From `/code-review medium` (7 findings, all real). Each fix has a test that was red on the old source
(10 failing cases), and the CSS ones were seen in the build.

1. **Five places printed text in a fill color**, 1.4:1 to 2.3:1 on the light panels: the Threat Check
   grade, the flaw trend tooltip, the summaries of an active range filter and of the play style, and
   the amber Train score. A sweep for the same mistake added the colored moves in both move lists and
   the arrow in the Train chips.
2. **The active tab in Zen Garden was a plain black bar.** A layered `!important` utility wins over an
   unlayered `!important` rule, so the override never applied. Its color variable is emptied instead.
3. **Bot cards lost the frame of their style** in both light themes (unlayered panel rule).
4. **Button labels in Zen Garden were pale on pale** until the brush picture had loaded. Plain ink now
   stands behind the label.

The fixes were checked by tests and in the browser, not by a second review.

## Deviations

- No CONTEXT before the code (see the note there).
- The first Zen Garden background, a garden seen from above, was replaced (D-06).

## Learned

- `!important` turns the order of cascade layers around: an unlayered override loses to a Tailwind
  `...!` utility. Change the variable the utility reads.
- A contrast test on variables does not show which components use them. A color for text needs its own
  name (`-ink`), and a search for the fill names in `color:` finds the rest.
- `uvicorn --reload` watches the whole repo: writing a `.py` file into `temp/` during a browser check
  restarts the dev backend, and pages show "Failed to load".

## Deferred

Daylight and Sunday Comics, the two proposals not picked.
