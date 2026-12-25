"""Generate the art of the "FlawChess Valley" app theme (the summer valley where the bots live).

The one theme whose pictures are drawn by the image model of the bot portraits
(scripts/gen_persona_avatars.py), because it has to look like them. The chosen drawings are committed
as masters in `frontend/src/assets/themes-source/flawchess-valley`, with their prompts in `PROMPTS.md`
there. This script turns them into the app's files, offline and always the same: it cuts the figures
out of their magenta background, squeezes and inks the chess pieces, and paints the board itself, which
needs exact squares. Outputs are committed, because the build has no Python step:

    frontend/src/assets/themes/flawchess-valley/valley.webp       the valley (page backdrop)
    frontend/src/assets/themes/flawchess-valley/vix.webp          Vix at her tree stump, lower left page corner
    frontend/src/assets/themes/flawchess-valley/hilda.webp        Hilda at the tea table, lower right page corner
    frontend/src/assets/themes/flawchess-valley/*-blink.webp      their closed eyes, laid over them for a moment
    frontend/src/assets/themes/flawchess-valley/balloon.webp      Mira's balloon, hovers before the mountain
    frontend/src/assets/themes/flawchess-valley/coco.webp         Coco on the swing under the tree house
    frontend/src/assets/themes/flawchess-valley/swing-loops.svg   what ties her ropes to the branch
    frontend/src/assets/themes/flawchess-valley/ziggy.webp        Ziggy, comes buzzing by
    frontend/src/assets/themes/flawchess-valley/board.webp        the painted board
    frontend/src/assets/themes/flawchess-valley/board-mini.webp   the same for mini boards, without the fine lines
    frontend/src/assets/themes/flawchess-valley/pieces/*.webp     chunky toy pieces
    frontend/src/assets/themes/flawchess-valley/*.svg             bunting, halftone dots, the "pow" of a marked
                                                            square and the wave in the evaluation bar

    uv run --group maia-inference python -m scripts.gen_flawchess_valley_theme_art [page|corners|sprites|board|pieces|ornaments ...]
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

import numpy as np
from PIL import Image, ImageFilter

from scripts.gen_exile_theme_art import _ASSETS, Array, _blur, _noise, _ramp, _rgb, _save, _smooth

_THEME_DIR = _ASSETS / "themes" / "flawchess-valley"
_MASTERS_DIR = _ASSETS / "themes-source" / "flawchess-valley"

INK = "#1d1310"
"""The outline of every drawing in the theme (`--ink` in index.css)."""

PAGE_SIZE = (2560, 1440)
CORNER_PX = 720
BOARD_PX = 1440
MINI_PX = 480
PIECE_PX = 256


# ---- Cutting out ------------------------------------------------------------------------------------


def _master(name: str) -> Array:
    with Image.open(_MASTERS_DIR / f"{name}.webp") as image:
        return np.asarray(image.convert("RGB")).astype(float) / 255


def _magenta(rgb: Array) -> Array:
    """How much of the magenta background is in a pixel: 1 on the background, about 0 on the drawing."""
    return np.minimum(rgb[..., 0], rgb[..., 2]) - rgb[..., 1]


KEY_LIMIT = 0.62
EDGE_REACH_PX = 5


def _cut_out(rgb: Array) -> tuple[Array, Array]:
    """A drawing without its background, as color and alpha.

    Only pixels beside the background are unmixed from it. Inside, a pink ear or a mauve belly would
    turn see-through.
    """
    much = _magenta(rgb)
    background = much > KEY_LIMIT
    key = np.median(rgb[background], axis=0)
    near = _grown(background, EDGE_REACH_PX)
    share = np.where(near, np.clip((much - 0.06) / (_magenta(key[None, :])[0] - 0.1), 0, 1), 0)
    alpha = 1 - share
    color = (rgb - share[..., None] * key) / np.maximum(alpha, 0.05)[..., None]
    # What is left of the pink in the outline goes: red and blue down to a little over green.
    # Shaded background shows through wicker and ropes, too small to be cut out: it loses its pink as well.
    extra = np.maximum(_magenta(color) - np.where(near, 0.03, 0.12), 0)
    color[..., 0] -= extra
    color[..., 2] -= extra
    return np.clip(color, 0, 1), alpha


def _grown(mask: Array, reach: int) -> Array:
    image = Image.fromarray((mask * 255).astype(np.uint8))
    return np.asarray(image.filter(ImageFilter.MaxFilter(reach * 2 + 1))) > 0


def _resized(color: Array, alpha: Array, size: tuple[int, int]) -> tuple[Array, Array]:
    """Scaled with premultiplied color, or the edge takes on what is behind the drawing."""
    layers = [
        np.asarray(
            Image.fromarray(layer.astype(np.float32), "F").resize(size, Image.Resampling.LANCZOS)
        )
        for layer in (*(np.moveaxis(color * alpha[..., None], 2, 0)), alpha)
    ]
    solid = np.clip(layers[3], 0, 1)
    return np.clip(np.dstack(layers[:3]) / np.maximum(solid, 1e-3)[..., None], 0, 1), solid


Box = tuple[int, int, int, int]


def _bounds(alpha: Array) -> Box:
    rows, columns = np.where(alpha.max(axis=1) > 0.3)[0], np.where(alpha.max(axis=0) > 0.3)[0]
    return int(columns[0]), int(rows[0]), int(columns[-1]) + 1, int(rows[-1]) + 1


def _cropped(color: Array, alpha: Array, box: Box) -> tuple[Array, Array]:
    x0, y0, x1, y1 = box
    return color[y0:y1, x0:x1], alpha[y0:y1, x0:x1]


# ---- The page ---------------------------------------------------------------------------------------


SHELDON_AT = (1860, 1025)
"""Where the redrawn front of the snail shell house goes in the valley (its upper left corner)."""
SHELDON_FEATHER_PX = 12


def build_page() -> None:
    valley = _master("valley")
    assert valley.shape[:2] == PAGE_SIZE[::-1]
    house = _master("sheldon")
    height, width = house.shape[:2]
    y, x = np.mgrid[0:height, 0:width]
    edge = np.minimum(np.minimum(x, width - 1 - x), np.minimum(y, height - 1 - y))
    cover = _smooth(0, SHELDON_FEATHER_PX, edge)[..., None]
    left, top = SHELDON_AT
    place = valley[top : top + height, left : left + width]
    place[:] = place * (1 - cover) + house * cover
    _save(valley, _THEME_DIR / "valley.webp", quality=80)


# ---- The two players in the corners -------------------------------------------------------------------

EYES: dict[str, Box] = {"vix": (480, 215, 720, 330), "hilda": (500, 130, 720, 200)}
"""Where the closed eyes differ from the open ones, in pixels of the 1024 px masters."""


BLINK_PAD_PX = 12


def _padded(box: Box) -> Box:
    return (
        box[0] - BLINK_PAD_PX,
        box[1] - BLINK_PAD_PX,
        box[2] + BLINK_PAD_PX,
        box[3] + BLINK_PAD_PX,
    )


def build_corners() -> None:
    for name, eyes in EYES.items():
        color, alpha = _cut_out(_master(name))
        shut, _ = _cut_out(_master(f"{name}-blink"))
        small, small_alpha = _resized(color, alpha, (CORNER_PX, CORNER_PX))
        _save(small, _THEME_DIR / f"{name}.webp", quality=84, alpha=small_alpha)
        x0, y0, x1, y1 = eyes
        cover = np.zeros(alpha.shape)
        cover[y0:y1, x0:x1] = 1
        cover = _blur(cover, 5) * alpha
        # A small picture of its own; index.css puts it back in its place by the same numbers.
        shut, cover = _cropped(shut, cover, _padded(eyes))
        _save(shut, _THEME_DIR / f"{name}-blink.webp", quality=84, alpha=cover)


# ---- Moving figures ---------------------------------------------------------------------------------

SPRITE_HEIGHTS = {"balloon": 420, "coco": 553, "ziggy": 150}
COCO_MORE_ROPE = 0.202
"""The ropes reach up to the branch in the picture: their upper part again, as a share of the drawing."""
COCO_LEFT_ROPE = (0.35, 0.052)
"""The branch hangs lower at the left rope, which ends sooner: columns up to the first share of the
width are empty above the second share of the height. The ends are hidden by the knots."""


def build_sprites() -> None:
    for name, height in SPRITE_HEIGHTS.items():
        color, alpha = _cut_out(_master(name))
        color, alpha = _cropped(color, alpha, _bounds(alpha))
        if name == "coco":  # Looks toward the page from the tree on its left side.
            color, alpha = color[:, ::-1], alpha[:, ::-1]
            more = round(alpha.shape[0] * COCO_MORE_ROPE)
            color, alpha = np.concatenate([color[:more], color]), np.concatenate([alpha[:more], alpha])  # fmt: skip
            columns, rows = COCO_LEFT_ROPE
            alpha[: round(alpha.shape[0] * rows), : round(alpha.shape[1] * columns)] = 0
        width = round(alpha.shape[1] * height / alpha.shape[0])
        print(name, width, height)
        color, alpha = _resized(color, alpha, (width, height))
        _save(color, _THEME_DIR / f"{name}.webp", quality=84, alpha=alpha)


# ---- The pieces -------------------------------------------------------------------------------------

PIECE_ORDER = "KQRBNP"
# Rows of the stem in the master, how long it stays, and the height of the piece in shares of a square.
PIECE_CUTS: dict[str, tuple[int, int, float, float]] = {
    "K": (690, 940, 0.12, 0.95),
    "Q": (660, 940, 0.12, 0.92),
    "R": (650, 940, 0.26, 0.83),
    "B": (752, 950, 0.12, 0.91),
    "N": (0, 0, 1.0, 0.91),
    "P": (795, 960, 0.24, 0.78),
}
PIECE_WIDEN = 1.17
"""The pieces are drawn like tall wooden ones; a diagram's are nearly as wide as high."""
PIECE_FOOT = 0.965
"""Where a piece stands, from the top of its square."""
INK_SHARE = 0.011
"""The outer outline is this much bolder than drawn (share of a square), to hold on a mini board."""
WORK_PX = PIECE_PX * 4

