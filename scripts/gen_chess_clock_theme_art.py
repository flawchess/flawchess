"""Generate the art of the "Chess Clock" app theme (a playing hall just before the round starts).

Everything is procedural: no network, no API key, no third-party pictures. Fixed seeds, so a rerun
gives the same pictures. Outputs are committed, because the build has no Python step:

    frontend/src/assets/themes/chess-clock/hall.webp        rows of set-up boards (page backdrop)
    frontend/src/assets/themes/chess-clock/turn-*.webp      its clocks with one side's display dark
    frontend/src/assets/themes/chess-clock/digital.webp     digital clock, lower left page corner
    frontend/src/assets/themes/chess-clock/colon.webp       its blinking colon, same frame
    frontend/src/assets/themes/chess-clock/mechanical.webp  wooden clock, lower right page corner
    frontend/src/assets/themes/chess-clock/housing.webp     tileable moulded plastic, see-through
    frontend/src/assets/themes/chess-clock/vinyl.webp       the board: a printed roll-up mat
    frontend/src/assets/themes/chess-clock/vinyl-mini.webp  the same for mini boards
    frontend/src/assets/themes/chess-clock/pieces/*.svg     moulded plastic pieces
    frontend/src/assets/themes/chess-clock/lcd.woff2        seven-segment digits

The hall and the clocks are 3D: signed distance fields, ray marched on most cores (some minutes
in all). The font needs fontTools, which the project does not depend on:

    uv run --with fonttools --with brotli python -m scripts.gen_chess_clock_theme_art [hall|turns|clocks|housing|vinyl|pieces|font ...]
"""

from __future__ import annotations

import argparse
import math
import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import cache, partial
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scripts.gen_exile_theme_art import (
    _ASSETS,
    _KNIGHT_EYE,
    _SHAPES,
    _TRIM,
    BOARD_SQUARES,
    Array,
    _blur,
    _noise,
    _rgb,
    _sample,
    _save,
    _smooth,
)
from scripts.gen_old_library_theme_art import _wood

_THEME_DIR = _ASSETS / "themes" / "chess-clock"
_PIECES_DIR = _THEME_DIR / "pieces"

HALL_W, HALL_H = 1600, 1000
HALL_PASSES = 32
CLOCK_W, CLOCK_H = 640, 480
CLOCK_PASSES = 40
HOUSING_PX = 256
VINYL_PX = 1600
MINI_PX = 480

LCD = "#bccbb0"
LCD_INK = "#13201d"
BOARD_LIGHT = "#d2dbcd"
BOARD_DARK = "#668c90"


# ---------------------------------------------------------------- seven segments

# A digit is 0.56 wide and 1 high, y down. Segments a-g as pointed bars.
_SEG_W, _SEG_T, _SEG_GAP = 0.60, 0.17, 0.014
_SEGMENTS = {
    "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg",
    "6": "acdefg", "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g",
}  # fmt: skip
LCD_SLANT = 0.07


