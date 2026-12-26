"""Renders every logo file from the masters: app icons, favicons, homepage picture, upload kit.

    uv run python -m scripts.logo.export    # after scripts.logo.draw

Needs Chrome, and a network connection for the brand font (Aleo, from Google Fonts).
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from scripts.logo.draw import MASTERS_DIR
from scripts.theme_shader import chrome_path

REPO = Path(__file__).resolve().parents[2]
ICONS_DIR = REPO / "frontend/public/icons"
KIT_DIR = REPO / "logo"

# Raise it when an app icon changes: Chrome on Android only updates an icon with a new URL.
# The same names are in vite.config.ts, index.html and push-sw.js.
ICON_VERSION = "-v2"

MASTER_PX = 2048
BADGE_PX, BADGE_ROOK_PX = 96, 82
FAVICON_SIZES = (48, 32, 16)
HOMEPAGE_ROOK_PX = 768
AVATAR_PX = 1024
KIT_ROOK_SIZES = (2048, 512)

WORDMARK_SCALE = 4
WORDMARK_COLORS = {"on-dark": "#f3eee8", "on-light": "#22303a"}
WORDMARK_MIN_ASPECT = 3.0  # width / height; the rook alone has less than 1
# The name shows up only if its font has loaded, so an export without a network fails.
WORDMARK_PAGE = """<!doctype html>
<link href="https://fonts.googleapis.com/css2?family=Aleo:wght@700&display=block" rel="stylesheet">
<body style="margin:0;display:flex;align-items:center;gap:22px;height:160px;width:760px">
<img src="{logo}" width="152" height="152">
<span id="name" style="font:700 92px Aleo;color:{color};letter-spacing:-.5px;visibility:hidden">FlawChess</span>
<script>
document.fonts.load("700 92px Aleo").then((fonts) => {{
  if (fonts.length) document.getElementById("name").style.visibility = "visible";
}});
</script></body>"""


def _screenshot(html: str, width: int, height: int, scale: int = 1) -> Image.Image:
    """The page on a transparent ground."""
    with tempfile.TemporaryDirectory() as folder:
        page, picture = Path(folder, "page.html"), Path(folder, "page.png")
        page.write_text(html)
        subprocess.run(
            [
                chrome_path(),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--no-first-run",
                f"--user-data-dir={folder}/profile",
                "--default-background-color=00000000",
                "--virtual-time-budget=6000",
                f"--force-device-scale-factor={scale}",
                f"--window-size={width},{height}",
                f"--screenshot={picture}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
        return Image.open(picture).convert("RGBA")


def _master(name: str) -> Image.Image:
    source = (MASTERS_DIR / f"{name}.svg").as_uri()
    html = f'<body style="margin:0"><img src="{source}" width="{MASTER_PX}" height="{MASTER_PX}" style="display:block">'
    return _screenshot(html, MASTER_PX, MASTER_PX)


def _resized(image: Image.Image, px: int) -> Image.Image:
    return image.resize((px, px), Image.Resampling.LANCZOS)


def _in_color(mono: Image.Image, color: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGBA", mono.size, (*color, 0))
    image.putalpha(mono.getchannel("A"))
    return image


def _save_png(image: Image.Image, path: Path) -> None:
    image.save(path, optimize=True)


def _export_app(logo: Image.Image, mono: Image.Image) -> None:
    for px in (128, 256):
        _save_png(_resized(logo, px), ICONS_DIR / f"logo-{px}.png")
    _save_png(_resized(logo, 128), REPO / "stories/logo.png")

    app_icon = _master("app-icon")
    for px in (192, 512):
        _save_png(_resized(app_icon, px), ICONS_DIR / f"icon-{px}{ICON_VERSION}.png")
    maskable = _resized(_master("app-icon-maskable"), 512).convert("RGB")
    _save_png(maskable, ICONS_DIR / f"icon-maskable-512{ICON_VERSION}.png")
    bleed = _resized(_master("app-icon-bleed"), 180).convert("RGB")
    _save_png(bleed, ICONS_DIR / f"apple-touch-icon{ICON_VERSION}.png")

    # Android keeps only the alpha of a notification badge.
    alpha = Image.new("L", (BADGE_PX, BADGE_PX))
    margin = (BADGE_PX - BADGE_ROOK_PX) // 2
    alpha.paste(_resized(mono, BADGE_ROOK_PX).getchannel("A"), (margin, margin))
    badge = Image.new("RGBA", (BADGE_PX, BADGE_PX), (255, 255, 255, 0))
    badge.putalpha(alpha)
    _save_png(badge, ICONS_DIR / f"badge-96{ICON_VERSION}.png")

    favicon = _master("favicon")
    first, *others = [_resized(favicon, px) for px in FAVICON_SIZES]
    for path in ("frontend/public/favicon.ico", "stories/favicon.ico"):
        sizes = [(px, px) for px in FAVICON_SIZES]
        first.save(REPO / path, sizes=sizes, append_images=others)

    rook = _resized(Image.open(MASTERS_DIR / "rook-3d.png"), HOMEPAGE_ROOK_PX)
    rook.save(REPO / "frontend/src/assets/rook-3d.webp", quality=88, alpha_quality=95, method=6)


def _export_kit(logo: Image.Image, mono: Image.Image) -> None:
    """logo/: for uploads, not used by the app."""
    for px in KIT_ROOK_SIZES:
        _save_png(_resized(logo, px), KIT_DIR / f"flawchess-rook-{px}.png")
    # The maskable icon keeps the rook clear of the corners, so a circle can be cut out of it.
    avatar = _resized(_master("app-icon-maskable"), AVATAR_PX).convert("RGB")
    _save_png(avatar, KIT_DIR / f"flawchess-avatar-{AVATAR_PX}.png")
    _save_png(_in_color(mono, (0, 0, 0)), KIT_DIR / "flawchess-mono-black.png")
    _save_png(_in_color(mono, (255, 255, 255)), KIT_DIR / "flawchess-mono-white.png")

    for ground, color in WORDMARK_COLORS.items():
        html = WORDMARK_PAGE.format(logo=(MASTERS_DIR / "logo.svg").as_uri(), color=color)
        page = _screenshot(html, 760, 160, scale=WORDMARK_SCALE)
        wordmark = page.crop(page.getchannel("A").getbbox())
        if wordmark.width < WORDMARK_MIN_ASPECT * wordmark.height:
            raise RuntimeError("The wordmark has no name: could not load Aleo from Google Fonts")
        _save_png(wordmark, KIT_DIR / f"flawchess-wordmark-{ground}.png")


def main() -> None:
    KIT_DIR.mkdir(exist_ok=True)
    logo, mono = _master("logo"), _master("logo-mono")
    _export_app(logo, mono)
    _export_kit(logo, mono)


if __name__ == "__main__":
    main()
