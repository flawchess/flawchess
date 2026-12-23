"""The Staunton knight of the path traced theme pictures (Classic, Frozen Lake).

The other pieces are turned, so a polyline in the shader is enough. The knight is carved: this module
draws its head and body from the side, as the distance to the outline and the thickness of the wood,
and `knight()` in theme_shaders/staunton.glsl makes a solid of it, with ears and a turned foot.

The proportions follow the tournament pattern: upright neck, ridged mane, long blunt muzzle, round
chest over a narrow waist. Everything is in king heights, `forward` being where the knight looks.
"""

from __future__ import annotations

from itertools import pairwise

import numpy as np

from scripts.gen_exile_theme_art import Array

# The outline as (forward, height): up the back, then down the face, the throat and the chest.
_BACK = [(-.112, .195), (-.122, .250), (-.148, .298), (-.156, .345), (-.140, .420), (-.130, .500), (-.126, .580), (-.127, .650), (-.118, .708), (-.082, .742)]  # fmt: skip
_FACE = [(-.030, .748), (.028, .744), (.080, .728), (.130, .706), (.178, .690), (.216, .682), (.242, .658), (.248, .622),
         (.243, .590), (.226, .566), (.200, .556), (.172, .558), (.142, .550), (.116, .530), (.098, .503), (.094, .476),
         (.112, .446), (.150, .410), (.182, .365), (.190, .318), (.168, .278), (.128, .245), (.112, .195)]  # fmt: skip
# Half the thickness of the wood at some places: (forward, height, thickness).
_THICKNESS = [(0, .20, .118), (0, .27, .124), (-.08, .28, .112), (.09, .29, .124), (.02, .34, .136), (.13, .36, .110), (-.10, .36, .088),
              (-.02, .44, .104), (.06, .45, .092), (-.09, .48, .068), (0, .54, .080), (-.09, .60, .058), (0, .62, .070),
              (-.07, .70, .050), (.02, .68, .064), (.07, .60, .072), (.12, .60, .062), (.19, .60, .055), (.23, .61, .056)]  # fmt: skip

# The texture's window: `knight()` in staunton.glsl reads the same numbers.
FIELD_PX, FIELD_SPAN, FIELD_FOOT = 1024, 0.64, 0.18
_OUTLINE_STEPS = 10
# The line behind the cheek.
_JAW = [(.092, .500), (.068, .506), (.046, .518), (.026, .535), (.010, .557), (-.001, .584), (-.007, .614), (-.010, .650)]  # fmt: skip
_MANE_WIDTH, _MANE_RIDGES = 0.040, 24
_SOFTEN = 0.0016


def _smooth_outline(points: list[tuple[float, float]], steps: int) -> Array:
    """A closed Catmull-Rom curve through the points."""
    p = np.array(points)
    a, b, c, d = np.roll(p, 1, 0), p, np.roll(p, -1, 0), np.roll(p, -2, 0)
    t = np.linspace(0, 1, steps, endpoint=False)[None, :, None]
    a, b, c, d = (q[:, None, :] for q in (a, b, c, d))
    curve = (
        2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3
    )
    return (curve / 2).reshape(-1, 2)


def _soften(field: Array) -> Array:
    """Gaussian blur in floats: 8 bits would show as steps on polished wood."""
    freq = np.fft.fftfreq(FIELD_PX, FIELD_SPAN / FIELD_PX)
    keep = np.exp(-2 * (np.pi * _SOFTEN) ** 2 * (freq[:, None] ** 2 + freq[None, :] ** 2))
    return np.fft.ifft2(np.fft.fft2(field) * keep).real


def _bump(x: Array, y: Array, at: tuple[float, float], size: tuple[float, float]) -> Array:
    """A soft hill of height 1."""
    return np.exp(-(((x - at[0]) / size[0]) ** 2) - ((y - at[1]) / size[1]) ** 2)


def _groove(x: Array, y: Array, a: tuple[float, float], b: tuple[float, float], w: float) -> Array:
    """A line of height 1 from a to b."""
    ex, ey = b[0] - a[0], b[1] - a[1]
    t = np.clip(((x - a[0]) * ex + (y - a[1]) * ey) / (ex * ex + ey * ey), 0, 1)
    return np.exp(-(((x - a[0] - t * ex) ** 2 + (y - a[1] - t * ey) ** 2) / (w * w)))