# By brightness of the ivory drawing: ink, shade, body, light.
WHITE_RAMP = [(0.0, INK), (0.22, "#3a2415"), (0.60, "#d99a5e"), (0.80, "#ffe9c4"), (0.90, "#fff6e2"), (1.0, "#ffffff")]  # fmt: skip
BLACK_RAMP = [(0.0, INK), (0.22, "#1d1310"), (0.60, "#3b2c3c"), (0.80, "#64506a"), (0.90, "#7d688a"), (1.0, "#d9c9e6")]  # fmt: skip


def build_pieces() -> None:
    color, alpha = _cut_out(_master("pieces"))
    filled = alpha.max(axis=0) > 0.3
    edges = np.flatnonzero(np.diff(np.concatenate([[False], filled, [False]]).astype(int)))
    columns = list(zip(edges[::2], edges[1::2], strict=True))
    assert len(columns) == len(PIECE_ORDER)
    for piece, (x0, x1) in zip(PIECE_ORDER, columns, strict=True):
        shape = _squeezed(piece, color[:, x0:x1], alpha[:, x0:x1])
        for side, ramp in (("w", WHITE_RAMP), ("b", BLACK_RAMP)):
            _save_piece(f"{side}{piece}", *shape, ramp)


def _squeezed(piece: str, color: Array, alpha: Array) -> tuple[Array, Array]:
    """The piece on its square, WORK_PX wide, with a short stem."""
    top, bottom, keep, height = PIECE_CUTS[piece]
    parts = [(color[:top], alpha[:top]), (color[top:bottom], alpha[top:bottom]), (color[bottom:], alpha[bottom:])]  # fmt: skip
    if bottom:
        stem = parts[1]
        parts[1] = _resized(*stem, (stem[1].shape[1], round((bottom - top) * keep)))
    color, alpha = (np.concatenate([part[i] for part in parts if part[1].size]) for i in (0, 1))
    color, alpha = _cropped(color, alpha, _bounds(alpha))
    high = round(WORK_PX * height)
    wide = round(alpha.shape[1] * high / alpha.shape[0] * (1 if piece == "N" else PIECE_WIDEN))
    color, alpha = _resized(color, alpha, (wide, high))
    square, cover = np.zeros((WORK_PX, WORK_PX, 3)), np.zeros((WORK_PX, WORK_PX))
    x, y = (WORK_PX - wide) // 2, round(WORK_PX * PIECE_FOOT) - high
    square[y : y + high, x : x + wide] = color
    cover[y : y + high, x : x + wide] = alpha
    return square, cover