def _bar(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    """A pointed bar between two joints; horizontal or vertical."""
    h = _SEG_T / 2
    if y0 == y1:
        a, b = x0 + _SEG_GAP, x1 - _SEG_GAP
        return [
            (a, y0),
            (a + h, y0 - h),
            (b - h, y0 - h),
            (b, y0),
            (b - h, y0 + h),
            (a + h, y0 + h),
        ]
    a, b = y0 + _SEG_GAP, y1 - _SEG_GAP
    return [(x0, a), (x0 + h, a + h), (x0 + h, b - h), (x0, b), (x0 - h, b - h), (x0 - h, a + h)]


def _segment_shapes(char: str) -> list[list[tuple[float, float]]]:
    h = _SEG_T / 2
    left, right, top, mid, low = h, _SEG_W - h, h, 0.5, 1 - h
    bars = {
        "a": _bar(left, top, right, top),
        "b": _bar(right, top, right, mid),
        "c": _bar(right, mid, right, low),
        "d": _bar(left, low, right, low),
        "e": _bar(left, mid, left, low),
        "f": _bar(left, top, left, mid),
        "g": _bar(left, mid, right, mid),
    }
    return [bars[s] for s in _SEGMENTS[char]]


def _lean(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    return [(x + (0.5 - y) * LCD_SLANT, y) for x, y in points]


def _box_shape(cx: float, cy: float, half: float) -> list[tuple[float, float]]:
    return [
        (cx - half, cy - half),
        (cx + half, cy - half),
        (cx + half, cy + half),
        (cx - half, cy + half),
    ]


def _draw_time(
    draw: ImageDraw.ImageDraw, x: float, y: float, size: float, text: str, ink: int, colon: int
) -> None:
    for char in text:
        shapes = (
            [_box_shape(0.13, 0.3, 0.07), _box_shape(0.13, 0.7, 0.07)]
            if char == ":"
            else _segment_shapes(char)
        )
        for shape in shapes:
            points = [(x + px * size, y + py * size) for px, py in _lean(shape)]
            draw.polygon(points, fill=colon if char == ":" else ink)
        x += (0.26 if char == ":" else 0.76) * size


def build_font() -> None:
    """Digits as wide as each other, so the unlit segments (a row of 8s) sit exactly behind them."""
    from fontTools.fontBuilder import FontBuilder  # ty: ignore[unresolved-import]  # see module docstring
    from fontTools.pens.ttGlyphPen import TTGlyphPen  # ty: ignore[unresolved-import]

    cap = 700.0

    def glyph(shapes: list[list[tuple[float, float]]], left: float = 0.08) -> Any:
        pen = TTGlyphPen(None)
        for shape in shapes:
            points = [(round((x + left) * cap), round((1 - y) * cap)) for x, y in _lean(shape)]
            pen.moveTo(points[0])
            for point in points[1:]:
                pen.lineTo(point)
            pen.closePath()
        return pen.glyph()

    def ring(cx: float, cy: float) -> list[list[tuple[float, float]]]:
        r, t = 0.15, 0.075
        return [
            _bar_raw(cx - r, cy - r, cx + r, cy - r + t),
            _bar_raw(cx - r, cy + r - t, cx + r, cy + r),
            _bar_raw(cx - r, cy - r + t, cx - r + t, cy + r - t),
            _bar_raw(cx + r - t, cy - r + t, cx + r, cy + r - t),
        ]

    names = {str(d): f"d{d}" for d in range(10)} | {
        ":": "colon",
        ".": "period",
        "-": "hyphen",
        "%": "percent",
    }
    shapes = {names[c]: glyph(_segment_shapes(c)) for c in _SEGMENTS}
    shapes["colon"] = glyph([_box_shape(0.07, 0.3, 0.075), _box_shape(0.07, 0.7, 0.075)], 0.09)
    shapes["period"] = glyph([_box_shape(0.07, 0.93, 0.07)], 0.06)
    slash = [(0.52, 0.0), (0.62, 0.0), (0.16, 1.0), (0.06, 1.0)]
    shapes["percent"] = glyph([slash, *ring(0.16, 0.2), *ring(0.54, 0.8)])
    shapes[".notdef"] = shapes["space"] = TTGlyphPen(None).glyph()
    widths = dict.fromkeys(shapes, round(0.78 * cap)) | {
        "colon": round(0.32 * cap), "period": round(0.26 * cap), "space": round(0.3 * cap),
        "percent": round(0.82 * cap),
    }  # fmt: skip

    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(list(shapes))
    builder.setupCharacterMap({ord(c): n for c, n in names.items()} | {32: "space"})
    builder.setupGlyf(shapes)
    # The side bearing has to be the glyph's own left edge, or a 1 moves off its unlit segments.
    left = {
        name: min((x for x, _ in shape.coordinates), default=0) for name, shape in shapes.items()
    }
    builder.setupHorizontalMetrics({name: (width, left[name]) for name, width in widths.items()})
    builder.setupHorizontalHeader(ascent=900, descent=-200)
    builder.setupNameTable({"familyName": "FlawChess LCD", "styleName": "Regular"})
    builder.setupOS2(
        sTypoAscender=900,
        sTypoDescender=-200,
        usWinAscent=900,
        usWinDescent=200,
        sCapHeight=700,
        sxHeight=700,
    )
    builder.setupPost()
    # The default is the build time; a fixed one keeps reruns identical.
    builder.font["head"].created = builder.font["head"].modified = 0
    builder.font.recalcTimestamp = False
    builder.font.flavor = "woff2"
    path = _THEME_DIR / "lcd.woff2"
    path.parent.mkdir(parents=True, exist_ok=True)
    builder.save(path)
    print(f"{path.relative_to(_ASSETS)}  {path.stat().st_size} bytes")


def _bar_raw(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# ---------------------------------------------------------------- distance fields

F = np.float32
Sdf = Callable[[Array], Array]
FAR = F(1e3)


def _length(*parts: Array) -> Array:
    return np.sqrt(sum(p * p for p in parts))


def _box(x: Array, y: Array, z: Array, half: tuple[float, float, float], r: float = 0.0) -> Array:
    """A box around the origin with rounded edges; `half` includes the rounding."""
    qx, qy, qz = (np.abs(v) - h + r for v, h in zip((x, y, z), half, strict=True))
    outside = _length(np.maximum(qx, 0), np.maximum(qy, 0), np.maximum(qz, 0))
    return outside + np.minimum(np.maximum(np.maximum(qx, qy), qz), 0) - r


def _rod(radial: Array, along: Array, radius: float, half: float, r: float = 0.0) -> Array:
    """A cylinder with rounded rims, from the distance to its axis and the position along it."""
    dx, dy = radial - radius + r, np.abs(along) - half + r
    return _length(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - r


def _polygon(x: Array, y: Array, corners: list[tuple[float, float]]) -> Array:
    """Signed distance to a closed polygon."""
    best = np.full(x.shape, 1e9, F)
    inside = np.zeros(x.shape, bool)
    for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1], strict=True):
        ex, ey = bx - ax, by - ay
        wx, wy = x - F(ax), y - F(ay)
        t = np.clip((wx * F(ex) + wy * F(ey)) / F(ex * ex + ey * ey), 0, 1)
        best = np.minimum(best, (wx - t * F(ex)) ** 2 + (wy - t * F(ey)) ** 2)
        if ey != 0:
            crosses = (y >= min(ay, by)) & (y < max(ay, by)) & (wx < wy * F(ex / ey))
            inside ^= crosses
    return np.where(inside, -1, 1) * np.sqrt(best)


# Staunton pieces turned on a lathe: (radius, height) from the foot up, in king heights.
_FOOT = [(0.0, 0.0), (0.20, 0.0), (0.205, 0.05), (0.17, 0.075), (0.175, 0.11), (0.13, 0.14)]
_PROFILES: dict[str, list[tuple[float, float]]] = {
    "P": [*_FOOT, (0.075, 0.24), (0.06, 0.33), (0.115, 0.345), (0.115, 0.365), (0.06, 0.38), (0.085, 0.41),
          (0.10, 0.45), (0.085, 0.50), (0.05, 0.53), (0.0, 0.54)],
    "R": [*_FOOT, (0.105, 0.22), (0.095, 0.40), (0.14, 0.42), (0.145, 0.45), (0.145, 0.56), (0.095, 0.56),
          (0.09, 0.51), (0.0, 0.51)],
    "N": [*_FOOT, (0.13, 0.19), (0.0, 0.2)],
    "B": [*_FOOT, (0.085, 0.26), (0.06, 0.44), (0.12, 0.455), (0.12, 0.475), (0.07, 0.49), (0.075, 0.50),
          (0.10, 0.56), (0.085, 0.64), (0.035, 0.71), (0.04, 0.74), (0.0, 0.77)],
    "Q": [*_FOOT, (0.10, 0.28), (0.07, 0.56), (0.13, 0.575), (0.13, 0.595), (0.08, 0.61), (0.085, 0.66),
          (0.14, 0.79), (0.115, 0.795), (0.06, 0.81), (0.045, 0.84), (0.0, 0.86)],
    "K": [*_FOOT, (0.105, 0.28), (0.075, 0.58), (0.135, 0.595), (0.135, 0.615), (0.085, 0.63), (0.09, 0.68),
          (0.135, 0.82), (0.12, 0.84), (0.05, 0.87), (0.0, 0.88)],
}  # fmt: skip
_KINDS = "PRNBQK"
# The knight's head from the side, (forward, height), in king heights.
_HORSE = [(-0.13, 0.17), (-0.15, 0.33), (-0.11, 0.48), (-0.03, 0.59), (0.02, 0.66), (0.05, 0.60), (0.11, 0.54),
          (0.20, 0.43), (0.21, 0.38), (0.16, 0.35), (0.07, 0.39), (0.05, 0.36), (0.11, 0.26), (0.13, 0.17)]  # fmt: skip
_CELLS_R, _CELLS_H, _CELL = 64, 170, 0.0065


@cache
def _lathe_tables() -> Array:
    """Signed distance of every profile on a grid (kind, height, radius), so a lookup is cheap."""
    r, h = np.meshgrid(np.arange(_CELLS_R) * _CELL, np.arange(_CELLS_H) * _CELL)
    r, h = r.astype(F), h.astype(F)
    # Closed along the axis well inside, or the axis would count as a surface.
    return np.stack(
        [
            _polygon(r, h, [*_PROFILES[k][1:], (-0.3, _PROFILES[k][-1][1]), (-0.3, 0.0)])
            for k in _KINDS
        ]
    )


def _piece(kind: Array, x: Array, y: Array, z: Array, facing: Array | float = 1.0) -> Array:
    """Distance to pieces on their own feet, in king heights. `facing`: the knights' z direction."""
    radial = _length(x, z)
    gr = np.clip(radial / _CELL, 0, _CELLS_R - 1.001)
    gh = np.clip(y / _CELL, 0, _CELLS_H - 1.001)
    i, j = gr.astype(np.int32), gh.astype(np.int32)
    fr, fh = gr - i, gh - j
    flat = _lathe_tables().reshape(-1)
    at = (kind * _CELLS_H + j) * _CELLS_R + i
    d = (flat[at] * (1 - fr) + flat[at + 1] * fr) * (1 - fh) + (
        flat[at + _CELLS_R] * (1 - fr) + flat[at + _CELLS_R + 1] * fr
    ) * fh
    # Beyond the table the clamped value plus the way back to it is a safe step.
    d = d + np.maximum(radial - (_CELLS_R - 1.001) * _CELL, 0) * F(0.7) + np.maximum(-y, 0) * F(0.7)
    cross = np.minimum(
        _box(x, y - 0.93, z, (0.017, 0.065, 0.017), 0.005),
        _box(x, y - 0.945, z, (0.045, 0.017, 0.017), 0.005),
    )
    d = np.where(kind == 5, np.minimum(d, cross), d)
    knight = kind == 2
    if knight.any():
        side = _polygon(
            z[knight] * (facing[knight] if isinstance(facing, np.ndarray) else F(facing)),
            y[knight],
            _HORSE,
        )
        width = np.abs(x[knight]) - (F(0.095) - F(0.08) * np.clip(y[knight] - F(0.3), 0, 0.5))
        head = (
            _length(np.maximum(side + F(0.02), 0), np.maximum(width + F(0.02), 0))
            + np.minimum(np.maximum(side, width) + F(0.02), 0)
            - F(0.02)
        )
        d[knight] = np.minimum(d[knight], head * F(0.9))
    return d


# ---------------------------------------------------------------- ray marching


def _march(sdf: Sdf, origin: Array, ray: Array, reach: float, steps: int, near: float) -> Array:
    """Distance along each ray to the first surface; `reach` where there is none."""
    t = np.zeros(len(ray), F)
    active = np.arange(len(ray))
    for _ in range(steps):
        d = sdf(origin[active] + ray[active] * t[active, None])
        t[active] += d
        active = active[(d > near * (1 + t[active])) & (t[active] < reach)]
        if len(active) == 0:
            break
    return np.minimum(t, F(reach))


def _normal(sdf: Sdf, p: Array, eps: float) -> Array:
    corners = np.array([[1, -1, -1], [-1, -1, 1], [-1, 1, -1], [1, 1, 1]], F)
    n = sum(corner * sdf(p + corner * F(eps))[:, None] for corner in corners)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)


def _occlusion(sdf: Sdf, p: Array, n: Array, reach: float) -> Array:
    """How open the surface is, 0..1: how far the scene is along the normal, against how far it could be."""
    dark = np.zeros(len(p), F)
    for step in (0.25, 0.55, 1.0):
        dark += (
            np.maximum(F(step * reach) - sdf(p + n * F(step * reach)), 0)
            / F(reach * step)
            * F(0.45)
        )
    return np.clip(1 - dark, 0, 1)


def _reflect(ray: Array, n: Array) -> Array:
    return ray - 2 * np.sum(ray * n, axis=1, keepdims=True) * n


def _passes(frame: Callable[[int], Array], count: int) -> Array:
    """Mean of `count` noisy frames, rendered in parallel. `frame` must be picklable."""
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 4) - 4)) as pool:
        total = None
        for one in pool.map(frame, range(count)):
            total = one if total is None else total + one
    assert total is not None
    return total / count


