"""Path traces the mended rook in 3D: for the homepage, and for the link preview.

    uv run python -m scripts.logo.render homepage     # logo-source/rook-3d.png
    uv run python -m scripts.logo.render close-up     # logo-source/link-preview-close-up.jpg
    uv run python -m scripts.logo.render workbench    # logo-source/link-preview-workbench.jpg

Options: --width, --samples, --out. Next step: `scripts.logo.export` or `scripts.logo.link_preview`.
Needs Chrome and, at full size, a graphics card.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import numpy as np
from PIL import Image

from scripts.logo.draw import MASTERS_DIR
from scripts.theme_knight import knight_field
from scripts.theme_shader import bloom, denoise, render, shader, tonemap

HERE = Path(__file__).parent
DEFAULT_SAMPLES = 256
MIN_SAMPLES_FOR_BLOOM = 24  # below that, the noise would glow
HOMEPAGE_PX = 1024
# The link preview is rendered larger than it is shown, then scaled down: that hides the noise.
CARD_WIDTH, CARD_HEIGHT, CARD_RENDER_WIDTH = 1200, 630, 1440
CARD_JPEG_QUALITY = 92
DENOISE_MARGIN = 8
GRAIN = 0.0035  # a little, against bands in the dark ground


class Look(NamedTuple):
    bloom_threshold: float
    exposure: float
    saturation: float


def _glsl(name: str) -> str:
    return (HERE / name).read_text()


def _defines(values: dict[str, str]) -> str:
    return "\n".join(f"#define {name} {value}" for name, value in values.items())


def _render(source: str, width: int, height: int, samples: int) -> np.ndarray:
    # staunton.glsl reads the knight from the second texture, also when there is none in the scene.
    return render(source, width, height, samples, [np.zeros((1, 1, 4)), knight_field()])


def _to_bytes(color: np.ndarray) -> np.ndarray:
    return (np.clip(color, 0, 1) * 255 + 0.5).astype(np.uint8)


def homepage(width: int, samples: int) -> Image.Image:
    camera = {"CAM_AT": "vec3(0.,0.,.338)", "CAM_Z": "1.05", "SPAN": ".80", "KEY_POWER": "60."}
    rook = [shader("common.glsl"), shader("staunton.glsl"), _glsl("rook.glsl")]
    source = "\n".join([_defines(camera), *rook, _glsl("scene_homepage.glsl")])
    pixels = _render(source, width, width, samples)
    alpha = np.clip(pixels[..., 3], 0, 1)
    light = pixels[..., :3] / np.maximum(alpha, 1e-3)[..., None]
    if samples >= MIN_SAMPLES_FOR_BLOOM:
        light = bloom(denoise(light), 0.9, [(width / 90, 0.06)])
    color = tonemap(light, exposure=1.0, saturation=1.06)
    return Image.fromarray(_to_bytes(np.dstack([color, alpha])), "RGBA")


def _card(source: str, look: Look, width: int, samples: int) -> Image.Image:
    height = round(width * CARD_HEIGHT / CARD_WIDTH)
    pixels = _render(source, width, height, samples)[..., :3]
    m = DENOISE_MARGIN
    light = denoise(np.pad(pixels, ((m, m), (m, m), (0, 0)), mode="edge"))[m:-m, m:-m]
    scale = width / 2560
    light = bloom(light, look.bloom_threshold, [(max(12 * scale, 1), 0.08), (60 * scale, 0.08)])
    color = tonemap(light, exposure=look.exposure, saturation=look.saturation)
    grain = np.random.default_rng(1).normal(0, GRAIN, color.shape[:2])[..., None]
    image = Image.fromarray(_to_bytes(color + grain))
    return image.resize((CARD_WIDTH, CARD_HEIGHT), Image.Resampling.LANCZOS)


def close_up(width: int, samples: int) -> Image.Image:
    camera = {
        "HERO_TURN": ".12",
        "AMBIENT": "1.1",
        "GLOW_AT": "vec2(.4, .0)",
        "GLOW": "vec3(.030, .017, .009)",
        "CAM_AT": "vec3(0, 0, .555)",
        "CAM_FROM": "vec3(-.35, -2.6, .42)",
        "SHIFT": "vec2(-.425, 0)",
        "SPAN": ".45",
        "LENS": ".009",
        "FOCUS": "2.45",
        "FLOOR_COLOR": "vec3(.010, .0075, .006)",
        "FLOOR_GLOSS": ".10",
        "KEY_AT": "vec3(1.1, -3.4, 2.9)",
        "KEY_SOFT": "1.",
        "KEY_POWER": "26.",
    }
    rook = [shader("common.glsl"), shader("staunton.glsl"), _glsl("rook.glsl")]
    source = "\n".join([_defines(camera), *rook, _glsl("scene_close_up.glsl")])
    return _card(source, Look(0.6, 1.0, 1.05), width, samples)


# The workbench is the Classic theme's picture with the rook in place of its pieces.
WORKBENCH_CHANGES = [
    (
        "const float BOARD = 0.",
        _glsl("rook.glsl")
        + "\nconst float LOGO = 16., LOGOROOK = 8.; const vec3 LOGO_AT = vec3(2.22, -1.5, 0); const float LOGO_SIZE = 4.35;\nconst float BOARD = 0.",
    ),
    ("float half_ = kind == KING", "float half_ = kind == LOGOROOK ? .37 : kind == KING"),
    ("(kind == KNIGHT ? .30 : .235)", "(kind == LOGOROOK ? .285 : kind == KNIGHT ? .30 : .235)"),
    (
        "if (k == KING) d = king(p);",
        "if (k == LOGOROOK) d = logoRook(p); else if (k == KING) d = king(p);",
    ),
    (
        "  put(c, p - KING_AT, 2.72, KING, WHITE);\n  put(c, turnZ(p - KNIGHT_AT, 2.72), 3.0, KNIGHT, BLACK);\n  put(c, p - PAWN_AT, 2.5, STUMP, WHITE);\n",
        "  put(c, p - LOGO_AT, LOGO_SIZE, LOGOROOK, LOGO);\n",
    ),
    (
        "  vec3 k = turnZ(p - HEAD_AT, .6); k.xz *= rot(-1.72); put(c, k + vec3(0, 0, .455 * 2.5), 2.5, HEAD, WHITE);\n",
        "",
    ),
    ("DISH_AT = vec3(-2.02, -1.50, 0)", "DISH_AT = vec3(.42, -2.5, 0)"),
    (
        "    else if (m == HANDLE) {",
        "    else if (m == LOGO) metal = rookSkin((p - LOGO_AT) / LOGO_SIZE, n, al, blur, gloss), al *= metal ? vec3(1) : vec3(1.30, 1.13, .90);\n    else if (m == HANDLE) {",
    ),
    ("vec3(1., .80, .58) * 74.", "vec3(1., .80, .58) * 135."),
    ("* .60);", "* .575);"),
    ("o + d * 9.0;", "o + d * 7.6;"),
]


def workbench(width: int, samples: int) -> Image.Image:
    source = shader("menders.glsl")
    for old, new in WORKBENCH_CHANGES:
        if old not in source:
            raise RuntimeError(f"menders.glsl has changed, adapt WORKBENCH_CHANGES: {old}")
        source = source.replace(old, new)
    return _card(source, Look(0.35, 1.18, 1.16), width, samples)


class Scene(NamedTuple):
    draw: Callable[[int, int], Image.Image]
    width: int
    file: str


SCENES = {
    "homepage": Scene(homepage, HOMEPAGE_PX, "rook-3d.png"),
    "close-up": Scene(close_up, CARD_RENDER_WIDTH, "link-preview-close-up.jpg"),
    "workbench": Scene(workbench, CARD_RENDER_WIDTH, "link-preview-workbench.jpg"),
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("scene", choices=SCENES)
    parser.add_argument("--width", type=int, help="of the render, in pixels")
    parser.add_argument("--samples", type=int, default=DEFAULT_SAMPLES)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    scene = SCENES[args.scene]
    image = scene.draw(args.width or scene.width, args.samples)
    out = args.out or MASTERS_DIR / scene.file
    if out.suffix == ".jpg":
        image.save(out, quality=CARD_JPEG_QUALITY, subsampling=0)
    else:
        image.save(out)


if __name__ == "__main__":
    main()
