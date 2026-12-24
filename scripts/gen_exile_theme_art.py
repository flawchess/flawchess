"""Generate the art of the "Exile" app theme (dark fantasy: a torn parchment floor over a void).

Everything is procedural or derived from the persona masters in the repo: no network, no API
key, and no third-party game assets. Fixed seeds, so a rerun gives the same pictures. Outputs
are committed, because the build has no Python step:

    frontend/src/assets/themes/exile/nave.webp        a ruined nave adrift in the void (page backdrop)
    frontend/src/assets/themes/exile/cosmos.webp      the void (board layer, portal)
    frontend/src/assets/themes/exile/stars.webp       tileable near stars (transparent)
    frontend/src/assets/themes/exile/slab.webp        the floor: torn parchment on the light squares
    frontend/src/assets/themes/exile/*-mist.webp      what swirls in the globes, a round layer that turns
    frontend/src/assets/themes/exile/embers.webp      tileable sparks that rise beside the page
    frontend/src/assets/themes/exile/life|mana.webp   the two globes in the page corners
    frontend/src/assets/themes/exile/board-mini.webp  floor over void in one picture, for mini boards
    frontend/src/assets/themes/exile/plate.webp       9-slice frame of the card headers (item nameplate)
    frontend/src/assets/themes/exile/socket.webp      the ornament at both ends of that nameplate
    frontend/src/assets/themes/exile/pieces/*.svg     bone and obsidian pieces
    frontend/src/assets/personas-exile/*.webp         bot portraits with glowing eyes (192px)

Operator script like gen_persona_avatars.py. After adding a persona or redoing a master, add its
eyes to `_EYES` and rerun. The nave is path traced on the graphics card (scripts/theme_shader.py, about
20 minutes); the rest is numpy:

    uv run python -m scripts.gen_exile_theme_art [nave|cosmos|board|plate|pieces|avatars ...]
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from scripts.theme_shader import bloom, denoise, render, shader, tonemap

_ASSETS = Path(__file__).resolve().parent.parent / "frontend" / "src" / "assets"
_THEME_DIR = _ASSETS / "themes" / "exile"
_PIECES_DIR = _THEME_DIR / "pieces"
_MASTERS_DIR = _ASSETS / "personas-source"
_AVATARS_DIR = _ASSETS / "personas-exile"

NAVE_W, NAVE_H = 2560, 1600
NAVE_SAMPLES = 90
COSMOS_PX = 1400
STARS_PX = 640
EMBERS_PX = 640
GLOBE_PX = 640
MIST_PX = 384
SLAB_PX = 1024
MINI_PX = 480
AVATAR_WORK_PX = 512
# The bot detail dialog shows them at 90 CSS px, so 192 covers a 2x display.
AVATAR_PX = 192
BOARD_SQUARES = 8

Array = np.ndarray


# ---------------------------------------------------------------- helpers


def _rgb(hex_color: str) -> Array:
    value = hex_color.lstrip("#")
    return np.array([int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)])


def _smooth(low: float, high: float, x: Array) -> Array:
    t = np.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def _noise(size: int, beta: float, seed: int) -> Array:
    """Tileable fractal noise in 0..1 (mean 0.5): white noise shaped to a 1/f^beta spectrum."""
    rng = np.random.default_rng(seed)
    freq = np.hypot(np.fft.fftfreq(size)[:, None], np.fft.fftfreq(size)[None, :])
    freq[0, 0] = 1
    spectrum = np.fft.fft2(rng.standard_normal((size, size))) / freq ** (beta / 2)
    spectrum[0, 0] = 0
    field = np.fft.ifft2(spectrum).real
    return np.clip(0.5 + field / (field.std() * 5), 0, 1)


def _sample(field: Array, x: Array, y: Array) -> Array:
    """Bilinear lookup with wrap-around; x and y in pixels."""
    size = field.shape[0]
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    x0, y0 = x0 % size, y0 % size
    x1, y1 = (x0 + 1) % size, (y0 + 1) % size
    top = field[y0, x0] * (1 - fx) + field[y0, x1] * fx
    bottom = field[y1, x0] * (1 - fx) + field[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def _blur(mask: Array, radius: float) -> Array:
    image = Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8), "L")
    return np.asarray(image.filter(ImageFilter.GaussianBlur(radius)), dtype=float) / 255


def _ramp(value: Array, stops: list[tuple[float, str]]) -> Array:
    xs = [position for position, _ in stops]
    colors = np.array([_rgb(color) for _, color in stops])
    return np.stack([np.interp(value, xs, colors[:, c]) for c in range(3)], axis=-1)


def _screen(base: Array, light: Array) -> Array:
    return 1 - (1 - np.clip(base, 0, 1)) * (1 - np.clip(light, 0, 1))


def _save(rgb: Array, path: Path, quality: int, alpha: Array | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    channels = rgb if alpha is None else np.dstack([rgb, alpha])
    mode = "RGB" if alpha is None else "RGBA"
    image = Image.fromarray((np.clip(channels, 0, 1) * 255).round().astype(np.uint8), mode)
    image.save(path, format="WEBP", quality=quality, method=6)
    print(f"{path.relative_to(_ASSETS)}  {path.stat().st_size / 1024:.0f} KB")


def specks(
    size: int, count: int, seed: int, radius: tuple[float, float], strength: tuple[float, float]
) -> Array:
    """Soft round specks on a tile, as coverage in 0..1: the snow and the dust of other themes."""
    rng = np.random.default_rng(seed)
    px, py = np.meshgrid(np.arange(size) + 0.5, np.arange(size) + 0.5)
    cover = np.zeros((size, size))
    for _ in range(count):
        cx, cy = rng.uniform(0, size, 2)
        dx = (px - cx + size / 2) % size - size / 2
        dy = (py - cy + size / 2) % size - size / 2
        sigma = rng.uniform(*radius)
        cover = np.maximum(
            cover, rng.uniform(*strength) * np.exp(-(dx**2 + dy**2) / (2 * sigma**2))
        )
    return cover


# ---------------------------------------------------------------- the nave


def build_nave() -> None:
    light = render(shader("exile_nave.glsl"), NAVE_W, NAVE_H, NAVE_SAMPLES)[..., :3]
    # The fire and the rim of the eclipse bleed into the air.
    light = bloom(denoise(light), 0.9, [(5, 0.10), (26, 0.10), (90, 0.09)])
    _save(tonemap(light, exposure=1.0, saturation=1.08), _THEME_DIR / "nave.webp", quality=66)


# ---------------------------------------------------------------- cosmos


def _stars(size: int, count: int, seed: int, spikes: int, wrap: bool) -> tuple[Array, Array]:
    """Star light as (rgb, intensity). `spikes` of them get a four-point flare."""
    rng = np.random.default_rng(seed)
    light = np.zeros((size, size, 3))
    tints = np.array([_rgb(c) for c in ("#ffffff", "#bcd4ff", "#ffe2b8", "#d9c2ff", "#a8f0ff")])
    for index in range(count):
        cx, cy = rng.uniform(0, size, 2)
        flare = index < spikes
        radius = rng.uniform(1.5, 2.3) if flare else rng.uniform(0.55, 1.15)
        power = 1.0 if flare else rng.uniform(0.25, 0.95) ** 1.4
        reach = 26 if flare else 5
        offsets = np.arange(-reach, reach + 1)
        px, py = int(cx) + offsets, int(cy) + offsets
        dx, dy = (px - cx)[None, :], (py - cy)[:, None]
        glow = np.exp(-(dx**2 + dy**2) / (2 * radius**2))
        if flare:
            arms = np.exp(-np.abs(dx) / 7 - dy**2 / 0.9) + np.exp(-np.abs(dy) / 7 - dx**2 / 0.9)
            glow = glow + 0.7 * arms + 0.16 * np.exp(-(dx**2 + dy**2) / 130)
        if not wrap and (px[0] < 0 or py[0] < 0 or px[-1] >= size or py[-1] >= size):
            continue
        light[np.ix_(py % size, px % size)] += glow[..., None] * power * tints[rng.integers(5)]
    return np.clip(light, 0, 1), np.clip(light.max(axis=-1), 0, 1)


def make_cosmos(size: int = COSMOS_PX) -> Array:
    """The void: almost black teal, small stars, a few deep blue clouds."""
    axis = (np.arange(size) - size / 2) / (size / 2)
    x, y = np.meshgrid(axis, axis)
    px, py = np.meshgrid(np.arange(size), np.arange(size))
    bend = (_noise(size, 3.2, 3) - 0.5) * size * 0.30
    mist = _sample(_noise(size, 3.1, 11), px + bend, py - bend)
    wisps = _sample(_noise(size, 2.5, 23), px - bend, py + bend)

    color = _ramp(
        np.clip((mist - 0.30) * 1.5 + (wisps - 0.5) * 0.35, 0, 1),
        [(0.0, "#03080b"), (0.45, "#081419"), (0.75, "#0f242a"), (1.0, "#1c3b40")],
    )
    # The clouds: (center x, center y, reach, strength). Off center, so most of the board is void.
    for cx, cy, reach, strength in (
        (-0.52, 0.34, 0.40, 1.0),
        (0.40, -0.46, 0.44, 0.9),
        (0.62, 0.52, 0.32, 0.75),
        (-0.36, -0.60, 0.28, 0.65),
        (0.04, 0.02, 0.24, 0.45),
    ):
        far = np.hypot(x - cx, y - cy) / reach
        body = np.exp(-(far**2) * 1.5) * (0.35 + 1.1 * _smooth(0.22, 0.90, wisps))
        glow = 1 - np.exp(-body * strength * 1.3)
        color = _screen(color, glow[..., None] * _rgb("#1a2090") * 0.62)
        heart = _smooth(0.45, 1.0, glow)
        color = _screen(color, heart[..., None] * _rgb("#5a68e8") * 0.26)
    cold = _smooth(0.60, 0.85, wisps) * _smooth(0.45, 0.75, mist)
    color = _screen(color, cold[..., None] * _rgb("#2f7f86") * 0.35)

    far_stars, _ = _stars(size, 2400, 71, 0, wrap=False)
    near_stars, _ = _stars(size, 210, 72, 9, wrap=False)
    color = _screen(color, far_stars * 0.62)
    return _screen(color, near_stars * 0.95)


def build_cosmos() -> None:
    _save(make_cosmos(), _THEME_DIR / "cosmos.webp", quality=72)
    light, intensity = _stars(STARS_PX, 190, 91, 5, wrap=True)
    tint = light / np.maximum(intensity, 1e-3)[..., None]
    _save(tint, _THEME_DIR / "stars.webp", quality=60, alpha=intensity)
    build_embers()
    build_globes()


# ---------------------------------------------------------------- board


def _crumple(size: int, folds: int, seed: int) -> Array:
    """Light on paper that was crushed and flattened again, around 0: flat facets, sharp folds."""
    rng = np.random.default_rng(seed)
    height = np.zeros((size, size))
    for _ in range(folds):
        cx, cy = rng.uniform(0, size, 2)
        reach = size * rng.uniform(0.02, 0.085)
        a = rng.uniform(0, np.pi)
        span = int(reach * 2.6)
        offsets = np.arange(-span, span + 1)
        dx, dy = offsets[None, :], offsets[:, None]
        across = dx * np.cos(a) + dy * np.sin(a)
        along = -dx * np.sin(a) + dy * np.cos(a)
        window = np.exp(-(across**2 + along**2 / 2.2) / (2 * reach**2 / 2.2))
        fold = np.abs(across) * window * rng.choice((-1.0, 1.0)) * rng.uniform(0.35, 1.0)
        height[np.ix_((int(cy) + offsets) % size, (int(cx) + offsets) % size)] += fold
    slope = (np.roll(height, 1, 1) - np.roll(height, -1, 1)) * 0.8 + (
        np.roll(height, 1, 0) - np.roll(height, -1, 0)
    )
    return slope / (slope.std() * 3)


_PARCHMENT = [
    (0.0, "#2b2220"),
    (0.25, "#5d4d45"),
    (0.5, "#94816f"),
    (0.75, "#bba88f"),
    (1.0, "#e6d7ba"),
]
_RUST = [(0.0, "#170b08"), (0.4, "#4a2519"), (0.75, "#7b4530"), (1.0, "#a86f4e")]


def _parchment(size: int, seed: int, folds: int) -> tuple[Array, Array]:
    """(top sheet, the older rust-brown sheet under it), as colors without edges."""
    crumple = _crumple(size, folds, seed)
    fine = _crumple(size, folds * 3, seed + 1)
    broad, grain = _noise(size, 2.7, seed + 2), _noise(size, 1.2, seed + 3)
    tone = 0.58 + (broad - 0.5) * 0.55 + (grain - 0.5) * 0.16 + crumple * 0.30 + fine * 0.12
    top = _ramp(np.clip(tone, 0, 1), _PARCHMENT)
    # Old stains, with the hard rim a dried puddle leaves.
    stain = _noise(size, 2.9, seed + 4)
    top *= (1 - 0.20 * _smooth(0.60, 0.63, stain))[..., None]
    under = _ramp(
        np.clip(0.46 + crumple * 0.20 + (grain - 0.5) * 0.3 + (broad - 0.5) * 0.4, 0, 1), _RUST
    )
    return top, under


def make_slab(size: int = SLAB_PX) -> tuple[Array, Array]:
    """The floor: a torn sheet of parchment on every light square, nothing on the dark ones."""
    cell = size / BOARD_SQUARES
    axis = np.arange(size) + 0.5
    x, y = np.meshgrid(axis, axis)
    col, row = (x // cell).astype(int), (y // cell).astype(int)
    rng = np.random.default_rng(8)
    top, under = _parchment(size, seed=5, folds=950)
    shade = rng.uniform(-0.07, 0.07, (BOARD_SQUARES, BOARD_SQUARES))[row, col]
    top = np.clip(top * (1 + shade[..., None]), 0, 1)

    # A torn edge wanders at two scales: long bites and short fibers.
    bite = (_noise(size, 2.3, 41) - 0.5) * 26 + (_noise(size, 1.5, 43) - 0.5) * 9
    bite_under = (_noise(size, 2.4, 47) - 0.5) * 44 + (_noise(size, 1.5, 49) - 0.5) * 8

    def sheets(grow: float, wander: Array, turn: float, seed: int) -> Array:
        """Signed distance into the nearest sheet, in pixels; negative outside."""
        turns = np.random.default_rng(seed)
        distance = np.full((size, size), -1e3)
        for r in range(BOARD_SQUARES):
            for c in range(BOARD_SQUARES):
                if (r + c) % 2:
                    continue
                a = turns.uniform(-turn, turn)
                dx, dy = x - (c + 0.5) * cell, y - (r + 0.5) * cell
                u = np.abs(dx * np.cos(a) + dy * np.sin(a))
                v = np.abs(-dx * np.sin(a) + dy * np.cos(a))
                distance = np.maximum(distance, cell / 2 + grow - np.maximum(u, v))
        return distance + wander

    sheet_depth = sheets(-3.0, bite, 0.020, 61)
    under_depth = sheets(0.5, bite_under, 0.055, 62)
    sheet, rust = _smooth(-0.6, 0.9, sheet_depth), _smooth(-0.6, 0.9, under_depth)

    # Paper is thin: a pale torn fiber line, then a little shade where the edge curls.
    fiber = sheet * (1 - _smooth(0.6, 3.2, sheet_depth))
    curl = 1 - 0.34 * (1 - _smooth(2.0, 13.0, sheet_depth))
    top = _screen(top * curl[..., None], fiber[..., None] * _rgb("#d9c6a4") * 0.55)
    drop = 1 - 0.55 * _blur(np.roll(sheet, (5, 3), (0, 1)), 4) * (1 - sheet)
    under = under * drop[..., None] * (0.72 + 0.28 * _smooth(0.0, 5.0, under_depth))[..., None]
    color = top * sheet[..., None] + under * (1 - sheet[..., None])
    alpha = np.maximum(sheet, rust)
    shadow = _blur(np.roll(alpha, (7, 4), (0, 1)), 6) * 0.5
    color = np.where((alpha > 0.01)[..., None], color, 0)
    return color, np.maximum(alpha, shadow * (1 - alpha))


def build_embers() -> None:
    """Sparks from the fire bowls, as a tile that rises beside the page."""
    sparks = specks(EMBERS_PX, 30, 12, radius=(0.7, 2.0), strength=(0.45, 1.0))
    tint = np.broadcast_to(_rgb("#ff9a3c"), (EMBERS_PX, EMBERS_PX, 3))
    _save(tint, _THEME_DIR / "embers.webp", quality=60, alpha=sparks)


# The globes: a glass sphere in a ring of rune stones, watched over by a marble horse in gold
# cloth that stands on a crag. Everything but the glass is one height map (in canvas widths,
# x and y from the top left, height toward the viewer), lit once, so edges are as sharp as the
# picture and shadows fall across parts. Geometry of the life globe, bottom left:
_GLOBE_ASPECT = 1.0
_GLOBE_X, _GLOBE_Y = 0.610, 0.600
_GLASS_R, _FRAME_R = 0.300, 0.385
_OPEN = -1.0  # height where there is nothing

# Materials of the height map, and per material: grain, brightness, gloss, sharpness of the gloss.
_MARBLE, _RING, _ROCK, _CLOTH = range(4)
_GRAIN = (0.40, 0.45, 1.00, 0.15)
_BRIGHT = (0.90, 1.00, 0.72, 1.10)
_GLOSS = (0.42, 0.34, 0.12, 0.55)
_SHARP = (22, 30, 14, 20)

_STONE = [
    (0.0, "#020203"),
    (0.2, "#121213"),
    (0.45, "#2f2e2d"),
    (0.7, "#66625d"),
    (0.88, "#aaa39a"),
    (1.0, "#ece4d8"),
]
_GOLD = [
    (0.0, "#060302"),
    (0.22, "#2b1a0b"),
    (0.48, "#6f4c20"),
    (0.72, "#b88a43"),
    (0.9, "#ecc983"),
    (1.0, "#fff2cf"),
]

Point = Sequence[float]


def _soften(field: Array, radius: float) -> Array:
    """Gaussian blur in floating point; `_blur` rounds to 8 bits, which shows up in a height map."""
    fy = np.fft.fftfreq(field.shape[0])[:, None]
    fx = np.fft.rfftfreq(field.shape[1])[None, :]
    kernel = np.exp(-2 * (np.pi * radius) ** 2 * (fx**2 + fy**2))
    return np.fft.irfft2(np.fft.rfft2(field) * kernel, field.shape)


def _curve(points: Sequence[Point], steps: int = 12) -> Array:
    """A smooth (Catmull-Rom) path through the points; every column is interpolated."""
    p = np.array(points, dtype=float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, 1, steps, endpoint=False)[:, None]
    parts = [
        0.5
        * (
            2 * b
            + (c - a) * t
            + (2 * a - 5 * b + 4 * c - d) * t**2
            + (3 * b - a - 3 * c + d) * t**3
        )
        for a, b, c, d in zip(p[:-3], p[1:-2], p[2:-1], p[3:], strict=True)
    ]
    return np.vstack([*parts, p[-2:-1]])


# The horse is a solid: signed distances to simple bodies, blended like clay.


def _join(a: Array, b: Array, blend: float) -> Array:
    """Both bodies, with the crease between them filled over a distance of `blend`."""
    h = np.clip(0.5 + 0.5 * (a - b) / blend, 0, 1)
    return a * (1 - h) + b * h - blend * h * (1 - h)


def _cut(a: Array, tool: Array, blend: float) -> Array:
    return -_join(-a, tool, blend)


def _bone(p: Array, start: Point, end: Point, r0: float, r1: float) -> Array:
    """Distance to a round bar that goes from radius r0 to r1."""
    a = np.array(start, np.float32)
    d = np.array(end, np.float32) - a
    t = np.clip(((p - a) @ d) / float(d @ d), 0, 1)
    gap = p - a - t[:, None] * d
    return np.sqrt((gap * gap).sum(1)) - (r0 + t * (r1 - r0))


def _egg(p: Array, center: Point, radii: Point) -> Array:
    """Distance to an ellipsoid (close enough for blending)."""
    r = np.array(radii, np.float32)
    q = p - np.array(center, np.float32)
    k0 = np.sqrt(((q / r) ** 2).sum(1))
    k1 = np.sqrt(((q / (r * r)) ** 2).sum(1))
    return k0 * (k0 - 1) / np.maximum(k1, 1e-6)


def _head_axes() -> Array:
    """Columns: along the nose, toward the forehead, toward the viewer, in canvas directions."""
    yaw, pitch, roll = np.radians([12, 49, 5])
    lean = np.array(
        [[np.cos(pitch), np.sin(pitch), 0], [np.sin(pitch), -np.cos(pitch), 0], [0, 0, 1]]
    )
    tilt = np.array([[1, 0, 0], [0, np.cos(roll), -np.sin(roll)], [0, np.sin(roll), np.cos(roll)]])
    turn = np.array([[np.cos(yaw), 0, -np.sin(yaw)], [0, 1, 0], [np.sin(yaw), 0, np.cos(yaw)]])
    return (turn @ lean @ tilt).astype(np.float32)


_POLL = np.array([0.172, 0.165, 0.03], np.float32)
_HEAD_SIZE = 0.325
_HEAD_AXES = _head_axes()
_EYE = _POLL + _HEAD_AXES @ np.array([0.315, 0.030, 0.19], np.float32) * _HEAD_SIZE

# The wedge of a horse's head, from the poll (0) to the lips (1): how far it reaches up and down
# there, and half its width. Half as deep as long at the cheek, a quarter at the muzzle.
_HEAD_PROFILE = _curve(
    [
        (-0.070, -0.010, -0.050, 0.020),
        (-0.050, 0.060, -0.110, 0.070),
        (0.000, 0.110, -0.170, 0.115),
        (0.100, 0.145, -0.275, 0.150),
        (0.200, 0.155, -0.335, 0.168),
        (0.300, 0.148, -0.345, 0.170),
        (0.400, 0.130, -0.318, 0.152),
        (0.500, 0.112, -0.272, 0.130),
        (0.600, 0.098, -0.232, 0.112),
        (0.700, 0.088, -0.203, 0.102),
        (0.800, 0.080, -0.192, 0.100),
        (0.880, 0.068, -0.198, 0.102),
        (0.945, 0.040, -0.190, 0.092),
        (0.985, 0.000, -0.160, 0.070),
        (1.005, -0.050, -0.110, 0.025),
    ]
)


def _horse_head(p: Array) -> Array:
    """The head in its own frame: the poll at the origin, the lips at x = 1."""
    m = p.copy()
    m[:, 2] = np.abs(p[:, 2])  # left and right are alike
    # The wedge: at every place along the nose the cross-section is a rounded box.
    at = _HEAD_PROFILE[:, 0]
    up, down, half = (np.interp(m[:, 0], at, _HEAD_PROFILE[:, c]) for c in (1, 2, 3))
    tall = np.maximum((up - down) / 2, 1e-3)
    # The jaw is narrower than the forehead.
    low = np.clip((m[:, 1] - (up + down) / 2) / tall, -1, 0)
    wide = np.maximum(half * (1 + 0.22 * low), 1e-3)
    section = (np.abs(m[:, 1] - (up + down) / 2) / tall) ** 2.5 + (m[:, 2] / wide) ** 2.5
    d = (section**0.4 - 1) * np.minimum(tall, wide)
    beyond = np.maximum(at[0] - m[:, 0], m[:, 0] - at[-1])
    d = np.where(beyond > 0, np.hypot(np.maximum(d, 0), beyond), d)
    # The cheek, a flat plate with a clear edge toward the neck, and the bone in front of it.
    d = _join(d, _egg(m, (0.235, -0.150, 0.110), (0.170, 0.172, 0.072)), 0.015)
    d = _join(d, _bone(m, (0.38, -0.040, 0.150), (0.64, -0.055, 0.092), 0.022, 0.010), 0.030)
    # Hollows: above the eye, along the nose bone, below the cheek bone.
    d = _cut(d, _egg(m, (0.215, 0.085, 0.185), (0.050, 0.030, 0.030)), 0.040)
    d = _cut(d, _bone(m, (0.46, 0.035, 0.160), (0.78, 0.020, 0.125), 0.016, 0.014), 0.040)
    d = _cut(d, _bone(m, (0.47, -0.120, 0.165), (0.74, -0.105, 0.126), 0.024, 0.014), 0.050)
    # Eye: the bulge around it, the socket, the ball, upper lid in two parts, lower lid.
    d = _join(d, _egg(m, (0.310, 0.038, 0.140), (0.080, 0.056, 0.050)), 0.030)
    d = _cut(d, _egg(m, (0.318, 0.028, 0.200), (0.050, 0.028, 0.030)), 0.012)
    d = _join(d, _egg(m, (0.316, 0.028, 0.158), (0.042, 0.030, 0.030)), 0.003)
    d = _join(d, _bone(m, (0.262, 0.030, 0.176), (0.312, 0.060, 0.182), 0.010, 0.011), 0.008)
    d = _join(d, _bone(m, (0.312, 0.060, 0.182), (0.372, 0.026, 0.168), 0.011, 0.007), 0.008)
    d = _join(d, _bone(m, (0.266, 0.024, 0.176), (0.366, 0.008, 0.170), 0.007, 0.006), 0.010)
    # Muzzle: flared nostril, mouth, lower lip and chin.
    d = _join(d, _egg(m, (0.915, 0.000, 0.078), (0.066, 0.052, 0.034)), 0.025)
    d = _cut(d, _bone(m, (0.900, 0.012, 0.118), (0.940, -0.012, 0.112), 0.012, 0.020), 0.010)
    d = _cut(d, _bone(m, (1.02, -0.112, 0.040), (0.90, -0.118, 0.108), 0.009, 0.009), 0.012)
    d = _cut(d, _bone(m, (0.90, -0.118, 0.108), (0.79, -0.098, 0.112), 0.009, 0.006), 0.012)
    d = _join(d, _egg(m, (0.875, -0.185, 0), (0.060, 0.034, 0.055)), 0.025)
    ear = _bone(m, (0.005, 0.110, 0.070), (-0.045, 0.205, 0.085), 0.036, 0.050)
    ear = _join(ear, _bone(m, (-0.045, 0.205, 0.085), (-0.085, 0.350, 0.070), 0.050, 0.008), 0.03)
    ear = _cut(ear, _bone(m, (0.005, 0.165, 0.125), (-0.055, 0.310, 0.105), 0.022, 0.010), 0.012)
    return _join(d, ear, 0.02)


def _horse(p: Array) -> Array:
    head = _horse_head(((p - _POLL) @ _HEAD_AXES) / _HEAD_SIZE) * _HEAD_SIZE
    # Neck: along the crest, along the throat (which starts behind the cheek), the flesh between.
    n = _bone(p, (0.130, 0.180, 0.01), (0.070, 0.27, 0), 0.052, 0.066)
    n = _join(n, _bone(p, (0.070, 0.27, 0), (0.040, 0.43, 0), 0.066, 0.080), 0.05)
    n = _join(n, _bone(p, (0.040, 0.43, 0), (-0.02, 1.05, 0), 0.080, 0.130), 0.06)
    n = _join(n, _bone(p, (0.105, 0.260, 0.01), (0.078, 0.38, 0.01), 0.040, 0.058), 0.04)
    n = _join(n, _bone(p, (0.078, 0.38, 0.01), (0.125, 0.56, 0.02), 0.058, 0.084), 0.06)
    n = _join(n, _bone(p, (0.125, 0.56, 0.02), (0.215, 1.05, 0.02), 0.084, 0.130), 0.06)
    n = _join(n, _bone(p, (0.095, 0.34, 0.040), (0.155, 0.66, 0.110), 0.014, 0.045), 0.06)
    n = _join(n, _bone(p, (0.02, 0.52, 0.06), (0.10, 1.00, 0.06), 0.050, 0.100), 0.07)
    n = _join(n, _bone(p, (0.075, 0.29, 0.020), (0.090, 0.60, 0.060), 0.040, 0.070), 0.07)
    return _join(head, n, 0.012)


def _carve(solid: Callable[[Array], Array], x: Array, y: Array) -> Array:
    """Height map of a solid: walk in from the front until its surface is reached."""
    near, far, touch = 0.30, -0.25, 0.00012
    p = np.stack([x.ravel(), y.ravel(), np.full(x.size, near)], 1).astype(np.float32)
    height = np.full(x.size, _OPEN)
    walking = np.arange(x.size)
    while walking.size:
        distance = solid(p[walking])
        hit = distance < touch
        height[walking[hit]] = p[walking[hit], 2]
        walking = walking[~hit]
        # Blended distances are a little too long, so take a little less than the full step.
        p[walking, 2] -= np.maximum(distance[~hit] * 0.7, touch)
        walking = walking[p[walking, 2] > far]
    return height.reshape(x.shape)


def _box(x: Array, y: Array, a: Array, b: Array, reach: float) -> tuple[Array, ...] | None:
    """Index of the pixels around the segment a-b, so that only those are computed."""
    rows = (y[:, 0] > min(a[1], b[1]) - reach) & (y[:, 0] < max(a[1], b[1]) + reach)
    cols = (x[0] > min(a[0], b[0]) - reach) & (x[0] < max(a[0], b[0]) + reach)
    return np.ix_(rows, cols) if rows.any() and cols.any() else None


def _lock(x: Array, y: Array, points: Sequence[Point]) -> Array:
    """Height of a carved lock of hair along a path of (x, y, radius, height below it)."""
    path = _curve(points, 10)
    height = np.full(x.shape, _OPEN)
    for a, b in zip(path[:-1], path[1:], strict=True):
        box = _box(x, y, a, b, max(a[2], b[2]))
        if box is None:
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = np.hypot(dx, dy) + 1e-9
        px, py = x[box] - a[0], y[box] - a[1]
        t = np.clip((px * dx + py * dy) / length**2, 0, 1)
        radius = np.maximum(a[2] + t * (b[2] - a[2]), 1e-5)
        across = (py * dx - px * dy) / length / radius
        gap = np.hypot(px - t * dx, py - t * dy) / radius
        round_ = np.sqrt(np.maximum(1 - gap**2, 0))
        strands = 0.30 * (np.abs(np.sin(across * np.pi * 1.5)) - 0.6)
        part = a[3] + t * (b[3] - a[3]) + radius * round_ * (0.8 + strands)
        height[box] = np.maximum(height[box], np.where(gap < 1, part, _OPEN))
    return height


def _mane(x: Array, y: Array, horse: Array) -> Array:
    """Three layers of locks that fall from the crest, and a forelock."""
    width = x.shape[1]
    solid = horse > _OPEN
    weight = _soften(solid.astype(float), width * 0.012)
    skin = _soften(np.where(solid, horse, 0), width * 0.012) / np.maximum(weight, 0.02)
    skin = np.where(weight > 0.05, np.maximum(skin, 0), 0)

    def on_skin(px: float, py: float, radius: float, lift: float) -> tuple[float, ...]:
        row, col = np.abs(y[:, 0] - py).argmin(), np.abs(x[0] - px).argmin()
        return px, py, radius, float(skin[row, col]) + lift

    rng = np.random.default_rng(4)
    crest = _curve(
        [
            (0.150, 0.128),
            (0.098, 0.130),
            (0.045, 0.185),
            (0.012, 0.28),
            (-0.012, 0.40),
            (-0.02, 0.56),
            (-0.02, 0.72),
        ],
        7,
    )
    height = np.full(x.shape, _OPEN)
    # (length, lift, range of directions in degrees, bend): behind the neck, over it, on top.
    layers = (
        (0.42, -0.010, (105, 135), 0.7),
        (1.00, 0.018, (40, 62), 1.0),
        (0.75, 0.028, (62, 92), 1.0),
    )
    for layer, (reach, lift, directions, swing) in enumerate(layers):
        for i in range(layer, len(crest) - 2, 2):
            size = rng.uniform(0.85, 1.2)
            step = (0.135 + 0.05 * i / len(crest)) * size * reach * 0.27
            direction = np.radians(rng.uniform(*directions))
            bend = rng.uniform(0.5, 0.9) * swing
            px, py = float(crest[i, 0]) + 0.012 * layer, float(crest[i, 1])
            points = []
            for k, taper in enumerate((0.55, 1, 0.95, 0.62, 0.06)):
                points.append(on_skin(px, py, 0.0165 * size * taper, lift))
                angle = direction + bend * np.sin(k * np.pi * 0.375)
                px, py = px + np.cos(angle) * step, py + np.sin(angle) * step
            height = np.maximum(height, _lock(x, y, points))
    for forelock in (
        [
            (0.158, 0.120, 0.009),
            (0.190, 0.132, 0.012),
            (0.222, 0.165, 0.009),
            (0.234, 0.200, 0.001),
        ],
        [
            (0.150, 0.122, 0.008),
            (0.178, 0.142, 0.011),
            (0.200, 0.172, 0.008),
            (0.204, 0.205, 0.001),
        ],
    ):
        height = np.maximum(height, _lock(x, y, [on_skin(*point, 0.020) for point in forelock]))
    return height


def _rune_ring(x: Array, y: Array) -> tuple[Array, Array]:
    """(height, share of gold) of the ring: thorns that grip the glass, a gold line, rune stones."""
    dx, dy = x - _GLOBE_X, y - _GLOBE_Y
    radius, turn = np.hypot(dx, dy), np.arctan2(dy, dx) / (2 * np.pi)

    def bead(at: float, width: float, lift: float) -> Array:
        inside = width**2 - (radius - at) ** 2
        return np.where(inside > 0, np.sqrt(np.maximum(inside, 0)) + lift, _OPEN)

    # Thorns: 0 at the tip, 1 in the hollow between two; they lean to one side.
    u = (turn * 40) % 1
    hollow = np.where(u < 0.62, u / 0.62, (1 - u) / 0.38)
    edge = _GLASS_R + 0.0125 - 0.0165 * (1 - hollow) ** 2.2
    lip = np.sqrt(1 - (1 - np.clip((radius - edge) / 0.0045, 0, 1)) ** 2)
    thorn = 0.010 + 0.007 * lip - 0.35 * np.clip(radius - edge - 0.006, 0, 1)
    height = np.where((radius > edge) & (radius < _GLASS_R + 0.020), thorn, _OPEN)
    line = bead(_GLASS_R + 0.0205, 0.0042, 0.016)
    height = np.maximum(height, line)
    gold = ((line > _OPEN) & (line >= height)).astype(float)

    # Wedge stones: uneven joints, a sunk panel, and a rune (three strokes on a 2 x 4 grid).
    count = 23
    rng = np.random.default_rng(5)
    place = turn * count + 0.25
    stone = np.floor(place).astype(int) % count
    joint = rng.uniform(-0.065, 0.065, count)
    arc = 2 * np.pi / count * radius
    along = place - np.floor(place)
    side = np.minimum(along - joint[stone], 1 + joint[(stone + 1) % count] - along) * arc
    inner = _GLASS_R + 0.0265
    outer = _FRAME_R - 0.0135 + rng.uniform(-0.0015, 0.0015, count)[stone]
    middle = (inner + outer) / 2
    gap = np.minimum.reduce([side - 0.0016, radius - inner, outer - radius])
    face = np.sqrt(1 - (1 - np.clip(gap / 0.006, 0, 1)) ** 2)
    face = 0.006 + 0.013 * face + rng.uniform(0, 0.004, count)[stone]
    face += rng.uniform(-0.2, 0.2, count)[stone] * (radius - middle)
    face -= 0.0035 * np.clip((gap - 0.0085) / 0.0025, 0, 1)
    rune = np.full(x.shape, 1.0)
    px, py = (along - 0.5) * arc, middle - radius
    grid = [(gx * 0.0056, gy * 0.0125) for gy in (-1, -0.5, 0.5, 1) for gx in (-1, 1)]
    for i in range(count):
        here = (stone == i) & (gap > 0)
        stops = np.array(grid)[rng.permutation(len(grid))[:4]]
        for a, b in zip(stops[:-1], stops[1:], strict=True):
            d = b - a
            t = np.clip(((px[here] - a[0]) * d[0] + (py[here] - a[1]) * d[1]) / (d @ d), 0, 1)
            stroke = np.hypot(px[here] - a[0] - t * d[0], py[here] - a[1] - t * d[1])
            rune[here] = np.minimum(rune[here], stroke)
    face -= 0.0045 * np.clip(1 - rune / 0.0021, 0, 1)
    bed = np.where((radius > inner) & (radius < outer + 0.002), 0.0, _OPEN)
    height = np.maximum(height, np.where(gap > 0, face, bed))
    # Worn gold leaf on the crown of the ring.
    crown = np.exp(-(((turn * 2 * np.pi + 1.25) / 0.62) ** 4))
    gold = np.where(gap > 0, crown, gold)

    rim = bead(_FRAME_R - 0.0068, 0.0068, 0.012)
    cord = 0.0016 * np.sin(turn * 2 * np.pi * 150 + radius * 900)
    height = np.where((rim > _OPEN) & (rim >= height), rim + cord, height)
    return np.where(radius < _GLASS_R - 0.006, _OPEN, height), gold


def _crag(x: Array, y: Array) -> Array:
    """Broken boulders along the bottom: each one is a block with a few flat, tilted sides."""
    rows, cols = x.shape
    size = max(rows, cols)
    rng = np.random.default_rng(21)
    warp_x, warp_y, pits = (
        _noise(size, beta, seed)[:rows, :cols] - 0.5
        for beta, seed in ((4.2, 7), (4.2, 8), (2.9, 9))
    )
    wx, wy = x + warp_x * 0.03, y + warp_y * 0.03
    height = np.full(x.shape, _OPEN)
    for row in range(6):
        for k in range(12):
            cx = -0.02 + k * 0.082 + rng.uniform(-0.025, 0.025) + 0.03 * (row % 2)
            top = np.interp(
                cx,
                [0, 0.12, 0.25, 0.38, 0.52, 0.68, 0.82],
                [0.790, 0.800, 0.840, 0.890, 0.945, 1.10, 1.10],
            )
            cy = top + 0.03 + row * 0.05 + rng.uniform(-0.012, 0.012)
            reach = rng.uniform(0.045, 0.105) * (1 - 0.35 * np.clip(cx, 0, 1))
            # The rock comes forward on the left, where the statue rises out of it.
            foot = 0.020 + 0.034 * row + 0.150 * np.clip((0.40 - cx) / 0.12, 0, 1)
            dx, dy = wx - cx, wy - cy
            block = foot + 0.02 + reach * 0.55
            block = block + rng.uniform(-0.35, 0.35) * dx + rng.uniform(-0.05, 0.55) * dy
            sides = int(rng.integers(6, 9))
            for angle in (np.arange(sides) + rng.uniform(-0.3, 0.3, sides)) * 2 * np.pi / sides:
                slope = rng.uniform(0.7, 2.6)
                out = reach * rng.uniform(0.8, 1.1) - dx * np.cos(angle) - dy * np.sin(angle) * 1.15
                block = np.minimum(block, foot + slope * out)
            height = np.maximum(height, np.where(block > foot, block, _OPEN))
    return np.where(height > _OPEN, height + pits * 0.016, _OPEN)


def _cloth(x: Array, y: Array, below: Array) -> Array:
    """A folded sash that lies on `below`: around the chest and down over the rocks."""
    bed = _soften(np.maximum(below, 0), x.shape[1] * 0.02)
    path = _curve(
        [
            (-0.04, 0.535, 0.034),
            (0.03, 0.600, 0.040),
            (0.120, 0.655, 0.038),
            (0.215, 0.700, 0.036),
            (0.275, 0.785, 0.042),
            (0.300, 0.870, 0.038),
            (0.370, 0.915, 0.032),
            (0.460, 0.945, 0.028),
            (0.530, 1.02, 0.022),
        ],
        24,
    )
    height, nearest = np.full(x.shape, _OPEN), np.full(x.shape, np.inf)
    walked = 0.0
    for a, b in zip(path[:-1], path[1:], strict=True):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = float(np.hypot(dx, dy))
        box = _box(x, y, a, b, max(a[2], b[2]) * 1.25)
        if box is not None:
            px, py = x[box] - a[0], y[box] - a[1]
            t = np.clip((px * dx + py * dy) / length**2, 0, 1)
            way = walked + t * length
            across = (py * dx - px * dy) / length / (a[2] + t * (b[2] - a[2]))
            across = across * (1 + 0.12 * np.sin(way * 38) + 0.07 * np.sin(way * 83 + 1))
            fold = np.abs(
                np.sin(across * 4.6 + 1.5 * np.sin(way * 13) + 0.8 * np.sin(way * 29 + 2))
            )
            fold = fold**0.8 * 0.017 + np.sin(across * 11 + way * 21) * 0.0025
            hem = np.sqrt(np.clip((1 - np.abs(across)) / 0.16, 0, 1))
            part = bed[box] + 0.036 + (fold + 0.012) * hem - 0.012 * across**2
            gap = np.hypot(px - t * dx, py - t * dy)
            closer = gap < nearest[box]
            part = np.where(np.abs(across) < 1, part, _OPEN)
            height[box] = np.where(closer, part, height[box])
            nearest[box] = np.minimum(nearest[box], gap)
        walked += length
    return height


def _globe_setting(x: Array, y: Array) -> tuple[Array, Array, Array]:
    """(height, material, share of gold) of everything around the glass."""
    height, gold = _rune_ring(x, y)
    material = np.full(x.shape, _RING)

    def put(part: Array, kind: int) -> None:
        nonlocal height, gold, material
        front = part > height
        height = np.where(front, part, height)
        material = np.where(front, kind, material)
        gold = np.where(front, float(kind == _CLOTH), gold)

    horse = np.full(x.shape, _OPEN)
    half = x.shape[1] // 2  # the horse stays in the left half
    horse[:, :half] = _carve(_horse, x[:, :half], y[:, :half])
    statue = np.maximum(horse, _mane(x, y, horse))
    put(np.where(statue > _OPEN, statue + 0.035, _OPEN), _MARBLE)
    put(_crag(x, y), _ROCK)
    put(_cloth(x, y, height), _CLOTH)
    return height, material, gold


def _light_setting(
    x: Array, y: Array, height: Array, material: Array, gold: Array, eye: Point, tint: str
) -> Array:
    """The setting under one lamp at the upper left, and in the glow of its own globe."""
    rows, cols = height.shape
    width = round(1 / float(x[0, 1] - x[0, 0]))
    pixel = width / 1280  # lengths below are in pixels of a 1280 px wide picture
    span = max(rows, cols)
    grain = _noise(span, 1.2, 41)[:rows, :cols] - 0.5
    wear = _noise(span, 2.3, 42)[:rows, :cols]
    ground = np.where(height > _OPEN, height, -0.012) * width
    surface = _soften(ground, 0.9 * pixel) + grain * np.choose(material, _GRAIN) * 1.6 * pixel
    slope_y, slope_x = np.gradient(surface)
    norm = np.sqrt(slope_x**2 + slope_y**2 + 1)
    nx, ny, nz = -slope_x / norm, -slope_y / norm, 1 / norm
    lamp = np.array([-0.50, -0.66, 0.56])
    lamp /= np.linalg.norm(lamp)
    diffuse = np.clip(nx * lamp[0] + ny * lamp[1] + nz * lamp[2], 0, 1)
    half = lamp + np.array([0, 0, 1])
    half /= np.linalg.norm(half)
    shine = np.clip(nx * half[0] + ny * half[1] + nz * half[2], 0, 1)
    gloss = np.choose(material, _GLOSS) * shine ** np.choose(material, _SHARP)

    # Cast shadows: is anything toward the lamp higher than the ray to it? Softer with distance.
    flat = float(np.hypot(lamp[0], lamp[1]))
    shadow = np.zeros(height.shape)
    for k in range(1, 46):
        reach = 3 * k * pixel
        right, down = round(-lamp[0] / flat * reach), round(-lamp[1] / flat * reach)
        above = (
            ground[: rows - down, : cols - right] - reach * lamp[2] / flat - ground[down:, right:]
        )
        part = shadow[down:, right:]
        np.maximum(part, np.clip(above / (2 + 0.22 * reach), 0, 1), out=part)
    shadow = _soften(shadow, 1.5 * pixel)
    # Little light gets into what is lower than its surroundings, from fine grooves to deep folds.
    open_ = np.ones(height.shape)
    for reach, depth, strength in ((5, 10, 0.55), (20, 31, 0.55), (58, 77, 0.40)):
        sunk = (_soften(ground, reach * pixel) - ground) / (depth * pixel)
        open_ *= 1 - strength * np.clip(sunk, 0, 1)

    value = 0.06 + 0.16 * (0.5 - 0.5 * ny) * nz + (0.66 * diffuse + gloss) * (1 - 0.70 * shadow)
    value = value * open_ * (0.82 + 0.36 * wear) * np.choose(material, _BRIGHT)
    value = np.clip(value * 1.12, 0, 1)
    worn = np.where(material == _CLOTH, 1, 0.35 + 0.65 * _smooth(0.36, 0.50, wear))
    leaf = np.clip(gold * worn, 0, 1)[..., None]
    color = _ramp(value, _STONE) * (1 - leaf)
    color = color + _ramp(np.clip(value * 1.12 + 0.03, 0, 1), _GOLD) * leaf

    dx, dy = _GLOBE_X - x, _GLOBE_Y - y
    distance = np.hypot(dx, dy)
    facing = np.clip((nx * dx + ny * dy) / np.maximum(distance, 1e-3) * 0.9 + nz * 0.12, 0, 1)
    glow = facing * open_ * np.exp(-np.clip(distance - _GLASS_R, 0, 1) / 0.055)
    glow *= np.where(material == _MARBLE, 0.22, 0.38)
    color = _screen(color, glow[..., None] * _rgb(tint))
    # The statue's eye burns in the color of its globe.
    off = np.hypot(x - eye[0], (y - eye[1]) / 0.8)
    ember = (1 - _smooth(0.0045, 0.0085, off)) * 0.95 + np.exp(-((off / 0.020) ** 2)) * 0.45
    return _screen(color, (ember * (material == _MARBLE))[..., None] * _rgb(tint))


def _glass_globe(x: Array, y: Array, stops: list[tuple[float, str]], seed: int) -> Array:
    """A polished sphere, filled to the top with drifting color."""
    u, v = (x - _GLOBE_X) / _GLASS_R, (y - _GLOBE_Y) / _GLASS_R
    radius = np.hypot(u, v)
    z = np.sqrt(np.clip(1 - radius**2, 0, 1))
    size = 1024
    # The clouds are wrapped around the sphere, which bends them toward its edge.
    bulge = size * 0.30 / (0.55 + 0.45 * z)
    warp = _noise(size, 3.0, seed)
    px, py = u * bulge + size / 2, v * bulge + size / 2
    drift = (_sample(warp, px, py) - 0.5) * size * 0.35
    cloud = _sample(_noise(size, 3.6, seed + 1), px + drift, py - drift)
    veil = 1 - np.abs(_sample(_noise(size, 3.3, seed + 2), px - drift, py + drift) - 0.5) * 7
    glow = np.exp(-((u + 0.05) ** 2 + (v - 0.12) ** 2) / 0.42)
    depth = 0.20 + 0.40 * glow + (cloud - 0.5) * 0.62 + 0.10 * np.clip(veil, 0, 1) * glow
    color = _ramp(np.clip(depth, 0, 1), stops)
    color = color * (0.20 + 0.80 * _smooth(0.0, 0.62, z))[..., None]
    # Glass: a pale edge toward the lamp, a faint one opposite, and the lamp's own reflection.
    edge = np.clip(1 - z, 0, 1) ** 2.2
    toward = np.clip(-(u * 0.62 + v * 0.78), -1, 1)
    sheen = edge * _smooth(0.15, 0.95, toward) * 0.95 + edge * _smooth(0.55, 1, -toward) * 0.30
    color = _screen(color, sheen[..., None] * _rgb("#d9d6d2"))
    turn = np.arctan2(v, u)
    arc = 1 - _smooth(0.010, 0.024, np.abs(radius - 0.850))
    arc *= np.exp(-(((turn + 2.25) / 0.36) ** 2))
    spot = np.exp(-(((u + 0.40) / 0.13) ** 2) - ((v + 0.50) / 0.09) ** 2)
    color = _screen(color, (arc * 0.38 + spot * 0.42)[..., None] * _rgb("#fff8ef"))
    # The frame shades the glass just inside it.
    return color * (1 - 0.75 * _smooth(0.955, 1.0, radius))[..., None]


def build_mists() -> None:
    """Clouds for the two globes: light and dark ones, gone toward the glass's edge."""
    size, field = MIST_PX, 1024
    v, u = (np.mgrid[0:size, 0:size] + 0.5) / size * 2 - 1
    radius, turn = np.hypot(u, v), np.arctan2(v, u)
    # Wound up toward the middle, like cream in coffee.
    turn = turn + 2.2 * np.exp(-((radius / 0.55) ** 2))
    px, py = radius * np.cos(turn) * field * 0.30, radius * np.sin(turn) * field * 0.30
    fade = 1 - _smooth(0.62, 0.96, radius)
    for name, dark, light, seed in (
        ("life", "#2a0206", "#ff6a5e", 74),
        ("mana", "#020a2c", "#7ab8ff", 84),
    ):
        cloud = _sample(_noise(field, 3.4, seed), px + field / 2, py + field / 2)
        cloud = np.clip((cloud - np.median(cloud)) / (2.2 * cloud.std()), -1, 1)
        color = np.where(cloud[..., None] > 0, _rgb(light), _rgb(dark))
        alpha = np.where(cloud > 0, 0.50, 0.75) * np.abs(cloud) ** 1.3 * fade
        _save(color, _THEME_DIR / f"{name}-mist.webp", quality=70, alpha=alpha)