def _save_piece(name: str, color: Array, alpha: Array, ramp: list[tuple[float, str]]) -> None:
    light = color @ np.array([0.299, 0.587, 0.114])
    paint = _ramp(light, ramp)
    # The knight's eye is the one white thing on the drawing, and stays white on the black knight.
    grey = np.ptp(color, axis=2) < 0.05
    eye = _blur((grey & (light > 0.93)).astype(float), 1.5)[..., None]
    paint = paint * (1 - eye) + eye
    outline = _grown(alpha > 0.5, round(INK_SHARE * WORK_PX)).astype(float)
    outline = np.maximum(_blur(outline, 1.5), alpha)
    paint = paint * alpha[..., None] + _rgb(INK) * (1 - alpha[..., None])
    small, cover = _resized(paint, outline, (PIECE_PX, PIECE_PX))
    _save(small, _THEME_DIR / "pieces" / f"{name}.webp", quality=88, alpha=cover)


# ---- The board --------------------------------------------------------------------------------------

BOARD_LIGHT = "#fff3d6"
BOARD_DARK = "#92bd63"


def _painted_board(size: int, fine: bool) -> Array:
    """Eight by eight painted squares: a hard cel shade along the lower right, light at the upper left."""
    square = size // 8
    y, x = np.mgrid[0:size, 0:size] + 0.5
    column, row = (x // square).astype(int), (y // square).astype(int)
    u, v = x / square - column, y / square - row
    dark = (column + row) % 2 == 1
    wobble = (_noise(size, 2.6, 5) - 0.5) * (0.10 if fine else 0)
    # Distance to the lower right edges and to the upper left ones, a little uneven like a brush line.
    shade = _smooth(0.075, 0.066, np.minimum(1 - u, 1 - v) + wobble * 0.5)
    lit = _smooth(0.070, 0.060, np.minimum(u, v) + wobble * 0.5)
    color = np.where(dark[..., None], _rgb(BOARD_DARK), _rgb(BOARD_LIGHT))
    under = np.where(dark[..., None], _rgb("#78a54b"), _rgb("#f6dcae"))
    over = np.where(dark[..., None], _rgb("#aacf7e"), _rgb("#fffaea"))
    color = color * (1 - lit[..., None]) + over * lit[..., None]
    color = color * (1 - shade[..., None]) + under * shade[..., None]
    if fine:
        color += (_noise(size, 2.2, 9)[..., None] - 0.5) * 0.045
    # The ink between the squares.
    thick = 0.0085 if fine else 0.014
    gap = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v))
    ink = _smooth(thick + 0.006, thick - 0.004, gap + wobble * 0.06) * (0.62 if fine else 0.5)
    return color * (1 - ink[..., None]) + _rgb("#3c4a22") * ink[..., None]


