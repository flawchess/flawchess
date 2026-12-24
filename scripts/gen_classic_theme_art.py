"""Generate the page art of the "Classic" app theme (its own board at night, under one lamp, in a room over a city).

Everything is procedural: no network, no API key, no third-party pictures. Fixed seeds, so a rerun
gives the same picture. The scene is path traced on the graphics card (scripts/theme_shader.py,
needs Chrome). The output is committed, because the build has no Python step:

    frontend/src/assets/themes/classic/night-board.webp    page backdrop of the app and the homepage, wide screens
    frontend/src/assets/themes/classic/dust.webp           tileable dust in the lamplight, drifts beside the page

Classic is the default theme, so everyone on a wide screen downloads this: keep it small.

    uv run python -m scripts.gen_classic_theme_art
"""

from __future__ import annotations

import numpy as np

from scripts.gen_exile_theme_art import _ASSETS, _rgb, _save, specks
from scripts.theme_knight import knight_field
from scripts.theme_shader import bloom, denoise, render, shader, tonemap

NIGHT_W, NIGHT_H = 2560, 1600
SAMPLES = 200
WEBP_QUALITY = 60
DUST_PX = 640


def main() -> None:
    build_night()
    build_dust()


def build_night() -> None:
    # The knight is read from the second texture; the first slot is not used here.
    textures = [np.zeros((1, 1, 4)), knight_field()]
    pixels = render(shader("night_board.glsl"), NIGHT_W, NIGHT_H, SAMPLES, textures)
    light = bloom(denoise(pixels[..., :3]), 0.35, [(12, 0.10), (60, 0.10)])
    color = tonemap(light, exposure=1.0, saturation=1.04)
    _save(color, _ASSETS / "themes" / "classic" / "night-board.webp", quality=WEBP_QUALITY)


def build_dust() -> None:
    motes = specks(DUST_PX, 26, 31, radius=(0.7, 1.7), strength=(0.35, 0.95))
    tint = np.broadcast_to(_rgb("#ffdcaa"), (DUST_PX, DUST_PX, 3))
    _save(tint, _ASSETS / "themes" / "classic" / "dust.webp", quality=WEBP_QUALITY, alpha=motes)


if __name__ == "__main__":
    main()
