# Logo masters

A rook, mended with gold: the broken corner of its crown is replaced by a gold shard, glued on with a gold seam.
The app bundles `logo-small.svg` as it is. The other shipped files are rendered from these masters, and so are the files for uploads in `logo/` (see its README).

Don't edit the SVG files by hand. The scripts, from the repo root:

- `uv run python -m scripts.logo.draw` draws the SVG masters, byte for byte the same each time.
- `uv run python -m scripts.logo.render homepage` path traces `rook-3d.png`; `close-up` and `workbench` path trace the pictures of the link preview.
- `uv run python -m scripts.logo.link_preview` sets the claim over those pictures. Change the words there.
- `uv run python -m scripts.logo.export` renders all PNG, ICO and WebP files. Another Chrome version can move a few pixels by one level: if the logo didn't change, don't commit those.

| Master | Use | Shipped as |
|---|---|---|
| `logo.svg` | the logo, from about 40 px up | `public/icons/logo-256.png` (login pages), `logo-128.png` (GitHub README), `stories/logo.png` |
| `logo-small.svg` | the logo below that size: flat seam, no fine shadows | the three headers |
| `app-icon.svg` | app icon with rounded corners and a rim | `public/icons/icon-192-v2.png`, `icon-512-v2.png` |
| `app-icon-small.svg` | app icon below about 48 px | |
| `app-icon-bleed.svg` | app icon that fills its square, iOS rounds it | `public/icons/apple-touch-icon-v2.png` |
| `app-icon-maskable.svg` | the same with room for Android's masks | `public/icons/icon-maskable-512-v2.png` |
| `favicon.svg` | upper half of `logo-small.svg` with a thicker outline, for browser tabs | `public/favicon.ico`, `stories/favicon.ico` (16, 32 and 48 px); bump `?v=` in `index.html` with every change |
| `logo-mono.svg` | one color, the crack is cut out | `public/icons/badge-96-v2.png` (notification badge); redrawn without the crack's branch in `components/icons/FlawChessIcon.tsx` (FlawChess Engine) |
| `rook-3d.png` | path traced rook for large pictures | `src/assets/rook-3d.webp` (homepage) |

The link preview (social card, 1200 x 630):

| Card | Picture below the words | Use |
|---|---|---|
| `public/og-image.jpg` | `link-preview-close-up.jpg` | the card in use: a close-up of the rook's crown |
| `og-image-workbench.jpg` | `link-preview-workbench.jpg` | a backup, not in use: the rook on the board of the Classic workshop. To use it, copy it over `public/og-image.jpg` |

The horse, the logo until December 2026, lives on as the style reference of the bot portraits:
`src/assets/personas-source/style-reference-horse.png`, and in high resolution `style-reference-horse-1280.png`.