def build_board() -> None:
    _save(_painted_board(BOARD_PX, fine=True), _THEME_DIR / "board.webp", quality=82)
    _save(_painted_board(MINI_PX, fine=False), _THEME_DIR / "board-mini.webp", quality=82)


# ---- Ornaments --------------------------------------------------------------------------------------

PENNANTS = ["#e2503c", "#ffc83a", "#3f8fd6", "#8c5fd0"]


def _svg(name: str, width: float, height: float, body: str, extra: str = "") -> None:
    path = _THEME_DIR / f"{name}.svg"
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
        f'viewBox="0 0 {width:g} {height:g}"{extra}>{body}</svg>\n'
    )
    print(f"{path.relative_to(_ASSETS)}  {path.stat().st_size / 1024:.1f} KB")


def _bunting() -> None:
    """One swag of the garland under the navigation, drawn at four times its size."""
    width, height, sag = 640, 120, 26
    flags = []
    step = width / len(PENNANTS)
    for index, color in enumerate(PENNANTS):
        x = step * (index + 0.5)
        y = 6 + sag * np.sin(np.pi * x / width)
        lean = np.degrees(np.arctan(sag * np.pi / width * np.cos(np.pi * x / width)))
        flags.append(
            f'<g transform="translate({x:.1f} {y:.1f}) rotate({lean:.1f})">'
            f'<path d="M-46 0H46L0 74Z" fill="{color}"/><path d="M20 0H46L0 74Z" fill="{INK}" opacity=".18"/>'
            f'<path d="M-30 12L-14 38" stroke="#fff" stroke-width="7" opacity=".55"/>'
            f'<path d="M-46 0H46L0 74Z" fill="none" stroke="{INK}" stroke-width="8"/></g>'
        )
    string = f'<path d="M-4 5Q{width / 2} {5 + sag * 2} {width + 4} 5" fill="none" stroke="{INK}" stroke-width="8"/>'
    _svg("bunting", width, height, f'<g stroke-linejoin="round" stroke-linecap="round">{"".join(flags)}{string}</g>')  # fmt: skip


