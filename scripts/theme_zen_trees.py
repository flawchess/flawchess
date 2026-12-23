"""The trees of the Zen Garden's landscape: maples, a cloud-pruned pine and cedars.

Each is a flat picture that stands upright in the scene (zen_temple.glsl). Leaves are placed in 3D and
lit there, by how many other leaves lie between them and the sun, then painted from back to front.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from PIL import Image, ImageDraw

Array = np.ndarray

SUPER = 2
# Towards the sun; x to the right, y away from the viewer, z up. The same as in zen_temple.glsl.
SUN = np.array([-0.66, -0.42, 0.62]) / np.linalg.norm([-0.66, -0.42, 0.62])
SUN_LIGHT, SKY_LIGHT = np.array([3.6, 3.0, 2.25]), np.array([0.52, 0.62, 0.74])
BARK = np.array([0.10, 0.075, 0.058])
GRID = 72

RED = [(0.50, 0.045, 0.022), (0.60, 0.085, 0.022), (0.36, 0.024, 0.022), (0.66, 0.16, 0.03)]
# Leaves whose color the scene decides, tree by tree.
PLAIN = [(0.50, 0.50, 0.50), (0.60, 0.60, 0.60), (0.40, 0.40, 0.40)]
NEEDLES = [(0.055, 0.115, 0.042), (0.080, 0.150, 0.050), (0.040, 0.090, 0.042)]


def _light(points: Array, density: float) -> tuple[Array, Array]:
    """For every leaf: how much sun and how much sky reaches it."""
    low, high = points.min(0) - 1e-3, points.max(0) + 1e-3
    size = float((high - low).max())
    cell = np.clip(((points - low) / size * GRID).astype(int), 0, GRID - 1)
    volume = np.zeros((GRID,) * 3)
    np.add.at(volume, tuple(cell.T), 1.0)
    volume *= density * 0.11 * 60000 / len(points)

    def through(direction: Array) -> Array:
        depth = np.zeros(len(points))
        for step in range(1, 34):
            at = ((points - low) / size * GRID + direction * step * 1.1).astype(int)
            inside = ((at >= 0) & (at < GRID)).all(1)
            depth[inside] += volume[tuple(at[inside].T)]
        return np.exp(-depth)

    return through(SUN), 0.65 * through(np.array([0, 0, 1.0])) + 0.35 * through(
        np.array([0, -1.0, 0.2])
    )


def _maple_leaf(size: float, turn: float, squash: float) -> Array:
    tips = np.array([-2.25, -1.25, 0.0, 1.25, 2.25])
    length = np.array([0.55, 0.88, 1.0, 0.88, 0.55])
    outline = [(0.0, -0.12)]
    for i, (angle, reach) in enumerate(zip(tips, length, strict=True)):
        outline.append((np.sin(angle) * reach, np.cos(angle) * reach))
        if i < len(tips) - 1:
            between = (angle + tips[i + 1]) / 2
            outline.append((np.sin(between) * 0.30, np.cos(between) * 0.30))
    shape = np.array(outline) * size
    c, s = np.cos(turn), np.sin(turn)
    return (shape @ np.array([[c, s], [-s, c]])) * [1, squash]


class _Canvas:
    def __init__(self, px: int) -> None:
        self.px = px
        self.image = Image.new("RGBA", (px * SUPER, px * SUPER), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)
        self.scale = px * SUPER * 0.97

    def at(self, x: float, z: float) -> tuple[float, float]:
        return self.px * SUPER / 2 + x * self.scale, self.px * SUPER - 3 - z * self.scale

    @staticmethod
    def paint(radiance: Array) -> tuple[int, int, int, int]:
        """Stored as sqrt(radiance / 4): what tree() in zen_temple.glsl undoes."""
        r, g, b = (int(v) for v in np.sqrt(np.clip(radiance, 0, 4) / 4) * 255)
        return (r, g, b, 255)

    def limb(self, points: Array, radii: Array, rng: np.random.Generator, light: float) -> None:
        """A branch, round, with rough bark: lit on the left."""
        for a, b, ra, rb in zip(points[:-1], points[1:], radii[:-1], radii[1:], strict=True):
            steps = max(2, int(np.hypot(b[0] - a[0], b[2] - a[2]) * self.scale / 3))
            for t in np.linspace(0, 1, steps):
                p, r = a + (b - a) * t, (ra + (rb - ra) * t) * self.scale
                x, y = self.at(p[0], p[2])
                for lane in np.linspace(-1, 1, max(3, int(r / 2.5))):
                    round_ = max(0.0, 0.25 - 0.80 * lane) * np.sqrt(max(0.0, 1.02 - lane * lane))
                    tone = BARK * (SKY_LIGHT * 0.7 + SUN_LIGHT * round_ * light)
                    tone = tone * rng.uniform(0.55, 1.45)
                    w = max(1.0, r / max(3, r / 2.5) * 1.3)
                    cx = x + lane * r + rng.normal(0, 0.6)
                    self.draw.ellipse([cx - w, y - 3.2, cx + w, y + 3.2], fill=self.paint(tone))

    def done(self) -> Array:
        """Premultiplied, because the graphics card blends neighbouring pixels."""
        small = self.image.resize((self.px, self.px), Image.Resampling.LANCZOS)
        return np.asarray(small.convert("RGBa"), dtype=np.uint8)


def _curve(points: list[tuple[float, float, float]], n: int = 26) -> Array:
    """A smooth line through the points."""
    p = np.array(points, dtype=float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(p) - 2):
        for t in np.linspace(0, 1, n, endpoint=False):
            a, b, c, d = p[i - 1 : i + 3]
            out.append(
                0.5
                * (
                    2 * b
                    + (c - a) * t
                    + (2 * a - 5 * b + 4 * c - d) * t**2
                    + (3 * b - a - 3 * c + d) * t**3
                )
            )
    return np.array([*out, p[-2]])


def _pads(rng: np.random.Generator, pads: Array, leaves: int, flat: float) -> Array:
    """Leaves in the crown's flat tiers. `pads`: x, y, z, radius."""
    share = pads[:, 3] ** 2
    which = rng.choice(len(pads), leaves, p=share / share.sum())
    way = rng.normal(size=(leaves, 3))
    way /= np.linalg.norm(way, axis=1)[:, None]
    far = rng.random(leaves) ** 0.42 * (1 + 0.16 * rng.normal(size=leaves))
    offset = way * far[:, None] * pads[which, 3][:, None] * [1.0, 1.0, flat]
    # The rim of a tier hangs a little.
    offset[:, 2] -= 0.22 * (offset[:, 0] ** 2 + offset[:, 1] ** 2) / pads[which, 3]
    return pads[which, :3] + offset


