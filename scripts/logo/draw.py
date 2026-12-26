"""Draws the logo masters: a rook whose broken corner is replaced by a gold shard, glued on with gold.

    uv run python -m scripts.logo.draw    # writes frontend/src/assets/logo-source/*.svg

The cracks are random with fixed seeds, so the same code gives the same files, byte for byte.
Change the drawing here, never in the SVG files. Next step: `scripts.logo.export` for the PNGs.
"""

from __future__ import annotations

import math
import random
import re
from itertools import pairwise
from pathlib import Path

MASTERS_DIR = Path(__file__).resolve().parents[2] / "frontend/src/assets/logo-source"

type Point = tuple[float, float]
type Crack = tuple[list[Point], float, float]  # its corners, width at the start, width at the end

TIGHT_BOX = "36 50 440 440"  # a square around the rook, 4 units of air above and below
FAVICON_BOX = "110 46 292 292"  # the crown and the top of the body
FULL_BOX = "0 0 512 512"
TILE_BOX = "20 20 472 472"

INK_GROUND = "#140a05"
OUTLINE = "#8f5a26"
OUTLINE_WIDTH, OUTLINE_WIDTH_SMALL, OUTLINE_WIDTH_FAVICON = 4, 6, 9


def _bar(x0: float, x1: float, y0: float, y1: float, r: float) -> str:
    return (
        f"M{x0 + r} {y0}H{x1 - r}A{r} {r} 0 0 1 {x1} {y0 + r}V{y1 - r}"
        f"A{r} {r} 0 0 1 {x1 - r} {y1}H{x0 + r}A{r} {r} 0 0 1 {x0} {y1 - r}V{y0 + r}"
        f"A{r} {r} 0 0 1 {x0 + r} {y0}Z"
    )


CROWN = "M118 54H188V104H222V54H290V104H324V54H394V146C394 163 380 177 363 177H149C132 177 118 163 118 146Z"
BODY = "M168 193H344C345 262 354 320 382 380H130C158 320 167 262 168 193Z"
ROOK = [CROWN, BODY, _bar(106, 406, 395, 422, 11), _bar(86, 426, 437, 486, 14)]

JOINT_SEED, CRACK_SEED, FOOT_SEED = 21, 11, 4
JITTER, FOOT_JITTER = 0.08, 0.02
JOINT: list[Point] = [(264, 24), (246, 92), (276, 138), (262, 192)]
BODY_CRACK: list[Point] = [(266, 186), (290, 232), (258, 286), (288, 334), (268, 390)]
LEFT_BRANCH: list[Point] = [(258, 286), (218, 302), (198, 342)]
RIGHT_BRANCH: list[Point] = [(290, 232), (324, 246)]
FOOT: list[Point] = [(270, 388), (275, 409), (270, 432), (279, 494)]
# Rounds the corners where the branches leave the crack: under the left one, above the right one.
BRANCH_CORNERS = (
    "M241.5 295.6Q252 294.8 260.6 308.6L268 299L258 284L244 289Z"
    "M293.4 218Q297.8 227.8 304 231.2L302 236L288 233L288 220Z"
)


def _crooked(points: list[Point], jitter: float, rng: random.Random, depth: int = 2) -> list[Point]:
    """Midpoint displacement: a break is never straight, but its corners stay where they were set."""
    for _ in range(depth):
        out = [points[0]]
        for (ax, ay), (bx, by) in pairwise(points):
            length = math.hypot(bx - ax, by - ay) or 1
            k = rng.uniform(-jitter, jitter) * length
            t = rng.uniform(0.4, 0.6)
            middle = (
                ax + (bx - ax) * t - (by - ay) / length * k,
                ay + (by - ay) * t + (bx - ax) / length * k,
            )
            out += [middle, (bx, by)]
        points, jitter = out, jitter * 0.8
    return points


def _smooth(points: list[Point]) -> str:
    """A closed Catmull-Rom curve as Beziers, slightly tight so that corners still look broken."""
    n, k = len(points), 1 / 7.5
    d = f"M{points[0][0]:.1f} {points[0][1]:.1f}"
    for i in range(n):
        a, b, c, e = points[i - 1], points[i], points[(i + 1) % n], points[(i + 2) % n]
        d += (
            f"C{b[0] + (c[0] - a[0]) * k:.1f} {b[1] + (c[1] - a[1]) * k:.1f}"
            f" {c[0] - (e[0] - b[0]) * k:.1f} {c[1] - (e[1] - b[1]) * k:.1f}"
            f" {c[0]:.1f} {c[1]:.1f}"
        )
    return d + "Z"


def _ribbon(
    line: list[Point], w0: float, w1: float, rng: random.Random, uneven: float
) -> list[Point]:
    """The line with a width that swells and thins, like poured lacquer."""
    left: list[Point] = []
    right: list[Point] = []
    n = len(line)
    for i, (x, y) in enumerate(line):
        ax, ay = line[max(i - 1, 0)]
        bx, by = line[min(i + 1, n - 1)]
        length = math.hypot(bx - ax, by - ay) or 1
        nx, ny = -(by - ay) / length, (bx - ax) / length
        w = (w0 + (w1 - w0) * i / (n - 1)) / 2 * rng.uniform(1 - uneven, 1 + uneven)
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    return left + right[::-1]


