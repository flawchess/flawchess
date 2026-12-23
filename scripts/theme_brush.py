"""Brush calligraphy for the Zen Garden theme: lettering, a seal, an ensō and ruled strokes.

The characters are set in Yuji Boku, a brush font under the SIL Open Font License, which Chrome loads
from Google Fonts while it draws them. It is the one thing in the theme's art that needs the network.
Everything that makes them look written (the bleeding edge, the dry streaks) is added here.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from scripts.gen_exile_theme_art import Array, _blur, _noise, _smooth
from scripts.gen_old_library_theme_art import _grain
from scripts.theme_shader import chrome_path

FONT = "Yuji Boku"
FONT_WAIT_MS = 12000


def _glyph(text: str, px: int) -> Array:
    """One character, black on white, set by Chrome: 1 where there is ink."""
    page = (
        "<!doctype html><meta charset=utf-8>"
        f'<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family={FONT.replace(" ", "+")}&display=block">'
        f"<body style=\"margin:0;background:#fff;font:{px * 0.92:.0f}px/{px}px '{FONT}';text-align:center\">{text}"
    )
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "page.html", Path(folder) / "page.png"
        source.write_text(page, encoding="utf-8")
        command = [
            chrome_path(), "--headless=new", "--no-first-run", "--hide-scrollbars",
            f"--user-data-dir={folder}/profile", f"--window-size={px},{px}",
            f"--virtual-time-budget={FONT_WAIT_MS}", f"--screenshot={target}", source.as_uri(),
        ]  # fmt: skip
        subprocess.run(command, check=True, capture_output=True, timeout=60)
        return 1 - np.asarray(Image.open(target).convert("L"), dtype=float) / 255


def _spread(field: Array, radius: float) -> Array:
    """A Gaussian blur in floats: _blur() works in 8 bits, where small slopes are all zero."""
    fy, fx = np.fft.fftfreq(field.shape[0])[:, None], np.fft.rfftfreq(field.shape[1])[None, :]
    soft = np.exp(-2 * (np.pi * radius) ** 2 * (fx**2 + fy**2))
    return np.fft.irfft2(np.fft.rfft2(field) * soft, s=field.shape)


def written(text: str, px: int, seed: int, dry: float = 0.5) -> Array:
    """One character as a brush leaves it. `dry`: how much paper shows through the strokes."""
    ink = _glyph(text, px)
    n = 1024
    y, x = np.mgrid[0:px, 0:px]
    # The edge wanders and bleeds into the paper's fibers.
    dx, dy = (_noise(n, 2.0, seed)[:px, :px] - 0.5), (_noise(n, 2.0, seed + 1)[:px, :px] - 0.5)
    fray = _noise(n, 1.0, seed + 2)[:px, :px] - 0.5
    sx = np.clip(x + dx * px * 0.022 + fray * px * 0.004, 0, px - 1).astype(int)
    sy = np.clip(y + dy * px * 0.022 + fray * px * 0.004, 0, px - 1).astype(int)
    ink = _blur(ink[sy, sx], px / 300)
    # Dry streaks along the stroke. Its direction: across it, the ink changes; along it, it does not.
    soft = _blur(ink, px / 40)
    gy, gx = np.gradient(soft)
    jxx, jyy, jxy = (_spread(v, px / 24) for v in (gx * gx, gy * gy, gx * gy))
    along_x = 0.5 - 0.5 * (jxx - jyy) / np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2 + 1e-12)
    level = _grain(n, 60, 0.9, seed + 3)[:px, :px]
    upright = _grain(n, 60, 0.9, seed + 4)[:px, :px].T
    hairs = np.where(along_x > 0.5, level, upright)
    where = _smooth(0.42, 0.72, _noise(n, 2.6, seed + 5)[:px, :px])
    bare = 0.74 - 0.16 * dry
    gaps = _smooth(bare, bare + 0.07, hairs) * where
    return np.clip(_smooth(0.32, 0.62, ink) * (1 - 0.92 * gaps), 0, 1)


def seal(px: int, seed: int, text: str = "禅") -> Array:
    """A cut stone, pressed on the paper in red: the character stays paper."""
    mark = np.zeros((px, px))
    y, x = np.mgrid[0:px, 0:px] / px - 0.5
    rough = _noise(1024, 1.6, seed)[:px, :px] - 0.5
    edge = np.maximum(np.abs(x), np.abs(y)) + 0.05 * rough
    square = _smooth(0.462, 0.445, edge)
    cut = _smooth(0.35, 0.6, _blur(_glyph(text, px), px / 300))
    inner = int(px * 0.80)
    small = Image.fromarray((cut * 255).astype(np.uint8)).resize(
        (inner, inner), Image.Resampling.LANCZOS
    )
    at = (px - inner) // 2
    mark[at : at + inner, at : at + inner] = np.asarray(small, dtype=float) / 255
    worn = 1 - 0.75 * _smooth(0.66, 0.80, _noise(1024, 1.1, seed + 1)[:px, :px])
    return square * (1 - mark) * worn


def enso(px: int, seed: int) -> Array:
    """The circle drawn in one breath: loaded with ink at first, dry when it comes around."""
    y, x = (np.mgrid[0:px, 0:px] + 0.5) / px * 2 - 1
    # Clockwise from the lower left, where the brush is set down.
    turn = np.mod(np.arctan2(x, -y) - np.deg2rad(205), 2 * np.pi) / (2 * np.pi)
    far = np.hypot(x / 1.0, y / 0.97)
    n = 1024
    slow = _noise(n, 3.0, seed)
    drift = slow[(turn * (n - 1)).astype(int), 0]
    middle = 0.735 + 0.05 * (drift - 0.5) + 0.050 * turn
    width = (
        0.135 * (0.80 + 0.45 * np.sin(np.pi * np.clip(turn * 1.1 + 0.12, 0, 1))) * (1 - 0.30 * turn)
    )
    across = (far - middle) / width
    hairs = _grain(n, 60, 1.35, seed + 1)
    row = np.clip((across * 0.5 + 0.5) * 420 + 200, 0, n - 1).astype(int)
    streak = hairs[row, (turn * 900).astype(int) % n]
    frayed = 0.16 * (hairs[row, 5] - 0.5) + 0.10 * (slow[(turn * 1000).astype(int), 40] - 0.5)
    body = _smooth(1.0, 0.90, np.abs(across) + frayed * (0.5 + 1.8 * turn))
    dry = _smooth(0.05 + 0.62 * turn**1.6, 0.20 + 0.62 * turn**1.6, streak + 0.10)
    start = _smooth(0.0, 0.012, turn - 0.012 * np.abs(across) - 0.02 * frayed)
    end = _smooth(0.935, 0.90, turn + 0.08 * (hairs[row, 77] - 0.5))
    # Drops that left the brush.
    rng = np.random.default_rng(seed)
    drops = np.zeros((px, px))
    for _ in range(9):
        a, r = rng.uniform(4.2, 6.6), rng.uniform(0.86, 0.985)
        size = rng.uniform(0.003, 0.011)
        drops = np.maximum(
            drops, _smooth(size * 1.25, size, np.hypot(x - np.sin(a) * r, y + np.cos(a) * r))
        )
    return np.clip(np.maximum(body * dry * start * end, drops), 0, 1)
