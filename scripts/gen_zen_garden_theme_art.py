"""Generate the art of the "Zen Garden" app theme (a temple garden in autumn, and calligraphy).

Everything is procedural: no API key, no third-party pictures. Fixed seeds, so a rerun gives the same
pictures. The scenes are path traced on the graphics card (scripts/theme_shader.py, needs Chrome). Only
the Japanese characters come from outside, from a free brush font (scripts/theme_brush.py, needs the
network). Outputs are committed, because the build has no Python step:

    frontend/src/assets/themes/zen-garden/garden.webp      garden and temple (page backdrop)
    frontend/src/assets/themes/zen-garden/basin.webp       water basin and ladle, lower left corner
    frontend/src/assets/themes/zen-garden/writing.webp     writing table, lower right page corner
    frontend/src/assets/themes/zen-garden/scroll.webp      hanging scroll with calligraphy, on its arm
    frontend/src/assets/themes/zen-garden/post.webp        the post that carries the arm, tileable
    frontend/src/assets/themes/zen-garden/enso.webp        the circle drawn in one breath (dialogs)
    frontend/src/assets/themes/zen-garden/board.webp       the board: stone slabs in raked gravel
    frontend/src/assets/themes/zen-garden/board-mini.webp  the same for mini boards, coarser rake
    frontend/src/assets/themes/zen-garden/washi.webp       tileable handmade paper (panels)
    frontend/src/assets/themes/zen-garden/frame.webp       cedar frame, a border image
    frontend/src/assets/themes/zen-garden/beam.webp        cedar beam under the navigation, tileable
    frontend/src/assets/themes/zen-garden/ink.webp         one brush stroke, a border image (buttons)
    frontend/src/assets/themes/zen-garden/rule.webp        a thin brush stroke (lines, active link)
    frontend/src/assets/themes/zen-garden/pieces/*.svg     clam shell and slate, like Go stones

    uv run python -m scripts.gen_zen_garden_theme_art [garden|corners|scroll|enso|board|paper|wood|ink|pieces ...]
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image, ImageDraw

from scripts.gen_exile_theme_art import (
    _ASSETS,
    _KNIGHT_EYE,
    _SHAPES,
    _TRIM,
    Array,
    _blur,
    _noise,
    _ramp,
    _rgb,
    _save,
    _smooth,
)
from scripts.gen_old_library_theme_art import _grain
from scripts.theme_brush import enso, seal, written
from scripts.theme_shader import picture, render, shader
from scripts.theme_zen_trees import FOREST, NEAR, paint_tree

_THEME_DIR = _ASSETS / "themes" / "zen-garden"
_PIECES_DIR = _THEME_DIR / "pieces"

GARDEN_W, GARDEN_H = 2560, 1600
CORNER_PX = 960
BOARD_PX = 1440
MINI_PX = 480
WASHI_PX = 640

SCROLL_W, SCROLL_H = 420, 1240
# Beside the scroll: room above it for the arm it hangs from, to its right for the post.
SCROLL_DROP, SCROLL_MARGIN, POST_PX = 94, 194, 64
ENSO_PX = 720

# Which part of zen_garden.glsl to draw.
SCENE_BASIN, SCENE_BOARD, SCENE_MINI = 2, 3, 4


# ---------------------------------------------------------------- the garden


def _noise_texture() -> Array:
    """Four tileable noises, from broad (r) to grain (a)."""
    return np.dstack(
        [_noise(1024, beta, seed) for beta, seed in ((3.2, 1), (2.2, 2), (1.4, 3), (0.6, 4))]
    )


def _garden(scene: int, width: int, height: int, samples: int) -> tuple[Array, Array]:
    source = f"#define SCENE {scene}\n" + shader("zen_garden.glsl")
    return picture(render(source, width, height, samples, [_noise_texture()]))


def build_garden() -> None:
    jobs = [
        (row, i) for row, trees in (("near", NEAR), ("forest", FOREST)) for i in range(len(trees))
    ]
    with ProcessPoolExecutor() as pool:
        painted = list(pool.map(paint_tree, jobs))
    near = np.concatenate(painted[: len(NEAR)], axis=1) / 255
    forest = np.concatenate(painted[len(NEAR) :], axis=1) / 255
    textures = [_noise_texture(), near, forest]
    color, _ = picture(render(shader("zen_temple.glsl"), GARDEN_W, GARDEN_H, 48, textures))
    _save(color, _THEME_DIR / "garden.webp", quality=72)


def _save_corner(name: str, color: Array, alpha: Array) -> None:
    """Without the empty rows above and below: the picture stands on the page's lower edge."""
    rows = np.flatnonzero(alpha.max(axis=1) > 0.02)
    cut = slice(rows[0], rows[-1] + 1)
    _save(color[cut], _THEME_DIR / f"{name}.webp", quality=74, alpha=alpha[cut])