def _paths(cracks: list[Crack], seed: int, jitter: float, uneven: float) -> str:
    rng = random.Random(seed)
    paths = ""
    for corners, w0, w1 in cracks:
        line = _crooked(corners, jitter, rng)
        paths += f'<path d="{_smooth(_ribbon(line, w0, w1, rng, uneven))}"/>'
        # An early version drew a highlight here. Without its random numbers, the branches after
        # the first crack would get another shape than in the chosen drawing.
        for _ in line:
            rng.random()
    return paths


def _flat_seam(paths: str) -> str:
    return f'<g fill="url(#goldflat)">{paths}</g>'


def _concave_seam(paths: str, key: str, light: float = 40) -> str:
    """Gold that lies in the crack. The light comes from the upper left (`light` is its angle in
    degrees), so the near wall is in shadow and the far wall is lit. Each tone is the same shape,
    moved away from the light and clipped to the seam."""

    def moved(x: float, y: float, fill: str) -> str:
        return f'<g transform="translate({x} {y})" fill="{fill}">{paths}</g>'

    # The shadow of the near wall, from soft to deep.
    shade = ""
    for i, (depth, tone) in enumerate([(5.2, "#c98a33"), (3.4, "#8f581c"), (1.8, "#4f2a0a")]):
        x = round(depth * math.cos(math.radians(light)), 2)
        y = round(depth * math.sin(math.radians(light)), 2)
        shade += (
            f'<mask id="cut{key}{i}" maskUnits="userSpaceOnUse" x="0" y="0" width="512" height="512">'
            f'<rect width="512" height="512" fill="#fff"/>{moved(x, y, "#000")}</mask>'
            f'<g mask="url(#cut{key}{i})" fill="{tone}">{paths}</g>'
        )
    lit_edge = f'<g transform="translate(1.6 1.1)" fill="#fff0c8" opacity=".75">{paths}</g>'
    return (
        f'<clipPath id="cut{key}">{paths}</clipPath>{lit_edge}<g clip-path="url(#cut{key})">'
        f"{moved(0, 0, '#ffeab0')}{moved(-2.4, -1.3, 'url(#goldfloor)')}{shade}</g>"
    )


def _outline(width: int) -> str:
    """Always drawn last too: seams are clipped to the middle of the outline, so they would cover
    its inner half."""
    paths = "".join(f'<path d="{part}"/>' for part in ROOK)
    return f'<g fill="none" stroke="{OUTLINE}" stroke-width="{width}" stroke-linejoin="round">{paths}</g>'


def _clip(name: str, parts: list[str]) -> str:
    paths = "".join(f'<path d="{part}"/>' for part in parts)
    return f'<clipPath id="{name}">{paths}</clipPath>'


def _gradient(name: str, direction: str, stops: list[tuple[str, str]]) -> str:
    colors = "".join(f'<stop offset="{at}" stop-color="{color}"/>' for at, color in stops)
    return f'<linearGradient id="{name}" {direction}>{colors}</linearGradient>'


ACROSS = 'x1="0" y1="0" x2="1" y2="0"'
DIAGONAL = 'x1="0" y1="0" x2="1" y2="1"'
# Every file gets the ones that it uses.
DEFS = {
    # Lit across like wood on a lathe, with dark sides: that keeps the ivory visible on white.
    "ivory": _gradient(
        "lathe1",
        ACROSS,
        [
            ("0", "#c39c62"),
            (".13", "#ecd8b0"),
            (".34", "#fff7e6"),
            (".68", "#ecd7ad"),
            ("1", "#ac7f47"),
        ],
    ),
    # The shard is deeper than its glue.
    "shard": _gradient(
        "lathe4", DIAGONAL, [("0", "#f2b44a"), (".45", "#d68e2d"), ("1", "#bd7826")]
    ),
    # The seam of the small versions: light beside the shard, richer on the ivory below.
    "flat seam": _gradient(
        "goldflat",
        'gradientUnits="userSpaceOnUse" x1="0" y1="50" x2="0" y2="400"',
        [("0", "#ffd968"), (".36", "#fdca4e"), ("1", "#f2b237")],
    ),
    "bottom of the concave seam": _gradient(
        "goldfloor",
        'gradientUnits="userSpaceOnUse" x1="60" y1="40" x2="440" y2="480"',
        [("0", "#fbd077"), (".5", "#efb450"), ("1", "#f4c162")],
    ),
    "crown": _clip("clipc", ROOK[:1]),
    "body": _clip("clipb", ROOK[1:]),
    "walnut": _gradient("tone1", DIAGONAL, [("0", "#6e4630"), ("1", "#2c180e")]),
    "app icon": '<clipPath id="clip"><rect x="24" y="24" width="464" height="464" rx="100"/></clipPath>',
}