def _tonemap(light: Array) -> Array:
    """Linear light to sRGB with a soft shoulder."""
    x = np.maximum(light, 0)
    x = x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14)
    return np.clip(x, 0, 1) ** (1 / 2.2)


def _linear(hex_color: str) -> Array:
    return (_rgb(hex_color) ** 2.2).astype(F)


# ---------------------------------------------------------------- the hall (meters)

ROW_X, ROW_STEP = 1.42, 2.65  # first row beside the aisle, and the next ones
PLACE_Z = 1.45  # from board to board along a row
TABLE_Y, TABLE_HALF = 0.74, 0.42
SQUARE = 0.0575
KING = 0.095
LAMP_Y = 3.4
_CLEAR_Y = 0.93  # nothing is higher
_START = "RNBQKBNR"
_START_KINDS = np.array([_KINDS.index(k) for k in _START], np.int32)


def _place(p: Array) -> tuple[Array, Array, Array]:
    """Which table row, and the position relative to the nearest board (mirrored across the aisle)."""
    x = np.abs(p[:, 0]) - F(ROW_X)
    row = np.maximum(np.round(x / F(ROW_STEP)), 0)
    z = p[:, 2] - F(0.9)
    return x - row * F(ROW_STEP), z - np.round(z / F(PLACE_Z)) * F(PLACE_Z), row


def _hall_parts(p: Array) -> list[Array]:
    x, z, row = _place(p)
    y = p[:, 1]
    # A ray may not step past the border of the repeated cell. On the aisle the mirrored row is next.
    edge = F(ROW_STEP / 2) - np.abs(x)
    edge = np.where((row == 0) & (x < 0), F(ROW_X * 2 - 0.95) + x, edge)
    guard = np.minimum(edge, F(PLACE_Z / 2) - np.abs(z)) + F(0.06)
    table = _length(
        np.maximum(np.abs(x) - F(TABLE_HALF - 0.02), 0),
        np.maximum(np.abs(y - F(0.45)) - F(0.27), 0),
    ) - F(0.02)
    top = y - F(TABLE_Y)
    board = _box(x, top - F(0.002), z, (0.27, 0.004, 0.27), 0.002)

    # Ranks run away from the aisle: White on one side of each table, Black on the other.
    rank = np.clip(np.floor(x / F(SQUARE)) + 4, 0, 7)
    file = np.clip(np.floor(z / F(SQUARE)) + 4, 0, 7)
    home = (rank <= 1) | (rank >= 6)
    kind = np.where((rank == 0) | (rank == 7), _START_KINDS[file.astype(np.int32)], 0).astype(
        np.int32
    )
    px = (x - (rank - F(3.5)) * F(SQUARE)) / F(KING)
    pz = (z - (file - F(3.5)) * F(SQUARE)) / F(KING)
    py = (top - F(0.006)) / F(KING)
    pieces = np.full(len(p), FAR, F)
    close = (top < 0.16) & (np.abs(x) < 0.3) & (np.abs(z) < 0.3)
    if close.any():
        d = _piece(
            kind[close], pz[close], py[close], px[close], np.where(rank[close] < 4, F(1), F(-1))
        )
        # The neighbor squares' pieces are not in this lookup: never step past the square's border.
        border = (F(0.5 * SQUARE / KING) - np.maximum(np.abs(px[close]), np.abs(pz[close]))) + F(
            0.08
        )
        pieces[close] = np.where(
            home[close], np.minimum(d, np.maximum(border, F(0.05))), np.maximum(border, F(0.05))
        ) * F(KING * 0.85)
    pieces = np.where(
        close,
        pieces,
        np.maximum(np.maximum(top - F(0.12), np.maximum(np.abs(x), np.abs(z)) - F(0.27)), F(0.03)),
    )

    # The clock stands beside the board with its display to the aisle's entrance, as arbiters want it.
    cy, cz = top - F(0.035), z - F(0.40)
    clock = _box(x, cy, cz + cy * F(0.35), (0.10, 0.035, 0.038), 0.012) * F(0.9)
    # Chairs on both sides.
    cx = np.abs(x) - F(0.74)
    chair = np.minimum(
        _box(cx + F(0.02), y - F(0.46), z, (0.2, 0.025, 0.21), 0.02),
        _box(cx - F(0.19) - (y - F(0.7)) * F(0.12), y - F(0.74), z, (0.018, 0.17, 0.2), 0.016),
    )
    legs = _box(cx, y - F(0.22), np.abs(z) - F(0.18), (0.012, 0.22, 0.012))
    return [y, table, board, pieces, clock, np.minimum(chair, legs), np.maximum(guard, F(0.03))]


def _hall_sdf(p: Array) -> Array:
    # Nothing is higher than the chairs, so most of a ray's way needs no closer look.
    d = p[:, 1] - F(_CLEAR_Y)
    low = np.flatnonzero(d < 0.05)
    if len(low):
        d[low] = np.minimum.reduce(_hall_parts(p[low]))
    return d


def _lamps(origin: Array, ray: Array) -> Array:
    """Light of the ceiling's panels along a ray: one long panel above every place."""
    up = np.maximum(ray[:, 1], 1e-4)
    t = (F(LAMP_Y) - origin[:, 1]) / up
    hit = origin + ray * t[:, None]
    x, z, _ = _place(hit)
    on = (np.abs(x) < 0.16) & (np.abs(z) < 0.52) & (ray[:, 1] > 0.01)
    return np.where(on, F(1), F(0)) * np.exp(-t * F(0.035))


