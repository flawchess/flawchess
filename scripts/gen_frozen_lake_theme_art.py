"""Generate the art of the "Frozen Lake" app theme (a clear winter morning in the mountains).

Everything is procedural: no network, no API key, no third-party pictures. Fixed seeds, so a rerun
gives the same pictures. The scenes are path traced on the graphics card (scripts/theme_shader.py,
needs Chrome). Outputs are committed, because the build has no Python step:

    frontend/src/assets/themes/frozen-lake/lake.webp        the landscape (page backdrop)
    frontend/src/assets/themes/frozen-lake/lantern.webp     still life in the lower left page corner
    frontend/src/assets/themes/frozen-lake/carving.webp     chessmen of ice, lower right page corner
    frontend/src/assets/themes/frozen-lake/board.webp       the board: snow squares on black ice
    frontend/src/assets/themes/frozen-lake/board-mini.webp  the same for mini boards
    frontend/src/assets/themes/frozen-lake/snowcap.webp     snow on a panel's top edge, a border image
    frontend/src/assets/themes/frozen-lake/icicles.webp     icicles under the navigation, tileable
    frontend/src/assets/themes/frozen-lake/pieces/*.svg     pieces of white and of black ice

    uv run python -m scripts.gen_frozen_lake_theme_art [lake|corners|board|snow|pieces ...]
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
    _save,
    _smooth,
)
from scripts.theme_shader import picture, render, shader

_THEME_DIR = _ASSETS / "themes" / "frozen-lake"
_PIECES_DIR = _THEME_DIR / "pieces"

LAKE_W, LAKE_H = 2560, 1600
CORNER_PX = 960
BOARD_PX = 1440
MINI_PX = 480

# Which part of the shaders to draw.
SCENE_LAKE, SCENE_LANTERN, SCENE_CARVING, SCENE_BOARD, SCENE_MINI = range(5)

# The spruces of the landscape, one picture each, side by side in one texture.
TREE_W, TREE_H, TREE_KINDS = 896, 2048, 4
SUPER = 2
CROWN_RADIUS = 0.205
WHORLS = 46
# Radiance of snow in the sun and in the shade.
SNOW_LIT, SNOW_SHADED = np.array([3.5, 3.05, 2.60]), np.array([0.62, 0.86, 1.20])


def _noise_texture() -> Array:
    """Four tileable noises, from broad (r) to grain (a)."""
    return np.dstack(
        [_noise(1024, beta, seed) for beta, seed in ((3.2, 1), (2.2, 2), (1.4, 3), (0.6, 4))]
    )


# ---------------------------------------------------------------- spruces

Paint = tuple[int, int, int, int]


def _paint(radiance: Array) -> Paint:
    """Stored as sqrt(radiance / 4): what spruce() in frozen_lake.glsl undoes."""
    r, g, b = (int(v) for v in np.sqrt(np.clip(radiance, 0, 4) / 4) * 255)
    return (r, g, b, 255)


class _Spruce:
    """One spruce under snow, lit from the left. Every needle is a line, every snow lump an ellipse."""

    def __init__(self, seed: int) -> None:
        self.rng = np.random.default_rng(seed)
        width, height = TREE_W * SUPER, TREE_H * SUPER
        self.image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)
        self.scale, self.foot, self.middle = height * 0.975, height - 4, width / 2

    def _at(self, x: float, z: float) -> tuple[float, float]:
        return self.middle + x * self.scale, self.foot - z * self.scale

    def _snow_color(self, light: float) -> Array:
        return SNOW_SHADED * (1 - light) + SNOW_LIT * light

    def paint(self) -> Image.Image:
        rng = self.rng
        trunk = [
            self._at(-0.011, 0),
            self._at(0.011, 0),
            self._at(0.0015, 0.985),
            self._at(-0.0015, 0.985),
        ]
        self.draw.polygon(trunk, fill=_paint(np.array([0.11, 0.085, 0.07])))
        boughs = []
        for i in range(WHORLS):
            v = 0.035 + 0.955 * (i / (WHORLS - 1)) ** 0.97
            count = int(np.interp(v, [0, 0.6, 1], [10, 9, 6]))
            turn = rng.uniform(0, 2 * np.pi)
            for k in range(count):
                angle = turn + (k + rng.uniform(-0.25, 0.25)) * 2 * np.pi / count
                length = CROWN_RADIUS * (1 - v) ** 0.84 * rng.uniform(0.55, 1.18) + 0.006
                length *= 1 - 0.35 * np.exp(-v / 0.03)
                height = min(0.985, v + rng.uniform(-0.011, 0.011))
                boughs.append((np.sin(angle), np.cos(angle), height, length, rng.uniform(-1, 1)))
        # From the far side of the trunk to the near one, and from the foot up within a side.
        boughs.sort(key=lambda b: (round(-b[1] * 3), -b[1] * b[3] - b[2] * 0.02))
        for bough in boughs:
            self._bough(*bough)
        leader = [self._at(0, 0.97), self._at(0, 1.0)]
        self.draw.line(leader, fill=_paint(np.array([0.06, 0.12, 0.09])), width=4 * SUPER)
        return self.image.resize((TREE_W, TREE_H), Image.Resampling.LANCZOS)

    def _bough(self, ex: float, ey: float, v: float, length: float, quirk: float) -> None:
        """`ex`, `ey`: direction seen from above (y away from the viewer is negative)."""
        rng = self.rng
        # Young boughs at the top reach up, old ones hang.
        rise, droop = 0.05 + 0.55 * v * v + 0.10 * quirk, 0.62 - 0.42 * v + 0.06 * quirk
        behind = -ey
        lit = float(np.clip(0.56 - 0.62 * ex + 0.16 * ey, 0.10, 1.0))
        far = 0.55 if behind > 0.3 else 1.0
        snowy = rng.uniform(0.45, 1.0)
        steps = max(5, int(length / 0.0042))
        for j in range(steps):
            t = (j + 0.6) / steps
            x = t * length
            spot = (ex * x, v + rise * x - droop * x * t)
            fan = np.sin(np.pi * min(1, t**0.7 * 0.93 + 0.03))
            reach = length * 0.42 * fan * (1.05 - t * 0.55) * rng.uniform(0.7, 1.15) + 0.0045
            for side in (-1, 1) if rng.random() < 0.5 else (1, -1):
                hang = 0.42 + 0.45 * rng.random() * (1 - v)
                tip = (spot[0] + (ex * 0.62 - ey * side * 0.78) * reach, spot[1] - hang * reach)
                start, end = np.array(self._at(*spot)), np.array(self._at(*tip))
                glow = lit * (0.30 + 0.70 * t) * far
                self._twig(start, end, reach, glow * rng.uniform(0.65, 1.25), v)
                if rng.random() < snowy * (0.95 - 0.25 * t) * (0.9 if behind < 0.5 else 0.6):
                    light = float(np.clip(lit * (0.55 + 0.6 * rng.random()) * far, 0, 1)) ** 1.5
                    self._snow_on_twig(start, end, reach, light, v, t)
        for e in range(int(length / 0.0016)):
            if rng.random() > snowy * 0.75:
                continue
            t = e * 0.0016 / length
            x = t * length
            radius = (
                self.scale * (0.0022 + 0.0032 * rng.random()) * (1.15 - 0.8 * t) * (1 - 0.45 * v)
            )
            light = float(np.clip(lit * (0.55 + 0.6 * rng.random()) * far, 0, 1)) ** 1.5
            cx, cy = self._at(ex * x + rng.normal(0, 0.0016), v + rise * x - droop * x * t)
            box = [cx - radius * 1.4, cy - radius * 1.2, cx + radius * 1.4, cy + radius * 0.35]
            self.draw.ellipse(box, fill=_paint(self._snow_color(light)))

    def _twig(self, start: Array, end: Array, reach: float, light: float, v: float) -> None:
        rng = self.rng
        green = np.array([0.030, 0.085, 0.075]) * (0.55 + 1.5 * light)
        green = green + np.array([0.15, 0.158, 0.071]) * light * light
        bright, plain, dark = _paint(green * 1.55), _paint(green), _paint(green * 0.62)
        self.draw.line(
            [tuple(start), tuple(end)], fill=dark, width=int(max(2, self.scale * 0.0011))
        )
        along = (end - start) / (np.hypot(*(end - start)) + 1e-6)
        needle = self.scale * 0.0042 * (1 - 0.25 * v)
        count = max(4, int(reach * self.scale / (3.1 * SUPER)))
        for c in range(count):
            u = (c + rng.random()) / count
            x, y = start + (end - start) * u
            for side in (-1, 1):
                turn = side * rng.uniform(0.45, 1.05)
                size = needle * rng.uniform(0.6, 1.15) * (1.1 - 0.4 * u)
                dx = (along[0] * np.cos(turn) - along[1] * np.sin(turn)) * size
                dy = (along[1] * np.cos(turn) + along[0] * np.sin(turn)) * size + size * 0.18
                shade = (bright if side * along[0] < 0 else dark) if rng.random() < 0.6 else plain
                self.draw.line([(x, y), (x + dx, y + dy)], fill=shade, width=SUPER)

    def _snow_on_twig(
        self, start: Array, end: Array, reach: float, light: float, v: float, t: float
    ) -> None:
        rng = self.rng
        first, last = rng.uniform(0, 0.25), rng.uniform(0.55, 0.98)
        radius = self.scale * (0.0016 + 0.0030 * rng.random() * (1 - 0.5 * v)) * (1.1 - 0.3 * t)
        color = self._snow_color(light)
        lumps = max(2, int(reach * self.scale * (last - first) / (radius * 0.8)))
        for e in range(lumps):
            x, y = start + (end - start) * (first + (last - first) * e / lumps)
            r = radius * np.sin(np.pi * (e + 0.7) / (lumps + 0.6)) ** 0.5 * rng.uniform(0.75, 1.15)
            under = [x - r * 1.25, y - r * 1.35, x + r * 1.25, y + r * 0.55]
            self.draw.ellipse(under, fill=_paint(color * 0.72))
            self.draw.ellipse([x - r * 1.2, y - r * 1.5, x + r, y + r * 0.15], fill=_paint(color))


def _paint_spruce(seed: int) -> Array:
    """Premultiplied, because the graphics card blends neighbouring pixels."""
    return np.asarray(_Spruce(seed).paint().convert("RGBa"), dtype=np.uint8)


# ---------------------------------------------------------------- the scenes


def _scene(
    name: str, scene: int, size: tuple[int, int], samples: int, extra: list[Array]
) -> tuple[Array, Array]:
    source = f"#define SCENE {scene}\n" + shader(name)
    return picture(render(source, *size, samples, [_noise_texture(), *extra]), exposure=0.52)


def build_lake() -> None:
    with ProcessPoolExecutor(TREE_KINDS) as pool:
        trees = (
            np.concatenate(list(pool.map(_paint_spruce, range(1, TREE_KINDS + 1))), axis=1) / 255
        )
    color, _ = _scene("frozen_lake.glsl", SCENE_LAKE, (LAKE_W, LAKE_H), 90, [trees])
    _save(color, _THEME_DIR / "lake.webp", quality=64)


# The ice knight from the side, (forward, height), in king heights.
_HORSE = [(-.15, .14), (-.17, .24), (-.175, .34), (-.155, .44), (-.115, .53), (-.06, .60), (-.01, .635), (.005, .70),
          (.035, .65), (.065, .615), (.10, .565), (.14, .50), (.185, .435), (.215, .39), (.215, .355), (.185, .335),
          (.15, .345), (.12, .375), (.085, .385), (.05, .375), (.045, .34), (.075, .29), (.11, .23), (.13, .14)]  # fmt: skip
_HORSE_PX, _HORSE_SPAN, _HORSE_FOOT = 512, 0.64, 0.10


def _smooth_outline(points: list[tuple[float, float]], steps: int = 10) -> Array:
    """A closed Catmull-Rom curve through the points."""
    p = np.array(points)
    a, b, c, d = np.roll(p, 1, 0), p, np.roll(p, -1, 0), np.roll(p, -2, 0)
    t = np.linspace(0, 1, steps, endpoint=False)[None, :, None]
    a, b, c, d = (q[:, None, :] for q in (a, b, c, d))
    curve = (
        2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3
    )
    return (curve / 2).reshape(-1, 2)


def _horse_field() -> Array:
    """The knight's head for the shader: distance to its outline (r) and the carved relief (g)."""
    n = _HORSE_PX

    def spot(x: float, y: float) -> tuple[float, float]:
        return (x / _HORSE_SPAN + 0.5) * n, (1 - (y - _HORSE_FOOT) / _HORSE_SPAN) * n

    outline = np.array([spot(x, y) for x, y in _smooth_outline(_HORSE)])
    yy, xx = np.mgrid[0:n, 0:n] + 0.5
    best, inside = np.full((n, n), 1e9), np.zeros((n, n), bool)
    for (ax, ay), (bx, by) in zip(np.roll(outline, 1, 0), outline, strict=True):
        ex, ey, wx, wy = bx - ax, by - ay, xx - ax, yy - ay
        t = np.clip((wx * ex + wy * ey) / (ex * ex + ey * ey + 1e-9), 0, 1)
        best = np.minimum(best, np.hypot(wx - t * ex, wy - t * ey))
        if ey:
            inside ^= (yy >= min(ay, by)) & (yy < max(ay, by)) & (wx < wy * ex / ey)
    relief = Image.new("L", (n, n), 128)
    draw = ImageDraw.Draw(relief)

    def bump(x: float, y: float, rx: float, ry: float, height: int) -> None:
        cx, cy = spot(x, y)
        draw.ellipse([cx - rx * n, cy - ry * n, cx + rx * n, cy + ry * n], fill=height)

    bump(0.015, 0.47, 0.11, 0.10, 205)  # jaw
    bump(0.165, 0.385, 0.055, 0.05, 185)  # muzzle
    for k in range(7):  # locks of the mane
        u = k / 6
        x, y = spot(-0.16 + 0.13 * u * u, 0.24 + 0.36 * u)
        draw.line([(x, y), (x + 0.13 * n, y + 0.05 * n)], fill=60, width=11)
    bump(0.055, 0.525, 0.024, 0.018, 30)  # eye
    carved = _blur(np.asarray(relief, dtype=float) / 255, 5) * 2 - 1
    distance = np.where(inside, -best, best) / n
    return np.dstack([distance, carved, np.zeros((n, n)), np.zeros((n, n))])