def _shade(albedo: Array, sun: Array, sky: Array, glow: float, facing: Array) -> Array:
    direct = SUN_LIGHT * (sun * facing)[:, None]
    # Light that shines through a leaf comes out more saturated.
    through = (albedo**1.35) * 1.5 * SUN_LIGHT * (glow * sun)[:, None]
    return albedo * (direct + SKY_LIGHT * (0.25 + 0.95 * sky)[:, None]) + through


def _maple_tree(
    px: int, seed: int, leaves: int, size: float, colors: list, tall: float = 1.0
) -> Array:
    rng = np.random.default_rng(seed)
    canvas = _Canvas(px)
    lean = rng.uniform(-0.03, 0.03)
    fork = (lean, 0.0, 0.27 * tall)
    trunk = _curve(
        [(0, 0, 0), (0.012, 0, 0.09), (lean - 0.012, 0, 0.18), fork, (lean * 2, 0, 0.55)]
    )
    canvas.limb(trunk, np.linspace(0.019, 0.006, len(trunk)), rng, 0.7)
    pads = []
    boughs = 17
    for i in range(boughs):
        level = (i + rng.random()) / boughs
        turn = i * 2.4 + rng.uniform(-0.4, 0.4)
        reach = 0.40 * np.sin(np.pi * (0.22 + 0.72 * level)) * rng.uniform(0.78, 1.12)
        z = 0.30 + 0.58 * level
        tip = np.array([np.cos(turn) * reach, np.sin(turn) * reach, z])
        start = trunk[int((0.45 + 0.5 * level) * (len(trunk) - 1))]
        middle = (start + tip) / 2 + [0, 0, 0.03 + 0.05 * rng.random()]
        bough = _curve([tuple(start), tuple(middle), tuple(tip)], 12)
        canvas.limb(bough, np.linspace(0.0065, 0.0015, len(bough)), rng, 0.45)
        for along in (0.45, 0.72, 1.0):
            spot = start + (tip - start) * along
            for _ in range(3):
                shift = rng.normal(0, 0.035, 3) * [1, 1, 0.45]
                pads.append([*(spot + shift + [0, 0, 0.018]), rng.uniform(0.075, 0.125)])
    pads.append([lean * 2, 0, 0.90, 0.075])
    points = _pads(rng, np.array(pads), leaves, 0.42)
    points = points[points[:, 2] > 0.17]
    points[:, 0] = np.clip(points[:, 0], -0.49, 0.49)
    sun, sky = _light(points, 1.0)
    albedo = np.array(colors)[rng.integers(0, len(colors), len(points))]
    albedo = albedo * rng.uniform(0.78, 1.22, (len(points), 1))
    tone = _shade(albedo, sun, sky, 0.30, rng.uniform(0.25, 1.0, len(points)))
    for i in np.argsort(-points[:, 1]):
        x, y = canvas.at(points[i, 0], points[i, 2])
        shape = _maple_leaf(
            size * SUPER * rng.uniform(0.7, 1.25), rng.uniform(1.9, 4.4), rng.uniform(0.45, 1)
        )
        canvas.draw.polygon([(x + a, y + b) for a, b in shape], fill=canvas.paint(tone[i]))
    return canvas.done()


