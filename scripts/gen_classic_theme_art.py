"""Generate the page art of the "Classic" app theme (a workshop where broken chess pieces are mended with gold).

Everything is procedural: no network, no API key, no third-party pictures. Fixed seeds, so a rerun
gives the same picture. The scene is path traced on the graphics card (scripts/theme_shader.py,
needs Chrome). The output is committed, because the build has no Python step:

    frontend/src/assets/themes/classic/menders.webp    page backdrop of the app and the homepage, wide screens
    frontend/src/assets/themes/classic/menders-hero.webp  the homepage on phones and tablets: the king and the
                                                       knight stand beside its logo
    frontend/src/assets/themes/classic/dust.webp       tileable dust in the lamplight, drifts beside the page

Classic is the default theme, so everyone downloads one of the two pictures: keep them small.

    uv run python -m scripts.gen_classic_theme_art
    uv run python -m scripts.gen_classic_theme_art --hero    only the homepage's picture for phones and tablets

A second page picture is kept as a backup: the board as a landscape of wooden blocks at sunset. Nothing
imports it, so it is not in the build. To use it, name it in index.css and themePortal.ts.

    frontend/src/assets/themes/classic/terraces.webp

    uv run python -m scripts.gen_classic_theme_art --terraces
"""

from __future__ import annotations

import argparse

import numpy as np

from scripts.gen_exile_theme_art import _ASSETS, _rgb, _save, specks
from scripts.theme_knight import knight_field
from scripts.theme_shader import bloom, denoise, render, shader, tonemap

PAGE_W, PAGE_H = 2560, 1600
# 1.5 times the 1024 x 800 CSS pixels it is shown at on a phone (index.css, .home-hero).
HERO_W, HERO_H = 1536, 1200
# Samples per pixel: what each scene needs to be free of grain.
MENDERS_SAMPLES = 110
TERRACES_SAMPLES = 84
# denoise() reads across the picture's edge to the other side: these pixels are cut off again.
MARGIN_PX = 8
WEBP_QUALITY = 60
DUST_PX = 640


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--terraces", action="store_true", help="only the backup picture")
    parser.add_argument(
        "--hero", action="store_true", help="only the homepage's picture for small screens"
    )
    args = parser.parse_args()
    if args.terraces:
        build_page("terraces", TERRACES_SAMPLES)
        return
    build_hero()
    if args.hero:
        return
    build_page("menders", MENDERS_SAMPLES)
    build_dust()


def build_page(scene: str, samples: int) -> None:
    build_picture(shader(f"{scene}.glsl"), scene, PAGE_W, PAGE_H, samples)


def build_hero() -> None:
    source = "#define HERO\n" + shader("menders.glsl")
    build_picture(source, "menders-hero", HERO_W, HERO_H, MENDERS_SAMPLES)


def build_picture(source: str, name: str, width: int, height: int, samples: int) -> None:
    # The knight is read from the second texture; the first slot is not used here.
    textures = [np.zeros((1, 1, 4)), knight_field()]
    pixels = render(source, width, height, samples, textures)
    rim = ((MARGIN_PX, MARGIN_PX), (MARGIN_PX, MARGIN_PX), (0, 0))
    light = denoise(np.pad(pixels[..., :3], rim, mode="edge"))
    light = light[MARGIN_PX:-MARGIN_PX, MARGIN_PX:-MARGIN_PX]
    light = bloom(light, 0.35, [(12, 0.10), (60, 0.10)])
    color = tonemap(light, exposure=1.0, saturation=1.04)
    _save(color, _ASSETS / "themes" / "classic" / f"{name}.webp", quality=WEBP_QUALITY)


def build_dust() -> None:
    motes = specks(DUST_PX, 26, 31, radius=(0.7, 1.7), strength=(0.35, 0.95))
    tint = np.broadcast_to(_rgb("#ffdcaa"), (DUST_PX, DUST_PX, 3))
    _save(tint, _ASSETS / "themes" / "classic" / "dust.webp", quality=WEBP_QUALITY, alpha=motes)


if __name__ == "__main__":
    main()