def _hall_pass(index: int) -> Array:
    rng = np.random.default_rng(4000 + index)
    eye = np.array([0.0, 1.36, -0.9], F)
    focus, aperture = 3.0, 0.009
    pitch = math.radians(-8.0)
    u, v = np.meshgrid(np.arange(HALL_W), np.arange(HALL_H))
    span = math.tan(math.radians(74) / 2)
    sx = ((u + rng.random(u.shape)) / HALL_W * 2 - 1) * span
    sy = (1 - (v + rng.random(v.shape)) / HALL_H * 2) * span * HALL_H / HALL_W
    ray = np.stack([sx.ravel(), sy.ravel(), np.ones(sx.size)], axis=1)
    angle, radius = rng.random(len(ray)) * 2 * np.pi, np.sqrt(rng.random(len(ray))) * aperture
    lens = np.stack([np.cos(angle) * radius, np.sin(angle) * radius, np.zeros(len(ray))], axis=1)
    ray = ray * focus - lens
    c, s = math.cos(pitch), math.sin(pitch)
    turn = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])  # rows act on row vectors below
    ray, lens = ray @ turn, lens @ turn
    ray = (ray / np.linalg.norm(ray, axis=1, keepdims=True)).astype(F)
    origin = (eye + lens).astype(F)

    reach = 34.0
    t = _march(_hall_sdf, origin, ray, reach, 150, 0.0006)
    haze = _linear("#1b424a") * F(0.62)
    light = np.zeros((len(ray), 3), F)
    ceiling = np.where(
        ray[:, 1] > 0.01, (F(LAMP_Y) - origin[:, 1]) / np.maximum(ray[:, 1], 1e-4), FAR
    )
    sky = (t >= reach) | (ceiling < t)
    light[sky] = _lamps(origin[sky], ray[sky])[:, None] * _linear("#dff2ea") * F(2.6)
    t = np.where(sky, np.minimum(ceiling, F(reach)), t)

    hit = np.flatnonzero(~sky)
    p = origin[hit] + ray[hit] * t[hit, None]
    n = _normal(_hall_sdf, p, 0.0012)
    parts = np.stack(_hall_parts(p)[:-1])
    what = np.argmin(parts, axis=0)
    x, z, row = _place(p)

    rank, file = np.floor(x / F(SQUARE)) + 4, np.floor(z / F(SQUARE)) + 4
    on_board = (np.abs(x) < 4 * SQUARE) & (np.abs(z) < 4 * SQUARE)
    dark = (rank + file) % 2 == 0
    squares = np.where(on_board & dark, 1, 0)
    albedo = np.empty((len(hit), 3), F)
    gloss = np.zeros(len(hit), F)
    glow = np.zeros((len(hit), 3), F)
    white = x < 0
    lcd = (what == 4) & (n[:, 2] < -0.7) & (np.abs(x) < 0.084)
    looks: list[tuple[Array, Array, float]] = [
        (what == 0, _linear("#1b2d31"), 0.22),
        (what == 1, _linear("#34565b"), 0.03),
        ((what == 2) & (squares == 0), _linear("#a9b5a6"), 0.05),
        ((what == 2) & (squares == 1), _linear("#3f6c72"), 0.05),
        ((what == 3) & white, _linear("#efe6cf"), 0.5),
        ((what == 3) & ~white, _linear("#14201f"), 0.5),
        (what == 4, _linear("#173a41"), 0.3),
        (what == 5, _linear("#10191b"), 0.12),
    ]
    for where, color, shine in looks:
        albedo[where], gloss[where] = color, shine
    # Two dark numbers on the lit display.
    digits = (np.abs(np.abs(x) - 0.042) < 0.028) & (np.abs(p[:, 1] - TABLE_Y - 0.036) < 0.014)
    glow[lcd] = _linear("#cfe3bd") * F(1.15)
    glow[lcd & digits] *= F(0.35)

    # Lamp light: one random point of the panel above, so shadows come out soft.
    column = np.sign(p[:, 0]) * (F(ROW_X) + row * F(ROW_STEP))
    center = p[:, 2] - z
    target = np.stack([
        column + (rng.random(len(p)) - 0.5) * 0.5,
        np.full(len(p), LAMP_Y - 0.1),
        center + (rng.random(len(p)) - 0.5) * 1.2,
    ], axis=1)  # fmt: skip
    to_lamp = target - p
    distance = np.linalg.norm(to_lamp, axis=1, keepdims=True)
    to_lamp = (to_lamp / distance).astype(F)
    start = (p + n * F(0.004)).astype(F)
    facing = np.maximum(np.sum(n * to_lamp, axis=1), 0)
    lit = np.zeros(len(p), F)
    front = np.flatnonzero(facing > 0)
    lit[front] = (_march(_hall_sdf, start[front], to_lamp[front], 1.3, 40, 0.0006) >= 1.29).astype(
        F
    )
    cone = np.clip(to_lamp[:, 1], 0, 1) ** 5
    direct = facing * lit * cone * F(1.9) / (distance[:, 0] / F(2.6)) ** 2
    ambient = _occlusion(_hall_sdf, p, n, 0.12) * (F(0.15) + F(0.18) * (n[:, 1] * F(0.5) + F(0.5)))
    mirror = (
        _reflect(ray[hit], n)
        + rng.standard_normal((len(p), 3)).astype(F)
        * np.where(what == 0, F(0.07), F(0.03))[:, None]
    )
    fresnel = gloss * (F(0.12) + F(0.88) * np.clip(1 + np.sum(ray[hit] * n, axis=1), 0, 1) ** 4)
    light[hit] = (
        albedo * (direct[:, None] * _linear("#fff4dc") + ambient[:, None] * _linear("#8fc6cc"))
        + (fresnel * _lamps(p, mirror) * F(3))[:, None] * _linear("#eaf6ee")
        + glow
    )
    fog = np.exp(-t * F(0.075))[:, None]
    return (np.minimum(light, 6) * fog + haze * (1 - fog)).reshape(HALL_H, HALL_W, 3)


def build_hall() -> None:
    light = _passes(_hall_pass, HALL_PASSES)
    # Bright things bleed into the haze.
    peak = np.clip(light - 0.55, 0, 2) / 2
    bloom = sum(
        np.dstack([_blur(peak[..., c], r) for c in range(3)]) * w
        for r, w in ((6, 0.5), (28, 0.8), (90, 1.0))
    )
    _save(_tonemap((light + bloom) * 0.95), _THEME_DIR / "hall.webp", quality=66)


# The displays of the two clocks nearest to the viewer on the left, in pixels of hall.webp: top left,
# top right, bottom right, bottom left. The right half of the hall is its mirror image.
_DISPLAYS = {
    "near": [(76.5, 617.0), (159.5, 617.0), (165.5, 647.0), (84.5, 647.0)],
    "far": [(360.5, 512.0), (412.5, 512.0), (416.0, 531.8), (364.5, 531.8)],
}


def build_turns() -> None:
    """Covers for hall.webp, in its frame: a clock with the display of the side not to move dark."""
    hall = np.asarray(Image.open(_THEME_DIR / "hall.webp").convert("RGB"), dtype=float) / 255
    # The displays are the only greenish thing there, so pieces in front of one stay as they are.
    display = np.clip((hall[..., 1] - hall[..., 0]) / 0.05, 0, 1)
    display *= np.clip((hall[..., 0] - 0.35) / 0.15, 0, 1)
    for name, corners in _DISPLAYS.items():
        a, b, c, d = (np.array(corner) for corner in corners)
        halves = {
            "left": [a, (a + b) / 2, (c + d) / 2, d],
            "right": [(a + b) / 2, b, c, (c + d) / 2],
        }
        for side, quad in halves.items():
            mask = Image.new("L", (HALL_W, HALL_H), 0)
            ImageDraw.Draw(mask).polygon([tuple(p) for p in quad], fill=255)
            cover = np.asarray(mask, dtype=float) / 255 * display * 0.68
            cover = np.maximum(cover, cover[:, ::-1])
            ink = np.broadcast_to(_rgb("#1a3a33"), (HALL_H, HALL_W, 3))
            _save(ink, _THEME_DIR / f"turn-{name}-{side}.webp", quality=60, alpha=cover)


# ---------------------------------------------------------------- the two clocks (centimeters)


@dataclass(frozen=True)
class _Shot:
    """A product shot: the camera looks at `target` from `eye`."""

    eye: tuple[float, float, float]
    target: tuple[float, float, float]
    fov: float


_DIGITAL_SHOT = _Shot((9.5, 15.0, -36.0), (0.5, 3.9, 0.0), 31.0)
_MECHANICAL_SHOT = _Shot((-8.5, 13.0, -36.0), (-0.9, 5.6, 0.0), 35.0)