def build_corners() -> None:
    for scene, name in ((SCENE_LANTERN, "lantern"), (SCENE_CARVING, "carving")):
        size = (CORNER_PX, CORNER_PX)
        color, alpha = _scene("frozen_lake_corners.glsl", scene, size, 260, [_horse_field()])
        _save(color, _THEME_DIR / f"{name}.webp", quality=74, alpha=alpha)


def build_board() -> None:
    color, _ = _scene("frozen_lake.glsl", SCENE_BOARD, (BOARD_PX, BOARD_PX), 90, [])
    _save(color, _THEME_DIR / "board.webp", quality=72)
    color, _ = _scene("frozen_lake.glsl", SCENE_MINI, (MINI_PX, MINI_PX), 200, [])
    _save(color, _THEME_DIR / "board-mini.webp", quality=78)


# ---------------------------------------------------------------- snow and ice on the panels

# In CSS pixels, drawn at SNOW_SCALE. The cap is a border image: two rounded ends and a tile.
CAP_W, CAP_H, CAP_END, SNOW_SCALE = 360, 24, 30, 3
ICICLES_W, ICICLES_H = 480, 40


def _waves(x: Array, seed: int, height: float) -> Array:
    """A soft, periodic line over x in 0..1."""
    rng = np.random.default_rng(seed)
    line = np.zeros_like(x)
    for k in (2, 3, 5, 8, 13):
        line += np.sin(2 * np.pi * (k * x + rng.random())) / k**0.55
    return line / np.abs(line).max() * height


