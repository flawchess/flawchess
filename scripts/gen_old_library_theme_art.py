"""Generate the art of the "Steampunk Library" app theme (a diagram page of an old chess book by candlelight).

Everything is procedural: no network, no API key, no third-party pictures. Fixed seeds, so a rerun
gives the same pictures. The brass and copper things are path traced on the graphics card
(scripts/theme_shader.py, needs Chrome). Outputs are committed, because the build has no Python step:

    frontend/src/assets/themes/old-library/shelves.webp    bookcase with brass machinery (page backdrop)
    frontend/src/assets/themes/old-library/walnut.webp     tileable wood grain, see-through (panels)
    frontend/src/assets/themes/old-library/page.webp       the board: aged paper, hatched dark squares
    frontend/src/assets/themes/old-library/page-mini.webp  the same for mini boards, coarser hatching
    frontend/src/assets/themes/old-library/pieces/*.svg    woodcut pieces
    frontend/src/assets/themes/old-library/candle.svg      still life in the lower left page corner
    frontend/src/assets/themes/old-library/flame*.svg      its flame and the flame's core, which move
    frontend/src/assets/themes/old-library/hourglass.svg   lower right page corner: the hourglass's stand
    frontend/src/assets/themes/old-library/wheel.webp      the toothed ring with the glass, turned by script
    frontend/src/assets/themes/old-library/cog.webp        the gears that drive it

    uv run python -m scripts.gen_old_library_theme_art [shelves|walnut|page|pieces|corners ...]
"""

from __future__ import annotations

import argparse
import base64
import io
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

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
    _ramp,
    _rgb,
    _save,
    _smooth,
)
from scripts.theme_shader import picture, render, shader

_THEME_DIR = _ASSETS / "themes" / "old-library"
_PIECES_DIR = _THEME_DIR / "pieces"

SHELVES_W, SHELVES_H = 2560, 1600
SHELF_ROWS = 5
PLANK_PX = 26
WALNUT_PX = 720
PAGE_PX = 1600
MINI_PX = 480

INK = "#26140a"
PAPER = "#ecd8ab"
GILT = "#d6a95a"

# Scenes of theme_shaders/steampunk.glsl, and their size in its units (100 units of the still lifes).
CANDLE_HOLDER, STAND, WHEEL, COG, GEARS, BOILER, ORRERY, LAMP, PIPE = range(1, 10)
_SCENE_SIZE = {
    CANDLE_HOLDER: (3.2, 4.0), STAND: (3.2, 4.0), WHEEL: (2.0, 2.0), COG: (0.46, 0.46), GEARS: (1.9, 1.3),
    BOILER: (1.5, 1.3), ORRERY: (1.9, 1.3), LAMP: (1.0, 1.3), PIPE: (0.4, 3.2),
}  # fmt: skip
METAL_SAMPLES = 220
SHELF_SCALE = 200  # pixels of the bookcase per unit


def _metal(scene: int, scale: float, exposure: float = 0.9) -> tuple[Array, Array]:
    """A path traced thing of brass and copper: display color and alpha."""
    width, height = (round(side * scale) for side in _SCENE_SIZE[scene])
    source = f"#define SCENE {scene}\n" + shader("steampunk.glsl")
    color, alpha = picture(render(source, width, height, METAL_SAMPLES), exposure)
    return color, np.clip(alpha, 0, 1)


# ---------------------------------------------------------------- wood


def _grain(size: int, stretch: float, beta: float, seed: int) -> Array:
    """Tileable noise in 0..1, drawn out along x like the fibers of a board."""
    rng = np.random.default_rng(seed)
    freq = np.hypot(np.fft.fftfreq(size)[:, None], np.fft.fftfreq(size)[None, :] * stretch)
    freq[0, 0] = 1
    spectrum = np.fft.fft2(rng.standard_normal((size, size))) / freq ** (beta / 2)
    spectrum[0, 0] = 0
    field = np.fft.ifft2(spectrum).real
    return np.clip(0.5 + field / (field.std() * 5), 0, 1)


def _wood(size: int, seed: int) -> Array:
    """How light the wood is, 0..1: growth rings, long fibers, short dark pores. Tileable."""
    y = np.arange(size)[:, None] * np.ones(size)[None, :]
    warp = (_grain(size, 14, 3.6, seed) - 0.5) * 1.5
    rings = 0.5 + 0.5 * np.sin(2 * np.pi * (y / size * 9 + warp * 3.2))
    fibers = _grain(size, 150, 2.0, seed + 1)
    pores = _smooth(0.64, 0.86, _grain(size, 60, 1.3, seed + 2))
    broad = _grain(size, 3, 3.0, seed + 3)
    return np.clip(
        0.18 + 0.30 * rings**1.6 + 0.42 * (fibers - 0.2) + 0.32 * (broad - 0.5) - 0.22 * pores, 0, 1
    )


def build_walnut() -> None:
    """Light and shade only, so the panels keep the background color (and hover) they have."""
    wood = _wood(WALNUT_PX, 301) - 0.38
    dark, light = np.clip(-wood, 0, 1), np.clip(wood, 0, 1)
    color = np.where((wood > 0)[..., None], _rgb("#c98a4c"), _rgb("#0a0402"))
    alpha = np.clip(dark * 0.85 + light * 0.34, 0, 0.45)
    path = _THEME_DIR / "walnut.webp"
    path.parent.mkdir(parents=True, exist_ok=True)
    pixels = (np.dstack([color, alpha]) * 255).round().astype(np.uint8)
    # The picture is all in the alpha channel, which WebP keeps lossless (and huge) by default.
    Image.fromarray(pixels, "RGBA").save(
        path, format="WEBP", quality=30, alpha_quality=35, method=6
    )
    print(f"{path.relative_to(_ASSETS)}  {path.stat().st_size / 1024:.0f} KB")


# ---------------------------------------------------------------- bookcase