# The digital clock from the side, (z, y): foot, lip, sloping face, back.
_CASE = [
    (-3.4, 0.55),
    (-3.9, 0.9),
    (-3.7, 1.5),
    (-0.6, 6.4),
    (0.6, 6.8),
    (2.6, 6.2),
    (4.4, 2.0),
    (4.4, 0.55),
]
_CASE_HALF, _CASE_R = 8.6, 0.55
_FACE_FROM = np.array([-3.7, 1.5])
_FACE_ALONG = np.array([3.1, 4.9]) / math.hypot(3.1, 4.9)  # up the slope, (z, y)
_FACE_LONG = math.hypot(3.1, 4.9)
_LCD_AT, _LCD_HALF_X, _LCD_HALF_V = 3.65, 7.4, 1.62
_KEYS_AT = 0.98
_KEYS_X = (-6.0, -3.0, 0.0, 3.0, 6.0)
FACE_PX = 80  # texture pixels per centimeter


def _face_frame(p: Array) -> tuple[Array, Array, Array]:
    """(x, up the sloping face, out of it), for points near the digital clock's face."""
    dz, dy = p[:, 2] - F(_FACE_FROM[0]), p[:, 1] - F(_FACE_FROM[1])
    v = dz * F(_FACE_ALONG[0]) + dy * F(_FACE_ALONG[1])
    w = dy * F(_FACE_ALONG[0]) - dz * F(_FACE_ALONG[1]) - F(_CASE_R)
    return p[:, 0], v, w


def _digital_parts(p: Array) -> list[Array]:
    x, y, z = p.T
    flat = _polygon(z, y, _CASE)
    wide = np.abs(x) - F(_CASE_HALF)
    case = (
        _length(np.maximum(flat, 0), np.maximum(wide, 0))
        + np.minimum(np.maximum(flat, wide), 0)
        - F(_CASE_R)
    )
    fx, v, w = _face_frame(p)
    window = _box(fx, v - F(_LCD_AT), w, (_LCD_HALF_X, _LCD_HALF_V, 0.22), 0.2)
    # A seam around the case, between its two shells.
    seam = _length(
        np.maximum(np.abs(y - z * F(0.1) - F(2.6)) - F(0.03), 0), np.maximum(-(case + F(0.12)), 0)
    ) - F(0.03)
    case = np.maximum(np.maximum(case, -window), -seam)
    glass = _box(fx, v - F(_LCD_AT), w + F(0.34), (_LCD_HALF_X + 0.1, _LCD_HALF_V + 0.1, 0.2))
    keys = np.minimum.reduce([
        _length(np.maximum(np.abs(fx - F(k)) - F(0.62 if k else 0.95), 0), v - F(_KEYS_AT), w * F(1.6)) - F(0.42) for k in _KEYS_X
    ]) * F(0.6)  # fmt: skip
    # The rocker on top: White has just pressed, so it is down on the left.
    tilt = math.radians(4.6)
    ly, lz = y - F(7.75), z - F(0.9)
    lx, ly = (
        x * F(math.cos(tilt)) - ly * F(math.sin(tilt)),
        x * F(math.sin(tilt)) + ly * F(math.cos(tilt)),
    )
    lever = _box(lx, ly - np.abs(lx) * F(0.025), lz, (7.9, 0.42, 1.25), 0.36) * F(0.95)
    post = _box(x, y - F(7.0), lz, (1.0, 0.7, 0.8), 0.2)
    feet = _box(
        np.abs(x) - F(7.2), y - F(0.12), np.abs(z - F(0.4)) - F(3.0), (0.9, 0.14, 0.5), 0.08
    )
    return [case, glass, keys, lever, post, feet]


_DIAL_X, _DIAL_Y, _DIAL_R = 4.35, 5.3, 3.55
_BODY_Z = 2.4


def _mechanical_parts(p: Array) -> list[Array]:
    x, y, z = p.T
    ax = np.abs(x)
    dial = _length(ax - F(_DIAL_X), y - F(_DIAL_Y))
    body = _box(x, y - F(5.35), z, (8.9, 4.75, _BODY_Z), 0.75)
    body = np.maximum(body, -_rod(dial, z + F(_BODY_Z), _DIAL_R, 0.7))
    plinth = _box(x, y - F(0.55), z, (9.5, 0.55, 3.0), 0.28)
    face = _rod(dial, z + F(_BODY_Z - 0.75), _DIAL_R + 0.1, 0.1)
    bezel = _length(dial - F(_DIAL_R + 0.12), z + F(_BODY_Z + 0.02)) - F(0.30)
    bezel = np.minimum(bezel, _length(dial - F(_DIAL_R + 0.52), z + F(_BODY_Z)) - F(0.13))
    # The buttons: the left one is down.
    top = np.where(x < 0, F(10.75), F(11.55))
    shaft = _length(ax - F(5.3), z)
    buttons = np.minimum(_rod(shaft, y - top, 0.95, 0.3, 0.2), _rod(shaft, y - F(10.6), 0.42, 1.0))
    buttons = np.minimum(buttons, _rod(shaft, y - F(10.15), 0.95, 0.12, 0.08))
    # The king has been laid down in front of it, and a black pawn stands by.
    kx, ky, kz = x + F(8.3), y - F(1.78), z + F(6.0)
    turn = math.radians(-13)
    along, across = (
        kx * F(math.cos(turn)) - kz * F(math.sin(turn)),
        kx * F(math.sin(turn)) + kz * F(math.cos(turn)),
    )
    dip = math.radians(3.2)
    along, up = (
        along * F(math.cos(dip)) - ky * F(math.sin(dip)),
        along * F(math.sin(dip)) + ky * F(math.cos(dip)),
    )
    king = _solid("K", across / 8.4, along / 8.4, up / 8.4) * F(8.4 * 0.8)
    pawn = _solid("P", (x - F(6.6)) / 8.4, y / 8.4, (z + F(6.4)) / 8.4) * F(8.4 * 0.8)
    return [body, plinth, face, bezel, buttons, king, pawn]


def _solid(kind: str, x: Array, y: Array, z: Array) -> Array:
    """One piece from anywhere around it, not only from above its foot."""
    d = _piece(np.full(len(x), _KINDS.index(kind), np.int32), x, np.maximum(y, 0), z)
    return np.where(y < 0, _length(np.maximum(d, 0), y), d)


def _boxed(
    p: Array,
    parts: Callable[[Array], list[Array]],
    center: tuple[float, float, float],
    half: tuple[float, float, float],
) -> Array:
    """The object and the table. Away from its box the way to the box is enough, which is most of a ray."""
    x, y, z = (p - np.array(center, F)).T
    d = _box(x, y, z, half) + F(0.25)
    near = np.flatnonzero(d < 0.5)
    if len(near):
        d[near] = np.minimum.reduce(parts(p[near]))
    return np.minimum(d, p[:, 1])


def _digital_sdf(p: Array) -> Array:
    return _boxed(p, _digital_parts, (0, 4.4, 0.3), (9.4, 4.6, 5.0))


def _mechanical_sdf(p: Array) -> Array:
    return _boxed(p, _mechanical_parts, (0, 6.1, -2.7), (9.9, 6.3, 6.4))