def build_corners() -> None:
    _save_corner("basin", *_garden(SCENE_BASIN, CORNER_PX, CORNER_PX, samples=120))
    # Ink in the red channel, the seal in the green one.
    size = 1024
    sheet = np.zeros((size, size, 4))
    sheet[112:912, 112:912, 0] = written("禅", 800, 61, dry=0.7)
    sheet[800:930, 830:960, 1] = seal(130, 5, "心")
    textures = [_noise_texture(), sheet]
    pixels = render(shader("zen_writing.glsl"), CORNER_PX, CORNER_PX, 120, textures)
    _save_corner("writing", *picture(pixels))


# ---------------------------------------------------------------- calligraphy

INK = "#1b1917"
SEAL_RED = "#b5301f"


def _over(color: Array, paint: Array, cover: Array) -> Array:
    return color * (1 - cover[..., None]) + paint * cover[..., None]


def build_scroll() -> None:
    """A hanging scroll: "heijoshin", the calm, everyday mind, on paper mounted on silk."""
    w, h = SCROLL_W, SCROLL_H
    y, x = np.mgrid[0:h, 0:w] + 0.5
    top, bottom, side = 92, h - 58, 34
    grain = _noise(2048, 1.3, 71)[:h, :w] - 0.5
    weave = 0.5 + 0.25 * np.sin(x * np.pi / 1.5) + 0.25 * np.sin(y * np.pi / 1.5)

    # Silk with a woven pattern of waves (seigaiha).
    silk = _ramp(np.clip(0.5 + 0.5 * grain, 0, 1), [(0, "#5c6b55"), (1, "#7b8a6e")])
    tile = 30
    wave = np.zeros((h, w))
    for row in range(-1, h * 2 // tile + 2):
        cy = row * tile / 2
        far = np.hypot((x + (row % 2) * tile / 2) % tile - tile / 2, y - cy - tile / 2)
        inside = (far < tile / 2) & (y < cy + tile / 2)
        lines = np.exp(-((((far / tile * 2) * 3) % 1 - 0.5) ** 2) / 0.03)
        wave = np.where(inside, lines, wave)
    color = _over(silk, _rgb("#c3b27a"), 0.42 * wave)
    alpha = _smooth(side - 0.8, side + 0.8, x) * _smooth(w - side + 0.8, w - side - 0.8, x)
    alpha = alpha * _smooth(top - 0.8, top + 0.8, y) * _smooth(bottom + 0.8, bottom - 0.8, y)

    # Two bands of gold brocade, and the sheet between them.
    left, right, first, last = side + 34, w - side - 34, top + 178, bottom - 128
    in_x = _smooth(left - 0.8, left + 0.8, x) * _smooth(right + 0.8, right - 0.8, x)
    band = in_x * _smooth(first - 24, first - 23, y) * _smooth(last + 24, last + 23, y)
    gold = _ramp(
        np.clip(0.45 + 0.35 * grain + 0.25 * weave, 0, 1), [(0, "#7d6231"), (1, "#c9ab66")]
    )
    color = _over(color, gold, band)
    sheet = in_x * _smooth(first - 0.8, first + 0.8, y) * _smooth(last + 0.8, last - 0.8, y)
    fibers = _grain(2048, 12, 1.8, 73)[:h, :w] - 0.5
    paper = _rgb("#f1e8d3") * (1 + 0.05 * grain + 0.05 * fibers)[..., None]
    color = _over(color, paper, sheet)
    # The two strips that hang from the top.
    for cx in (w * 0.36, w * 0.64):
        strip = (
            _smooth(9, 8, np.abs(x - cx))
            * _smooth(top, top + 1, y)
            * _smooth(first - 28, first - 29, y)
        )
        color = _over(color, gold * 0.92, strip)

    def write(mark: Array, cx: float, cy: float, paint: str, strength: float) -> None:
        nonlocal color
        size = mark.shape[0]
        x0, y0 = int(cx - size / 2), int(cy - size / 2)
        cover = np.zeros((h, w))
        cover[y0 : y0 + size, x0 : x0 + size] = mark
        color = _over(color, _rgb(paint), cover * strength)

    middle, size = (left + right) / 2 + 2, 272
    step = (last - first - 40) / 3
    for i, sign in enumerate("平常心"):
        cy = first + 26 + step * (i + 0.5) - (10 if i == 2 else 0)
        write(written(sign, size, 81 + 7 * i, dry=0.55 + 0.25 * i), middle, cy, INK, 0.95)
    write(seal(46, 91), left + 38, last - 42, SEAL_RED, 0.92)

    # Paper on silk is not quite flat: soft waves of light, and a crease at every seam.
    light = 1 + 0.05 * np.sin(y / h * 21 + 0.6) + 0.10 * _smooth(0.75, 0, x / w) - 0.08
    for seam in (first - 24, first, last, last + 24):
        light = light - 0.16 * np.exp(-(((y - seam - 1.5) / 2.2) ** 2)) * in_x
    color = color * light[..., None]

    # The rods: a thin one above, a thick one below, with turned ends.
    def rod(cy: float, thick: float, reach: float, knob: float) -> None:
        nonlocal color, alpha
        v = (y - cy) / thick
        body = _smooth(reach, reach - 1, np.abs(x - w / 2)) * _smooth(1.04, 0.96, np.abs(v))
        wood = _ramp(_cedar(w, h, 77), CEDAR) * 0.8
        shade = 0.35 + 0.95 * np.sqrt(np.clip(1 - v * v, 0, 1)) * (0.75 - 0.45 * v)
        color, alpha = _over(color, wood * shade[..., None], body), np.maximum(alpha, body)
        for end in (-1, 1) if knob else ():
            u = (x - w / 2 - end * (reach + knob * 0.35)) / knob
            ball = _smooth(1.05, 0.95, np.hypot(u, (y - cy) / (thick * 1.22)))
            glow = 0.55 + 0.6 * np.clip(-0.6 * u - 0.7 * (y - cy) / thick / 1.22, -0.6, 1)
            color, alpha = (
                _over(color, _rgb("#4a1f17") * glow[..., None], ball),
                np.maximum(alpha, ball),
            )

    rod(top, 8, w / 2 - side + 5, 0)
    rod(bottom, 19, w / 2 - side + 6, 15)
    # The cord, up to the hook it hangs from.
    slope = np.abs(x - w / 2) / (w * 0.26)
    cord = np.exp(-(((y - 4 - slope * (top - 10)) / 3.4) ** 4)) * (slope < 1) * (y < top)
    color, alpha = (
        _over(color, _rgb("#6d4a2c") * (0.9 + 0.3 * np.sin((x + y) * 0.9))[..., None], cord),
        np.maximum(alpha, cord),
    )
    _build_post(color, alpha)


def _stick(length: int, across: int, seed: int, light: Array) -> Array:
    """A planed cedar stick that lies along x, `light` across it."""
    return _ramp(_cedar(length, across, seed), CEDAR) * light[:, None, None]


def _build_post(scroll: Array, scroll_alpha: Array) -> None:
    """What the scroll hangs from: a post of the veranda, and an arm with a hook."""
    drop, margin, thick = SCROLL_DROP, SCROLL_MARGIN, POST_PX
    w, h = SCROLL_W + margin, SCROLL_H + drop
    y, x = np.mgrid[0:h, 0:w] + 0.5
    color, alpha = np.zeros((h, w, 3)), np.zeros((h, w))

    def put(paint: Array, cover: Array) -> None:
        nonlocal color, alpha
        color, alpha = _over(color, paint, cover), np.maximum(alpha, cover)

    post_x, hook_x = w - thick, SCROLL_W / 2
    arm_top, arm_h, arm_left = 16, 42, 104
    # The arm, with its lower edge cut round at the free end.
    v = (np.arange(arm_h) + 0.5) / arm_h
    light = 1.18 + 0.75 * np.exp(-v / 0.07) - 0.50 * _smooth(0.80, 1.0, v)
    bar = np.zeros((h, w, 3))
    bar[arm_top : arm_top + arm_h] = _stick(w, arm_h, 85, light)
    cut = np.hypot((x - arm_left - 34) / 34, (y - arm_top) / arm_h)
    end = np.where(x < arm_left + 34, _smooth(1.02, 0.98, cut), 1.0)
    span = (y > arm_top) & (y < arm_top + arm_h) & (x < w)
    # It lies across the post, up to the page's edge, held by a peg; its shadow falls on the post.
    below = y - arm_top - arm_h
    put(
        np.zeros((h, w, 3)),
        0.45 * np.exp(-np.clip(below, 0, None) / 7) * (below > 0) * (x > post_x),
    )
    put(bar, end * span)
    peg = np.hypot(x - post_x - thick / 2, y - arm_top - arm_h / 2)
    put(
        _rgb("#b98d62") * (0.9 + 0.25 * _smooth(7, -7, y - arm_top - arm_h / 2))[..., None],
        _smooth(7.6, 6.6, peg),
    )
    color *= (1 - 0.55 * np.exp(-(((peg - 7.6) / 1.2) ** 2)))[..., None]
    # The iron hook, and the scroll on it.
    iron = _rgb("#2b2826") * (1.5 - 0.6 * _smooth(-4, 4, x - hook_x))[..., None]
    plate = _smooth(11, 10, np.abs(x - hook_x)) * _smooth(4.4, 3.6, np.abs(y - arm_top - arm_h - 3))
    stem = _smooth(2.9, 2.1, np.abs(x - hook_x)) * ((y > arm_top + arm_h) & (y < drop - 12))
    ring_y = drop - 5
    ring = np.hypot(x - hook_x, y - ring_y)
    bend = np.arctan2(y - ring_y, x - hook_x)
    bow = _smooth(2.9, 2.1, np.abs(ring - 9)) * ~((bend > -np.pi) & (bend < -np.pi / 2 - 0.15))
    put(iron, np.clip(plate + stem + bow, 0, 1))
    hung, hung_alpha = np.zeros((h, w, 3)), np.zeros((h, w))
    hung[drop:, :SCROLL_W], hung_alpha[drop:, :SCROLL_W] = scroll, scroll_alpha
    put(hung, hung_alpha)
    # The front of the hook lies over the cord.
    put(iron, bow * (x > hook_x) * (y > ring_y))
    _save(np.clip(color, 0, 1), _THEME_DIR / "scroll.webp", quality=80, alpha=alpha)

    # The post: a peeled log in the sun from the left, tileable from top to bottom.
    u = (np.arange(thick) + 0.5) / thick * 2 - 1
    light = 0.42 + 1.15 * np.clip(0.80 * np.sqrt(1 - u * u) - 0.55 * u, 0, None)
    log = _stick(1024, thick, 89, light).transpose(1, 0, 2)
    _save(np.clip(log, 0, 1), _THEME_DIR / "post.webp", quality=80)


def build_enso() -> None:
    mark = enso(ENSO_PX * 2, 15)
    small = Image.fromarray((mark * 255).astype(np.uint8)).resize(
        (ENSO_PX, ENSO_PX), Image.Resampling.LANCZOS
    )
    alpha = np.asarray(small, dtype=float) / 255
    color = np.ones((ENSO_PX, ENSO_PX, 3)) * _rgb(INK)
    _save(color, _THEME_DIR / "enso.webp", quality=60, alpha=alpha)


def build_board() -> None:
    color, _ = _garden(SCENE_BOARD, BOARD_PX, BOARD_PX, samples=90)
    _save(color, _THEME_DIR / "board.webp", quality=70)
    color, _ = _garden(SCENE_MINI, MINI_PX, MINI_PX, samples=200)
    _save(color, _THEME_DIR / "board-mini.webp", quality=76)


# ---------------------------------------------------------------- paper


def build_washi() -> None:
    """Mulberry paper: long pale fibers and a few brown flecks of bark, tileable."""
    size, over = WASHI_PX, 2
    rng = np.random.default_rng(3)
    layers = []
    for count, low, high in ((300, 40, 190), (46, 8, 34)):
        image = Image.new("L", (size * over, size * over), 0)
        draw = ImageDraw.Draw(image)
        for _ in range(count):
            x, y = rng.uniform(0, size * over, 2)
            angle, length = rng.uniform(0, 2 * np.pi), rng.uniform(low, high) * over
            bend = rng.uniform(-0.03, 0.03)
            points = []
            for _ in range(24):
                points.append((x, y))
                angle += bend + rng.uniform(-0.07, 0.07)
                x += np.cos(angle) * length / 24
                y += np.sin(angle) * length / 24
            tone, thick = int(rng.uniform(70, 255)), int(rng.integers(1, 4))
            for dx in (-size * over, 0, size * over):
                for dy in (-size * over, 0, size * over):
                    draw.line([(px + dx, py + dy) for px, py in points], fill=tone, width=thick)
        small = image.resize((size, size), Image.Resampling.LANCZOS)
        layers.append(np.asarray(small, dtype=float) / 255)
    pale, bark = layers
    # Only light and shade, so the panels keep the background color (and hover) they have.
    cloud = _noise(size, 2.6, 8) - 0.5
    light = np.clip(0.62 * pale + 0.5 * np.clip(cloud, 0, 1), 0, 1)
    dark = np.clip(0.30 * bark, 0, 1)
    color = np.where((light > dark)[..., None], _rgb("#ffffff"), _rgb("#8a6f45"))
    path = _THEME_DIR / "washi.webp"
    path.parent.mkdir(parents=True, exist_ok=True)
    pixels = (np.dstack([color, np.maximum(light, dark)]) * 255).round().astype(np.uint8)
    Image.fromarray(pixels, "RGBA").save(
        path, format="WEBP", quality=40, alpha_quality=40, method=6
    )
    print(f"{path.relative_to(_ASSETS)}  {path.stat().st_size / 1024:.0f} KB")


# ---------------------------------------------------------------- cedar

CEDAR = [(0.0, "#2b1a10"), (0.35, "#4a3020"), (0.65, "#6b4830"), (1.0, "#94694a")]
FRAME_PX, FRAME_EDGE = 480, 24


def _cedar(length: int, across: int, seed: int) -> Array:
    """How light the wood is along a stick: straight grain, as in a split board."""
    size = 1024
    y = np.arange(size)[:, None] * np.ones(size)[None, :]
    warp = (_grain(size, 26, 3.4, seed) - 0.5) * 0.9
    rings = 0.5 + 0.5 * np.sin(2 * np.pi * (y / size * 34 + warp * 5))
    wood = 0.22 + 0.42 * rings**1.4 + 0.45 * (_grain(size, 120, 1.8, seed + 1) - 0.25)
    tiled = np.tile(wood, (1 + across // size, 1 + length // size))
    return np.clip(tiled[:across, :length], 0, 1)


def build_wood() -> None:
    n, t = FRAME_PX, FRAME_EDGE
    rail, stile = _cedar(n, t, 21), _cedar(n, t, 25)
    # A stick is planed round at its edges, lit from above.
    u = (np.arange(t) + 0.5) / t * 2 - 1
    round_ = np.clip(1 - np.abs(u) ** 5, 0, 1)
    relief = (
        0.62 + 0.38 * round_ + 0.34 * np.exp(-((u + 0.72) ** 2) / 0.03) - 0.24 * _smooth(0.4, 1, u)
    )[:, None]
    color, alpha = np.zeros((n, n, 3)), np.zeros((n, n))
    for top in (True, False):
        band = slice(0, t) if top else slice(n - t, n)
        color[band] = _ramp(np.roll(rail, 0 if top else 7, 0), CEDAR) * relief[..., None]
        alpha[band] = 1
    for left in (True, False):
        band = slice(0, t) if left else slice(n - t, n)
        color[:, band] = (
            _ramp(np.roll(stile, 0 if left else 9, 0), CEDAR) * relief[..., None]
        ).transpose(1, 0, 2)
        alpha[:, band] = 1
    # The uprights run through and the rails are let into them: a dark joint, and a peg.
    y, x = np.mgrid[0:n, 0:n] + 0.5
    for cx in (t, n - t):
        joint = np.exp(-(((x - cx) / 1.1) ** 2)) * ((y < t) | (y > n - t))
        color *= (1 - 0.75 * joint)[..., None]
    for cx in (t / 2, n - t / 2):
        for cy in (t / 2, n - t / 2):
            far = np.hypot(x - cx, y - cy)
            peg = _smooth(5.0, 4.0, far)
            face = _rgb("#a87f59") * (0.85 + 0.3 * _smooth(5, -5, y - cy))[..., None]
            color = color * (1 - peg[..., None]) + face * peg[..., None]
            color *= (1 - 0.6 * np.exp(-(((far - 5.2) / 0.9) ** 2)))[..., None]
    _save(np.clip(color, 0, 1), _THEME_DIR / "frame.webp", quality=84, alpha=alpha)

    width, height = 1024, 24
    wood = _cedar(width, height, 31)
    v = (np.arange(height) + 0.5) / height
    shade = 0.80 + 0.55 * np.exp(-v / 0.10) - 0.40 * _smooth(0.55, 1, v)
    _save(_ramp(wood, CEDAR) * shade[:, None, None], _THEME_DIR / "beam.webp", quality=80)


# ---------------------------------------------------------------- ink


def build_ink() -> None:
    """One stroke of a wide brush, from left to right: full where text stands, dry at the end."""
    width, height, cap = 720, 144, 72
    y, x = np.mgrid[0:height, 0:width].astype(float)
    v = y / height
    hairs = _grain(1024, 90, 1.5, 41)[300 : 300 + height, :width]
    edge = _grain(1024, 24, 2.4, 43)
    top, bottom = 0.045 + 0.05 * edge[10, :width], 0.955 - 0.05 * edge[500, :width]
    body = _smooth(-0.012, 0.012, v - top) * _smooth(0.012, -0.012, v - bottom)
    # The brush is set down on the left and lifted on the right, hair by hair.
    ragged = _grain(1024, 0.04, 1.9, 47)[200 : 200 + height, 400][:, None]
    start = _smooth(-3, 3, x - 8 - 26 * ragged - 22 * np.abs(v - 0.5) ** 2 * 4)
    end = width - 8 - cap * 0.72 * _grain(1024, 0.05, 1.3, 53)[200 : 200 + height, 300][:, None]
    lifted = _smooth(3, -3, x - end - 12 * np.sin(v * 9))
    dry = _smooth(0.30, 0.52, hairs + 0.55 * _smooth(width - 20, width - cap * 1.5, x))
    alpha = np.clip(body * start * lifted * dry, 0, 1)
    pooled = 0.10 * _smooth(0.5, 0.9, hairs) + 0.06 * _smooth(0.35, 0.65, v)
    color = _ramp(np.clip(pooled * 5, 0, 1), [(0, "#1d1a18"), (1, "#322d29")])
    _save(color, _THEME_DIR / "ink.webp", quality=80, alpha=_blur(alpha, 0.7))
    _build_rule()


def _build_rule() -> None:
    """A long, thin stroke: pressed at the start, then light, with paper showing through."""
    width, height = 1200, 24
    y, x = np.mgrid[0:height, 0:width].astype(float)
    u = x / width
    sway = _grain(2048, 40, 2.6, 57)[20, :width] - 0.5
    middle = height / 2 + 5 * sway
    press = _grain(2048, 60, 2.2, 59)[40, :width]
    half = (
        3.4 + 3.2 * press + 3.6 * np.exp(-(((u - 0.006) / 0.012) ** 2)) - 1.6 * _smooth(0.75, 1, u)
    )
    body = _smooth(1.6, -0.6, np.abs(y - middle) - half)
    hairs = _grain(2048, 130, 1.3, 61)[100 : 100 + height, :width]
    dry = _smooth(0.24 + 0.24 * u, 0.40 + 0.24 * u, hairs)
    ends = _smooth(0, 5, x - 3 * np.abs(y - 11)) * _smooth(0, 60, width - x - 90 * hairs)
    color = np.ones((height, width, 3)) * _rgb(INK)
    _save(color, _THEME_DIR / "rule.webp", quality=60, alpha=np.clip(body * dry * ends, 0, 1))


# ---------------------------------------------------------------- pieces


def _piece_svg(kind: str, white: bool) -> str:
    """Clam shell with its fine growth lines, or oiled slate; both rounded and softly lit."""
    shapes = "".join(f'<path d="{d}"/>' for d in _SHAPES[kind])
    if white:
        body = [("0", "#ffffff"), (".45", "#fdf8ec"), (".8", "#e9dfc8"), ("1", "#cbbd9f")]
        outline, trim, shade, shine, bounce = "#443a2d", "#a8987a", "#8d7a57", ".50", "#fff6df"
        # Growth lines of the shell.
        lines = "".join(f"M-4 {y}Q22 {y - 9} 49 {y + 1}" for y in range(6, 60, 3))
        grain = f'<path d="{lines}" fill="none" stroke="#d9c9a4" stroke-width=".45" opacity=".55"/>'
    else:
        body = [("0", "#6f7778"), (".3", "#3b4244"), (".75", "#1f2426"), ("1", "#121617")]
        outline, trim, shade, shine, bounce = "#0b0d0e", "#98a3a3", "#000000", ".60", "#7d8a8b"
        # Cleavage of the slate.
        lines = "".join(f"M-4 {y}L49 {y - 14}" for y in range(8, 66, 5))
        grain = f'<path d="{lines}" fill="none" stroke="#8b9596" stroke-width=".35" opacity=".28"/>'
    stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in body)
    knight_eye = (
        f'<path d="{_KNIGHT_EYE}" fill="{outline if white else "#dfe5e2"}"/>' if kind == "N" else ""
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45" width="180" height="180">'
        "<defs>"
        f'<linearGradient id="b" x1=".25" y1="0" x2=".7" y2="1">{stops}</linearGradient>'
        f'<clipPath id="c">{shapes}</clipPath>'
        '<filter id="s" x="-30%" y="-30%" width="170%" height="170%"><feGaussianBlur stdDeviation="1"/></filter>'
        '<filter id="m" x="-5%" y="-5%" width="110%" height="110%">'
        '<feGaussianBlur in="SourceAlpha" stdDeviation="1.7" result="h"/>'
        '<feOffset in="h" dx="-1.4" dy="-1.7" result="o"/>'
        '<feComposite in="SourceAlpha" in2="o" operator="out" result="e"/>'
        f'<feFlood flood-color="{shade}" flood-opacity=".6"/><feComposite in2="e" operator="in" result="shade"/>'
        '<feOffset in="h" dx="1.1" dy="1.3" result="q"/>'
        '<feComposite in="SourceAlpha" in2="q" operator="out" result="l"/>'
        f'<feFlood flood-color="{bounce}" flood-opacity=".7"/><feComposite in2="l" operator="in" result="edge"/>'
        f'<feSpecularLighting in="h" surfaceScale="3.4" specularConstant="{shine}" specularExponent="18" '
        'lighting-color="#fffaf0" result="g"><feDistantLight azimuth="222" elevation="50"/></feSpecularLighting>'
        '<feComposite in="g" in2="SourceAlpha" operator="in" result="gloss"/>'
        '<feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="shade"/><feMergeNode in="edge"/>'
        '<feMergeNode in="gloss"/></feMerge></filter></defs>'
        '<g stroke-linejoin="round" stroke-linecap="round">'
        # The shadow falls like the ones of the stones: away from a light in the upper left.
        f'<g filter="url(#s)" transform="translate(1.5 1.7)" opacity=".48" fill="#2b2418" stroke="#2b2418" stroke-width="1.4">{shapes}</g>'
        f'<g filter="url(#m)"><g fill="url(#b)">{shapes}</g><g clip-path="url(#c)">{grain}</g></g>'
        f'<g fill="none" stroke="{outline}" stroke-width="1.3">{shapes}</g>'
        f'<path d="{_TRIM[kind]}" fill="none" stroke="{trim}" stroke-width="1"/>{knight_eye}'
        "</g></svg>\n"
    )


def build_pieces() -> None:
    _PIECES_DIR.mkdir(parents=True, exist_ok=True)
    for kind in _SHAPES:
        for white in (True, False):
            path = _PIECES_DIR / f"{'w' if white else 'b'}{kind}.svg"
            path.write_text(_piece_svg(kind, white), encoding="utf-8")
    print(f"{_PIECES_DIR.relative_to(_ASSETS)}  {2 * len(_SHAPES)} pieces")


_PARTS: dict[str, Callable[[], None]] = {
    "garden": build_garden,
    "corners": build_corners,
    "scroll": build_scroll,
    "enso": build_enso,
    "board": build_board,
    "paper": build_washi,
    "wood": build_wood,
    "ink": build_ink,
    "pieces": build_pieces,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("parts", nargs="*", help=f"any of: {', '.join(_PARTS)} (default: all)")
    parts = parser.parse_args().parts or list(_PARTS)
    unknown = [part for part in parts if part not in _PARTS]
    if unknown:
        parser.error(f"unknown part: {', '.join(unknown)}")
    for part in parts:
        _PARTS[part]()


if __name__ == "__main__":
    main()