def build_snow() -> None:
    k = SNOW_SCALE
    width, height = (CAP_W + 2 * CAP_END) * k, CAP_H * k
    y, x = (np.mgrid[0:height, 0:width] + 0.5) / k
    u = (x - CAP_END) / CAP_W
    top, bottom = 6.0 + _waves(u, 3, 2.6), 16.5 + _waves(u, 11, 3.4)
    # The ends round off and hang over the panel's corner a little.
    for far in (x, x[:, ::-1]):
        end = np.clip(1 - far / 17, 0, 1)
        top = top + 11 * end**2.4
        bottom = (
            bottom + 2.6 * np.exp(-(((far - 9) / 6) ** 2)) - 7 * np.clip(1 - far / 5, 0, 1) ** 2
        )
    thick = np.maximum(bottom - top, 0.1)
    alpha = np.clip((y - top) * k * 0.8 + 0.5, 0, 1) * np.clip((bottom - y) * k * 0.8 + 0.5, 0, 1)
    v = np.clip((y - top) / thick, 0, 1)
    lumps = _noise(2048, 2.4, 5)[:height, :width] - 0.5
    tone = 1 - 0.95 * _smooth(0.45, 1.0, v) + 0.45 * lumps + 0.25 * np.gradient(top, axis=1) * k
    color = _ramp(
        np.clip(tone, 0, 1), [(0, "#a9cddd"), (0.35, "#dcecf3"), (0.7, "#ffffff"), (1, "#ffffff")]
    )
    _save(color, _THEME_DIR / "snowcap.webp", quality=88, alpha=alpha)

    rng = np.random.default_rng(4)
    over = 2 * k
    w, h = ICICLES_W * over, ICICLES_H * over
    body, core = Image.new("L", (w, h), 0), Image.new("L", (w, h), 0)
    on_body, on_core = ImageDraw.Draw(body), ImageDraw.Draw(core)
    on_body.rectangle([0, 0, w, 2.5 * over], fill=255)
    at = 0.0
    while at < ICICLES_W - 6:
        span = rng.uniform(6, 16)
        length = rng.uniform(3, 8) if rng.random() < 0.8 else rng.uniform(13, 34)
        steps = np.linspace(0, 1, 26)
        # Each year's melt leaves a ripple down the icicle.
        half = (
            span
            * 0.5
            * (1 - steps) ** (0.75 + 0.5 * rng.random())
            * (1 + 0.10 * np.sin(steps * length * 1.4))
        )
        middle = at + span / 2 + rng.uniform(-0.6, 0.6) * steps
        left = [
            ((m - r) * over, (1.5 + length * s) * over)
            for m, r, s in zip(middle, half, steps, strict=True)
        ]
        right = [
            ((m + r) * over, (1.5 + length * s) * over)
            for m, r, s in zip(middle, half, steps, strict=True)
        ]
        on_body.polygon(left + right[::-1], fill=255)
        shine = [
            ((m - r * 0.55) * over, (1.5 + length * s) * over)
            for m, r, s in zip(middle, half, steps, strict=True)
        ]
        on_core.line(shine[:21], fill=255, width=max(2, int(span * over * 0.14)))
        at += span * 0.94
    size = (ICICLES_W * k, ICICLES_H * k)
    solid, shine = (
        np.asarray(i.resize(size, Image.Resampling.LANCZOS), dtype=float) / 255
        for i in (body, core)
    )
    depth = np.linspace(0, 1, size[1])[:, None] * np.ones(size[0])
    rim = solid * (1 - _blur(solid, 2.2)) * 2.4
    color = _ramp(np.clip(depth * 1.1, 0, 1), [(0, "#f4fafc"), (0.3, "#c4e1ec"), (1, "#86bfd6")])
    color = color * (1 - 0.42 * np.clip(rim, 0, 1))[..., None]
    color = 1 - (1 - color) * (1 - 0.95 * shine[..., None])
    _save(color, _THEME_DIR / "icicles.webp", quality=88, alpha=solid * (0.96 - 0.30 * depth))


