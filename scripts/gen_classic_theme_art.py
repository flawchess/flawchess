"""Generate the page picture of the "Classic" app theme (its own board at night, under one lamp).

Everything is procedural: no network, no API key, no third-party pictures. Fixed seeds, so a rerun
gives the same picture. The scene is path traced on the graphics card (scripts/theme_shader.py,
needs Chrome). The output is committed, because the build has no Python step:

    frontend/src/assets/themes/classic/night-board.webp    page backdrop of the app and the homepage, wide screens

Classic is the default theme, so everyone on a wide screen downloads this: keep it small.

    uv run python -m scripts.gen_classic_theme_art
"""

from __future__ import annotations

import numpy as np

from scripts.gen_exile_theme_art import _ASSETS, _save
from scripts.theme_knight import knight_field
from scripts.theme_shader import render, shader, tonemap

NIGHT_W, NIGHT_H = 2560, 1600
SAMPLES = 160
WEBP_QUALITY = 60


def main() -> None:
    # The knight is read from the second texture; the first slot is not used here.
    textures = [np.zeros((1, 1, 4)), knight_field()]
    pixels = render(shader("night_board.glsl"), NIGHT_W, NIGHT_H, SAMPLES, textures)
    color = tonemap(pixels[..., :3], exposure=1.0, saturation=1.0)
    _save(color, _ASSETS / "themes" / "classic" / "night-board.webp", quality=WEBP_QUALITY)


if __name__ == "__main__":
    main()