def _depth(x: Array, y: Array) -> tuple[Array, Array]:
    """How deep inside the outline (negative outside), and where along it the nearest point is."""
    outline = _smooth_outline(_BACK + _FACE, _OUTLINE_STEPS)
    best, along = np.full(x.shape, 1e9), np.zeros(x.shape)
    inside = np.zeros(x.shape, bool)
    ends = np.roll(outline, -1, axis=0)
    for k, ((ax, ay), (bx, by)) in enumerate(zip(outline, ends, strict=True)):
        ex, ey, wx, wy = bx - ax, by - ay, x - ax, y - ay
        t = np.clip((wx * ex + wy * ey) / (ex * ex + ey * ey + 1e-12), 0, 1)
        d = np.hypot(wx - t * ex, wy - t * ey)
        along = np.where(d < best, k + t, along)
        best = np.minimum(best, d)
        if ey:
            inside ^= (y >= min(ay, by)) & (y < max(ay, by)) & (wx < wy * ex / ey)
    return np.where(inside, best, -best), along / _OUTLINE_STEPS


def _carving(x: Array, y: Array) -> Array:
    """What the knife added to the plain shape."""
    # The cheek swells toward the jaw, and a crease behind it runs from the throat to the ear.
    relief = 0.012 * _bump(x, y, (0.062, 0.600), (0.062, 0.058))
    relief -= 0.010 * np.max([_groove(x, y, a, b, 0.011) for a, b in pairwise(_JAW)], axis=0)
    # Eye in its socket, nostril on the bulb of the nose, mouth, and the hollow along the nose.
    relief -= 0.014 * _bump(x, y, (0.082, 0.680), (0.026, 0.020))
    relief += 0.022 * _bump(x, y, (0.082, 0.680), (0.014, 0.012))
    relief += 0.010 * _bump(x, y, (0.219, 0.648), (0.025, 0.025))
    relief -= 0.017 * _bump(x, y, (0.226, 0.648), (0.010, 0.012))
    relief -= 0.017 * _groove(x, y, (0.250, 0.600), (0.188, 0.596), 0.005)
    relief -= 0.008 * _groove(x, y, (0.125, 0.655), (0.184, 0.640), 0.015)
    # The muscles of the neck and the chest: two lobes above the waist.
    relief -= 0.015 * _groove(x, y, (-0.030, 0.470), (-0.062, 0.250), 0.014)
    relief -= 0.013 * _groove(x, y, (0.040, 0.430), (0.030, 0.250), 0.014)
    relief -= 0.009 * _groove(x, y, (0.084, 0.440), (0.030, 0.520), 0.012)
    return relief


def knight_field() -> Array:
    """The texture `knight()` reads: distance to the outline (r), half the thickness (g)."""
    at = (np.arange(FIELD_PX) + 0.5) / FIELD_PX
    x, y = np.meshgrid((at - 0.5) * FIELD_SPAN, FIELD_FOOT + (1 - at) * FIELD_SPAN)
    depth, along = _depth(x, y)

    # The mane is a ridged band down the whole back.
    crest = along / len(_BACK)
    on_mane = np.clip((crest - 0.24) * 16, 0, 1) * np.clip((0.96 - crest) * 16, 0, 1)
    ridge = np.sqrt(np.abs(np.sin(np.pi * crest * _MANE_RIDGES)))
    mane = on_mane * np.clip((_MANE_WIDTH - depth) / 0.005, 0, 1)
    depth = depth + 0.003 * mane * (ridge - 1)

    weights = [1 / ((x - px) ** 2 + (y - py) ** 2 + 2e-3) ** 2 for px, py, _ in _THICKNESS]
    thickness = sum(w * t for w, (_, _, t) in zip(weights, _THICKNESS, strict=True)) / sum(weights)
    # Round toward the outline, almost a circle in section.
    edge = np.clip(depth / (0.92 * thickness), 0, 1)
    thickness = thickness * np.sqrt(1 - 0.95 * (1 - edge) ** 2)
    thickness = thickness + _carving(x, y) * edge + mane * (0.009 * ridge - 0.001)
    empty = np.zeros_like(x)
    return np.dstack([-_soften(depth), _soften(thickness), empty, empty])
