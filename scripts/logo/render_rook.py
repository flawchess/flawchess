"""Path traces the 3D rook of the homepage, in the wood and gold of the Classic theme.

    uv run python -m scripts.logo.render_rook [--px 1024] [--samples 256] [--out FILE]

Without --out it writes the master, logo-source/rook-3d.png. Next step: `scripts.logo.export`.
Needs Chrome and, for a picture of this size, a graphics card.
"""

from __future__ import annotations

import argparse
from itertools import pairwise
from pathlib import Path

import numpy as np
from PIL import Image

from scripts.logo.draw import MASTERS_DIR
from scripts.theme_knight import knight_field
from scripts.theme_shader import bloom, denoise, render, shader, tonemap

DEFAULT_PX, DEFAULT_SAMPLES = 1024, 256
MIN_SAMPLES_FOR_BLOOM = 24  # below that, the noise would glow

type Knot = tuple[float, float, float]  # x, height, width of the crack

CAMERA = """
#define CAM_AT vec3(0.,0.,.338)
#define CAM_Z 1.05
#define SPAN .80
#define SEAM_W .0105
#define KEY_POWER 60.
"""

# Where the crown broke, from the top down: to the right of it, the piece is gold.
CROWN_BREAK = [(0.012, 0.72), (-0.016, 0.600), (0.030, 0.535), (0.010, 0.47)]
CRACKS: list[list[Knot]] = [
    [(x, z, 1.15) for x, z in CROWN_BREAK],
    [
        (0.010, 0.47, 1.1),
        (0.022, 0.405, 1.05),
        (0.050, 0.330, 1.0),
        (-0.018, 0.250, 1.0),
        (0.036, 0.165, 1.0),
        (0.006, 0.100, 1.0),
        (0.030, 0.045, 0.95),
        (0.012, -0.03, 0.95),
    ],
    [(-0.018, 0.250, 0.75), (-0.070, 0.225, 0.55), (-0.095, 0.175, 0.1)],
    [(0.050, 0.330, 0.6), (0.092, 0.315, 0.1)],
    [(0.036, 0.165, 0.7), (0.110, 0.120, 0.6), (0.170, 0.070, 0.5), (0.215, 0.060, 0.1)],
]


def _cracks_glsl() -> str:
    out = "float cracks(vec2 q) { float d = 9.;\n"
    for crack in CRACKS:
        for a, b in pairwise(crack):
            start, end = (f"vec3({x:.4f}, {z:.4f}, {w:.3f})" for x, z, w in (a, b))
            out += f"d = min(d, crackLine(q, {start}, {end}));\n"
    return out + "return d; }\n"


def _break_glsl() -> str:
    """breakAt(z): the x of the crown's break at a height."""
    out = "float breakAt(float z) {\n"
    for (x0, z0), (x1, z1) in pairwise(CROWN_BREAK):
        fraction = f"clamp(({z0:.4f} - z) / {z0 - z1:.4f}, 0., 1.)"
        out += f"if (z > {z1:.4f}) return mix({x0:.4f}, {x1:.4f}, {fraction});\n"
    return out + f"return {CROWN_BREAK[-1][0]:.4f}; }}\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--px", type=int, default=DEFAULT_PX)
    parser.add_argument("--samples", type=int, default=DEFAULT_SAMPLES)
    parser.add_argument("--out", type=Path, default=MASTERS_DIR / "rook-3d.png")
    args = parser.parse_args()

    scene = Path(__file__).with_name("rook.glsl").read_text()
    source = "\n".join(
        [
            CAMERA,
            shader("common.glsl"),
            shader("staunton.glsl"),
            "float crackLine(vec2 p, vec3 a, vec3 b);\nvec2 shake(vec2 p);",
            _break_glsl(),
            _cracks_glsl(),
            scene,
        ]
    )
    # staunton.glsl reads the knight from the second texture, also when there is none in the scene.
    textures = [np.zeros((1, 1, 4)), knight_field()]
    pixels = render(source, args.px, args.px, args.samples, textures)
    alpha = np.clip(pixels[..., 3], 0, 1)
    light = pixels[..., :3] / np.maximum(alpha, 1e-3)[..., None]
    if args.samples >= MIN_SAMPLES_FOR_BLOOM:
        light = bloom(denoise(light), 0.9, [(args.px / 90, 0.06)])
    rgba = np.dstack([tonemap(light, exposure=1.0, saturation=1.06), alpha]) * 255 + 0.5
    Image.fromarray(rgba.astype(np.uint8), "RGBA").save(args.out)


if __name__ == "__main__":
    main()