def _pine(px: int, seed: int) -> Array:
    """Niwaki: a bent trunk, and the needles pruned into clouds."""
    rng = np.random.default_rng(seed)
    canvas = _Canvas(px)
    trunk = _curve(
        [
            (0.10, 0, 0),
            (0.07, 0, 0.10),
            (-0.035, 0, 0.24),
            (-0.05, 0, 0.36),
            (0.045, 0, 0.51),
            (0.075, 0, 0.64),
            (0.01, 0, 0.79),
            (0.0, 0, 0.88),
        ]
    )
    canvas.limb(trunk, np.linspace(0.030, 0.008, len(trunk)), rng, 1.0)
    # Side, depth, height of a cloud and its radius.
    clouds = [
        (-0.33, -0.02, 0.36, 0.125), (0.27, -0.05, 0.43, 0.120), (-0.24, 0.05, 0.545, 0.115),
        (0.335, 0.04, 0.575, 0.110), (-0.08, -0.12, 0.475, 0.085), (-0.29, -0.04, 0.70, 0.098),
        (0.225, -0.05, 0.725, 0.100), (0.06, 0.08, 0.66, 0.09), (-0.115, 0.0, 0.83, 0.092),
        (0.13, 0.0, 0.855, 0.085), (0.005, -0.02, 0.925, 0.088), (0.14, -0.10, 0.31, 0.070),
    ]  # fmt: skip
    pads = []
    for x, y, z, small in clouds:
        r = small * 1.28
        tip = np.array([x, y, z + 0.012])
        k = int(np.argmin(np.abs(trunk[:, 2] - (z - 0.075))))
        start = trunk[k]
        middle = (start + tip) / 2 + [0, 0, -0.016]
        bough = _curve([tuple(start), tuple(middle), tuple(tip)], 14)
        canvas.limb(bough, np.linspace(0.0115, 0.0035, len(bough)), rng, 0.8)
        for _ in range(11):
            a, far = rng.uniform(0, 2 * np.pi), r * np.sqrt(rng.random()) * 0.80
            lift = 0.42 * r * (1 - (far / r) ** 2)
            pads.append([x + np.cos(a) * far, y + np.sin(a) * far, z + lift, r * 0.40])
    points = _pads(rng, np.array(pads), 34000, 0.55)
    points[:, 0] = np.clip(points[:, 0], -0.485, 0.485)
    sun, sky = _light(points, 1.3)
    albedo = np.array(NEEDLES)[rng.integers(0, 3, len(points))]
    tone = _shade(albedo, sun, sky, 0.10, rng.uniform(0.5, 1.0, len(points)))
    needle = canvas.scale * 0.0105
    for i in np.argsort(-points[:, 1]):
        x, y = canvas.at(points[i, 0], points[i, 2])
        for _ in range(9):
            a = rng.normal(0, 0.85)
            d = needle * rng.uniform(0.6, 1.1)
            fill = canvas.paint(tone[i] * rng.uniform(0.6, 1.5))
            canvas.draw.line(
                [(x, y), (x + np.sin(a) * d, y - np.cos(a) * d)], fill=fill, width=SUPER
            )
    return canvas.done()


def _cedar(px: int, seed: int) -> Array:
    rng = np.random.default_rng(seed)
    canvas = _Canvas(px)
    trunk = _curve([(0, 0, 0), (0.002, 0, 0.5), (0, 0, 0.97)])
    canvas.limb(trunk, np.linspace(0.011, 0.002, len(trunk)), rng, 0.8)
    pads = []
    for i in range(150):
        z = 0.12 + 0.85 * (i / 149)
        a, wide = rng.uniform(0, 2 * np.pi), 0.135 * (1 - z) ** 0.62 * rng.uniform(0.55, 1.15)
        pads.append([np.cos(a) * wide, np.sin(a) * wide, z, 0.018 + 0.030 * (1 - z)])
    points = _pads(rng, np.array(pads), 26000, 0.8)
    sun, sky = _light(points, 1.5)
    albedo = np.array(NEEDLES)[rng.integers(0, 3, len(points))] * 1.1
    tone = _shade(albedo, sun, sky, 0.05, rng.uniform(0.4, 1.0, len(points)))
    for i in np.argsort(-points[:, 1]):
        x, y = canvas.at(points[i, 0], points[i, 2])
        d = canvas.scale * rng.uniform(0.004, 0.009)
        lean = rng.normal(0, 0.45) + np.sign(points[i, 0]) * 0.5
        canvas.draw.line(
            [(x, y), (x + np.sin(lean) * d, y + d * 0.8)],
            fill=canvas.paint(tone[i]),
            width=SUPER * 2,
        )
    return canvas.done()


NEAR_PX, FOREST_PX = 1536, 768
# In the order the scene counts them.
NEAR: list[Callable[[], Array]] = [
    lambda: _maple_tree(NEAR_PX, 3, 60000, 5.4, RED),
    lambda: _pine(NEAR_PX, 5),
]
FOREST: list[Callable[[], Array]] = [
    lambda: _maple_tree(FOREST_PX, 11, 26000, 4.0, PLAIN),
    lambda: _maple_tree(FOREST_PX, 12, 26000, 4.0, PLAIN),
    lambda: _cedar(FOREST_PX, 13),
    lambda: _cedar(FOREST_PX, 14),
]


def paint_tree(job: tuple[str, int]) -> Array:
    row, index = job
    return (NEAR if row == "near" else FOREST)[index]()