def _rook(small: bool, outline_width: int | None = None) -> str:
    """small: for less than about 40 px. A flat, wider seam without branches, a thicker outline."""
    if small:
        joint = _flat_seam(_paths([(JOINT, 28, 28)], JOINT_SEED, JITTER, 0.09))
        corners: list[Point] = [(266, 186), (288, 240), (262, 300), (276, 390)]
        crack = _flat_seam(_paths([(corners, 28, 22)], CRACK_SEED, JITTER, 0.09))
        foot = _flat_seam(_paths([(FOOT, 22, 21)], FOOT_SEED, FOOT_JITTER, 0.07))
    else:
        joint = _concave_seam(_paths([(JOINT, 20, 20)], JOINT_SEED, JITTER, 0.09), "1", light=21)
        cracks: list[Crack] = [
            (BODY_CRACK, 20, 14),
            (LEFT_BRANCH, 13, 3.5),
            (RIGHT_BRANCH, 12, 3.5),
        ]
        paths = _paths(cracks, CRACK_SEED, JITTER, 0.09) + f'<path d="{BRANCH_CORNERS}"/>'
        crack = _concave_seam(paths, "2")
        # The foot has a seam of its own, a steadier one: its short, wide pieces would fold over.
        foot = _concave_seam(_paths([(FOOT, 14, 13.5)], FOOT_SEED, FOOT_JITTER, 0.07), "3")

    # The first line of the joint has the same seed: the shard ends exactly under its middle.
    edge = _crooked(JOINT, JITTER, random.Random(JOINT_SEED))
    shard = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in edge) + " L420 192 L420 24Z"
    outline = _outline(outline_width or (OUTLINE_WIDTH_SMALL if small else OUTLINE_WIDTH))
    ivory = "".join(f'<path d="{part}" fill="url(#lathe1)"/>' for part in ROOK)
    return (
        f'{ivory}{outline}<g clip-path="url(#clipc)"><path d="{shard}" fill="url(#lathe4)"/>{joint}</g>'
        f'<g clip-path="url(#clipb)">{crack}{foot}</g>{outline}'
    )


def _app_icon(scale: float, bleed: bool, small: bool = False) -> str:
    """The rook on plain walnut. bleed: no corners, for systems that cut their own."""
    y = 256 if bleed else 252
    shadow = (
        f'<ellipse cx="262" cy="{y + scale * 216 + 4:.0f}" rx="{200 * scale:.0f}"'
        f' ry="{22 * scale:.0f}" fill="{INK_GROUND}" opacity=".45"/>'
    )
    body = (
        f'<rect width="512" height="512" fill="url(#tone1)"/>{"" if small else shadow}'
        f'<g transform="translate(256 {y}) scale({scale}) translate(-256 -270)">{_rook(small)}</g>'
    )
    if not bleed:
        body = (
            f'<g clip-path="url(#clip)">{body}</g><rect x="29" y="29" width="454" height="454" rx="95"'
            ' fill="none" stroke="#1a0f08" stroke-width="8" opacity=".5"/>'
            '<rect x="26" y="26" width="460" height="460" rx="98" fill="none" stroke="#d99a55" stroke-width="5"/>'
        )
    return body


def _mono() -> str:
    """One color, the cracks cut out: status bar badge, stamps, print."""
    cracks: list[Crack] = [
        (JOINT, 22, 22),
        (BODY_CRACK, 24, 20),
        ([(268, 388), (284, 410), (262, 440), (276, 492)], 20, 20),
        (LEFT_BRANCH, 16, 5),
    ]
    cuts = _paths(cracks, JOINT_SEED, JITTER, 0.09)
    parts = "".join(f'<path d="{part}"/>' for part in ROOK)
    return (
        '<mask id="cut" maskUnits="userSpaceOnUse" x="0" y="0" width="512" height="512">'
        f'<rect width="512" height="512" fill="#fff"/><g fill="#000">{cuts}</g></mask>'
        f'<g mask="url(#cut)" fill="currentColor">{parts}</g>'
    )


def _write(name: str, body: str, box: str) -> None:
    used = ""
    for markup in DEFS.values():
        if f"url(#{markup.split(chr(34))[1]})" in body:
            used += markup
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}"><title>FlawChess</title>'
        f"<defs>{used}</defs>{body}</svg>"
    )
    # Ids stay unique when several files are inlined in one page.
    svg = re.sub(r'(id="|url\(#)', rf"\1fc-{name}-", svg)
    (MASTERS_DIR / f"{name}.svg").write_text(svg)


def main() -> None:
    _write("logo", _rook(small=False), TIGHT_BOX)
    _write("logo-small", _rook(small=True), TIGHT_BOX)
    # The outline is thicker, or it fades at 16 px.
    _write("favicon", _rook(small=True, outline_width=OUTLINE_WIDTH_FAVICON), FAVICON_BOX)
    _write("app-icon", _app_icon(0.76, bleed=False), TILE_BOX)
    _write("app-icon-small", _app_icon(0.82, bleed=False, small=True), TILE_BOX)
    _write("app-icon-bleed", _app_icon(0.74, bleed=True), FULL_BOX)
    _write("app-icon-maskable", _app_icon(0.69, bleed=True), FULL_BOX)
    _write("logo-mono", _mono(), TIGHT_BOX)


if __name__ == "__main__":
    main()