def _halftone() -> None:
    """Printed dots that shrink from right to left, for the bands of the cards."""
    columns, pitch = 15, 11
    dots = "".join(
        f'<circle cx="{(column + 0.5) * pitch / 2:g}" cy="{pitch * (0.25 if column % 2 else 0.75):g}" '
        f'r="{0.3 + 2.5 * (column / (columns * 2)):.2f}"/>'
        for column in range(columns * 2)
    )
    _svg("halftone", columns * pitch, pitch, f'<g fill="#ee8a1d" opacity=".42">{dots}</g>')


def _burst() -> None:
    """The jagged star of a comic's POW, as a mask: filled, and its outline alone."""
    points, rng = 14, np.random.default_rng(3)
    corners = []
    for index in range(points * 2):
        angle = np.pi * index / points - np.pi / 2
        radius = (49 - 4 * rng.random()) if index % 2 == 0 else (38.5 - 2 * rng.random())
        corners.append(f"{50 + radius * np.cos(angle):.1f} {50 + radius * np.sin(angle):.1f}")
    path = f"M{'L'.join(corners)}Z"
    _svg("burst", 100, 100, f'<path d="{path}"/>')
    _svg("burst-line", 100, 100, f'<path d="{path}" fill="none" stroke="#000" stroke-width="3.2" stroke-linejoin="round"/>')  # fmt: skip


def _wave() -> None:
    """Where the two sides of the evaluation bar meet: Black's juice above, White's milk below."""
    line = "M-1 6C3 1 7 1 12 6S21 11 25 6"
    _svg("wave", 24, 12, f'<path d="{line}V-1H-1Z" fill="#56455f"/><path d="{line}V13H-1Z" fill="#fff6e2"/><path d="{line}" fill="none" stroke="{INK}" stroke-width="2"/>', ' preserveAspectRatio="none"')  # fmt: skip


