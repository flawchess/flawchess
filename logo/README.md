# Logo files for uploads

The app doesn't use these files. They are for profiles, posts, slides and print.

| File | Use |
|---|---|
| `flawchess-avatar-1024.png` | profile pictures: a full square that survives a circular crop |
| `flawchess-rook-2048.png`, `flawchess-rook-512.png` | the logo alone, transparent |
| `flawchess-wordmark-on-dark.png`, `flawchess-wordmark-on-light.png` | logo and name, transparent, for banners and pages with a dark or a light ground |
| `flawchess-mono-black.png`, `flawchess-mono-white.png` | one color, transparent, for print, stickers and watermarks |

- The link preview (social card, 1200 x 630) is `frontend/public/og-image.jpg`.
- The vector masters are in `frontend/src/assets/logo-source/`, use those for any other size.
- Don't edit the PNGs. `uv run python -m scripts.logo.export` renders them again, together with the app's icons.
