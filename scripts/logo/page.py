"""Pictures of small HTML pages, taken with headless Chrome."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from scripts.theme_shader import chrome_path

# The page shows up only if its fonts have loaded, so a run without a network can't go unnoticed.
_BRANDED = """<!doctype html>
<link href="https://fonts.googleapis.com/css2?family=Aleo:wght@700&family=Nunito+Sans:wght@600&display=block" rel="stylesheet">
<style>
body {{ margin: 0; visibility: hidden }}
.brand {{ font-family: Aleo; font-weight: 700 }}
.text {{ font-family: 'Nunito Sans'; font-weight: 600 }}
</style>
<body>{body}
<script>
Promise.all(["700 90px Aleo", "600 30px 'Nunito Sans'"].map((f) => document.fonts.load(f))).then((fonts) => {{
  if (fonts.every((f) => f.length)) document.body.style.visibility = "visible";
}});
</script></body>"""


def screenshot(html: str, width: int, height: int, scale: int = 1) -> Image.Image:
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


def branded_screenshot(body: str, width: int, height: int, scale: int = 1) -> Image.Image:
    """The same with the brand fonts, as the classes `brand` (Aleo) and `text` (Nunito Sans)."""
    image = screenshot(_BRANDED.format(body=body), width, height, scale)
    if image.getchannel("A").getbbox() is None:
        raise RuntimeError("Could not load the brand fonts from Google Fonts")
    return image