def _font(name: str, size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(name, size)


@cache
def _display(colon: bool) -> Array:
    """The digital clock's screen, linear light: White has 1:07 left, Black 3:42."""
    w, h = int(_LCD_HALF_X * 2 * FACE_PX), int(_LCD_HALF_V * 2 * FACE_PX)
    lit, unlit = Image.new("L", (w, h)), Image.new("L", (w, h))
    draw, ghost = ImageDraw.Draw(lit), ImageDraw.Draw(unlit)
    size = h * 0.60
    for x, text, running in ((0.055 * w, "1:07", False), (0.555 * w, "3:42", True)):
        _draw_time(draw, x, h * 0.2, size, text, 255, 255 if colon or not running else 0)
        _draw_time(ghost, x, h * 0.2, size, "8:88", 255, 255)
    # A bar between the two times, and a small mark on the side that is thinking.
    draw.rectangle([w * 0.497, h * 0.16, w * 0.503, h * 0.84], fill=150)
    draw.polygon([(w * 0.93, h * 0.42), (w * 0.965, h * 0.5), (w * 0.93, h * 0.58)], fill=255)
    ink = np.asarray(lit, float) / 255
    # The liquid crystal floats above its backing: the digits throw a shadow.
    shadow = np.roll(_blur(ink, 3), (5, 4), (0, 1)) * 0.28
    cover = np.clip(
        np.maximum.reduce([ink * 0.94, shadow, np.asarray(unlit, float) / 255 * 0.07]), 0, 1
    )[..., None]
    fall = np.linspace(1.06, 0.92, h)[:, None, None]
    return (_linear(LCD) * fall * (1 - cover) + _linear("#0f1b18") * cover).astype(F)


@cache
def _face_print() -> Array:
    """White silk-screen on the case, coverage 0..1, over the whole sloping face."""
    w, h = int(_CASE_HALF * 2 * FACE_PX), int(_FACE_LONG * FACE_PX)
    image = Image.new("L", (w, h))
    draw = ImageDraw.Draw(image)
    y = h - (_KEYS_AT + 0.86) * FACE_PX
    small = _font("DejaVuSans-Bold.ttf", 0.40 * FACE_PX)
    draw.text((1.05 * FACE_PX, 0.03 * FACE_PX), "FLAWCHESS", 235, font=small, anchor="lt")
    draw.text((w - 1.05 * FACE_PX, 0.03 * FACE_PX), "TOURNAMENT", 150, font=small, anchor="rt")
    for x, text in zip(_KEYS_X, ("-", "+", "START / STOP", "MODE", "SET"), strict=True):
        draw.text(
            (w / 2 + x * FACE_PX, y),
            text,
            190,
            font=_font("DejaVuSans-Bold.ttf", 0.26 * FACE_PX),
            anchor="mm",
        )
    return np.asarray(image, F) / 255


DIAL_PX = 100


@cache
def _dial(hour: float, minute: float | None, fallen: bool) -> Array:
    """A clock face with its hands and the flag at 12, linear light."""
    size = int(2 * _DIAL_R * DIAL_PX)
    c, r = size / 2, size / 2
    image = Image.new("RGB", (size, size), "#ece7d3")
    draw = ImageDraw.Draw(image)

    def at(turn: float, radius: float) -> tuple[float, float]:
        return c + math.sin(turn * 2 * math.pi) * radius * r, c - math.cos(
            turn * 2 * math.pi
        ) * radius * r

    ink = "#17211f"
    draw.ellipse([c - 0.9 * r, c - 0.9 * r, c + 0.9 * r, c + 0.9 * r], outline=ink, width=4)
    for tick in range(60):
        whole = tick % 5 == 0
        draw.line(
            [at(tick / 60, 0.79 if whole else 0.84), at(tick / 60, 0.9)],
            fill=ink,
            width=12 if whole else 4,
        )
    font = _font("LiberationSans-Bold.ttf", 0.2 * r)
    for number in range(1, 13):
        draw.text(at(number / 12, 0.64), str(number), ink, font=font, anchor="mm")
    draw.text(
        (c, c + 0.32 * r),
        "FLAWCHESS",
        "#3d5a5c",
        font=_font("LiberationSans-Bold.ttf", 0.085 * r),
        anchor="mm",
    )

    def hand(
        turn: float, long: float, wide: float, color: str, dx: float = 0, dy: float = 0
    ) -> None:
        side = turn + 0.25
        points = [at(side, wide), at(turn, long), at(side, -wide), at(turn, -0.16)]
        draw.polygon([(px + dx, py + dy) for px, py in points], fill=color)

    # The flag hangs from its pin beside 12 and falls when the minute hand has passed.
    pin = at(0.988, 0.86)
    tip = (
        (pin[0] - 0.02 * r, pin[1] + 0.34 * r) if fallen else (pin[0] + 0.31 * r, pin[1] + 0.13 * r)
    )
    nx, ny = tip[1] - pin[1], pin[0] - tip[0]
    norm = math.hypot(nx, ny) / (0.06 * r)
    draw.polygon(
        [pin, (tip[0] + nx / norm, tip[1] + ny / norm), (tip[0] - nx / norm, tip[1] - ny / norm)],
        fill="#c5302b",
    )
    for color, dx, dy in (("#a9a48f", 9, 11), (ink, 0, 0)):
        hand(hour, 0.5, 0.055, color, dx, dy)
        if minute is not None:
            hand(minute, 0.8, 0.04, color, dx, dy)
    draw.ellipse([c - 0.07 * r, c - 0.07 * r, c + 0.07 * r, c + 0.07 * r], fill="#b08a3e")
    return ((np.asarray(image, F) / 255) ** 2.2).astype(F)


@cache
def _veneer() -> Array:
    return _wood(512, 611)


def _lookup(texture: Array, u: Array, v: Array) -> Array:
    """Bilinear, u right and v down in 0..1, clamped at the edges."""
    h, w = texture.shape[:2]
    x, y = np.clip(u * w - 0.5, 0, w - 1.001), np.clip(v * h - 0.5, 0, h - 1.001)
    i, j = x.astype(np.int32), y.astype(np.int32)
    fx, fy = x - i, y - j
    if texture.ndim == 3:
        fx, fy = fx[:, None], fy[:, None]
    top = texture[j, i] * (1 - fx) + texture[j, i + 1] * fx
    return top * (1 - fy) + texture[j + 1, i] * (1 - fx) * fy + texture[j + 1, i + 1] * fx * fy


# (color, shine, how sharp the reflections are, metal)
Look = tuple[Array, Array, Array, Array]


def _digital_look(p: Array, what: Array, colon: bool) -> tuple[Look, Array]:
    color = np.zeros((len(p), 3), F)
    shine, blur = np.full(len(p), 0.35, F), np.full(len(p), 0.10, F)
    glow = np.zeros((len(p), 3), F)
    x, v, w = _face_frame(p)
    for part, hex_color, gloss, rough in (
        (0, "#22505a", 0.35, 0.16), (2, "#cdd8c2", 0.4, 0.2), (3, "#d6dfcc", 0.55, 0.12),
        (4, "#0d1c1f", 0.3, 0.2), (5, "#0a1113", 0.1, 0.3),
    ):  # fmt: skip
        at = what == part
        color[at], shine[at], blur[at] = _linear(hex_color), gloss, rough
    middle = (what == 2) & (np.abs(x) < 1.9)
    color[middle] = _linear("#c5463c")
    # A darker front plate, printed in white.
    plate = (
        (what == 0)
        & (w > -0.2)
        & (v > -0.1)
        & (v < _FACE_LONG + 0.05)
        & (np.abs(x) < _CASE_HALF - 0.1)
    )
    rim = plate & (np.abs(x) < _LCD_HALF_X + 0.5) & (np.abs(v - _LCD_AT) < _LCD_HALF_V + 0.34)
    color[rim] = _linear("#0b1a1d")
    shine[rim], blur[rim] = 0.6, 0.05
    text = _lookup(
        _face_print(), (x[plate] + _CASE_HALF) / (2 * _CASE_HALF), 1 - v[plate] / _FACE_LONG
    )
    color[plate] = color[plate] * (1 - text[:, None]) + _linear("#dfe9d8") * text[:, None]
    glass = what == 1
    screen = _lookup(
        _display(colon),
        (x[glass] + _LCD_HALF_X) / (2 * _LCD_HALF_X),
        0.5 - (v[glass] - _LCD_AT) / (2 * _LCD_HALF_V),
    )
    color[glass], glow[glass] = screen * F(0.30), screen * F(0.44)
    shine[glass], blur[glass] = 0.5, 0.02
    return (color, shine, blur, np.zeros(len(p), bool)), glow


def _mechanical_look(p: Array, what: Array, _: bool) -> tuple[Look, Array]:
    x, y, z = p.T
    color = np.zeros((len(p), 3), F)
    shine, blur = np.full(len(p), 0.4, F), np.full(len(p), 0.12, F)
    for part, hex_color, gloss, rough in (
        (3, "#e8b95c", 1.0, 0.06), (4, "#e8b95c", 1.0, 0.07), (5, "#efe5c9", 0.55, 0.08), (6, "#101c1d", 0.6, 0.08),
    ):  # fmt: skip
        at = what == part
        color[at], shine[at], blur[at] = _linear(hex_color), gloss, rough
    wood = what <= 1
    grain = _sample(_veneer(), (x[wood] + z[wood] * 0.4) * 22 + 90, (y[wood] - z[wood] * 0.7) * 22)[
        :, None
    ]
    color[wood] = (_linear("#2f180c") * (1 - grain) + _linear("#a06a3c") * grain) * F(0.85)
    face = what == 2
    left = x[face] < 0
    u = (np.abs(x[face]) - _DIAL_X) * np.where(left, -1, 1) / (2 * _DIAL_R) + 0.5
    v = 0.5 - (y[face] - _DIAL_Y) / (2 * _DIAL_R)
    color[face] = np.where(
        left[:, None],
        _lookup(_dial(5.93 / 12, 56 / 60, False), u, v),
        # The left button is down, so this side runs. Its minute hand is CSS (.theme-corner).
        _lookup(_dial(6.05 / 12, None, True), u, v),
    )
    shine[face], blur[face] = 0.45, 0.02
    return (color, shine, blur, (what == 3) | (what == 4)), np.zeros((len(p), 3), F)


def _studio(ray: Array) -> Array:
    """What a reflection sees: a dark petrol hall with a long soft lamp above and one behind the camera."""
    x, y, z = ray.T
    base = _linear("#1d454d") * (F(0.25) + F(0.75) * np.clip(y * F(0.5) + F(0.5), 0, 1))[:, None]
    lamp = (
        _smooth(0.10, 0.03, np.abs(z / np.maximum(y, 0.05) + F(0.35)) - F(0.28))
        * _smooth(0.2, 0.3, y)
        * _smooth(1.5, 1.2, np.abs(x) / np.maximum(y, 0.05))
    )
    window = (
        _smooth(0.06, 0.0, np.abs(x / np.maximum(-z, 0.05) + F(0.85)) - F(0.22))
        * _smooth(0.06, 0.0, np.abs(y / np.maximum(-z, 0.05) - F(0.75)) - F(0.3))
        * (z < -0.1)
    )
    # A second lamp far behind the camera, for the metal that faces it.
    band = _smooth(0.10, 0.02, np.abs(y - F(0.34)) - F(0.05)) * _smooth(0.0, -0.3, z)
    base = base + band[:, None] * _linear("#ffeecb") * F(0.7)
    return (
        base
        + lamp[:, None] * _linear("#fff6e2") * F(3.2)
        + window[:, None] * _linear("#e2f4f2") * F(1.6)
    ).astype(F)


def _clock_pass(digital: bool, colon: bool, index: int) -> Array:
    rng = np.random.default_rng(7000 + index)
    shot = _DIGITAL_SHOT if digital else _MECHANICAL_SHOT
    sdf, parts_of, look_of = (
        (_digital_sdf, _digital_parts, _digital_look)
        if digital
        else (_mechanical_sdf, _mechanical_parts, _mechanical_look)
    )
    eye, target = np.array(shot.eye), np.array(shot.target)
    ahead = (target - eye) / np.linalg.norm(target - eye)
    right = np.cross([0, 1, 0], ahead)
    right /= np.linalg.norm(right)
    up = np.cross(ahead, right)
    u, v = np.meshgrid(np.arange(CLOCK_W), np.arange(CLOCK_H))
    span = math.tan(math.radians(shot.fov) / 2)
    sx = ((u + rng.random(u.shape)) / CLOCK_W * 2 - 1).ravel() * span
    sy = (1 - (v + rng.random(v.shape)) / CLOCK_H * 2).ravel() * span * CLOCK_H / CLOCK_W
    ray = ahead + sx[:, None] * right + sy[:, None] * up
    ray = (ray / np.linalg.norm(ray, axis=1, keepdims=True)).astype(F)
    origin = np.broadcast_to(eye.astype(F), ray.shape)
    out = np.zeros((len(ray), 4), F)

    t = _march(sdf, origin, ray, 90, 130, 0.0004)
    hit = np.flatnonzero(t < 89)
    p = origin[hit] + ray[hit] * t[hit, None]
    parts = np.stack(parts_of(p))
    ground = parts.min(axis=0) > np.maximum(p[:, 1], 0) + 0.02
    n = _normal(sdf, p, 0.012)
    what = parts.argmin(axis=0)

    key = np.array([-9.0 if not digital else 9.0, 24.0, -20.0]) + rng.uniform(
        -1, 1, (len(p), 3)
    ) * [7, 1, 6]
    to_key = key - p
    to_key = (to_key / np.linalg.norm(to_key, axis=1, keepdims=True)).astype(F)
    start = (p + n * F(0.05)).astype(F)
    lit = (_march(sdf, start, to_key, 24, 45, 0.0006) >= 23.9).astype(F)
    facing = np.maximum(np.sum(n * to_key, axis=1), 0) * lit
    # Against the parts themselves: the shortcut around the box would shade the table where it ends.
    open_sky = _occlusion(lambda q: np.minimum(np.minimum.reduce(parts_of(q)), q[:, 1]), p, n, 1.8)

    (color, shine, blur, metal), glow = look_of(p, what, colon)
    jitter = rng.standard_normal((len(p), 3)).astype(F) * blur[:, None]
    mirror = _reflect(ray[hit], n) + jitter
    mirror /= np.linalg.norm(mirror, axis=1, keepdims=True)
    fresnel = np.clip(1 + np.sum(ray[hit] * n, axis=1), 0, 1) ** 5
    sheen = shine * (F(0.10) + F(0.9) * fresnel)
    diffuse = color * (
        facing[:, None] * _linear("#fff2d8") * F(1.35)
        + open_sky[:, None] * _linear("#a9d3d8") * (F(0.18) + F(0.30) * np.clip(n[:, 1:2], 0, 1))
    )
    reflection = _studio(mirror) * (F(0.35) + F(0.65) * open_sky[:, None])
    # In gray for metal: brass under the petrol walls would turn olive.
    gray = reflection.mean(axis=1, keepdims=True)
    solid = (
        np.where(
            metal[:, None],
            color * (gray * F(2.3) + facing[:, None] * F(0.16)),
            diffuse + sheen[:, None] * reflection,
        )
        + glow
    )
    out[hit, :3], out[hit, 3] = np.minimum(solid, 5), 1
    # The table is not drawn, only the shadow on it: its light is what the shadow takes away.
    shade = np.clip(1 - (facing * F(0.55) + F(0.45)) * open_sky, 0, 1)
    edge = _smooth(17, 9, _length(p[:, 0], p[:, 2] * F(1.3)))
    floor = hit[ground]
    out[floor, :3] = 0
    out[floor, 3] = (shade * edge * F(0.9))[ground]
    return out.reshape(CLOCK_H, CLOCK_W, 4)


def _photograph(digital: bool, colon: bool = True) -> tuple[Array, Array]:
    light = _passes(partial(_clock_pass, digital, colon), CLOCK_PASSES)
    alpha = light[..., 3]
    return _tonemap(light[..., :3] / np.maximum(alpha, 1e-4)[..., None]), alpha


def build_clocks() -> None:
    color, alpha = _photograph(digital=True, colon=False)
    _save(color, _THEME_DIR / "digital.webp", quality=84, alpha=alpha)
    # What the running side's colon darkens, on its own, so CSS can blink it.
    lit, _ = _photograph(digital=True, colon=True)
    ink = np.clip(1 - lit.mean(axis=2) / np.maximum(color.mean(axis=2), 1e-3), 0, 1) * (
        alpha > 0.99
    )
    ink = np.where(ink > 0.12, ink, 0)
    _save(
        np.broadcast_to(_rgb(LCD_INK), lit.shape), _THEME_DIR / "colon.webp", quality=60, alpha=ink
    )
    build_mechanical()


def build_mechanical() -> None:
    color, alpha = _photograph(digital=False)
    _save(color, _THEME_DIR / "mechanical.webp", quality=84, alpha=alpha)


# ---------------------------------------------------------------- flat materials


def build_housing() -> None:
    """The spark-eroded grain of moulded plastic: light and shade only, so panels keep their color."""
    height = _blur(_noise(HOUSING_PX, 0.0, 501), 0.55)
    relief = (np.roll(height, 1, 0) - np.roll(height, -1, 0)) + (
        np.roll(height, 1, 1) - np.roll(height, -1, 1)
    ) * 0.35
    relief = np.clip(relief / relief.std() / 3, -1, 1)
    color = np.where((relief > 0)[..., None], _rgb("#d6f0ee"), _rgb("#02090b"))
    alpha = np.where(relief > 0, relief * 0.055, -relief * 0.17)
    path = _THEME_DIR / "housing.webp"
    pixels = (np.dstack([color, alpha]) * 255).round().astype(np.uint8)
    Image.fromarray(pixels, "RGBA").save(
        path, format="WEBP", quality=20, alpha_quality=25, method=6
    )
    print(f"{path.relative_to(_ASSETS)}  {path.stat().st_size / 1024:.0f} KB")


def _vinyl(size: int, grain_px: float) -> Array:
    """A roll-up tournament mat: printed squares on embossed vinyl, a little wavy from the roll."""
    y, x = np.mgrid[0:size, 0:size] / size
    square = size / BOARD_SQUARES
    dark = ((np.floor(x * BOARD_SQUARES) + np.floor(y * BOARD_SQUARES)) % 2).astype(float)
    # The print is a hair soft, and ink pools darker along the edge of each dark square.
    soft = _blur(dark, size / 1100)
    border = (
        np.minimum(np.abs((x * BOARD_SQUARES) % 1 - 0.5), 1) * 2,
        np.abs((y * BOARD_SQUARES) % 1 - 0.5) * 2,
    )
    pool = _smooth(1 - 14 / square * (size / 1600) * 1.6, 1, np.maximum(*border)) * dark
    mottle = _sample(_noise(1024, 1.7, 511), x * 1024, y * 1024) - 0.5
    ink = soft * (1 + mottle * 0.18)
    color = _rgb(BOARD_LIGHT) * (1 - ink[..., None]) + _rgb(BOARD_DARK) * ink[..., None]
    color = color * (1 - pool * 0.07)[..., None]

    # Leather grain of the vinyl: small cells, lit from the upper left.
    scale = 1024 / size / grain_px
    cells = _sample(_noise(1024, 0.6, 512), x * size * scale, y * size * scale)
    cells = _blur(cells, grain_px * 0.45)
    dy, dx = np.gradient(cells)
    relief = -(dx + dy)
    relief = np.clip(relief / relief.std(), -2.5, 2.5) * 0.008
    # Long soft waves across the mat, and the hall's lamp above its far edge.
    wave = 0.018 * np.sin(
        2 * np.pi * (y * 2.6 + 0.10 * np.sin(2 * np.pi * x * 0.7))
    ) + 0.010 * np.sin(2 * np.pi * (y * 6.1 + x * 0.3))
    lamp = 0.075 * np.exp(-(((x - 0.42) / 0.6) ** 2 + ((y - 0.16) / 0.42) ** 2)) - 0.075 * _smooth(
        0.45, 0.85, np.hypot(x - 0.5, y - 0.46)
    )
    return np.clip(color * (1 + relief + wave + lamp)[..., None], 0, 1)


def build_vinyl() -> None:
    _save(_vinyl(VINYL_PX, 3.2), _THEME_DIR / "vinyl.webp", quality=72)
    _save(_vinyl(MINI_PX, 2.4), _THEME_DIR / "vinyl-mini.webp", quality=72)


# ---------------------------------------------------------------- pieces


def _piece_svg(kind: str, white: bool) -> str:
    """The standard silhouettes, injection moulded: a round shoulder, a lamp's reflection, a soft shadow."""
    shapes = "".join(f'<path d="{d}"/>' for d in _SHAPES[kind])
    if white:
        body = [("0", "#fffef8"), (".5", "#f4efdf"), (".85", "#d9d3bd"), ("1", "#b9b49d")]
        outline, trim, shade, shine, bounce = "#1b2a2b", "#8d9484", "#5f6c62", ".55", "#cfe4dd"
    else:
        body = [("0", "#364749"), (".4", "#1d2b2d"), (".8", "#121d1f"), ("1", "#0b1213")]
        outline, trim, shade, shine, bounce = "#060c0d", "#7f9a9b", "#000000", ".62", "#4f7a7f"
    stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in body)
    knight_eye = (
        f'<path d="{_KNIGHT_EYE}" fill="{outline if white else "#c9d8d2"}"/>' if kind == "N" else ""
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45" width="180" height="180">'
        "<defs>"
        f'<linearGradient id="b" x1=".25" y1="0" x2=".7" y2="1">{stops}</linearGradient>'
        '<filter id="s" x="-30%" y="-30%" width="170%" height="170%"><feGaussianBlur stdDeviation="1.1"/></filter>'
        '<filter id="m" x="-5%" y="-5%" width="110%" height="110%">'
        # Shade on the side away from the lamp: the shape minus itself, moved.
        '<feGaussianBlur in="SourceAlpha" stdDeviation="1.5" result="h"/>'
        '<feOffset in="h" dx="-1.5" dy="-1.7" result="o"/>'
        '<feComposite in="SourceAlpha" in2="o" operator="out" result="e"/>'
        f'<feFlood flood-color="{shade}" flood-opacity=".75"/><feComposite in2="e" operator="in" result="shade"/>'
        '<feOffset in="h" dx="1.1" dy="1.2" result="q"/>'
        '<feComposite in="SourceAlpha" in2="q" operator="out" result="l"/>'
        f'<feFlood flood-color="{bounce}" flood-opacity=".6"/><feComposite in2="l" operator="in" result="edge"/>'
        # The lamp in the gloss.
        f'<feSpecularLighting in="h" surfaceScale="4" specularConstant="{shine}" specularExponent="26" '
        'lighting-color="#ffffff" result="g"><feDistantLight azimuth="232" elevation="48"/></feSpecularLighting>'
        '<feComposite in="g" in2="SourceAlpha" operator="in" result="gloss"/>'
        '<feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="shade"/><feMergeNode in="edge"/>'
        '<feMergeNode in="gloss"/></feMerge></filter></defs>'
        '<g stroke-linejoin="round" stroke-linecap="round">'
        f'<g filter="url(#s)" transform="translate(1 1.3)" opacity=".5" fill="#04100f" stroke="#04100f" stroke-width="1.6">{shapes}</g>'
        f'<g filter="url(#m)" fill="url(#b)">{shapes}</g>'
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
    "hall": build_hall,
    "turns": build_turns,
    "clocks": build_clocks,
    "mechanical": build_mechanical,
    "housing": build_housing,
    "vinyl": build_vinyl,
    "pieces": build_pieces,
    "font": build_font,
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