# ---------------------------------------------------------------- pieces


def _piece_svg(kind: str, white: bool) -> str:
    """White ice full of air, or black ice: clear and dark, with the light caught in its foot."""
    shapes = "".join(f'<path d="{d}"/>' for d in _SHAPES[kind])
    if white:
        body = [("0", "#ffffff"), (".45", "#f3fafc"), (".8", "#cfe5ee"), ("1", "#a3c9da")]
        outline, trim, shade, shine, bounce = "#173f54", "#5a94ad", "#5f9db8", ".55", "#ffffff"
        flaw, flaw_opacity = "#8fbccf", ".55"
    else:
        body = [("0", "#34667c"), (".28", "#153d50"), (".7", "#0a2636"), ("1", "#23596f")]
        outline, trim, shade, shine, bounce = "#04141d", "#8fcbe0", "#01090e", ".95", "#6fb9d4"
        flaw, flaw_opacity = "#a9dcec", ".38"
    stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in body)
    # Healed cracks inside the block.
    cracks = (
        "M8 30L17 24L19 15L27 9M17 24L25 27L38 22M25 27L28 36M12 40L20 34L25 27M30 13L33 19L38 22"
    )
    knight_eye = (
        f'<path d="{_KNIGHT_EYE}" fill="{outline if white else "#d8f1f8"}"/>' if kind == "N" else ""
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45" width="180" height="180">'
        "<defs>"
        f'<linearGradient id="b" x1=".25" y1="0" x2=".7" y2="1">{stops}</linearGradient>'
        f'<clipPath id="c">{shapes}</clipPath>'
        '<filter id="s" x="-30%" y="-30%" width="170%" height="170%"><feGaussianBlur stdDeviation="1"/></filter>'
        '<filter id="m" x="-5%" y="-5%" width="110%" height="110%">'
        '<feGaussianBlur in="SourceAlpha" stdDeviation="1.3" result="h"/>'
        '<feOffset in="h" dx="-1.3" dy="-1.6" result="o"/>'
        '<feComposite in="SourceAlpha" in2="o" operator="out" result="e"/>'
        f'<feFlood flood-color="{shade}" flood-opacity=".6"/><feComposite in2="e" operator="in" result="shade"/>'
        '<feOffset in="h" dx="1.0" dy="1.2" result="q"/>'
        '<feComposite in="SourceAlpha" in2="q" operator="out" result="l"/>'
        f'<feFlood flood-color="{bounce}" flood-opacity=".75"/><feComposite in2="l" operator="in" result="edge"/>'
        f'<feSpecularLighting in="h" surfaceScale="5" specularConstant="{shine}" specularExponent="38" '
        'lighting-color="#ffffff" result="g"><feDistantLight azimuth="222" elevation="46"/></feSpecularLighting>'
        '<feComposite in="g" in2="SourceAlpha" operator="in" result="gloss"/>'
        '<feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="shade"/><feMergeNode in="edge"/>'
        '<feMergeNode in="gloss"/></feMerge></filter></defs>'
        '<g stroke-linejoin="round" stroke-linecap="round">'
        f'<g filter="url(#s)" transform="translate(1.4 1.6)" opacity=".5" fill="#0d3a50" stroke="#0d3a50" stroke-width="1.5">{shapes}</g>'
        f'<g filter="url(#m)"><g fill="url(#b)">{shapes}</g><g clip-path="url(#c)">'
        f'<path d="{cracks}" fill="none" stroke="{flaw}" stroke-width=".7" opacity="{flaw_opacity}"/></g></g>'
        f'<g fill="none" stroke="{outline}" stroke-width="1.35">{shapes}</g>'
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
    "lake": build_lake,
    "corners": build_corners,
    "board": build_board,
    "snow": build_snow,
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