ROPE = {"fill": "#c99d66", "twist": "#8d6337"}
LOOPS_VIEW = (460, 250, 440, 330)
"""The part of the branch that swing-loops.svg covers: left, top, width and height in quarter pixels of
valley.webp from (280, 700). index.css puts it back in its place by the same numbers."""
# Per rope, in the same units: where its middle turn crosses the upper and the lower edge of the branch.
LOOPS = [((532, 290), (560, 512)), ((792, 278), (802, 462))]
LOOP_PITCH, LOOP_BULGE, ROPE_WIDTH, ROPE_INK = 21, 13, 19, 5


def _swing_loops() -> None:
    """Three turns of rope around the branch for each side of Coco's swing, and the knot it hangs from."""
    parts = []
    for (x0, y0), (x1, y1) in LOOPS:
        turns, shades = [], []
        for turn in (-1, 0, 1):
            # The underside slopes: the outer turns end where the branch does there.
            left, right = x0 + turn * LOOP_PITCH, x1 + turn * LOOP_PITCH
            low = y1 - turn * LOOP_PITCH * (0.33 if x0 < 700 else 0.03)
            bend = (left + right) / 2 + LOOP_BULGE * 2
            curve = f"M{left} {y0}Q{bend:g} {(y0 + low) / 2:g} {right} {low:g}"
            shades.append(f'<path d="{curve}"/>')
            turns.append(
                f'<path d="{curve}" stroke="{INK}" stroke-width="{ROPE_WIDTH + ROPE_INK * 2}"/>'
                f'<path d="{curve}" stroke="{ROPE["fill"]}" stroke-width="{ROPE_WIDTH}"/>'
            )
            for step in np.linspace(0.06, 0.94, 9):
                a, b, c = (1 - step) ** 2, 2 * step * (1 - step), step**2
                x, y = a * left + b * bend + c * right, a * y0 + b * (y0 + low) / 2 + c * low
                half = ROPE_WIDTH / 2
                turns.append(f'<path d="M{x - half:.1f} {y + 5:.1f}L{x + half:.1f} {y - 5:.1f}" stroke="{ROPE["twist"]}" stroke-width="3.5"/>')  # fmt: skip
        parts.append(f'<g transform="translate(13 3)" stroke="{INK}" stroke-width="{ROPE_WIDTH + 6}" stroke-linecap="butt" opacity=".3">{"".join(shades)}</g>')  # fmt: skip
        parts.extend(turns)
        # The knot: the loose end sticks out behind it.
        knot = f"translate({x1} {y1 + 17})"
        parts.append(
            f'<g transform="{knot}"><path d="M10 4Q30 8 34 26" stroke="{INK}" stroke-width="{ROPE_WIDTH + ROPE_INK * 2 - 4}"/>'
            f'<path d="M10 4Q30 8 34 26" stroke="{ROPE["fill"]}" stroke-width="{ROPE_WIDTH - 4}"/>'
            f'<rect x="-25" y="-18" width="50" height="37" rx="16" fill="{ROPE["fill"]}" stroke="{INK}" stroke-width="{ROPE_INK}"/>'
            f'<path d="M-22 6Q-4 6 12 -15M-10 16Q12 12 22 -6" stroke="{INK}" stroke-width="4"/>'
            f'<path d="M-15 -8L-5 -12M4 9L13 3" stroke="{ROPE["twist"]}" stroke-width="3.5"/></g>'
        )
    left, top, width, height = LOOPS_VIEW
    body = f'<g transform="translate({-left} {-top})" fill="none" stroke-linecap="round">{"".join(parts)}</g>'
    _svg("swing-loops", width, height, body)


def build_ornaments() -> None:
    _swing_loops()
    _bunting()
    _halftone()
    _burst()
    _wave()


BUILDERS: dict[str, Callable[[], None]] = {
    "page": build_page,
    "corners": build_corners,
    "sprites": build_sprites,
    "board": build_board,
    "pieces": build_pieces,
    "ornaments": build_ornaments,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("parts", nargs="*", help=f"any of {', '.join(BUILDERS)}; default: all")
    parts: list[str] = parser.parse_args().parts
    for part in parts or BUILDERS:
        BUILDERS[part]()


if __name__ == "__main__":
    main()
