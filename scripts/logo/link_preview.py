"""Sets the claim over the picture of the link preview (social card, 1200 x 630).

    uv run python -m scripts.logo.link_preview

Writes the card in use, frontend/public/og-image.jpg, and its backup, og-image-workbench.jpg beside
the masters. Change the words here. The pictures below them come from `scripts.logo.render`.
Needs Chrome, and a network connection for the brand fonts.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from scripts.logo.draw import MASTERS_DIR
from scripts.logo.export import REPO
from scripts.logo.page import branded_screenshot

WIDTH, HEIGHT = 1200, 630
JPEG_QUALITY = 88

STYLE = """<style>
.card { position: relative; width: 1200px; height: 630px; overflow: hidden }
.card > * { position: absolute; margin: 0 }
.brand { color: #f3eee8; letter-spacing: -.015em }
.text { color: #dcc4a6; font-size: 30px; line-height: 1.35 }
.shadow { text-shadow: 0 2px 18px rgba(12,8,6,.55) }
</style>"""

CLOSE_UP = """<div class="card">
<img src="{masters}/link-preview-close-up.jpg" style="left: 0; top: 0">
<img src="{masters}/logo.svg" width="64" height="64" style="left: 64px; top: 56px">
<span class="brand" style="left: 140px; top: 66px; font-size: 44px; line-height: 1">FlawChess</span>
<h1 class="brand" style="left: 64px; top: 190px; font-size: 82px; line-height: 1.08">
Find and fix<br>your chess<br>flaws</h1>
<p class="text" style="left: 64px; top: 498px; width: 540px">
Free training on your own blunders,<br>game analysis and human-like bots</p>
</div>"""

WORKBENCH = """<div class="card">
<img src="{masters}/link-preview-workbench.jpg" style="left: 0; top: 0">
<div style="inset: 0; background: radial-gradient(ellipse 820px 420px at 270px 250px,
 rgba(18,11,7,.84) 0%, rgba(18,11,7,.70) 45%, rgba(18,11,7,0) 100%)"></div>
<div class="shadow" style="left: 64px; top: 148px; width: 700px; display: flex; flex-direction: column; gap: 22px">
<h1 class="brand" style="margin: 0; font-size: 60px; line-height: 1.14">
Engines are flawless,<br>humans play <span style="color: #e2a55f">FlawChess</span></h1>
<p class="text" style="margin: 0">Free game analysis and training<br>for chess.com and lichess</p></div>
</div>"""


def _card(layout: str) -> Image.Image:
    body = STYLE + layout.format(masters=MASTERS_DIR.as_uri())
    return branded_screenshot(body, WIDTH, HEIGHT).convert("RGB")


def _save(card: Image.Image, path: Path) -> None:
    card.save(path, quality=JPEG_QUALITY, optimize=True, progressive=True)


def main() -> None:
    _save(_card(CLOSE_UP), REPO / "frontend/public/og-image.jpg")
    _save(_card(WORKBENCH), MASTERS_DIR / "og-image-workbench.jpg")


if __name__ == "__main__":
    main()