# Leathers: how often, then the color in full light.
_LEATHERS = [
    (5, "#7a4a26"),
    (4, "#5e3418"),
    (4, "#7c2a1e"),
    (2, "#93622f"),
    (2, "#3f4a2a"),
    (2, "#33241b"),
    (1, "#2c3f49"),
    (1, "#c7a878"),
]


def _book(width: int, height: int, rng: np.random.Generator, grain: Array) -> tuple[Array, Array]:
    """One spine, evenly lit: (color, mask)."""
    weights = np.array([w for w, _ in _LEATHERS], float)
    base = _rgb(_LEATHERS[rng.choice(len(_LEATHERS), p=weights / weights.sum())][1])
    base = base * rng.uniform(0.75, 1.12) * rng.uniform(0.94, 1.06, 3)
    ox, oy = rng.integers(0, grain.shape[1] - width), rng.integers(0, grain.shape[0] - height)
    skin = grain[oy : oy + height, ox : ox + width]
    u = (np.arange(width) + 0.5) / width * 2 - 1
    v = np.arange(height) + 0.5

    light = np.ones(height)
    gilt = np.zeros(height)
    ornate = rng.random() < 0.75
    bands = np.linspace(0, height, rng.integers(5, 7) + 1)[1:-1] + rng.uniform(-3, 3)
    for band in bands:
        d = v - band
        light += 0.55 * np.exp(-((d + 2.5) ** 2) / 5) - 0.5 * np.exp(-((d - 3.5) ** 2) / 7)
        if ornate:
            gilt = np.maximum(gilt, np.exp(-((np.abs(d) - 9) ** 2) / 1.3))
    for edge in (7.0, 12.0, height - 8.0, height - 13.0):
        if ornate:
            gilt = np.maximum(gilt, np.exp(-((v - edge) ** 2) / 1.3))
    gold = np.repeat(gilt[:, None], width, axis=1)

    color = np.repeat(np.repeat(base[None, None, :], height, 0), width, 1)
    # Title label between the first two bands, with lines that only look like letters.
    if len(bands) > 2 and rng.random() < 0.7:
        top, bottom = int(bands[0]) + 5, int(bands[1]) - 5
        color[top:bottom, 2:-2] = _rgb(str(rng.choice(["#4a120d", "#1d120c", "#26301c"])))
        for line in range(top + 6, bottom - 5, 7):
            half = width * rng.uniform(0.16, 0.34)
            on = np.abs(np.arange(width) - width / 2) < half
            letters = on & (rng.random(width) > 0.28)
            gold[line : line + 3, letters] = 0.85
    # A small tool stamped into the other panels: a lozenge with a dot.
    if ornate and width > 24:
        for a, b in zip(bands[1:], [*bands[2:], height], strict=False):
            du, dv = np.abs(np.arange(width) - width / 2), np.abs(v - (a + b) / 2)
            shape = du[None, :] + dv[:, None] * 0.7
            gold = np.maximum(gold, np.exp(-((shape - 6.5) ** 2) / 1.6) + (shape < 2))

    worn = _smooth(0.40, 0.72, skin)
    color = color + (gold * (0.35 + 0.65 * worn))[..., None] * (_rgb(GILT) * 1.15 - color)
    round_ = np.clip(1 - np.abs(u) ** 2.6, 0, 1) ** 0.55 * (1 - 0.22 * u)
    shade = (0.16 + 0.84 * round_)[None, :] * light[:, None] * (0.68 + 0.62 * skin)
    # Rubbed corners at head and tail, where a hand pulls the book out.
    rubbed = np.exp(-v / 7)[:, None] * _smooth(0.45, 0.7, skin)
    color = color + rubbed[..., None] * 0.5 * (_rgb("#c49a66") - color)
    cap = 5 * np.abs(u) ** 3
    mask = np.clip(v[:, None] - cap[None, :], 0, 1)
    return np.clip(color * shade[..., None], 0, 1), mask