def build_globes() -> None:
    """Life and mana, each watched over by a marble horse, for the page's lower corners."""
    # Drawn at twice the size and scaled down once: that is what keeps the edges sharp. The
    # margin is cut off again: blurs wrap around the picture, which would show at its edges.
    width = GLOBE_PX * 2
    margin = width // 16
    rows = int(width * _GLOBE_ASPECT)
    x, y = np.meshgrid(
        (np.arange(-margin, width + margin) + 0.5) / width,
        (np.arange(-margin, rows + margin) + 0.5) / width,
    )
    height, material, gold = _globe_setting(x, y)
    glass = np.hypot(x - _GLOBE_X, y - _GLOBE_Y) < _GLASS_R + 0.018
    alpha = ((height > _OPEN) | glass).astype(float)
    # The horse leans over the glass and leaves a faint shadow on it.
    statue = ((height > _OPEN) & (material == _MARBLE)).astype(float)
    cast = _soften(np.roll(statue, (width // 80, width // 100), (0, 1)), width * 0.007)

    for name, mirrored, stops, seed, tint in (
        (
            "life",
            False,
            [(0, "#0d0102"), (0.3, "#4a050a"), (0.6, "#971019"), (0.85, "#bd2029"), (1, "#e0484c")],
            71,
            "#d8232c",
        ),
        (
            "mana",
            True,
            [(0, "#01030d"), (0.3, "#07194f"), (0.6, "#123f9e"), (0.85, "#2a6bd0"), (1, "#62a6f5")],
            81,
            "#2f7bea",
        ),
    ):
        # Mana is the mirror image, but the lamp stays where it is.
        flip = -1 if mirrored else 1
        from_left = x + 2 * _GLOBE_X - 1 if mirrored else x
        eye = (2 * _GLOBE_X - float(_EYE[0]) if mirrored else float(_EYE[0]), float(_EYE[1]))
        setting = _light_setting(
            from_left, y, height[:, ::flip], material[:, ::flip], gold[:, ::flip], eye, tint
        )
        liquid = _glass_globe(from_left, y, stops, seed + 3)
        liquid *= (1 - 0.55 * cast[:, ::flip])[..., None]
        color = np.where((height > _OPEN)[:, ::flip, None], setting, liquid)
        picture = np.clip(np.dstack([color, alpha[:, ::flip]]), 0, 1)[
            margin:-margin, margin:-margin
        ]
        small = Image.fromarray((picture * 255).round().astype(np.uint8), "RGBA").resize(
            (GLOBE_PX, rows // 2), Image.Resampling.LANCZOS
        )
        pixels = np.asarray(small, dtype=float) / 255
        _save(pixels[..., :3], _THEME_DIR / f"{name}.webp", quality=88, alpha=pixels[..., 3])
    build_mists()


def build_board() -> None:
    color, alpha = make_slab()
    _save(color, _THEME_DIR / "slab.webp", quality=74, alpha=alpha)
    # Mini boards: one opaque picture. The cosmos is cropped to its middle.
    cosmos = make_cosmos()
    margin = COSMOS_PX // 6
    crop = Image.fromarray((np.clip(cosmos, 0, 1) * 255).astype(np.uint8), "RGB").crop(
        (margin, margin, COSMOS_PX - margin, COSMOS_PX - margin)
    )
    base = np.asarray(crop.resize((SLAB_PX, SLAB_PX), Image.Resampling.LANCZOS), dtype=float) / 255
    joined = color * alpha[..., None] + np.clip(base, 0, 1) * (1 - alpha[..., None])
    small = Image.fromarray((np.clip(joined, 0, 1) * 255).astype(np.uint8), "RGB").resize(
        (MINI_PX, MINI_PX), Image.Resampling.LANCZOS
    )
    _save(np.asarray(small, dtype=float) / 255, _THEME_DIR / "board-mini.webp", quality=74)


# ---------------------------------------------------------------- nameplate

# Card headers look like the nameplate of an item. Lengths are in CSS px; index.css slices the
# frame at PLATE_CAP * PLATE_SCALE and draws the socket at SOCKET_W x SOCKET_H.
PLATE_SCALE = 4
PLATE_CAP = 18
PLATE_MIDDLE = 4
SOCKET_W, SOCKET_H = 40, 28
_PLATE_DETAIL = 3  # drawn this much larger, then scaled down


def _metal(height: Array, scale: float) -> Array:
    """Old gold under one lamp at the upper left. Height in CSS px, `scale` pixels per CSS px."""
    size = max(height.shape)
    wear = _noise(size, 2.0, 91)[: height.shape[0], : height.shape[1]]
    slope_y, slope_x = np.gradient(_soften(height, 0.12 * scale) * scale)
    norm = np.sqrt(slope_x**2 + slope_y**2 + 1)
    lamp = np.array([-0.42, -0.70, 0.58])
    diffuse = np.clip((-slope_x * lamp[0] - slope_y * lamp[1] + lamp[2]) / norm, 0, 1)
    value = 0.10 + 0.62 * diffuse + 0.55 * diffuse**9
    return _ramp(
        np.clip(value * (0.72 + 0.5 * wear), 0, 1),
        [(0, "#120a04"), (0.3, "#4a3113"), (0.6, "#a37a35"), (0.85, "#e3c479"), (1, "#fff3c8")],
    )


def _bead(distance: Array, radius: float) -> Array:
    """Height of a round wire whose middle is `distance` away; 0 beside it."""
    return np.sqrt(np.clip(radius**2 - distance**2, 0, None))


def _save_small(color: Array, alpha: Array, name: str) -> None:
    picture = np.clip(np.dstack([color * alpha[..., None], alpha]), 0, 1)
    small = np.dstack(
        [
            np.asarray(
                Image.fromarray(picture[..., c].astype(np.float32), "F").resize(
                    (picture.shape[1] // _PLATE_DETAIL, picture.shape[0] // _PLATE_DETAIL),
                    Image.Resampling.BOX,
                )
            )
            for c in range(4)
        ]
    )
    solid = np.maximum(small[..., 3:], 1e-4)
    _save(small[..., :3] / solid, _THEME_DIR / f"{name}.webp", quality=90, alpha=small[..., 3])


def build_plate() -> None:
    scale = PLATE_SCALE * _PLATE_DETAIL
    side = 2 * PLATE_CAP + PLATE_MIDDLE
    at = (np.arange(side * scale) + 0.5) / scale - side / 2
    x, y = np.meshgrid(at, at)
    # Distance inward from an outline whose ends are half circles.
    reach = side / 2 - PLATE_CAP
    qx, qy = np.abs(x) - reach, np.abs(y) - reach
    inward = (
        PLATE_CAP
        - np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
        - np.minimum(np.maximum(qx, qy), 0)
    )
    square = side / 2 - np.maximum(np.abs(x), np.abs(y))
    height = np.maximum.reduce(
        [
            _bead(inward - 0.75, 0.7),
            _bead(inward - 4.0, 0.5),
            _bead(square - 0.4, 0.4) * (inward < 0),
        ]
    )
    gold = _metal(height, scale)
    # Between the wires a bronze band, in the corners outside the curve a darker sheet.
    grain = _noise(side * scale, 1.6, 92)
    band = _ramp(grain, [(0, "#1d1208"), (0.5, "#3a2712"), (1, "#5c4120")])
    color = np.where(
        (height > 0.05)[..., None], gold, band * np.where(inward < 0, 0.7, 1)[..., None]
    )
    # Inside, the frame only throws a shadow on the plate.
    inside = (inward > 3.6) & (height <= 0.05)
    shade = 0.75 * np.clip(1 - (inward - 4) / 6, 0, 1) ** 2
    color = np.where(inside[..., None], _rgb("#050302"), color)
    _save_small(color, np.where(inside, shade, 1.0), "plate")

    x, y = np.meshgrid(
        (np.arange(SOCKET_W * scale) + 0.5) / scale - SOCKET_W / 2,
        (np.arange(SOCKET_H * scale) + 0.5) / scale - SOCKET_H / 2,
    )
    ax, ay = np.abs(x), np.abs(y)
    radius = np.hypot(x, y)

    def spike(along: Array, across: Array, start: float, end: float, width: float) -> Array:
        """A leaf-shaped blade with a ridge, from start to end."""
        t = np.clip((along - start) / (end - start), 0, 1)
        half = width * np.sin(np.pi * t**0.7) ** 0.8
        return np.where((along > start) & (along < end), np.clip(half - across, 0, None), 0) * 0.9

    parts = [
        _bead(radius - 5.4, 1.35) * 1.2,
        _bead(radius - 7.3, 0.45),
        spike(ax, ay, 6.5, 18.5, 2.3),
        spike(ay, ax, 6.5, 13.2, 2.2),
        _bead(np.hypot(ax - 11.2, ay) - 0.2, 1.7) * 1.1,
        # Scrolls between the blades.
        _bead(np.hypot(ax - 7.4, ay - 6.6) - 2.3, 0.75),
        _bead(np.hypot(ax - 3.9, ay - 9.0) - 1.5, 0.6),
        _bead(np.hypot(ax - 11.0, ay - 3.9) - 1.4, 0.55),
    ]
    height = np.maximum.reduce(parts)
    metal = _smooth(0.02, 0.12, height)
    hole = (radius < 5.0).astype(float) * 0.55
    shadow = np.clip(_soften(metal, 0.9 * scale) * 0.9, 0, 1)
    alpha = np.maximum.reduce([metal, hole, shadow * (radius >= 5.0)])
    color = _metal(height, scale) * metal[..., None] + _rgb("#040503") * (1 - metal[..., None])
    _save_small(color, alpha, "socket")


# ---------------------------------------------------------------- pieces

# Silhouettes in the 45x45 box of the standard web chess set (Cburnett), which react-chessboard
# also draws, so the shapes stay instantly readable. The materials are ours.
_BASE = "M9 36c3.39-.97 10.11.43 13.5-2 3.39 2.43 10.11 1.03 13.5 2 0 0 1.65.54 3 2-.68.97-1.65.99-3 .5-3.39-.97-10.11.46-13.5-1-3.39 1.46-10.11.03-13.5 1-1.35.49-2.32.47-3-.5C7.35 36.54 9 36 9 36z"
_SHAPES: dict[str, list[str]] = {
    "P": [
        "M22.5 9c-2.21 0-4 1.79-4 4 0 .89.29 1.71.78 2.38C17.33 16.5 16 18.59 16 21c0 2.03.94 3.84 2.41 5.03C15.41 27.09 11 31.58 11 39.5H34c0-7.92-4.41-12.41-7.41-13.47C28.06 24.84 29 23.03 29 21c0-2.41-1.33-4.5-3.28-5.62.49-.67.78-1.49.78-2.38 0-2.21-1.79-4-4-4z"
    ],
    "R": [
        "M11 14V9h4v2h5V9h5v2h5V9h4v5l-3 3v12.5l1.5 2.5h.5v4h3v3H9v-3h3v-4h.5l1.5-2.5V17z",
    ],
    "N": [
        "M22 10c10.5 1 16.5 8 16 29H15c0-9 10-6.5 8-21",
        "M24 18c.38 2.91-5.55 7.37-8 9-3 2-2.82 4.34-5 4-1.042-.94 1.41-3.04 0-3-1 0 .19 1.23-1 2-1 0-4.003 1-4-4 0-2 6-12 6-12s1.89-1.9 2-3.5c-.73-.994-.5-2-.5-3 1-1 3 2.5 3 2.5h2s.78-1.992 2.5-3c1 0 1 3 1 3",
    ],
    "B": [
        _BASE,
        "M15 32c2.5 2.5 12.5 2.5 15 0 .5-1.5 0-2 0-2 0-2.5-2.5-4-2.5-4 5.5-1.5 6-11.5-5-15.5-11 4-10.5 14-5 15.5 0 0-2.5 1.5-2.5 4 0 0-.5.5 0 2z",
        "M25 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0z",
    ],
    "Q": [
        "M9 26c8.5-1.5 21-1.5 27 0l2.5-12.5L31 25l-.3-14.1-5.2 13.6-3-14.5-3 14.5-5.2-13.6L14 25 6.5 13.5z",
        "M9 26c0 2 1.5 2 2.5 4 1 1.5 1 1 .5 3.5-1.5 1-1 2.5-1 2.5-1.5 1.5 0 2.5 0 2.5 6.5 1 16.5 1 23 0 0 0 1.5-1 0-2.5 0 0 .5-1.5-1-2.5-.5-2.5-.5-2 .5-3.5 1-2 2.5-2 2.5-4-8.5-1.5-18.5-1.5-27 0z",
        *(
            f"M{cx - 2} {cy}a2 2 0 1 1 4 0a2 2 0 1 1-4 0z"
            for cx, cy in ((6, 12), (14, 9), (22.5, 8), (31, 9), (39, 12))
        ),
    ],
    "K": [
        "M21.4 12V9.1H18.9V6.9h2.5V4.6h2.2v2.3h2.5v2.2h-2.5V12z",
        "M22.5 25s4.5-7.5 3-10.5c0 0-1-2.5-3-2.5s-3 2.5-3 2.5c-1.5 3 3 10.5 3 10.5",
        "M12.5 37c5.5 3.5 14.5 3.5 20 0v-7s9-4.5 6-10.5c-4-6.5-13.5-3.5-16 4V27v-3.5c-2.5-7.5-12-10.5-16-4-3 6 6 10.5 6 10.5v7",
    ],
}
# Trim: gold inlay on bone, molten seams in obsidian.
_TRIM: dict[str, str] = {
    "P": "M15.6 32.6c4 1.5 9.8 1.5 13.8 0M18.6 25.9c2.4.9 5.4.9 7.8 0",
    "R": "M12.2 34h20.6M14.2 29.6h16.6M14.2 17.2h16.6",
    "N": "M24.8 11.6c7 1.6 10.2 9.4 10.2 26",
    "B": "M17.6 26h9.8M15.2 30h14.6M22.5 15.2v6M19.8 18h5.4",
    "Q": "M11.6 30c3.6-1 18.2-1 21.8 0M12.1 33.6c6-1 14.8-1 20.8 0M11.6 37c6 .9 15.8.9 21.8 0",
    "K": "M12.7 30.2c5.4-3 14.2-3 19.6 0M12.7 33.6c5.4-3 14.2-3 19.6 0M12.7 37c5.4-3 14.2-3 19.6 0",
}
_KNIGHT_EYE = "M14.9 15.4c.9.1 1.4 1 .9 1.9-.5.8-1.5 1-1.9.5-.3-.5.2-2.3 1-2.4z"


def _piece_svg(kind: str, white: bool) -> str:
    shapes = "".join(f'<path d="{d}"/>' for d in _SHAPES[kind])
    if white:
        body = [("0", "#fffdf4"), (".45", "#efe2c6"), (".8", "#c2a77c"), ("1", "#8d7048")]
        outline, trim, halo, halo_opacity = "#22150b", "#a86f1f", "#ffe2a6", ".5"
        relief, relief_scale, exponent, eye = "#fff6df", ".55", 14, "#7a3cc8"
    else:
        body = [("0", "#3a3148"), (".4", "#1b1524"), (".75", "#0c0912"), ("1", "#34120c")]
        outline, trim, halo, halo_opacity = "#ffb765", "#ff8a3a", "#ff7a2c", ".75"
        relief, relief_scale, exponent, eye = "#b9a8ff", ".75", 34, "#ffd08a"
    stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in body)
    # Black gets a dark core line inside the glowing rim, so the rim also reads on light stone.
    rim = f'<g fill="none" stroke="#120a10" stroke-width="3.1">{shapes}</g>' if not white else ""
    knight_eye = f'<path d="{_KNIGHT_EYE}" fill="{eye}"/>' if kind == "N" else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45" width="180" height="180">'
        "<defs>"
        f'<linearGradient id="b" x1=".2" y1="0" x2=".75" y2="1">{stops}</linearGradient>'
        '<filter id="g" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="1.3"/></filter>'
        '<filter id="r" x="-5%" y="-5%" width="110%" height="110%">'
        '<feGaussianBlur in="SourceAlpha" stdDeviation="1.1" result="h"/>'
        f'<feSpecularLighting in="h" surfaceScale="3.2" specularConstant="{relief_scale}" '
        f'specularExponent="{exponent}" lighting-color="{relief}" result="s">'
        '<feDistantLight azimuth="230" elevation="42"/></feSpecularLighting>'
        '<feComposite in="s" in2="SourceAlpha" operator="in" result="t"/>'
        '<feComposite in="SourceGraphic" in2="t" operator="arithmetic" k1="0" k2="1" k3="1" k4="0"/>'
        "</filter></defs>"
        '<g stroke-linejoin="round" stroke-linecap="round">'
        f'<g filter="url(#g)" opacity="{halo_opacity}" fill="{halo}" stroke="{halo}" stroke-width="2.6">{shapes}</g>'
        f"{rim}"
        f'<g filter="url(#r)" fill="url(#b)">{shapes}</g>'
        f'<g fill="none" stroke="{outline}" stroke-width="{"1.35" if white else "1"}">{shapes}</g>'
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


# ---------------------------------------------------------------- avatars

# Eye ellipses on the 512px masters: (center x, center y, radius x, radius y). They glow.
_EYES: dict[str, list[tuple[int, int, int, int]]] = {
    "attacker-600": [(274, 246, 42, 42), (395, 240, 24, 38)],
    "attacker-800": [(238, 267, 48, 50), (377, 262, 28, 46)],
    "attacker-1000": [(237, 207, 32, 30), (346, 198, 22, 30)],
    "attacker-1200": [(288, 192, 33, 30), (150, 194, 18, 24)],
    "attacker-1400": [(240, 245, 38, 36), (378, 243, 24, 32)],
    "attacker-1500": [(273, 218, 30, 26), (354, 220, 15, 22)],
    "attacker-1600": [(243, 223, 32, 32), (360, 222, 20, 30)],
    "attacker-1700": [(412, 171, 18, 22)],
    "attacker-1800": [(224, 200, 26, 24), (336, 200, 22, 22)],
    "grinder-600": [(257, 226, 24, 26), (378, 224, 21, 24)],
    "grinder-800": [(237, 263, 40, 40), (356, 257, 26, 36)],
    "grinder-1000": [(229, 238, 36, 36), (360, 228, 20, 28)],
    "grinder-1200": [(174, 186, 32, 34), (338, 186, 34, 34)],
    "grinder-1400": [(166, 240, 24, 20), (302, 243, 34, 20)],
    "grinder-1500": [(247, 203, 28, 24), (363, 201, 20, 21)],
    "grinder-1600": [(252, 210, 38, 30), (353, 208, 32, 29)],
    "grinder-1700": [(172, 239, 15, 13), (253, 239, 20, 16)],
    "grinder-1800": [(178, 204, 24, 16), (266, 200, 30, 18)],
    "trickster-600": [(179, 240, 38, 27), (300, 218, 44, 40)],
    "trickster-800": [(155, 217, 22, 34), (300, 212, 48, 32)],
    "trickster-1000": [(170, 203, 38, 20), (310, 170, 24, 30)],
    "trickster-1200": [(164, 248, 30, 36), (294, 255, 46, 28)],
    "trickster-1400": [(214, 248, 38, 22), (352, 235, 28, 36)],
    "trickster-1500": [(223, 296, 42, 21), (346, 287, 27, 24)],
    "trickster-1600": [(256, 251, 42, 20), (354, 236, 22, 22)],
    "trickster-1700": [(243, 264, 39, 23), (354, 258, 20, 23)],
    "trickster-1800": [(221, 253, 36, 18), (358, 238, 26, 26)],
    "wall-600": [(136, 148, 35, 36), (235, 142, 38, 36)],
    "wall-800": [(128, 203, 34, 26), (237, 204, 38, 26)],
    "wall-1000": [(271, 262, 30, 32), (378, 256, 20, 28)],
    "wall-1200": [(238, 197, 36, 40), (376, 192, 26, 34)],
    "wall-1400": [(220, 201, 32, 32), (357, 200, 28, 32)],
    "wall-1500": [(172, 146, 21, 25), (283, 148, 32, 27)],
    "wall-1600": [(289, 240, 36, 32), (128, 238, 18, 30)],
    "wall-1700": [(175, 164, 21, 22), (286, 165, 26, 24)],
    "wall-1800": [(197, 152, 20, 20), (330, 155, 28, 20)],
}
# No eye whites to find (falcon, black button eyes, green cat eyes, sunglasses, monocle): the whole ellipse glows.
_SOLID_EYES = {"attacker-1200", "grinder-600", "trickster-1500", "grinder-1600", "trickster-1800"}

_STYLE_GLOW: dict[str, str] = {
    "attacker": "#ff5a36",
    "trickster": "#d65cff",
    "grinder": "#4dffa8",
    "wall": "#55c4ff",
}
# How much light a rung has earned. The rows of 600, 1500 and 1700 joined later and share the tier of a
# neighbour, so that the portraits of the others stay as they are.
_TIERS = {600: 0, 800: 0, 1000: 1, 1200: 2, 1400: 3, 1500: 3, 1600: 4, 1700: 4, 1800: 5}


def make_nebula(size: int = COSMOS_PX) -> Array:
    """The sky behind the portraits, livelier than the board's void: a purple nebula wound around
    a bright core, like water around a drain."""
    axis = (np.arange(size) - size / 2) / (size / 2)
    x, y = np.meshgrid(axis, axis)
    radius = np.hypot(x, y * 1.08) + 1e-6
    angle = np.arctan2(y, x)

    # Wind the noise around the core: the closer to it, the further it is turned.
    twist = 2.5 / (radius + 0.30)
    warp = _noise(size, 3.4, 3) - 0.5
    wound = angle + twist + warp * 1.5
    sx, sy = radius * np.cos(wound) * size * 0.5, radius * np.sin(wound) * size * 0.5
    cloud = _sample(_noise(size, 2.9, 11), sx, sy)
    wisps = _sample(_noise(size, 2.35, 23), sx * 1.5, sy * 1.5)
    ice = _sample(_noise(size, 3.1, 37), sx * 0.9, sy * 0.9)
    dust = _sample(_noise(size, 2.6, 51), sx * 1.2, sy * 1.2)

    arms = 0.5 + 0.5 * np.cos(2 * (angle + 2.0 * np.log(radius + 0.12)) + warp * 7)
    falloff = np.exp(-((radius / 0.95) ** 2))
    density = np.clip(
        (cloud - 0.36) * 1.2 + (wisps - 0.5) * 0.6 + arms * 0.24 * falloff + 0.10 * falloff, 0, 1
    )
    density *= 1 - 0.62 * _smooth(0.53, 0.72, dust)

    color = _ramp(
        density,
        [
            (0.0, "#04040d"),
            (0.18, "#0c0a26"),
            (0.36, "#24185c"),
            (0.55, "#54309a"),
            (0.78, "#8f45ac"),
            (0.94, "#d97fa8"),
            (1.0, "#f7c9a8"),
        ],
    )
    teal = _smooth(0.52, 0.80, ice) * (0.35 + 0.65 * density)
    color = _screen(color, teal[..., None] * _rgb("#1f8fb8") * 0.62)
    ember = _smooth(0.62, 0.86, wisps) * _smooth(0.25, 0.6, density)
    color = _screen(color, ember[..., None] * _rgb("#d9763a") * 0.45)
    core = np.exp(-((radius / 0.085) ** 1.3))
    color = _screen(color, core[..., None] * _rgb("#ffd9a8") * 0.6)
    halo = np.exp(-((radius / 0.30) ** 1.4))
    color = _screen(color, halo[..., None] * _rgb("#7b4bd6") * 0.38)

    far, _ = _stars(size, 2600, 71, 0, wrap=False)
    near, _ = _stars(size, 260, 72, 16, wrap=False)
    color = _screen(color, far * (0.35 + 0.5 * (1 - density))[..., None])
    return _screen(color, near * 0.95)


def _eye_masks(rgb: Array, persona_id: str) -> tuple[Array, Array]:
    """(eye area, brightness toward the middle): the eye whites and what they enclose."""
    size = AVATAR_WORK_PX
    y, x = np.mgrid[0:size, 0:size]
    area, heat = np.zeros((size, size)), np.zeros((size, size))
    whitish = (rgb.min(axis=-1) > 0.62) & (rgb.max(axis=-1) - rgb.min(axis=-1) < 0.24)
    for cx, cy, rx, ry in _EYES[persona_id]:
        distance = np.hypot((x - cx) / rx, (y - cy) / ry)
        inside = distance < 1
        if persona_id in _SOLID_EYES:
            eye = inside & (rgb.max(axis=-1) < 0.62) if persona_id == "grinder-1600" else inside
        else:
            white = whitish & inside
            across = (
                np.maximum.accumulate(white, 1) & np.maximum.accumulate(white[:, ::-1], 1)[:, ::-1]
            )
            down = np.maximum.accumulate(white, 0) & np.maximum.accumulate(white[::-1], 0)[::-1]
            eye = across | down
        area = np.maximum(area, eye)
        heat = np.maximum(heat, np.where(eye, np.clip(1.15 - distance, 0, 1), 0))
    return _blur(area, 1.2), heat


def _halo(rung: int, glow: Array, seed: int) -> Array:
    """The light behind the head. Stronger bots earn more rings, then rays."""
    size = AVATAR_WORK_PX
    tier = _TIERS[rung]
    scale = 3
    layer = Image.new("L", (size * scale, size * scale), 0)
    draw = ImageDraw.Draw(layer)
    cx = cy = size * scale / 2
    rng = np.random.default_rng(seed)

    def ring(radius: float, width: int, level: int) -> None:
        r = radius * scale
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=level, width=width * scale)

    ring(236, 3 + tier // 2, 230)
    if tier >= 2:
        ring(214, 2, 190)
        count = 24 + 12 * (tier - 2)
        for index in range(count):
            a = 2 * np.pi * index / count
            inner = 214 if index % 3 else 204
            points = [
                (cx + np.cos(a) * r * scale, cy + np.sin(a) * r * scale) for r in (inner, 232)
            ]
            draw.line(points, fill=200, width=3 * scale)
    if tier >= 4:
        for index in range(16):
            a = 2 * np.pi * (index + 0.5) / 16
            reach, half = (250 if index % 2 else 200), 0.05
            tip = (cx + np.cos(a) * 120 * scale, cy + np.sin(a) * 120 * scale)
            left = (cx + np.cos(a - half) * reach * scale, cy + np.sin(a - half) * reach * scale)
            right = (cx + np.cos(a + half) * reach * scale, cy + np.sin(a + half) * reach * scale)
            draw.polygon([tip, left, right], fill=int(80 + rng.integers(50)))
    lines = np.asarray(layer.resize((size, size), Image.Resampling.LANCZOS), dtype=float) / 255
    light = np.clip(lines + 1.3 * _blur(lines, 9), 0, 1)
    return light[..., None] * (glow * 0.75 + 0.25)


def make_avatar(persona_id: str, nebula: Array) -> Array:
    size = AVATAR_WORK_PX
    style, rung_text = persona_id.split("-")
    rung = int(rung_text)
    tier = _TIERS[rung]
    seed = sum(map(ord, persona_id))
    glow = _rgb(_STYLE_GLOW[style])

    with Image.open(_MASTERS_DIR / f"{persona_id}.webp") as master:
        pixels = np.asarray(master.convert("RGBA"), dtype=float) / 255
    rgb, alpha = pixels[..., :3], pixels[..., 3]
    y, x = np.mgrid[0:size, 0:size] / size

    # Behind: a patch of the nebula in the style's light, then the halo.
    ox, oy = np.random.default_rng(seed).integers(150, COSMOS_PX - size - 150, 2)
    patch = nebula[oy : oy + size, ox : ox + size]
    aura = np.exp(-(((x - 0.5) / 0.42) ** 2 + ((y - 0.46) / 0.42) ** 2))[..., None]
    back = _screen(patch * 0.75, aura * glow * (0.34 + 0.05 * tier))
    back = _screen(back, _halo(rung, glow, seed))

    # The animal is the original portrait, solid and in its own colors. Only the eyes change:
    # white-hot in the middle, spilling light on the face.
    eyes, heat = _eye_masks(rgb, persona_id)
    fire = glow * (1 - heat[..., None]) + np.array([1.0, 0.98, 0.92]) * heat[..., None]
    body = rgb * (1 - eyes[..., None]) + fire * eyes[..., None]
    spill = np.clip(_blur(eyes, 16) * 1.5 + _blur(eyes, 5) * 0.55, 0, 1)

    out = back * (1 - alpha[..., None]) + body * alpha[..., None]
    return _screen(out, (spill * (1 - eyes))[..., None] * glow * 0.85)


def build_avatars() -> None:
    nebula = make_nebula()
    masters = sorted(path.stem for path in _MASTERS_DIR.glob("*.webp"))
    if set(masters) != set(_EYES):
        raise SystemExit(f"_EYES does not match the masters: {set(masters) ^ set(_EYES)}")
    for persona_id in masters:
        picture = np.clip(make_avatar(persona_id, nebula), 0, 1)
        image = Image.fromarray((picture * 255).astype(np.uint8), "RGB")
        small = image.resize((AVATAR_PX, AVATAR_PX), Image.Resampling.LANCZOS)
        _save(np.asarray(small, dtype=float) / 255, _AVATARS_DIR / f"{persona_id}.webp", quality=82)


_PARTS: dict[str, Callable[[], None]] = {
    "nave": build_nave,
    "cosmos": build_cosmos,
    "board": build_board,
    "plate": build_plate,
    "pieces": build_pieces,
    "avatars": build_avatars,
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