def _paste(canvas: Image.Image, color: Array, mask: Array, x: int, foot: int, lean: float) -> None:
    pixels = (np.dstack([color, mask]) * 255).round().astype(np.uint8)
    book = Image.fromarray(pixels, "RGBA")
    if lean:
        book = book.rotate(lean, Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(book, (x, max(0, foot - book.height)))


def _fill_shelf(
    canvas: Image.Image,
    foot: int,
    room: int,
    rng: np.random.Generator,
    grain: Array,
    taken: list[tuple[int, int]],
) -> None:
    def free(x: int, width: int) -> int:
        """`x`, or the end of the taken stretch that something `width` wide would run into."""
        return next((end for start, end in taken if x < end and x + width > start), x)

    x = -10
    while x < SHELVES_W - 90:
        kind = rng.random()
        if kind < 0.055:  # a gap, sometimes with a few books lying down
            span = int(rng.integers(150, 215))
            x = free(x, span)
            top = foot
            for _ in range(int(rng.integers(0, 4))):
                thick, length = int(rng.integers(34, 52)), span - int(rng.integers(0, 40))
                color, mask = _book(thick, length, rng, grain)
                _paste(canvas, np.rot90(color).copy(), np.rot90(mask).copy(), x + 6, top, 0)
                top -= thick
            x += span + 14
            continue
        # A set of volumes in one binding, or a single book.
        volumes = int(rng.integers(3, 7)) if kind < 0.20 else 1
        width, height = int(rng.integers(26, 66)), int(room * rng.uniform(0.66, 0.95))
        seed = int(rng.integers(1 << 30))
        for _ in range(volumes):
            x = free(x, width + 10)
            if x > SHELVES_W - 80:
                return
            source = np.random.default_rng(seed) if volumes > 1 else rng
            color, mask = _book(width, height, source, grain)
            lean = float(rng.uniform(3, 8)) if volumes == 1 and kind > 0.955 else 0.0
            _paste(canvas, color, mask, x, foot, lean)
            x += width + int(rng.integers(0, 3)) + round(height * np.sin(np.radians(lean)))


# What stands between the books, where the page leaves the bookcase in sight: shelf, left edge, scene.
_CURIOS = [(1, 180, LAMP), (2, 100, GEARS), (1, 2076, ORRERY), (2, 2160, BOILER)]


def build_shelves() -> None:
    rng = np.random.default_rng(1851)
    canvas = Image.new("RGBA", (SHELVES_W, SHELVES_H), (20, 10, 5, 255))
    grain = _noise(1024, 1.7, 311)
    pitch = SHELVES_H // SHELF_ROWS
    with ThreadPoolExecutor(3) as pool:
        scenes = [scene for _, _, scene in _CURIOS] + [PIPE]
        art = dict(
            zip(scenes, pool.map(lambda scene: _metal(scene, SHELF_SCALE), scenes), strict=True)
        )
    for row in range(SHELF_ROWS):
        foot = (row + 1) * pitch - PLANK_PX
        things = [(left, scene) for shelf, left, scene in _CURIOS if shelf == row]
        taken = [(left, left + art[scene][1].shape[1]) for left, scene in things]
        _fill_shelf(canvas, foot, pitch - PLANK_PX - 14, rng, grain, taken)
        for left, scene in things:
            thing, mask = art[scene]
            # A soft shadow on the back wall, and the thing itself.
            _paste(canvas, np.zeros_like(thing), _blur(mask, 7) * 0.7, left + 10, foot, 0)
            _paste(canvas, thing, mask, left, foot, 0)
    color = np.asarray(canvas.convert("RGB"), dtype=float) / 255

    y, x = np.mgrid[0:SHELVES_H, 0:SHELVES_W].astype(float)
    wood = np.tile(_wood(WALNUT_PX, 331), (3, 4))[:SHELVES_H, :SHELVES_W]
    planks = _ramp(wood, [(0.0, "#2a1408"), (0.5, "#6b3d1e"), (1.0, "#a9703c")])
    inside = y % pitch
    on_plank = inside >= pitch - PLANK_PX
    nose = inside - (pitch - PLANK_PX)
    relief = 1.25 * np.exp(-nose / 3) + 0.75 - 0.5 * _smooth(PLANK_PX - 8, PLANK_PX, nose)
    color = np.where(on_plank[..., None], planks * np.clip(relief, 0, 2)[..., None], color)
    # The shelf above throws its shade on the books, and each book stands in a little of it.
    color *= np.where(on_plank, 1, 0.22 + 0.78 * _smooth(0, 105, inside))[..., None]

    # Pipes run up both sides of the case, in front of the shelves.
    thing, mask = art[PIPE]
    tall = -(-SHELVES_H // mask.shape[0])
    thing, mask = (np.concatenate([part] * tall)[:SHELVES_H] for part in (thing, mask))
    for left, flip in ((2, 1), (SHELVES_W - mask.shape[1] - 2, -1)):
        area = np.s_[:, left : left + mask.shape[1]]
        cover = mask[:, ::flip, None]
        shade = np.roll(_blur(mask[:, ::flip], 8), 7 * flip, axis=1)[..., None]
        color[area] = color[area] * (1 - 0.7 * shade)
        color[area] = thing[:, ::flip] * cover + color[area] * (1 - cover)

    # Candles in both lower corners, a dim lamp high in the middle; the rest is dusk.
    light = np.full((SHELVES_H, SHELVES_W), 0.10)
    for cx, cy, reach, power in (
        (0.06, 0.80, 0.36, 1.35),
        (0.94, 0.80, 0.36, 1.35),
        (0.5, 0.0, 0.42, 0.55),
        # The lamp and the orrery's sun on the second shelf.
        ((180 + 134) / SHELVES_W, (2 * pitch - PLANK_PX - 124) / SHELVES_H, 0.085, 1.0),
        ((2076 + 190) / SHELVES_W, (2 * pitch - PLANK_PX - 168) / SHELVES_H, 0.085, 0.7),
    ):
        far = np.hypot(x / SHELVES_W - cx, (y - cy * SHELVES_H) / SHELVES_W) / reach
        light += power * np.exp(-(far**2) * 2.2) * (0.85 + 0.3 * _noise(2560, 3.4, 341)[:SHELVES_H])
    warm = np.stack([light, light**1.12 * 0.80, light**1.35 * 0.52], axis=-1)
    # Centuries of dust and smoke: the dyes have faded toward brown.
    grey = color.mean(axis=-1, keepdims=True)
    color = grey * _rgb("#ffe0bc") * 0.34 + color * 0.66
    _save(np.clip(color * warm * 1.25, 0, 1), _THEME_DIR / "shelves.webp", quality=62)


# ---------------------------------------------------------------- the diagram page

_AGED = [
    (0.0, "#5f3a18"),
    (0.25, "#a5763f"),
    (0.5, "#cfa96d"),
    (0.75, "#e6cc99"),
    (1.0, "#f3e3bd"),
]


def _aged_paper(size: int, seed: int) -> Array:
    """Rag paper after three centuries: browned from the edge, foxed, and once a cup stood on it."""
    broad, fiber = _noise(size, 2.9, seed), _noise(size, 0.9, seed + 1)
    tone = 0.86 + (broad - 0.5) * 0.34 + (fiber - 0.5) * 0.10
    axis = np.minimum(np.arange(size), np.arange(size)[::-1]) / size
    edge = np.minimum(axis[:, None], axis[None, :]) + (_noise(size, 2.6, seed + 2) - 0.5) * 0.07
    tone -= 0.40 * np.exp(-np.clip(edge, 0, 1) / 0.028) + 0.13 * np.exp(-np.clip(edge, 0, 1) / 0.13)

    rng = np.random.default_rng(seed + 3)
    y, x = np.mgrid[0:size, 0:size].astype(float)
    fox = np.zeros((size, size))
    for _ in range(230):
        cx, cy = rng.uniform(0, size, 2)
        radius = size * rng.uniform(0.0012, 0.0065)
        reach = int(radius * 4) + 2
        x0, x1 = max(0, int(cx) - reach), min(size, int(cx) + reach)
        y0, y1 = max(0, int(cy) - reach), min(size, int(cy) + reach)
        spot = np.exp(
            -((x[y0:y1, x0:x1] - cx) ** 2 + (y[y0:y1, x0:x1] - cy) ** 2) / (2 * radius**2)
        )
        fox[y0:y1, x0:x1] = np.maximum(fox[y0:y1, x0:x1], spot * rng.uniform(0.15, 0.8))
    tone -= 0.20 * fox * (0.5 + _noise(size, 1.6, seed + 4))
    # A dried puddle: faint inside, a hard brown rim.
    puddle = _noise(size, 3.3, seed + 5)
    tone -= 0.035 * _smooth(0.63, 0.65, puddle) + 0.09 * np.exp(-(((puddle - 0.64) / 0.006) ** 2))
    ring = np.abs(np.hypot(x - size * 0.71, y - size * 0.33) - size * 0.125) + (broad - 0.5) * 14
    tone -= (
        0.085
        * np.exp(-((ring / (size * 0.0045)) ** 2))
        * _smooth(0.36, 0.6, _noise(size, 2.8, seed + 6))
    )
    return _ramp(np.clip(tone, 0, 1), _AGED)


def _diagram(size: int, lines: int, weight: float) -> Array:
    """A printed board: dark squares hatched by hand, `lines` strokes to a square's diagonal side."""
    paper = _aged_paper(size, 401)
    y, x = np.mgrid[0:size, 0:size].astype(float)
    cell = size / BOARD_SQUARES
    dark = ((x // cell + y // cell) % 2).astype(float)
    # The graver wanders a little, and presses unevenly.
    sway = (_noise(size, 2.6, 421) - 0.5) * cell / lines * 0.9
    phase = (x + y + sway) / (cell / lines)
    off_line = np.abs(phase - np.round(phase)) * 2
    width = weight * (0.78 + 0.5 * _noise(size, 2.2, 423))
    soft = 1.6 * lines / cell
    stroke = 1 - _smooth(width - soft, width + soft, off_line)
    # Letterpress: ink that did not take everywhere.
    taken = 0.70 + 0.30 * _smooth(0.28, 0.55, _noise(size, 1.3, 427))
    squares = _blur(dark, size / 1600)
    ink = squares * np.maximum(stroke * taken, 0.17)
    # A rule around each hatched square keeps the grid crisp.
    to_line = np.minimum(
        np.minimum(x % cell, cell - x % cell), np.minimum(y % cell, cell - y % cell)
    )
    ink = np.maximum(ink, 0.62 * taken * np.exp(-((to_line / (size / 1000)) ** 2)))
    return paper * (1 - ink[..., None] * 0.86) + _rgb(INK) * ink[..., None] * 0.86


def build_page() -> None:
    _save(_diagram(PAGE_PX, lines=13, weight=0.40), _THEME_DIR / "page.webp", quality=74)
    _save(_diagram(MINI_PX, lines=7, weight=0.40), _THEME_DIR / "page-mini.webp", quality=78)


# ---------------------------------------------------------------- pieces


def _piece_svg(kind: str, white: bool) -> str:
    """A woodcut: ink outline, shading cut as strokes, and the pale halo diagram pieces were given."""
    shapes = "".join(f'<path d="{d}"/>' for d in _SHAPES[kind])
    body, line, cut = ("#fbf0d2", INK, INK) if white else (INK, INK, PAPER)
    # White is shaded on the right, black has its light cut out on the left.
    x1, x2 = (0.42, 1) if white else (0.55, 0)
    trim, eye = (INK, INK) if white else (PAPER, PAPER)
    knight_eye = f'<path d="{_KNIGHT_EYE}" fill="{eye}"/>' if kind == "N" else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45" width="180" height="180">'
        "<defs>"
        '<pattern id="h" width="1.9" height="1.9" patternUnits="userSpaceOnUse" patternTransform="rotate(-38)">'
        f'<path d="M0 .95H1.9" stroke="{cut}" stroke-width="{".62" if white else ".5"}"/></pattern>'
        f'<linearGradient id="f" gradientUnits="userSpaceOnUse" x1="{x1 * 45:g}" x2="{x2 * 45:g}">'
        '<stop offset="0" stop-color="#000"/><stop offset=".3" stop-color="#999"/>'
        '<stop offset="1" stop-color="#fff"/></linearGradient>'
        '<mask id="m"><path d="M0 0h45v45H0z" fill="url(#f)"/></mask>'
        '<filter id="w" x="-5%" y="-5%" width="110%" height="110%">'
        '<feTurbulence type="fractalNoise" baseFrequency=".35" numOctaves="2" seed="4"/>'
        '<feDisplacementMap in="SourceGraphic" scale=".7" xChannelSelector="R" yChannelSelector="G"/></filter>'
        "</defs>"
        '<g stroke-linejoin="round" stroke-linecap="round" filter="url(#w)">'
        f'<g fill="{PAPER}" stroke="{PAPER}" stroke-width="4.2">{shapes}</g>'
        f'<g fill="{body}">{shapes}</g>'
        f'<g fill="url(#h)" mask="url(#m)" opacity="{".85" if white else ".6"}">{shapes}</g>'
        f'<g fill="none" stroke="{line}" stroke-width="1.5">{shapes}</g>'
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


# ---------------------------------------------------------------- still lifes

_CORNER_DEFS = """
<linearGradient id="brass" x2="1"><stop offset="0" stop-color="#3a200b"/><stop offset=".22" stop-color="#b9822f"/><stop offset=".36" stop-color="#ffe3a0"/><stop offset=".55" stop-color="#a86f26"/><stop offset="1" stop-color="#2c1707"/></linearGradient>
<linearGradient id="wax" x2="1"><stop offset="0" stop-color="#8d6636"/><stop offset=".3" stop-color="#f3dcae"/><stop offset=".6" stop-color="#d8b67c"/><stop offset="1" stop-color="#6a4520"/></linearGradient>
<linearGradient id="melt" x2="0" y2="1"><stop offset="0" stop-color="#ffd27a"/><stop offset=".35" stop-color="#ff9f3c" stop-opacity=".45"/><stop offset="1" stop-color="#ff9f3c" stop-opacity="0"/></linearGradient>
<linearGradient id="ebony" x2="1"><stop offset="0" stop-color="#180b05"/><stop offset=".3" stop-color="#7a4623"/><stop offset=".45" stop-color="#b0713c"/><stop offset=".7" stop-color="#3c1d0c"/><stop offset="1" stop-color="#120803"/></linearGradient>
<radialGradient id="glow"><stop offset="0" stop-color="#ffcf7a" stop-opacity=".75"/><stop offset=".18" stop-color="#ffae48" stop-opacity=".34"/><stop offset=".5" stop-color="#ff8a24" stop-opacity=".11"/><stop offset="1" stop-color="#ff8a24" stop-opacity="0"/></radialGradient>
<linearGradient id="flame" x2="0" y2="1"><stop offset="0" stop-color="#ff9a2e" stop-opacity=".25"/><stop offset=".3" stop-color="#ffc04e"/><stop offset=".62" stop-color="#fff3c4"/><stop offset=".85" stop-color="#ffd884"/><stop offset="1" stop-color="#4a6fb0" stop-opacity=".6"/></linearGradient>
<filter id="soft" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="1.6"/></filter>
<filter id="shade" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="7"/></filter>
"""


# The books the still lifes stand on. Each is a height map lit from above, so the bands, boards and
# leaves have real relief. Lengths are in the drawing's units, TOME_SCALE pixels each.
TOME_SCALE = 3
CORNER_W, CORNER_H = 320, 400
_TOME_FONT = "LiberationSerif-Bold.ttf"
_TOME_LAMP = np.array([-0.18, -0.66, 0.73])


@dataclass(frozen=True)
class _Tome:
    """A closed book lying flat, seen from a little above: front face, and the cover behind it."""

    left: float
    right: float
    top: float  # of the front face
    bottom: float
    cover: float  # how much of the upper cover shows above the front face
    leather: str
    title: str = ""  # on a spine; without one, the clasped fore-edge faces the viewer
    label: str = "#3c0f0a"


def _lit(height: Array, albedo: Array, gloss: Array | float) -> Array:
    slope_y, slope_x = np.gradient(height)
    norm = np.sqrt(slope_x**2 + slope_y**2 + 1)
    facing = (-slope_x * _TOME_LAMP[0] - slope_y * _TOME_LAMP[1] + _TOME_LAMP[2]) / norm
    half = _TOME_LAMP + np.array([0, 0, 1])
    half = half / np.linalg.norm(half)
    shine = np.clip((-slope_x * half[0] - slope_y * half[1] + half[2]) / norm, 0, 1) ** 26
    body = albedo * (0.10 + 1.15 * np.clip(facing, 0, 1))[..., None]
    return body + (shine * gloss)[..., None] * _rgb("#ffdca6")


def _hide(rows: int, cols: int, color: str, seed: int) -> tuple[Array, Array]:
    """(albedo, relief) of old leather: mottled, pebbled, with a few scuffs."""
    broad, pebble = _noise(1024, 2.4, seed)[:rows, :cols], _noise(1024, 1.1, seed + 1)[:rows, :cols]
    scuff = _smooth(0.70, 0.82, _grain(1024, 9, 1.6, seed + 2)[:rows, :cols])
    albedo = _rgb(color) * (0.55 + 0.9 * broad)[..., None]
    albedo = albedo + (scuff * 0.35)[..., None] * (_rgb("#b98a58") - albedo)
    return albedo, _blur(pebble, 1.0) * 2.0 + broad * 2


def _rub(albedo: Array, where: Array, seed: int) -> Array:
    """Leather worn to its tan core, in patches."""
    patchy = _smooth(0.34, 0.68, _noise(1024, 1.9, seed)[: where.shape[0], : where.shape[1]])
    return albedo + (np.clip(where, 0, 1) * patchy)[..., None] * (_rgb("#c0925e") - albedo)


def _lettering(rows: int, cols: int, text: str, size: float, room: float, center: float) -> Array:
    """The title in capitals, at most `size` high and `room` wide."""
    spaced = "\u2009".join(text)
    font = ImageFont.truetype(_TOME_FONT, round(size))
    if font.getlength(spaced) > room:
        font = ImageFont.truetype(_TOME_FONT, int(size * room / font.getlength(spaced)))
    image = Image.new("L", (cols, rows))
    ImageDraw.Draw(image).text((center, rows / 2), spaced, font=font, fill=255, anchor="mm")
    return np.asarray(image, dtype=float) / 255


def _spine_face(tome: _Tome, seed: int) -> tuple[Array, Array]:
    """The spine toward the viewer: (color, mask)."""
    s = TOME_SCALE
    cols, rows = round((tome.right - tome.left) * s), round((tome.bottom - tome.top) * s)
    x, y = np.meshgrid(np.arange(cols) + 0.5, np.arange(rows) + 0.5)
    albedo, height = _hide(rows, cols, tome.leather, seed)
    across = (y / rows - 0.5) * 2
    board = 3.4 * s  # the covers' edges, above and below the rounded back
    to_edge = np.minimum(y, rows - y)
    back = _smooth(board - s, board + s, to_edge)
    height += np.sqrt(np.clip(1 - (across * 0.97) ** 2, 0, 1)) * rows * 0.34 * back
    height += (
        (1 - back)
        * np.sqrt(np.clip(1 - ((to_edge - board / 2) / (board / 2)) ** 2, 0, 1))
        * s
        * 2.2
    )

    gold = np.zeros((rows, cols))
    bands = np.linspace(0, cols, 7)[1:-1]
    ridge = np.zeros(cols)
    for band in np.delete(bands, 2):  # the label takes the place of the middle one
        d = (x[0] - band) / s
        ridge = np.maximum(ridge, np.exp(-((d / 2.1) ** 4)))
        for line in (-4.6, 4.6):
            gold = np.maximum(gold, np.exp(-(((d - line) / 0.42) ** 4))[None, :] * back)
    for end in (4.0, 6.0, cols / s - 6.0, cols / s - 4.0):
        gold = np.maximum(gold, np.exp(-(((x / s - end) / 0.36) ** 4)) * back)
    height += ridge[None, :] * back * s * 2.6

    # Title on a pasted label between the second and the fourth band; tools in the outer panels.
    first, last = bands[1] + 6 * s, bands[3] - 6 * s
    inset = np.minimum(np.minimum(x - first, last - x) / s, (to_edge - board) / s - 1.6)
    on_label = _smooth(-0.3, 0.3, inset)
    height += on_label * 0.8
    grain = _noise(1024, 2.2, seed + 7)[:rows, :cols]
    albedo = albedo * (1 - on_label[..., None]) + (
        _rgb(tome.label) * (0.6 + 0.8 * grain)[..., None] * on_label[..., None]
    )
    gold *= 1 - on_label
    gold = np.maximum(gold, on_label * np.exp(-(((inset - 1.5) / 0.4) ** 4)))
    letter_size = (rows - 2 * board) * 0.56
    letters = _lettering(
        rows, cols, tome.title, letter_size, last - first - 9 * s, (first + last) / 2
    )
    gold = np.maximum(gold, letters)
    for panel in (
        (bands[0] + bands[1]) / 2,
        (bands[3] + bands[4]) / 2,
        bands[0] / 2,
        (bands[4] + cols) / 2,
    ):
        dx, dy = np.abs(x - panel) / s, np.abs(y - rows / 2) / s
        reach = dx * 0.62 + dy
        size = rows / s * 0.24
        gold = np.maximum(gold, np.exp(-(((reach - size) / 0.45) ** 4)) + (np.hypot(dx, dy) < 1.5))

    # Gilding survives where no hand went.
    kept = 0.30 + 0.70 * _smooth(0.36, 0.60, _noise(1024, 1.5, seed + 8)[:rows, :cols])
    leaf = np.clip(gold, 0, 1) * kept
    ends = np.exp(-np.minimum(x, cols - x) / (3.5 * s))
    albedo = _rub(albedo, 0.75 * ends + 0.55 * ridge[None, :] * back + 0.45 * (1 - back), seed + 9)
    albedo = albedo + leaf[..., None] * (_rgb("#e2b25c") - albedo)
    color = _lit(height - leaf * 0.9, albedo, 0.10 + 0.55 * leaf)
    # Shade in the joint between the back and the boards.
    color *= (1 - 0.6 * np.exp(-(((to_edge - board) / (0.9 * s)) ** 2)))[..., None]
    # The back is a little shorter than the boards, with a rounded head and tail.
    side = np.minimum(x, cols - x) / s
    mask = _smooth(-0.3, 0.3, side - back * (0.8 + 1.6 * np.abs(across) ** 3) - 0.2)
    return color, mask


def _fore_edge_face(tome: _Tome, seed: int) -> tuple[Array, Array]:
    """The leaves toward the viewer, between two boards held by brass clasps: (color, mask)."""
    s = TOME_SCALE
    cols, rows = round((tome.right - tome.left) * s), round((tome.bottom - tome.top) * s)
    x, y = np.meshgrid(np.arange(cols) + 0.5, np.arange(rows) + 0.5)
    hide, relief = _hide(rows, cols, tome.leather, seed)
    board = 4.2 * s
    to_edge = np.minimum(y, rows - y)
    side = np.minimum(x, cols - x)
    is_board = _smooth(board - 0.6, board + 0.6, to_edge)
    is_board = 1 - is_board
    # Leaves: uneven gatherings, edges gone brown, a few standing proud.
    sag = (_noise(1024, 3.2, seed + 3)[:rows, :cols] - 0.5) * 3 * s
    lookup = np.clip((y + sag).astype(int), 0, 1023)
    rng = np.random.default_rng(seed)
    leaf_tone = _blur(np.repeat(rng.random(1024)[:, None], 8, 1), 0.7)[:, 4]
    gathering = 0.5 + 0.5 * np.cos(2 * np.pi * (y + sag) / (3.1 * s))
    fibers = _grain(1024, 40, 1.4, seed + 4)[:rows, :cols]
    paper_tone = 0.30 + 0.34 * leaf_tone[lookup] + 0.20 * gathering + 0.34 * (fibers - 0.3)
    paper = _ramp(
        np.clip(paper_tone, 0, 1),
        [(0.0, "#4a2d14"), (0.4, "#a17a47"), (0.75, "#d9bb85"), (1.0, "#f0dcb0")],
    )
    stain = _smooth(0.60, 0.70, _noise(1024, 2.6, seed + 5)[:rows, :cols])
    paper *= (1 - 0.30 * stain)[..., None]
    leaves_height = leaf_tone[lookup] * 1.6 + gathering * 1.2
    leaves = _lit(leaves_height, paper, 0.0)
    # The upper board overhangs and shades them, and they curve away at both ends.
    depth = (y - board) / s
    leaves *= (0.30 + 0.70 * _smooth(0, 7, depth))[..., None]
    leaves *= (0.35 + 0.65 * _smooth(3, 16, side / s))[..., None]

    bulge = np.sqrt(np.clip(1 - ((to_edge - board / 2) / (board / 2)) ** 2, 0, 1)) * s * 2.4
    hide = _rub(hide, 0.35 + 0.6 * np.exp(-side / (6 * s)), seed + 6)
    boards = _lit(relief + bulge, hide, 0.10)
    color = boards * is_board[..., None] + leaves * (1 - is_board[..., None])

    # Two clasps: a leather strap over the leaves, a brass plate at each end of it.
    for center in (0.22, 0.78):
        across = np.abs(x - center * cols) / s
        strap = _smooth(0.25, -0.25, across - 4.6)
        shadow = _smooth(0, 4 * s, x - (center * cols - 1.5 * s)) * _smooth(8.5, 4.6, across)
        color *= (1 - 0.55 * shadow * (1 - is_board))[..., None]
        band = np.sqrt(np.clip(1 - (across / 5.2) ** 2, 0, 1)) * 2 * s
        color = (
            color * (1 - strap[..., None])
            + _lit(relief + band, hide * 0.8, 0.12) * strap[..., None]
        )
        plate = _smooth(0.25, -0.25, across - 6.2) * _smooth(9.6, 9.0, to_edge / s)
        rivet = np.hypot(across, to_edge / s - 5.4)
        dome = np.sqrt(np.clip(1 - (rivet / 2.0) ** 2, 0, 1)) * 2.4 * s
        bevel = np.minimum(np.minimum(6.2 - across, 9.3 - to_edge / s) / 1.2, 1).clip(0) * 1.4 * s
        worn = _noise(1024, 1.8, seed + 11)[:rows, :cols]
        brass = _rgb("#b27a30") * (0.55 + 0.8 * worn)[..., None]
        color = color * (1 - plate[..., None]) + _lit(bevel + dome, brass, 0.75) * plate[..., None]
    inset = _smooth(-0.3, 0.3, side / s - (1 - is_board) * 3.0 - 0.3)
    corner = np.hypot(np.clip(2.2 - side / s, 0, None), np.clip(2.2 - to_edge / s, 0, None))
    return color, inset * _smooth(0.3, -0.3, corner - 2.2)


def _cover_face(tome: _Tome, seed: int) -> tuple[Array, Array]:
    """The upper cover, foreshortened, with a gilt frame: (color, mask)."""
    s = TOME_SCALE
    cols, rows = round((tome.right - tome.left) * s), round(tome.cover * s)
    x, y = np.meshgrid(np.arange(cols) + 0.5, np.arange(rows) + 0.5)
    far = 1 - y / rows
    albedo, height = _hide(rows, cols, tome.leather, seed + 20)
    inset = far * tome.cover * s * 0.62
    side = (np.minimum(x, cols - x) - inset) / s
    deep = far * tome.cover * 7  # true depth on the cover, in units
    whole = tome.cover * 7
    frame = np.minimum(np.minimum(side, deep * 1.0), whole - deep)
    gold = np.exp(-(((frame - 9) / 1.3) ** 4)) + np.exp(-(((frame - 14) / 0.7) ** 4))
    kept = _smooth(0.34, 0.62, _noise(1024, 1.6, seed + 21)[:rows, :cols])
    albedo = _rub(albedo, np.exp(-np.clip(np.minimum(side, deep / 3), 0, None) / 2.5), seed + 22)
    leaf = np.clip(gold, 0, 1) * kept * 0.8
    albedo = albedo + leaf[..., None] * (_rgb("#e2b25c") - albedo)
    color = _lit(height * 0.5, albedo, 0.05 + 0.4 * leaf) * 1.25
    return color, _smooth(-0.3, 0.3, side)


def _stack(
    tomes: list[_Tome], lamp: tuple[float, float, float], foot: tuple[float, float, float]
) -> str:
    """The books, lowest first, as an SVG <image>. `lamp` is x, y and reach of the light; `foot` is
    center x, half width and y of what stands on the top one."""
    s = TOME_SCALE
    size = (CORNER_H * s, CORNER_W * s)
    color, alpha = np.zeros((*size, 3)), np.zeros(size)
    px, py = np.meshgrid((np.arange(size[1]) + 0.5) / s, (np.arange(size[0]) + 0.5) / s)

    def put(face: tuple[Array, Array], left: float, top: float) -> None:
        paint, mask = face
        x0, y0 = round(left * s), round(top * s)
        area = np.s_[y0 : y0 + mask.shape[0], x0 : x0 + mask.shape[1]]
        color[area] = paint * mask[..., None] + color[area] * (1 - mask[..., None])
        alpha[area] = np.maximum(alpha[area], mask)

    for index, tome in enumerate(tomes):
        seed = 500 + 40 * index + int(tome.left)
        put(_cover_face(tome, seed), tome.left, tome.top - tome.cover)
        above = tomes[index + 1] if index + 1 < len(tomes) else None
        center, half, line = (
            ((above.left + above.right) / 2, (above.right - above.left) / 2, above.bottom)
            if above
            else foot
        )
        # What stands on the cover presses a soft shadow into it.
        reach = np.hypot(np.clip(np.abs(px - center) - half, 0, None), (py - line) * 1.6)
        on_cover = (py < tome.top) & (py > tome.top - tome.cover)
        color[on_cover] *= (1 - 0.8 * np.exp(-((reach / 5.5) ** 2)))[on_cover][..., None]
        face = _spine_face(tome, seed) if tome.title else _fore_edge_face(tome, seed)
        put(face, tome.left, tome.top)

    lamp_x, lamp_y, reach = lamp
    light = 0.42 + 1.0 * np.exp(
        -(((px - lamp_x) / reach) ** 2 + ((py - lamp_y) / (reach * 1.15)) ** 2)
    )
    warm = np.stack([light, light**1.08 * 0.84, light**1.2 * 0.60], axis=-1)
    top = round(min(tome.top - tome.cover for tome in tomes)) - 1
    pixels = np.dstack([np.clip(color * warm, 0, 1), alpha])[top * s :]
    buffer = io.BytesIO()
    Image.fromarray((pixels * 255).round().astype(np.uint8), "RGBA").save(
        buffer, format="WEBP", quality=80, method=6
    )
    data = base64.b64encode(buffer.getvalue()).decode()
    return f'<image y="{top}" width="{CORNER_W}" height="{CORNER_H - top}" href="data:image/webp;base64,{data}"/>'


def _corner(body: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 400" width="640" height="800">'
        f"<defs>{_CORNER_DEFS}</defs>{body}</svg>\n"
    )


def _candle_svg(holder: tuple[Array, Array]) -> str:
    books = _stack(
        [
            _Tome(12, 290, 355, 398, 17, "#64211a", "PHILIDOR"),
            _Tome(36, 262, 312, 349, 17, "#3a2617"),
        ],
        lamp=(146, 250, 170),
        foot=(146, 62, 303),
    )
    return _corner(
        '<circle cx="146" cy="104" r="146" fill="url(#glow)"/>'
        '<ellipse cx="150" cy="398" rx="150" ry="12" fill="#000" opacity=".6" filter="url(#shade)"/>'
        f"{books}"
        f"{_embed(*holder)}"
        # Candle with runs of wax.
        '<path d="M125 251V156c0-9 5-5 9-7 8-4 18 3 24 0 6-2 9 0 9 7v95q-21 6-42 0z" fill="url(#wax)"/>'
        '<path d="M125 251V156c0-9 5-5 9-7 8-4 18 3 24 0 6-2 9 0 9 7v95q-21 6-42 0z" fill="url(#melt)"/>'
        '<path d="M125 158c-4 14-2 34-3 46 0 7 7 7 7 0 1-12 0-24 4-34zM167 160c3 20 3 46 4 66 0 8-8 8-8 0-1-20-1-40-4-56z" fill="url(#wax)" stroke="#7b5226" stroke-width=".7" stroke-opacity=".6"/>'
        '<ellipse cx="146" cy="153" rx="17" ry="4" fill="#ffd994"/>'
        '<path d="M146 153q-2-9 1-16" fill="none" stroke="#241007" stroke-width="2.6" stroke-linecap="round"/>'
    )


_FLAME = "M147 74c7 20 17 33 15 50-1 13-8 21-16 21s-15-8-15-20c0-17 13-29 16-51z"
_FLAME_CORE = "M147 98c4 12 9 19 8 29-1 9-5 13-9 13s-8-5-8-12c0-10 7-17 9-30z"


def _flame_svg(path: str, fill: str) -> str:
    """One layer of the flame, in a frame of 60 x 90 around it (.theme-corner in index.css)."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="116 62 60 90" width="120" height="180">'
        f'<defs>{_CORNER_DEFS}</defs><path d="{path}" fill="{fill}" filter="url(#soft)"/></svg>\n'
    )


def _embed(color: Array, alpha: Array) -> str:
    """A picture of the still life's whole frame, as an SVG <image>."""
    buffer = io.BytesIO()
    pixels = (np.clip(np.dstack([color, alpha]), 0, 1) * 255).round().astype(np.uint8)
    Image.fromarray(pixels, "RGBA").save(buffer, format="WEBP", quality=84, method=6)
    data = base64.b64encode(buffer.getvalue()).decode()
    return f'<image width="{CORNER_W}" height="{CORNER_H}" href="data:image/webp;base64,{data}"/>'


def _hourglass_svg(stand: tuple[Array, Array]) -> str:
    books = _stack(
        [
            _Tome(24, 300, 360, 398, 15, "#4a2c17", "RUY LOPEZ"),
            _Tome(40, 284, 325, 355, 15, "#3b3a22", "GRECO"),
        ],
        lamp=(130, 270, 190),
        foot=(160, 116, 318),
    )
    return _corner(
        '<circle cx="160" cy="190" r="150" fill="url(#glow)" opacity=".45"/>'
        '<ellipse cx="170" cy="398" rx="150" ry="12" fill="#000" opacity=".6" filter="url(#shade)"/>'
        f"{books}{_embed(*stand)}"
    )


# The inside of the glass, in the shader's units. The same shape as in frontend/src/lib/hourglassSand.ts.
GLASS_HALF_H, GLASS_BULB, GLASS_NECK = 0.635, 0.30, 0.014


def _glass(size: int) -> tuple[Array, Array]:
    """The empty hourglass, in the wheel's frame: hardly there, but for its edges and reflections."""
    y, x = ((np.mgrid[0:size, 0:size] + 0.5) / size - 0.5) * 2.0
    s = np.abs(y) / GLASS_HALF_H
    half = GLASS_NECK + (GLASS_BULB - GLASS_NECK) * _smooth(0, 0.8, s)
    u = x / half
    inside = _smooth(1.0, 0.97, np.abs(u)) * (s < 1.02)
    edge = np.exp(-(((np.abs(x) - half - 0.006) / 0.0075) ** 2)) * (s < 1.02)
    body = inside * (0.05 + 0.30 * np.abs(u) ** 7)
    span = _smooth(0.22, 0.42, s) * _smooth(0.94, 0.72, s)
    shine = 0.62 * np.exp(-(((u + 0.66) / 0.075) ** 2)) * span
    shine += 0.22 * np.exp(-(((u - 0.74) / 0.05) ** 2)) * span
    shine += 0.16 * np.exp(-(((u + 0.40) / 0.10) ** 2)) * span * (y < 0)
    alpha = np.clip(np.maximum(0.62 * edge, body) + shine * inside, 0, 0.9)
    return np.broadcast_to(_rgb("#fff0d2"), (size, size, 3)), alpha


def build_corners() -> None:
    _THEME_DIR.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        jobs = ((CANDLE_HOLDER, 250), (STAND, 250), (WHEEL, 220), (COG, 280))
        holder, stand, wheel, cog = pool.map(lambda job: _metal(*job), jobs)
    for name, svg in (
        ("candle", _candle_svg(holder)),
        ("flame", _flame_svg(_FLAME, "url(#flame)")),
        ("flame-core", _flame_svg(_FLAME_CORE, "#fff8dc")),
        ("hourglass", _hourglass_svg(stand)),
    ):
        path = _THEME_DIR / f"{name}.svg"
        path.write_text(svg, encoding="utf-8")
        print(f"{path.relative_to(_ASSETS)}  {path.stat().st_size / 1024:.0f} KB")
    metal, cover = wheel
    glass, veil = _glass(cover.shape[0])
    alpha = cover + veil * (1 - cover)
    mixed = metal * cover[..., None] + glass * (veil * (1 - cover))[..., None]
    _save(mixed / np.maximum(alpha, 1e-3)[..., None], _THEME_DIR / "wheel.webp", 82, alpha)
    _save(cog[0], _THEME_DIR / "cog.webp", 84, cog[1])


_PARTS: dict[str, Callable[[], None]] = {
    "shelves": build_shelves,
    "walnut": build_walnut,
    "page": build_page,
    "pieces": build_pieces,
    "corners": build_corners,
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
